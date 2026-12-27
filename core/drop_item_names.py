"""Localized reward labels. Keep drop counts separate from recipe batch sizes."""

from __future__ import annotations

import re
from collections import defaultdict
from functools import lru_cache

from .drop_terms import ITEM_LABELS, drop_locales
from .game_terms import tc_name_pairs

# The public drop table abbreviates these names. Only bind the complete noun.
_ALIASES = {
    "ducats": "orokin ducats",
    "universal medallions": "universal medallion",
    "keratinos blade": "keratinos blades",
    "arbiter of hexis sigil": "arbiters of hexis sigil",
    "simaris research console": "simaris research replica console",
    "simaris offerings console": "simaris offerings replica console",
    "the perrin sequence stencil": "perrin sequence stencil",
}
# Rows have different acquisition channels. Retain a distinct label for each.
_RELIC_PACKS = {
    "relic pack (3 x random void relics)": "",
    "syndicate relic pack (3 x random void relics)": "syndicate",
    "syndicate void relic pack (3 x random void relics)": "conclave",
}
_QUANTITY = re.compile(r"([1-9]\d*)x (.+)")
_BATCH = re.compile(r"(.+) (?:x([1-9]\d*)|\(x([1-9]\d*)\))")
_ENDO = re.compile(r"([\d,]+) endo")


@lru_cache(maxsize=1)
def _bindings():
    source = drop_locales()["terms"].copy()
    recipes = source.pop("Items/BlueprintAndItem"), source.pop("Items/LargeBatchBlueprintAndItem")
    terms = {row[0].casefold(): row for row in source.values()}
    for key, row in source.items():
        if key.startswith("Titles/") or key.startswith("ShipDecorations/LisetProp"):
            stem = row[0].casefold().removesuffix(" honoria").removesuffix(" decoration")
            terms.setdefault(stem, row)
    return terms, recipes


def _noun(key, lang, *, recipe=False):
    if label := ITEM_LABELS.get(key):
        return label.tc if lang == "tc" else label.zh
    terms, _ = _bindings()
    column = 2 if lang == "tc" else 1
    if key == "voidrig necramech" and recipe:
        name, kind = terms["voidrig"][column], terms["necramech"][column]
        return f"{kind} {name}" if lang == "tc" else name + kind
    if row := terms.get(_ALIASES.get(key, key)):
        # Gaze also names an emote and a skill. The pinned barrel belongs only
        # to the blueprint sold by Zuud.
        if key != "gaze" or recipe:
            return row[column]
    if lang == "tc":
        # Use the active locale view at lookup time. No persistent cache across
        # installs, removals or replacements of a TC pack.
        names = {tc for tc, en in tc_name_pairs(key) if en.casefold() == key}
        if len(names) == 1:
            return names.pop()
    return ""


def blueprint_results(items, english, chinese):
    """Match a blueprint's output on one asset path. Drop-table aliases can be abbreviations."""
    wanted = {key.removesuffix(" blueprint") for key in items if key.endswith(" blueprint")}
    candidates = defaultdict(set)
    for path, name in english.items():
        if not isinstance(name, str):
            continue
        base = name.removeprefix("<ARCHWING> ").strip().casefold()
        if base not in wanted or not isinstance(title := chinese.get(path), str):
            continue
        title = title.removeprefix("<ARCHWING> ").strip()
        if title and not re.search(r"[<>|\n]", title):
            candidates[base].add(title)
    return {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1}


def localized_reward(key, lang, *, recipes=None):
    """Compose only known pieces. An ambiguous base keeps the complete old fallback."""
    if lang not in ("zh", "tc"):
        return ""
    amount = ""
    if match := _QUANTITY.fullmatch(key):
        amount, key = match[1] + "× ", match[2]
    if key in ("omni forma*", "umbra forma*"):
        return amount + _noun(key[:-1], lang) + "*"
    if key == "vosfor cache (200x)":
        return amount + _noun("vosfor cache", lang) + "（200×）"
    if key in _RELIC_PACKS:
        qualifier = _RELIC_PACKS[key]
        prefix = _noun(qualifier, lang) + " · " if qualifier else ""
        contents = _noun("random", lang) + _noun("void relic", lang)
        return prefix + _noun("relic pack", lang) + f"（{contents} ×3）"
    if match := _ENDO.fullmatch(key):
        return amount + match[1] + " " + _noun("endo", lang)
    if key.endswith(" blueprint") and key not in ITEM_LABELS:
        base = key.removesuffix(" blueprint")
        batch = ""
        if match := _BATCH.fullmatch(base):
            base, batch = match[1], match[2] or match[3]
        name = _noun(base, lang, recipe=True)
        if not name and lang == "zh" and recipes:
            name = recipes.get(base)
        if not name:
            return ""
        _, templates = _bindings()
        template = templates[bool(batch)][2 if lang == "tc" else 1]
        return amount + template.replace("|ITEM|", name).replace("|NUM|", batch)
    name = _noun(key, lang)
    return amount + name if name else ""
