"""共享的文字量测、表格识别和排版规则。颜色与缓存由各自的渲染入口提供。"""

from __future__ import annotations
import re
import sys
from functools import lru_cache
from itertools import zip_longest
from types import ModuleType

if "." in __package__:
    from ..core import i18n
    from ..core.ui_messages import ui
    from ..core.card_document import MAX_BODY_LINES, _kv_partition, _POL_MARK_RE, _SEG_MARK_RE
    from ..core.card_text import _ranges_cells, parse_ranges
    from ..core.card_fonts import SS
else:
    from core import i18n
    from core.ui_messages import ui
    from core.card_document import MAX_BODY_LINES, _kv_partition, _POL_MARK_RE, _SEG_MARK_RE
    from core.card_text import _ranges_cells, parse_ranges
    from core.card_fonts import SS

# 两版共用的只读词表。配色和需要单独扩充的简中任务词留在各渲染器。
ELEMENT_WORDS: tuple[str, ...] = (
    "磁力",
    "辐射",
    "腐蚀",
    "毒气",
    "病毒",
    "爆炸",
    "冲击",
    "穿刺",
    "切割",
    "火焰",
    "冰冻",
    "电击",
    "毒素",
)
FACTION_WORDS: tuple[str, ...] = (
    "Grineer",
    "Corpus",
    "Infested",
    "Sentient",
    "Corrupted",
    "奥罗金",
    "低语者",
    "低语",
    "合一众",
    "炽蛇军",
    "科腐者",
    "熔城溺亡党",
    "污沼派达扎纳",
)
_MISSION_TYPE_WORDS_TC = (
    "INFESTED 資源回收",
    "星際航道接合點",
    "前哨戰 + 刺殺",
    "黑暗戰區戰爭",
    "Follie 的狩獵",
    "傳承細胞收割",
    "傳承細胞捕獲",
    "資源回收",
    "物資回收",
    "移動防禦",
    "鏡像防禦",
    "元素轉換",
    "虛空洪潮",
    "虛空覆湧",
    "虛空連崩",
    "虛空決戰",
    "虛空天使",
    "聯結生存",
    "聖殿突襲",
    "無盡巡迴",
    "自由探索",
    "墮落淵獄",
    "祭壇防禦",
    "佩麗塔叛亂",
    "車隊護送",
    "武形秘儀",
    "奧影母艇",
    "競技場",
    "前哨戰",
    "衰變庫",
    "殲滅",
    "間諜",
    "防禦",
    "攔截",
    "挖掘",
    "救援",
    "捕獲",
    "破壞",
    "刺殺",
    "中斷",
    "爆發",
    "轉化",
    "煉金",
    "強襲",
    "叛逃",
    "生存",
    "清剿",
    "清巢",
    "回收",
    "淨化",
    "伏擊",
    "劫持",
    "爬升",
    "揚升",
    "對峙",
    "追擊",
    "突襲",
    "追討",
    "搗毀",
    "奧影",
)
_ELEMENT_WORDS_TC = (
    "衝擊",
    "穿刺",
    "切割",
    "火焰",
    "冰凍",
    "電擊",
    "毒素",
    "病毒",
    "腐蝕",
    "輻射",
    "爆炸",
    "毒氣",
    "磁力",
    "處決",
    "桃源",
)
_PANEL_EXTRA_ELEMENTS_TC = ("虛空", "真實", "Tau")
_FACTION_WORDS_TC = (
    "焚市沉溺幫",
    "合污流達贊納",
    "喃喃者",
    "赤毒",
    "那爾邁",
    "清剿隊",
    "科腐者",
    "渡域",
    "血色面紗",
    "Infestation",
    "SENTIENT",
)

MISSION_TYPE_WORDS_EN: tuple[str, ...] = (
    "Infested Salvage",
    "Ascension",
    "Faceoff",
    "Follie's Hunt",
    "Netracell",
    "Rush",
    "Sanctuary Onslaught",
    "Sector Wars",
    "Shrine Defense",
    "Solar Rail Junction",
    "The Circuit",
    "The Descendia",
    "The Perita Rebellion",
    "Mobile Defense",
    "Mirror Defense",
    "Void Armageddon",
    "Void Cascade",
    "Void Flood",
    "Legacyte Harvest",
    "Free Roam",
    "Extermination",
    "Exterminate",
    "Excavation",
    "Interception",
    "Assassination",
    "Disruption",
    "Sabotage",
    "Survival",
    "Defection",
    "Alchemy",
    "Defense",
    "Capture",
    "Rescue",
    "Hijack",
    "Skirmish",
    "Assault",
    "Orphix",
    "Pursuit",
    "Rathuum",
    "Volatile",
    "Convoy",
    "Racket",
    "Mayhem",
    "Spy",
    "Hive",
    "Arena",
    "Conclave",
)
ELEMENT_WORDS_EN: tuple[str, ...] = (
    "Magnetic",
    "Radiation",
    "Corrosive",
    "Electricity",
    "Toxin",
    "Viral",
    "Blast",
    "Gas",
    "Heat",
    "Impact",
    "Puncture",
    "Slash",
)
FACTION_WORDS_EN: tuple[str, ...] = (
    "Grineer",
    "Corpus",
    "Infested",
    "Sentient",
    "Corrupted",
    "Orokin",
    "Murmur",
    "Narmer",
    "Scaldra",
    "Technocyte",
    "Techrot",
    "Fornax Drowners",
    "Sump Dazannah",
)
_MISSION_TYPE_SET_EN = frozenset(MISSION_TYPE_WORDS_EN)
_ELEMENT_SET_EN = frozenset(ELEMENT_WORDS_EN)
_FACTION_SET_EN = frozenset(FACTION_WORDS_EN)


