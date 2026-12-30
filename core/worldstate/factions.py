"""派系名称与任务敌人。"""

from __future__ import annotations

from .. import i18n
from ..game_terms import game_label, term

from .tables import _load, _load_file


# 派系显示名。
#
# ⚠️ 直接用 **DE 官方导出的 Faction 表**（build_de_data.py 由 ExportFactions +
#    官方简中词表重建 factionsData.json），不再手工维护例外表：
#      Grineer / Corpus / Infestation / SENTIENT 官方保留英文；
#      奥罗金 / 合一众 / 低语者 / 炽蛇军 / 科腐者 / 血色面纱 官方有中文译名。
#    （旧实现硬编 FC_MITW -> 墙中人，与官方表的「低语者」不一致；
#      FC_SCALDRA / FC_TECHROT 也因缺少例外表条目而回落成英文。）
# 逐条对照数据与禁用词表见 tests/test_translation_locale.py。
_FACTION_CN: dict[str, str] = {}


def faction_name(code: str) -> str:
    """派系显示名。

    优先取官方简中表（``factionsData.json``）；表里没有的代码再回落到英文原值，
    与游戏内客户端显示一致（不会自己拼中文）。

    Args:
        code: 派系代码（如 ``FC_GRINEER``）或已是英文名（如 ``Grineer``）。

    Returns:
        显示用派系名。
    """
    if code and code.casefold() == "crossfire":
        return (
            "Crossfire"
            if i18n.current_lang() == "en"
            else game_label(
                "/Lotus/Language/Missions/MissionName_Crossfire", "多方交战", "Crossfire"
            )
        )
    if i18n.uses_tc_pack() and code:
        if code.casefold() == "infested":
            code = "FC_INFESTATION"
        if not code.startswith("FC_"):
            key = code.strip().casefold()
            code = _COMMUNITY_FACTION_CODE.get(key, code)
            if not code.startswith("FC_"):
                ids = [
                    name
                    for name, record in (_load_file("factionsData_en.json") or {}).items()
                    if isinstance(record, dict) and record.get("value", "").casefold() == key
                ]
                if len(ids) == 1:
                    code = ids[0]
        return term(f"faction:{code}", "name").display()
    if code in _FACTION_CN:
        return _FACTION_CN[code]
    v = (_load("factionsData.json") or {}).get(code)
    if isinstance(v, dict):
        return _FACTION_CN.get(v.get("value", ""), v.get("value", code))
    return code


_COMMUNITY_FACTION_CODE = {
    "grineer": "FC_GRINEER",
    "corpus": "FC_CORPUS",
    "infested": "FC_INFESTATION",
    "infestation": "FC_INFESTATION",
    "orokin": "FC_OROKIN",
    "corrupted": "FC_CORRUPTED",
}
