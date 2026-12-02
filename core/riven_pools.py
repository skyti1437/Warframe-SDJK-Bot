# -*- coding: utf-8 -*-
"""紫卡**词条池**：按武器判断哪些词条刷得出（「词条范围」指令的过滤层）。

数据表 `core/data/de/riven_pools.json` 由 `scripts/build_riven_pools.py` 从 DE 官方
Public Export、warframe-public-export-plus（MIT）和 WM 挂单抽样生成。判据如下。

1. **职业池**（`class_pools`）：DE 官方现行紫卡模板的词条清单；每个词条能否正 / 负、限制条件
   （DamageTypes / NotSentinel / NotGrimoire）；`_BASE` 该列为 None 的不列（拿不到基值画不出区间）。
2. **DE 规则排除**（`derived_for`）：守护武器 / 魔典按限制条件排除；没有 PROJECTILE 标签的
   不出弹道速度。
3. **物理三项**（冲击 / 穿刺 / 切割）按 DE 的 ``DamageTypes`` 限制：武器该伤害占比 ≤25% 不列
   （与 Wiki 和 riven-roll 一致）。WM 挂单抽样可覆盖此规则。
4. **我方抽样**（`survey`）：见过 ⇒ 照列（实证压过规则，含物理三项）；没见过 ⇒ 标「?」照列，注明样本时间。
   物理词条按家族覆盖占比筛选。样本偏少的方向保留「?」。
"""

from __future__ import annotations

import math
import re
from typing import Optional

from . import paths
from .damage_calc import _SKIP_TYPES, panel_damage, playable_weapon_rows
from .riven_analysis import _BASE, _CLASS_IDX

POOLS_NAME = "de/riven_pools.json"

# 物理三词条（我方 id）——wfsim `PHYSICAL` 的对应
PHYSICAL_STATS = ("impact_damage", "puncture_damage", "slash_damage")

# 武器「守护」类别（weapons_stats.json 的 category）
_SENTINEL_CAT = "sentinel"


@paths.table_index("weapons_stats.json")
def _load_weapons(raw: dict) -> dict:
    """武器伤害数据按英文名索引，条目与伤害计算器共享。"""
    idx: dict[str, list[dict]] = {}
    for weapon in raw.values():
        if isinstance(weapon, dict) and (name := _norm(weapon.get("name") or "")):
            idx.setdefault(name, []).append(weapon)
    return idx


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def class_pool(cls: str) -> dict:
    """该职业池：``{词条 id: {"bonus", "malus", "spliced", "buff_restr"?, "curse_restr"?}}``（副本）。

    2026-10-25 起由 `scripts/build_riven_pools.py` 从 DE 官方导出（现行词条清单）+ PEP（正负与限制）
    生成，已含 44.0.3 霰弹枪变焦、近战 9 个融合词条、近战「近战伤害」不出负面 —— 原先手工打的三处
    补丁（_POOL_EXTRA / _POOL_PATCH / _POOL_OVERRIDE）与新数据逐项一致，已删除。
    """
    pools = paths.table_section(paths.load_table(POOLS_NAME), "class_pools")
    limits = paths.table_section(pools, cls)
    if not limits:
        seed = paths.load_table(POOLS_NAME, root=paths.PKG_DATA)
        limits = paths.table_section(paths.table_section(seed, "class_pools"), cls)
    return {k: dict(v) for k, v in limits.items() if isinstance(v, dict)}


@paths.table_index(POOLS_NAME)
def _family_key_index(raw: dict) -> dict:
    """索引和家族证据来自同一版本，兼容 name: 前缀与大小写。"""
    return {
        k.lower(): v for k, v in paths.table_section(raw, "families").items() if isinstance(v, dict)
    }


def family_entry(family_root: str) -> dict:
    """家族证据行（按我方家族根查；查不到返回 {}）。"""
    if not family_root:
        return {}
    idx = _family_key_index()
    family_root = family_root.lower()
    return idx.get(family_root, idx.get(f"name:{family_root}", {}))


def family_members(en: str, index=None) -> tuple[str, list[str]]:
    """从本次查询的同一份官方谱系索引取得家族根与全部成员。"""
    from . import matching

    if index is None:
        index = matching.family_index_snapshot()
    root = matching.family_key(en, index)
    if not root:
        return "", [en] if en else []
    same = [name for name, family in index[0].items() if family == root]
    return root, (same or ([en] if en else []))