_LEAD_TYPE_RE_EN = re.compile(
    "^(?:" + "|".join(re.escape(w) for w in MISSION_TYPE_WORDS_EN) + ")(?![A-Za-z])"
)

_KEY_COL_SHARE = 0.46
_BUILD_MOD_COLUMNS = ((0, 60), (78, 246), (340, 57), (414, 59), (490, 183), (690, 156), (861, 148))
_BUILD_MOD_COLUMNS_EN = (
    (0, 60),
    (77, 229),
    (322, 68),
    (406, 70),
    (492, 186),
    (694, 157),
    (867, 142),
)
_BUILD_EQUIPMENT_COLUMNS = ((0, 124), (148, 930))
_BUILD_NUMBER_COLUMNS = frozenset({2, 3, 5, 6})
_W_L = r"(?:^|(?<=[\s　｜（]))"  # 词左边界
_W_R = r"(?=[\s　｜（）、/]|$)"  # 词右边界
_W_L_EN = r"(?:^|(?<=[\s　｜(,]))"
_W_R_EN = r"(?=[\s　｜(),.:;/]|$)"
_EMOJI_RE = re.compile(
    "[\U0001f000-\U0001fbff\u2600-\u2604\u2606-\u2609\u260a-\u26ff"
    "\u2700-\u27bf\u2b00-\u2bff\u2300-\u23ff\ufe0f\u2049\u203c\u2b50]"
)
# 排版时避免这些标点单独出现在行首。
_NO_LINE_START = frozenset("］）」』】》〕、。，；：！？,.;:!?)]}%")
# 标题按子串识别。新增分类要同步更新 tests/test_render_parse.py 的正反例。
_TABLE_TITLE_PATTERNS = (
    "仲裁时间表",
    "指令一览",
    "可蹲类型",  # 2026-10-11：蹲帮助卡「类型　说明」两列对齐（与指令一览同一套语法文档排版）
    "侵袭",
    "价格排行",
    "紫卡热度",
    "遗物入库",
    "遗物出库",
    "遗物列表",
    "部件出处",
    "虚空商人",  # 奸商当期货单：两列 ×（名称/杜卡德/现金）六列网格
    "九重天虚空风暴",  # 2026-09-27：节点/类型/剩余时间 三列（原来用 ｜ 串联）
    "仲裁排期",  # 2026-09-27：时间/节点（星球）/类型/派系/[评级] 分列
    "结合仪式目标",  # 2026-09-27：名称/节点/类型（派系）三列
    "词条范围",  # 2026-10-23：紫卡词条范围卡「词条　区间」两列对齐
    "紫卡融合",  # 2026-10-24：融合词条 / 原词条一 / 原词条二 三列
    "配卡推荐 · ",  # 槽位、MOD、等级、容量和收益
)
_TABLE_TITLE_PATTERNS_EN = (
    "arbitration schedule",
    "arbitration timetable",
    "command list",
    "watch types",
    "incursion",
    "price ranking",
    "riven trends",
    "relics entering",
    "relics leaving",
    "relic list",
    "part sources",
    "void trader",
    "void storms",
    "synthesis targets",
    "stat ranges",
    "riven splic",
    "build recommendations · ",
)
_SUBSCRIBE_TITLE_TC = "訂閱"
_FISSURE_COLS = ("chip", "mission", "node", "faction", "chip", "timer")
_BARO_COLS = ("product", "value", "value")
_CARD_TABLE_HEADERS = {
    ("纪元", "类型", "节点", "派系", "标记"): _FISSURE_COLS,
    ("Tier", "Type", "Node", "Faction", "Tags"): _FISSURE_COLS,
    ("Era", "Type", "Node", "Faction", "Tags"): _FISSURE_COLS,
    ("纪元", "节点", "类型"): ("chip", "node", "mission", "timer"),
    ("Era", "Node", "Type"): ("chip", "node", "mission", "timer"),
    ("纪元", "类型", "节点", "标记", "剩余"): ("chip", "mission", "node", "chip", "timer"),
    ("Era", "Type", "Node", "Tags", "Left"): ("chip", "mission", "node", "chip", "timer"),
    ("稀有度", "奖励", "杜卡德", "白金", "杜/p"): ("chip", "reward", "ducats", "value", "value"),
    ("Rarity", "Reward", "Ducats", "Plat", "D/p"): ("chip", "reward", "ducats", "value", "value"),
    ("阶段", "节点", "类型", "限制"): ("value", "node", "mission", "prose"),
    ("Stage", "Node", "Type", "Modifier"): ("value", "node", "mission", "prose"),
    ("阶段", "节点", "类型", "等级"): ("value", "node", "mission", "value"),
    ("Stage", "Node", "Type", "Level"): ("value", "node", "mission", "value"),
    ("类型", "派系", "等级", "地点"): ("mission", "faction", "value", "node"),
    ("Type", "Faction", "Level", "Location"): ("mission", "faction", "value", "node"),
    ("时间", "节点（星球）", "类型", "派系", "评级"): (
        "value",
        "node",
        "mission",
        "faction",
        "rating",
    ),
    ("Time", "Node (Planet)", "Type", "Faction", "Rating"): (
        "value",
        "node",
        "mission",
        "faction",
        "rating",
    ),
    ("时间", "节点", "星球", "类型", "派系", "评级"): (
        "value",
        "node",
        "node",
        "mission",
        "faction",
        "rating",
    ),
    ("Time", "Node", "Planet", "Type", "Faction", "Rating"): (
        "value",
        "node",
        "node",
        "mission",
        "faction",
        "rating",
    ),
    ("警报", "节点", "类型", "等级", "奖励"): (
        "name",
        "node",
        "mission",
        "value",
        "prose",
        "timer",
    ),
    ("Alert", "Node", "Type", "Level", "Reward"): (
        "name",
        "node",
        "mission",
        "value",
        "prose",
        "timer",
    ),
    ("商品", "折后", "原价", "余量"): ("name", "value", "value", "value", "timer"),
    ("Item", "Sale", "Original", "Stock"): ("name", "value", "value", "value", "timer"),
    ("商品", "杜卡德", "现金"): _BARO_COLS,
    ("Item", "Ducats", "Credits"): _BARO_COLS,
    ("商品", "杜卡德", "现金") * 2: _BARO_COLS * 2,
    ("Item", "Ducats", "Credits") * 2: _BARO_COLS * 2,
}
_REVIEWED_TABLE_HEADERS = {
    "alerts.columns": ("警报", "节点", "类型", "等级", "奖励"),
    "arbi.schedule_columns": ("时间", "节点（星球）", "类型", "派系", "评级"),
    "arbi.table_columns": ("时间", "节点", "星球", "类型", "派系", "评级"),
    "deals.columns": ("商品", "折后", "原价", "余量"),
    "incursions.columns": ("类型", "派系", "等级", "地点"),
    "relic_open.columns": ("纪元", "类型", "节点", "派系", "标记"),
    "sortie.columns": ("阶段", "节点", "类型", "限制"),
}
_CARD_TABLE_HEADERS_TC = {
    ("時代", "類型", "節點", "派系", "標記"): _FISSURE_COLS,
    ("紀元", "節點", "類型"): _CARD_TABLE_HEADERS[("纪元", "节点", "类型")],
    ("紀元", "類型", "節點", "標記", "剩餘"): _CARD_TABLE_HEADERS[
        ("纪元", "类型", "节点", "标记", "剩余")
    ],
    ("稀有度", "獎勵", "杜卡德", "白金", "杜／白金"): _CARD_TABLE_HEADERS[
        ("稀有度", "奖励", "杜卡德", "白金", "杜/p")
    ],
    ("階段", "節點", "類型", "等級"): _CARD_TABLE_HEADERS[("阶段", "节点", "类型", "等级")],
    ("商品", "杜卡德", "現金"): _BARO_COLS,
    ("商品", "杜卡德", "現金") * 2: _BARO_COLS * 2,
}
_TABLE_CHANCE_TC = "機率"
BG_SCALE_RANGE = (10, 200)  # 自定义缩放：图宽 = 卡片宽 × 百分比
BG_POSITIONS = ("tl", "t", "tr", "l", "c", "r", "bl", "b", "br")


