"""钢铁侵袭、沉沦之地与深层科研。"""

from __future__ import annotations

import re
from typing import Optional

from .. import de_worldstate, i18n
from ..card_document import CardPage, DisplayRows
from ..de_worldstate import (
    DESCENT_GOAL_CAVEAT as _DESCENT_GOAL_CAVEAT,
    DESCENT_TYPE_NO_KEY as _DT_NO_KEY,
    descent_goal_zh,
    descent_type_zh,
    faction_name,
    mission_type_zh_by_name,
)
from ..game_terms import game_label
from ..ui_messages import ui

from .bounty_nodes import _de_zh
from .common import _left, countdown, mission_cn
from .fissures import _FACTION_ZH


def fmt_incursions(data: Optional[dict]) -> tuple[str, list[str]]:
    """钢铁之路侵袭（每日 6 个钢路节点，重置后换一批）。

    节点等级 = 原节点等级 + 100（钢路规则）；任务类型用节点的官方简中
    ``nodes_zh[key]["type"]``（ExportRegions 直出）。行按「类型/派系/等级/地点」
    四格用全角空格分开，渲染层开列对齐（_table_mode）。
    """
    nodes = (data or {}).get("nodes") or []
    title = game_label(
        "/Lotus/Language/Labels/SteelPathDailies", "钢铁之路侵袭", "Steel Path Incursions"
    )
    if not nodes:
        return (
            title,
            [ui("incursions.empty")],
        )
    nz = _de_zh("nodes_zh.json")
    sol = _de_zh("solNodes.json")
    lines = []
    display = DisplayRows("incursions")
    for key in nodes:
        info = nz.get(key) or {}
        s = sol.get(key) or {}
        mtype = info.get("type") or mission_cn(s.get("type") or "")
        fac = _enemy_display(s.get("enemy") or "") or "—"
        lv = _steel_level(str(info.get("level") or ""))
        place = f"{info.get('system', '?')}-{info.get('name', key)}"
        if i18n.uses_tc_pack():
            mtype = de_worldstate.fissure_mission(key, s.get("type") or "")[0]
            fac = faction_name(s.get("enemy") or "") or "—"
            place = de_worldstate._node_name(key)
        display.items.append(dict(mission=mtype, node=place, faction=fac, level=lv))
        lines.append(f"· {mtype}　{fac}　{lv}　{place}")
    _cd = countdown(data.get("expiry") or "")
    lines = [
        ui(
            "incursions.summary",
            count=f"{len(nodes)}",
            remaining=_left(_cd),
        ),
        ui("incursions.section"),
        ui("incursions.columns"),
        *lines,
        ui(
            "incursions.note",
            currency=game_label(
                "/Lotus/Language/Resources/SteelEssence", "钢铁精华", "Steel Essence"
            ),
        ),
    ]
    return (title, display.with_context(lines, 1, -1))


def _steel_level(level: str) -> str:
    """「5-7」→「105-107」；单个数字也兼容。"""
    parts = level.replace("级", "").split("-")
    try:
        nums = [int(p) for p in parts if p.strip()]
    except ValueError:
        return level
    if not nums:
        return level
    if len(nums) == 1:
        return ui("bounty.level_single", level=nums[0] + 100)
    return ui("bounty.level_range", low=nums[0] + 100, high=nums[-1] + 100)


def _enemy_display(enemy: str) -> str:
    """solNodes 的 enemy 字段 -> 展示名（与裂隙卡同一套规则）。"""
    e = (enemy or "").strip()
    if not e or e in ("Tenno", "Duviri"):
        return ""
    if e.casefold() == "crossfire":
        return faction_name(e)
    if i18n.is_en():
        return e
    return _FACTION_ZH.get(e, e)


