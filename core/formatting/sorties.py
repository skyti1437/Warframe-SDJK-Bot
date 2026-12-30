"""突击和执刑官猎杀。"""

from __future__ import annotations

import json
import re
from typing import Optional

from .. import i18n, paths
from ..game_terms import game_label, language_term
from ..ui_messages import ui
from ..card_document import DisplayRows

from .common import _left, _rarity_display, countdown, mission_cn
from .items import official_item_display


_MODIFIER_CN: dict[str, str] = {}


def _sortie_modifier_cn(name: str) -> str:
    """突击/执刑官限制条件中文名（覆盖 DE sortieData 全部 30 种 modifierTypes）。

    英文模式原样返回 DE 官方英文名。
    """
    if i18n.is_en():
        return name
    if not _MODIFIER_CN:
        _MODIFIER_CN.update(
            {
                # —— 敌人强化 ——
                "Energy Reduction": "能量上限降低",
                "Augmented Enemy Armor": "敌人护甲强化",
                "Enhanced Enemy Shields": "敌人护盾强化",
                "Enhanced Enemy Health": "敌人生命提升",
                "Enhanced Enemy Armor": "敌人护甲提升",
                "Enemy Shield Drain": "敌人护盾衰减",
                "Increased Enemy Damage": "敌人伤害提升",
                "Eximus Stronghold": "卓越者据点",
                "Eximus Strongholds": "卓越者据点",
                "Enemy Physical Enhancement: Impact": "敌人物理强化：冲击",
                "Enemy Physical Enhancement: Slash": "敌人物理强化：切割",
                "Enemy Physical Enhancement: Puncture": "敌人物理强化：穿刺",
                "Enemy Elemental Enhancement: Magnetic": "敌人元素强化：磁力",
                "Enemy Elemental Enhancement: Corrosive": "敌人元素强化：腐蚀",
                "Enemy Elemental Enhancement: Viral": "敌人元素强化：病毒",
                "Enemy Elemental Enhancement: Electricity": "敌人元素强化：电击",
                "Enemy Elemental Enhancement: Radiation": "敌人元素强化：辐射",
                "Enemy Elemental Enhancement: Gas": "敌人元素强化：毒气",
                "Enemy Elemental Enhancement: Heat": "敌人元素强化：火焰",
                "Enemy Elemental Enhancement: Blast": "敌人元素强化：爆炸",
                "Enemy Elemental Enhancement: Cold": "敌人元素强化：冰冻",
                "Enemy Elemental Enhancement: Toxin": "敌人元素强化：毒素",
                # —— 武器限制 ——
                "Weapon Restriction: Pistol Only": "武器限制：仅限手枪",
                "Weapon Restriction: Shotgun Only": "武器限制：仅限霰弹枪",
                "Weapon Restriction: Sniper Only": "武器限制：仅限狙击枪",
                "Weapon Restriction: Assault Rifle Only": "武器限制：仅限突击步枪",
                "Weapon Restriction: Melee Only": "武器限制：仅限近战",
                "Weapon Restriction: Bow Only": "武器限制：仅限弓",
                # —— 环境危害 ——
                "Environmental Hazard: Radiation Pockets": "环境危害：辐射区",
                "Environmental Hazard: Electromagnetic Anomalies": "环境危害：电磁异常区",
                "Environmental Hazard: Dense Fog": "环境危害：浓雾",
                "Environmental Hazard: Fire": "环境危害：火焰",
                "Environmental Effect: Cryogenic Leakage": "环境效应：低温泄漏",
                "Environmental Effect: Extreme Cold": "环境效应：极寒",
                # —— 旧版 / 别名 ——
                "Reduced Enemy Accuracy": "敌人命中率降低",
                "Void Electricity": "虚空电击",
                "Toxic Rain": "毒素之雨",
                "Magnetic Field": "磁场",
                "Corrosive Warfare": "腐蚀战",
                "Energy Overload": "能量过载",
                "Elemental Enhancement": "元素强化",
                "Weather Control": "天气控制",
                "Night Mode": "黑暗模式",
                "Kill Steal": "击杀窃取",
                "Machine Enemies": "机械敌人",
                "Bullet Attractor": "子弹吸引",
                "Viral Storms": "病毒风暴",
                "Overcharged Defenses": "防御过载",
                "Dense Atmosphere": "稠密大气",
                "Weapon Sharing": "武器共享",
                "Permanent Double Damage": "永久双倍伤害",
                "Low Gravity": "低重力",
                "High Voltage": "高压",
            }
        )
    return _MODIFIER_CN.get(name, name)