def _malloc_trim() -> None:
    """best-effort 把已释放的堆内存还给 OS（glibc；其它平台静默跳过）。

    渲染峰值可达数百 MB，glibc 默认不归还空闲页，进程 RSS 水位长期居高
    ——低内存机器上后续任何触到被换出页的操作都会拖慢（「发作式」慢渲染
    的另一诱因）。大卡渲染完 trim 一次，成本微秒级。
    """
    if sys.platform != "linux":
        return
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:  # noqa: BLE001 —— musl / 无 libc.so.6 等一律忽略
        pass


def _tlen(d, font, text: str) -> float:
    """textlength 记忆化：同 (字体, 文本) 的像素宽度只算一次。

    PIL 的 textlength 每次调用都要走一遍 FreeType 字形度量（CJK 长串尤其
    昂贵），而同一 (字体, 文本) 的结果恒定。token、表格单元格、说明串、
    计时段这些短串在整个排版流程里会被反复测量（预扫描、列宽、行构造、
    绘制推进各一遍），缓存后全部变为一次 dict 命中。缓存挂在字体对象上：
    字体被回收时缓存随之释放，不产生跨渲染的全局强引用（热重载安全）。
    超长串不缓存（几乎不重复，白占内存）；命中上限防长期驻留膨胀。
    """
    if len(text) > 160:
        return d.textlength(text, font=font)
    try:
        cache = font._wf_len
    except AttributeError:
        cache = {}
        try:
            font._wf_len = cache
        except AttributeError:  # pragma: no cover —— 字体对象禁挂属性时直测
            return d.textlength(text, font=font)
    w = cache.get(text)
    if w is None:
        w = d.textlength(text, font=font)
        if len(cache) >= 16384:
            cache.clear()
        cache[text] = w
    return w


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def _word_alt(words: tuple[str, ...]) -> str:
    """把词表编成「带左右边界的 alternation」，直接塞进 _TOKEN_RE。"""
    return _W_L + "(?:" + "|".join(re.escape(w) for w in words) + ")" + _W_R


