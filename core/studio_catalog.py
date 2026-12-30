"""Project a verified v3 engine catalog into a bounded picker and a server-only path table."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

from . import damage_engine as de
from . import engine_scope, i18n, studio_entries, studio_research, studio_rivens
from .cache import TTLCache
from .engine_scope import BATTERY_PRIMARIES, PLATED_ROUND, measured_picker, picker_notices
from .game_terms import language_term, term
from .mod_search import picker_info, picker_title
from .tau_terms import for_picker, picker_model_hint

ARCHGUN_BASES = frozenset(
    {"/lotus/weapons/tenno/lotuslonggun", "/lotus/weapons/tenno/pistol/lotuspistol"}
)
SECTIONS = ("mods", "exilus", "arcanes", "stance")
KINDS = ("manualMods", "utilityMods", "arcanes", "stances")
# These arrays cross the AstrBot bridge on every edit. See the named projection
# in the view for the corresponding labels. Engine paths stay on the server.
MAX_PICKER_BYTES = 780_000
PROGENITOR_TYPES = {
    "DT_FIRE": "火焰",
    "DT_FREEZE": "冰冻",
    "DT_ELECTRICITY": "电击",
    "DT_POISON": "毒素",
    "DT_IMPACT": "冲击",
    "DT_MAGNETIC": "磁力",
    "DT_RADIATION": "辐射",
}


def progenitor_title(key, lang):
    tc, en = {
        "DT_FIRE": ("火焰", "Heat"),
        "DT_FREEZE": ("冰凍", "Cold"),
        "DT_ELECTRICITY": ("電擊", "Electricity"),
        "DT_POISON": ("毒素", "Toxin"),
        "DT_IMPACT": ("衝擊", "Impact"),
        "DT_MAGNETIC": ("磁力", "Magnetic"),
        "DT_RADIATION": ("輻射", "Radiation"),
    }[key]
    return {"tc": tc, "en": en}.get(lang, PROGENITOR_TYPES[key])


def _text(value, limit=72):
    if not isinstance(value, str):
        return ""
    text = re.sub(r"<[^>]{0,120}>|\[[A-Z_]+\]", "", value)
    return " ".join(text.split())[:limit]


def _label(row):
    en = _text(row.get("nameEn"))
    zh = _text(row.get("nameZh")) or en
    return [zh, en if en != zh else ""]


def _ordered(rows):
    return sorted(
        (row for row in rows if row.get("path") and (row.get("nameEn") or row.get("nameZh"))),
        key=lambda row: (*_label(row), row["path"]),
    )


def _path(value):
    return (value or "").rstrip("/").casefold()


def _fits_weapon(row, ancestry, tags):
    required = row.get("compatibilityTags") or ()
    return (
        (not row.get("compatibility") or _path(row["compatibility"]) in ancestry)
        and (not required or any(t.casefold() in tags for t in required))
        and not any(t.casefold() in tags for t in row.get("incompatibilityTags") or ())
    )


def _fits(kind, row, weapon, ancestry, tags):
    slot = weapon["slot"]
    special = weapon.get("specialSlots") or {}
    if kind == "stance":
        return (
            slot == "melee"
            and not (special.get("stance") or {}).get("locked")
            and (row.get("compatTag") or "").casefold() in tags
        )
    if kind == "exilus":
        if slot != row.get("slotKind") or not special.get("exilus"):
            return False
        if not row.get("catalogJoined"):
            return slot == "melee" and row.get("sourceKind") == "tennokai"
    if kind == "arcanes":
        if row["path"] == PLATED_ROUND and weapon["path"] in BATTERY_PRIMARIES:
            return False
        if row.get("equipmentType") == "Kitgun Arcane" and not (
            weapon.get("kitgunParts") or any("modular" in name for name in ancestry)
        ):
            return False
        if (
            slot == "arch_gun"
            and row["path"].startswith("/Lotus/Upgrades/CosmeticEnhancers/")
            and _path(row.get("compatibility")) in ARCHGUN_BASES
        ):
            return True
    return _fits_weapon(row, ancestry, tags)


def _effect_lines(option):
    """Preserve individual effects, triggers and the engine's known limitations."""

    def clean(value):
        plain = _text(value, 220).replace("。：", "：")
        # Debug filenames and script entry points do not describe a gameplay effect.
        plain = re.sub(r"脚本入口\s+\S+?\.lua::\w+（事件语义尚未验证）", "额外脚本效果", plain)
        return plain

    result = []
    for detail in option.get("details") or ():
        if not isinstance(detail, dict) or not (label := clean(detail.get("text"))):
            continue
        cause = clean(detail.get("calculation"))
        modeled = detail.get("modeled")
        result.append([label, cause, modeled if type(modeled) is bool else None])
    if not result and (description := clean(option.get("description"))):
        result.append([description, "", None])
    return result