_SORTIE_REWARD_CACHE: Optional[dict] = None


def sortie_rewards() -> dict:
    """突击奖励表（tier -> 奖励项列表），来源 core/data/de/sortie_rewards.json。"""
    global _SORTIE_REWARD_CACHE
    if _SORTIE_REWARD_CACHE is None:
        try:
            p = paths.PKG_DATA / "de" / "sortie_rewards.json"
            _SORTIE_REWARD_CACHE = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _SORTIE_REWARD_CACHE = {}
    return _SORTIE_REWARD_CACHE


# DE 语言表里没给中文的通用奖励名（加成类 Store Item）
# DE Store Item 英文名 -> 官方简中名。
# 命名全部取自 DE 官方导出（ExportSortieRewards_zh / ExportResources_zh），
# 例如官方是「3 天经验值加成」而不是「经验值加成（3 天）」。
# 注意顺序：长串在前，避免短串先替换掉长串的前缀。
_REWARD_NAME_CN = {
    "Resource Drop Chance Booster Store Item": "3 天资源掉落几率加成",
    "Mod Drop Chance Booster Store Item": "3 天 Mod 掉落几率加成",
    "Resource Booster Store Item": "3 天资源数量加成",
    "Affinity Booster Store Item": "3 天经验值加成",
    "Credit Booster Store Item": "3 天现金加成",
    "Forma Blueprint": "Forma 蓝图",
    "Orokin Catalyst Blueprint": "奥罗金催化剂蓝图",
    "Orokin Reactor Blueprint": "奥罗金反应堆蓝图",
}

# 执刑官 code -> (碎片颜色, 官方物品名)。
# 官方叫**源力石**（``archoncrystalamar`` → 深红执刑官源力石）。
# ★ 2026-10-11：键是 DE 的执刑官 **code**（``SORTIE_BOSS_NIRA`` -> ``Nira``，由
#   de_worldstate.archon_code 产出、存 ``bossCode``），按 code 精确匹配 ——
#   卡面首领名已改官方简中（执刑官混沌蛇主），不再含英文名可供子串匹配。
_ARCHON_SHARD = {
    "Amar": ("红", "深红执刑官源力石"),
    "Nira": ("黄", "琥珀执刑官源力石"),
    "Boreal": ("蓝", "蔚蓝执刑官源力石"),
}

_ARCHON_SHARD_EN = {
    "Amar": ("Red", "Crimson Archon Shard"),
    "Nira": ("Yellow", "Amber Archon Shard"),
    "Boreal": ("Blue", "Azure Archon Shard"),
}

# 英文模式：Store Item 术语 -> 游戏内英文名
_REWARD_NAME_EN = {
    "Resource Drop Chance Booster Store Item": "3 Day Resource Drop Chance Booster",
    "Mod Drop Chance Booster Store Item": "3 Day Mod Drop Chance Booster",
    "Resource Booster Store Item": "3 Day Resource Booster",
    "Affinity Booster Store Item": "3 Day Affinity Booster",
    "Credit Booster Store Item": "3 Day Credit Booster",
}


def _reward_cn(name: str) -> str:
    """把奖励名里的英文 Store Item 术语替换成中文（英文模式换成游戏内英文名）。"""
    if not name:
        return name
    for en, cn in (_REWARD_NAME_EN if i18n.is_en() else _REWARD_NAME_CN).items():
        if en in name:
            return name.replace(en, cn)
    # 「2000 x Kuva」这类 WM 风格的写法也归一化一下
    m = re.match(r"^([\d,]+)\s*x\s*(.+)$", name.strip())
    if m:
        return f"{m.group(2)} ×{m.group(1)}"
    return name


# 用于突击/执刑官奖励行的中文数字（「6000 x Kuva」-> 「赤毒 ×6000」）
_RES_ALIAS = {"Kuva": "赤毒", "Endo": "内融核心", "Credits": "现金"}

