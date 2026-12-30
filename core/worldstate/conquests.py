"""深层科研与时光科研。"""

from __future__ import annotations

from .. import i18n
from ..game_terms import language_term
from ..ui_messages import ui

from .factions import faction_name
from .language import _prettify, language_text, language_text_zh
from .missions import mission_type
from .times import _iso_of, _oid


# 沉沦之地（炼狱塔）任务类型代码 -> **wiki `The Descendia` 的本周层名英文**
# （供 `mission_cn()` 二次中文化 / 无键时的英文兜底）。
#
# ★ 2026-09-28 §二：**这张表的英文名原先大面积写错**，而它经 `mission_cn()` 兜底
#   就会变成**错的中文** ⇒ 属「静默错槽」（英文名错 → 中文也错），不是「查不到中文」。
#   实测被卡面暴露的 2 处：`DT_MIMICS` 写 `Exterminate` ⇒ 卡面「歼灭」（应为掠夺轮盘）、
#   `DT_INTERCEPTION` 写 `Interception` ⇒ 卡面「拦截」（应为移动拦截）。
#   依据 = wiki `The Descendia`（2026-09-23，含 Update 44.0）本周 21 层逐层对拍 +
#   `wiki资源-20260928/wiki-表7-Descents-Type.md`；**不是**第三方社区译文（灰机那份已判不可采信）。
#   后 6 条当前无卡面影响（官方键已先命中），一并订正防复发。
DESCENT_TYPES = {
    "DT_ALCHEMY": "Alchemy",
    "DT_BOSS": "Assassination",
    "DT_BREAK_TARGETS": "Destroy Hologlobes",  # 原 Assassination（错）
    "DT_CAPTURE": "Capture",
    "DT_COLLECTION": "Void Flood",  # 原 Recovery（错）
    "DT_DEFENSE": "Defense of a protoframe",  # 原 Defense（错）
    "DT_DEFENSE_PROTECT": "Defense",  # 本轮补齐（手译表原有、代码表缺）
    "DT_EXCAVATION": "Excavation",
    "DT_EXTERMINATE": "Exterminate",
    "DT_INFESTED_SALVAGE": "Infested Salvage",
    "DT_INTERCEPTION": "Mobile Interception",  # 原 Interception（错 ⇒ 卡面「拦截」）
    "DT_LOOT": "Hijack",
    "DT_LOOT_CREATURES": "Gruzzling Plunder",  # 原 Hijack（错）
    "DT_MIMICS": "Plunder Roulette",  # 原 Exterminate（错 ⇒ 卡面「歼灭」）
    "DT_MOVING_INTERCEPTION": "Mobile Interception",  # 本轮补齐
    "DT_NETRACELLS": "Targeted Elimination",  # 原 Recovery（错）
    "DT_PRESURE_GAUGE": "Volatile",  # 原 Excavation（错）
    "DT_PROTOFRAME": "Defense",
    "DT_RACE": "Pursuit",
    "DT_SABOTAGE_DEFENSE": "Defense",  # 原 Sabotage（错 ⇒ 卡面英文）
    "DT_SABOTAGE_HIVE": "Hive",  # 原 Sabotage（错）
    "DT_SHRINE_DEFENSE": "Defense",
    "DT_TIME_TRIAL": "Time Tribulation",  # 本轮补齐
    # ★ 2026-10-11：原写 "Assassination" 是**编造**的（官方无键、wiki 未收录），
    #   卡面会出现英文「Assassination」而注脚又说保留内部代码 ⇒ 两边对不上。
    #   置空：类型列显示内部代码（与注脚「官方无简中、保留内部代码：DT_UNIQUE」一致）。
    "DT_UNIQUE": "",
}

# DE 内部代码 -> 语言表键尾的别名（code 与语言键不同名的少数几个）。
# 用英文描述对上了：EMPBlackHole(Alluring Arcocanids) = Condition_MagneticHounds(迷人弧犬)。
# ★ 2026-10-11：DullBlades（英文 Dull Blades「-50% melee combo chance」）的官方键是
#   `Conquest/PersonalMod_ComboCountChance` = 钝重兵刃（描述「近战连击数几率减少 50%」逐义对上）。
#   ChannelDrain / NoPets 实测官方简中/英文表均无键（DE 占位）⇒ 保留英文，不编。
_CONQUEST_CODE_ALIAS = {"EMPBlackHole": "MagneticHounds", "DullBlades": "ComboCountChance"}