def _effects(weapon):
    return {
        choice["id"]: _effect_lines(choice)
        for tier in weapon.get("incarnon") or ()
        if tier.get("selectable")
        for choice in tier.get("options") or ()
        if choice.get("id")
    }


def _evolutions(weapon):
    choices = {}
    for tier in weapon.get("incarnon") or ():
        if not tier.get("selectable"):
            continue
        options = [
            [v["id"], _text(v.get("label"), 32), v.get("complete") is True]
            for v in tier["options"]
            if v.get("id")
        ]
        if options:
            choices["tier" + str(tier["tier"])] = [tier.get("recommended"), options]
    return choices


def _mode(row):
    trigger = (row.get("trigger") or "").split("/")[-1].removeprefix("Loadout_Trigger")
    mode = (
        "incarnon" if row.get("isIncarnonForm") else "alt" if row.get("isAlternateFire") else "main"
    )
    return [row["index"], mode, _text(trigger, 24)]


def _arcane_controls(row):
    controls = row.get("stateControls") or {}
    maximum = controls.get("forceStacks")
    if controls.get("force") is True and type(maximum) is int and 1 <= maximum <= 10_000:
        return {
            "max": maximum,
            "label": _text(controls.get("stackLabel"), 24),
            "note": _text(controls.get("note"), 110),
        }
    return None


def _allowed(row, group):
    if type(row.get("maxRank")) is not int or not 0 <= row["maxRank"] <= 100:
        return False
    if group == "arcanes":
        if row.get("path") == engine_scope.INFLUENCE:
            return (
                row.get("slotKind") == "weapon"
                and row.get("scoreExcluded") is True
                and (row.get("stateControls") or {}).get("model") == "formation"
            )
        return (
            row.get("slotKind") == "weapon"
            and row.get("complete") is True
            and (row.get("stateControls") or {}).get("model") != "unmodelled"
        )
    return True


def _picker_candidates(entries):
    """Index required base paths once. Special-slot overrides still run through _fits."""
    buckets = {}
    for index, (kind, row) in enumerate(entries):
        # Stances, unjoined Tennokai and archgun arcanes can ignore a base
        # requirement. Never suppress those rows in the candidate index.
        base = row.get("compatibility")
        if kind in ("arcanes", "stance") or (kind == "exilus" and not row.get("catalogJoined")):
            base = None
        buckets.setdefault(_path(base) if base else None, []).append((index, kind, row))
    return buckets


def _build_pool(buckets, weapon):
    tags = {t.casefold() for t in weapon.get("compatTags") or ()}
    ancestry = {_path(p) for p in [weapon["path"], *(weapon.get("ancestry") or ())]}
    pool = {name: [] for name in SECTIONS}
    for base in (None, *ancestry):
        for index, kind, row in buckets.get(base, ()):
            if _fits(kind, row, weapon, ancestry, tags):
                pool[kind].append(index)
    # Engine positions are part of signed, long-lived snapshots. Restore the
    # original ordering regardless of the hash order of the ancestry set.
    for indices in pool.values():
        indices.sort()
    return pool


@dataclass(frozen=True)
class Catalog:
    book: dict
    weapons: tuple[str, ...]
    targets: tuple[str, ...]
    paths: tuple[str, ...]
    signature: str
    arcane_controls: dict
    effects: dict
    elements: dict
    reviewed: dict[tuple[str, int], studio_entries.Entry]
    rivens: dict
    slot_polarities: tuple[tuple[str | None, ...], ...]

    @cached_property
    def _pickers(self):
        # Lives only as long as this exact catalog. Limit retained projections to
        # the three UI languages, even if a user repeatedly swaps language packs.
        return TTLCache(maxsize=3)

    async def picker(self, lang, engine):
        """Share public labels, never a mutable view, command, or conversation."""
        key = json.dumps(
            [
                lang,
                i18n.registry().revision,
                engine.get("engineFingerprint"),
                engine.get("buildLabel"),
            ]
        )

        async def prepare():
            return await asyncio.to_thread(_encode_picker, self, lang, engine)

        encoded = await self._pickers.get_or_fetch(key, 600, prepare)
        return await asyncio.to_thread(_decode_picker, encoded)

    def caption(self, group, index, lang):
        entry = self.reviewed.get((group, index))
        if entry:
            return entry.label(lang)
        row = self.book[group][index]
        if lang == "en":
            return row[1] or row[0]
        paths = {"items": self.paths, "targets": self.targets, "weapons": self.weapons}[group]
        return _localized_title(group, paths[index], row, lang)

    @cached_property
    def _item_indices(self):
        return {path: i for i, path in enumerate(self.paths)}

    def item_caption(self, path, lang):
        index = self._item_indices.get(path)
        if index is None:
            raise ValueError("配装物品不在当前目录中。")
        return self.caption("items", index, lang)

    def pool(self, weapon):
        return self.book["pools"][self.book["weapons"][weapon][4]]

    def locate(self, weapon, section, path):
        return next(i for i in self.pool(weapon)[section] if self.paths[i] == path)


