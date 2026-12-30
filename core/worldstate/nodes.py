"""节点名称、星球归属与路径索引。"""

from __future__ import annotations

import re

from .. import i18n
from ..game_terms import language_term, term
from ..ui_messages import ui

from .tables import _load, path_table_index


# ExportRegions 的索引与 ExportFactions 的旧索引在 10、11 处不同。
_REGION_ENEMIES = {
    0: "Grineer",
    1: "Corpus",
    2: "Infested",
    3: "Orokin",
    5: "Sentient",
    7: "The Murmur",
    8: "Scaldra",
    9: "Techrot",
    10: "Sump Dazannah",
    11: "Fornax Drowners",
    12: "Duviri",
}


def sol_node(key: str) -> dict:
    row = (_load("solNodes.json") or {}).get(key) or {}
    if not row.get("enemy"):
        index = nodes_zh().get(key, {}).get("factionIndex")
        if enemy := _REGION_ENEMIES.get(index):
            return {**row, "enemy": enemy}
    return row


def nodes_zh() -> dict:
    """DE 官方中文节点表：``uniqueName -> {"name", "system"}``。"""
    return _load("nodes_zh.json") or {}


@path_table_index("nodes_en.json", "nodes_zh.json")
def node_display_keys(english, chinese) -> dict[str, str]:
    """按官方中英全名和星区反查节点键。"""
    out = {}
    english, chinese = english or {}, chinese or {}
    for key in dict.fromkeys((*english, *chinese)):
        rows = [t.get(key) or {} for t in (english, chinese)]
        systems = {r.get("system") for r in rows}
        if "Eris Mortem" in systems:
            systems.update(("Eris", "阋神星"))
        for row in rows:
            if name := row.get("name"):
                for system in systems:
                    if system:
                        out.setdefault(f"{name} ({system})".casefold(), key)
    return out


# 缓存与源表同寿命。_load 清缓存后换表，下一次查询重建索引。
_SOL_NODE_INDEX: tuple[dict, dict[str, str], dict[tuple[str, str], str]] | None = None


def _sol_node_index(table: dict) -> tuple[dict, dict[str, str], dict[tuple[str, str], str]] | None:
    global _SOL_NODE_INDEX
    cached = _SOL_NODE_INDEX
    if cached is not None and cached[0] is table:
        return cached
    first_by_name: dict[str, str] = {}
    first_by_planet: dict[tuple[str, str], str] = {}
    for key, info in table.items():
        if not isinstance(info, dict):
            continue
        value = info.get("value") or ""
        if not isinstance(value, str):
            # 坏表保留旧扫描行为，包括在遇到坏项之前已经精确命中的查询。
            return None
        head, _, tail = value.strip().lower().partition("(")
        name = head.strip()
        first_by_name.setdefault(name, key)
        first_by_planet.setdefault((name, tail.rstrip(")").strip()), key)
    cached = (table, first_by_name, first_by_planet)
    _SOL_NODE_INDEX = cached
    return cached


def _node_label_key(value: str) -> str:
    return " ".join(value.casefold().replace("-", " ").split())


@path_table_index("nodes_en.json", "nodes_zh.json", "solNodes.json")
def _source_node_keys(english, chinese, legacy):
    names = {}
    for key, row in english.items():
        names.setdefault((_node_label_key(row["name"]), row["system"].casefold()), key)
        if local := chinese.get(key, {}).get("name"):
            names.setdefault((_node_label_key(local), row["system"].casefold()), key)
    for key, row in legacy.items():
        value = row.get("value") or ""
        match = _PLANET_RE.search(value)
        if match:
            system = _REGION_ALIASES.get(match[1], match[1]).casefold()
            names.setdefault((_node_label_key(value[: match.start()]), system), key)
    return names


def source_node_key(node: str, region: str) -> str:
    """掉落来源仅接受同节点同星区的绑定。"""
    return _source_node_keys().get(
        (_node_label_key(node), _REGION_ALIASES.get(region, region).casefold()), ""
    )