# 沉沦之地（炼狱塔）任务类型的中文叫法 —— **兜底表**（主路径查官方键）。
# 主路径：`core.de_worldstate.descent_type_zh()` 按 DT_* 代码推 CircleOfHell 官方键；
# 本表只在「语言表缺失 / 官方将来改了键名」时兜底，**表内每条都必须与官方值逐字一致**
# （`tests/test_de_worldstate.py` 会复算，不一致即红）。
# 唯一的例外是 `DT_PROTOFRAME` / `DT_DEFENSE_PROTECT`：实测官方无键、且参考卡逐层
# 对过，按老注释保留手译（见 `_DESCENT_TYPE_KEEP_CN`）。
_DESCENT_ZH = {
    "DT_INFESTED_SALVAGE": "净化",
    "DT_CAPTURE": "传承种捕获",
    "DT_PRESURE_GAUGE": "压力锅",
    "DT_SABOTAGE_HIVE": "清巢",
    "DT_LOOT_CREATURES": "贪囤断肢劫掠",  # 2026-09-27 订正：贪「困」-> 贪「囤」（官方 CoHCreaturesLoot）
    "DT_ALCHEMY": "元素转换",
    "DT_PROTOFRAME": "战甲祈运",
    "DT_SHRINE_DEFENSE": "祈运坛防御",
    "DT_MOVING_INTERCEPTION": "移动拦截",
    "DT_TIME_TRIAL": "时间试炼",
    "DT_DEFENSE_PROTECT": "保护人物",
    "DT_COLLECTION": "收集",
    "DT_BREAK_TARGETS": "摧毁全息球",
    "DT_DEFENSE": "防御",
    "DT_EXTERMINATE": "歼灭",
    "DT_LOOT": "掠夺",
    "DT_RACE": "时间试炼",
}

# 官方无键、但**参考卡实机对过**因而保留的手译（其余手译条目必须与官方一致）。
# ★ 2026-09-29：`DT_PROTOFRAME` 的自编名「战甲祈运」**卡面已弃用**——
#   7/14/21 层走 `_PROTOFRAME_FLOOR` 特例（主标=官方圣所名 + 机制标注）；
#   本表条目仅当**未知 Protoframe 代码**出现时兜底（不再与官方
#   `CoHGamemodeShrineDefense`=「祈运坛防御」在卡面撞词）。
# ★ `DT_DEFENSE_PROTECT`（「保护人物」）为**自编**：2026-09-29 实测 payload
#   9 个候选文件零命中（属预埋代码）；待实际出现时按官方定名后再替换。
_DESCENT_TYPE_KEEP_CN = frozenset({"DT_PROTOFRAME", "DT_DEFENSE_PROTECT"})

# 沉沦 7/14/21 层（DT_PROTOFRAME，检查点）的机制标注：
#   Challenge 代码 -> 右侧机制文案（主标取官方圣所名，见 fmt_descendia）。
#   依据英文 Wiki《The Descendia》Blessings 段：
#   「hosting Marie's Sanctuary and Lyon's Sanctuary respectively. They each offer
#    **one of two selectable buffs**, with Lyon's having **an additional debuff**」
#   ⇒ 祝福为玩家**二选一**（非随机）；21 层为终局，打败罗瑟。
_PROTOFRAME_FLOOR = {
    "Wisp": "祝福二选一",
    "Harrow": "祝福二选一·附代价",
    "Devil": "击败罗瑟",
}

_PROTOFRAME_FLOOR_EN = {
    "Wisp": "Blessing: pick 1 of 2",
    "Harrow": "Blessing: pick 1 of 2 · with a cost",
    "Devil": "Defeat the final boss",
}