# 突击奖励池（core/data/de/sortie_rewards.json 只有简中名）的英文名，键为该表的中文名
_SORTIE_REWARD_EN = {
    "阿耶檀识 Anasa 塑像": "Ayatan Anasa Sculpture",
    "内融核心捆包": "Endo",
    "赤毒": "Kuva",
    "近战裂罅 Mod": "Melee Riven Mod",
    "步枪裂罅 Mod": "Rifle Riven Mod",
    "手枪裂罅 Mod": "Pistol Riven Mod",
    "3 天经验值加成": "3 Day Affinity Booster",
    "3 天资源掉落几率加成": "3 Day Resource Drop Chance Booster",
    "3 天 Mod 掉落几率加成": "3 Day Mod Drop Chance Booster",
    "Forma": "Forma",
    "战甲特殊功能槽连接器": "Exilus Warframe Adapter",
    "奥罗金反应堆蓝图": "Orokin Reactor Blueprint",
    "奥罗金催化剂蓝图": "Orokin Catalyst Blueprint",
    "霰弹枪裂罅 Mod": "Shotgun Riven Mod",
    "Zaw 裂罅 Mod": "Zaw Riven Mod",
    "组合枪裂罅 Mod": "Kitgun Riven Mod",
    "传说核心": "Legendary Core",
}


def _res_name_cn(s: str) -> str:
    if i18n.is_en():
        return _reward_cn(_SORTIE_REWARD_EN.get(s, s))
    out = _reward_cn(s)
    for en, cn in _RES_ALIAS.items():
        out = out.replace(en, cn)
    return out


_SORTIE_REWARD_TC_KEYS = {
    "阿耶檀识 Anasa 塑像": "/Lotus/Language/Items/FusionTreasureFName",
    "内融核心捆包": "/Lotus/Language/Game/Marker_FusionBundle",
    "赤毒": "/Lotus/Language/Items/Kuva",
    "近战裂罅 Mod": "/Lotus/Language/Omega/OmegaMeleeMod",
    "步枪裂罅 Mod": "/Lotus/Language/Omega/OmegaRifleMod",
    "手枪裂罅 Mod": "/Lotus/Language/Omega/OmegaPistolMod",
    "3 天经验值加成": "/Lotus/Language/Items/AffinityBoosterThreeDayName",
    "3 天资源掉落几率加成": "/Lotus/Language/Items/ResourceDropChanceBoosterThreeDayName",
}


def _sortie_reward_lines(limit: int = 8) -> tuple[list[str], list[str]]:
    """突击奖励池（完成 3 个阶段后抽 1 件）→ ``(表格行, 注脚行)``。"""
    data = sortie_rewards()
    tiers = data.get("tiers") or {}
    rows = tiers.get("0") or next(iter(tiers.values()), [])
    if not rows:
        return [], []
    S = "　"
    out = [
        ui("sortie.reward_section"),
        ui("sortie.reward_columns"),
    ]
    for r in rows[:limit]:
        cnt = r.get("count") or 1
        rarity = r.get("rarity", "")
        if i18n.uses_tc_pack():
            key = _SORTIE_REWARD_TC_KEYS.get(r["name"])
            name = (
                language_term(key).text
                if key
                else official_item_display(_SORTIE_REWARD_EN.get(r["name"], ""), r["name"])
            )
            if r["name"] == "内融核心捆包":
                name = f"{cnt * 80:,} {name}"
            elif cnt > 1:
                name += f" ×{cnt}"
        else:
            name = _res_name_cn(r["name"]) + (f" ×{cnt}" if cnt and cnt > 1 else "")
            if i18n.is_en() and r["name"] == "内融核心捆包":
                # 官方英文无此捆包名；wiki Sortie 奖励表写总量「4,000 Endo」（50 包 × 每包 80）
                name = f"{cnt * 80:,} Endo"
        rarity = _rarity_display(rarity)
        out.append(f"· {name}{S}{rarity}{S}{r.get('chance', '')}%")
    notes = []
    if len(rows) > limit:
        notes.append(ui("sortie.reward_more", v1=len(rows) - limit))
    return out, notes


def fmt_sortie(sortie: Optional[dict]) -> tuple[str, list[str]]:
    """每日突击：首领 / 三阶段任务表 / 奖励池（2026-10-11 第二步改版：答案先行 + 对齐表）。"""
    title = game_label("/Lotus/Language/Menu/SortieMissionName", "每日突击", "Sortie")
    if not sortie:
        return (title, [ui("common.data_unavailable")])
    S = "　"
    lines = [
        ui("sortie.boss")
        + f"{sortie.get('boss', '?')}{S}"
        + _left(countdown(sortie.get("expiry", "")))
    ]
    rows = []
    display = DisplayRows("sortie", intro=list(lines))
    for i, v in enumerate(sortie.get("variants", []) or [], 1):
        lim = _sortie_modifier_cn(v.get("modifier", ""))
        # 「武器限制：仅限霰弹枪」本身已带类别前缀，避免再套一层「限制：限制：」
        if i18n.is_en():
            lim = re.sub(
                r"^(?:Weapon Restriction|Enemy (?:Physical |Elemental )?Enhancement): ", "", lim
            )
        else:
            lim = re.sub(r"^(?:武器限制|敌人(?:物理|元素)?强化)：", "", lim)
        cells = [
            str(i),
            v.get("node", "?"),
            mission_cn(v.get("missionType", "")),
            lim or ui("common.none"),
        ]
        display.items.append(
            dict(zip(("stage", "node", "mission", "modifier"), cells, strict=True))
        )
        rows.append("· " + S.join(cells))
    if rows:
        lines += [
            ui("sortie.stages"),
            ui("sortie.columns"),
            *rows,
        ]
    rw, notes = _sortie_reward_lines()
    display.notes = rw + notes
    body = lines + display.notes
    return (title, display.attach(body) if rows else body)