def _hybrid_name(key, english):
    """The two Dark Split-Sword forms share a single game asset, not two translations."""
    base, _, suffix = key.partition("#")
    if base != "/lotus/weapons/tenno/melee/swords/darksword/darksworddaggerhybridweapon":
        return ""
    category = {"dualswords": "DualSwordsCategoryName", "heavyblade": "AxesCategoryName"}.get(
        suffix
    )
    if not category:
        return ""
    token = "/Lotus/Language/Items/" + category
    weapon_en = term("asset:" + base, "name", "en")
    category_en = language_term(token, "en")
    if weapon_en.resolved_locale != "en" or category_en.resolved_locale != "en":
        return ""
    expected = f"{weapon_en.text} ({category_en.text.replace(' ', '')})"
    if (
        expected.casefold() != english.casefold()
        or category_en.text.replace(" ", "").casefold() != suffix
    ):
        return ""
    weapon = term("asset:" + base, "name", "tc")
    form = language_term(token, "tc")
    if weapon.resolved_locale == form.resolved_locale == "tc":
        return f"{weapon.text} · {form.text}形態"
    return ""


@lru_cache(maxsize=1)
def _studio_names():
    # 固定快照中按资源路径查到的 45.0.3 三语名称，覆盖旧索引漏项和旧译名。
    return json.loads(Path(__file__).with_name("studio_names.json").read_bytes())


def _entry_name(path, row, lang):
    """按资源路径与英文名核对。未确认的对象保留引擎原名。"""
    original, english = row[:2]
    fallback = (english or original) if lang == "tc" else original
    key = _path(path)
    if not key.startswith("/lotus/"):
        return fallback
    if lang == "tc" and "#" in key:
        return _hybrid_name(key, english) or fallback
    if lang in ("zh", "tc") and (record := _studio_names().get(key)):
        en, zh, tc = record
        if en.casefold() != (english or original).casefold():
            return fallback
        return tc if lang == "tc" else zh
    label = term("asset:" + key, "name", lang)
    if label.resolved_locale != lang:
        return fallback
    text = _text(label.text)
    if not text or text == original:
        return original
    # A catalog from another game build can reuse a path with a different English label.
    paired = term("asset:" + key, "name", "en")
    if _text(paired.text).casefold() != (english or original).casefold():
        return fallback
    return text


def _localized_title(group, path, row, lang):
    if group == "items" and (record := for_picker(path, row[1] or row[0])):
        return {"zh": record.zh, "tc": record.tc}.get(lang, row[0])
    title = _entry_name(path, row, lang)
    if group != "items":
        return title
    try:
        client = _studio_effects()["names"].get(_path(path))
    except (OSError, ValueError, KeyError):
        client = None
    if client and client[1].casefold() == (row[1] or row[0]).casefold():
        title = client[2 if lang == "tc" else 0]
    if lang == "tc" and title == row[1]:
        title = _text(picker_title(path, row[1], lang)) or title
    return title