# 沉沦之地（炼狱塔）「目标」列 —— **兜底表**（主路径查官方键）。
#
# 旧版说「DE 只给内部代码、不给显示文案」是**错的**：`/Lotus/Language/CircleOfHell/`
# 官方有 268 键（含 68 个 `CoHChallenge*`）。主路径改走
# `core.de_worldstate.descent_goal_zh()` 的 8 级官方键解析；本表降级为兜底，
# 且**表内每条都必须与官方值逐字一致**（测试复算）。
#
# 2026-09-27 按官方值订正 13 条（原手译与官方不符）：
#   HardShell 硬壳→冰封卓越者军团 ｜ PowerHouse 强力增幅→力量贪婪卓越者军团
#   JumpSmash 跌头者→跺头者 ｜ SpicyKnife 折弹→拆弹
#   BasicLootCreatures 阻止贪困断肢→贪囤断肢劫掠 ｜ JadeGuardian 翡翠守护者卓越者军团→翠玉卓越者军团
#   GiantRealm 巨大化→巨人症 ｜ Sentients 陶之复仇→Tau 的复仇
#   HordeWeakpoints 弱点群体→弱点敌群 ｜ UnseenFoes 隐藏威胁→潜在威胁
#   FieryTrail 火焰轨迹→防火道 ｜ HorseCombatOnly 只能骑乘战斗→绝灵骥战斗
#   BasicLoot/BasicRace/BasicMimics 搜寻资源/穿过闸门赛跑/拟态→掠夺/时间试炼/打开容器
# 另：`VoidAberration` 一族（含 `NC_` 变体）官方**确实无键**，已从本表删除 ——
#    照 9-27 裁定「官方没有的写法 ≠ 不存在的东西，但也不许硬编」，卡面留英文 + 注脚。
_DESCENT_GOAL_ZH = {
    "VeryToxic": "毒蛭吸血卓越者军团",
    "GrenadesOnly": "易受元素瓶攻击的敌人",
    "SlipAndSlide": "无摩擦",
    "RangedArcadiaOnly": "泡泡枪",
    "BasicLootCreatures": "贪囤断肢劫掠",
    "Sunlight": "太阳神之怒",
    "HeadShotsOnly": "只有弱点才会受到伤害",
    "GlassMaker": "玻璃匠中枢人",
    "Manics": "躁狂症",
    "BasicRace": "时间试炼",
    "FreezeInShoot": "冰封之光卓越者军团",
    "NC_SecuritySpin": "激光炼狱",
    "BasicBreakTargets": "摧毁全息球",
    "SpicyKnife": "拆弹",
    "JumpSmash": "跺头者",
    "HeavyWeaponsOnly": "易受曲翼枪械攻击的敌人",
    "BasicLoot": "掠夺",
    "Devil": "罗瑟的遗忘",
    "Harrow": "里昂的圣所",
    "ArchonBoreal": "执刑官诡文枭主",
    "HorseCombatOnly": "绝灵骥战斗",
    "FireAndIce": "冰火卓越者军团",
    "ShockingLeech": "电击吸血卓越者军团",
    "JadeGuardian": "翠玉卓越者军团",
    "GiantRealm": "巨人症",
    "Sentients": "Tau 的复仇",
    "HordeWeakpoints": "弱点敌群",
    "UnseenFoes": "潜在威胁",
    "FieryTrail": "防火道",
    "HardShell": "冰封卓越者军团",
    "BasicMimics": "打开容器",
    "PowerHouse": "力量贪婪卓越者军团",
}


def _pretty_code(code: str) -> str:
    """把 DE 的驼峰内部代码拆成可读英文（``FireAndIce`` → ``Fire And Ice``）。

    复杂化每周换新，表不可能覆盖全部；回落时至少别把 ``HorseCombatOnly``
    这种一坨驼峰直接甩给用户。
    """
    if not code:
        return ""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", code)


def descent_type_label(code: str, eng: str = "") -> tuple[str, bool]:
    """任务类型列 -> ``(卡面文本, 是否官方中文)``。

    优先级：CircleOfHell 官方键 → **官方任务类型表**（`missionTypes.json` →
    `mission_types_zh.json`，如 `Assassination` = 刺杀）→ 手译兜底表 →
    `DT_UNIQUE`（官方无键、wiki 未收录）留英文原文。
    """
    zh = descent_type_zh(code)
    if zh:
        return zh, True
    if code in _DT_NO_KEY:
        return (eng or code), False
    return (
        (None if i18n.is_en() else _DESCENT_ZH.get(code))
        or mission_type_zh_by_name(eng)
        or mission_cn(eng or code)
        or code
    ), True


def descent_goal_label(code: str) -> tuple[str, bool]:
    """目标列 -> ``(卡面文本, 是否官方中文)``。

    官方键优先（含不在 CircleOfHell 命名空间的少数几个）→ 手译兜底表 →
    可读英文（``FireAndIce`` -> ``Fire And Ice``；显示时剥 DE 的内部变体标记 ``NC_``）。
    """
    zh = descent_goal_zh(code)
    if zh:
        return zh, True
    fallback = None if i18n.is_en() else _DESCENT_GOAL_ZH.get(code)
    if fallback:
        return fallback, True
    if i18n.is_en():
        return code, False
    shown = code[3:] if code.upper().startswith("NC_") else code
    return _pretty_code(shown), False


