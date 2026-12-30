"""任务和裂隙类型与地区等级。"""

from __future__ import annotations

import re
from functools import lru_cache

from .. import i18n
from ..game_terms import language_term, term
from ..ui_messages import ui

from .nodes import _node_name, nodes_zh, sol_node
from .tables import _load, _load_file
from .tiers import VOID_TIERS
from .times import _iso_of, _oid


def mission_type(key: str) -> str:
    """任务类型 code（``MT_SURVIVAL``）或英文名 -> 官方简中。

    优先用 ``mission_types_zh.json``（由 DE ExportMissionTypes + 官方简中词表生成），
    它才是游戏内显示的那一套；旧表 ``missionTypes.json`` 是英文原值，仅作兜底。
    """
    localized = term(key, "name").text if i18n.locale_view() and key.startswith("MT_") else ""
    zh = localized or (_load("mission_types_zh.json") or {}).get(key)
    if zh:
        return zh
    v = (_load("missionTypes.json") or {}).get(key)
    if isinstance(v, dict):
        return v.get("value", key)
    return v or key


def _mission_type_by_name() -> dict[str, str]:
    return __mission_type_by_name_for(i18n.current_lang())


@lru_cache(maxsize=2)
def __mission_type_by_name_for(_lang: str) -> dict[str, str]:
    """英文任务类型名（小写）-> 官方简中。

    由两张官方表拼出：``missionTypes.json``（``MT_*`` -> 英文名）反查代码，
    再取 ``mission_types_zh.json``（``MT_*`` -> 官方简中）。
    例：``assassination`` -> ``MT_ASSASSINATION`` -> **刺杀**。
    """
    en = _load("missionTypes.json") or {}
    zh = _load("mission_types_zh.json") or {}
    out: dict[str, str] = {}
    for code, rec in en.items():
        name = rec.get("value") if isinstance(rec, dict) else rec
        if isinstance(name, str) and name and code in zh:
            out.setdefault(name.strip().lower(), zh[code])
    return out


_MISSION_NAME_ALIAS = {
    "exterminate": "MT_EXTERMINATION",
    "assassinate": "MT_ASSASSINATION",
}


def mission_type_display(name: str, *, official_en="") -> str:
    """从官方任务类型（可能已本地化）复原同一任务的稳定代码。"""
    if name.startswith("MT_"):
        return term(name, "name", official_en=official_en).display()
    view = i18n.locale_view()
    if not view:
        return name
    norm = name.casefold().strip()
    key = _mission_code_by_name().get(norm) or _MISSION_NAME_ALIAS.get(norm)
    if key:
        return term(key, "name", official_en=official_en).display()
    for (namespace, code), fields in view.terms.items():
        if namespace == "mission" and (source := fields.get("name")):
            if norm in {text.casefold() for text in view.term_values[source][::2]}:
                return term(code, "name", official_en=official_en).display()
    return official_en or ui("term.missing")


def mission_type_zh_by_name(name: str) -> str:
    """英文任务类型名 -> 官方简中（查不到返回空串，调用方自己兜底）。"""
    return _mission_type_by_name().get((name or "").strip().lower(), "")


def fissure_tier(modifier: str) -> tuple[str, int]:
    """VoidT1..T6 -> ("Lith", 1) 等；未知返回原文与 0。"""
    m = re.match(r"VoidT(\d)", modifier or "")
    if m and m.group(1) in VOID_TIERS:
        return VOID_TIERS[m.group(1)]
    return (modifier or "?", 0)


@lru_cache(maxsize=1)
def _fissure_mission_names() -> dict[str, tuple[str, str]]:
    """索引官方任务代码、稳定名称和社区兼容名称。"""
    en_types = _load("mission_types_en.json") or {}
    zh_types = _load_file("mission_types_zh.json") or {}
    legacy = _load("missionTypes.json") or {}
    names = {}
    for code in dict.fromkeys((*en_types, *legacy)):
        old = legacy.get(code, {}).get("value", "")
        en = en_types.get(code) or old or code
        zh = zh_types.get(code) or en
        for alias in (code, en, zh, old):
            if alias:
                names.setdefault(alias.casefold(), (zh, en))
    zh_nodes = _load_file("nodes_zh.json") or {}
    for key, node in (_load("nodes_en.json") or {}).items():
        if en := node.get("type"):
            zh = (zh_nodes.get(key) or {}).get("type") or en
            names.setdefault(en.casefold(), (zh, en))
            names.setdefault(zh.casefold(), (zh, en))
    for alias, canonical in {
        "遭遇战": "skirmish",
        "assassinate": "assassination",
        "营救": "rescue",
        "感染打捞": "infested salvage",
        "炼金": "alchemy",
        "虚空级联": "void cascade",
    }.items():
        if canonical in names:
            names.setdefault(alias, names[canonical])
    return names


