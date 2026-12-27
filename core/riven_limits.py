# -*- coding: utf-8 -*-
"""将「词条范围」候选池投影到独立引擎词条编码。"""

from __future__ import annotations

from . import matching, paths, riven_analysis, riven_pools
from .portable_riven import GUN_CODES, MELEE_CODES
from .riven_rating import engine_stat_id

_CODES = GUN_CODES | MELEE_CODES
_PISTOL = "/Lotus/Weapons/Tenno/Pistol/LotusPistol"


def _code(sid, kind):
    return _CODES[engine_stat_id(sid, melee=kind == "melee")]


def _kind(weapon, entries):
    """保持 MOD 槽位类别与紫卡模板分离。"""
    kind = weapon.get("rivenType")
    if kind not in riven_analysis._CLASS_IDX:
        return None
    slot = weapon.get("slot")
    secondary = slot == "secondary" and _PISTOL in (weapon.get("ancestry") or ())
    if secondary and kind == "shotgun":
        kind = riven_analysis.weapon_class(kind, slot)
    if weapon.get("weaponType") != kind and not (
        (slot == weapon.get("weaponType") == "companion")
        or (secondary and kind == "pistol" and weapon.get("weaponType") == "shotgun")
    ):
        return None
    name = weapon.get("nameEn") or ""
    item = entries.get(name) or {}
    tag, group = item.get("riven_type") or "", item.get("group") or ""
    if item and not riven_analysis.class_estimated(tag, group):
        resolved = riven_analysis.kitgun_mode_class(
            name, riven_analysis.weapon_class(tag, group), tag
        )
        if resolved != kind:
            return None
    return kind


def project(weapons):
    """每个武器目录快照共用同一家族索引，同族变体复用词条池计算。"""
    index = matching.family_index_snapshot()
    entries = paths.table_section(paths.load_table("dispositions_rivenmirror.json"), "entries")
    cache = {}
    for weapon in weapons:
        kind = _kind(weapon, entries)
        if not kind:
            continue
        name = weapon.get("nameEn") or ""
        root, members = riven_pools.family_members(name, index)
        if not (
            name in entries
            or riven_pools.family_entry(root)
            or riven_pools._family_weapons(members)
        ):
            continue
        key = (kind, root, tuple(members))
        if key not in cache:
            pool = {"kind": kind}
            for positive, sign in ((True, "positive"), (False, "negative")):
                ids, unknown = riven_pools.available(kind, root, members, positive=positive)
                pool[sign] = sorted(_code(s, kind) for s in ids)
                pending = sorted(_code(s, kind) for s in ids if s in unknown)
                if pending:
                    pool[sign + "Unknown"] = pending
            cache[key] = pool
        pool = cache[key]
        special = riven_analysis.weapon_stat_multipliers(name)
        if special:
            pool = dict(pool, multipliers={_code(s, kind): v for s, v in special.items()})
        yield weapon, pool


def bases():
    """各紫卡类别满级（8 级）基础词条值（未乘倾向和洗练系数）。"""
    return {
        kind: {
            _code(sid, kind): base
            for sid in riven_pools.class_pool(kind)
            if (base := riven_analysis._base_value(sid, kind)) is not None
        }
        for kind in riven_analysis._CLASS_IDX
    }