def display_book(cat, lang, *, reviewed_only=False):
    """仅复制更名的展示行。请求、索引、词条排序和签名始终基于原目录。"""
    if lang not in ("zh", "tc", "en"):
        return cat.book
    book, aliases, guide = dict(cat.book), {}, {}
    reviewed = getattr(cat, "reviewed", {})
    for key, paths in (("weapons", cat.weapons), ("items", cat.paths), ("targets", cat.targets)):
        rows = cat.book[key]
        for i, (path, row) in enumerate(zip(paths, rows, strict=True)):
            if entry := reviewed.get((key, i)):
                title = entry.label(lang)
                guide.setdefault(key, {})[i] = entry.project(path)
                aliases.setdefault(key, {})[i] = entry.aliases(row[0], title)
            elif reviewed_only:
                continue
            elif key == "items" and (record := for_picker(path, row[1] or row[0])):
                # The browser indexes the alias string alongside the two visible name fields.
                title = {"zh": record.zh, "tc": record.tc}.get(lang, row[0])
                aliases.setdefault(key, {})[i] = " ".join(
                    dict.fromkeys(s for s in (row[0], *record.names()) if s not in (title, row[1]))
                )
            elif lang == "en":
                title = row[0]
            else:
                title = _localized_title(key, path, row, lang)
                if title != row[0]:
                    aliases.setdefault(key, {})[i] = row[0]
            if title != row[0]:
                if book[key] is rows:
                    book[key] = list(rows)
                book[key][i] = [title, *row[1:]]
    if not aliases:
        return cat.book
    book["aliases"] = aliases
    if guide:
        book["guide"] = guide
    if _picker_size(book, cat.effects, cat.arcane_controls, cat.elements) > MAX_PICKER_BYTES:
        # Prefer the visibility rules to optional aliases near the bridge size limit.
        if guide and not reviewed_only:
            return display_book(cat, lang, reviewed_only=True)
        return cat.book
    return book


@lru_cache(maxsize=1)
def _studio_effects():
    # Compiled by prototypes/compile_studio_effects.py. No export downloads in a session.
    raw = Path(__file__).with_name("studio_effects.json").read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != "91a8b57752087abd2cf8e114e8f8a4add99f6b98a66d145b39ed4431870b13d8"
    ):
        raise ValueError("Unrecognized Studio effects catalog")
    return json.loads(raw)


def _rank_effects(cat, lang, engine=None):
    """Only expose the active locale, indexed by picker ID. Never join by name alone."""
    try:
        column = {"zh": 2, "en": 3, "tc": 4}[lang]
        source = _studio_effects()["items"]
    except (OSError, ValueError, KeyError):
        return {}
    result = {}
    for idx, (path, row) in enumerate(zip(cat.paths, cat.book["items"], strict=True)):
        # Earlier builds implement a different pair of buffs under the same path.
        if _path(path) == _path(engine_scope.CHIPFLIP) and not engine_scope.radial_option(engine):
            continue
        entry = source.get(_path(path))
        if entry and entry[0].casefold() == (row[1] or row[0]).casefold() and entry[1] == row[2]:
            result[idx] = entry[column]
    return result


def _passive_effects(cat, lang, engine):
    if not engine_scope.radial_option(engine):
        return {}
    try:
        column = {"zh": 1, "en": 2, "tc": 3}[lang]
        source = _studio_effects()["passives"]
    except (OSError, ValueError, KeyError):
        return {}
    return {
        i: card[column]
        for i, (path, row) in enumerate(zip(cat.weapons, cat.book["weapons"], strict=True))
        if (card := source.get(_path(path))) and card[0].casefold() == (row[1] or row[0]).casefold()
    }


def picker_book(cat, lang, engine=None):
    """Optional effect vocabulary stays separate from aliases and engine input."""
    book = display_book(cat, lang)
    terms, notes, rules = {}, {}, {}
    index_available = True
    for i, (path, row) in enumerate(zip(cat.paths, cat.book["items"], strict=True)):
        english = row[1] or row[0]
        if hint := picker_model_hint(path, english, lang, engine):
            rules[i] = hint
        if not index_available:
            continue
        try:
            extra, effect = picker_info(path, english, lang)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            # A broken optional search index must not block the loadout editor.
            index_available = False
            continue
        if extra:
            terms[i] = extra
        if effect and not row[5]:
            notes[i] = effect
    # Prefer model corrections if a large future engine build leaves little room.
    expanded = dict(book)
    casts = picker_notices(cat.weapons, lang, engine)
    effects = _rank_effects(cat, lang, engine)
    for key, values in (
        ("mechanics", measured_picker(cat, engine)),
        ("casts", casts),
        ("hints", rules),
        ("terms", terms),
        ("hints", notes | rules),
        ("rivenRules", studio_rivens.picker_rules(cat, engine)),
        ("passiveEffects", _passive_effects(cat, lang, engine)),
        ("modEffects", effects),
        ("research", studio_research.observations(cat, effects, lang, engine)),
    ):
        if not values or (key == "research" and "modEffects" not in expanded):
            continue
        candidate = dict(expanded, **{key: values})
        if (
            _picker_size(candidate, cat.effects, cat.arcane_controls, cat.elements)
            <= MAX_PICKER_BYTES
        ):
            expanded = candidate
    return expanded