def fmt_descendia(
    data: Optional[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """沉沦之地（炼狱塔）：每周 21 层，每层一个任务类型 + 一个目标（复杂化）。

    * **任务类型**：DE 的 ``Type`` 代码（``DT_*``）→ CircleOfHell 官方简中
      （``CoHGamemode*``），无键者留英文（见 :func:`descent_type_label`）。
    * **目标**：DE 的 ``Challenge`` 代码 → 官方简中（8 级解析，见
      :func:`core.de_worldstate.descent_goal_zh`），无键者留可读英文 + 注脚。
    * **7/14/21 层特例（2026-09-29 口径）**：这三层是检查点、走
      ``DT_PROTOFRAME``；主标改用官方圣所名（``CoHProtoframe{Wisp,Harrow,Devil}``
      键值），右侧标机制（祝福二选一／附代价／击败罗瑟）——**弃用自编「战甲祈运」**
      （与官方 ``CoHGamemodeShrineDefense``=「祈运坛防御」撞词，属另一个模式）。
    * 行用全角空格分格，渲染层按列对齐并给类型上色。
    """
    chs = (data or {}).get("challenges") or []
    title = game_label(
        "/Lotus/Language/CircleOfHell/CoHTitleCard_Title", "沉沦之地 · 炼狱塔", "Descendia"
    )
    if not chs:
        return (title, [ui("descendia.unavailable")])
    card = semantic or CardPage("descendia", "descendia", "DESCENDIA")
    lines = []
    card.summary(lines, ui("descendia.this_week") + _left(countdown(data.get("expiry") or "")))
    heading = ui("descendia.floor_count", v1=len(chs))
    if i18n.locale_spec().id == "zh":
        card.heading(lines, heading)
    else:
        card.summary(lines, heading)
    no_key: list[str] = []
    caveat: list[str] = []
    display = DisplayRows("descendia")
    for c in chs:
        code = c.get("Type") or ""
        _goal_code = c.get("code") or ""
        label, type_ok = descent_type_label(code, c.get("type") or "")
        goal, goal_ok = descent_goal_label(_goal_code)
        mech = (_PROTOFRAME_FLOOR_EN if i18n.is_en() else _PROTOFRAME_FLOOR).get(_goal_code)
        if i18n.uses_tc_pack() and mech:
            mech = ui(
                "descendia.checkpoint_"
                + _goal_code.lower().removeprefix("nc_").removeprefix("protoframe")
            )
        if code == "DT_PROTOFRAME" and mech and goal_ok and goal:
            # 检查点层：主标 = 官方圣所名，右侧 = 机制（不再出类型列）
            display.items.append(dict(floor=str(c.get("index")), mission=goal, objective=mech))
            lines.append(ui("descendia.floor") + f" [{c.get('index')}]　{goal}　{mech}")
            continue
        if not type_ok:
            no_key.append(code)
        if not goal_ok:
            no_key.append(_goal_code)
        idx = c.get("index")
        if goal_ok and _goal_code in _DESCENT_GOAL_CAVEAT:
            caveat.append(ui("descendia.floor_goal", v1=idx, v2=goal))
        display.items.append(dict(floor=str(idx), mission=label, objective=goal))
        lines.append((ui("descendia.floor") + f" [{idx}]　{label}　{goal}").rstrip())
    lines.append(ui("descendia.rotation_note"))
    if no_key:
        codes = ui("common.list_separator").join(dict.fromkeys(no_key) if i18n.is_en() else no_key)
        lines.append(ui("descendia.no_key_note", codes=codes))
    if caveat:
        if i18n.uses_tc_pack():
            lines.append(ui("descendia.caveat", names=ui("common.list_separator").join(caveat)))
        else:
            # 「来源存疑就标明来源」：这些目标的官方键**不在沉沦之地命名空间**，
            # 是跨族借用的（见 de_worldstate._DESCENT_GOAL_EXTERNAL 的说明）。
            lines.append(
                (
                    "※ The names below come from official Archimedea risk keys (not the Descendia namespace); "
                    "they match the wiki's floor challenge names, pending in-game confirmation: "
                    + ", ".join(caveat)
                    if i18n.is_en()
                    else "※ 以下译名取自官方「科研风险」键（非沉沦之地命名空间），"
                    "与 wiki 该层挑战名对应，待实机确认：" + "、".join(caveat)
                )
            )
    return (title, display.with_context(lines, 2, 2 + len(chs)))


def fmt_archimedea(data: Optional[dict], title: str) -> tuple[str, list[str]]:
    """深层科研 / 时光科研。

    结构（来自 DE 的 ``Conquests``）：3 个任务 × 「普通 / 硬化」两档，
    每档各有一个**偏差**（deviation）和若干**风险**（risks），
    另有 4 个**可选个人减益**（Variables）。
    """
    if not data:
        return (
            title,
            [ui("archimedea.unavailable")],
        )
    S = "　"
    lines = []
    _hard_tags = ("硬化", "Elite", ui("archimedea.difficulty_hard"))
    _sep = ui("common.list_separator")
    if data.get("expiry"):
        lines.append(ui("archimedea.week") + _left(countdown(data["expiry"])))
    missions = data.get("missions") or []
    if not missions:
        return (title, lines + [ui("archimedea.empty")])
    # 三个任务 × 普通/硬化：一行一个任务，「偏差 / 风险 / 硬化额外风险」分列
    # （2026-10-11 第二步改版；旧版每条风险占一行、共 10 余行缩进文字）
    lines += [
        ui("archimedea.missions"),
        ui("archimedea.columns"),
    ]
    display = DisplayRows("deeparchimedea", intro=lines[:-2])
    for m in missions:
        mt = mission_cn(m.get("missionType", ""))
        diffs = m.get("difficulties") or []
        if not diffs:
            # 旧 Descents 结构：只有一串风险名
            dev, risks, extra = "—", _sep.join(m.get("risks") or []) or "—", "—"
        else:
            shown_hard = any(d.get("tag") in _hard_tags for d in diffs)
            dev = next((d["deviation"] for d in diffs if d.get("deviation")), "—")
            # 普通/硬化的偏差与普通风险相同，只列硬化的额外风险即可，避免整段重复
            risks = _sep.join(diffs[0].get("risks") or []) or "—"
            hard = next((d for d in diffs if d.get("tag") in _hard_tags), None)
            base = set(diffs[0].get("risks") or [])
            extra_l = (
                [r for r in (hard.get("risks") or []) if r not in base]
                if hard and shown_hard
                else []
            )
            extra = _sep.join(extra_l) or "—"
        lines.append(f"· {mt}{S}{m.get('faction') or '—'}{S}{dev}{S}{risks}{S}{extra}")
        display.items.append(
            dict(
                mission=mt,
                faction=m.get("faction") or "—",
                deviation=dev,
                risk=risks,
                additional=extra,
            )
        )
    end = len(lines)
    if data.get("variables"):
        # 可选个人减益**带说明**：玩家要据此决定这周选哪几个减益换奖励
        # （玩家反馈「可选减益没有详细说明」—— 之前只列了名字）。名称一行、说明缩进成从属行。
        lines.append(ui("archimedea.debuffs"))
        for v in data["variables"]:
            nm = (v.get("name") or "").strip()
            if not nm:
                continue
            desc = (v.get("description") or "").strip().replace("\n", " ")
            desc = re.sub(r"<[^<>]{0,40}>", "", desc).strip()
            lines.append(f"· {nm}")
            if desc:
                lines.append(f"{S}{desc}")
    if data.get("risks"):
        lines.append(ui("archimedea.risks"))
        for r in data["risks"][:12]:
            desc = (r.get("description") or "").strip().replace("\n", " ")
            desc = re.sub(r"<[^<>]{0,40}>", "", desc)
            lines.append(f"· {r.get('name')}")
            if desc:
                lines.append(f"{S}{desc}")
    source = str(data.get("_source") or "").casefold()
    lines.append(
        ui("archimedea.community_source")
        if any(label in source for label in ("社区", "community", "warframestat"))
        else ui("archimedea.official_source")
    )
    display.notes = lines[end:]
    return (title, display.attach(lines))