def _family_weapons(members: list[str]) -> list[dict]:
    """家族成员的伤害数据条目（成员英文名 → weapons_stats 条目）。"""
    idx = _load_weapons()
    out = []
    for m in members:
        out.extend(playable_weapon_rows(idx.get(_norm(m)) or []))
    return out


def _physical_shares(recs: list[dict]) -> Optional[dict[str, float]]:
    """家族内**任一形态**上每种物理伤害的最大占比（wfsim：取家族所有形态的并集）。"""
    best = {}
    for v in recs:
        attacks = (
            paths.table_section(a, "damage") for a in v.get("attacks") or () if isinstance(a, dict)
        )
        for dmg in (panel_damage(v), *attacks):
            tot = sum(
                x
                for k, x in dmg.items()
                if k != "total"
                and k.lower() not in _SKIP_TYPES
                and isinstance(x, (int, float))
                and math.isfinite(x)
                and x > 0
            )
            if tot <= 0:
                continue
            for k in ("impact", "puncture", "slash"):
                x = dmg.get(k) or 0
                share = x / tot if isinstance(x, (int, float)) and math.isfinite(x) else 0.0
                best[k] = max(best.get(k, 0.0), share)
    return best or None


def _flies(recs: list[dict]) -> bool:
    """家族内是否有会飞的弹道（弹道型段），或有伤害衰减段。

    wfsim 的两条判据：``shot_type == Projectile`` 的段算飞；**有伤害衰减也算** ——
    wiki 原文说投射物速度词条会整体移动衰减区间，所以霰弹枪也吃这个词条
    （Boar 保留 50% 到 25m，区间一动就有意义）。只看弹道型会把所有霰弹枪判成「不飞」。
    """
    for v in recs:
        for a in v.get("attacks") or []:
            if not isinstance(a, dict):
                continue
            if (a.get("shot_type") or "").strip().lower() == "projectile":
                return True
            if a.get("falloff"):
                return True
    return False


def derived_for(
    cls: str, family_root: str, members: list[str], *, positive: bool = True
) -> set[str]:
    """**按 DE 规则**排除的词条（不含物理三项，物理只进 `unconfirmed_for`）。

    2026-10-25 起按 DE 自己的限制条件判（`class_pools` 的 buff_restr / curse_restr）：
      · 守护武器（家族全员 SentinelWeapons）⇒ 排除带 ``NotSentinel`` 的词条（弹药上限 / 后坐力 / 变焦，
        近战的连击类、滑行暴击、处决伤害等）；
      · 魔典 ⇒ 排除带 ``NotGrimoire`` 的词条；
      · 没有 ``PROJECTILE`` 兼容标签 ⇒ 排除弹道速度（DE 的弹道速度词条要求该标签）。
    家族表里没有这些属性（武器数据缺失）时退回按 weapons_stats 推断。原「无弹药池不出弹药上限」
    是 wfsim 的推断，DE 规则里没有这条限制，已删除。
    """
    fam = family_entry(family_root)
    has_data = isinstance(fam.get("projectile"), bool)
    recs = [] if has_data else _family_weapons(members)
    sentinel = (
        bool(fam.get("sentinel"))
        if has_data
        else bool(recs) and all(_SENTINEL_CAT in (v.get("category") or "").lower() for v in recs)
    )
    grimoire = bool(fam.get("grimoire"))
    key = "buff_restr" if positive else "curse_restr"
    out: set[str] = set()
    for sid, lim in class_pool(cls).items():
        restr = set(lim.get(key) or [])
        if (sentinel and "NotSentinel" in restr) or (grimoire and "NotGrimoire" in restr):
            out.add(sid)
    projectile = fam.get("projectile") if has_data else (bool(recs) and _flies(recs))
    if not projectile and (has_data or recs):
        out.add("projectile_speed")
    return out


def _phys_shares_for(members: list[str], family_root: str = "") -> Optional[dict[str, float]]:
    """物理伤害占比：伤害计算器武器表优先（含各攻击段）；查不到用生成器补的 ``phys``
    （DE 官方导出 damagePerShot，猎犬武器等）；都没有返回 None。

    Zaw 打击部件 / 组合枪枪膛故意没有 phys：紫卡绑定的部件在官方数据里只有占位伤害，组装后的比例
    不能套 25% 规则（我方抽样 Sepfahn、Plague Kripath 三种物理词条都出现过）⇒ 返回 None、标「?」。"""
    recs = _family_weapons(members)
    if shares := _physical_shares(recs):
        return shares
    phys = family_entry(family_root).get("phys") if family_root else None
    if isinstance(phys, dict) and all(
        isinstance(phys.get(k), (int, float)) and 0 <= phys[k] <= 1
        for k in ("impact", "puncture", "slash")
    ):
        return phys
    return None


