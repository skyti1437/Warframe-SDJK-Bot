"""指令目录与全局可见性，指令处理和管理端使用同一份规则。"""

from __future__ import annotations
from pathlib import Path
from typing import Any, NamedTuple
import json
from .parser import COMMAND_ALIASES, COMMAND_ALIASES_EN

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "_conf_schema.json"
GLOBAL_PROTECTED_COMMANDS = frozenset({"help", "status", "wm", "bounty"})
ENGINE_REQUIRED_COMMANDS = frozenset({"damage", "scandamage", "loadoutrecommend", "riventraits"})


class _Command(NamedTuple):
    key: str
    name: str
    name_en: str
    description: str
    description_en: str
    dependencies: tuple[str, ...] = ()
    experimental: bool = False


# 组名和说明用于控制台，触发词沿用解析器词表。依赖标签也标出可选能力。
_COMMAND_GROUPS = {
    ("core", "核心入口", "Core"): (
        _Command("help", "帮助", "Help", "查看可用指令与用法", "List available commands and usage"),
        _Command(
            "status",
            "状态",
            "Status",
            "查看插件版本与订阅状态",
            "Check the version and subscriptions",
        ),
    ),
    ("world", "世界状态与周期", "World State and Cycles"): (
        _Command("timers", "时效", "Timers", "汇总各周期剩余时间", "See time left in each cycle"),
        _Command(
            "today",
            "今日",
            "Today",
            "汇总当前周期轮换与个人待办",
            "View active cycles and personal tasks",
        ),
        _Command(
            "checklist",
            "清单",
            "Checklist",
            "管理个人每日与周常任务清单",
            "Track personal daily and weekly tasks",
        ),
        _Command(
            "cetus",
            "夜灵",
            "Open World Cycles",
            "查看开放世界昼夜与周期",
            "Check open-world cycles",
        ),
        _Command(
            "bounty",
            "赏金",
            "Bounties",
            "查各地区赏金与奖励（含熔城 / 熔城联盟）",
            "Find regional bounties and rewards (incl. Fornax)",
        ),
        _Command(
            "fissures", "裂隙", "Void Fissures", "筛选当前虚空裂隙", "Filter active Void Fissures"
        ),
        _Command("sortie", "突击", "Sortie", "查看每日突击任务", "See today's Sortie missions"),
        _Command(
            "archon", "执刑官", "Archon Hunt", "查看本周执刑官猎杀", "See this week's Archon Hunt"
        ),
        _Command(
            "arbitration",
            "仲裁",
            "Arbitration",
            "查看当前与后续仲裁",
            "See active and upcoming Arbitrations",
        ),
        _Command(
            "arbtable",
            "仲裁表",
            "Arbitration Schedule",
            "查整周仲裁排期",
            "Browse the weekly Arbitration schedule",
        ),
        _Command("alerts", "警报", "Alerts", "查当前警报与奖励", "Find active alerts and rewards"),
        _Command(
            "invasions",
            "入侵",
            "Invasions",
            "查入侵进度与报酬",
            "Check Invasion progress and rewards",
        ),
        _Command("nightwave", "电波", "Nightwave", "查看午夜电波挑战", "See Nightwave challenges"),
        _Command("events", "活动", "Events", "查看限时活动", "See limited-time events"),
        _Command("conclave", "武形秘仪", "Conclave", "查看 PvP 挑战", "See PvP challenges"),
    ),
    ("weekly", "周常与轮换", "Weekly Activities and Rotations"): (
        _Command(
            "deeparchimedea",
            "深层科研",
            "Deep Archimedea",
            "查本周任务与修正",
            "See this week's missions and modifiers",
        ),
        _Command(
            "temporalarchimedea",
            "时光科研",
            "Temporal Archimedea",
            "查本周任务与修正",
            "See this week's missions and modifiers",
        ),
        _Command(
            "descendia",
            "沉沦之地",
            "Descendia",
            "查看本周楼层与复杂化",
            "See this week's floors and complications",
        ),
        _Command("calendar", "日历", "1999 Calendar", "查看 1999 日历", "Browse the 1999 calendar"),
        _Command(
            "incursions",
            "侵袭",
            "Steel Path Incursions",
            "查看钢路每日侵袭节点",
            "See daily Steel Path Incursion nodes",
        ),
        _Command(
            "voidstorms",
            "九重天",
            "Void Storms",
            "查看航道星舰虚空风暴",
            "See active Railjack Void Storms",
        ),
        _Command(
            "incarnon",
            "灵化轮换",
            "Incarnon Rotation",
            "查看灵化之源轮换",
            "See the Incarnon Genesis rotation",
        ),
        _Command(
            "tenet",
            "信条",
            "Tenet Rotation",
            "查轮换信条武器与元素加成",
            "See rotating Tenet weapons and element bonuses",
        ),
        _Command(
            "coda",
            "终幕",
            "Coda Rotation",
            "查轮换终幕武器与元素加成",
            "See rotating Coda weapons and element bonuses",
        ),
        _Command(
            "construction",
            "舰队进度",
            "Fleet Construction",
            "查看舰队建造进度",
            "Check fleet construction progress",
        ),
        _Command(
            "clanrewards",
            "氏族奖励",
            "Clan Rewards",
            "查看每周氏族研究奖励",
            "See weekly clan research rewards",
        ),
    ),
    ("shops", "商店与兑换", "Shops and Exchanges"): (
        _Command(
            "voidtrader",
            "奸商",
            "Void Trader",
            "查 Baro 到访与库存",
            "Check Baro's visits and stock",
        ),
        _Command(
            "dailydeals", "每日特惠", "Daily Deals", "查看 Darvo 每日特惠", "See Darvo's daily deal"
        ),
        _Command(
            "steelpath",
            "钢铁之路",
            "Steel Path Rewards",
            "查看钢铁精华商店轮换",
            "See Teshin's rotating rewards",
        ),
        _Command(
            "slivershop",
            "碎银兑换",
            "Riven Sliver Shop",
            "查看 Palladino 的碎银兑换",
            "See Palladino's Sliver exchanges",
        ),
        _Command(
            "acrichis",
            "言录使",
            "Acrithis",
            "查看言录使周常货单",
            "See Acrithis's weekly wares",
            ("Wiki",),
        ),
        _Command(
            "natahgasa",
            "娜塔喀萨",
            "Natahgasa",
            "查看娜塔喀萨周常商店",
            "See Natahgasa's weekly wares",
            ("Wiki",),
        ),
        _Command(
            "primevault",
            "阿耶",
            "Prime Vault",
            "查看 Prime 出库与阿耶兑换",
            "Browse vaulted Prime items and Aya exchanges",
        ),
        _Command(
            "flashsales",
            "商城折扣",
            "Flash Sales",
            "查看商城限时礼包",
            "See limited-time Market bundles",
        ),
    ),
    ("market", "市场与查价", "Market and Prices"): (
        _Command(
            "wm",
            "市场查价",
            "Market Orders",
            "查物品在售与收购挂单",
            "Look up item sell and buy orders",
            ("WM",),
        ),
        _Command(
            "wr",
            "紫卡",
            "Riven Auctions",
            "查指定武器或未开紫卡的拍卖",
            "Find weapon or unrolled Riven auctions",
            ("WM",),
        ),
        _Command(
            "rm",
            "源紫卡",
            "Veiled Riven Prices",
            "按类别查源紫卡挂单价格",
            "Look up veiled Riven prices by category",
            ("WM",),
        ),
        _Command(
            "xh",
            "玄骸",
            "Adversary Auctions",
            "查玄骸武器拍卖",
            "Look up adversary weapon auctions",
            ("WM",),
        ),
        _Command(
            "rank",
            "排行",
            "Rankings",
            "查交易价格排行与紫卡周报",
            "See market rankings and weekly Riven trends",
            ("WM",),
        ),
        _Command(
            "trend",
            "趋势",
            "Price History",
            "查询物品近期与长期价格走势",
            "See short- and long-term item price trends",
            ("WM",),
        ),
    ),
    ("relics", "遗物与刷取", "Relics and Farming"): (
        _Command(
            "relic",
            "遗物",
            "Relics",
            "查遗物奖励、来源与入库状态",
            "Find Relic rewards, sources, and vault status",
        ),
        _Command(
            "openrelic",
            "开核桃",
            "Relic Runs",
            "根据当前裂隙推荐开遗物",
            "Find Relic runs in active Fissures",
        ),
        _Command(
            "parts",
            "部件",
            "Prime Parts",
            "查 Prime 部件和蓝图来源",
            "Find Prime part and blueprint sources",
        ),
        _Command(
            "farm",
            "刷",
            "Farming Plan",
            "规划整套部件的遗物与刷取节点",
            "Plan Relics and missions for a full set",
        ),
        _Command(
            "ducats",
            "金垃圾",
            "Ducats",
            "按杜卡德价值查询 Prime 部件",
            "List Prime parts by Ducat value",
        ),
        _Command(
            "drops",
            "掉落",
            "Drop Tables",
            "双向查本地掉落表与 MOD 效果检索",
            "Search local drop tables and mod effects",
        ),
        _Command(
            "wfplan",
            "远征",
            "Expedition Plan",
            "按人数、轮数和光体规划 Prime 遗物路线",
            "Plan Prime relic refinement and farming routes",
        ),
        _Command(
            "foundry",
            "缺件",
            "Foundry",
            "记录个人 Prime 部件库存与缺件清单",
            "Track personal Prime part stock and missing pieces",
        ),
        _Command(
            "mastery",
            "精通",
            "Mastery",
            "手动记录个人装备练满与精通进度",
            "Track personal weapon and frame mastery progress",
        ),
    ),
    ("builds", "紫卡与伤害配卡", "Rivens, Damage, and Builds"): (
        _Command(
            "damage",
            "伤害",
            "Damage",
            "计算单次伤害、面板与 DPS",
            "Calculate hit damage, stats, and DPS",
            ("独立引擎",),
        ),
        _Command(
            "scan",
            "识卡",
            "Build Scan",
            "读取配卡截图并校验面板。目前尚未完善，识别较慢且易受遮挡或改名影响，默认关闭。",
            "Read and verify a build screenshot. Recognition is incomplete, slow, and sensitive to hidden slots or renamed weapons. Disabled by default.",
            ("视觉模型",),
            experimental=True,
        ),
        _Command(
            "scandamage",
            "识卡伤害",
            "Build Scan Damage",
            "复用识卡结果复算伤害。识卡尚未完善，识别较慢且易受遮挡或改名影响，默认关闭。",
            "Recalculate damage from a build scan. Recognition is incomplete, slow, and sensitive to hidden slots or renamed weapons. Disabled by default.",
            ("独立引擎",),
            experimental=True,
        ),
        _Command(
            "loadoutrecommend",
            "配卡推荐",
            "Build Recommendations",
            "按武器搜索配装，可按实卡重配",
            "Search for a weapon build, with or without a Riven",
            ("视觉模型", "独立引擎"),
        ),
        _Command(
            "analysis",
            "紫卡分析",
            "Riven Analysis",
            "分析紫卡词条、融合与报价",
            "Analyze Riven stats, splices, and prices",
            ("视觉模型", "独立引擎", "WM"),
        ),
        _Command(
            "riventraits",
            "词条推荐",
            "Riven Reroll Suggestions",
            "看洗卡词条建议与出售参考",
            "See suggested stats and selling references",
            ("独立引擎",),
        ),
        _Command(
            "ranges",
            "词条范围",
            "Riven Stat Ranges",
            "查看可刷出的紫卡词条区间",
            "Look up possible Riven stat ranges",
        ),
        _Command(
            "splice",
            "紫卡融合",
            "Riven Splice",
            "查融合词条的组成配方",
            "Find the stats that make up a splice",
        ),
        _Command(
            "disposition",
            "倾向",
            "Riven Disposition",
            "查看原倾向与统一后的缩放",
            "See original and normalized dispositions",
        ),
        _Command(
            "valence",
            "武器融合",
            "Valence Fusion",
            "计算融合后的元素加成",
            "Calculate the resulting elemental bonus",
        ),
    ),
    ("reference", "资料与推送", "Reference and Push"): (
        _Command(
            "wiki", "维基", "Wiki", "按术语直达维基条目", "Find a matching Wiki page", ("Wiki",)
        ),
        _Command(
            "translate",
            "翻译",
            "Translate",
            "查游戏名称中英对照",
            "Look up Chinese and English game terms",
        ),
        _Command(
            "news", "新闻", "News", "查看最新公告与更新", "Read recent official news and updates"
        ),
        _Command(
            "synthtargets",
            "结合目标",
            "Synthesis Targets",
            "查 Simaris 结合目标",
            "Find Simaris Synthesis Targets",
        ),
        _Command(
            "dun",
            "蹲",
            "Subscriptions",
            "订阅或取消变化推送",
            "Manage subscriptions to change alerts",
            ("推送",),
        ),
    ),
}