def node_key_of(mission: str, planet: str) -> str:
    """按「任务名 + 星球」反查节点 key，用于接外部静态表（如结合目标）。

    ``solNodes.json`` 的 value 形如 ``Tikal (Earth)``，据此与联合目标表里
    的 ``{"mission": "Tikal", "planet": "Earth"}`` 对齐。

    Args:
        mission: 节点英文名，如 ``Tikal``。
        planet: 星球英文名，如 ``Earth``。

    Returns:
        节点 key（如 ``ClanNode3``）；查不到时返回空串。
    """
    if not mission:
        return ""
    want_node = _PLANET_RE.sub("", mission).strip().lower()  # 去掉 "(Unconfirmed)" 之类注解
    want_node = want_node.replace("-", " ")  # E-Prime == E Prime
    want_planet = (planet or "").strip().lower()
    if want_planet == "eris mortem":
        want_planet = "eris"
    table = _load("solNodes.json") or {}
    indexed = _sol_node_index(table)
    if indexed is not None:
        _, first_by_name, first_by_planet = indexed
        return first_by_planet.get((want_node, want_planet), first_by_name.get(want_node, ""))
    hits: list[str] = []
    for key, info in table.items():
        if not isinstance(info, dict):
            continue
        value = (info.get("value") or "").strip().lower()
        head, _, tail = value.partition("(")
        if head.strip() != want_node:
            continue
        hits.append(key)
        if tail.rstrip(")").strip() == want_planet:
            return key
    return hits[0] if hits else ""


# 星球/区域中文名（点位名保留英文，仅汉化括号内的星球）
PLANET_CN = {
    "Earth": "地球",
    "Venus": "金星",
    "Mercury": "水星",
    "Mars": "火星",
    "Phobos": "火卫一",
    "Ceres": "谷神星",
    "Jupiter": "木星",
    "Europa": "欧罗巴",
    "Saturn": "土星",
    "Uranus": "天王星",
    "Neptune": "海王星",
    "Pluto": "冥王星",
    "Sedna": "赛德娜",
    "Eris": "死之阋神星",
    "Deimos": "火卫二",
    "Lua": "月球",
    "Void": "虚空",
    "Veil": "面纱",
    "Kuva Fortress": "赤毒要塞",
    "Zariman": "扎里曼",
    "Duviri": "双衍王境",
    "Fornax": "熔城",
    "FORNAX": "熔城",
    "Perita": "佩里塔",
    "Eris Mortem": "死之阋神星",
    "Ambulas": "安布拉斯",
}

# 区域身份来自 ExportRegions 的区域语言键。Lua 与 Deimos 的同名
# Locations 键分别指 Cervantes 与火卫一的空战节点。
_REGION_LANGUAGE_KEYS = {
    "Mercury": "Locations/Mercury",
    "Venus": "Locations/Venus",
    "Earth": "Locations/Earth",
    "Mars": "Locations/Mars",
    "Phobos": "Locations/Phobos",
    "Ceres": "Locations/Ceres",
    "Jupiter": "Locations/Jupiter",
    "Europa": "Locations/Europa",
    "Saturn": "Locations/Saturn",
    "Uranus": "Locations/Uranus",
    "Neptune": "Locations/Neptune",
    "Pluto": "Locations/Pluto",
    "Sedna": "Locations/Sedna",
    "Eris": "Locations/Eris",
    "Deimos": "InfestedMicroplanet/SolarMapDeimosName",
    "Lua": "Locations/Moon",
    "Void": "Locations/Void",
    "Kuva Fortress": "Locations/Fortress",
    "Zariman": "Zariman/ZarimanRegionName",
    "Duviri": "Locations/Duviri",
    "Höllvania": "1999/1999MapName",
    "Sanctum Anatomica": "Entrati/SolarMapEntratiLabsShortcut",
    "Dark Refractory, Deimos": "TauPrequel/TauPrequelFinal/TauRegion",
    "Fornax": "TauMafia/FornaxTitle",
    "Perita": "TauHighMoon/TauHighMoonName",
    "Eris Mortem": "Locations/Eris",
    "Earth Proxima": "Locations/Earth_SPACE",
    "Venus Proxima": "Locations/Venus_SPACE",
    "Ceres Proxima": None,
    "Jupiter Proxima": "Locations/Jupiter_SPACE",
    "Saturn Proxima": "Locations/Saturn_SPACE",
    "Uranus Proxima": "Locations/Uranus_SPACE",
    "Neptune Proxima": "Locations/Neptune_SPACE",
    "Pluto Proxima": "Locations/Pluto_SPACE",
    "Veil Proxima": "Locations/DeepSpace_SPACE",
    "Derelict": "Locations/Derelict",
    "Conclave": "Locations/Conclave",
    "Dojo": "Locations/Dojo",
    "Sanctuary": "Locations/RelayStationSanctuary",
}