def physical_excluded(members: list[str], family_root: str = "") -> set[str]:
    """物理三项里**占比 ≤25%** 的（DE DamageTypes 限制；份额取家族内任一形态的最大值）。

    ★ 2026-11-10：原先武器表查不到（猎犬武器 Akaten 等）就返回空集 ⇒ 物理三项全部照列、也不标「?」
    （Akaten 是穿刺 150 + 切割 150，却列出了冲击）。现在先用生成器补的 ``phys``，仍没有才不排除，
    并由 `unconfirmed_for` 标「?」。
    """
    shares = _phys_shares_for(members, family_root)
    if shares is None:
        return set()
    return {sid for sid in PHYSICAL_STATS if shares.get(sid.split("_")[0], 0.0) <= 0.25}


def unconfirmed_for(cls: str, family_root: str, members: list[str]) -> set[str]:
    """**未确认**的词条（卡上标「?」）：物理三项无法按 25% 规则判断的武器（Zaw 打击部件、组合枪枪膛、
    没有伤害数据的）⇒ 照列并标「?」；我方抽样见过的照常确认。抽样没见过的另由 `survey_unseen` 合并。"""
    if _phys_shares_for(members, family_root) is not None:
        return set()
    seen = set(paths.table_section(family_entry(family_root), "survey").get("rollable") or [])
    return {sid for sid in PHYSICAL_STATS if sid not in seen}


def _physical_evidence(family_root: str, *, positive: bool) -> dict[str, bool]:
    from .riven_rating import physical_evidence

    return physical_evidence(family_root, positive=positive)


def excluded_for(
    cls: str, family_root: str, members: list[str], *, positive: bool = True
) -> set[str]:
    """该武器刷不出的词条：DE 规则排除；我方抽样**见过**的词条照列（实证压过规则）。

    缺少挂单样本的词条仍列出，通过 `survey_unseen` 标记为「?」。
    """
    out = {
        s
        for s in derived_for(cls, family_root, members, positive=positive)
        if s not in PHYSICAL_STATS
    }
    out |= physical_excluded(members, family_root)
    survey = paths.table_section(family_entry(family_root), "survey")
    out.difference_update(survey.get("rollable") or ())
    out.difference_update(_physical_evidence(family_root, positive=positive))
    return out


def survey_unseen(family_root: str) -> tuple[set, dict]:
    """我方 WM 挂单抽样里没见过的词条 ``(id 集合, {"surveyed": 日期, "n": 样本量})``。"""
    survey = paths.table_section(family_entry(family_root), "survey")
    ids = set(survey.get("never") or []) - set(survey.get("rollable") or [])
    return ids, {"surveyed": survey.get("surveyed") or "", "n": survey.get("n") or 0}


def available(
    cls: str,
    family_root: str,
    members: list[str],
    *,
    positive: bool,
) -> tuple[list[str], set[str]]:
    """该武器**可列**的词条：``(可用 id 列表, 未确认 id 集合)``。

    ``positive=True`` 取正面表、``False`` 取负面表。判据三层叠加：
      ① 职业池有这个词条（DE 导出池，另要求 `_BASE` 该列非 None ——
         拿不到基值就画不出区间）；
      ② 正负限制允许（`class_pools` 的 ``bonus`` / ``malus``）；
      ③ 不在 `excluded_for` 里。
    物理未确认项**照列**（由调用方标「?」）。
    """
    idx = _CLASS_IDX.get(cls)
    if idx is None:
        return [], set()
    excl = excluded_for(cls, family_root, members, positive=positive)
    unc = unconfirmed_for(cls, family_root, members) | survey_unseen(family_root)[0]
    evidence = _physical_evidence(family_root, positive=positive)
    other = _physical_evidence(family_root, positive=not positive)
    unc.update(
        sid
        for direction in (evidence, other)
        for sid, confirmed in direction.items()
        if not confirmed
    )
    unc.difference_update(sid for sid, confirmed in evidence.items() if confirmed)
    pool = class_pool(cls)
    out = []
    for sid, base in _BASE.items():
        if base[idx] is None:  # 该职业拿不到基值
            continue
        lim = pool.get(sid) or {}
        if lim.get("bonus" if positive else "malus") is not True:
            continue
        if sid in excl:
            continue
        out.append(sid)
    return out, unc
