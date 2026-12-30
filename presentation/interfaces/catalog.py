"""公开显示字段与组件能力。独立制作工具复用此表，不依赖机器人或游戏数据。"""

from __future__ import annotations

from .card_catalog import CARDS, EXTRA_LABELS, SETS

API = 2
LANGS = ("zh", "tc", "en")
# 每个显示字段只展示宿主准备的值，作者不能拼装价格、时间或脚本。
TITLES = {
    "fissures": ("虚空裂隙", "虛空裂縫", "Void fissures"),
    "timers": ("时效", "週期", "Timers"),
    "wm": ("市场挂单", "市場掛單", "Market orders"),
    "help": ("指令帮助", "指令說明", "Commands"),
    "natahgasa": ("娜塔喀萨", "娜塔咖薩", "Natahgasa"),
    "default": ("通用正文", "通用內文", "Other cards"),
}
LABELS = {
    "era": ("纪元", "紀元", "Era"),
    "mission": ("任务", "任務", "Mission"),
    "node": ("节点", "節點", "Node"),
    "planet": ("星区", "星區", "Region"),
    "tags": ("标记", "標記", "Tags"),
    "faction": ("派系", "派系", "Faction"),
    "remaining": ("剩余", "剩餘", "Time"),
    "section": ("类别", "類別", "Group"),
    "name": ("名称", "名稱", "Name"),
    "phase": ("阶段", "階段", "Phase"),
    "number": ("序号", "序號", "No."),
    "seller": ("玩家", "玩家", "Player"),
    "price": ("单价", "單價", "Price"),
    "quantity": ("数量", "數量", "Qty"),
    "details": ("规格", "規格", "Details"),
    "status": ("状态", "狀態", "Status"),
    "reputation": ("信誉", "信譽", "Rep"),
    "command": ("指令", "指令", "Command"),
    "description": ("用途", "用途", "Description"),
    "offer": ("商品", "商品", "Offer"),
    "costs": ("材料", "材料", "Costs"),
    "limit": ("限购", "限購", "Limit"),
    "count": ("条目", "項目", "Items"),
    "hard": ("钢铁", "鋼鐵", "Steel Path"),
    "storm": ("九重天", "九重天", "Railjack"),
    "ingame": ("游戏在线", "遊戲中", "In game"),
    "page": ("页", "頁", "Page"),
    "sample": ("模拟数据", "模擬資料", "Sample data"),
    "empty": ("暂无匹配数据", "暫無符合資料", "No matching entries"),
    "fallback": ("详情", "詳情", "Details"),
}
# 保留所有必需显示项。空值只占据表格位置，不产生单独的空标签。
FIELDS = {
    "fissures": ("era", "mission", "node", "planet", "tags", "faction", "remaining"),
    "timers": ("section", "name", "phase", "remaining"),
    "wm": ("number", "seller", "price", "quantity", "details", "status", "reputation"),
    "help": ("section", "command", "description"),
    "natahgasa": ("offer", "costs", "limit"),
    "default": (),
}
GROUPS = {
    "fissures": ("era", "planet", "faction", "mission"),
    "timers": ("section",),
    "help": ("section",),
    # 市场编号与可复制密语一一对应，不提供重排。
    "wm": (),
    "natahgasa": (),
    "default": (),
}
METRICS = {
    "fissures": ("count", "hard", "storm"),
    "wm": ("count", "ingame"),
    "help": ("count",),
    "timers": ("count",),
    "natahgasa": ("count",),
    "default": (),
}
# 老起点固定为六张卡。作者选择其他卡片时再加入，不占原包的图片额度。
BASE_CARDS = tuple(FIELDS)
SCENARIOS = {
    "fissures": ("long", "30", "60", "90"),
    "natahgasa": ("late",),
    "wm": ("missing",),
    "timers": ("missing",),
}
FIXED_PAGES = {"default", "wm"}
COLLECTIONS = {k: tuple(v) for k, v in SETS.items()}
LABELS.update(EXTRA_LABELS)
for _key, _spec in CARDS.items():
    TITLES[_key] = _spec.title
    FIELDS[_key] = _spec.columns
    GROUPS[_key] = _spec.groups
    METRICS[_key] = ("count",)
    SCENARIOS[_key] = ("long", "missing")
    if _spec.fixed:
        FIXED_PAGES.add(_key)


def cases_for(route):
    return ("normal", "empty", *SCENARIOS.get(route, ()))


# 界面只调整已有宿主控件的排布，权限和操作内容不出现在包内。
SLOTS = {
    "fissure-watch": ("filters", "results", "watch"),
    "loadout-compare": ("summary", "controls", "results"),
    "query-board": ("summary", "filters", "results"),
    "player-tools": ("summary", "tools"),
    "collection": ("tabs", "summary", "items"),
    "loadout-studio": ("summary", "metrics", "editor"),
    "expedition": ("controls", "plan"),
}
NAV = (
    "overview",
    "commands",
    "settings",
    "data",
    "push",
    "stats",
    "vision",
    "engine",
    "appearance",
    "maint",
    "about",
)
BLOCKS = ("health", "activity", "shortcuts", "attention")
ACCENTS = ("ink", "muted", "accent")
COLOR_KEYS = ("base", "surface", "ink", "muted", "accent")
DEFAULTS = {
    "light": {
        "base": "#FAF8F2",
        "surface": "#F1EDE2",
        "ink": "#202C35",
        "muted": "#505C64",
        "accent": "#7B4E1B",
    },
    "dark": {
        "base": "#091523",
        "surface": "#132637",
        "ink": "#EBF3F6",
        "muted": "#ABC0CE",
        "accent": "#ECC688",
    },
}


def label(key, lang="zh"):
    return (LABELS.get(key) or TITLES[key])[LANGS.index(lang) if lang in LANGS else 0]
