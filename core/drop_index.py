"""Read-only, bidirectional index over the same drop table used by relic and Wiki cards."""

from __future__ import annotations

import json
import re
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from . import i18n, mod_search, paths
from .drop_display import display_place
from .drop_item_names import blueprint_results, localized_reward
from .drop_rates import pending_pool, rate, signature, verified_pool
from .drop_shops import canonical_offers, exchange, reconcile_ranks
from .drop_terms import (
    BY_NAME,
    ITEM_LABELS,
    MATERIAL_ALIASES,
    MATERIALS,
    REGIONS,
    TC_RELIC_ETERNA,
    TC_RELIC_TIERS,
    PrimeParts,
    drop_locales,
    fold,
    pool_label,
    pool_name,
    split_rotation,
    tc_source_conflicts,
)
from .game_terms import tc_query_english
from .parser import TIER_CN, WM_PART_EN
from .tau_terms import ARCANES, drop_identities, mission_name

_RELIC = re.compile(
    r"(lith|meso|neo|axi|requiem|vanguard) ([A-Z0-9]+) relic(?: \((exceptional|flawless|radiant)\))?",
    re.I,
)
_TIER_TC = {zh: tc for tc, zh in TC_RELIC_TIERS.items()}
_REFINEMENT = {
    "": ("完整", "完整"),
    "exceptional": ("优良", "優良"),
    "flawless": ("无瑕", "無瑕"),
    "radiant": ("光辉", "光輝"),
}
_PREFIX = {
    "item": ("物品", "奖励", "獎勵", "item", "reward"),
    "source": (
        "地点",
        "地點",
        "节点",
        "節點",
        "任务",
        "任務",
        "敌人",
        "敵人",
        "来源",
        "來源",
        "source",
        "node",
        "mission",
        "enemy",
    ),
}
_PARTS = sorted(WM_PART_EN, key=len, reverse=True)


def split_query(text):
    words = text.strip().split(maxsplit=1)
    if words:
        for direction, names in _PREFIX.items():
            if words[0].casefold() in names:
                query = words[1] if len(words) > 1 else ""
                if words[0].casefold() in ("节点", "節點", "node", "任务", "任務", "mission"):
                    if region := BY_NAME.get(fold(query)):
                        return direction, region.nodes("en")
                return direction, query
    return "auto", text.strip()


def _english(key):
    return " ".join(
        word.capitalize()
        if word.isalpha()
        else word.upper()
        if re.fullmatch(r"[a-z]\d+", word)
        else word
        for word in key.split()
    )


def _relic(m, lang):
    tier, code, quality = m.groups()
    tier, code = tier.title(), code.upper()
    if tier == "Requiem" and code == "ETERNA":
        code = {"zh": "永恒", "tc": TC_RELIC_ETERNA}.get(lang, "Eterna")
    if code == "UNDEFINED":
        # A separate record in the published table. Do not silently merge it with I–IV.
        code = {"zh": "编号未知", "tc": "編號未知"}.get(lang, "(unknown code)")
    if lang == "en":
        return f"{tier} {code}", (quality or "Intact").title()
    local = TIER_CN[tier]
    if lang == "tc":
        local = _TIER_TC[local]
    return f"{local} {code}", _REFINEMENT[(quality or "").lower()][lang == "tc"]


def relic_title(key, lang):
    if m := _RELIC.fullmatch(key):
        return _relic(m, lang)[0]
    return ""


def _relic_item(m, lang):
    name, quality = _relic(m, lang)
    if lang == "en":
        return f"{name} Relic" + (f" ({quality})" if m[3] else "")
    suffix = "遺物" if lang == "tc" else "遗物"
    return f"{name} {suffix}" + (f"（{quality}）" if m[3] else "")


def _relic_aliases(m, *, source):
    # Unqualified source queries compare all refinements. An unqualified item
    # query must still find only the base relic's acquisition locations.
    en, grade = _relic(m, "en")
    if source or not m[3]:
        yield en
    if source or m[3]:
        yield en + grade
    for lang, suffix in (("zh", "遗物"), ("tc", "遺物")):
        name, quality = _relic(m, lang)
        if source or not m[3]:
            yield name
            yield name + suffix
            if m[2].upper() == "ETERNA":
                yield name.split()[0] + " ETERNA"
        if source or m[3]:
            yield name + quality
            yield quality + name
            yield en + quality
            yield name + suffix + quality