COMMAND_CATALOG = {
    command.key: command for commands in _COMMAND_GROUPS.values() for command in commands
}
COMMAND_DESCRIPTIONS = {
    key: (command.description, command.description_en) for key, command in COMMAND_CATALOG.items()
}


def _global_disabled_commands(cfg: dict | None) -> frozenset[str]:
    if cfg is None or "disabled_commands" not in cfg:
        return DEFAULT_DISABLED_COMMANDS
    return _disabled_command_keys(cfg["disabled_commands"])


def _disabled_command_keys(values: Any) -> frozenset[str]:
    if not isinstance(values, list):
        return frozenset()
    return (
        frozenset(key for key in values if isinstance(key, str) and key in COMMAND_ALIASES)
        - GLOBAL_PROTECTED_COMMANDS
    )


def load_schema(path: Path = SCHEMA_PATH) -> dict:
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


DEFAULT_DISABLED_COMMANDS = _disabled_command_keys(
    load_schema().get("disabled_commands", {}).get("default")
)


SEARCH_TERMS = {
    "today": ("今日", "今天", "摘要", "待办", "重置", "daily", "weekly", "rotation"),
    "mastery": (
        "精通",
        "练级",
        "练满",
        "未练满",
        "段位",
        "收藏",
        "mastered",
        "leveling",
        "unfinished",
    ),
    "foundry": (
        "库存",
        "部件",
        "套装",
        "遗物",
        "缺件",
        "铸造厂",
        "Prime",
        "parts",
        "stock",
        "track",
    ),
    "checklist": (
        "自定义",
        "隐藏",
        "显示",
        "打勾",
        "每日",
        "每周",
        "週常",
        "重置",
        "进度",
        "進度",
        "daily",
        "weekly",
        "reset",
    ),
    "drops": (
        "技能强度",
        "技能強度",
        "Ability Strength",
        "词条",
        "詞條",
        "哪掉",
        "出处",
        "出處",
        "哪里刷",
        "哪裡刷",
        "掉率",
        "掉落率",
        "節點",
        "奖励池",
        "噩梦",
        "Hepit",
        "loot",
        "chance",
        "rewards",
    ),
    "wfplan": (
        "精炼",
        "精煉",
        "光体",
        "光體",
        "库存",
        "庫存",
        "遗物规划",
        "遺物規劃",
        "traces",
        "relics",
        "stock",
        "squad",
    ),
    "timers": ("时间", "时间表", "倒计时", "倒數", "什么时候", "重置", "reset", "cycles"),
    "fissures": ("开核桃", "虚空裂隙", "裂縫", "裂隙蹲点", "裂隙蹲點", "void relic", "farming"),
    "trend": (
        "成交量",
        "交易量",
        "走势",
        "走勢",
        "量价",
        "量價",
        "重錘射擊",
        "volume",
        "price history",
    ),
    "wm": ("价格", "價格", "行情", "市场", "市場", "在线卖单", "price", "orders"),
    "farm": ("获取", "掉落", "在哪刷", "哪里刷", "哪裡刷", "来源", "來源", "drop", "source"),
}


def command_index():
    """Static, reviewed examples. The runtime contributes no user-defined aliases."""
    examples = json.loads(
        Path(__file__).with_name("command_examples.json").read_text(encoding="utf-8")
    )
    rows = []
    for (_, group, group_en), commands in _COMMAND_GROUPS.items():
        for cmd in commands:
            aliases = COMMAND_ALIASES.get(cmd.key, set()) | COMMAND_ALIASES_EN.get(cmd.key, set())
            rows.append(
                {
                    "key": cmd.key,
                    "name": [cmd.name, cmd.name_en],
                    "group": [group, group_en],
                    "description": [cmd.description, cmd.description_en],
                    "aliases": sorted(aliases),
                    "keywords": list(SEARCH_TERMS.get(cmd.key, ())),
                    "examples": examples[cmd.key],
                    "engine": cmd.key in ENGINE_REQUIRED_COMMANDS,
                }
            )
    return rows
