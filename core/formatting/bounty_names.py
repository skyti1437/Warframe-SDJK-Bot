"""赏金区域与阶段名。"""

from __future__ import annotations

from .. import i18n
from ..de_worldstate import faction_name
from ..game_terms import language_term
from ..ui_messages import ui


# ---------------------------------------------------------------------------
# 赏金 / 结合目标 / 建造进度 / 深层科研
# ---------------------------------------------------------------------------

SYNDICATE_BOUNTY = {
    "Ostrons": "希图斯（地球）",
    "Solaris United": "奥布山谷（金星）",
    "Entrati": "英择谛（魔胎之境）",
    "The Hex": "六人组（1999）",
    "EntratiLab": "解剖圣所（实验室）",
    "HexCity": "霍瓦尼亚（1999）",
    "Holdfasts": "羽化之穹（扎里曼）",
    "TauFornax": "熔城（熔城联盟）",
}

_SYNDICATE_BOUNTY_EN = {
    "Ostrons": "Cetus (Earth)",
    "Solaris United": "Fortuna (Venus)",
    "Entrati": "Necralisk (Cambion Drift)",
    "The Hex": "The Hex (1999)",
    "EntratiLab": "Sanctum Anatomica (Lab)",
    "HexCity": "Höllvania (1999)",
    "Holdfasts": "Chrysalith (Zariman)",
    "TauFornax": "Fornax (Fornax Alliance)",
}

_BOUNTY_LOCATIONS = {
    "Ostrons": ("/Lotus/Language/Locations/CetusHub", "/Lotus/Language/Locations/Earth"),
    "Solaris United": (
        "/Lotus/Language/Locations/SolarisUnitedHub",
        "/Lotus/Language/Locations/Venus",
    ),
    "Entrati": (
        "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosHubName",
        "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosName",
    ),
    "The Hex": (
        "/Lotus/Language/1999/MessengerHexName",
        "/Lotus/Language/1999/HexSyndicateCategoryName",
    ),
    "EntratiLab": (
        "/Lotus/Language/Entrati/SolarMapEntratiLabsShortcut",
        "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosName",
    ),
    "HexCity": (
        "/Lotus/Language/1999/1999MapName",
        "/Lotus/Language/1999/HexSyndicateCategoryName",
    ),
    "Holdfasts": (
        "/Lotus/Language/Zariman/ZarimanHubName",
        "/Lotus/Language/Zariman/ZarimanRegionName",
    ),
    "TauFornax": (
        "/Lotus/Language/TauMafia/FornaxTitle",
        "/Lotus/Language/TauFornaxSyndicate/TauFornaxSyndicateName",
    ),
}


def _synd_title(key: str) -> str:
    """赏金地区显示名（SYNDICATE_BOUNTY 的双语取值）。"""
    if i18n.uses_tc_pack():
        location, region = _BOUNTY_LOCATIONS.get(key, ("", ""))
        if key == "TauFornax" and any(
            language_term(k).resolved_locale != "tc" for k in (location, region)
        ):
            return ui("bounty.fornax")
        if location and region:
            return ui(
                "bounty.location",
                location=language_term(location).text,
                region=language_term(region).text,
            )
    return (_SYNDICATE_BOUNTY_EN if i18n.is_en() else SYNDICATE_BOUNTY).get(key, key)


# 赏金里写死的中文标签 / 池键 → 英文（只在英文模式用；池键见 core/data/bounty_pools.json）
_BOUNTY_LABEL_EN = {
    "合一众": "Narmer",
    "钢铁之路": "Steel Path",
    "社区观测": "Community-observed",
    "隔离库1阶": "Isolation Vault Tier 1",
    "隔离库2阶": "Isolation Vault Tier 2",
    "隔离库3阶": "Isolation Vault Tier 3",
}


def _bl(text: str) -> str:
    """赏金标签双语：英文模式按 `` · `` 分段逐段换成英文，查不到的原样保留。"""
    if not text:
        return text
    if i18n.uses_tc_pack():
        labels = {
            "钢铁之路": lambda: language_term("/Lotus/Language/Labels/HardModeShort").text,
            "合一众": lambda: faction_name("FC_NARMER"),
            "社区观测": lambda: ui("bounty.community_observed"),
        }
        return " · ".join(
            labels[label]() if label in labels else _vault_tier_name(label)
            for label in text.split(" · ")
        )
    if not i18n.is_en():
        return text
    return " · ".join(_BOUNTY_LABEL_EN.get(t, t) for t in text.split(" · "))


# 隔离库三档在 DE 侧 jobType 为空，任务名只能按奖励池标签回填。
# 官方简中文案（languages_zh 的 NecraloidStanding*ItemDesc）里叫「等级 1 / 2 / 3 隔离库赏金」，
# 直接用池键「隔离库1阶」当任务名玩家对不上。
_VAULT_TIER_NAME = {
    "隔离库1阶": "1 级隔离库赏金",
    "隔离库2阶": "2 级隔离库赏金",
    "隔离库3阶": "3 级隔离库赏金",
}

_VAULT_TIER_UI = {
    "隔离库1阶": "bounty.vault_tier_1",
    "隔离库2阶": "bounty.vault_tier_2",
    "隔离库3阶": "bounty.vault_tier_3",
}


def _vault_tier_name(tag: str) -> str:
    key = _VAULT_TIER_UI.get(tag)
    if key:
        return ui(key)
    return _BOUNTY_LABEL_EN.get(tag, tag) if i18n.is_en() else _VAULT_TIER_NAME.get(tag, tag)