def _conquest_text(raw: str, kind: str) -> tuple[str, str]:
    """科研条目名 -> 官方简中。

    三类条目各有独立前缀，且两条产品线（CT_LAB=深层科研 / CT_HEX=时光科研）
    的「偏差」前缀不同：
      · 偏差 -> ``MissionVariant_{Lab,Hex}Conquest_<X>``
      · 风险 -> ``Condition_<X>``
      · 可选个人减益 -> ``PersonalMod_<X>``
    逐一试前缀，命中即返回 (名称, 描述)。

    ⚠️ DE 的内部代码和语言表键**不是一一对应**：
    ``EMPBlackHole``（英文 Alluring Arcocanids）的语言键其实是
    ``Condition_MagneticHounds``（迷人弧犬）—— 按 code 直查会落空，
    卡面上就会出现「EMP Black Hole：」这种吊着冒号没有说明的行
    （玩家反馈「可选减益没有详细说明」）。所以先过一张代码别名表。
    """
    if not raw:
        return "", ""
    tail = raw.rstrip("/").rsplit("/", 1)[-1]
    tail = _CONQUEST_CODE_ALIAS.get(tail, tail)
    line = "LabConquest" if kind == "CT_LAB" else "HexConquest"
    candidates = (
        f"MissionVariant_{line}_{tail}",
        f"Condition_{tail}",
        f"PersonalMod_{tail}",
        f"MissionVariant_HexConquest_{tail}",
        f"MissionVariant_LabConquest_{tail}",
        tail,
    )
    if i18n.uses_tc_pack():
        official = []
        for base in candidates:
            key = f"/Lotus/Language/Conquest/{base}"
            name = language_term(key)
            if name.resolved_locale:
                official.append((name, language_term(key + "_Desc")))
        if official:
            name, desc = next(
                (pair for pair in official if pair[0].resolved_locale == "tc"), official[0]
            )
            return name.text, desc.text if desc.resolved_locale else ""
        return ui("term.missing"), ""
    for base in candidates:
        key = f"/Lotus/Language/Conquest/{base}"
        name = language_text_zh(key)
        if name:
            return name, language_text_zh(key + "_Desc")
    # 回落：英文语言表 / 美化
    en_name, en_desc = language_text(f"/Lotus/Language/Conquest/MissionVariant_{line}_{tail}")
    if en_name:
        return en_name, en_desc
    en_name, en_desc = language_text(f"/Lotus/Language/Conquest/Condition_{tail}")
    if en_name:
        return en_name, en_desc
    return _prettify(raw), ""


def _parse_archimedea(entry: dict, kind: str) -> dict:
    """深层科研 / 时光科研（Conquests）。

    ⚠️ 数据源踩坑：DE 下发的 ``Conquests`` 里 **CT_LAB 才是深层科研**
    （解剖圣所，敌人 FC_MITW），**CT_HEX 是时光科研**（霍瓦尼亚）。
    旧实现把 ``deepArchimedea`` 接到已废弃的 ``Descents``、把
    ``temporalArchimedea`` 接到 ``Conquests[0]``（其实是 CT_LAB），
    于是两边的任务名、偏差、风险全部张冠李戴。
    """
    if not entry:
        return {}
    missions: list[dict] = []
    risks: list[dict] = []
    seen: set[str] = set()
    for m in entry.get("Missions") or []:
        fac_code = m.get("faction", "")
        diffs = []
        for d in m.get("difficulties") or []:
            tag = (
                ui("archimedea.difficulty_hard")
                if d.get("type") == "CD_HARD"
                else ui("archimedea.difficulty_normal")
            )
            dv_name, dv_desc = _conquest_text(d.get("deviation", ""), kind)
            rk = []
            for r in d.get("risks") or []:
                rn, rd = _conquest_text(r, kind)
                rk.append(rn)
                key = f"{kind}|{r}"
                if key not in seen and (rn or rd):
                    seen.add(key)
                    risks.append({"name": rn, "description": rd})
            diffs.append({"tag": tag, "deviation": dv_name, "deviation_desc": dv_desc, "risks": rk})
        missions.append(
            {
                "missionType": mission_type(m.get("missionType", "")),
                "faction": faction_name(fac_code) if fac_code else "",
                "faction_code": fac_code,
                "difficulties": diffs,
                "expiry": _iso_of(entry, "Expiry"),
            }
        )
    variables = []
    for v in entry.get("Variables") or []:
        vn, vd = _conquest_text(v, kind)
        variables.append({"name": vn, "description": vd})
    return {
        "id": _oid(entry.get("_id")),
        "kind": kind,
        "activation": _iso_of(entry, "Activation"),
        "expiry": _iso_of(entry, "Expiry"),
        "missions": missions,
        "risks": risks,
        "variables": variables,
    }