def _base_item(key):
    return re.sub(r"^(\d+)x |(?<= relic) \(\w+\)$", "", key)


def _item(key, names):
    if m := _RELIC.fullmatch(key):
        return _relic_item(m, "zh"), _relic_item(m, "en"), _relic_aliases(m, source=False)
    if m := re.fullmatch(r"(\d+)x (.+)", key):
        zh, en, _ = _item(m[2], names)
        return f"{m[1]}× {zh}", f"{m[1]}× {en}", (m[1] + zh,)
    if label := ITEM_LABELS.get(key):
        return label.zh, _english(key), label.names()
    if match := re.fullmatch(r"([\d,]+) (endo|credits cache)", key):
        return match[1] + (" 内融核心" if match[2] == "endo" else " 现金匣"), _english(key), ()
    zh = names.get(key)
    if not zh:
        base = key
        tail = ""
        for _ in range(2):
            suffix = next((part for part in _PARTS if base.endswith(" " + part)), None)
            if not suffix:
                break
            tail = WM_PART_EN[suffix] + tail
            base = base.removesuffix(" " + suffix)
        if tail:
            name = names.get(base) or (_english(base) if base else "")
            zh = f"{name} {tail}"
    if zh and key.endswith((" systems blueprint", " chassis blueprint", " neuroptics blueprint")):
        zh = zh.removesuffix(" 蓝图") + "蓝图" if zh.endswith(" 蓝图") else zh
    return zh or _english(key), _english(key), ()


def _source(label):
    if ", " in label or label in ("中枢 Simaris", "Cephalon Simaris"):
        # These records are exchanges, even when the public table reports a 100% rate.
        if shop := exchange(label):
            return (
                "shop",
                shop.display("zh"),
                shop.display("en"),
                "",
                (*shop.aliases("zh"), *shop.aliases("en")),
            )
    if m := _RELIC.fullmatch(label):
        return (
            "relic",
            " · ".join(_relic(m, "zh")),
            _relic_item(m, "en"),
            "",
            _relic_aliases(m, source=True),
        )
    base, rotation = split_rotation(label)
    parts = base.removeprefix("活动 · ").split(" · ")
    aliases = [base]
    zh = label
    if pool := pool_label(base):
        aliases.extend(pool.names())
        zh = pool_name(base, rotation, "zh")
        if rotation:
            aliases.extend(
                f"{name} · {rotation}{suffix}" for name in pool.names() for suffix in ("轮", "輪")
            )
    kind = "other"
    if base.startswith(("活动 · ", "Operation:")):
        kind = "event"
    elif "赏金" in base or "bounty" in base.lower() or "Level " in base and len(parts) >= 2:
        kind = "bounty"
    elif len(parts) >= 3 or rotation:
        kind = "mission"
    if len(parts) >= 3 or " Extra" in base or " (Level " in base:
        zh = display_place(zh, "zh")
        display = zh.removeprefix("活动 · ").split(" · ")
        aliases.append(zh.removesuffix(f" · {rotation}轮") if rotation else zh)
        if len(parts) >= 3 and len(display) >= 2:
            if parts[1] == "Lunaro Arena":
                aliases.extend(
                    ("月动球竞技场", "月動球競技場", zh.replace(display[1], "月动球竞技场", 1))
                )
            for node in {parts[1], display[1]}:
                if len(display) >= 3 and mission_name(parts[2], "zh"):
                    # The standalone planner also uses translated nodes with the old mission name.
                    for task in (parts[2], display[2]):
                        place = " · ".join((display[0], node, task))
                        aliases.extend((node + task, place))
                        if rotation:
                            aliases.append(place + f" · {rotation}轮")
                aliases.extend((node, parts[0] + node, display[0] + node, node + parts[2]))
                if region := BY_NAME.get(fold(parts[0])):
                    aliases.extend(r + node for r in sorted(region.names()))
    en = display_place(label, "en") if " · " in label or " Extra" in label else label
    if rotation and en.endswith(f" (Rotation {rotation})"):
        aliases.append(en.removesuffix(f" (Rotation {rotation})"))
    if len(en.split(" · ")) >= 3:
        aliases.append("".join(en.split(" · ")[:2]))
    return kind, zh, en, rotation, aliases


