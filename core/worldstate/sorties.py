"""突击首领、任务条件与执刑官猎杀。"""

from __future__ import annotations

from .. import i18n
from ..game_terms import language_term
from ..ui_messages import ui

from .language import language_text_zh
from .missions import level_text, mission_type, node_level
from .nodes import _node_name
from .tables import _load
from .times import _iso_of, _oid


_SORTIE_BOSS_KEYS = {
    "HYENA": "BossTheHyena",
    "KELA": "BossKelaDeThaym",
    "VOR": "BossCaptainVor",
    "RUK": "BossGeneralSargasRuk",
    "HEK": "BossCouncilorVayHek",
    "KRIL": "BossLieutenantLechKril",
    "TYL": "BossTylRegor",
    "JACKAL": "BossTheJackal",
    "ALAD": "BossAladV",
    "AMBULAS": "BossAmbulas",
    "NEF": "NefAnyoName",
    "RAPTOR": "BossTheRaptor",
    "PHORID": "BossPhorid",
    "LEPHANTIS": "BossLephantis",
    "INFALAD": "BossInfestedAladV",
}

_SORTIE_MODIFIER_KEYS = {
    "LOW_ENERGY": "EnergyReduction",
    "EXIMUS": "Eximus",
    "HAZARD_RADIATION": "ExtremeRadiation",
    "HAZARD_MAGNETIC": "Magnetic",
    "HAZARD_FOG": "Fog",
    "HAZARD_FIRE": "Fire",
    "HAZARD_ICE": "Ice",
    "HAZARD_COLD": "ExtremeCold",
    "ARMOR": "DoubleArmor",
    "SHIELDS": "DoubleShields",
}


def sortie_boss(code: str) -> str:
    if i18n.uses_tc_pack():
        key = _SORTIE_BOSS_KEYS.get(code.removeprefix("SORTIE_BOSS_"))
        return (
            language_term(f"/Lotus/Language/Bosses/{key}").display() if key else ui("term.missing")
        )
    v = (_load("sortieData.json") or {}).get("bosses", {}).get(code)
    if isinstance(v, dict):
        return v.get("name", code)
    return code


def sortie_modifier(code: str) -> str:
    if i18n.uses_tc_pack():
        if not code:
            return ""
        key = _SORTIE_MODIFIER_KEYS.get(code.removeprefix("SORTIE_MODIFIER_"))
        return (
            language_term(f"/Lotus/Language/Sorties/SOModifier{key}").display()
            if key
            else ui("term.missing")
        )
    return (_load("sortieData.json") or {}).get("modifierTypes", {}).get(code, code)


# 执刑官猎杀三个阶段的敌人等级 —— **wiki `Archon Hunt` 原文**（Rules 节）：
#   "Enemy level is based on the mission: First Mission: Level 130-135 /
#    Second Mission: Level 135-140 / Third Mission: Level 145-150"
# 与节点本身的星图等级**无关**（旧实现套用普通节点等级，卡面成了「15-17级」）。
# wiki 未给钢铁之路下的等级 ⇒ 不写（不推算、不编）。
ARCHON_STAGE_LEVELS = ("130-135级", "135-140级", "145-150级")

_ARCHON_STAGE_RANGES = ("130-135", "135-140", "145-150")


def archon_stage_level(index: int) -> str:
    """执刑官第 index 阶段（0 起）的敌人等级文本，按当前显示语言。"""
    if 0 <= index < len(_ARCHON_STAGE_RANGES):
        return level_text(_ARCHON_STAGE_RANGES[index])
    return ""


def archon_code(boss_code: str) -> str:
    """``SORTIE_BOSS_NIRA`` -> ``Nira``（非执刑官返回空串）。"""
    code = (boss_code or "").upper()
    for name in ("AMAR", "NIRA", "BOREAL"):
        if code.endswith(name):
            return name.capitalize()
    return ""


def archon_name(boss_code: str) -> str:
    """执刑官官方简中名：``/Lotus/Language/Narmer/Archon<X>``（如 执刑官混沌蛇主）。

    官方词表查不到时回落 sortieData 的英文名（``Archon Nira``），不拼中英混写。
    """
    code = archon_code(boss_code)
    if code:
        zh = language_text_zh(f"/Lotus/Language/Narmer/Archon{code}")
        if zh:
            return zh
    return sortie_boss(boss_code)


def _parse_sortie(entry: dict, *, archon: bool) -> dict:
    variants_src = entry.get("Variants") or entry.get("Missions") or []
    variants = [
        {
            "node": _node_name(v.get("node", "")),
            "nodeKey": v.get("node", ""),
            "level": (archon_stage_level(i) if archon else node_level(v.get("node", ""))),
            "missionType": mission_type(v.get("missionType", "")),
            "modifier": sortie_modifier(v.get("modifierType", "")),
        }
        for i, v in enumerate(variants_src)
    ]
    boss_code = entry.get("Boss", "")
    return {
        "id": _oid(entry.get("_id")),
        # ★ 2026-10-11：执刑官名走官方词表（执刑官混沌蛇主 / 欺谋狼主 / 诡文枭主），
        #   不再拼「执刑官 Archon Nira」；bossCode 供卡面按代码匹配源力石颜色。
        "boss": archon_name(boss_code) if archon else sortie_boss(boss_code),
        "bossCode": archon_code(boss_code) if archon else "",
        "variants": variants,
        "activation": _iso_of(entry, "Activation"),
        "expiry": _iso_of(entry, "Expiry"),
    }