def _word_alt_en(words: tuple[str, ...]) -> str:
    return _W_L_EN + "(?:" + "|".join(re.escape(w) for w in words) + ")" + _W_R_EN


def _panel_element_pattern(words):
    choices = "|".join(re.escape(word) for word in words)
    return re.compile(
        rf"(?:^|(?<=[\s　｜（(、，,；;：:/／+＋·]))(?:{choices})"
        r"(?=[\s　｜）)、，,；;：:/／+＋·×%0-9]|$)"
    )


@lru_cache(maxsize=3)
def _panel_tokens(tokens, elements):
    return re.compile(f"{tokens.pattern}|{elements}")


def _strip_emoji(text: str) -> tuple[str, bool]:
    """去掉彩色 emoji（CJK 字体缺字形），返回 (净化文本, 行首是否曾有 emoji)。"""
    had_head = bool(text) and bool(_EMOJI_RE.match(text))
    clean = _EMOJI_RE.sub("", text).strip()
    return clean, had_head


def _typed_tables(semantic, limit):
    for table in semantic.tables:
        if table.aligned:
            continue
        members = []
        timer_column = table.roles[-1] == "timer"
        count = len(table.roles) - timer_column
        for index, cells, header in table.members:
            if index >= limit:
                break
            timer = cells[-1].strip() if timer_column and len(cells) > count else ""
            values = list(cells[:count])
            members.append((index, values + [""] * (count - len(values)), timer, header))
        if members:
            yield table.roles, None, members


def _card_table_blocks(lines: list[str], *, limited: bool, semantic=None):
    """识别旧字符串的已知表头及机器载荷，保留原行号用于和普通正文交错排版。"""
    source = []
    blocks = []
    active = None
    typed = semantic.table_rows() if semantic else {}
    tc = i18n.uses_tc_pack()
    reviewed = (
        {ui(key): _CARD_TABLE_HEADERS[header] for key, header in _REVIEWED_TABLE_HEADERS.items()}
        if tc
        else {}
    )
    for line in lines:
        if limited and len(source) >= MAX_BODY_LINES:
            break
        index = len(source)
        if line.startswith("§RANGES"):
            active = None
            if payload := parse_ranges(line):
                if limited:
                    remaining = MAX_BODY_LINES - index - 1  # 表头占一行
                    if remaining <= 0:
                        break
                    payload["rows"] = payload["rows"][:remaining]
                cells = _ranges_cells(payload)
                blocks.append(
                    (
                        ("name",) + ("value",) * len(payload["cols"]),
                        payload,
                        [(index + i, row, "", i == 0) for i, row in enumerate(cells)],
                    )
                )
                source.extend([""] * len(cells))
            continue
        source.append(line)
        if index in typed:
            active = None
            continue
        if active and line.startswith("· "):
            roles, _, members = active
            cells = line[2:].split("　")
            if roles[0] == "product" and len(cells) == 1 and cells[0].startswith("["):
                continue  # 商品类别芯片单独成行
            timer = ""
            if roles[-1] == "timer" and len(cells) == len(roles):
                timer = cells.pop().strip()
            count = len(roles) - (roles[-1] == "timer")
            if len(cells) <= count:
                members.append((index, cells + [""] * (count - len(cells)), timer, False))
                continue
        active = None
        if not line.startswith("　"):
            continue
        cells = line.lstrip("　").split("　")
        cell_keys = tuple(cells)
        roles = reviewed.get(line) or _CARD_TABLE_HEADERS.get(cell_keys)
        if cells[-1] in {"概率", "Chance"} and tuple(cells[:-1]) in _CARD_TABLE_HEADERS:
            roles = (*_CARD_TABLE_HEADERS[tuple(cells[:-1])], "value")
        if tc and roles is None:
            roles = _CARD_TABLE_HEADERS_TC.get(cell_keys)
            if cells[-1] == _TABLE_CHANCE_TC and (
                base := _CARD_TABLE_HEADERS_TC.get(cell_keys[:-1])
            ):
                roles = (*base, "value")
        if roles:
            timer = cells.pop() if roles[-1] == "timer" and len(cells) == len(roles) else ""
            active = (roles, None, [(index, cells, timer, True)])
            blocks.append(active)
    if semantic:
        blocks.extend(_typed_tables(semantic, len(source)))
        blocks.sort(key=lambda block: block[2][0][0])
    return source, blocks