@dataclass(frozen=True, slots=True)
class Entry:
    kind: str
    key: str
    zh: str
    en: str
    rotation: str = ""
    tc: str = ""

    def follow_key(self, lang):
        # If typing this raw key would select a different enemy in TC, emit the
        # unambiguous English alias for a click. The underlying row stays put.
        if lang == "tc" and self.kind == "other" and self.key in tc_source_conflicts():
            return self.en
        return self.key

    def display(self, lang):
        if self.kind == "region":
            return BY_NAME[fold(self.en)].name(lang)
        if lang == "en":
            return self.en
        if lang == "tc":
            if self.tc:
                return self.tc
            if self.kind == "shop" and (shop := exchange(self.key)):
                return shop.display(lang)
            if self.kind in ("item", "relic") and (m := _RELIC.fullmatch(self.key)):
                if self.kind == "relic":
                    return " · ".join(_relic(m, "tc"))
                return _relic_item(m, "tc")
            if self.kind == "item":
                return localized_reward(self.key, "tc") or self.en
            return (
                display_place(self.key, "tc")
                if " · " in self.key or " Extra" in self.key
                else self.en
            )
        return self.zh


@dataclass(frozen=True, slots=True)
class Link:
    target: Entry
    percent: float | None
    roll: bool
    slots: tuple = ()
    pending: str = ""


def _translations(table, zh_terms, en_terms):
    """Join on the same DE language key. A shared name must not identify one specific enemy."""
    raw = set(table["places"].values())
    source, items = defaultdict(set), defaultdict(set)
    for token, zh in zh_terms.items():
        en = en_terms.get(token)
        if not isinstance(zh, str) or not isinstance(en, str) or "<" in zh or "<" in en:
            continue
        if zh in raw and len(en) <= 80:
            source[zh].add(en)
        if en.casefold() in table["items"] and len(zh) <= 48:
            items[en.casefold()].add(zh)
    return tuple(
        {k: next(iter(v)) for k, v in data.items() if len(v) == 1} for data in (source, items)
    )


def _fornax_copies(places, by_place, proofs, shared):
    """The snapshot repeats each Survival rotation under a slash and a node path."""
    records = {
        name: by_place.get(str(pid), [])
        for pid, name in places.items()
        if name not in shared
        and name.startswith(("Fornax/Survival · ", "熔城 · Survival · 生存 · "))
    }
    copies = {}
    for rotation in "ABC":
        name = f"Fornax/Survival · {rotation}轮"
        other = f"熔城 · Survival · 生存 · {rotation}轮"
        rows = records.get(name)
        if not rows or any(p is None for _, p in rows):
            continue
        if Counter(rows) != Counter(records.get(other, ())):
            continue
        if verified_pool(name, rows, proofs) == verified_pool(other, rows, proofs):
            copies[name] = other
    return copies


def _drone_names(places, by_place):
    """Only distinguish both names when both complete pools match the WFCD snapshot."""
    proofs = {
        "b0a58743a9926e64b4d0e10c0c0b5224": "Attack Drone",  # Game/AttackDrone
        "8ea72c0ec1e39a7e9e98298c745e7e73": "Dreg",  # Game/GrineerSpaceDroneName
    }
    ids = [str(pid) for pid, label in places.items() if label == "无人机"]
    if len(ids) != len(proofs) or not set(proofs.values()).isdisjoint(places.values()):
        return {}
    names = {}
    for pid in ids:
        rows = by_place.get(pid, ())
        if not rows or any(p is None for _, p in rows):
            return {}
        names[pid] = proofs.get(signature("无人机", rows))
    return names if set(names.values()) == set(proofs.values()) else {}


