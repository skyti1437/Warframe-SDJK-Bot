"""稳定的栏目与显示名。指令、图片主题与会话语言相互独立。"""

from __future__ import annotations

# 栏目标识只用于显示和配色，不参与指令匹配、参数解析或权限判断。
_GROUPS = {
    "world": (
        ("世界状态", "世界狀態", "WORLD STATE"),
        "timers cetus news events construction invasions alerts",
        (
            "OPEN WORLD CYCLES",
            "TIMERS OVERVIEW",
            "NEWS FEED",
            "LIVE EVENTS",
            "CONSTRUCTION",
            "INVASIONS",
            "ALERTS",
        ),
    ),
    "mission": (
        ("任务与挑战", "任務與挑戰", "MISSIONS"),
        "synthtargets conclave bounty incursions sortie archon arbitration arbtable descendia deeparchimedea temporalarchimedea nightwave",
        (
            "SIMARIS TARGETS",
            "CONCLAVE",
            "SYNDICATE BOUNTIES",
            "STEEL PATH",
            "SORTIE",
            "ARCHON HUNT",
            "ARBITRATION SCHEDULE",
            "ARBITRATION TIMETABLE",
            "ARBITRATION",
            "DESCENDIA",
            "DEEP ARCHIMEDEA",
            "TEMPORAL ARCHIMEDEA",
            "NIGHTWAVE",
        ),
    ),
    "rotation": (
        ("每周轮换", "每週輪替", "WEEKLY ROTATION"),
        "incarnon clanrewards",
        ("INCARNON ROTATION", "CLAN REWARDS"),
    ),
    "shop": (
        ("商店与兑换", "商店與兌換", "VENDORS"),
        "slivershop acrichis natahgasa steelpath voidtrader primevault flashsales dailydeals tenet coda",
        (
            "PALLADINO SHOP",
            "ACRITHIS",
            "NATAHGASA",
            "STEEL ESSENCE SHOP",
            "VOID TRADER",
            "PRIME VAULT",
            "STORE BUNDLES",
            "DAILY DEALS",
            "TENET ROTATION",
            "CODA ROTATION",
        ),
    ),
    "relic": (
        ("遗物与掉落", "遺物與掉落", "RELICS & DROPS"),
        "parts farm relic fissures voidstorms openrelic drops foundry",
        (
            "PART SOURCES",
            "FARMING PLAN",
            "VOID RELICS",
            "VOID FISSURES",
            "VOID STORMS",
            "RELIC CRACKING",
            "DROP TABLES",
            "PRIME PARTS",
        ),
    ),
    "market": (
        ("市场行情", "市場行情", "MARKET"),
        "wm trend rank wr rm xh ducats",
        (
            "WARFRAME.MARKET",
            "PRICE TREND",
            "PRICE RANKINGS",
            "RIVEN TRENDS",
            "RIVEN LISTINGS",
            "LICH LISTINGS",
            "DUCAT DIRECTORY",
            "RIVEN AUCTIONS",
            "LICH AUCTIONS",
        ),
    ),
    "riven": (
        ("紫卡资料", "裂罅資料", "RIVENS"),
        "disposition analysis ranges riventraits splice",
        ("RIVEN DISPOSITION", "RIVEN ANALYSIS", "RIVEN RANGES", "RIVEN TRAITS", "RIVEN SPLICING"),
    ),
    "build": (
        ("配装分析", "配裝分析", "LOADOUTS"),
        "loadoutrecommend scan damage valence",
        (
            "BUILD RECOMMENDATIONS",
            "LOADOUT SCAN",
            "DAMAGE CALCULATOR",
            "VALENCE FUSION",
            "CALCULATOR",
        ),
    ),
    "progress": (
        ("个人进度", "個人進度", "PROGRESS"),
        "today checklist mastery calendar",
        ("TODAY", "CHECKLIST", "MASTERY", "1999 CALENDAR"),
    ),
    "guide": (
        ("指令与提醒", "指令與提醒", "COMMANDS"),
        "help dun status",
        ("COMMAND CODEX", "SUBSCRIBE CODEX", "SYSTEM STATUS"),
    ),
    "reference": (
        ("资料库", "資料庫", "CODEX"),
        "wiki",
        ("ITEM SEARCH", "MOD SEARCH"),
    ),
}
_BY_THEME = {slug: key for key, (_, _, themes) in _GROUPS.items() for slug in themes}
_BY_ROUTE = {route: key for key, (_, routes, _) in _GROUPS.items() for route in routes.split()}


def _name(key: str, lang: str) -> str:
    return _GROUPS[key][0][{"zh": 0, "tc": 1}.get(lang, 2)]


def topic(slug: str) -> str:
    return _BY_THEME.get(slug, "")


def for_theme(slug: str, lang: str) -> str:
    key = topic(slug)
    return _name(key, lang) if key else ""


def for_route(route: str, lang: str) -> tuple[str, str]:
    key = _BY_ROUTE.get(route, "reference")
    return key, _name(key, lang)
