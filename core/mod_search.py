"""Search published MOD text without changing engine data or echoing raw queries."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .drop_terms import fold
from .tau_terms import for_picker

COMMANDS = frozenset(("mod", "mods"))
MODES = ("mod", "mod-name", "mod-effect")
_FIELDS = {
    "卡名": "name",
    "名称": "name",
    "名稱": "name",
    "name": "name",
    "效果": "effect",
    "effect": "effect",
}


def split_field(query, mode):
    """Only interpret a selector inside an explicit MOD query."""
    if mode != "mod":
        return mode.removeprefix("mod-"), query
    parts = query.split(maxsplit=1)
    if parts and (field := _FIELDS.get(parts[0].casefold())):
        return field, parts[1] if len(parts) == 2 else ""
    return "", query


_COLUMN = {"zh": 0, "en": 1, "tc": 2}
_VALUE = re.compile(r"^([+−-]\s*[\d,.]+%?)\s+[^，。；;:：!?]+$")
_TIER = re.compile(r"/(intermediate|expert)/")
_STORAGE = (
    "地球 · 钢铁守望 · 瑕疵 MOD 储存点",
    "Earth · Iron Wake · Flawed Mod storage",
    "地球 · 鋼鐵守望 · 瑕疵 MOD 儲存點",
)
_SET = (
    "暗影套装 2 / 3 件时为 +55% / +77%",
    "Umbral set (2 / 3 pieces) +55% / +77%",
    "暗影套裝 2 / 3 件時為 +55% / +77%",
)
# The base and these four variants are mutually exclusive. Mech gear is separate.
_INTENSIFY = frozenset(("intensify", "archon intensify", "umbral intensify", "precision intensify"))


# Fold fixed stat names before splitting search terms. Without a word boundary,
# "Vent Augment" contains a spurious "tau" when whitespace is removed.
_FIXED = re.compile(
    r"(?<![a-z])(?:tau\s*(?:damage|伤害|傷害)|(?:ability|power)\s*strength|critical\s+(?:damage|chance)|status\s+chance|ability\s+(?:duration|efficiency|range))(?![a-z])",
    re.I,
)
_TAU = re.compile(r"(?<![a-z])tau(?![a-z])", re.I)


def _search_key(value):
    key = fold(_TAU.sub("桃源", value))
    return (
        key.replace("桃源damage", "桃源傷害")
        .replace("桃源伤害", "桃源傷害")
        .replace("abilitystrength", "技能强度")
        .replace("powerstrength", "技能强度")
        .replace("技能強度", "技能强度")
        .replace("戰甲", "战甲")
        .replace("criticalchance", "暴击几率")
        .replace("暴擊機率", "暴击几率")
        .replace("criticaldamage", "暴击伤害")
        .replace("暴擊傷害", "暴击伤害")
        .replace("statuschance", "触发几率")
        .replace("觸發機率", "触发几率")
    )


def _words(values):
    return tuple(dict.fromkeys(term for value in values if (term := _search_key(value))))


@dataclass(frozen=True, slots=True)
class Mod:
    labels: list
    flawed: bool
    names: tuple[str, ...]
    kinds: tuple[str, ...]
    effects: tuple[tuple[str, ...], ...]

    @property
    def english(self):
        return self.labels[1][0].casefold()

    def display(self, column):
        name = self.labels[column][0]
        if not self.flawed:
            return name
        return f"Flawed {name}" if column == 1 else f"{name}（瑕疵）"

    def match(self, words, folded, scope):
        if scope == "name":
            # Preserve a multiword title. "Rime Rounds" must not match Primed Cryo Rounds.
            words = (folded,)
            fields = (self.names,)
        elif scope == "effect":
            fields = self.effects
        else:
            fields = (self.names, self.kinds, *self.effects)
        if not all(any(w in s for field in fields for s in field) for w in words):
            return None
        if scope == "effect":
            rank = 2
        elif folded in self.names:
            rank = 0
        elif any(folded in name for name in self.names):
            rank = 1
        else:
            rank = 2
        return rank, self.labels[1][1] != "WARFRAME", self.flawed, self.english


@lru_cache(maxsize=1)
def _export():
    return json.loads(Path(__file__).with_name("mod_search.json").read_bytes())


# Confirmed renames in PC 41.1 and 44. Old table keys are only search aliases.
_OLD_TITLES = {
    ("enduring bastille", "vauban"): "Repelling Bastille",
    ("gaseous quake", "banshee"): "Resonating Quake",
}


def _qualified_key(english, compatibility):
    identity = english, compatibility
    if identity == ("astral bond", "companion"):
        return "astralbond (companion)"
    if identity == ("bhisaj-bal", "paris prime"):
        return "bhisaj-bal(paris prime)"
    base = _OLD_TITLES.get(identity, english).casefold()
    return f"{base} ({compatibility})"


@dataclass(frozen=True, slots=True)
class DropTitle:
    """One MOD name with the equipment it actually fits, in each language."""

    zh: tuple[str, str]
    en: tuple[str, str]
    tc: tuple[str, str]

    @property
    def base(self):
        return self.en[0].casefold()

    def display(self, lang):
        if lang == "en":
            return f"{self.en[0]} ({self.en[1]})"
        name, slot = self.tc if lang == "tc" else self.zh
        return f"{name}（{slot}）"


def drop_titles():
    """Use a full name and slot for augments. Bare names require a second language."""
    by_slot, by_title = {}, {}
    for path, (zh, en, tc) in _export()["items"].items():
        if "/beginner/" in path:
            continue
        english = en[0].casefold()
        by_title.setdefault((english, zh[0]), set()).add(tc[0])
        if en[1] and zh[1] and tc[1]:
            key = _qualified_key(english, en[1].casefold())
            title = DropTitle((zh[0], zh[1]), (en[0], en[1]), (tc[0], tc[1]))
            by_slot.setdefault(key, set()).add(title)
    # Ambiguous names stay unbound. Never let source order decide between names.
    return tuple(
        {key: next(iter(values)) for key, values in groups.items() if len(values) == 1}
        for groups in (by_slot, by_title)
    )


@lru_cache(maxsize=1)
def _catalog():
    data = _export()
    assets = data["items"]
    visible = {}
    for path, labels in assets.items():
        zh, en, tc = labels
        flawed = "/beginner/" in path
        # Expert also contains genuine Primed mods. Suppress only an indistinguishable
        # duplicate when a non-tier asset exists with the same name and slot.
        key = zh[0], en[0], en[1], flawed
        quality = bool(_TIER.search(path)), "|" in str(labels), len(path)
        if key in visible and visible[key][0] <= quality:
            continue
        names = [zh[0], en[0], tc[0]]
        if old := _OLD_TITLES.get((en[0].casefold(), en[1].casefold())):
            names.append(old)
        if flawed:
            names.extend(
                (
                    zh[0] + "瑕疵",
                    tc[0] + "瑕疵",
                    "瑕疵" + zh[0],
                    "瑕疵的" + zh[0],
                    "瑕疵" + tc[0],
                    "瑕疵的" + tc[0],
                    "Flawed " + en[0],
                )
            )
        kinds = [s[1] for s in labels]
        if record := for_picker(path, en[0]):
            names.extend(record.titles())
            kinds.extend(record.keywords())
        visible[key] = (
            quality,
            Mod(
                labels,
                flawed,
                _words(names),
                _words(kinds),
                tuple(tuple(_search_key(line) for line in s[2]) for s in labels),
            ),
        )
    return data["version"], assets, tuple(mod for _, mod in visible.values())


def _picker_labels(path, english):
    labels = _catalog()[1].get(path.rstrip("/").casefold())
    if labels and english and labels[1][0].casefold() == english.casefold():
        return labels
    return None


def picker_title(path, english, lang):
    """Use the bundled client label only for an exact asset and English name."""
    try:
        labels = _picker_labels(path, english)
        return labels[_COLUMN[lang]][0] if labels else ""
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return ""


def picker_info(path, english, lang):
    """Only send display vocabulary for an already eligible, verified engine entry."""
    labels = _picker_labels(path, english)
    if not labels:
        return (), ""
    # Keep rank numbers out of the index. Only missing descriptions are supplemented
    # with an explicitly identified max-rank reference, never a simulated result.
    names = [row[0] for row in labels]
    if old := _OLD_TITLES.get((english.casefold(), labels[1][1].casefold())):
        names.append(old)
    kinds = [row[1] for row in labels if row[1]]
    if record := for_picker(path, english):
        names.extend(record.titles())
        kinds.extend(record.keywords())
    effects = [
        re.sub(r"[\d.％%+−-]+", "", text).strip() for _, _, stats in labels for text in stats
    ]
    terms = {
        "names": list(dict.fromkeys(names)),
        "kinds": list(dict.fromkeys(kinds)),
        "effects": list(dict.fromkeys(x for x in effects if x)),
    }
    column = _COLUMN.get(lang, 0)
    prefix = ("满级", "Max rank", "滿級")[column]
    return terms, prefix + " · " + " · ".join(labels[column][2])


def _source(index, mod):
    if mod.flawed:
        return ""
    base = mod.english
    compat = mod.labels[1][1].casefold()
    for key in (_qualified_key(base, compat), base):
        entry = index.entries.get(("item", key))
        if entry and index.links.get(entry):
            return key
    return ""


def _describe(mod, column, words):
    stats = mod.labels[column][2]
    # Prefer a line containing a matched effect. Parallel lines can have different
    # counts in different translations. Never transfer a sign between unrelated rows.
    sizes = {len(row) for row in mod.effects}
    lines = mod.effects if len(sizes) == 1 else (mod.effects[column],)

    def score(i):
        return sum(any(word in row[i] for row in lines) for word in words)

    order = sorted(range(len(stats)), key=score, reverse=True)

    # An attribute can come with a cost. Never apply the first line's sign to the rest.
    effects = []
    for i in order:
        text = stats[i]
        stat = {"text": text, "tone": "context"}
        if m := _VALUE.fullmatch(text):
            stat["value"] = m[1]
            stat["tone"] = "up" if text.startswith("+") else "down"
        effects.append(stat)
    priority = effects[0]["tone"] if order and score(order[0]) else "context"
    return effects, priority


def search(index, query, lang, limit, *, fallback=False, scope=""):
    raw = unicodedata.normalize("NFKC", query)
    words = _words(_FIXED.sub(lambda m: _search_key(m[0]), raw).split())
    folded = _search_key(raw)
    if not words or (fallback and len(folded) < 2):
        return [], 0
    column = _COLUMN.get(lang, 0)
    found = []
    for mod in _catalog()[2]:
        if (
            fallback
            and folded not in mod.names
            and not any(folded in s for lines in mod.effects for s in lines)
        ):
            continue
        rank = mod.match(words, folded, scope)
        if rank is None:
            continue
        effects, tone = _describe(mod, column, words)
        rank = (*rank[:3], {"up": 0, "down": 1, "context": 2}[tone], rank[-1])
        found.append((rank, mod, effects))
    family_query = all(
        mod.english in _INTENSIFY or mod.english == "necramech intensify" for _, mod, _ in found
    )
    # Put the ordinary Warframe card first even when a type qualifies the name.
    if family_query:
        found.sort(key=lambda x: (x[1].english != "intensify" or x[1].flawed, x[0]))
    else:
        found.sort(key=lambda x: x[0])
    result = []
    for _, mod, effects in found[:limit]:
        row = {
            "name": mod.display(column),
            "key": _source(index, mod),
            "kind": "item",
            "group": mod.labels[column][1] or "MOD",
            "effects": effects,
        }
        if mod.flawed:
            row["note"] = _STORAGE[column]
        if mod.english == "umbral intensify":
            row["note"] = _SET[column]
        if family_query and mod.english in _INTENSIFY:
            row["family"] = True
        result.append(row)
    return result, len(found)


def version():
    return _catalog()[0]