class Index:
    def __init__(self, table, names, proofs, zh_terms, en_terms, aliases, recipes=None):
        self.updated = table.get("updated", "")
        self.entries = {}
        self.names = defaultdict(list)
        self._tc_lock = threading.Lock()
        self._tc_index = (None, {})
        self.links = defaultdict(list)
        self.checked = 0
        self.shared_names = {s for s, n in Counter(table["places"].values()).items() if n > 1}
        self.variants = defaultdict(list)
        source_names, localized = _translations(table, zh_terms, en_terms)
        names = localized | names
        for zh, en in table.get("zh2en", {}).items():
            if isinstance(zh, str):
                names[en] = re.sub(r"<[^>]+>", "", zh).strip()
        short = defaultdict(list)
        wm_aliases = paths.table_section(aliases, "wm_items")
        self.prime = PrimeParts(table["items"], wm_aliases, names)
        self.region_nodes = defaultdict(list)
        self.regions = {}
        self.relic_sources = set()
        self.trader_relics = {
            k
            for k, places in table.get("relic_special_sources", {}).items()
            if any(place.startswith("奸商 · ") for place in places)
        }
        for alias, slug in wm_aliases.items():
            if isinstance(slug, str):
                short[slug.replace("_", " ").casefold()].append(alias)
        by_place = defaultdict(list)
        items = table["items"]
        verified, empty_aliases = drop_identities(items)
        qualified, mod_tc = mod_search.drop_titles()
        augmented = {
            key: title.base
            for key, title in qualified.items()
            if key in items and title.base in items and _item(title.base, names)[0] == title.zh[0]
        }
        items, offers = canonical_offers(items, table["places"], augmented)
        # Two new arcanes have no row yet. Recognize their names without inventing a source.
        for record in ARCANES:
            key = record.en.casefold()
            if key not in items:
                self._add(Entry("item", key, record.zh, record.en, tc=record.tc), record.names())
        for key in (*items, *sorted(MATERIALS.difference(items))):
            if key in empty_aliases:
                continue
            receipts = items.get(key, ())
            if record := verified.get(key):
                entry = Entry("item", key, record.zh, record.en, tc=record.tc)
                more = (
                    *record.names(),
                    *(short.get(record.old_en.casefold(), ()) if record.old_en else ()),
                    *short.get(record.en.casefold(), ()),
                )
            elif mod := qualified.get(offers.get(key, key)):
                entry = Entry(
                    "item", key, mod.display("zh"), mod.display("en"), tc=mod.display("tc")
                )
                more = (
                    (
                        mod.base,
                        mod.zh[0],
                        mod.tc[0],
                        key.partition("(")[0].strip(),
                        *short.get(mod.base, ()),
                    )
                    if mod.base == key or mod.base not in items
                    else ()
                )
            else:
                zh, en, more = _item(key, names)
                if (title := localized_reward(key, "zh", recipes=recipes)) and title != zh:
                    more = (*more, zh)
                    zh = title
                entry = Entry("item", key, zh, en, tc=mod_tc.get((key, zh), ""))
            item = self._add(
                entry,
                (*more, offers.get(key, ""), *short.get(key, ()), *MATERIAL_ALIASES.get(key, ())),
            )
            base = _base_item(key)
            self.variants[base].append(item)
            for pid, _, chance in receipts:
                by_place[str(pid)].append((key, rate(chance)))
        for region in REGIONS:
            aliases = [
                *region.names(),
                *(
                    name + suffix
                    for name in region.names()
                    for suffix in ("资源", "資源", " resources")
                ),
            ]
            target = self._add(
                Entry("region", region.en + " · Region Resources", region.zh, region.en), aliases
            )
            self.regions[region] = target
            for key in region.materials:
                self._link(key, target, None, False)
        copies = _fornax_copies(table["places"], by_place, proofs, self.shared_names)
        self._old_ranks = reconcile_ranks(table["places"], by_place, self.shared_names)
        copies.update(self._old_ranks)
        drones = _drone_names(table["places"], by_place)
        self.shared_names.update(drones.values())
        for pid, label in table["places"].items():
            rows = by_place.get(str(pid), [])
            # The last offer for a vendor/rank may have been a duplicated row. Keep
            # that exact shop searchable without claiming that another vendor sells it.
            if label in copies.values() or (not rows and not exchange(label)):
                continue
            kind, zh, en, rotation, aliases = _source(label)
            if other := copies.get(label):
                _, old_zh, old_en, _, old_aliases = _source(other)
                aliases = [*aliases, other, old_zh, old_en, *old_aliases]
            if kind == "other" and label in source_names:
                en = source_names[label]
            base, _ = split_rotation(label)
            tc = pool_name(base, rotation, "tc")
            if (
                not tc
                and kind in ("other", "bounty")
                and (titles := drop_locales()["sources"].get(label))
            ):
                # Keep both the old display name and the raw key as searchable aliases.
                aliases.extend((zh, en))
                en, zh, tc, _ = titles
            key = label
            if drone := drones.get(str(pid)):
                # The game uses the very same name in both Chinese locales.
                aliases.extend((label, "無人機"))
                key = en = drone
                zh, tc = f"无人机（{drone}）", f"無人機（{drone}）"
            target = self._add(Entry(kind, key, zh, en, rotation, tc=tc), aliases)
            if region := self.region_of(target):
                for name in region.names():
                    for suffix in ("节点", "節點", " nodes"):
                        self.region_nodes[fold(name + suffix)].append(target)
            if kind == "shop":
                for key, _ in rows:
                    self._link(key, target, None, False)
                continue
            restored = (
                verified_pool(label, rows, proofs) if label not in self.shared_names else None
            )
            if restored:
                self.checked += 1
                for key, slots in restored.items():
                    self._link(
                        key,
                        target,
                        min(100, round(sum(slots), 6)),
                        True,
                        slots if len(slots) > 1 else (),
                    )
                continue
            # A single enemy roll, a bounty stage, or several difficulty tiers can share
            # one label. Never infer independence or sum them from a percentage alone.
            eligible = (kind == "relic" and len(rows) == 6) or label.startswith(
                "Nightmare Mode Rewards · "
            )
            eligible = (
                eligible
                and label not in self.shared_names
                and all(p for _, p in rows)
                and len(set(k for k, _ in rows)) == len(rows)
                and abs(sum(p for _, p in rows) - 100) <= 0.15
            )
            for key, pct in rows:
                self._link(key, target, pct, bool(eligible))
        for item, links in self.links.items():
            if (
                item.kind == "item"
                and _RELIC.fullmatch(item.key)
                and any(link.target.kind not in {"event", "shop"} for link in links)
            ):
                self.relic_sources.add(self.relic_key(item))
        for entry, links in self.links.items():
            if entry.kind == "item":
                links.sort(
                    key=lambda r: (
                        r.target.kind != "region",
                        r.target.kind not in ("mission", "relic"),
                        r.target.kind == "relic" and not self.listed(r.target),
                        not r.roll,
                        -(r.percent or 0),
                        r.target.key,
                    )
                )
            else:
                links.sort(
                    key=lambda r: (r.pending == "unconfirmed", -(r.percent or 0), r.target.key)
                )

    @staticmethod
    def relic_key(entry):
        return entry.key.casefold().partition(" (")[0]

    def listed(self, relic):
        return self.relic_key(relic) in self.relic_sources

    @staticmethod
    def region_of(entry):
        if entry.kind == "region":
            return BY_NAME[fold(entry.en)]
        if entry.kind == "mission" and entry.key.count(" · ") >= 2:
            return BY_NAME.get(fold(entry.key.partition(" · ")[0]))
        return None

    def related(self, entry):
        base = _base_item(entry.key)
        return [e for e in self.variants.get(base, ()) if e != entry and self.links.get(e)]

    def _add(self, entry, aliases):
        scope = "item" if entry.kind == "item" else "source"
        ident = (scope, entry.key)
        if ident in self.entries:
            return self.entries[ident]
        self.entries[ident] = entry
        for value in {fold(t) for t in (entry.key, entry.zh, entry.en, *aliases)}:
            if value:
                self.names[value].append(entry)
        return entry

    def _link(self, key, source, p, eligible, slots=()):
        item = self.entries["item", key]
        pending = pending_pool(key, source.key)
        if pending:
            p, eligible, slots = None, False, ()
        self.links[item].append(Link(source, p, eligible, slots, pending))
        self.links[source].append(Link(item, p, eligible, slots, pending))

    def _traditional_names(self):
        # A language pack may be installed, removed, or replaced independently
        # of the drop snapshot. Never attach one pack's aliases to the base index.
        view = i18n.legacy_chinese_view()
        if view is None:
            return {}
        # The first request after installing a pack can still be in zh or en.
        # Build the terms in the language of the pack regardless of that caller.
        with self._tc_lock, i18n.use_lang("tc"):
            generation, names = self._tc_index
            if generation == view.generation:
                return names
            names = defaultdict(list)
            for entry in self.entries.values():
                if entry.kind in ("region", "relic"):
                    continue
                local = entry.display("tc")
                name = fold(local)
                aliases = {name}
                if entry.kind == "shop" and (shop := exchange(entry.key)):
                    aliases.update(map(fold, shop.aliases("tc")))
                    if old := self._old_ranks.get(entry.key):
                        aliases.add(fold(exchange(old).display("tc")))
                # Composite pool titles also contain separators, but have no node.
                # Never index a Steel Path variant under the normal pool's full title.
                if (
                    entry.kind == "mission"
                    and entry.key.count(" · ") >= 2
                    and len(parts := local.split(" · ")) >= 3
                ):
                    aliases.update((fold(parts[1]), fold(parts[0] + parts[1])))
                for alias in aliases:
                    if alias and entry not in self.names.get(alias, ()):
                        names[alias].append(entry)
                if entry.rotation and name.endswith(entry.rotation.lower() + "輪"):
                    base = name[:-2]
                    if base and entry not in self.names.get(base, ()):
                        names[base].append(entry)
            self._tc_index = (view.generation, dict(names))
            return self._tc_index[1]

    def find(self, query, mode, lang=None):
        """Exact item first. Return all matching locations when several stages share a node."""
        key = fold(query)
        if not key:
            return "suggest", []
        # 深空屠夫 is Kosma Butcher in zh and Exo Butcher in tc. Match the
        # requested locale before treating a localized label as a raw ID.
        if mode != "item" and (other := tc_source_conflicts().get(query)):
            local = other if (lang or i18n.current_lang()) == "tc" else query
            if selected := self.entries.get(("source", local)):
                return "source", [selected]
        if mode != "auto" and (entry := self.entries.get((mode, query))):
            return mode, [entry]

        def accept(e):
            return mode == "auto" or (e.kind == "item") == (mode == "item")

        if mode != "item" and key in self.region_nodes:
            return "suggest", sorted(set(self.region_nodes[key]), key=lambda e: e.key)
        traditional = {} if query.isascii() else self._traditional_names()

        def lookup(word):
            return chain(self.names.get(word, ()), traditional.get(word, ()))

        matched = [e for e in lookup(key) if accept(e)]
        if len(matched) > 1:
            # Folding whitespace and punctuation is useful for typing, but
            # distinct source names sometimes differ only by parentheses or *.
            exact = [
                e
                for e in matched
                if query.casefold() in {e.key.casefold(), e.zh.casefold(), e.en.casefold()}
                or (traditional and e.display("tc").casefold() == query.casefold())
            ]
            matched = exact or matched
        if items := [e for e in matched if e.kind == "item"]:
            return ("item" if len(items) == 1 else "suggest"), items
        if not matched and mode == "item":
            # "Lith A1" may be a known set of rewards even though it has no
            # current acquisition row. Don't suggest A10 in place of A1.
            if relics := [e for e in self.names.get(key, ()) if e.kind == "relic"]:
                return "unlisted", sorted(relics, key=lambda e: e.key)
        if not matched and mode != "source" and not query.isascii():
            resolved = tc_query_english(query)
            if resolved != query and (entry := self.entries.get(("item", resolved.casefold()))):
                return "item", [entry]
        if not matched and mode != "item":
            if m := re.fullmatch(r"(.+?)(?:rotation)?([abc])(?:轮|輪)?", key):
                matched = [
                    e for e in lookup(m[1]) if e.kind != "item" and e.rotation == m[2].upper()
                ]
        if matched:
            return "source", sorted(matched, key=lambda e: e.key)
        if mode != "source" and (parts := self.prime.match(key)):
            return ("item" if len(parts) == 1 else "suggest"), [
                self.entries["item", k] for k in parts
            ]
        # Broad input is a choice, never a silent best guess.
        scored = {}
        for word, choices in chain(self.names.items(), traditional.items()):
            if key in word:
                for e in choices:
                    if accept(e) and self.links.get(e):
                        score = (not word.startswith(key), len(word), e.kind != "item", e.key)
                        if e not in scored or score < scored[e]:
                            scored[e] = score
        return "suggest", sorted(scored, key=scored.get)


@paths.table_index(
    "drops.json",
    "de/name_en_zh.json",
    "de/languages_zh.json",
    "de/languages_en.json",
    "aliases.json",
    "de/name_en.json",
    "de/name_zh.json",
)
def catalog(data, names, zh_terms, en_terms, aliases, en_items, zh_items):
    meta = json.loads(Path(__file__).with_name("drop_weights.json").read_bytes())
    proofs = meta["pools"] if "/" + meta["commit"] + "/" in data.get("source", "") else {}
    if not data.get("items") or not data.get("places"):
        raise ValueError("Missing drop table")
    recipes = blueprint_results(data["items"], en_items, zh_items)
    return Index(
        data, paths.table_section(names, "names"), proofs, zh_terms, en_terms, aliases, recipes
    )