def _build_columns(cells):
    if len(cells) == len(_BUILD_MOD_COLUMNS):
        return _BUILD_MOD_COLUMNS_EN if i18n.locale_spec().id == "en" else _BUILD_MOD_COLUMNS
    if len(cells) == 2 and cells[0] in {
        "扩展槽",
        "赋能",
        "架势",
        "Exilus",
        "Arcane",
        "Stance",
        *(
            ui(key)
            for key in (
                "riven.build.exilus_label",
                "riven.build.arcane_label",
                "riven.build.stance_label",
            )
        ),
    }:
        return _BUILD_EQUIPMENT_COLUMNS
    return ()


def _plan_help_columns(
    cells, wrap_fn, measure_fn, content_width: float, gap: int = 24
) -> tuple[dict[int, list[tuple[str, str]]], list[float]]:
    """限制语法文档的指令列，分别折两列并按实际折行宽度对齐。"""
    key_budget = int(content_width * _KEY_COL_SHARE)
    # 四指令行可借用少量列宽，保留四种配色与同一行的阅读顺序。
    keys = {
        idx: [key]
        if key.count(" / ") >= 3 and measure_fn(key) <= content_width / 2
        else wrap_fn(key, key_budget, strict=True)
        for idx, key, _ in cells
    }
    key_width = max((measure_fn(part) for parts in keys.values() for part in parts), default=0.0)
    value_budget = int(content_width - key_width - gap)
    wraps = {}
    value_width = 0.0
    for idx, _, value in cells:
        parts = wrap_fn(value, value_budget, strict=True)
        value_width = max(value_width, max(map(measure_fn, parts)))
        if len(keys[idx]) > 1 or len(parts) > 1:
            wraps[idx] = list(zip_longest(keys[idx], parts, fillvalue=""))
    return wraps, [key_width, value_width]


def _help_fragments(commands, keys):
    """把指令的颜色角色沿用到实际绘制的各折行。"""
    fragments = []
    for text, color in commands:
        if fragments:
            fragments.append((" / ", None))
        fragments.append((text, color))
    joined = "".join(text for text, _ in fragments)
    cursor = 0
    for key in keys:
        start = joined.find(key, cursor)
        if not key or start < 0:
            yield [(key, 0)] if key else []
            continue
        cursor = start + len(key)
        position = 0
        parts = []
        for text, color in fragments:
            end = position + len(text)
            lo, hi = max(start, position), min(cursor, end)
            if lo < hi:
                parts.append((text[lo - position : hi - position], color))
            position = end
        yield parts


def _is_label_row(head: str, has_sep: bool, has_cells: bool) -> bool:
    """是否走「标签：值」的加粗标签排版（否则走普通/双列排版）。

    `has_cells=True` 表示该行属于表格式卡片（指令一览 / 仲裁时间表）的分列行，
    此时**必须**一律走列对齐：否则「头部 ≤10 字 + ：」的行会被标签规则截走，
    渲染成加粗顶格，与其余行的列对齐样式对不上（外观上就是“这行怎么不一样”）。

    Args:
        head: 第一个全角冒号之前的部分。
        has_sep: 该行是否存在全角冒号。
        has_cells: 该行是否已切好双列单元格。

    Returns:
        是否按「标签：值」排版。
    """
    if has_cells:
        return False
    return has_sep and 1 <= len(head) <= (30 if i18n.is_en() and not i18n.uses_tc_pack() else 10)