def fmt_archon(archon: Optional[dict]) -> tuple[str, list[str]]:
    """执刑官猎杀：3 阶段节点 + 敌人等级 + 限制条件 + 源力石奖励。

    ★ 2026-10-11：阶段等级取 wiki `Archon Hunt` 固定档位（130-135 / 135-140 / 145-150，
    见 de_worldstate.ARCHON_STAGE_LEVELS），不再套用节点自身的星图等级。
    第二步改版：本周首领与奖励先行，三阶段做成「阶段 / 节点 / 类型 / 等级」表。
    """
    title = game_label(
        "/Lotus/Language/WorldStateWindow/LiteSortieMissionName", "执刑官猎杀", "Archon Hunt"
    )
    if not archon:
        return (title, [ui("common.data_unavailable")])
    S = "　"
    boss = archon.get("boss", "?")
    code = archon.get("bossCode") or ""
    if i18n.uses_tc_pack():
        color_key = {"Amar": "red", "Nira": "yellow", "Boreal": "blue"}.get(code)
        color = ui(f"archon.color_{color_key}") if color_key else "?"
        shard_key = f"ArchonCrystal{code}NameNoIcon" if color_key else "ArchonCrystalName"
        shard = language_term(f"/Lotus/Language/Narmer/{shard_key}").text
    else:
        color, shard = (_ARCHON_SHARD_EN if i18n.is_en() else _ARCHON_SHARD).get(
            code, ("?", ("Archon Shard" if i18n.is_en() else "执刑官源力石"))
        )
    lines = [
        ui("archon.weekly_boss") + f"{boss}{S}" + _left(countdown(archon.get("expiry", ""))),
        ui("archon.stage_reward", shard=f"{shard}", color=f"{color}"),
    ]
    rows = []
    display = DisplayRows("archon", intro=list(lines))
    has_lv = any(v.get("level") for v in archon.get("variants") or [])
    has_lim = False
    for i, v in enumerate(archon.get("variants", []) or [], 1):
        lim = _sortie_modifier_cn(v.get("modifier", ""))
        has_lim = has_lim or bool(lim)
        cells = [str(i), v.get("node", "?"), mission_cn(v.get("missionType", ""))]
        if has_lv:
            cells.append(v.get("level") or "—")
        if lim:
            cells.append(ui("archon.modifier", lim=f"{lim}"))
        display.items.append(
            dict(
                stage=cells[0],
                node=cells[1],
                mission=cells[2],
                level=cells[3] if has_lv else "",
                modifier=cells[-1] if lim else "",
            )
        )
        rows.append("· " + S.join(cells))
    if rows:
        columns = ("stage", "node", "type", "level") if has_lv else ("stage", "node", "type")
        head = [ui(f"archon.column_{column}") for column in columns]
        lines += [ui("sortie.stages"), S + S.join(head), *rows]
    end = len(lines)
    lines.append(ui("archon.weekly_note"))
    if has_lv:
        lines.append(ui("archon.level_note"))
    if i18n.uses_tc_pack():
        shard_name = language_term("/Lotus/Language/Narmer/ArchonCrystalName").text
        upgraded = language_term("/Lotus/Language/Narmer/ArchonCrystalMythicName").text
        lines.append(ui("archon.upgrade_note", shard=shard_name, upgrade=upgraded))
    else:
        lines.append(
            (
                "※ Shards can be upgraded to Tau versions, used to buy Archon mods and Arcanes"
                if i18n.is_en()
                else "※ 源力石有几率升级为 Tau 强化版，用于兑换执刑官 MOD 与赋能"
            )
        )
    return (title, display.with_context(lines, 2, end))


def release_sorties() -> None:
    global _SORTIE_REWARD_CACHE
    _SORTIE_REWARD_CACHE = None