def _picker_size(book, effects, controls, elements, *, encoded=None):
    public = encoded or json.dumps(book, ensure_ascii=False, allow_nan=False).encode()
    return len(public) + len(
        json.dumps([effects, controls, elements], ensure_ascii=False, allow_nan=False).encode()
    )


def _encode_picker(cat, lang, engine):
    book = picker_book(cat, lang, engine)
    return json.dumps(book, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _decode_picker(encoded):
    """Restore Python's integer indices. Evolution tiers deliberately use string keys."""
    book = json.loads(encoded)
    for name in ("guide", "aliases"):
        groups = book.get(name, {})
        for group, values in groups.items():
            groups[group] = {int(i): value for i, value in values.items()}
    for name in ("terms", "hints", "modEffects", "passiveEffects", "research"):
        if name in book:
            book[name] = {int(i): value for i, value in book[name].items()}
    return book


def _equipped_physical(weapons, entries):
    """Read the weapon-only addition from the same MOD records as the solver."""
    targets = {path: i for i, path in enumerate(weapons)}
    result = {}
    for idx, (section, item) in enumerate(entries):
        if section != "mods":
            continue
        physical = [
            row
            for row in item.get("effects") or ()
            if row.get("upgradeType") == "WEAPON_PERCENT_BASE_DAMAGE_ADDED"
            and row.get("operation") == "STACKING_MULTIPLY"
            and row.get("damageType") in ("DT_IMPACT", "DT_PUNCTURE", "DT_SLASH")
        ]
        for extra in physical:
            weapon = targets.get(extra.get("validType"))
            if weapon is None:
                continue
            base = [
                row.get("valuePerRank")
                for row in physical
                if not row.get("validType") and row["damageType"] == extra["damageType"]
            ]
            if len(base) != 1:
                continue
            step, addition = base[0], extra.get("valuePerRank")
            if not all(type(v) in (float, int) and 0 < v <= 10 for v in (step, addition)):
                continue
            # Preserve the localized label. Bind only to the matching ranked
            # value, never a secondary stat such as melee damage or duration.
            result.setdefault(weapon, {}).setdefault(idx, []).append(
                [round(step * 100, 4), round((step + addition) * 100, 4)]
            )
    return result


def build_catalog(raw):
    if raw.get("schemaVersion") != 3:
        raise ValueError("当前引擎目录版本不支持选卡。")
    reviewed = {}

    def review(group, index, row):
        if entry := studio_entries.identify(group, row):
            reviewed[group, index] = entry

    entries, families, cards = [], {}, []
    ordinary = {row["path"]: row for row in raw["manualMods"]}
    for section, kind in zip(SECTIONS, KINDS, strict=True):
        for row in _ordered(raw.get(kind, ())):
            if not _allowed(row, section):
                continue
            source = ordinary.get(row["path"], row)
            family = source.get("modFamily") or row["path"]
            if section == "mods":
                review("items", len(cards), row)
            entries.append((section, row))
            cards.append(
                [
                    *_label(row),
                    row["maxRank"],
                    families.setdefault(family, len(families)),
                    _text(source.get("category") or section, 22),
                    _text(source.get("description"), 84),
                ]
            )
    weapons, paths, pools, indices, evolutions = [], [], [], {}, {}
    slot_polarities = []
    effects, elements = {}, {}
    candidates_by_base = _picker_candidates(entries)
    for w in _ordered(raw["weapons"]):
        if (
            not w.get("available")
            or not w.get("buildAvailable")
            or w.get("hiddenFromBuildPicker")
            or not w.get("slot")
        ):
            continue
        modes = [
            _mode(m) for m in w["fireModes"] if m.get("available") and type(m.get("index")) is int
        ]
        if not modes:
            continue
        pool = _build_pool(candidates_by_base, w)
        signature = tuple(tuple(ids) for ids in pool.values())
        if signature not in indices:
            indices[signature] = len(pools)
            pools.append(pool)
        if evo := _evolutions(w):
            evolutions[str(len(weapons))] = evo
            effects[str(len(weapons))] = _effects(w)
        if candidates := w.get("innateElementCandidates"):
            elements[str(len(weapons))] = [key for key in candidates if key in PROGENITOR_TYPES]
        limit = ((w.get("specialSlots") or {}).get("weaponArcane") or {}).get("limit", 1)
        review("weapons", len(weapons), w)
        weapons.append(
            [*_label(w), w["weaponType"], modes, indices[signature], min(2, limit), w["slot"]]
        )
        paths.append(w["path"])
        # Keep the ordinary slots server-side, in the same order as the picker.
        slot_polarities.append(tuple((w.get("polarities") or [None] * 8)[:8]))
    targets, enemies = [], []
    for e in _ordered(raw["enemies"]):
        if not e.get("complete") or not e.get("scalingSupported"):
            continue
        level = e.get("baseLevel") or 1
        if type(level) not in (float, int) or not math.isfinite(level) or not 0 <= level <= 9999:
            continue
        review("targets", len(enemies), e)
        enemies.append([*_label(e), _text(e.get("faction"), 24), int(level)])
        targets.append(e["path"])
    ids = tuple(row["path"] for _, row in entries)
    if not (weapons and targets and cards):
        raise ValueError("引擎的配装目录不完整。")
    book = {
        "weapons": weapons,
        "targets": enemies,
        "items": cards,
        "pools": pools,
        "evo": evolutions,
    }
    if engine_scope.advertises_v20(raw) and (equipped := _equipped_physical(paths, entries)):
        book["equippedPhysical"] = equipped
    public = json.dumps(book, ensure_ascii=False, allow_nan=False).encode()
    # Bind index references to the exact engine order, including indistinguishable translations.
    digest = hashlib.sha256(public)
    digest.update(json.dumps([paths, targets, ids], ensure_ascii=False).encode())
    controls = {
        str(i): state
        for i, (kind, row) in enumerate(entries)
        if kind == "arcanes" and (state := _arcane_controls(row))
    }
    if _picker_size(book, effects, controls, elements, encoded=public) > MAX_PICKER_BYTES:
        raise ValueError("当前配装目录过大。")
    return Catalog(
        book,
        tuple(paths),
        tuple(targets),
        ids,
        digest.hexdigest(),
        controls,
        effects,
        elements,
        reviewed,
        studio_rivens.rules(raw, paths),
        tuple(slot_polarities),
    )


@de.portable_operation
async def get_catalog(host, port, expected):
    identity = de.current_portable_identity()
    if identity.fields() != expected:
        raise de.EngineVersionMismatch("引擎已切换，请重新发送伤害指令。")
    service = host.damage_engine
    cache = getattr(host, "_studio_catalog", None)
    if cache is None:
        host._studio_catalog = cache = TTLCache(maxsize=2)

    async def fetch():
        raw = await de.portable_request(port, "/api/catalog", timeout=8)
        if raw.get("buildLabel") != identity.data_version:
            raise de.EngineVersionMismatch("引擎目录版本不一致。")
        model = engine_scope.verified_model(expected)
        if model in engine_scope.COMPANION_BUILDS:
            # New feature declarations must agree with the authenticated identity.
            # A new build cannot enable a physics model via a self-reported flag.
            health = await de.portable_request(port, "/api/health", timeout=2)
            de.EngineService._validate_portable_health(health, identity, require_fingerprint=True)
            if not all(
                engine_scope.advertises_v19(row)
                and engine_scope.advertises_v20(row) == (model in engine_scope.FAMILY_BUILDS)
                and ("contactDefenseV1" in row["capabilities"])
                == (model in engine_scope.CONTACT_BUILDS)
                and ("measuredU45V1" in row["capabilities"]) == (model in engine_scope.MIXED_BUILDS)
                and ("damagePoolsV1" in row["capabilities"]) == (model in engine_scope.POOL_BUILDS)
                and ("xataDirectV1" in row["capabilities"])
                == (model in engine_scope.UNIFIED_BUILDS)
                and ("xataFormationV1" in row["capabilities"])
                == (model in engine_scope.REPLAY_BUILDS)
                and ("chargeAimV1" in row["capabilities"])
                == (model == engine_scope.CHARGE_AIM_FINGERPRINT)
                and ("analysisReplayV1" in row["capabilities"])
                == (model in engine_scope.REPLAY_BUILDS)
                for row in (health, raw)
            ):
                raise de.EngineVersionMismatch("试算引擎与目录声明的功能不一致。")
        return await asyncio.to_thread(build_catalog, raw)

    key = de.portable_replay_fingerprint(
        {"port": de.portable_endpoint_key(port), "generation": service.portable_generation}
    )
    return await cache.get_or_fetch(key, 600, fetch)