_REGION_ALIASES = {
    "Eris": "Eris Mortem",
    "阋神星": "Eris Mortem",
    "死之阋神星": "Eris Mortem",
    "Veil": "Veil Proxima",
    "Sanctum": "Sanctum Anatomica",
    "FORNAX": "Fornax",
}

_REGION_DISPLAY_ZH = {
    "Höllvania": "霍瓦尼亚",
    "Sanctum": "解剖圣所",
    "Sanctum Anatomica": "解剖圣所",
    "Dark Refractory, Deimos": "深溯池，火卫二",
    "Fornax": "熔城",
    "Perita": "佩里塔",
    "Eris Mortem": "死之阋神星",
    "Derelict": "遗迹船",
    "Conclave": "武形秘仪",
    "Dojo": "道场",
    "Sanctuary": "圣殿",
    **{
        f"{planet} Proxima": f"{name}比邻星域"
        for planet, name in PLANET_CN.items()
        if f"{planet} Proxima" in _REGION_LANGUAGE_KEYS
    },
}


def planet_name(planet_en: str) -> str:
    """通过显式区域身份显示星区，保留既有简中别名。"""
    if planet_en == "Eris":
        planet_en = "Eris Mortem"
    if i18n.uses_tc_pack() and (
        key := _REGION_LANGUAGE_KEYS.get(_REGION_ALIASES.get(planet_en, planet_en))
    ):
        return language_term("/Lotus/Language/" + key, official_en=planet_en).text
    if i18n.is_en():
        return planet_en
    return PLANET_CN.get(planet_en, _REGION_DISPLAY_ZH.get(planet_en, planet_en))


_PLANET_RE = re.compile(r"\(([^)]+)\)\s*$")

_NODE_KEY_RE = re.compile(r"(?:SolNode|EventNode|ClanNode|SettlementNode|HubNode|TauNode)\d+.*")

_TC_NODE_NAME_UNAVAILABLE = "節點名稱暫缺"


def legacy_node_field(node_key: str, field: str) -> tuple[str, str]:
    """由旧节点表读取同键的英文名称或区域。"""
    info = sol_node(node_key)
    value = (info.get("value") or "").strip()
    match = _PLANET_RE.search(value)
    if field == "system":
        return (match[1].strip() if match else "", "solNodes.json")
    if match:
        value = value[: match.start()].strip()
    return ("" if _NODE_KEY_RE.fullmatch(value) else value, "solNodes.json")


def _localized_node_parts(node_key: str) -> tuple[str, str]:
    """为英文及繁中卡面分别提供节点名和星区。"""
    name = term(f"node:{node_key}", "name")
    system = term(f"node:{node_key}", "system").text
    if name.resolved_locale:
        label = (
            planet_name(name.text) if name.source == "solNodes.json" and not system else name.text
        )
    else:
        label = _TC_NODE_NAME_UNAVAILABLE if i18n.uses_tc_pack() else "Node name unavailable"
    return label, system


def _node_name(node_key: str) -> str:
    """分别查节点和星区。当前客户端未收录的历史节点沿用同键英文原名。"""
    if not node_key:
        return ""
    if i18n.is_en():
        label, system = _localized_node_parts(node_key)
        if not system:
            return label
        if i18n.uses_tc_pack():
            return ui("cycles.phase", phase=label, state=system)
        return f"{label} ({system})"
    zh = nodes_zh().get(node_key)
    if zh and zh.get("name"):
        return f"{zh['name']}（{zh['system']}）" if zh.get("system") else zh["name"]
    info = sol_node(node_key)
    name = info.get("value") or node_key
    if _NODE_KEY_RE.fullmatch(name):
        label = "节点名称暂缺"
        if system := legacy_node_field(node_key, "system")[0]:
            return ui("cycles.phase", phase=label, state=planet_name(system))
        return label
    if node_key.endswith("HUB"):
        return name
    if name.strip() in PLANET_CN:
        return PLANET_CN[name.strip()]
    if (m := _PLANET_RE.search(name)) and m[1].strip() in PLANET_CN:
        return name[: m.start()].rstrip() + f"（{PLANET_CN[m[1].strip()]}）"
    return name


def release_node_index():
    global _SOL_NODE_INDEX
    _SOL_NODE_INDEX = None
