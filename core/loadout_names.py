"""配卡装备与应感进化的三语名称索引；查找不依赖当前显示语言。"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

if __package__:
    from . import matching, paths
else:
    import matching
    import paths


@lru_cache(maxsize=1)
def catalog():
    return paths.load_json(paths.PKG_DATA / "de/loadout_tc_names.json")


@lru_cache(maxsize=4)
def _names(kind):
    aliases = defaultdict(set)
    records = {}
    riven = matching.riven_tc_names() if kind == "weapons" else {}
    for name, tc, zh in catalog().get(kind, ()):
        tc = tc or riven.get(name, "")
        for label in (name, tc, zh):
            if label:
                aliases[matching.normalize(label)].add(name)
        records.setdefault(name, {"name": name, "tc": tc or name, "zh": zh or name})
    if kind in {"mods", "evolutions"}:
        key = "mod_aliases" if kind == "mods" else "evolution_aliases"
        for name, labels in catalog().get(key, {}).items():
            for label in labels:
                aliases[matching.normalize(label)].add(name)
    if kind == "weapons":
        for name, path in catalog().get("weapon_paths", {}).items():
            records[name]["uniqueName"] = path
    if kind == "arcanes":
        for name, maximum in catalog().get("arcane_ranks", {}).items():
            records[name]["max_rank"] = maximum
    for name, tc in riven.items():
        aliases[matching.normalize(tc)].add(name)
        aliases[matching.normalize(name)].add(name)
        records.setdefault(name, {"name": name, "tc": tc, "zh": name})
    return {key: tuple(sorted(ids)) for key, ids in aliases.items()}, records


def candidates(kind, text, *, variants=True):
    if not isinstance(text, str) or not text:
        return ()
    index = _names(kind)[0]
    exact = index.get(matching.normalize(text))
    if exact or not variants or kind != "weapons":
        return exact or ()
    return tuple(
        sorted(
            {name for form in matching.expand_variants(text)[1:] for name in index.get(form, ())}
        )
    )


def record(kind, text):
    ids = candidates(kind, text)
    return _names(kind)[1][ids[0]] if len(ids) == 1 else None


def by_id(kind, name):
    return _names(kind)[1].get(name)


def display_name(name):
    """从已确认的英文身份取官繁显示名。"""
    for kind in ("weapons", "mods", "arcanes", "evolutions"):
        if row := _names(kind)[1].get(name):
            return row["tc"]
    return None


def observed_mod(name):
    row = _names("mods")[1][name]
    base, maximum, compat = catalog()["mod_ranks"].get(name, (None, None, None))
    return {
        **row,
        "base_drain": base,
        "max_rank": maximum,
        "compat": compat,
        "calculable": False,
        "name_only": True,
    }