def _humanize_unknown_mission(raw: str) -> str:
    """将未知 MT_* 或带下划线的社区任务模式规整为可读英文（如 Convoy_defense -> Convoy Defense）。"""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith("MT_"):
        text = text[3:]
    elif "_" not in text:
        return text
    words = [w for w in text.replace("_", " ").split() if w]
    return " ".join(w if w.isupper() and len(w) <= 3 else w.capitalize() for w in words)


def fissure_mission(node: str, *reported: str) -> tuple[str, str]:
    """返回当前语言任务名与稳定英文键，只有缺值或泛称时才补节点模式。"""
    names = _fissure_mission_names()
    for value in reported:
        value = value.strip() if isinstance(value, str) else ""
        if value and value.casefold() not in {"mt_railjack", "railjack"}:
            match = names.get(value.casefold())
            if match is None and ("_" in value and not value.startswith("MT_")):
                match = names.get(value.replace("_", " ").casefold())
            zh, en = match or (value, value)
            if i18n.uses_tc_pack():
                official_en = en if match else sol_node(node).get("type") or ""
                if official_en.casefold() != en.casefold():
                    official_en = ""
                return _fissure_mission_tc(value, en, official_en=official_en), en
            localized = (
                term(value, "name").text if i18n.locale_view() and value.startswith("MT_") else ""
            )
            if match is None and not localized:
                pretty = _humanize_unknown_mission(value)
                return pretty, pretty
            return localized or (en if i18n.is_en() else zh), en
    en = ((_load("nodes_en.json") or {}).get(node) or {}).get("type") or sol_node(node).get(
        "type", ""
    )
    zh, en = names.get(en.casefold(), (en, en))
    if i18n.uses_tc_pack():
        return _fissure_mission_tc("", en, official_en=en), en
    return (en if i18n.is_en() else zh), en


def _fissure_mission_tc(reported: str, canonical: str, *, official_en: str) -> str:
    if not canonical:
        return ""
    direct = {
        "skirmish": "/Lotus/Language/Missions/MissionName_Railjack",
        "volatile": "/Lotus/Language/Missions/MissionName_RailjackVolatile",
        "mirror defense": "/Lotus/Language/Missions/MissionName_DualDefense",
        "conjunction survival": "/Lotus/Language/Missions/MissionName_VoidEclipse",
        "salvage": "/Lotus/Language/Missions/MissionName_Purify",
        "infested salvage": "/Lotus/Language/Missions/MissionName_Purify",
    }
    if key := direct.get(canonical.casefold()):
        return language_term(key, official_en=official_en).display()
    code = reported if reported.startswith("MT_") else _export_mission_code(canonical.casefold())
    english = "" if official_en.startswith("MT_") else official_en
    return term(f"mission:{code or canonical}", "name", official_en=english).display()


@lru_cache(maxsize=256)
def _export_mission_code(english: str) -> str:
    matches = [
        code
        for code, value in (_load_file("mission_types_en.json") or {}).items()
        if value.casefold() == english
    ]
    return matches[0] if len(matches) == 1 else ""


def _parse_fissures(raw: dict) -> list[dict]:
    out = []
    for src, is_storm in (("ActiveMissions", False), ("VoidStorms", True)):
        for m in raw.get(src) or []:
            tier, tier_num = fissure_tier(m.get("Modifier") or m.get("ActiveMissionTier") or "")
            node = m.get("Node") or ""
            code = m.get("MissionType") or ""
            mission, mission_key = fissure_mission(node, code)
            out.append(
                {
                    "id": _oid(m.get("_id")),
                    "node": _node_name(node),
                    "nodeKey": node,
                    "missionType": mission,
                    "missionKey": mission_key,
                    "missionCode": code,
                    "tier": tier,
                    "tierNum": tier_num,
                    "isHard": bool(m.get("Hard")),
                    "isStorm": is_storm,
                    "activation": _iso_of(m, "Activation"),
                    "expiry": _iso_of(m, "Expiry"),
                    "enemy": sol_node(m.get("Node", "")).get("enemy", ""),
                }
            )
    return out


def node_level(key: str) -> str:
    """节点敌人等级区间，如 ``33-35级``；无数据返回空串。"""
    lv = (nodes_zh().get(key) or {}).get("level")
    if lv:
        return level_text(lv)
    return ""


def level_text(lv: str) -> str:
    """敌人等级区间：``33-35级`` / ``Lv 33-35``。"""
    return ui("common.level", level=lv)


@lru_cache(maxsize=1)
def _mission_code_by_name() -> dict[str, str]:
    en = _load("missionTypes.json") or {}
    out: dict[str, str] = {}
    for code, rec in en.items():
        name = rec.get("value") if isinstance(rec, dict) else rec
        if isinstance(name, str) and name:
            out.setdefault(name.strip().lower(), code)
    return out