def _classify_rows(rows: list[dict], *, bounty: bool, plain: bool) -> None:
    """行类型二次判定（就地改 rows）：KV 行 / 结论行 / 表头行。

    · ``◆ 标签：值``（标签 1～30 字、值非空）→ ``kv``，``r["kv"] = (标签, 值)``；
    · ``◆ 纯标题`` 仍是分区标题（section）—— 唯一例外是**结论行**：卡上已有
      「◆ 标签：值」型 KV，且本行紧跟着另一个 ◆ 行（后面没有内容行可装），
      那它不是标题，是「◆ DPS 持续 ≈ 48（…）」这类整句结论，按 KV 整行处理
      （``kv = (整句, "")``）；
    · 赏金卡（bounty）的 ◆ 是地区横幅，不参与 KV 判定；折行续行（cont）不判；
    · 表头行（thead）：分列行、非「·」开头，且下一行是「·」列表项、上一行是
      分区标题或本行即首行 —— 画成小号灰粗字 + 细线。语法文档卡（plain）不判。
    """
    for i, r in enumerate(rows):
        if r["kind"] == "section" and not bounty and not r.get("cont") and not r.get("explicit"):
            _b = r["text"][1:].strip()
            _h, _s, _v = _kv_partition(_b)
            _nx = rows[i + 1] if i + 1 < len(rows) else None
            if _s and _v.strip() and 1 <= len(_h) <= 30:
                r["kind"] = "kv"
                r["kv"] = (_h, _v.strip())
            elif (
                _nx is not None
                and _nx["kind"] == "section"
                and " · " not in _b
                and any(
                    rr["kind"] == "section" and _kv_partition(rr["text"][1:].strip())[1]
                    for rr in rows
                )
            ):
                r["kind"] = "kv"
                r["kv"] = (_b, "")
    if not plain and not bounty:
        for r in rows:
            if r.get("subcont") and r.get("cont"):
                # 从属行折出来的后续行：与首行同缩进、同灰度
                r["sub"] = True
                r["indent"] = r.get("indent", 0) + 1
        # 从属行（行首全角空格、非「·」、非表头）= 上一条目的缩进续行：
        # 并入上一条的斑马纹 / 行高（旧版「标题行 + 说明行」被拆成两种底色）。
        # 表头行（紧跟分区标题、下一行是「·」项）不算从属。
        for i, r in enumerate(rows):
            if (
                r["kind"] == "normal"
                and not r.get("cont")
                and r.get("lead")
                and not r["text"].startswith("·")
                and i > 0
                and rows[i - 1]["kind"] in ("normal", "numbered", "kv")
                # 上一行必须是「父条目」（「·」列表项 / 编号行 / KV / 已判从属 / 折行续行）：
                # 一整排都缩进的普通行（如氏族奖励的「　　500 分：…」）是同级列表，不是从属
                and (
                    rows[i - 1]["kind"] != "normal"
                    or rows[i - 1]["text"].lstrip().startswith("·")
                    or rows[i - 1].get("sub")
                    or rows[i - 1].get("cont")
                )
                and not (
                    i + 1 < len(rows)
                    and rows[i + 1]["text"].lstrip().startswith("·")
                    and rows[i - 1]["kind"] == "section"
                )
            ):
                r["cont"] = True
                r["sub"] = True
                r["cells"] = None
                r["indent"] = max(r.get("indent", 0), 0) + 1
    if not plain:
        for i, r in enumerate(rows):
            if (
                r.get("cells")
                and r["kind"] == "normal"
                and not r["text"].lstrip().startswith("·")
                and i + 1 < len(rows)
                and rows[i + 1]["text"].lstrip().startswith("·")
                and (i == 0 or rows[i - 1]["kind"] == "section")
            ):
                r["thead"] = True


def _sub_colors(obj, cmap: dict):
    """深拷贝式替换：RGB 三元组按 cmap 换，其余（字符串、正则、嵌套结构）原样保留。"""
    if isinstance(obj, tuple) and len(obj) == 3 and all(isinstance(x, int) for x in obj):
        return cmap.get(obj, obj)
    if isinstance(obj, tuple):
        return tuple(_sub_colors(x, cmap) for x in obj)
    if isinstance(obj, list):
        return [_sub_colors(x, cmap) for x in obj]
    if isinstance(obj, dict):
        return {k: _sub_colors(v, cmap) for k, v in obj.items()}
    return obj


def _clamp_scale(v) -> int:
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        return 60
    return max(BG_SCALE_RANGE[0], min(BG_SCALE_RANGE[1], v))


def _anchor(pos: str) -> tuple[float, float]:
    """九宫格位置 → (横向, 纵向) 比例：左/上 = 0，中 = 0.5，右/下 = 1。"""
    pos = pos if pos in BG_POSITIONS else "c"
    fx = 0.0 if "l" in pos else 1.0 if "r" in pos else 0.5
    fy = 0.0 if pos.startswith("t") else 1.0 if pos.startswith("b") else 0.5
    return fx, fy


class _LRe:
    """按当前显示语言选正则。未配置繁中规则时沿用英文兼容路径。"""

    __slots__ = ("zh", "en", "tc")

    def __init__(self, zh: "re.Pattern[str]", en: "re.Pattern[str]", tc=None):
        self.zh = zh
        self.en = en
        self.tc = tc

    def _p(self) -> "re.Pattern[str]":
        if self.tc is not None and i18n.uses_tc_pack():
            return self.tc
        return self.en if i18n.is_en() else self.zh

    def __getattr__(self, name: str):
        # search / match / finditer / findall / sub / pattern ... 一律转给当前语言的那条正则
        return getattr(self._p(), name)


def timer_column(members):
    """裂隙表头已有“剩余”时，正文只保留倒计时，窄屏也无需重复标签。"""
    if not any(header for _, _, _, header in members):
        return members
    prefix, _, suffix = ui("time.remaining", duration="{}").partition("{}")
    label = (prefix + suffix).strip().capitalize()
    return [
        (
            index,
            cells,
            (timer or label) if header else timer.removeprefix(prefix).removesuffix(suffix).strip(),
            header,
        )
        for index, cells, timer, header in members
    ]


def chart_bounds(values: list[float | None]) -> tuple[float, float]:
    """仅对全非负数据限制下界。常量序列也保留可用的纵轴跨度。"""
    known = [value for value in values if value is not None]
    if not known:
        return 0.0, 1.0
    low, high = min(known), max(known)
    padding = (high - low) * 0.08 if high > low else max(1.0, abs(high) * 0.1)
    left = max(0.0, low - padding) if low >= 0 else low - padding
    return left, high + padding


class LayoutRules:
    """只持有当前皮肤模块的引用，换色和重载时始终读取最新的配置。"""

    def __init__(self, style: ModuleType):
        self.style = style

    def _fit_title(self, d, font, text: str, max_w: float) -> str:
        """只截断超宽的标题，按实际字宽选取可以保留的最长前缀。"""
        if not text or d.textlength(text, font=font) <= max_w:
            return text
        first, last = 1, len(text)
        if (
            self.style._LAYOUT_BASIC is not None
            and getattr(font, "layout_engine", None) == self.style._LAYOUT_BASIC
        ):
            lo, hi = 0, last
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if d.textlength(text[:mid] + "…", font=font) <= max_w:
                    lo = mid
                else:
                    hi = mid - 1
            first, last = max(1, lo), min(last, lo + 2)
        # 复杂塑形会在补齐连字后缩短前缀，固定长度的二分邻域可能漏掉最长解。
        for end in range(last, first - 1, -1):
            candidate = text[:end] + "…"
            if d.textlength(candidate, font=font) <= max_w:
                return candidate
        return ""

    def _polarity_icon(self, key: str):
        """极性图标（RGBA Image）；缺失或坏文件返回 None（装饰项，不抛）。"""
        with self.style._POL_ICON_LOCK:
            if key in self.style._POL_ICONS:
                self.style._POL_ICONS.move_to_end(key)
                return self.style._POL_ICONS[key]
            img = None
            if self.style.Image is not None:
                try:
                    with self.style.Image.open(self.style.POLARITY_DIR / f"{key}.png") as im:
                        img = im.convert("RGBA")
                except Exception:  # noqa: BLE001
                    pass
            if len(key) <= 128:
                self.style._POL_ICONS[key] = img
                if len(self.style._POL_ICONS) > 32:
                    self.style._POL_ICONS.popitem(last=False)
            return img

    def _pol_mark_px(self, font, key: str = "madurai") -> float:
        """一个 ``⟦pol:…⟧`` 标记的绘制宽度（设备像素，含图标后间距）。

        与 ``_draw_polarity_icon`` 的宽度算法保持一致：换行测量时标记按这个
        宽度计入（不能按 ⟦pol:vazarin⟧ 这串字符的宽度算，否则长行会提前折行）。
        图标缺失时返回 0。
        """
        ref = self.style._polarity_icon(key)
        if ref is None or not ref.height:
            return 0.0
        size = int(getattr(font, "size", 30) * 1.1)
        size = max(12, min(size, 96))
        return max(1, round(ref.width * size / ref.height)) + 7 * SS

    def _inline_width(self, d, font, text) -> float:
        """量可见文字和极性图标，染段标记不占宽度。"""
        if "⟦" not in text:
            return _tlen(d, font, text)
        plain = _SEG_MARK_RE.sub("", text)
        icons = sum(self.style._pol_mark_px(font, m.group(1)) for m in _POL_MARK_RE.finditer(plain))
        return _tlen(d, font, _POL_MARK_RE.sub("", plain)) + icons

    def _span_color(self, letter: str, default=None):
        """染段字母 → 颜色；值为 callable 的（组合色次列）**现算**，跟主题走。"""
        c = self.style._SPAN_COLORS.get(letter)
        if c is None:
            return default
        return c() if callable(c) else c

    def _split_leading_type(self, text: str) -> tuple[str, str]:
        """切出行首的任务类型（含其后紧跟的「：」），返回 (类型, 余下文本)。

        官方赏金名自带类型词的档位（刺杀指挥官 / 物资回收 / 破坏 Grineer 的补给线）
        在 formatter 里**不加类型前缀**（加了会重复），于是这一档表面上没有独立的
        类型段；这里把开头的类型词本身染成类型色，保证每一档都有类型色。
        「刺杀：H-09 坦克」这种节点名顺带把「：」一起吃掉，剩下的就是纯节点名。
        """
        tc = i18n.uses_tc_pack()
        english = i18n.is_en()
        pattern = (
            self.style._LEAD_TYPE_RE_TC
            if tc
            else self.style._LEAD_TYPE_RE_EN
            if english
            else self.style._LEAD_TYPE_RE
        )
        m = pattern.match(text or "")
        if m is None and tc:
            m = self.style._LEAD_TYPE_RE_EN.match(text or "")
        if not m:
            return "", text
        word = m.group(0)
        rest = text[len(word) :]
        if rest.startswith("：") or (english and rest.startswith(":")):
            word += rest[0]
            rest = rest[1:]
        return word, rest.lstrip(" ")

    def _mark_chip_colors(self):
        if i18n.uses_tc_pack():
            return {
                **self.style._MARK_CHIPS,
                ui("fissure.hard_tag"): self.style.RED,
                ui("fissure.storm_tag"): self.style.CYAN,
                ui("relic_open.quick"): self.style.GREEN,
                ui("relic_open.endless"): self.style.VIOLET,
                **self.style._MARK_CHIPS_TC,
            }
        return self.style._MARK_CHIPS

    def _find_card_tokens(self, text, *, panel_elements=False):
        tokens = self.style._TOKEN_RE._p()
        if panel_elements:
            tokens = _panel_tokens(tokens, self.style._PANEL_ELEMENT_RE.pattern)
        return tokens.finditer(text)

    def _layout_title(self, title: str) -> str:
        return (
            self.style._TC_TITLE_RE.sub(lambda match: self.style._TC_TITLE_KEYS[match[0]], title)
            if i18n.uses_tc_pack()
            else title
        )

    def _is_plain_body_title(self, title: str) -> bool:
        lookup = self.style._layout_title(title)
        english = title.lower() if i18n.is_en() else ""
        return (
            "指令一览" in lookup
            or "可蹲" in lookup
            or lookup.startswith(("蹲", "帮助"))
            or (i18n.uses_tc_pack() and title == _SUBSCRIBE_TITLE_TC)
            or "command list" in english
            or "watch types" in english
            or english.startswith("help")
        )

    def is_table_title(self, title: str) -> bool:
        """标题是否走列对齐（表模式）。子串命中，语义与抽函数前一字不变。"""
        if any(p in self.style._layout_title(title or "") for p in _TABLE_TITLE_PATTERNS):
            return True
        if i18n.is_en():
            tl = (title or "").lower()
            return any(p in tl for p in _TABLE_TITLE_PATTERNS_EN)
        return False

    def _subscription_filter_chips(self, text: str) -> str:
        return self.style._FILTER_TAG_RE.sub(
            lambda match: (
                f"[{match[0]}]"
                + (" " if match.end() < len(text) and text[match.end()].isalnum() else "")
            ),
            text,
        )

    def _card_accent(self, title: str, slug=None):
        """优先使用实际栏目小标所对应的强调色。"""
        color = self.style._theme_color_by_slug(slug or self.style._card_slug(title))
        if color is not None:
            return color
        title = self.style._layout_title(title)
        for keys, (color, _slug) in self.style.TITLE_THEME:
            if any(k in title for k in keys):
                return color
        return self.style.GOLD

    def _panel_translucent(self) -> bool:
        return (
            self.style._THEME["bg_image"] is not None and self.style._THEME["panel_alpha"] < 0.999
        )

    def _release_cached_data(self):
        self.style._MEASURE_DRAW = self.style._BG_COL = None
        with self.style._POL_ICON_LOCK:
            self.style._POL_ICONS.clear()

    def _measure_draw(self):
        if self.style._MEASURE_DRAW is None:
            self.style._MEASURE_DRAW = self.style.ImageDraw.Draw(
                self.style.Image.new("RGB", (8, 8))
            )
        return self.style._MEASURE_DRAW
