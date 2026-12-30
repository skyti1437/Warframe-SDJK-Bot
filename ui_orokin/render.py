# -*- coding: utf-8 -*-
"""渲染引擎：文本卡片（-w）与图片卡片（-t / auto）。

- 文本模式：全角感知（CJK 宽度按 2 列计算）的字符表格，游戏内可直接复制；
- 图片模式：Warframe Orokin UI 风格的 Pillow 信息卡片（A「Orokin 精修」：
  扁平暗底 + 圆角分区面板 + 切角金框，语义着色、徽章芯片、2x 超采样）；
  缺字体/Pillow 时由调用方降级文本。

绘制层（2026-10-11 起，A「Orokin 精修」）：
  · 画布是扁平 RGB：一条 1×256 竖向渐变列直接放大，不再叠星点 / 拱纹 / 暗角
    三层全幅合成（旧版这三层是大卡渲染耗时与瞬时内存的主要来源）；
  · ◆ 纯标题 = 分区标题，其后的行装进圆角面板；「◆ 标签：值」= KV 行（值列对齐、
    超长按值列折行）；≥4 项的列表 / 表格用斑马纹，不再逐行画分隔线；
    ※ 注释并成注释面板，含 ⚠ 的进琥珀警示面板；头部 = 英文栏目名 + 标题 + 页码胶囊；
  · 半透明只能预混（RGB 画布无 alpha）：_tint 按面板色预混，极性图标走 paste；
  · 卡宽 960～1260（列对齐卡的列宽合计本身超限时放宽到 1500，仍保列对齐）。

性能优化（2026-09-26 / 09-27，仍在用的部分）：
  · token 上色规则表提升到模块级并记忆化（旧版每次调用重建 40 个正则）；
  · 字体度量记忆化 _tlen()：textlength 按 (字体, 文本) 挂缓存（cProfile
    显示 90 行大卡 ~30% 耗时耗在重复度量同一批 token/单元格/说明串）；
  · 预扫描合并：宽度需求 / 说明列规划 / 沉沦三列 / 行构造合为一遍预处理；
  · _wrap 整行快速路径（仅基本布局、无极性标记时与逐字路径严格等价）+ 说明列
    折行结果按渲染缓存；量测画布 / 图标缩放缓存复用；
  · 渲染收尾显式断开 ImageDraw 对画布的强引用（编码阶段少驻留一整幅画布）。
  （旧版的暗角掩码 LRU / 星点 sprite / 渐变金线 / RGBA 渐变画布等优化随背景
  三层一并移除；逐字节对拍基准因有意改像素而失效，改由
  tests/test_render_overflow.py 的「耗时闸门」守住不回退。）
"""

from __future__ import annotations

from contextlib import contextmanager

import math
import random
import re
import sys
import threading
from collections import OrderedDict
from contextlib import ExitStack, closing
from itertools import groupby, zip_longest
from pathlib import Path
from typing import Optional

if "." in __package__:
    from ..presentation import workshop
else:
    from presentation import workshop
if "." in __package__:
    from ..core import i18n
    from ..core.ui_messages import ui
    from ..core.logging_compat import logger as _LOGGER
    from ..core.card_document import (  # noqa: F401
        _POL_MARK_RE,
        chart_volume_label,
        chart_volume,
        _EN_KV_RE,
        _is_kv_line,
        _kv_partition,
        _SEG_MARK_RE,
        _SPAN_DIM,
        _TENT_SPLIT_RE,
        _TENT_BLUE_TASKS,
        _TENT_BLUE_TASKS_TC,
        _tents_of,
        _tent_norm,
        _is_fast_tent_task,
        _PAGE_RE,
        _PAGE_RE_EN,
        _title_page,
        _text_page_title,
        _image_page_title,
        CardTable,
        CardPage,
        CardSemantics,
        _CardLines,
        MAX_BODY_LINES,
    )
    from ..core.card_text import (  # noqa: F401
        _ANSI_RE,
        display_width,
        pad as _pad,
        _expand_tents_line,
        _CHART_RE,
        _CHART_BLOCKS,
        parse_chart,
        _RANGES_RE,
        parse_ranges,
        _ranges_band_col,
        _expand_ranges_line,
        _ranges_cells,
        _fmt_num,
        _spark,
        chart_text_lines,
        _expand_chart_line,
        _COLOR_LEGEND_RE,
        _COLOR_LEGEND_EN_RE,
        _ISO_TIME_RE,
        display_footer,
        _EMPTY_CELLS_RE,
        _plain_parts,
        text_card,
        _MD_UNSAFE_RE,
        _md_cells,
        card_markdown,
        _wrap_cjk,
    )
    from ..core.card_fonts import (  # noqa: F401
        FONT_DIR,
        SS,
        FONT_PROBE_HANZI,
        FONT_PROBE_SYMBOLS,
        _NOTDEF_PROBE,
        _glyph_missing,
        font_face_coverage,
        _PREFERRED_FACE,
        pick_cjk_face,
        _face_weight,
        _FontSizeCache,
        _Fonts,
        _tc_cmap,
        _MissingTCGlyph,
        _TCFonts,
        locale_fonts,
        font_notice,
        migrate_legacy_user_fonts,
    )
else:
    from core import i18n
    from core.ui_messages import ui
    from core.logging_compat import logger as _LOGGER
    from core.card_document import (  # noqa: F401
        _POL_MARK_RE,
        chart_volume_label,
        chart_volume,
        _EN_KV_RE,
        _is_kv_line,
        _kv_partition,
        _SEG_MARK_RE,
        _SPAN_DIM,
        _TENT_SPLIT_RE,
        _TENT_BLUE_TASKS,
        _TENT_BLUE_TASKS_TC,
        _tents_of,
        _tent_norm,
        _is_fast_tent_task,
        _PAGE_RE,
        _PAGE_RE_EN,
        _title_page,
        _text_page_title,
        _image_page_title,
        CardTable,
        CardPage,
        CardSemantics,
        _CardLines,
        MAX_BODY_LINES,
    )
    from core.card_text import (  # noqa: F401
        _ANSI_RE,
        display_width,
        pad as _pad,
        _expand_tents_line,
        _CHART_RE,
        _CHART_BLOCKS,
        parse_chart,
        _RANGES_RE,
        parse_ranges,
        _ranges_band_col,
        _expand_ranges_line,
        _ranges_cells,
        _fmt_num,
        _spark,
        chart_text_lines,
        _expand_chart_line,
        _COLOR_LEGEND_RE,
        _COLOR_LEGEND_EN_RE,
        _ISO_TIME_RE,
        display_footer,
        _EMPTY_CELLS_RE,
        _plain_parts,
        text_card,
        _MD_UNSAFE_RE,
        _md_cells,
        card_markdown,
        _wrap_cjk,
    )
    from core.card_fonts import (  # noqa: F401
        FONT_DIR,
        SS,
        FONT_PROBE_HANZI,
        FONT_PROBE_SYMBOLS,
        _NOTDEF_PROBE,
        _glyph_missing,
        font_face_coverage,
        _PREFERRED_FACE,
        pick_cjk_face,
        _face_weight,
        _FontSizeCache,
        _Fonts,
        _tc_cmap,
        _MissingTCGlyph,
        _TCFonts,
        locale_fonts,
        font_notice,
        migrate_legacy_user_fonts,
    )


if "." in __package__:
    from ..presentation.renderer_base import RendererBase
    from ..presentation.png import save as _save_flat_png
    from ..presentation.layout_rules import (  # noqa: F401
        LayoutRules,
        ELEMENT_WORDS,
        FACTION_WORDS,
        _MISSION_TYPE_WORDS_TC,
        _ELEMENT_WORDS_TC,
        _PANEL_EXTRA_ELEMENTS_TC,
        _FACTION_WORDS_TC,
        MISSION_TYPE_WORDS_EN,
        ELEMENT_WORDS_EN,
        FACTION_WORDS_EN,
        _MISSION_TYPE_SET_EN,
        _ELEMENT_SET_EN,
        _FACTION_SET_EN,
        _LEAD_TYPE_RE_EN,
        chart_bounds,
        timer_column,
        BG_POSITIONS,
        BG_SCALE_RANGE,
        _BARO_COLS,
        _BUILD_EQUIPMENT_COLUMNS,
        _BUILD_MOD_COLUMNS,
        _BUILD_MOD_COLUMNS_EN,
        _BUILD_NUMBER_COLUMNS,
        _CARD_TABLE_HEADERS,
        _CARD_TABLE_HEADERS_TC,
        _EMOJI_RE,
        _FISSURE_COLS,
        _KEY_COL_SHARE,
        _LRe,
        _NO_LINE_START,
        _REVIEWED_TABLE_HEADERS,
        _SUBSCRIBE_TITLE_TC,
        _TABLE_CHANCE_TC,
        _TABLE_TITLE_PATTERNS,
        _TABLE_TITLE_PATTERNS_EN,
        _W_L,
        _W_L_EN,
        _W_R,
        _W_R_EN,
        _anchor,
        _build_columns,
        _card_table_blocks,
        _clamp_scale,
        _classify_rows,
        _help_fragments,
        _is_label_row,
        _malloc_trim,
        _mix,
        _panel_element_pattern,
        _panel_tokens,
        _plan_help_columns,
        _strip_emoji,
        _sub_colors,
        _tlen,
        _typed_tables,
        _word_alt,
        _word_alt_en,
    )
else:
    from presentation.renderer_base import RendererBase
    from presentation.png import save as _save_flat_png
    from presentation.layout_rules import (  # noqa: F401
        LayoutRules,
        ELEMENT_WORDS,
        FACTION_WORDS,
        _MISSION_TYPE_WORDS_TC,
        _ELEMENT_WORDS_TC,
        _PANEL_EXTRA_ELEMENTS_TC,
        _FACTION_WORDS_TC,
        MISSION_TYPE_WORDS_EN,
        ELEMENT_WORDS_EN,
        FACTION_WORDS_EN,
        _MISSION_TYPE_SET_EN,
        _ELEMENT_SET_EN,
        _FACTION_SET_EN,
        _LEAD_TYPE_RE_EN,
        chart_bounds,
        timer_column,
        BG_POSITIONS,
        BG_SCALE_RANGE,
        _BARO_COLS,
        _BUILD_EQUIPMENT_COLUMNS,
        _BUILD_MOD_COLUMNS,
        _BUILD_MOD_COLUMNS_EN,
        _BUILD_NUMBER_COLUMNS,
        _CARD_TABLE_HEADERS,
        _CARD_TABLE_HEADERS_TC,
        _EMOJI_RE,
        _FISSURE_COLS,
        _KEY_COL_SHARE,
        _LRe,
        _NO_LINE_START,
        _REVIEWED_TABLE_HEADERS,
        _SUBSCRIBE_TITLE_TC,
        _TABLE_CHANCE_TC,
        _TABLE_TITLE_PATTERNS,
        _TABLE_TITLE_PATTERNS_EN,
        _W_L,
        _W_L_EN,
        _W_R,
        _W_R_EN,
        _anchor,
        _build_columns,
        _card_table_blocks,
        _clamp_scale,
        _classify_rows,
        _help_fragments,
        _is_label_row,
        _malloc_trim,
        _mix,
        _panel_element_pattern,
        _panel_tokens,
        _plan_help_columns,
        _strip_emoji,
        _sub_colors,
        _tlen,
        _typed_tables,
        _word_alt,
        _word_alt_en,
    )

_rules = LayoutRules(sys.modules[__name__])
_fit_title = _rules._fit_title
_polarity_icon = _rules._polarity_icon
_pol_mark_px = _rules._pol_mark_px
_inline_width = _rules._inline_width
_span_color = _rules._span_color
_split_leading_type = _rules._split_leading_type
_mark_chip_colors = _rules._mark_chip_colors
_find_card_tokens = _rules._find_card_tokens
_layout_title = _rules._layout_title
_is_plain_body_title = _rules._is_plain_body_title
is_table_title = _rules.is_table_title
_subscription_filter_chips = _rules._subscription_filter_chips
_card_accent = _rules._card_accent
_panel_translucent = _rules._panel_translucent
_release_cached_data = _rules._release_cached_data
_measure_draw = _rules._measure_draw

pad = _pad


# 图片卡片：Warframe Orokin UI 风格
# ---------------------------------------------------------------------------

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]

# 共享量测画布：textlength 只查字体度量、不触碰画布，全程可复用。
# 旧版 _wrap 每调用一次（= 每正文行一次，大卡 680+ 次）都新建 8×8 图像
# + ImageDraw 对象，纯属分配开销。
_MEASURE_DRAW: Optional["ImageDraw.ImageDraw"] = None

# 基本布局枚举（Pillow ≥ 9.2）。基本布局下 textlength 是字形步进的**纯加和**
# （无整形/字距调整），这是 _wrap 增量测量的前提；Raqm 环境退回原路径。
try:
    _LAYOUT_BASIC = ImageFont.Layout.BASIC
except AttributeError:  # pragma: no cover —— 旧版 Pillow 无 Layout 枚举
    _LAYOUT_BASIC = None


# 极性小图标为 64px PNG。私有通用图标或其他图标文件缺失时照常显示极性文字。
POLARITY_DIR = Path(__file__).resolve().parents[1] / "core" / "data" / "icons" / "polarity"
_POL_ICONS: OrderedDict = OrderedDict()
_POL_ICON_LOCK = threading.Lock()


# 超采样倍率（抗锯齿）。3 倍画布 3360 宽再缩到 1120，像素操作量是 2 倍方案的
# 2.25 倍 —— 测试宿主只有 **2 核**，且常与其它插件（分词 / LLM 调用）抢 CPU，
# 实测单张渲染会被拖到 30 s+（2026-09-17）。降到 2 倍，
# 像素量降 56%，仍是「先放大再缩」的抗锯齿路径（振铃远比 1 倍方案轻）。
MAX_CANVAS_PIXELS = 36_000_000  # 含 2x 超采样；随包三模式全词条卡可达 3760×9390


# 每一级缩进的宽度（设计像素，绘制时乘 SS）。行首「　　」= 正文级（不缩进），
# 「　　　　」= 再低一级（赏金卡的副目标 / 附加条件）。
_INDENT_PX = 34

# 卡片水印（小更新 +0.1，首个满意版本升 1.0）。
# 版本从 core.__version__ 取**完整三位**、品牌从 core.__brand_card__ 取，
# 避免与 metadata.yaml / main.py 注册版本走散
# （曾经三处各写一份、抬版本或换品牌时漏改，水印留在旧号/旧名上）。
# ★ 2026-10-02 维护者要求：水印/状态卡标题显示**完整版本号**（如 1.1.3），
#   不再取主次版本（1.1）—— 抬版本时这里无需任何手动改动，单一来源自动跟。
try:  # pragma: no cover - 兜底分支只在包结构异常时走到
    if "." in __package__:
        from ..core import __version__ as _CORE_VERSION
    else:
        from core import __version__ as _CORE_VERSION
    if "." in __package__:
        from ..core import __brand_card__ as _CARD_BRAND
    else:
        from core import __brand_card__ as _CARD_BRAND

    WATERMARK_VERSION = str(_CORE_VERSION) or "1.0"
    CARD_BRAND = str(_CARD_BRAND)
except Exception:  # noqa: BLE001
    WATERMARK_VERSION = "1.0"
    CARD_BRAND = "SDJKBOT"
WATERMARK = f"WARFRAME  ·  {CARD_BRAND} {WATERMARK_VERSION}"
CARD_DEFAULT_THEME = f"WARFRAME {CARD_BRAND}"

# 配色：Orokin 暗金 + Tenno 能量色（A「Orokin 精修」，2026-10-11 起）
BG_TOP = (12, 15, 22)  # 底色竖向渐变：顶 → 底
BG_BOT = (9, 11, 17)
GOLD = (212, 176, 106)
GOLD_BRIGHT = (240, 215, 154)
# ★ 2026-10-16 遗物部件按**杜卡德价值**金 / 银 / 铜三色（维护者要求，参考 warframe.market 重生页）：
#   100 = 金、45 / 65 = 银、15 / 25 = 铜。⚠ 按部件自身价值，不按遗物槽位稀有度 ——
#   100 金币的部件也会出现在罕见 / 常见槽位（维护者 10-16 指出）。
# 与 GOLD_BRIGHT 差 1：换肤按「原值 → 新值」重建表，同值就分不开「高亮色」和「金档」两个槽位。
RARITY_GOLD = (240, 215, 153)
RARITY_SILVER = (178, 202, 236)  # 冷蓝银：须与正文暖白（INK）和次列暗灰（INK_DIM）都拉开
RARITY_BRONZE = (214, 146, 92)
GOLD_DIM = (122, 100, 62)
INK = (236, 232, 222)  # 主文字：暖白
INK_DIM = (168, 176, 190)  # 次文字
INK_FAINT = (132, 140, 154)  # 注释
TIME_DIM = (170, 148, 106)  # 计时括注，随强调色变化
AMBER = (232, 178, 106)
CYAN = (111, 211, 232)
VIOLET = (180, 143, 232)
RED = (216, 100, 88)
GREEN = (108, 200, 138)
BLUE = (111, 168, 220)
MAGENTA = (200, 111, 168)
TEAL = (88, 184, 168)
STEEL = (159, 195, 232)
BLUEPRINT = (245, 178, 92)  # 战甲/武器部件、蓝图：橙金（与 MOD 的亮金区分）

# 面板与分区色（全部不透明；画布是扁平 RGB，没有 alpha 可言）
PANEL_BG = (19, 24, 35)  # 分区面板底；「面板内元素」的半透明混色基准
PANEL_ALT = (24, 30, 43)  # 斑马纹
PANEL_LINE = (52, 47, 38)  # 面板描边（暖金）与分区标题延伸线
HAIR = (40, 44, 54)  # 头/脚分隔细线
NOTE_BG = (15, 19, 28)  # ※ 注释面板
NOTE_BAR = (92, 80, 56)
WARN_BG = (40, 30, 18)  # 含 ⚠ 的警示面板（琥珀）
WARN_BAR = (232, 178, 106)

# 版式尺度（设计像素）
CARD_W_MIN, CARD_W_MAX = 960, 1260  # 卡宽范围
# 列对齐卡（遗物出库/入库等 9 列网格）的列宽合计本身就超过 1260 时，允许放宽到
# 旧版上限 1500：宁可卡宽，也不能触发下面的「安全阀」放弃列对齐（对齐是这类卡的存在意义）。
CARD_W_TABLE_MAX = 1500
# 奸商卡专用上限（2026-10-16 维护者定：「宽度不够你可以拉长」）：货单两件一行共 6 列，长商品名
# （如「蒙面者的经纬仪号」船员套服袖件）会让 Σ列宽超过 1500 → 安全阀关掉列对齐、左右挤成一团。
# 只对这张卡放宽，宁可卡宽也保住列对齐；其他卡不受影响。
CARD_W_BARO_MAX = 2000
# 裂隙类列表卡（开核桃 / 刷取规划）专用上限（2026-11-09 维护者：「宽度上限可以适当增加」）：
# 九重天节点英文名很长（「Enkidu Ice Drifts (Neptune Proxima)」），再加派系与两枚标记芯片，
# 网格超过 1500 → 块内列对齐放弃、表头退化成正文。只对这两张卡放宽。
CARD_W_FISSURE_MAX = 1800
# 三模式词条对照的五列共用同一组列宽。
CARD_W_TRAITS_MAX = 1880
FS_BODY, FS_NOTE, FS_TITLE = 30, 24, 44  # 正文 / 注释 / 标题字号
RH_ROW, RH_CONT, RH_NOTE, RH_SEC = 50, 40, 36, 58  # 行高：正文 / 续行 / 注释 / 分区标题
# 与 1260px 卡宽配套。MOD 与辅助装备分别排版，较长的装备名不会挤动 MOD 列。
_INCARNON_HEADINGS = {"◆ 灵化进化", "◆ Incarnon evolutions"}


def _tint(
    color: tuple[int, int, int], alpha: int, bg: Optional[tuple[int, int, int]] = None
) -> tuple[int, int, int]:
    """把带透明度的颜色预混到背景上，返回**不透明** RGB。

    画布是扁平 RGB，ImageDraw 不做 alpha 混合：`fill=(255,255,255,12)` 会被
    直接写成一整块纯白而不是淡白。想要半透明观感，只能先自己按 alpha 混好
    颜色再画 —— 面积大的填充（徽章底、芯片底、面板）尤其要走这里。

    Args:
        color: 前景 RGB。
        alpha: 等效不透明度（0-255）。
        bg: 背景 RGB，默认面板底色（运行时取：主题会改 PANEL_BG，默认参数不能在定义时绑死）。
    """
    if bg is None:
        bg = PANEL_BG
    return _mix(bg, color, max(0, min(255, int(alpha))) / 255.0)


_BG_COL: Optional["Image.Image"] = None


def _bg_column() -> "Image.Image":
    """底色渐变的 1×256 列（只读、全进程复用）；放大即得整幅画布。"""
    global _BG_COL
    if _BG_COL is None:
        col = Image.new("RGB", (1, 256))
        col.putdata([_mix(BG_TOP, BG_BOT, i / 255) for i in range(256)])
        _BG_COL = col
    return _BG_COL


def _gradient_background(width: int, height: int) -> "Image.Image":
    # 连续同色行合并 paste，保留完全一致的双线性渐变且减少逐像素放大开销。
    with closing(_bg_column().resize((1, height), Image.BILINEAR)) as column:
        if not hasattr(column, "get_flattened_data"):
            return column.resize((width, height), Image.NEAREST)
        rows = column.get_flattened_data()
    canvas = Image.new("RGB", (width, height), None)
    top = 0
    for color, band in groupby(rows):
        bottom = top + sum(1 for _ in band)
        canvas.paste(color, (0, top, width, bottom))
        top = bottom
    return canvas


# 栏目英文名补表（TITLE_THEME 没覆盖或误命中的卡；先于 TITLE_THEME 匹配）
_SLUG_OVERRIDE = [
    (("紫卡倾向",), "RIVEN DISPOSITION"),
    (("效价融合",), "VALENCE FUSION"),
    (("遗物",), "VOID RELICS"),
    (("部件出处",), "PART SOURCES"),
    (("价格趋势",), "PRICE TREND"),
    (("紫卡热度",), "RIVEN TRENDS"),
    (("信条",), "TENET ROTATION"),
    (("终幕",), "CODA ROTATION"),
    (("九重天",), "VOID STORMS"),
    (("钢铁精华",), "STEEL ESSENCE SHOP"),
    (("碎块兑换",), "PALLADINO SHOP"),
    (("Prime 出库",), "PRIME VAULT"),
    (("开核桃",), "RELIC CRACKING"),
    (("进行中的活动",), "LIVE EVENTS"),
    (("（Arcane",), "CODEX ENTRY"),  # 赋能词条页：别被「赋能 → CALCULATOR」误命中
]


# 裂隙纪元 -> 芯片配色。**中英两套键都要有**：handler 输出的是中文（parser.TIER_CN），
# 但历史数据/兜底路径可能仍是英文原名。
# ⚠️ 遗漏某个键不会报错，只会让该纪元**静默退化成朴素文字**（无彩色芯片）——
#    旧实现漏了 Omnia 的中文「全能」（只写了英文键与旧译名「万灵」），
#    于是扎里曼/联结生存的裂隙里全是没颜色的 `[全能]`，一眼就能看出不齐。
TIER_COLOR = {
    "古纪": GOLD,
    "Lith": GOLD,
    "前纪": STEEL,
    "Meso": STEEL,
    "中纪": GREEN,
    "Neo": GREEN,
    "后纪": (232, 154, 138),
    "Axi": (232, 154, 138),
    "安魂": VIOLET,
    "Requiem": VIOLET,
    "万灵": GOLD_BRIGHT,
    "Omnia": GOLD_BRIGHT,
    "全能": GOLD_BRIGHT,
    "Vanguard": TEAL,
    "先锋": TEAL,
}

# 物品大类芯片色（奸商预测卡用）：把 `[MOD]` `[装饰]` 这类小标签染成一色一类，
# 一眼能看出这行是 MOD 还是外观 —— 维护者 2026-09-18 要求「注意颜色运用」。
# 配色沿用已有调色板，不引入新色系。
GROUP_CHIP_COLOR = {
    "MOD": VIOLET,
    "主要 MOD": VIOLET,
    "武器": CYAN,
    "遗物": GOLD,
    "装饰": AMBER,
    "外观": MAGENTA,
    "其他": INK_DIM,
    "消耗品": GREEN,
    "礼包": TEAL,
    "精英": MAGENTA,
    "常见": INK_DIM,
    "罕见": STEEL,
    "稀有": GOLD_BRIGHT,
    "本期": GOLD_BRIGHT,
    "常驻": STEEL,
    # 英文卡面的类别芯片（与上面的中文键一一对应）
    "Mods": VIOLET,
    "Weapons": CYAN,
    "Relics": GOLD,
    "Decor": AMBER,
    "Cosmetics": MAGENTA,
    "Other": INK_DIM,
    "Consumables": GREEN,
    "Bundles": TEAL,
    "Elite": MAGENTA,
    "Common": INK_DIM,
    "Uncommon": STEEL,
    "Rare": GOLD_BRIGHT,
    "Current": GOLD_BRIGHT,
    "Permanent": STEEL,
}

# ---------------------------------------------------------------------------
# 行内语义配色：把「任务类型 / 挑战名 / 派系 / 元素 / 加成%」和正文分开
#
# 玩家反馈「任务类型像和后面文字是一块的」「元素和元素加成分别来个其他颜色」——
# 靠的是把这几类词从正文里**切成 token**，再按规则上色（见 _TOKEN_RE / _TOKEN_RULES）。
#
# ⚠️ 中文没有词边界，所以任务类型 / 元素 / 派系一律用
#    `(?:^|(?<=[\s　｜（]))…(?=[\s　｜）]|$)` 这种**前后边界**包住：
#    不包的话「电磁力场装置」里的「磁力」、「致命冲击」里的「冲击」都会被染色，
#    看起来像卡出错。★/▣ 开头的 token 因为先被匹配走，不受影响。
# ---------------------------------------------------------------------------
MISSION_TYPE_COLOR = CYAN  # 任务类型（歼灭/生存/虚空决战…）
CHALLENGE_COLOR = VIOLET  # 赏金挑战名（能量超载/终结好戏…）
FACTION_COLOR = (176, 182, 194)  # 派系（Grineer / 科腐者 / 合一众…）与 I系/C系 同色：A 款去橙，冷灰
# 赏金卡不做派系染色的英文派系名（2026-10-02 维护者要求：Grineer/Corpus 在赏金里
# 默认不染色 —— 任务名/奖励里混着大段英文名，整片发橙太吵）；其他卡照旧。
_BOUNTY_PLAIN_FACTION = frozenset({"Grineer", "Corpus"})

# ---------------------------------------------------------------------------
# 行内染段标记（formatters 侧打标，2026-10-02）：⟦c⟧…⟦/c⟧ 蓝、⟦v⟧…⟦/v⟧ 紫、
# ⟦w⟧…⟦/w⟧ 白。首标记前的文本走正常绘制路径（行首任务类型染色、标签加粗等）；
# 首标记之后的所有文本（含标记外的余文与空格）按段直绘、**不走语义 token** ——
# 目标/节点名里的派系词（低语者/炽蛇军）、类型词（捕获）不能被词表串色。
# 用于 oracle 三地区档位行的三段染色：类型青 / 挑战名紫 / 目标白（1999 的
# 节点名整体蓝 —— 派系词在节点名里必须跟整体同色）。
# ⚠️ 文本模式由 text_card 剥掉；⟦tents⟧/⟦pol:…⟧ 是别的机制，不匹配本模式。
# ---------------------------------------------------------------------------
_WRAP_LATIN = r"[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0300-\u036f\u1e00-\u1eff]+"
_WRAP_UNIT_RE = re.compile(
    rf"⟦(?:/?[a-z]|pol:[a-z_]+)⟧|[0-9]+(?:[.,][0-9]+)+|{_WRAP_LATIN}(?:['’]{_WRAP_LATIN})*|."
)
# g / s / b = 部件杜卡德价值金 / 银 / 铜（formatters.ducat_span 生成，2026-10-16）
# a / m / y / t = 「词条范围」四种组合色（3正1负 / 2正1负 / 3正 / 2正；字母由
#   formatters._RIVEN_COMBO_SPAN 决定）—— **颜色跟组合走、不跟列位置走**；
# n = 次要文字（未确认词条名后的「?」）。
# d / e / f / h = 上述四色的**非指定列**变体（与 INK_DIM 各半混合）。★ 值写成 lambda：
#   派生色必须**绘制时现算**才跟后台改色走；写成常量或另建模块级 dict 会在换肤后不变。
_SPAN_COLORS = {
    "c": BLUE,
    "v": VIOLET,
    "w": INK,
    "g": RARITY_GOLD,
    "s": RARITY_SILVER,
    "b": RARITY_BRONZE,
    "a": AMBER,
    "m": MAGENTA,
    "y": CYAN,
    "t": STEEL,
    "n": INK_DIM,
    "j": AMBER,
    "k": GOLD,
    "q": GREEN,
    "u": lambda: _mix(INK_DIM, TEAL, 0.35),
    "d": lambda: _mix(AMBER, INK_DIM, 0.5),
    "e": lambda: _mix(MAGENTA, INK_DIM, 0.5),
    "f": lambda: _mix(CYAN, INK_DIM, 0.5),
    "h": lambda: _mix(STEEL, INK_DIM, 0.5),
}


def _parse_color_segs(t: str) -> tuple[str, list[tuple[str, tuple[int, int, int]]]]:
    """拆行内染段标记，返回 (主文本, [(段文本, 颜色), ...])。

    主文本 = 首标记前的部分（可能为空）；其后每段未标记文本沿用当前段色
    （段外默认白），开标记切换段色、闭标记回到白。无标记时返回 (原文, [])。
    """
    # 只有真正的染段标记才拆；极性图标 ⟦pol:…⟧ 等其他行内标记留给 _draw_tokens 就地绘制
    if "⟦" not in t or not _SEG_MARK_RE.search(t):
        return t, []
    main_parts: list[str] = []
    segs: list[tuple[str, tuple[int, int, int]]] = []
    color: Optional[tuple[int, int, int]] = None
    seen = False
    for part in _SEG_MARK_RE.split(t):
        if not part:
            continue
        if _SEG_MARK_RE.fullmatch(part):  # 以 ⟦pol:…⟧ 开头的普通文本不是标记（曾整段被吞）
            seen = True
            mm = re.fullmatch(r"⟦([a-z])⟧", part)
            color = _span_color(mm.group(1), INK) if mm else INK
            continue
        if not seen:
            main_parts.append(part)
        else:
            segs.append((part, color or INK))
    return "".join(main_parts), segs


ELEMENT_COLOR = TEAL  # 伤害/元素类型（磁力/冰冻/毒素…）
BONUS_COLOR = GOLD_BRIGHT  # 加成百分比（25.7%）

# ---------------------------------------------------------------------------
# 赏金档位框（_bounty_mode）：每个档位（任务名 + 任务 + 奖励）包一个圆角细框
# ---------------------------------------------------------------------------
# ★ 2026-09-27：**采用外援优化版的设计**（维护者选定，替代我这版「40% 白中性框」）——
# 底色比面板亮一档 + **暖金描边**（沿用主面板内框线的色，不引入新色系）；
# 等级徽章嵌框内右上；档位名前的圆点随之去掉（框已承担分组视觉，维护者 2026-09-26 口径）。
# 起因：块间那条 `alpha=9`（≈3.5% 白）的淡线用户实测「看不清」，块与块难区分。
TIER_FRAME_FILL = (23, 27, 37)  # 底色比面板亮一档
TIER_FRAME_LINE = (74, 64, 46)  # 描边：暖金
_TIER_PAD = 8  # 框缘到行顶/行底的内边距（设计像素）
_TIER_TAIL = 24  # 组尾距：组间距 = 尾距 − 2×内边距 = 8px
# 档位框的左右边界（相对正文列）：框比文字列**外扩**，视觉上包住等级徽章。
# 点位三块（_draw_tent_blocks）沿用同一对边界 —— 否则最左/最右块与上方档位框
# 对不齐（2026-10-02 玩家反馈「左右边距去掉」）。⚠️ 两处共用，别再各写数字。
_TIER_FRAME_L = 16  # 左缘 = x_text − 16
_TIER_FRAME_R = 46  # 右缘 = box[2] − 46

# ---------------------------------------------------------------------------
# 赏金点位块（2026-10-02 维护者要求改版）：底部横向三块（小帐篷 A/B/C）
# ---------------------------------------------------------------------------
# 格式层把每个点位的「标题｜任务1｜任务2…」用 ⟦tents⟧ 分隔串成**一行机器行**
# （formatters._tent_lines）；渲染层拆开后每点位画一个圆角框（沿用档位框配色），
# 块顶标题、下方纵排任务名。文本模式由 text_card 展开回纵列。
_TENT_GAP = 18  # 块间距（设计像素，下同）
_TENT_PAD_X = 14  # 块内水平内边距
_TENT_PAD_TOP = 10  # 块内顶部内边距（标题行之上）
_TENT_HEAD_H = 44  # 标题行高
_TENT_LINE_H = 40  # 任务行高
_TENT_PAD_BOT = 14  # 末行之下余量
# ---------------------------------------------------------------------------
# 图表行（§CHART）：折线图的几何参数（设计像素；绘制时乘 SS）
# ---------------------------------------------------------------------------
# 一行机器行 = 一整块绘图区。绘图区内部再切：顶部标题带、左侧价格刻度沟、底部时间轴。
# 留白是给刻度标签的，不能让折线压到标签上（维护者 2026-10-23：「线条看不见」）。
CHART_MIN_W = 620  # 图表行要求的最小卡宽（其余正文行更宽时以它们为准）
CHART_H = 236  # 图表行总高
CHART_VOLUME_H = 96  # 附带成交量柱状图时增加的高度
CHART_AXIS_GAP = 12


def _chart_height(chart: dict) -> int:
    """不含成交量的旧图表保持原几何高度。"""
    return CHART_H + (CHART_VOLUME_H + CHART_AXIS_GAP if chart.get("volumes") else 0)


CHART_PAD_T = 40  # 顶部标题带（标题 + 与顶网格线标签的净空）
CHART_PAD_B = 34  # 底部时间轴带（刻度标签）
CHART_PAD_L = 92  # 左侧价格刻度沟（「1.2kp」这类最宽标签）
CHART_PAD_R = 14  # 右侧留白（末端「最新」标注不许贴边）
CHART_LINE_W = 3  # 折线线宽
CHART_DOT_R = 5  # 最高/最低/最新三个点标记的半径
CHART_AXIS_LINES = 4  # 横向网格线条数（含顶/底）


# 任务类型全集 = DE 官方 missionName 中文（ExportRegions / MissionName_*）
#                  ∪ ExportBounties 末阶段映射出来的那几个。
# 长的必须排在前面：「资源回收」要优先于「回收」，「移动防御」优先于「防御」。
MISSION_TYPE_WORDS: tuple[str, ...] = (
    "INFESTED 资源回收",
    "资源回收",
    "物资回收",
    "移动防御",
    "镜像防御",
    "元素转换",
    "虚空洪流",
    "虚空覆涌",
    "虚空决战",
    "虚空天使",
    "传承种收割",
    "联结生存",
    "圣殿突袭",
    "无尽回廊",
    "黑暗地带战争",
    "多方交战",
    "自由漫游",
    "沉沦之地",
    "星际航道结合点",
    "祈运坛防御",
    "Follie 的狩猎",
    "佩里塔叛乱",
    "护送车队",
    "前哨战 + 刺杀",
    "武形秘仪",
    "对战",
    "前哨战",
    "黑产",
    "作乱",
    "歼灭",
    "刺杀",
    "捕获",
    "拦截",
    "挖掘",
    "防御",
    "破坏",
    "救援",
    "间谍",
    "生存",
    "劫持",
    "回收",
    "净化",
    "伏击",
    "中断",
    "扬升",
    "强袭",
    "清巢",
    "叛逃",
    "追击",
    "突袭",
    "爆发",
    "奥影母艇",
    "奥影",
    "衰退室",
    "竞技场",
)
# 词表染色的右边界：后面不能紧跟汉字/字母/数字（「钢铁意志」「执刑官长」不再被半词染色）
_W_R_ZH = r"(?![\u4e00-\u9fffA-Za-z0-9])"


_MISSION_TYPE_SET = frozenset(MISSION_TYPE_WORDS)
_ELEMENT_SET = frozenset(ELEMENT_WORDS)
_FACTION_SET = frozenset(FACTION_WORDS)
_PCT_RE = re.compile(r"\d+(?:\.\d+)?%\Z")
# 行首的任务类型（长的优先，`re` 的 alternation 是「先匹配先赢」，词表已排好序）
_LEAD_TYPE_RE = re.compile("^(?:" + "|".join(re.escape(w) for w in MISSION_TYPE_WORDS) + ")")
_LEAD_TYPE_RE_TC = re.compile("^(?:" + "|".join(re.escape(w) for w in _MISSION_TYPE_WORDS_TC) + ")")


# 标题关键词 -> (主题色, 英文副标)
TITLE_THEME: list[tuple[tuple[str, ...], tuple[tuple[int, int, int], str]]] = [
    (("配卡推荐",), (GOLD, "BUILD RECOMMENDATIONS")),
    (("伤害计算", "识卡伤害", "配卡识别 · 伤害详情"), (GOLD, "DAMAGE CALCULATOR")),
    (("配卡识别", "识卡"), (GOLD, "LOADOUT SCAN")),
    (("词条推荐",), (GOLD, "RIVEN TRAITS")),
    (("词条范围",), (GOLD, "RIVEN RANGES")),
    (("紫卡分析",), (GOLD, "RIVEN ANALYSIS")),
    (("紫卡融合",), (GOLD, "RIVEN SPLICING")),
    (("效价融合",), (VIOLET, "VALENCE FUSION")),
    (("灵化",), (GOLD, "INCARNON ROTATION")),
    (("沉沦",), (GOLD, "DESCENDIA")),
    (("言录使",), (GOLD, "ACRITHIS")),
    (("娜塔喀萨", "娜塔喀薩", "娜塔咖薩"), (VIOLET, "NATAHGASA")),
    (("裂隙",), (CYAN, "VOID FISSURES")),
    (("平原", "夜灵", "周期"), (AMBER, "OPEN WORLD CYCLES")),
    (("时效",), (CYAN, "TIMERS OVERVIEW")),
    (("突击",), ((224, 130, 74), "SORTIE")),
    (("执刑官",), (RED, "ARCHON HUNT")),
    (("商人", "奸商"), (GOLD, "VOID TRADER")),
    (("特惠",), (TEAL, "DAILY DEALS")),
    (("日历",), (GREEN, "1999 CALENDAR")),
    (("深层",), (STEEL, "DEEP ARCHIMEDEA")),
    (("时光",), (STEEL, "TEMPORAL ARCHIMEDEA")),
    (("钢铁之路",), (RED, "STEEL PATH")),
    (("仲裁",), (CYAN, "ARBITRATION")),
    (("警报",), (RED, "ALERTS")),
    (("入侵",), ((224, 130, 74), "INVASIONS")),
    (("新闻",), (BLUE, "NEWS FEED")),
    (("电波",), (MAGENTA, "NIGHTWAVE")),
    (("玄骸拍卖", "玄骸挂单", "武器掛單"), (RED, "LICH LISTINGS")),
    (("赏金",), (AMBER, "SYNDICATE BOUNTIES")),
    (("结合",), (CYAN, "SIMARIS TARGETS")),
    (("舰队", "建造"), (GOLD, "CONSTRUCTION")),
    (("紫卡",), (GOLD, "RIVEN LISTINGS")),
    (("在售", "收购", "合购"), (CYAN, "WARFRAME.MARKET")),
    (("垃圾", "杜卡德"), (GOLD, "DUCAT DIRECTORY")),
    (("物品", "搜索"), (TEAL, "ITEM SEARCH")),
    (("掉落查询", "掉落查詢"), (TEAL, "DROP TABLES")),
    (("MOD 检索", "MOD 檢索"), (TEAL, "MOD SEARCH")),
    (("远征规划", "遠征規劃"), (GOLD, "EXPEDITION PLAN")),
    (("日常与周常", "清单管理", "每日與每週清單", "清單管理"), (CYAN, "CHECKLIST")),
    (("今日摘要",), (AMBER, "TODAY")),
    (("缺件清单", "缺件清單", "铸造缺件"), (GOLD, "FOUNDRY")),
    (("精通记录", "精通記錄"), (VIOLET, "MASTERY")),
    (("安魂", "升级", "融合", "赋能"), (VIOLET, "CALCULATOR")),
    (("对话",), (MAGENTA, "KIM CONSOLE")),
    (("指令", "帮助"), (GOLD, "COMMAND CODEX")),
    (("仲裁",), (CYAN, "ARBITRATION SCHEDULE")),
    (("蹲", "可蹲"), (MAGENTA, "SUBSCRIBE CODEX")),
]


# 「（第N/M页，共K<量词>）」的量词各 handler 不统一：条 / 场 / 个 / 件 / 项。
# ⚠️ 不能只写「条」——遗物列表用的是「个」，漏匹配会让整段页码留在标题里，
#    标题变长后压到右上角平台徽章上并被面板边框裁切。
# 时长片段：必须「数字 + 单位」成对出现。
# ⚠️ 绝不能写成 [0-9天小时分钟秒]+ —— 单位字符集里的「时」会让散文中的
#    「剩余时间」被当成计时器匹配成「剩余时」，被抽走并右对齐成行尾琥珀字，
#    原句还会被挖掉三个字变成「商城折扣商品与间」。
_DUR = r"\d+\s*(?:天|小时|分钟|分|秒)(?:\s*\d+\s*(?:天|小时|分钟|分|秒))*"


# 英文时长："3d 4h"、"12m 5s"、"45s"；倒计时写 "3h 12m left"，不足一分钟写 "<1m left"。
_DUR_EN = r"\d+\s*[dhms](?![a-zA-Z])(?:\s*\d+\s*[dhms](?![a-zA-Z]))*"
_TIMER_EN = r"(?:<\s*)?" + _DUR_EN + r"\s+left"
# 计时标记必须显式出现：只有带「剩余/剩/不到」的才是计时文本。
# ⚠️ 不要写成 `剩余?` —— `?` 只作用于「余」，等价于「必须有『剩』」，
#    会漏掉「不到1分钟」；而若干脆放开标记，又会把「（第190天）」当成计时。
# 末尾的 `(?:不到)?` 是为了吃掉「剩余 不到1分钟」里的第二个标记词，
# 否则「剩余」会残留在正文里（countdown() 剩余不足 1 分钟时就是这个文案）。
_TIMER_MARK = r"(?:剩余|剩|不到)\s*(?:不到)?\s?"
# 涨跌幅后接括号说明。词条名可含空格，卡面带符号的数值单独绘制。
_ARROW_TOKEN = (
    r"[▲▼](?:\d+(?:\.\d+)?%|"
    r"[^\W\d_]+(?:[ -][^\W\d_]+)*"
    r"(?: ?[+-]?\d+(?:\.\d+)?[%xms]?| ?[（(][^）)]+[）)])?)"
)
_ARROW_VALUE_RE = re.compile(r" ([+-]\d+(?:\.\d+)?[%xms]?)\Z")
_FIGURE_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?%(?=[)）]$)")
_TC_STEEL_LABELS = frozenset({"鋼韌", "鋼韌之道"})
_TC_STORM_LABELS = frozenset({"虛空風暴"})
_TC_VOID_WORDS = frozenset({"虛空"})
_TC_ARCHON_WORDS = frozenset({"執政官"})
_STEEL_LABELS = frozenset({"钢铁", "钢铁之路", "Steel Path"}) | _TC_STEEL_LABELS
_STORM_LABELS = frozenset({"九重天", "Void Storms"}) | _TC_STORM_LABELS


_TOKEN_RE = re.compile(
    r"(\[[^\]]*\]|★+[^、\s　]*|▣[^、\s　]+|(?<![\d.])\d+(?:\.\d+)?p(?![a-zA-Z])|"
    + _TIMER_MARK
    + _DUR
    + r"|（[0-9hms ]+）|已结束"
    + r"|已抵达|信(?:用\s*)?\d+|"
    + _ARROW_TOKEN
    # 「钢铁之路」必须在「钢铁」前面：alternation 先匹配先赢，反了的话
    # 赏金标签「钢铁之路」只有前两个字被染红（2026-10-02 维护者要求 4 字全红）。
    + r"|游戏在线|网页在线|在线|离线|(?:钢铁之路|钢铁|九重天|速刷|执刑官)"
    + _W_R_ZH
    # 「无尽」只在独立成词时做芯片：不吃「无尽回廊」，也不吃掉落地点「双衍王境/无尽:」
    + r"|(?<![\u4e00-\u9fff/])无尽(?![\u4e00-\u9fff])"
    + r"|满级|零级"
    r"|\d+日\d+时"
    r"|(?:I系|C系|G系|O系)"
    + r"|"
    + _word_alt(("夜晚", "夜间", "白天", "白昼", "温暖", "寒冷", "Fass", "Vome"))
    # 语义配色：任务类型 / 元素 / 派系 / 加成百分比（见上面的说明）
    # ⚠️ 必须排在旧分组**前面**（尤其派系要压过原来的「低语」），
    #    alternation 是「先匹配先赢」，排在后面就会被短词抢先。
    + r"|"
    + _word_alt(FACTION_WORDS)
    + r"|"
    + _word_alt(MISSION_TYPE_WORDS)
    + r"|"
    + _word_alt(ELEMENT_WORDS)
    + r"|\d+(?:\.\d+)?%"
    # 奸商卡：杜卡德报价（金色，全称与「N杜」缩写两种写法都要认）、
    # 现金（青色，含「N万现金」折叠式）。行首序号用暗金弱化。
    # ⚠️ 序号这里用 `(?:^|(?<=[\s　]))` 而不是 `(?<=^|\s|　)` ——
    #    后者是**变长 lookbehind**，Python `re` 直接报错。
    r"|\d+\s*杜卡德"
    r"|\d+杜(?!卡)"
    r"|\d+(?:\.\d+)?万?现金"
    r"|(?:^|(?<=[\s　]))\d+\.(?=[\s　])"
    r"|[0-9]{2,4}\s\[(?:S|A\+|A-|A|B\+|B|F)\]"
    r"|[0-9]{2,4}\s(?:S|A\+|A-|A|B\+|B|F)\b"
    r"|(?:^|(?<=[\s　]))(?:S|A\+|A-|A|B\+|B|C|未评级)(?=[\s　]|$))"
)
# ---- 英文版词表与 token 正则（只在英文模式启用；与中文表互不影响）----


_TOKEN_RE_EN = re.compile(
    # ★/▣ 物品名：英文名中间有空格（Steel Fiber、Gara Systems Blueprint），延伸到逗号为止
    r"(\[[^\]]*\]|★+(?:[^、,\s　★▣]+(?: [^、,\s　★▣]+)*)?|▣[^、,\s　]+(?: [^、,\s　★▣]+)*"
    r"|(?<![\d.])\d+(?:\.\d+)?p(?![a-zA-Z])|"
    + _TIMER_EN
    + r"|\([0-9dhms ]+\)|Ended"
    + r"|"
    + _ARROW_TOKEN
    + r"|(?:^|(?<=[\s　｜(]))Rep \d+(?=[\s　｜),.:;]|$)"  # 卖家信誉，对应中文「信46」
    r"|(?:^|(?<=[\s　｜(]))(?:Web Online|Online|online|In Game|Offline)(?=[\s　｜),.:;]|$)"
    r"|(?:^|(?<=[\s　｜(]))(?:Steel Path|Archon|Void Storms)(?=[\s　｜),.:;]|$)"
    # 支持标记列和开核桃的计数摘要，避开 Quick Thinking 这类名字。
    r"|(?:^|(?<=[\s　｜]))(?:Quick|Endless)(?=　|$| \d| (?:Quick|Endless)(?:　|$))"
    r"|(?:^|(?<=[\s　｜(]))(?:Max Rank|Unranked)(?=[\s　｜),.:;]|$)"
    r"|(?:^|(?<=[\s　｜(]))(?:Cold|(?:Day|Night|Warm)(?!\s*\d))(?=[\s　｜),.:;]|$)"
    r"|(?:^|(?<=[\s　｜(]))(?:Fass|Vome)(?=[\s　｜(）,.:;]|$)"
    r"|(?:^|(?<=[\s　｜(]))(?:Arrived|has arrived)(?=[\s　｜),.:;]|$)"
    + r"|"
    + _word_alt_en(MISSION_TYPE_WORDS_EN)
    + r"|"
    + _word_alt_en(FACTION_WORDS_EN)
    + r"|"
    + _word_alt_en(tuple(w for w in ELEMENT_WORDS_EN if w != "Gas"))
    + r"|"
    + _W_L_EN
    + r"Gas(?! City\b)"
    + _W_R_EN
    + r"|\d+(?:\.\d+)?%"
    r"|\d+\s+[Dd]ucats?\b"
    r"|\d+du(?![A-Za-z])"
    r"|(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)[kKM]?\s+Credits\b"
    r"|(?:^|(?<=[\s　]))\d+\.(?=[\s　])"
    r"|[0-9]{2,4}\s\[(?:S|A\+|A-|A|B\+|B|F)\]"
    r"|[0-9]{2,4}\s(?:S|A\+|A-|A|B\+|B|F)\b"
    # 裸评级只允许占据一格或结尾；评分 + 评级由上面两条规则处理。
    r"|(?:^|(?<=[　]))(?:S|A\+|A-|A|B\+|B|C|Unrated)(?=[　]|$))"
)
_DUR_UNIT_TC = r"(?:小時|分鐘|天|日|時|分|秒)"
_DUR_TC = rf"\d+\s*{_DUR_UNIT_TC}(?:\s*\d+\s*{_DUR_UNIT_TC})*"
_TIMER_TC = r"(?:剩餘|剩|不到)\s*(?:不到\s*)?" + _DUR_TC
_TIMER_ALT_TC = _DUR_TC + r"\s*後(?:開始|抵達|開啟|離開)?"
_DUCAT_TC = r"\d+\s*(?:Orokin\s+)?杜卡德(?:金幣)?"
_CREDITS_TC = r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*萬?\s*現金"
_TC_CYCLE_WORDS = ("夜晚", "夜間", "白天", "白晝", "溫暖", "寒冷", "法斯", "沃姆", "Fass", "Vome")
_TOKEN_RE_TC = re.compile(
    _TIMER_TC + r"|" + _TIMER_ALT_TC + r"\s*$" + r"|已結束|已抵達|（[0-9hms ]+）|信譽\s*\d+"
    r"|遊戲內上線|網頁上線|上線|離線|滿級|零級|未評級"
    r"|(?:鋼韌之道|鋼韌|執政官|虛空風暴)"
    + _W_R_ZH
    + r"|(?<![\u4e00-\u9fff/])(?:速刷|快速|無盡)(?![\u4e00-\u9fff])"
    + r"|\d+日\d+時|"
    + _DUCAT_TC
    + r"|"
    + _CREDITS_TC
    + r"|"
    + _word_alt(_TC_CYCLE_WORDS)
    + r"|"
    + _word_alt(_FACTION_WORDS_TC)
    + r"|"
    + _word_alt(_MISSION_TYPE_WORDS_TC)
    + r"|"
    + _word_alt(_ELEMENT_WORDS_TC)
    + r"|★+(?:[^、,｜\s　★▣]+(?: [^、,｜\s　★▣]+)*)?|▣[^、,｜\s　]+(?: [^、,｜\s　★▣]+)*"
    + r"|"
    + _TOKEN_RE_EN.pattern
)
_TOKEN_RE = _LRe(_TOKEN_RE, _TOKEN_RE_EN, _TOKEN_RE_TC)


# 面板数值可紧贴元素名，或用顿号、斜线和全角冒号分隔。


_PANEL_ELEMENT_RE = _LRe(
    _panel_element_pattern((*ELEMENT_WORDS, "虚空", "真实", "Tau")),
    _panel_element_pattern((*ELEMENT_WORDS_EN, "Cold", "Void", "True", "Tau")),
    _panel_element_pattern((*_ELEMENT_WORDS_TC, *_PANEL_EXTRA_ELEMENTS_TC)),
)
_CREDIT_TOKEN = re.compile(r"(?:[\d,.]+\s*万?现金|" + _CREDITS_TC + r"|.* Credits)\Z")


# 行尾独立计时（右对齐时间列用），如 “剩余 58分钟（58m 36s）”
_TIMER_RE_TC = re.compile(_TIMER_TC + r"(?:（[0-9hms ]+）)?|已結束")
_TIMER_RE = _LRe(
    re.compile(_TIMER_MARK + _DUR + r"(?:（[0-9hms ]+）)?"),
    re.compile(_TIMER_EN + r"(?:\s*\([0-9dhms ]+\))?"),
    _TIMER_RE_TC,
)
# 「N分钟 后」型（时效总览行尾）
_TIMER_ALT_RE = _LRe(
    re.compile(_DUR + r"\s*后(?:开始|抵达)?\s*$"),
    re.compile(r"\bin\s+" + _DUR_EN + r"\s*$"),  # 英文「N分钟后」写 "in 5m"
    re.compile(_TIMER_ALT_TC + r"\s*$"),
)
# 赏金行内的等级（“｜5-15级｜” / 行尾“｜5-15级”）—— 提取后右对齐成等级列，便于整列扫读。
# ⚠️ 行尾必须也认：赏金行只有「任务名｜等级｜标签」三段的才有尾随「｜」，
#    而「任务名｜等级」这种两段行（无钢铁之路/合一众标签）旧正则匹配不到，
#    于是同一张卡上前面几行等级内联、后面几行等级右对齐，看起来像排版坏了。
_LV_RE_TC = re.compile(r"｜(\d+(?:-\d+)?\s*級)(?:｜|$)")
_LV_RE = _LRe(
    re.compile(r"｜(\d+(?:-\d+)?级)(?:｜|$)"),
    re.compile(r"｜(Lv\s?\d+(?:-\d+)?)(?:｜|$)"),  # 英文等级写 "Lv 5-15"
    _LV_RE_TC,
)
# 「上架 6h / 12m / 45s / >100h」—— wr 拍卖行的挂单时长（2026-10-08）：
#   放行尾，交给同一套「行尾抽取 → 右对齐列」机制，与赏金行的等级/计时同列对齐。
_AGE_RE = _LRe(
    re.compile(r"(?:^|[\s　])(上架\d+[smh]|上架>\d+h)\s*$"),
    re.compile(r"(?:^|[\s　])(Listed \d+[smh]|Listed >\d+h)\s*$"),
    re.compile(r"(?:^|[\s　])(上架\s*(?:\d+[smh]|>\d+h))\s*$"),
)

# 「· 武器名　元素 25.7%」—— 第二格是「元素 + 百分比」时，整列按**实测像素宽**对齐
# （只有渲染层知道真实字形宽度；formatter 端按 CJK=2 / ASCII=1 手算会差出一个字，
#  玩家反馈「没对齐真的好丑」就是这么来的）。
_PAIR_RE = re.compile(r"^[^\s　]+ [\d.]+%\Z")
_COLD_BONUS_RE = re.compile(r"\s+\d+(?:\.\d+)?%")

# 原内联在 _render 里的三个热路径正则提升为模块常量（每次渲染少过一遍
# re 模块的缓存查找；语义逐字节不变）。
_NUM_HEAD_RE = re.compile(r"^\d+\.(?!\d)")  # 行首序号（numbered 行）
_DESC_HEAD_RE_TC = re.compile(r"^樓層 \[\d+\]$")
_DESC_HEAD_RE = _LRe(
    re.compile(r"^炼狱 \[\d+\]$"),
    re.compile(r"^(?:Floor|Hell) \[\d+\]$"),
    _DESC_HEAD_RE_TC,
)  # 沉沦之地三列的首格
_TIMER_PAREN_RE = _LRe(
    re.compile(r"（[0-9hms ]+）$"),
    re.compile(r"\s*\([0-9dhms ]+\)$"),
    re.compile(r"（[0-9hms ]+）$"),
)  # 计时段尾的括号补充

# ---------------------------------------------------------------------------
# token 上色：规则表 + 结果记忆化
#
# 旧版把下面这张 40 条的规则表写在 _draw_tokens_text **函数体内**，每画一段
# 文本就 re.compile 40 次（靠 re 内部缓存兜底，但 40 次查找 + 建表本身
# 每行都要付一遍）。提到模块级只建一次；匹配结果再按 token 文本记忆化，
# 「在线 / 离线 / 生存」这类高频词从「逐条试规则」变成一次 dict 命中。
# 记忆化只存与 base_color 无关的**判定**，上色时再结合 base_color，
# 输出与逐条试规则完全一致。
# ---------------------------------------------------------------------------
_TOKEN_RULES: tuple[tuple["re.Pattern[str]", tuple[int, int, int]], ...] = (
    (re.compile(r"^(剩|已结束)"), AMBER),
    (re.compile(r"^（[0-9hms ]+）$"), TIME_DIM),
    (re.compile(r"^(夜晚|夜间|Vome)$"), VIOLET),
    (re.compile(r"^(白天|白昼|温暖)$"), (232, 150, 96)),
    (re.compile(r"^寒冷$"), CYAN),
    (re.compile(r"^(?:法斯|Fass)$"), (232, 150, 96)),
    (re.compile(r"^沃姆\(夜晚\)|沃姆$"), VIOLET),
    (re.compile(r"^已抵达$"), GREEN),
    (re.compile(r"^\d+(?:\.\d+)?p$"), CYAN),
    (re.compile(r"^★"), GOLD_BRIGHT),
    (re.compile(r"^▣"), BLUEPRINT),
    # 紫卡词条：▲ 正面统一青绿、▼ 负面统一红（同一属性只有一种颜色）
    (re.compile(r"^▲"), GREEN),
    (re.compile(r"^▼"), RED),
    (re.compile(r"^信(?:用\s*)?\d+$"), (168, 148, 112)),
    (re.compile(r"^Rep \d+$"), (168, 148, 112)),
    (re.compile(r"^网页在线$"), BLUE),
    (re.compile(r"^(?:游戏在线|在线)$"), GREEN),
    (re.compile(r"^离线$"), INK_FAINT),
    (re.compile(r"^(钢铁之路|钢铁|执刑官)$"), RED),
    (re.compile(r"^九重天$"), CYAN),
    (re.compile(r"^(满级|零级)$"), GOLD_BRIGHT),
    (re.compile(r"^\d+日\d+时$"), (140, 190, 240)),
    (re.compile(r"^\d{2,4}\s?\[(S)\]$", re.I), RED),
    (re.compile(r"^\d{2,4}\s?\[(?:A\+)\]$"), GOLD_BRIGHT),
    (re.compile(r"^S$|^\d{2,4}\sS$"), RED),
    (re.compile(r"^A\+$"), GOLD_BRIGHT),
    (re.compile(r"^A$|^A-$"), GREEN),
    (re.compile(r"^B\+$|^B$"), (150, 200, 150)),
    (re.compile(r"^C$|^未评级$"), INK_FAINT),
    (re.compile(r"^(?:I系|C系|G系|O系|低语)$"), FACTION_COLOR),
    (re.compile(r"^\d{2,4}\s(?:S)$"), RED),
    (re.compile(r"^\d{2,4}\s(?:A\+)$"), GOLD_BRIGHT),
    (re.compile(r"^\d{2,4}\s(?:A-|A|B\+|B)$"), GREEN),
    (re.compile(r"^\d{2,4}\s(?:F)$"), INK_FAINT),
    (re.compile(r"^\d{2,4}\s?\[(?:A-|A|B\+|B)\]$"), GREEN),
    (re.compile(r"^\d{2,4}\s?\[F\]$"), INK_FAINT),
    # 奸商预测卡：序号用暗金（弱化）、杜卡德报价金色（价格类统一高亮）
    (re.compile(r"^\d+\.$"), INK_FAINT),
    (re.compile(r"^\d+\s*杜卡德$"), GOLD_BRIGHT),
    # 部件杜卡德价值按金 / 银 / 铜分档（100 / 45·65 / 15·25）；其余数值（奸商报价等）保持金色
    (re.compile(r"^100杜$"), RARITY_GOLD),
    (re.compile(r"^(?:45|65)杜$"), RARITY_SILVER),
    (re.compile(r"^(?:15|25)杜$"), RARITY_BRONZE),
    (re.compile(r"^\d+杜$"), GOLD_BRIGHT),
    (re.compile(r"^\d+(?:\.\d+)?万?现金$"), CYAN),
    # ---- 英文模式 token（只会被英文 token 正则切出来）----
    (re.compile(r"^(?:<\s*)?\d.*\bleft$|^Ended$"), AMBER),
    (re.compile(r"^\([0-9dhms ]+\)$"), TIME_DIM),
    (re.compile(r"^(?:Night|Vome(?: \(Night\))?)$"), VIOLET),
    (re.compile(r"^(?:Day|Warm|Fass(?: \(Day\))?)$"), (232, 150, 96)),
    (re.compile(r"^Cold$"), CYAN),
    (re.compile(r"^(?:Arrived|has arrived)$"), GREEN),
    (re.compile(r"^Web Online$"), BLUE),
    (re.compile(r"^(?:Online|online|In Game)$"), GREEN),
    (re.compile(r"^Offline$"), INK_FAINT),
    (re.compile(r"^(?:Steel Path|Archon)$"), RED),
    (re.compile(r"^Void Storms$"), CYAN),
    (re.compile(r"^(?:Max Rank|Unranked)$"), GOLD_BRIGHT),
    (re.compile(r"^Unrated$"), INK_FAINT),
    (re.compile(r"^100\s+[Dd]ucats?$|^100du$"), RARITY_GOLD),
    (re.compile(r"^(?:45|65)\s+[Dd]ucats?$|^(?:45|65)du$"), RARITY_SILVER),
    (re.compile(r"^(?:15|25)\s+[Dd]ucats?$|^(?:15|25)du$"), RARITY_BRONZE),
    (re.compile(r"^\d+\s+[Dd]ucats?$|^\d+du$"), GOLD_BRIGHT),
    (re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)[kKM]?\s+Credits$"), CYAN),
)
_TOKEN_RULES_TC = (
    (re.compile(rf"^(?:{_TIMER_TC}|{_TIMER_ALT_TC}|已結束)$"), AMBER),
    (re.compile(r"^(?:夜晚|夜間|沃姆|Vome)$"), VIOLET),
    (re.compile(r"^(?:白天|白晝|溫暖|法斯|Fass)$"), (232, 150, 96)),
    (re.compile(r"^已抵達$"), GREEN),
    (re.compile(r"^(?:遊戲內上線|上線)$"), GREEN),
    (re.compile(r"^網頁上線$"), BLUE),
    (re.compile(r"^(?:離線|未評級)$"), INK_FAINT),
    (re.compile(r"^信譽\s*\d+$"), (168, 148, 112)),
    (re.compile(r"^(?:滿級|零級)$"), GOLD_BRIGHT),
    (re.compile(r"^(?:鋼韌之道|鋼韌|執政官)$"), RED),
    (re.compile(r"^虛空風暴$"), CYAN),
    (re.compile(r"^\d+日\d+時$"), (140, 190, 240)),
    (re.compile(r"^100\s*(?:Orokin\s+)?杜卡德(?:金幣)?$"), RARITY_GOLD),
    (re.compile(r"^(?:45|65)\s*(?:Orokin\s+)?杜卡德(?:金幣)?$"), RARITY_SILVER),
    (re.compile(r"^(?:15|25)\s*(?:Orokin\s+)?杜卡德(?:金幣)?$"), RARITY_BRONZE),
    (re.compile(rf"^{_DUCAT_TC}$"), GOLD_BRIGHT),
    (re.compile(rf"^{_CREDITS_TC}$"), CYAN),
)

# 小号标记芯片：裂隙等列表里的「钢铁 / 九重天」标记（不是大红字）
_MARK_CHIPS: dict[str, tuple[int, int, int]] = {
    "钢铁": RED,
    "九重天": CYAN,
    "速刷": GREEN,
    "无尽": VIOLET,
    "Steel Path": RED,
    "Void Storms": CYAN,
    "Quick": GREEN,
    "Endless": VIOLET,
}
_MARK_CHIPS_TC = {"鋼韌": RED, "快速": GREEN}

_CHIP_ALIASES_TC = {
    "古紀": "古纪",
    "菁英": "精英",
    "前紀": "前纪",
    "中紀": "中纪",
    "後紀": "后纪",
    "鎮魂": "安魂",
    "全紀": "全能",
    "先鋒": "先锋",
    "常見": "常见",
    "罕見": "罕见",
    "遺物": "遗物",
    "裝飾": "装饰",
    "外觀": "外观",
    "組合包": "礼包",
    "常駐": "常驻",
    "模組": "MOD",
}

# (繁中, token 文本) -> (是否方括号词条, 能否做芯片, 芯片色, 语义配色或 None)
_TOKEN_STYLE: dict[
    tuple[bool, str],
    tuple[bool, bool, Optional[tuple[int, int, int]], Optional[tuple[int, int, int]]],
] = {}


def _token_style(
    text: str,
) -> tuple[bool, bool, Optional[tuple[int, int, int]], Optional[tuple[int, int, int]]]:
    """解析单个 token 的上色判定（与旧版逐条试规则的控制流等价）。

    Returns:
        (has_inner, chip_capable, chip_color, special_color)：
        has_inner     = 是否 [xxx] 形态；
        chip_capable  = 词条属于遗物纪元 / 物品大类（芯片候选）；
        chip_color    = 芯片色（chip_capable 时非 None）；
        special_color = 非词条 token 的语义配色；None = 沿用 base_color。
    """
    tc = i18n.uses_tc_pack()
    key = (tc, text)
    st = _TOKEN_STYLE.get(key)
    if st is not None:
        return st
    inner = text[1:-1] if (text.startswith("[") and text.endswith("]")) else None
    if inner is not None:
        if tc:
            inner = _CHIP_ALIASES_TC.get(inner, inner)
        color = (
            TIER_COLOR.get(inner) or GROUP_CHIP_COLOR.get(inner) or _mark_chip_colors().get(inner)
        )
        if inner in _STEEL_LABELS:
            color = RED
        if color is not None:
            st = (True, True, color, None)
        else:
            st = (True, False, None, None)
    else:
        color = None
        if (
            text in _MISSION_TYPE_SET
            or text in _MISSION_TYPE_SET_EN
            or (tc and text in _MISSION_TYPE_WORDS_TC)
        ):
            color = MISSION_TYPE_COLOR
        elif text in {"Void", "虚空"} or text in _TC_VOID_WORDS:
            color = VIOLET
        elif (
            text in _ELEMENT_SET
            or text in _ELEMENT_SET_EN
            or text in {"真实", "True", "Tau"}
            or (tc and text in _ELEMENT_WORDS_TC)
        ):
            color = ELEMENT_COLOR
        elif text in _FACTION_SET or text in _FACTION_SET_EN or (tc and text in _FACTION_WORDS_TC):
            color = FACTION_COLOR
        elif _PCT_RE.match(text):
            color = BONUS_COLOR
        else:
            rules = (*_TOKEN_RULES_TC, *_TOKEN_RULES) if tc else _TOKEN_RULES
            for pat, c in rules:
                if pat.match(text):
                    color = c
                    break
        st = (False, False, None, color)
    if len(_TOKEN_STYLE) > 8192:  # 词条含价格/百分比，量级有限但设上限防膨胀
        _TOKEN_STYLE.clear()
    _TOKEN_STYLE[key] = st
    return st


def _chamfer(draw: "ImageDraw.ImageDraw", box, c: int, fill=None, outline=None, width: int = 1):
    """切角八边形：Warframe UI 面板的基础形。"""
    x0, y0, x1, y1 = box
    c = max(1, min(c, (x1 - x0) // 2, (y1 - y0) // 2))
    pts = [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0, y1 - c),
        (x0, y0 + c),
    ]
    draw.polygon(pts, fill=fill, outline=outline, width=width)


_TC_TITLE_KEYS = {
    # 仅归一渲染判定用的标题关键词，标题仍用请求语言原文绘制。
    "指令一覽": "指令一览",
    "可訂閱類型": "可蹲类型",
    "可訂閱": "可蹲",
    "訂閱幫助": "蹲帮助",
    "訂閱 幫助": "蹲帮助",
    "訂閱通知": "蹲 订阅",
    "訂閱成功": "订阅成功（蹲）",
    "幫助": "帮助",
    "取消訂閱": "取消蹲",
    "開放世界週期": "周期",
    "夜靈平野": "夜灵平原",
    "計時總覽": "时效总览",
    "時間總覽": "时效总览",
    "賞金任務": "赏金任务",
    "賞金": "赏金",
    "虛空裂縫": "虚空裂隙",
    "虛空裂隙": "虚空裂隙",
    "裂縫": "裂隙",
    "突擊": "突击",
    "執政官": "执刑官",
    "虛空商人": "虚空商人",
    "每日優惠": "每日特惠",
    "遊戲內商城組合包": "游戏内商店在售礼包",
    "商城折扣": "游戏内商店在售礼包",
    "行事曆": "日历",
    "日曆": "日历",
    "深度探研": "深层科研",
    "時空探研": "时光科研",
    "鋼韌精華": "钢铁精华",
    "鋼韌之道": "钢铁之路",
    "裂罅 MOD 碎片兌換": "裂罅碎块兑换",
    "碎片兌換": "碎块兑换",
    "仲裁時間表": "仲裁时间表",
    "仲裁排程": "仲裁排期",
    "警報": "警报",
    "午夜電波": "午夜电波",
    "新聞": "新闻",
    "掃描目標": "结合仪式目标",
    "結合儀式目標": "结合仪式目标",
    "建造進度": "建造进度",
    "虛空風暴": "九重天虚空风暴",
    "風暴任務": "九重天虚空风暴",
    "進行中的活動": "进行中的活动",
    "限時活動": "进行中的活动",
    "侵襲": "侵袭",
    "應感創件": "灵化",
    "教條武器": "信条",
    "勾瘩武器": "终幕",
    "勾瘩體武器": "终幕",
    "渡域商店": "言录使",
    "Acrithis 本週兌換貨單": "言录使",
    "淵獄": "沉沦",
    "效價融合": "效价融合",
    "武器融合": "效价融合",
    "傷害計算": "伤害计算",
    "配裝傷害": "识卡伤害",
    "辨識配裝 · 傷害詳情": "配卡识别 · 伤害详情",
    "辨識配裝": "配卡识别",
    "配卡推薦": "配卡推荐",
    "配裝推薦": "配卡推荐",
    "出售單": "在售单",
    "收購單": "收购单",
    "合購": "合购",
    "價格排行": "价格排行",
    "價格趨勢": "价格趋势",
    "裂罅熱度": "紫卡热度",
    "紫卡熱度": "紫卡热度",
    "開啟遺物建議": "开核桃建议",
    "開遺物建議": "开核桃建议",
    "開核桃建議": "开核桃建议",
    "武器拍賣": "玄骸拍卖",
    "裂罅傾向": "紫卡倾向",
    "紫卡傾向": "紫卡倾向",
    "裂罅分析": "紫卡分析",
    "詞條推薦": "词条推荐",
    "詞條範圍": "词条范围",
    "裂罅融合": "紫卡融合",
    "裂罅": "紫卡",
    "部件來源": "部件出处",
    "部件出處": "部件出处",
    "刷取規劃": "刷取规划",
    "遺物入庫": "遗物入库",
    "遺物出庫": "遗物出库",
    "遺物列表": "遗物列表",
    "遺物": "遗物",
    "Prime 出庫": "Prime 出库",
    "PRIME RESURGENCE": "御品阿耶精华",
    "金級部件": "金垃圾",
    "銀級部件": "银垃圾",
    "銅級部件": "铜垃圾",
    "（賦能": "（Arcane",
    "賦能": "赋能",
    "升級": "升级",
    "搜尋": "搜索",
}
_TC_TITLE_RE = re.compile(
    "|".join(re.escape(key) for key in sorted(_TC_TITLE_KEYS, key=len, reverse=True))
)


# 简中括号内的筛选解释可能把任务类型紧接在模式标记后。
_FILTER_TAGS = "|".join(sorted(_STEEL_LABELS | _STORM_LABELS, key=lambda w: (-len(w), w)))
_FILTER_MISSIONS = "|".join(re.escape(word) for word in MISSION_TYPE_WORDS)
_FILTER_TAG_RE = re.compile(
    rf"(?<![\w\[])(?:{_FILTER_TAGS})(?=$|[\s/、，,）)]|(?:{_FILTER_MISSIONS}))"
)


def _split_cells(text: str) -> Optional[list[str]]:
    """把「· 指令　说明」这类行按全角空格切成两列；切不开返回 None。

    行首的「·」由渲染层统一画成圆点，这里必须先剥掉：
    否则「画出来的圆点 + 字面 ·」会让每行开头显示成**两个点**。

    Args:
        text: 单行正文（可能带行首「·」）。

    Returns:
        列文本列表，或 None（该行没有全角空格，不参与分列）。
    """
    if "　" not in text:
        return None
    parts = text.split("　")
    if parts and parts[0].lstrip().startswith("·"):
        parts[0] = parts[0].lstrip()[1:].strip()
    return parts


_MISSION_FACTION_RE = re.compile(r"(.*?)(\s*[（(].*)?\Z")
_TABLE_FLEX_ROLES = frozenset(
    {"name", "node", "reward", "mission", "mission_faction", "faction", "prose", "product"}
)
_EMPTY_PREFIX_TC = "暫無"
_MARK_CHIP_METRICS = (6, 9)
_BRACKET_CHIP_METRICS = (7, 10)


# 英文模式的栏目识别（键为小写英文，对小写化的标题做子串匹配；先于中文表匹配）。
# 中文模式不走这两张表，中文行为不变。键与英文卡标题的约定见回执。
_SLUG_OVERRIDE_EN: list[tuple[tuple[str, ...], str]] = [
    (("stat range",), "RIVEN RANGES"),
    (("riven splic",), "RIVEN SPLICING"),
    (("riven analysis",), "RIVEN ANALYSIS"),
    (("riven disposition",), "RIVEN DISPOSITION"),
    (("damage calc", "build scan damage", "build scan · damage"), "DAMAGE CALCULATOR"),
    (("build scan", "loadout scan"), "LOADOUT SCAN"),
    (("build recommendations",), "BUILD RECOMMENDATIONS"),
    (("valence fusion",), "VALENCE FUSION"),
    (("crack relic",), "RELIC CRACKING"),
    (("part source",), "PART SOURCES"),
    (("relic",), "VOID RELICS"),
    (("price trend",), "PRICE TREND"),
    (("riven trend",), "RIVEN TRENDS"),
    (("incarnon",), "INCARNON ROTATION"),
    (("tenet",), "TENET ROTATION"),
    (("coda",), "CODA ROTATION"),
    (("descendia",), "DESCENDIA"),
    (("void storm",), "VOID STORMS"),
    (("steel essence",), "STEEL ESSENCE SHOP"),
    (("acrithis",), "ACRITHIS"),
    (("natahgasa",), "NATAHGASA"),
    (("sliver shop", "palladino"), "PALLADINO SHOP"),
    (("prime resurgence", "prime vault", "varzia"), "PRIME VAULT"),
    (("live event", "active event"), "LIVE EVENTS"),
]

# (小写键, 栏目 slug)；颜色按 slug 到 TITLE_THEME 里取（主题换肤随之生效）。
_THEME_EN: list[tuple[tuple[str, ...], str]] = [
    (("fissure",), "VOID FISSURES"),
    (("cycle", "plains of eidolon", "orb vallis", "cambion"), "OPEN WORLD CYCLES"),
    (("timer",), "TIMERS OVERVIEW"),
    (("sortie",), "SORTIE"),
    (("archon",), "ARCHON HUNT"),
    (("void trader", "baro"), "VOID TRADER"),
    (("daily deal", "flash sale"), "DAILY DEALS"),
    (("calendar",), "1999 CALENDAR"),
    (("deep archimedea",), "DEEP ARCHIMEDEA"),
    (("temporal archimedea",), "TEMPORAL ARCHIMEDEA"),
    (("steel path",), "STEEL PATH"),
    (("arbitration timetable",), "ARBITRATION TIMETABLE"),
    (("arbitration schedule",), "ARBITRATION SCHEDULE"),
    (("arbitration",), "ARBITRATION"),
    (("alert",), "ALERTS"),
    (("invasion",), "INVASIONS"),
    (("news",), "NEWS FEED"),
    (("nightwave",), "NIGHTWAVE"),
    (("lich weapon auctions",), "LICH AUCTIONS"),
    (("bount",), "SYNDICATE BOUNTIES"),
    (("synthesis",), "SIMARIS TARGETS"),
    (("fleet", "construction"), "CONSTRUCTION"),
    (("riven reroll suggestions",), "RIVEN TRAITS"),
    (("riven",), "RIVEN AUCTIONS"),
    (("for sale", "buying", "sellers", "buyers", "orders"), "WARFRAME.MARKET"),
    (("ducat",), "DUCAT DIRECTORY"),
    (("item search", "search"), "ITEM SEARCH"),
    (("requiem", "upgrade", "fusion"), "CALCULATOR"),
    (("kim",), "KIM CONSOLE"),
    (("command", "help"), "COMMAND CODEX"),
    (("watch",), "SUBSCRIBE CODEX"),
]


def _theme_color_by_slug(slug: str):
    if slug == "ARBITRATION TIMETABLE":
        return CYAN
    for _keys, (color, sl) in TITLE_THEME:
        if sl == slug:
            return color
    return None


def _card_slug(title: str) -> str:
    """头部英文栏目名（kicker）：补表优先，其次 TITLE_THEME，都没有就用品牌名。"""
    title = _layout_title(title)
    if i18n.uses_tc_pack() and title == _SUBSCRIBE_TITLE_TC:
        return "SUBSCRIBE CODEX"
    if i18n.is_en() and not i18n.uses_tc_pack():
        tl = (title or "").lower()
        for keys, slug in _SLUG_OVERRIDE_EN:
            if any(k in tl for k in keys):
                return slug
        for keys, slug in _THEME_EN:
            if any(k in tl for k in keys):
                return slug
    for keys, slug in _SLUG_OVERRIDE:
        if any(k in title for k in keys):
            return slug
    for keys, (_c, slug) in TITLE_THEME:
        if any(k in title for k in keys):
            return slug
    return CARD_DEFAULT_THEME


class ImageRenderer(RendererBase):
    """Orokin 风格 Pillow 渲染器；不可用时 render() 返回 None 降级文本。"""

    _drawing = sys.modules[__name__]

    def __init__(self, cache_dir: Path, font_path: Optional[str] = None, *, asset_packs=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        # 用户自放字体：plugin_data/<插件>/fonts/（随插件更新保留，见 _Fonts 文档）；
        # font_path 传入时优先（文件或目录均可）
        user_dirs: list[Path] = []
        if font_path:
            user_dirs.append(Path(font_path))
        user_dirs.append(self.cache_dir.parent / "fonts")
        self._user_dirs = user_dirs
        self.fonts = None
        self.asset_packs = asset_packs
        self._fonts_lock = threading.RLock()
        self._fonts_ready = asset_packs is None
        self.reload_fonts()
        self.reload_theme()
        self.sweep_stale_cards()

    def theme_image(self, kind: str):
        """读主题图片（kind = bg / logo）；没有或坏了返回 None。"""
        if Image is None:
            return None
        f = self.theme_dir / f"{kind}.png"
        try:
            with Image.open(f) as im:
                im.load()
                return im.convert("RGBA" if kind == "logo" else "RGB")
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def workshop_colors():
        return {**theme_defaults(), **theme_state()["colors"]}

    @staticmethod
    @contextmanager
    def workshop_theme(overrides):
        prior = theme_state()
        try:
            apply_theme(**{**prior, "colors": {**prior["colors"], **overrides}})
            yield
        finally:
            apply_theme(**prior)

    def reload_theme(self) -> None:
        """按 appearance.json 的 theme 套用主题（主题是模块级状态，见文件末「主题」一节）。"""
        if Image is None:
            return
        t = self.load_appearance().get("theme") or {}
        try:
            apply_theme(
                t.get("colors") or {},
                bg_image=self.theme_image("bg") if t.get("bg_image") else None,
                bg_dim=float(t.get("bg_dim", 0.55)),
                panel_alpha=float(t.get("panel_alpha", 1.0)),
                logo=self.theme_image("logo") if t.get("logo") else None,
                bg_fit=str(t.get("bg_fit") or "cover"),
                bg_pos=str(t.get("bg_pos") or "c"),
                bg_scale=t.get("bg_scale", 60),
            )
        except Exception:  # noqa: BLE001 - 主题坏了退回默认，别让出图挂掉
            apply_theme({})

    def render_with_asset_fonts(
        self, title: str, lines: list[str], footer: str, *, semantic=None
    ) -> tuple[Optional[str], bool]:
        """在同一个渲染线程任务中选字体并绘制，返回完整字体需求。"""
        if i18n.required_font_pack():
            fonts = self.locale_fonts()
            if fonts is None:
                return None, True
            return self.render(title, lines, footer, semantic=semantic, fonts=fonts), False
        needs_fonts = self.refresh_asset_fonts()
        if semantic:
            lines = _CardLines(lines, semantic)
        return self.render(title, lines, footer), needs_fonts

    def render(
        self, title: str, lines: list[str], footer: str = "", *, semantic=None, fonts=None
    ) -> Optional[str]:
        if semantic is None and isinstance(lines, _CardLines):
            semantic = lines.semantic
        if i18n.required_font_pack():
            fonts = fonts if fonts is not None else self.locale_fonts()
            if fonts is None or not fonts.covers_card(title, lines, footer):
                return None
        elif not self.available:
            return None
        import time as _t

        _t0 = _t.perf_counter()
        try:
            opts = {"semantic": semantic} if semantic else {}
            if fonts is not None:
                opts["fonts"] = fonts
            path = self._render(title, lines, footer, **opts)
            # 耗时埋点（定位「出图慢」用；>1200ms 抬到 WARNING 级别提醒）
            _ms = (_t.perf_counter() - _t0) * 1000
            _msg = "卡片渲染完成，耗时 %.0f ms，共 %d 行"
            if _ms > 1200:
                _LOGGER.warning(_msg, _ms, len(lines))
            else:
                _LOGGER.info(_msg, _ms, len(lines))
            return path
        except _MissingTCGlyph:
            return None
        except Exception as exc:  # noqa: BLE001
            # 异常正文和堆栈可能带有指令参数或本机路径。
            _LOGGER.error("卡片渲染失败，已降级文本，异常类型 %s", type(exc).__name__)
            return None

    # ------------------------------------------------------------------
    def _render(
        self, title: str, lines: list[str], footer: str, *, semantic=None, fonts=None
    ) -> Optional[str]:
        f = fonts if fonts is not None else self.fonts
        W = 1120
        outer, PADX = 22, 48
        body_font = f.get("regular", FS_BODY)
        section_font = f.get("bold", FS_BODY + 1)
        title_font = f.get("bold", 46)
        sub_font = f.get("regular", 19)
        small_font = f.get("bold", 27)
        note_font = f.get("regular", FS_NOTE)
        if not all((body_font, title_font, sub_font, small_font, note_font, section_font)):
            return None

        # —— 页码芯片 & 主题 ——
        title, page_chip = _image_page_title(title, semantic)
        if page_chip == "1/1":
            page_chip = ""
        tc = i18n.uses_tc_pack()
        if semantic and semantic.theme:
            slug = semantic.theme
            accent = _theme_color_by_slug(slug) or GOLD
        else:
            slug = semantic.theme if semantic and not tc and semantic.route else _card_slug(title)
            accent = _card_accent(title, slug)
        _tl = title.lower() if i18n.is_en() else ""
        lookup_title = _layout_title(title)
        self._panel_elements = slug in {
            "DAMAGE CALCULATOR",
            "LOADOUT SCAN",
            "BUILD RECOMMENDATIONS",
        }
        self._cycle_tokens = slug in {"OPEN WORLD CYCLES", "TIMERS OVERVIEW"}
        self._conclave_mode = title.startswith(ui("conclave.title"))
        self._analysis_mode = slug == "RIVEN ANALYSIS"
        self._trend_mode = slug == "PRICE TREND"
        nightwave = slug == "NIGHTWAVE"
        news = title == ui("news.title")
        events = title == ui("events.active_title")
        subscription = title == ui("subscription.created_title")
        filter_prefix = ui("subscription.filter", rule="") if subscription else ""
        english = i18n.locale_spec().id == "en"
        damage_kv_sections = (
            {
                ui("damage.card_lines.per_shot"),
                ui("damage.card_lines.per_hit"),
                ui("damage.card_lines.input").removeprefix("◆ "),
            }
            if english and self._panel_elements
            else set()
        )
        calendar = slug == "1999 CALENDAR"
        buff_override = ui("calendar.section_upgrade") if calendar else ""
        self._plain_body = (
            semantic.variant == "help"
            if semantic and semantic.variant
            else _is_plain_body_title(title)
        )
        # 赏金卡：地区行做横幅、等级右对齐成列、同组行之间不画分隔线
        self._bounty_mode = (
            semantic.variant == "bounty"
            if semantic and semantic.variant
            else ("赏金任务" in lookup_title or "bounties" in _tl)
        )
        # 奸商卡允许更宽的双列货单，商品列按表头选择文案绘制方式。
        self._baro_mode = (
            semantic.variant == "baro"
            if semantic and semantic.variant
            else ("虚空商人" in lookup_title or "void trader" in _tl)
        )
        self._fissure_grid_mode = (
            semantic.variant == "farming"
            if semantic and semantic.variant
            else any(k in lookup_title for k in ("开核桃建议", "刷取规划"))
            or (bool(_tl) and ("crack relics" in _tl or "farming plan" in _tl))
        )
        # 侵袭卡的 4 列（类型/派系/等级/地点）走既有列对齐机制；
        # 价格榜 / 紫卡热度榜的多列数字同样按全角空格切列对齐
        # 遗物三张列表卡（入库/出库/列表）同样是网格排版：不开这个模式的话
        # 单元格只会顺序拼接，「Lith A1/Lith A10/…」长短不一会导致列位抖动
        # （维护者 2026-09-17：「排版有点干燥，也没对齐」）。
        # 部件反查卡（2026-09-18）是「遗物 / 槽位 / 状态」三列，同理。
        trait_table = any(
            line
            in {
                "◆ 实时参考配装 · 全词条",
                "◆ Live reference builds · All traits",
                ui("riven.traits.live_reference_builds_all_traits"),
            }
            for line in lines
        )
        self._table_mode = (
            semantic.variant
            in {"relic_list", "relic_piece", "baro", "help", "synthesis", "arbitration", "rank"}
            if semantic and semantic.variant
            else is_table_title(title)
        ) or trait_table
        aligned_rows = (
            {
                i: (cells, header)
                for table in semantic.tables
                if table.aligned
                for i, cells, header in table.members
            }
            if semantic
            else {}
        )
        build_card = title.startswith(
            ("配卡推荐 · ", "Build recommendations · ", ui("render.riven_build") + " · ")
        )
        plat_chip, foot_notes = self._parse_footer(display_footer(footer))

        # —— 宽度优先：逐行实测需求（文本+芯片外扩+时间列），卡宽 960～1260 ——
        # ★ 2026-09-27 优化：旧版对 (lines) 有 4 遍独立扫描 —— 宽度需求、
        #   说明列规划（_plain_body 表格）、沉沦之地三列、正文行构造 —— 每遍
        #   都重复 _strip_emoji + _split_cells + 计时正则。现把预处理结果
        #   (raw, clean, had_icon) 存一次，宽度/列宽/配对/双列/三列收集合并进
        #   同一遍循环：语义逐行等价（各收集器判据原样保留），纯去重。
        #   另：textlength 全部走 _tlen 记忆化（token/单元格/说明串在
        #   预扫描、列宽、行构造、绘制推进里被反复测量）。
        self._wrap_cache = {}  # 说明列折行结果缓存（本次渲染内有效）
        pad = 58
        measure = _measure_draw()
        timer_font = f.get("bold", 27)
        needed = 0.0
        col_max: list[float] = []  # 表格式卡片：**逐列**的最大像素宽
        trait_cells = {}
        trait_widths = {}
        # 「· 武器名　元素 25.7%」这类两格行：记下来，稍后拉一条公共列把第二格对齐。
        # **必须在这里算**：卡宽 W 是用 needed 定的，对齐会让最宽行变宽，
        # 只在排版后补算就来不及调卡宽了（会压出面板边框）。
        pair_cells: list[list[str]] = []
        two_cells: list[tuple[int, str, str]] = []  # 说明列规划用的双列行
        # 非表格卡「· 标签　值」双格行的标签实测最大宽（值列内折行的预算用）
        kv_label_w, kv_val_w, kv_rows = 0.0, 0.0, 0
        descent_cells: list[list[str]] = []
        grid_rows: list[tuple[list[str], float]] = []
        relic_summary = (
            slug == "RELIC CRACKING" and lines and lines[0].startswith(ui("relic_open.drops"))
        )
        summary_count = 0
        if slug == "RIVEN DISPOSITION" and lines and lines[0].startswith("◆ "):
            rule_prefix = ui(
                "riven.disposition.de_has_removed_riven_dispositions_all_weapons",
                unified="\0",
                dots="",
            ).partition("\0")[0]
            if len(lines) > 2 and lines[-1].startswith(rule_prefix):
                lines = [*lines[:2], lines[-1], *lines[2:-1]]
                summary_count = 3
            else:
                summary_count = 2
        elif relic_summary:
            summary_count = 2
        src, table_blocks = _card_table_blocks(
            lines or [""], limited=not trait_table, semantic=semantic
        )
        table_indices = {i for _, _, members in table_blocks for i, *_ in members}
        cleaned: list[tuple[str, str, bool]] = []
        for _li, raw in enumerate(src):
            clean, had_icon = (raw.strip(), False) if fonts is not None else _strip_emoji(raw)
            if filter_prefix and clean.startswith(filter_prefix):
                clean = filter_prefix + _subscription_filter_chips(clean[len(filter_prefix) :])
            cleaned.append((raw, clean, had_icon))
            if _li in table_indices:
                continue
            # 点位机器行：按「三块总宽」计入卡宽（块内文字最大宽 + 内边距×2，
            # 等宽三块 + 块间距），不走下面的普通行宽口径
            if clean.startswith("⟦tents⟧"):
                _blocks = _tents_of(clean) or []
                _tw = max((_tlen(measure, body_font, s) for b in _blocks for s in b), default=0.0)
                _nb = max(1, len(_blocks))
                needed = max(
                    needed,
                    (_nb * (_tw + 2 * _TENT_PAD_X * SS) + (_nb - 1) * _TENT_GAP * SS) / SS + 10,
                )
                continue
            # 图表机器行：内容是 JSON，按原文测宽会把卡撑爆 —— 只保证图表有最小可用宽度，
            # 实际绘图铺满正文区（其余正文行照常决定卡宽）。
            if clean.startswith("§CHART"):
                needed = max(needed, CHART_MIN_W)
                continue
            aligned = aligned_rows.get(_li)
            if "　" in clean or aligned or (semantic and _li in semantic.grids):
                _cells = (
                    list(semantic.grids[_li])
                    if semantic and _li in semantic.grids
                    else list(aligned[0])
                    if aligned
                    else _split_cells(clean)
                )
                if (
                    _cells
                    and len(_cells) >= 3
                    and clean.lstrip().startswith("·")
                    and not self._plain_body
                    and not self._table_mode
                ):
                    # 非表格卡的「· 列表项」多格行：块内自动列对齐（见 auto_cols）要的是
                    # **整张网格**的宽度，不是单行宽度；这里先按去掉计时后的格子累计列宽，
                    # 稍后并入卡宽 / 折行预算，避免带标记的长行被误折成孤字。
                    _gt = _TIMER_RE.search(clean) or _TIMER_ALT_RE.search(clean)
                    _gw = 0.0
                    if _gt:
                        _gw = _tlen(measure, timer_font, _gt.group(0).strip()) / SS + 40
                        _gc = _split_cells((clean[: _gt.start()] + clean[_gt.end() :]).rstrip(" ·"))
                    else:
                        _gc = _cells
                    grid_rows.append((_gc or _cells, _gw))
                if _cells:
                    if len(_cells) == 2 and _PAIR_RE.match(_cells[1]):
                        pair_cells.append(_cells)
                    if len(_cells) == 3 and _DESC_HEAD_RE.match(_cells[0]):
                        descent_cells.append(_cells)
                    if self._table_mode and self._plain_body and len(_cells) == 2:
                        two_cells.append((_li, _cells[0], _cells[1]))
                    if (
                        not self._table_mode
                        and not self._plain_body
                        and len(_cells) == 2
                        and clean.lstrip().startswith("·")
                    ):
                        kv_rows += 1
                        if len(_cells[0]) <= 8:
                            kv_label_w = max(
                                kv_label_w,
                                _tlen(measure, body_font, _SEG_MARK_RE.sub("", _cells[0])) / SS,
                            )
                            kv_val_w = max(
                                kv_val_w,
                                _tlen(measure, body_font, _SEG_MARK_RE.sub("", _cells[1])) / SS,
                            )
            # PIL 的 textlength 拒绝测多行串；而 handler 拼出来的行可能自带 \n
            # （例如 wiki 的「标题\n链接」）。这里取最长的一行作为该行的宽度需求。
            # ★ 注脚（※）行画的是 note_font（25px），量宽度也必须用它：
            #   按 body_font（30px）量会虚高 20%，把卡宽硬生生撑大 ——
            #   部件反查卡实测行内容只到 810px、卡宽却被注脚撑到 1416px，
            #   右半边空着（与折行字号那处是同一个 bug 的两半）。
            _lf = (
                note_font
                if clean.startswith("※")
                else section_font
                if clean.startswith("◆")
                else body_font
            )
            # 极性图标标记：按图标宽度计入、字符串本身剥离（同 _wrap 口径）
            w_line = (
                max((_inline_width(measure, _lf, s) for s in clean.splitlines()), default=0) / SS
            )
            if "[" in clean and "]" in clean:
                w_line += 52
            if raw.startswith("　") and not clean.lstrip().startswith(("·", "▸", "◆", "※")):
                w_line += _INDENT_PX + 30  # 从属行缩进一级（见 _classify_rows）
            if (
                not events
                and not clean.startswith(("※", "◆"))
                and not (semantic and _li in semantic.task_lines)
            ):
                mt = _TIMER_RE.search(clean) or _TIMER_ALT_RE.search(clean) or _AGE_RE.search(clean)
                if mt and timer_font:
                    w_line += _tlen(measure, timer_font, mt.group(0).strip()) / SS + 30
            # ★ 2026-10-24（词条范围四列并排）：**表模式卡的注释不参与卡宽**。
            #   注释绘制时按 x_right 折行 ⇒ 拿它的未折行原文算宽度，等于为一条
            #   永远不会以那个宽度出现的行买宽（实测「词条范围」卡被一条 1118px 的
            #   注释撑到上限 1260，而表格只用到 ~40% 宽度）。
            if self._table_mode and clean.startswith("※"):
                continue
            needed = max(needed, w_line)
            _is_sub = (
                raw.startswith("　")
                and not clean.lstrip().startswith(("·", "▸"))
                and not (
                    _li > 0
                    and src[_li - 1].startswith("◆")
                    and _li + 1 < len(src)
                    and src[_li + 1].lstrip().startswith("·")
                )
            )  # 从属行（缩进续行）不进表格列宽；表头行（紧跟 ◆ 标题、下一行是「·」项）除外
            if (
                self._table_mode
                and not build_card
                and "　" in clean
                and not clean.startswith(("※", "◆"))
                and not _is_sub
            ):
                # 列宽必须**逐列**取最大值：整列的宽度由该列最宽的那一行决定，
                # 而每行的绘制起点又是按列累计的。若只按「首列 + 剩余整串」两列
                # 估算，第 3..N 列的对齐扩张就完全没进卡宽 —— 仲裁时间表 6 列时
                # 末尾的评级列会直接压到面板边框外（见 render 的列对齐绘制）。
                #
                # ⚠️ ※/◆ 行必须排除（与下面渲染期 arb_cols 的口径一致）：
                #    它们走的是整行绘制分支、拿不到 cells，但注释里常带全角空格
                #    （例如遗物卡的「※ 共 734 个：古纪 188　前纪 179　…」），
                #    混进来会把前几列的列宽算成注释片的宽度 → 表格总宽虚高
                #    → 触发下面的安全阀整体放弃列对齐（遗物列表曾因此不对齐）。
                cells = _split_cells(clean)
                if trait_table and len(cells) >= 4:
                    trait_cells[_li] = cells
                    widths = trait_widths.setdefault(len(cells), [0.0] * len(cells))
                else:
                    widths = None
                for ci, cell in enumerate(cells):
                    width = _inline_width(measure, body_font, cell) / SS
                    if ci >= len(col_max):
                        col_max.append(0.0)
                    col_max[ci] = max(col_max[ci], width)
                    if widths is not None:
                        widths[ci] = max(widths[ci], width + 4)
        # 「· 标签　值」块内列对齐后的宽度也计入卡宽（不超过卡宽上限）：值列起点
        # 被最长标签推后，只按整行原文定宽会让对齐后的行放不下而被迫折行。
        if kv_rows >= 3 and not self._table_mode and not self._plain_body:
            needed = max(needed, kv_label_w + 30 + kv_val_w)
        if self._table_mode and len(col_max) > 1:
            # 列对齐时每列按「该列最大宽度」绘制、列间固定 24px 间隙，
            # 故整表实际宽度 = Σ列宽 + 24×(列数-1)，必须整体参与卡宽计算。
            needed = max(needed, sum(col_max) + 24 * (len(col_max) - 1))
        # 元素/加成两列对齐：列位 = 第 1 格实测最大宽 + 间隙，整行宽按两格之和重算
        pair_col = None
        if len(pair_cells) >= 2:
            pair_col = max(_tlen(measure, body_font, c[0]) for c in pair_cells) + 30 * SS
            _w2 = max(_tlen(measure, body_font, c[1]) for c in pair_cells)
            needed = max(needed, (pair_col + _w2) / SS)
        else:
            pair_cells = []

        grid_need = 0.0
        if grid_rows:
            _n = max(len(c) for c, _ in grid_rows)
            _cw = [
                max(
                    (_inline_width(measure, body_font, c[i]) for c, _ in grid_rows if len(c) > i),
                    default=0,
                )
                / SS
                for i in range(_n)
            ]
            grid_need = sum(_cw) + 30 * _n + max(g for _, g in grid_rows)
            if english and self._analysis_mode and _n == 4:
                grid_need += 10
            needed = max(needed, grid_need)

        # 沉沦之地（炼狱塔）的三列：炼狱[N] / 任务类型 / 目标 ——
        # 同样按实测像素拉列，并且**任务类型列统一上类型色**
        # （玩家反馈「任务类型有的标记有的不标记」：之前靠 token 规则，
        #   传承种捕获/压力锅这类模式名不在词表里就没色）。
        descent_col = None
        if len(descent_cells) >= 2:
            c0 = max(_tlen(measure, body_font, c[0]) for c in descent_cells) + 30 * SS
            c1 = max(_tlen(measure, body_font, c[1]) for c in descent_cells) + 30 * SS
            c2 = max(_tlen(measure, body_font, c[2]) for c in descent_cells)
            descent_col = (c0, c1)
            needed = max(needed, (c0 + c1 + c2) / SS)
        else:
            descent_cells = []
        title_min = _tlen(measure, title_font, title) / SS + 42 + 26 + 200
        help_table = self._table_mode and self._plain_body and len(col_max) == 2
        w_cap = CARD_W_MAX
        if self._table_mode and len(col_max) > 1 and not help_table:
            _tbl_need = sum(col_max) + 24 * (len(col_max) - 1) + pad * 2 + 60
            _tbl_cap = CARD_W_BARO_MAX if getattr(self, "_baro_mode", False) else CARD_W_TABLE_MAX
            if 5 in trait_widths:
                _tbl_cap = CARD_W_TRAITS_MAX
                _tbl_need = max(
                    sum(widths) + 24 * (count - 1) + pad * 2 + 60
                    for count, widths in trait_widths.items()
                )
            w_cap = int(
                max(CARD_W_MAX, min(_tbl_cap, int(_tbl_need) + 1))
            )  # +1：向上取整，防安全阀差 1px 误关
        elif grid_need:
            # 列表网格（自动列对齐）放不进常规卡宽时，同表格卡一样放宽到 1500，
            # 宁可卡宽也不放弃对齐（对齐是这类行的存在意义）
            _grid_cap = (
                CARD_W_FISSURE_MAX
                if getattr(self, "_fissure_grid_mode", False)
                else CARD_W_TABLE_MAX
            )
            # 裂隙卡的网格估算比块内实际对齐所需略小（标记芯片的内边距没计入），留 60px 余量，
            # 否则卡宽正好卡在估算值上、块内对齐差几十像素又被放弃
            _slack = 60 if getattr(self, "_fissure_grid_mode", False) else 0
            w_cap = int(max(CARD_W_MAX, min(_grid_cap, int(grid_need + pad * 2 + 56 + _slack) + 1)))
        table_head_font = f.get("bold", FS_NOTE)
        legacy_part_spacing = bool(semantic and semantic.variant == "relic_piece")
        table_specs = [
            self._measure_table(
                roles,
                payload,
                members,
                measure,
                body_font,
                table_head_font,
                timer_font,
                legacy_part_spacing=legacy_part_spacing,
            )
            for roles, payload, members in table_blocks
        ]
        table_width = max((spec["natural"] + 176 for spec in table_specs), default=0)
        if table_width:
            if self._baro_mode:
                table_cap = CARD_W_BARO_MAX
            elif self._fissure_grid_mode or lookup_title.startswith(("虚空裂隙", "Void Fissures")):
                table_cap = CARD_W_FISSURE_MAX
            else:
                table_cap = CARD_W_TABLE_MAX
            w_cap = max(w_cap, min(table_cap, math.ceil(table_width)))
            needed = max(needed, table_width - pad * 2 - 96)
        W = int(max(CARD_W_MIN, min(w_cap, needed + pad * 2 + 96)))
        if grid_need and getattr(self, "_fissure_grid_mode", False):
            # 裂隙卡：卡宽至少取到网格所需（含余量），保住块内列对齐；小卡不被撑到上限
            W = max(W, min(w_cap, int(grid_need + pad * 2 + 56 + 60) + 1))
        W = int(max(W, min(title_min + 120, w_cap)))
        if build_card:
            W = CARD_W_MAX
        # 表格模式按整表宽度计算卡宽，避免折行切断颜色标记，超宽仍受 w_cap 限制。
        if self._table_mode and len(col_max) > 1 and not help_table:
            W = int(max(W, min(w_cap, int(_tbl_need) + 1)))
        help_wrap: dict[int, list[tuple[str, str]]] = {}
        table_budget = W - (2 * pad + 60)
        if help_table:
            help_wrap, col_max = _plan_help_columns(
                two_cells,
                lambda t, b, *, strict=False: self._wrap_cached(t, body_font, b, strict=strict),
                lambda t: _inline_width(measure, body_font, t) / SS,
                table_budget,
            )
        # 安全阀：卡宽有 960/1260 上下限，列对齐即便按上面的公式也可能在
        # 极端数据下仍放不进正文区。此时放弃列对齐、退回逐行折行，
        # 宁可少一点对齐观感，也不能把文字压出面板边框。
        if (
            self._table_mode
            and not trait_table
            and len(col_max) > 1
            and (sum(col_max) + 24 * (len(col_max) - 1)) > table_budget
        ):
            self._table_mode = False
        trait_columns = {}
        for count, widths in trait_widths.items():
            gap = 24
            scale = min(1.0, (W - 2 * pad - 56 - gap * (count - 1)) / sum(widths))
            offset, columns = 0.0, []
            for width in widths:
                width *= scale
                columns.append((offset, width))
                offset += width + gap
            trait_columns[count] = columns

        table_rows = self._plan_card_tables(
            table_specs,
            W - 176,
            body_font,
            table_head_font,
            spare_rows=None if trait_table else MAX_BODY_LINES - len(src),
        )

        # —— 预排版：剥离行尾计时（右对齐成时间列）后折行 ——
        X0 = (outer + PADX) * SS
        X1 = (W - outer - PADX) * SS
        PX0, PX1 = X0 - 16 * SS, X1 + 16 * SS
        section_x = PX0 + 26 * SS
        section_w = (X1 - section_x) / SS

        def kind_of(t: str) -> str:
            if t.startswith("※"):
                return "note"
            if t.startswith("◆"):
                return "section"
            if t.startswith("⟦tents⟧"):
                return "tents"
            if t.startswith("§CHART"):
                return "chart"
            # ★ 2026-09-27：赏金**档位行**（块首，格式层用 `_BOUNTY_HEAD_PREFIX`
            #   显式标记）—— 赏金卡「块与块之间画线」的判据。用显式标记而不是
            #   内容启发式：同卡上档位/奖励/点位行混排，猜会漏 oracle 与退路路径。
            if t.startswith("▸"):
                return "bounty_head"
            if _NUM_HEAD_RE.match(t):
                return "numbered"
            return "normal"

        rows: list[dict] = []
        incarnon_evolutions = False
        kv_group = None
        for _li, (raw, clean, had_icon) in enumerate(cleaned):
            if clean.startswith("◆"):
                heading = clean.removeprefix("◆").strip()
                kv_group = (
                    _li
                    if events
                    or heading in damage_kv_sections
                    or (english and buff_override and heading.endswith("　" + buff_override))
                    else None
                )
                incarnon_evolutions = clean in _INCARNON_HEADINGS or (
                    tc and clean == ui("riven.build.incarnon_evolutions")
                )
            # 行首全角空格 = 缩进层级。**≥4 个**才额外缩进一级（赏金卡里
            # 「主目标 / 副目标」的分级就靠它）；2 个空格的行（奖励串、
            # 「任务：」标签）保持原样，不然整张卡会整体位移。
            if _li in table_rows:
                rows.extend(table_rows[_li])
                continue
            _n_sp = len(raw) - len(raw.lstrip("　"))
            indent_lv = (_n_sp - 2) // 2 if _n_sp >= 4 else 0
            timer_txt = ""
            level_txt = ""
            mlv = _LV_RE.search(clean)  # 赏金行的「｜N-M级」抽出来右对齐
            if mlv:
                level_txt = mlv.group(1)
                # 等级后面若还有「｜标签」就保留分隔符，否则把行尾多余的分隔符一并去掉，
                # 不然会出现「◆ 削弱敌人的据点｜」这种吊着一根竖线的行。
                _tail = clean[mlv.end() :]
                clean = (clean[: mlv.start()] + "｜" + _tail) if _tail else clean[: mlv.start()]
            if not events and not clean.startswith(("※", "◆")):
                mt = _TIMER_RE.search(clean) or _TIMER_ALT_RE.search(clean) or _AGE_RE.search(clean)
                if mt:
                    timer_txt = mt.group(0).strip()
                    clean = (clean[: mt.start()] + clean[mt.end() :]).rstrip(" ·　")
            # 折行宽度预留：右侧时间列 + 芯片底框外扩，防止溢出压字
            wrap_w = W - pad * 2 - 56
            if "[" in clean and "]" in clean:
                wrap_w -= 64
            if indent_lv:
                wrap_w -= indent_lv * _INDENT_PX
            elif _n_sp and not clean.lstrip().startswith(("·", "▸", "◆", "※")):
                wrap_w -= 2 * _INDENT_PX  # 从属行会缩进一级，折行预算同步扣掉（含避头标点余量）
            if timer_txt:
                wrap_w -= int(_tlen(measure, timer_font, timer_txt) / SS) + 40
            if level_txt:
                wrap_w -= int(_tlen(measure, timer_font, level_txt) / SS) + 46
            # 两列各自在原列内折行，共用续行行高和斑马纹。
            if _li in help_wrap:
                wraps = help_wrap[_li]
                commands = semantic.help_commands.get(_li) if semantic else None
                fragments = (
                    _help_fragments(commands, (key for key, _ in wraps)) if commands else None
                )
                for _j, (_key, _value) in enumerate(wraps):
                    rows.append(
                        {
                            "text": _key or _value,
                            "icon": had_icon and _j == 0,
                            "timer": "",
                            "level": "",
                            "kind": "normal",
                            "indent": indent_lv,
                            "cells": [_key, _value],
                            "cont": _j > 0,
                            "help_fragments": next(fragments) if fragments else None,
                        }
                    )
                continue
            # ※ 注释行画的是 note_font（25px），但折行一直按 body_font（30px）
            # 测量 —— 量出来的宽度比实际大约 20%，注释因此**提前折行**、尾行
            # 只剩几个字（维护者 2026-09-17：「排版有点干燥」的一个来源）。
            # 按实际绘制字号测量。
            task = semantic.task_lines.get(_li) if semantic else None
            grid = semantic.grids.get(_li) if semantic else None
            role = semantic.row_role(_li) if semantic else None
            base_kind = "section" if role else kind_of(clean)
            if _li < summary_count and base_kind == "section" and not role:
                lab, _, val = _kv_partition(clean.removeprefix("◆").strip())
                rows.append(
                    {
                        "text": clean,
                        "kind": "kv",
                        "kv": (lab, val.strip()),
                        "timer": "",
                        "level": "",
                        "icon": False,
                        "li": _li,
                    }
                )
                continue
            if kv_group is not None and base_kind == "normal":
                key, sep, value = clean.removeprefix("· ").partition("　")
                if not sep and _n_sp and rows and rows[-1].get("kv_group") == kv_group:
                    key, value = "", clean
                if value.strip():
                    if events and key == ui("events.progress").strip("·　 "):
                        value = _FIGURE_PERCENT_RE.sub(r"⟦j⟧\g<0>⟦/j⟧", value)
                    rows.append(
                        {
                            "text": clean,
                            "kind": "kv",
                            "kv": (key, value.strip()),
                            "kv_group": kv_group,
                            "cont": not key,
                            "kv_padding": "",
                            "timer": timer_txt,
                            "level": level_txt,
                            "icon": False,
                            "li": _li,
                        }
                    )
                    continue
            if base_kind == "tents":
                # 点位机器行：整行原样保留（不折行），块数据存行上；
                # 行高 = 顶距 + 标题 + n×任务行 + 底距（n 取各块任务数最大值）
                _blocks = _tents_of(clean) or []
                _n = max((len(b) - 1 for b in _blocks), default=0)
                rows.append(
                    {
                        "text": "",
                        "icon": False,
                        "timer": "",
                        "level": "",
                        "kind": "tents",
                        "indent": 0,
                        "cells": None,
                        "tents": _blocks,
                        "_extra_h": (
                            _TENT_PAD_TOP + _TENT_HEAD_H + _n * _TENT_LINE_H + _TENT_PAD_BOT
                        ),
                    }
                )
                continue
            if base_kind == "chart":
                # 图表机器行：JSON 原样存行上（不折行、不参与计时/分列判定），
                # 高度全走 _extra_h（_base_h 返回 0），由 _draw_chart 铺满这一块。
                _chart = parse_chart(clean)
                if _chart is not None:
                    rows.append(
                        {
                            "text": "",
                            "icon": False,
                            "timer": "",
                            "level": "",
                            "kind": "chart",
                            "indent": 0,
                            "cells": None,
                            "chart": _chart,
                            "_extra_h": _chart_height(_chart),
                        }
                    )
                continue
            _wrap_font = note_font if base_kind == "note" else body_font
            if (build_card or _li in trait_cells) and base_kind == "normal":
                cells = trait_cells.get(_li) or _split_cells(clean) or []
                columns = _build_columns(cells) if build_card else trait_columns[len(cells)]
                if columns:
                    header = cells[0] in {"槽位", "Slot", "词条", "Trait"} or (
                        tc and cells[0] == ui("riven.render.stat")
                    )
                    cell_font = f.get("bold", FS_NOTE) if header else body_font
                    wrapped_cells = [
                        self._wrap_cached(cell, cell_font, width - 4, strict=True)
                        for cell, (_, width) in zip(cells, columns, strict=True)
                    ]
                    rows.append(
                        {
                            "text": clean,
                            "icon": False,
                            "timer": "",
                            "level": "",
                            "kind": "normal",
                            "indent": 0,
                            "cells": cells,
                            "thead": header,
                            "build_cells": wrapped_cells,
                            "build_columns": columns,
                            "trait_table": not build_card,
                            "_extra_h": (max(map(len, wrapped_cells)) - 1) * RH_CONT,
                        }
                    )
                    continue
            if task:
                label, sep, mission, challenge = task
                label += sep
                start = X0 + (28 + indent_lv * _INDENT_PX) * SS
                right = X1 - 6 * SS
                advance = _tlen(measure, body_font, label)
                if mission:
                    advance += _tlen(measure, body_font, mission + " ")
                room = (right - start - advance) / SS
                continuation = bool(challenge and room < 72)
                budget = (right - start) / SS if continuation else room
                pieces = (
                    self._wrap_cached(challenge, body_font, budget - 3, strict=True)
                    if challenge and _tlen(measure, body_font, challenge) / SS > budget - 3
                    else [challenge]
                )
                if continuation:
                    pieces.insert(0, "")
                rows.append(
                    {
                        "text": clean,
                        "kind": "normal",
                        "icon": had_icon,
                        "timer": timer_txt,
                        "level": level_txt,
                        "indent": indent_lv,
                        "li": _li,
                        "bounty_task": (label, mission, pieces),
                        "_extra_h": (len(pieces) - 1) * RH_CONT,
                    }
                )
                continue
            if base_kind == "section" or grid:
                wrapped = [clean]  # 保留完整标签和值，先判定行型再按实际字号折行
            elif help_table and len(_split_cells(clean) or []) == 2:
                wrapped = [clean]  # 两格已分别量宽，保留原分列。
            elif incarnon_evolutions and base_kind == "normal":
                # 说明使用正文行宽，只在接近右边时才优先在标点处折行。
                wrapped = self._wrap(clean, _wrap_font, max(300, wrap_w), prose=True)
            elif (
                grid_need
                and base_kind == "normal"
                and clean.lstrip().startswith("·")
                and clean.count("　") >= 2
                and grid_need <= W - pad * 2 - 56
            ):
                wrapped = [clean]  # 网格整体放得下：不按「单行 + 空格」折行（会把标记折成孤字）
            elif (
                getattr(self, "_baro_mode", False)
                and self._table_mode
                and base_kind == "normal"
                and clean.lstrip().startswith("·")
                and "　" in clean
            ):
                # 奸商货单行按列对齐绘制：列宽已逐列计入卡宽（安全阀保证放得下），
                # 不能再按「整行原文」折行 —— 原文的全角空格分隔比列间隙宽，两件长名
                # 同行时原文超宽被折、退回普通排版，整行脱离列对齐（2026-10-16 实测）。
                wrapped = [clean]
            elif "｜" in clean:
                # 「A｜B｜C」分组正文：优先在「｜」处折行（遗物出库「推荐刷取」把「水星 · Lares」劈开过）
                wrapped = self._wrap_kv_value(
                    clean, _wrap_font, max(300, wrap_w), measure, strict=base_kind == "note"
                )
            else:
                wrapped = self._wrap_cached(clean, _wrap_font, max(300, wrap_w))
            if base_kind == "normal" and not (
                had_icon
                or timer_txt
                or level_txt
                or any(_SEG_MARK_RE.sub("", seg).strip() for seg in wrapped)
            ):
                continue
            # 非表格卡的「· 标签　值」超宽：只在值列内折行，续行（cells=["", 段]）
            # 画在值列下方，标签列与整块列对齐保持不变。以前整行退回普通段落，
            # 续行顶到行首，值里的「形态：」还会被当成「标签：值」染色。
            # 至少 3 行双格才会触发块内列对齐（见 auto_cols），少于此不折列。
            # 判据按「对齐后」的宽度：整行单看放得下、但值列起点被同块更长的标签推后时
            # 也会超宽，那样整块会放弃列对齐，所以同样要在值列内折行。
            _kc = (
                _split_cells(clean)
                if (
                    kv_rows >= 3
                    and base_kind == "normal"
                    and not self._table_mode
                    and not self._plain_body
                    and clean.lstrip().startswith("·")
                )
                else None
            )
            _budget = max(300, wrap_w) - kv_label_w - 30
            if (
                _kc
                and len(_kc) == 2
                and len(_kc[0]) <= 8
                and _budget >= 240
                and (len(wrapped) > 1 or _inline_width(measure, body_font, _kc[1]) / SS > _budget)
            ):
                _segs = self._wrap_kv_value(_kc[1], body_font, _budget, measure)
                for _j, _seg in enumerate(_segs):
                    rows.append(
                        {
                            "text": _kc[0] if _j == 0 else _seg,
                            "icon": had_icon and _j == 0,
                            "timer": timer_txt if _j == 0 else "",
                            "level": level_txt if _j == 0 else "",
                            "kind": "normal",
                            "indent": indent_lv,
                            "cells": [_kc[0], _seg] if _j == 0 else ["", _seg],
                            "cont": _j > 0,
                            "warn": "⚠" in raw,
                            "li": _li,
                            "lead": _n_sp if _j == 0 else 0,
                            "subcont": False,
                        }
                    )
                continue
            # 分列单元格（见 _split_cells 的说明）。
            # 折过行的文本不能再按原串切列：否则第 0 个折行会重画整行、
            # 后续折行又各画一次。折行行退回普通排版更安全。
            visible_parts = [part for part in wrapped if _SEG_MARK_RE.sub("", part).strip()]
            wrapped = visible_parts or [""]
            aligned = aligned_rows.get(_li)
            cells_split = (
                list(grid)
                if grid
                else (list(aligned[0]) if aligned else _split_cells(clean))
                if len(wrapped) == 1
                else None
            )
            commands = semantic.help_commands.get(_li) if semantic else None
            fragments = (
                next(_help_fragments(commands, (cells_split[0],)))
                if commands and cells_split
                else None
            )
            for j, seg in enumerate(wrapped):
                k = base_kind if (j == 0 or base_kind == "note") else kind_of(seg)
                rows.append(
                    {
                        "text": seg,
                        "icon": had_icon and j == 0,
                        "timer": timer_txt if j == 0 else "",
                        "level": level_txt if j == 0 else "",
                        "kind": k,
                        "indent": indent_lv,
                        "cells": cells_split if j == 0 else None,
                        "thead": bool(j == 0 and aligned and aligned[1] and cells_split),
                        "incarnon_evolutions": incarnon_evolutions,
                        "cont": j > 0,
                        "warn": "⚠" in raw,
                        "li": _li,
                        "explicit": role is not None,
                        "help_fragments": fragments if j == 0 else None,
                        "lead": _n_sp if j == 0 else 0,
                        "subcont": bool(
                            j > 0 and _n_sp and not clean.lstrip().startswith(("·", "▸", "◆", "※"))
                        ),
                    }
                )

        # —— 等级徽章统一宽度 ——
        # 徽章按「宽的那个」统一宽度，"75-80级 / 95-100级 / 115-120级" 三个才能
        # 左缘也齐（只右对齐的话左缘参差，玩家反馈「等级做的有些不美观」）。
        lv_box_w = (
            max(
                (_tlen(measure, timer_font, r["level"]) for r in rows if r.get("level")),
                default=0.0,
            )
            + 34 * SS
        )

        # —— 赏金卡：档位分组（每个档位包一个圆角框）★ 2026-09-27 移植外援版 ——
        # 档位头 = 我们的 `bounty_head` 行（格式层 `_BOUNTY_HEAD_PREFIX` 的「▸」判定）；
        # 其后的「任务：/奖励」行归入同组，直到下一档位头、◆ 地区横幅或 ※ 注脚。
        tier_frames: list[tuple[int, int]] = []
        if getattr(self, "_bounty_mode", False) and not self._plain_body:
            _gi = None
            for _i, _r in enumerate(rows):
                if _r["kind"] == "bounty_head":
                    if _gi is not None:
                        tier_frames.append((_gi, _i - 1))
                    _gi = _i
                    _r["_tier_head"] = True
                elif _gi is not None and _r["kind"] in ("section", "note", "tents"):
                    tier_frames.append((_gi, _i - 1))
                    _gi = None
            if _gi is not None:
                tier_frames.append((_gi, len(rows) - 1))
            # 组尾距：本组末行（组与组/组与注脚/卡尾之间留出框间空隙）；
            # 组前一行若是横幅或轮换行也加尾距，避免框顶贴住其文字。
            for _s, _e in tier_frames:
                rows[_e]["_tier_tail"] = _TIER_TAIL
                if _s > 0 and "_tier_tail" not in rows[_s - 1]:
                    rows[_s - 1]["_tier_tail"] = _TIER_TAIL

        # ==================================================================
        # 绘制管线（A「Orokin 精修」，2026-10-11 起）：
        #   · 扁平 RGB 画布（去星点/拱纹/暗角三道全幅合成）；
        #   · 分区面板：◆ 纯标题 = 区块标题，其下各行装进一块圆角面板；
        #     「◆ 标签：值」= KV 行（标签弱化、数值提亮，值列对齐）；
        #   · 去逐行分隔线 → 斑马纹（≥4 项的列表/表格）；折行续行紧排同一条纹；
        #   · ※ 注释并入一块注释面板（⚠ 行单独警示面板）；
        #   · 文字按行盒**垂直居中**（旧版顶对齐、贴底线）。
        # ==================================================================
        bounty = getattr(self, "_bounty_mode", False)
        plain = self._plain_body
        if semantic and semantic.key_values:
            for row in rows:
                if not row.get("cont") and (value := semantic.key_values.get(row.get("li"))):
                    lab, sep, val = value
                    padding = semantic.key_value_image_padding.get(row["li"])
                    if padding is None:
                        lab += sep
                    row.update(kind="kv", kv=(lab, val), kv_padding=padding or "")
        _classify_rows(rows, bounty=bounty, plain=plain)
        if news:
            for i, row in enumerate(rows):
                if row["kind"] == "normal" and row["text"].startswith("· ") and not row.get("cont"):
                    row["news_title"] = True
                    if i and rows[i - 1]["kind"] == "normal":
                        rows[i - 1]["_extra_h"] = 9

        kv_lf = f.get("bold", FS_BODY - 2)
        kv_cols = {}
        _xk = X0 + 4 * SS
        _xr = X1 - 6 * SS
        kv_x_max = (_xr - _xk) * _KEY_COL_SHARE
        for r in rows:
            if r.get("kv") and r["kv"][1]:
                group = r.get("kv_group")
                width = _tlen(measure, kv_lf, r["kv"][0] + r.get("kv_padding", "："))
                if english or group is not None or width <= 300 * SS:
                    kv_cols[group] = max(kv_cols.get(group, 0), width)

        _new = []
        for r in rows:
            if r["kind"] == "section":
                heading = r["text"].removeprefix("◆").strip()
                if calendar:
                    parts = heading.split("　", 2)
                    if len(parts) == 3 and parts[0].isdigit():
                        heading = f"⟦k⟧{parts[0]}　{parts[1]}⟦/k⟧　{parts[2]}"
                if semantic and (timer := semantic.section_timers.get(r.get("li"))):
                    heading = heading.removesuffix(timer).rstrip() + "　" + timer
                parts = self._wrap_cached(heading, section_font, section_w - 3, strict=True)
                for j, part in enumerate(parts):
                    row = r if j == 0 else dict(r, cont=True, _tier_tail=0)
                    row.update(text=part, section_last=j == len(parts) - 1)
                    _new.append(row)
                if len(parts) > 1 and r.get("_tier_tail"):
                    _new[-1]["_tier_tail"] = r.pop("_tier_tail")
            elif r.get("kv") and r["kv"][1]:
                lab, val = r["kv"]
                lw = _tlen(measure, kv_lf, lab + r.get("kv_padding", "："))
                kv_col = kv_cols.get(r.get("kv_group"), 0)
                xv_rel = min(kv_x_max, kv_col + 18 * SS if lw <= kv_col else lw + 10 * SS)
                r["kv_x"] = xv_rel
                labels = self._wrap_cached(
                    lab, kv_lf, xv_rel / SS - 10, strict=True, trim_edges=r.get("kv_padding") != ""
                )
                budget = int((_xr - _xk - xv_rel) / SS)
                if r.get("timer"):
                    budget -= int(_tlen(measure, timer_font, r["timer"]) / SS) + 40
                if (
                    "[" in val and "]" in val
                ):  # 芯片底框外扩（同普通行的 -64 口径），防「]」被折到下一行
                    budget -= 64
                # 「a｜b｜c」值优先在「｜」处折行，免得「稀有度稀有」「回收金属」被劈开
                segs = self._wrap_kv_value(
                    val, body_font, budget - 4, measure, strict="kv_group" in r
                )
                for j, pair in enumerate(zip_longest(labels, segs, fillvalue="")):
                    row = r if j == 0 else dict(r, cont=True, timer="", level="", icon=False)
                    row["kv"] = pair
                    _new.append(row)
            elif r.get("kv"):
                lab, _ = r["kv"]
                parts = self._wrap_cached(
                    lab,
                    kv_lf,
                    (_xr - _xk) / SS - 3,
                    strict=True,
                    trim_edges=r.get("kv_padding") != "",
                )
                r["kv"] = (parts[0], "")
                _new.append(r)
                for part in parts[1:]:
                    _new.append(dict(r, kv=(part, ""), cont=True, timer="", level=""))
            else:
                _new.append(r)
        tier_frames = [(rows[start], rows[end]) for start, end in tier_frames]
        rows = _new
        _dense = workshop.current().compression(len(rows))
        RH = {
            "normal": RH_ROW - _dense,
            "numbered": RH_ROW + 2,
            "bounty_head": RH_ROW,
            "kv": RH_ROW + 4,
            "section": RH_SEC,
            "note": RH_NOTE,
            "tents": 0,
            "chart": 0,
        }

        def _base_h(r):
            if r["kind"] == "note":
                return RH_NOTE
            if r.get("cont"):
                return RH_CONT - _dense // 2
            if r["kind"] == "section":
                return RH_SEC - _dense
            return RH[r["kind"]]

        PADB, GAP = workshop.current().gaps
        layout = []  # (row, y, h_text, h_total, block_idx)
        blocks = []  # [kind, y0, y1]
        yy = 0
        cur = None

        def _close():
            nonlocal yy, cur
            if cur is not None:
                yy += PADB
                cur[2] = yy
                blocks.append(cur)
                yy += GAP
                cur = None

        for r in rows:
            k = r["kind"]
            bh = _base_h(r)
            tot = bh + r.get("_tier_tail", 0) + r.get("_extra_h", 0)
            if k == "section":
                _close()
                layout.append((r, yy, bh, tot, -1))
                yy += tot
                continue
            want = "body"
            if k == "note":
                want = "warn" if r.get("warn") else "note"
            if bounty and k != "note":
                want = "none"
            if cur is None or cur[0] != want:
                _close()
                cur = [want, yy, 0]
                yy += PADB
            layout.append((r, yy, bh, tot, len(blocks)))
            yy += tot
        _close()
        body_h = max(0, yy - GAP)

        HEAD = 128
        FOOT = 70
        H = outer * 2 + 30 + HEAD + body_h + 26 + FOOT

        # 渐变只随高度变化，每行插值一次即可。
        Wp, Hp = W * SS, H * SS
        if Wp * Hp > MAX_CANVAS_PIXELS:
            _LOGGER.warning("卡片排版后画布 %dx%d 超过像素预算，已降级文字", Wp, Hp)
            return None
        img = _gradient_background(Wp, Hp)
        if _THEME["bg_image"] is not None:
            img = workshop.backdrop(img, _THEME) or _with_bg_image(
                img,
                _THEME["bg_image"],
                _THEME["bg_dim"],
                _THEME["bg_fit"],
                _THEME["bg_pos"],
                _THEME["bg_scale"],
            )
        d = fonts.guard_draw(img) if fonts is not None else ImageDraw.Draw(img)

        # —— 外框：Orokin 切角金框 + 四角金饰 ——
        box = (outer * SS, outer * SS, (W - outer) * SS, (H - outer) * SS)
        _chamfer(d, box, 22 * SS, outline=GOLD_DIM, width=2 * SS)
        for cx, cy, sx, sy in (
            (box[0], box[1], 1, 1),
            (box[2], box[1], -1, 1),
            (box[0], box[3], 1, -1),
            (box[2], box[3], -1, -1),
        ):
            L = 30 * SS
            d.line([(cx, cy + sy * L), (cx + sx * L, cy)], fill=GOLD_BRIGHT, width=3 * SS)

        def _ty(font, yc):
            v = getattr(font, "_wf_midline", None)
            if v is None:
                bb = d.textbbox((0, 0), "国Ag", font=font, anchor="la")
                v = (bb[1] + bb[3]) / 2
                try:
                    font._wf_midline = v
                except AttributeError:
                    pass
            return yc - v

        # —— 头部：kicker（英文栏目名，强调色）+ 标题 + 页码胶囊 + 分隔线 ——
        y0 = (outer + 30) * SS
        kf = f.get("bold", 18)
        kx = X0
        tx = kx
        for ch in slug:
            d.text((kx, y0), ch, font=kf, fill=accent)
            kx += _tlen(d, kf, ch) + 3 * SS
        pf = f.get("bold", 24)
        chip_w = (_tlen(d, pf, page_chip) + 34 * SS) if page_chip else 0
        title_right = X1 - 3 * SS - (chip_w + 20 * SS if page_chip else 0)
        t_font = None
        for _sz in (FS_TITLE, 40, 36, 32, 29):
            t_font = f.get("bold", _sz)
            if _tlen(d, t_font, title) <= title_right - tx:
                break
        else:
            title = _fit_title(d, t_font, title, title_right - tx)
        ty_title = y0 + 28 * SS
        d.text((tx, ty_title), title, font=t_font, fill=INK)
        if page_chip:
            ch_y0, ch_y1 = ty_title + 8 * SS, ty_title + 52 * SS
            d.rounded_rectangle(
                [X1 - chip_w, ch_y0, X1, ch_y1],
                radius=22 * SS,
                fill=_tint(accent, 40),
                outline=accent,
                width=SS,
            )
            d.text(
                (X1 - chip_w / 2 - _tlen(d, pf, page_chip) / 2, _ty(pf, (ch_y0 + ch_y1) / 2)),
                page_chip,
                font=pf,
                fill=INK,
            )
        rule_y = y0 + 98 * SS
        d.line([(X0, rule_y), (X1, rule_y)], fill=HAIR, width=SS)
        # Keep a short metal inlay at the baseline, clear of translated titles.
        d.line([(X0, rule_y), (X0 + 62 * SS, rule_y)], fill=accent, width=3 * SS)
        mx = X0 + 73 * SS
        d.polygon(
            [
                (mx - 5 * SS, rule_y),
                (mx, rule_y - 5 * SS),
                (mx + 5 * SS, rule_y),
                (mx, rule_y + 5 * SS),
            ],
            fill=GOLD_BRIGHT,
        )
        d.line([(mx + 10 * SS, rule_y), (mx + 38 * SS, rule_y)], fill=GOLD_DIM, width=SS)

        by = (outer + 30 + HEAD) * SS
        x_text = X0 + 28 * SS
        x_bullet = X0 + 10 * SS
        x_num_text = X0 + 50 * SS
        x_right = X1 - 6 * SS

        # —— 面板 + 斑马纹 ——
        zebra_rows: set = set()
        zebra_blocks: set = set()
        for bi, (bk, b0, b1) in enumerate(blocks):
            if bk == "none":
                continue
            rect = [PX0, by + b0 * SS, PX1, by + b1 * SS]
            if bk == "body":
                if _panel_translucent():
                    _translucent_fill(img, rect, PANEL_BG, _THEME["panel_alpha"], 12 * SS)
                    d.rounded_rectangle(rect, radius=12 * SS, outline=PANEL_LINE, width=SS)
                else:
                    d.rounded_rectangle(
                        rect, radius=12 * SS, fill=PANEL_BG, outline=PANEL_LINE, width=SS
                    )
                items = [lay for lay in layout if lay[4] == bi]
                has_kv = any(lay[0]["kind"] == "kv" for lay in items)
                n_items = sum(1 for lay in items if not lay[0].get("cont"))
                if not has_kv and n_items >= (2 if news else 4):
                    zebra_blocks.add(bi)
                    idx = -1
                    for lay in items:
                        r = lay[0]
                        if r.get("thead"):
                            continue
                        if not r.get("cont"):
                            idx += 1
                        if idx % 2 == 1:
                            zebra_rows.add(id(r))
                            ry = by + lay[1] * SS
                            zr = [PX0 + SS, ry, PX1 - SS, ry + lay[3] * SS]
                            if _panel_translucent():
                                _translucent_fill(img, zr, PANEL_ALT, _THEME["panel_alpha"], 0)
                            else:
                                d.rectangle(zr, fill=PANEL_ALT)
            else:
                fill = WARN_BG if bk == "warn" else NOTE_BG
                bar = WARN_BAR if bk == "warn" else NOTE_BAR
                if _panel_translucent():
                    _translucent_fill(img, rect, fill, _THEME["panel_alpha"], 10 * SS)
                else:
                    d.rounded_rectangle(rect, radius=10 * SS, fill=fill)
                d.rectangle([PX0, rect[1] + 6 * SS, PX0 + 4 * SS, rect[3] - 6 * SS], fill=bar)

        # 非表格卡：同一面板内 ≥2 行「≥3 格」的行 → 块内自动列对齐（统一网格）
        auto_cols: dict = {}
        if not self._table_mode and not plain:
            _by_blk: dict = {}
            for lay in layout:
                _c = lay[0].get("cells")
                if (
                    _c
                    and len(_c) >= 2
                    and lay[0]["kind"] == "normal"
                    and not lay[0].get("table_columns")
                    and not (pair_col is not None and len(_c) == 2 and _PAIR_RE.match(_c[1]))
                ):
                    _by_blk.setdefault(lay[4], []).append(_c)
            for _bi, _cl in _by_blk.items():
                if len(_cl) < 3 and not any(len(c) >= 3 for c in _cl):
                    continue
                _n = max(len(c) for c in _cl)
                _ws = [
                    max(
                        (_inline_width(d, body_font, c[i]) for c in _cl if len(c) > i),
                        default=0,
                    )
                    for i in range(_n)
                ]
                _pos, _acc = [], 0.0
                for ci, _w in enumerate(_ws):
                    _pos.append(_acc)
                    gap = 40 if english and self._analysis_mode and _n == 4 and ci == 0 else 30
                    _acc += _w + gap * SS
                _tw_blk = max(
                    (
                        _tlen(d, timer_font, lay[0]["timer"]) + 40 * SS
                        for lay in layout
                        if lay[4] == _bi and lay[0].get("timer")
                    ),
                    default=0.0,
                )
                if _acc - 30 * SS <= x_right - x_text - _tw_blk:
                    auto_cols[_bi] = _pos

        # 列对齐（同旧版口径）
        arb_cols = None
        if self._table_mode and not build_card and not trait_table:
            split_rows = [
                r["cells"]
                for r in rows
                if r.get("cells")
                and r["kind"] in ("normal", "numbered")
                and not r.get("table_columns")
            ]
            ncol = max((len(r) for r in split_rows), default=0)
            arb_cols = []
            acc = 0
            for ci in range(ncol):
                # ★ 量列宽必须先剥掉行内染段标记（`⟦g⟧…⟦/g⟧` 之类）：标记本身不显示，
                #   但会被 textlength 当成可见字符算进去 —— 「词条范围」卡的高亮列因此
                #   量宽 ~120px，把后面各列整体右推、末列被切在面板外（2026-10-24 实测）。
                #   宽度预扫描（col_max）本来就剥了，这里漏了 ⇒ 两处口径不一致。
                wpx = max(
                    (_inline_width(d, body_font, r[ci]) for r in split_rows if len(r) > ci),
                    default=0,
                )
                arb_cols.append(acc)
                acc += wpx + 24 * SS
            if not split_rows:
                arb_cols = None

        # 赏金档位框（沿用旧逻辑，坐标改由 layout 给出）
        if tier_frames:
            pos = {id(lay[0]): lay for lay in layout}
            for start, end in tier_frames:
                ls, le = pos.get(id(start)), pos.get(id(end))
                if not ls or not le:
                    continue
                fy0 = by + ls[1] * SS - _TIER_PAD * SS
                fy1 = by + (le[1] + le[2]) * SS + _TIER_PAD * SS
                d.rounded_rectangle(
                    (x_text - _TIER_FRAME_L * SS, fy0, X1 + 10 * SS, fy1),
                    radius=10 * SS,
                    fill=TIER_FRAME_FILL,
                    outline=TIER_FRAME_LINE,
                    width=SS,
                )

        # 组合色底带和正文共用同一区块的列坐标。
        for hi, (row, start, _, _, _) in enumerate(layout):
            band = row.get("table_band")
            if not band:
                continue
            offset, width, shade = band
            end = hi
            for j in range(hi + 1, len(layout)):
                if layout[j][0].get("table_columns") is not row["table_columns"]:
                    break
                end = j
            rect = (
                x_text + (offset - 5) * SS,
                by + start * SS,
                x_text + (offset + width + 5) * SS,
                by + (layout[end][1] + layout[end][3]) * SS,
            )
            fill = _tint(_span_color(shade, INK) or INK, 14)
            if _panel_translucent():
                _translucent_fill(img, rect, fill, _THEME["panel_alpha"], 0)
            else:
                d.rectangle(rect, fill=fill)

        last_block = None
        for r_, ry, bh, tot, bi in layout:
            t = r_["text"]
            k = r_["kind"]
            y = by + ry * SS
            h = bh * SS
            yc = y + h / 2
            if k == "section":
                if not r_.get("cont"):
                    d.polygon(self._diamond(PX0 + 8 * SS, yc, 8 * SS), fill=accent)
                xe = self._draw_tokens(
                    d, t, section_x, _ty(section_font, yc), section_font, GOLD_BRIGHT, X1
                )
                if r_["section_last"] and xe < X1 - 40 * SS:
                    d.line([(xe + 18 * SS, yc), (PX1, yc)], fill=PANEL_LINE, width=SS)
                continue
            if bi != last_block:
                last_block = bi
                first = True
            else:
                first = False
            if k == "note":
                nf = note_font
                self._in_note = True
                try:
                    self._draw_tokens(
                        d,
                        t.lstrip("※").strip(),
                        x_text - 8 * SS,
                        _ty(nf, yc),
                        nf,
                        INK_DIM if r_.get("warn") else INK_FAINT,
                        x_right,
                    )
                finally:
                    self._in_note = False
                continue
            if k == "tents":
                self._draw_tent_blocks(
                    d,
                    r_.get("tents") or [],
                    x_text - _TIER_FRAME_L * SS,
                    y,
                    tot * SS,
                    (X1 + 10 * SS) - (x_text - _TIER_FRAME_L * SS),
                    body_font,
                    f.get("bold", 29),
                    accent,
                )
                continue
            if k == "chart":
                self._draw_chart(
                    img,
                    d,
                    r_.get("chart") or {},
                    x_text - 6 * SS,
                    x_right + 6 * SS,
                    y,
                    tot * SS,
                    accent,
                    note_font,
                    f.get("bold", 22),
                )
                continue
            if r_.get("table_columns"):
                header = r_["thead"]
                font = table_head_font if header else body_font
                self._draw_card_table_row(d, r_, x_text, _ty(font, yc), font)
                label = r_["table_timer_label"]
                if label:
                    d.text(
                        (x_right - _tlen(d, font, label), _ty(font, yc)),
                        label,
                        font=font,
                        fill=INK_FAINT,
                    )
                if header:
                    d.line([(PX0 + 12 * SS, y + h), (PX1 - 12 * SS, y + h)], fill=HAIR, width=SS)
            elif r_.get("build_columns"):
                header = r_.get("thead", False)
                font = f.get("bold", FS_NOTE) if header else body_font
                columns = r_["build_columns"]
                if columns == _BUILD_EQUIPMENT_COLUMNS:
                    table_x = x_text
                    d.ellipse(
                        [x_bullet - 3 * SS, yc - 3 * SS, x_bullet + 3 * SS, yc + 3 * SS],
                        fill=GOLD_DIM,
                    )
                elif r_.get("trait_table"):
                    table_x = x_text
                else:
                    table_x = (PX0 + PX1 - sum(columns[-1]) * SS) / 2
                self._draw_build_cells(d, r_, table_x, _ty(font, yc), font, header, x_right)
                if header:
                    d.line([(PX0 + 12 * SS, y + h), (PX1 - 12 * SS, y + h)], fill=HAIR, width=SS)
            elif k == "kv":
                lab, val = r_["kv"]
                if not first and not r_.get("cont"):
                    d.line([(x_text - 20 * SS, y), (X1 + 4 * SS, y)], fill=HAIR, width=SS)
                lab_col = GOLD
                xk = X0 + 4 * SS
                if not val:
                    self._draw_tokens(d, lab, xk, _ty(kv_lf, yc), kv_lf, lab_col, x_right)
                    continue
                if lab in _STEEL_LABELS:
                    lab_col = RED
                if lab:
                    d.text((xk, _ty(kv_lf, yc)), lab, font=kv_lf, fill=lab_col)
                xv = xk + r_["kv_x"]
                vt, _tail = _parse_color_segs(val)
                if relic_summary and r_.get("li") == 1:
                    xe = self._draw_tokens(
                        d, vt, xv, _ty(body_font, yc), body_font, INK, x_right, mark_chips=True
                    )
                else:
                    xe = self._draw_tokens(d, vt, xv, _ty(body_font, yc), body_font, INK, x_right)
                for _st, _sc in _tail:
                    d.text((xe, _ty(body_font, yc)), _st, font=body_font, fill=_sc)
                    xe += _tlen(d, body_font, _st)
                # 计时/等级列照旧
            elif k == "numbered":
                num, rest = t.split(".", 1)
                nb = f.get("bold", 22)
                bw_, bh_ = 38 * SS, 30 * SS
                bx0 = X0 - 4 * SS
                d.rounded_rectangle(
                    [bx0, yc - bh_ / 2, bx0 + bw_, yc + bh_ / 2],
                    radius=8 * SS,
                    fill=_tint(accent, 46),
                )
                d.text(
                    (bx0 + (bw_ - _tlen(d, nb, num)) / 2, _ty(nb, yc)),
                    num,
                    font=nb,
                    fill=GOLD_BRIGHT,
                )
                self._draw_tokens(
                    d, rest.strip(), x_num_text, _ty(body_font, yc), body_font, INK, x_right
                )
            elif r_.get("thead") and (arb_cols is not None or bi in auto_cols):
                hf = f.get("bold", FS_NOTE)
                xt = x_text + r_.get("indent", 0) * _INDENT_PX * SS
                _cols = arb_cols if arb_cols is not None else auto_cols[bi]
                self._draw_aligned_cells(
                    d, r_["cells"], _cols, xt, _ty(hf, yc), hf, x_right, header=True
                )
                d.line([(PX0 + 12 * SS, y + h), (PX1 - 12 * SS, y + h)], fill=HAIR, width=SS)
            else:
                xt = x_text + r_.get("indent", 0) * _INDENT_PX * SS
                ty = _ty(body_font, yc)
                if r_.get("incarnon_evolutions") and (r_.get("cont") or t.startswith("· ")):
                    if not r_.get("cont"):
                        name, sep, effect = t[2:].partition(" · ")
                        d.ellipse(
                            [x_bullet - 3 * SS, yc - 3 * SS, x_bullet + 3 * SS, yc + 3 * SS],
                            fill=GOLD_DIM,
                        )
                        d.text((xt, ty), name, font=body_font, fill=GOLD_BRIGHT)
                        xt += _tlen(d, body_font, name)
                        t = sep + effect
                    self._draw_tokens(d, t, xt, ty, body_font, INK_DIM, x_right)
                    continue
                if r_["icon"]:
                    d.polygon(self._diamond(x_bullet, yc, 6 * SS), fill=accent)
                elif r_.pop("_tier_head", False):
                    t = t.lstrip("　")[1:].strip()
                elif t.startswith(("·", "▸")):
                    t = t[1:].strip()
                    if r_.get("news_title") or (
                        bi not in zebra_blocks
                        and bi not in auto_cols
                        and not (arb_cols is not None and r_.get("cells"))
                    ):
                        d.ellipse(
                            [x_bullet - 3 * SS, yc - 3 * SS, x_bullet + 3 * SS, yc + 3 * SS],
                            fill=GOLD_DIM,
                        )
                if r_.get("cont"):
                    pass
                t, _tail_segs = _parse_color_segs(t)
                if task := r_.get("bounty_task"):
                    label, mission, challenges = task
                    d.text((xt, ty), label, font=body_font, fill=INK_DIM)
                    self._draw_bounty_task(
                        d, mission, challenges[0], xt + _tlen(d, body_font, label), ty, body_font
                    )
                    for n, line in enumerate(challenges[1:], 1):
                        d.text(
                            (xt, ty + n * RH_CONT * SS), line, font=body_font, fill=CHALLENGE_COLOR
                        )
                    continue
                if self._bounty_mode and r_.get("level") and not r_["icon"]:
                    prefix = semantic.mission_prefixes.get(r_.get("li"), "") if semantic else ""
                    if prefix and t.startswith(prefix):
                        _mt, _rest = prefix, t[len(prefix) :].lstrip(" ")
                    else:
                        _mt, _rest = _split_leading_type(t)
                    if _mt:
                        d.text((xt, ty), _mt, font=body_font, fill=MISSION_TYPE_COLOR)
                        _gap = "" if _mt.endswith(("：", ":")) else " "
                        xt += _tlen(d, body_font, _mt) + _tlen(d, body_font, _gap)
                        t = _rest
                if r_.get("timer") and t.endswith("："):
                    t = t[:-1]
                head, sep, rest = _kv_partition(t)
                _x_end = None
                # 已按列对齐的分格行（表格列 / 非表格卡块内列）一律走列绘制：
                # 值里出现「形态：…」时不能把「标签　形态」当成「标签：值」截走。
                _aligned = bool(
                    r_.get("cells")
                    and (arb_cols is not None or (bi in auto_cols and len(r_["cells"]) >= 2))
                )
                if _is_label_row(head, bool(sep), _aligned):
                    if not rest.strip():
                        # 值被抽成右侧计时列：整句当标题，去掉悬空的冒号
                        _x_end = self._draw_tokens(d, head, xt, ty, body_font, INK, x_right)
                    elif (
                        rest.startswith("暂无")
                        or re.match(r"None\b", rest)
                        or (tc and rest.startswith(_EMPTY_PREFIX_TC))
                    ):
                        d.text((xt, ty), head + sep, font=body_font, fill=INK)
                        d.text(
                            (xt + _tlen(d, body_font, head + sep), ty),
                            rest,
                            font=body_font,
                            fill=INK_FAINT,
                        )
                    else:
                        d.text((xt, ty), head + sep, font=body_font, fill=INK_DIM)
                        adv = _tlen(d, body_font, head + sep)
                        if self._bounty_mode and (
                            head in ("任务", "Task") or (tc and head == ui("bounty.task_label"))
                        ):
                            self._draw_task_rest(d, rest, xt + adv, ty, body_font, x_right)
                        else:
                            _x_end = self._draw_tokens(
                                d, rest, xt + adv, ty, body_font, INK, x_right
                            )
                elif arb_cols is not None and r_.get("cells"):
                    self._draw_aligned_cells(
                        d,
                        r_["cells"],
                        arb_cols,
                        xt,
                        ty,
                        body_font,
                        x_right,
                        plain=plain,
                        help_fragments=r_.get("help_fragments"),
                    )
                else:
                    _cells = r_.get("cells")
                    if (
                        descent_col is not None
                        and _cells
                        and len(_cells) == 3
                        and _DESC_HEAD_RE.match(_cells[0])
                    ):
                        self._draw_tokens(d, _cells[0], xt, ty, body_font, INK, x_right)
                        self._draw_tokens(
                            d,
                            _cells[1],
                            xt + descent_col[0],
                            ty,
                            body_font,
                            INK
                            if _cells[0].endswith((" [7]", " [14]", " [21]"))
                            else MISSION_TYPE_COLOR,
                            x_right,
                        )
                        self._draw_tokens(
                            d,
                            _cells[2],
                            xt + descent_col[0] + descent_col[1],
                            ty,
                            body_font,
                            INK,
                            x_right,
                        )
                    elif (
                        pair_col is not None
                        and _cells
                        and len(_cells) == 2
                        and _PAIR_RE.match(_cells[1])
                    ):
                        self._draw_tokens(d, _cells[0], xt, ty, body_font, INK, x_right)
                        self._draw_tokens(d, _cells[1], xt + pair_col, ty, body_font, INK, x_right)
                    elif _cells and bi in auto_cols and len(_cells) >= 2:
                        self._draw_aligned_cells(
                            d, _cells, auto_cols[bi], xt, ty, body_font, x_right, dim=True
                        )
                    elif _cells and len(_cells) >= 2 and not self._table_mode:
                        # 非表格卡的「名称　说明」双格：第二格弱化，形成主次
                        xe = self._draw_tokens(d, _cells[0], xt, ty, body_font, INK, x_right)
                        rest2 = "　".join(_cells[1:])
                        self._draw_tokens(
                            d,
                            rest2,
                            xe + _tlen(d, body_font, "　"),
                            ty,
                            body_font,
                            INK_DIM,
                            x_right,
                        )
                    elif nightwave and r_.get("sub"):
                        d.text((xt, ty), t, font=body_font, fill=INK_DIM)
                        _x_end = xt + _tlen(d, body_font, t)
                    else:
                        _x_end = self._draw_tokens(
                            d, t, xt, ty, body_font, INK_DIM if r_.get("sub") else INK, x_right
                        )
                if _tail_segs and _x_end is not None:
                    for _seg_txt, _seg_col in _tail_segs:
                        d.text((_x_end, ty), _seg_txt, font=body_font, fill=_seg_col)
                        _x_end += _tlen(d, body_font, _seg_txt)
            lv = r_.get("level")
            if lv and not r_.get("timer"):
                tw = _tlen(d, timer_font, lv)
                bw = max(lv_box_w, tw + 28 * SS)
                dh = 36 * SS
                d.rounded_rectangle(
                    (x_right - bw, yc - dh / 2, x_right, yc + dh / 2),
                    radius=8 * SS,
                    fill=_tint(STEEL, 40),
                )
                d.text((x_right - bw / 2, yc), lv, font=timer_font, fill=STEEL, anchor="mm")
            if r_.get("timer"):
                tv = r_["timer"]
                main_txt, paren = tv, ""
                mp = _TIMER_PAREN_RE.search(tv)
                if mp:
                    main_txt, paren = tv[: mp.start()], tv[mp.start() :]
                tw_main = _tlen(d, timer_font, main_txt)
                tw_par = _tlen(d, note_font, paren) if paren else 0
                tx0 = x_right - tw_main - (tw_par + 8 * SS if paren else 0)
                d.text((tx0, _ty(timer_font, yc)), main_txt, font=timer_font, fill=AMBER)
                if paren:
                    d.text(
                        (tx0 + tw_main + 8 * SS, _ty(note_font, yc)),
                        paren,
                        font=note_font,
                        fill=TIME_DIM,
                    )

        # —— 底部：平台 + 来源（左）· 水印（右）——
        fy = by + (body_h + 26) * SS
        d.line([(X0, fy), (X1, fy)], fill=HAIR, width=SS)
        sf_ = f.get("regular", 20)
        fyc = fy + 34 * SS
        left = " · ".join(x for x in ([plat_chip] if plat_chip else []) + foot_notes)
        wm = f"{CARD_BRAND} {WATERMARK_VERSION}"
        wm_font = f.get("bold", 18)
        wm = workshop.mark(wm, d, wm_font, (X1 - X0) * 0.52, _tlen)
        wm_left = X1 - _tlen(d, wm_font, wm)
        footer_right = wm_left
        logo = _THEME["logo"] if workshop.current().badge else None
        if logo is not None:
            logo_h = min(40 * SS, max(1, int((wm_left - X0) * logo.height / (3 * logo.width))))
            logo_right = int(wm_left - 14 * SS)
            footer_right = logo_right - max(1, int(logo.width * logo_h / logo.height))
            _paste_logo(img, logo, logo_right, fyc, logo_h)
        if left:
            left = _fit_title(d, sf_, " ".join(left.splitlines()), footer_right - X0 - 20 * SS)
            d.text((X0, _ty(sf_, fyc)), left, font=sf_, fill=INK_FAINT)
        d.text((X1, fyc), wm, font=wm_font, fill=INK_FAINT, anchor="rm")

        d = None
        if SS == 2:
            # 2× BOX 先横后纵各做一次带舍入的两像素均值。横向完成即可释放原画布。
            img = img.reduce((2, 1))
            final = img.reduce((1, 2))
        else:
            final = img.resize((W, H), Image.Resampling.BOX)
        img = None
        out = self.cache_dir / f"card_{random.randrange(1 << 40):010x}.png"
        _save_flat_png(final, out, custom_background=_THEME["bg_image"] is not None)
        final = None
        # 正式回复由 main 的交付/取消路径清理，预览由面板读取后删除。
        # 不能按数量抢删：图片组件只持有路径，前一回复可能还没完成上传。
        _malloc_trim()
        return str(out)

    # ------------------------------------------------------------------

    @staticmethod
    def _chart_label_rect(
        d,
        cx: float,
        cy: float,
        lines: list[str],
        font,
        side: str,
        box: tuple[float, float, float, float],
    ) -> Optional[tuple[float, float, float, float]]:
        """算关键点标注小片的外接框 —— **纯几何、不落笔**；放不下返回 None。

        ``side`` = ``"up"`` / ``"down"``：放在关键点的上方还是下方。横向不按锚点放，
        先按「点上方居中」定位再整体收进画区（``box``）—— 序列末点贴着右缘时，
        任何右锚标注都会越界（2026-10-23 实测：48h 图的「最新」标注因此消失）。

        ★ 必须与落笔分离：调用方要拿框先去重（撞上已放的标注就翻面重算）。
        先画后判会在画布上留下被否决的残片（同日实测：48h 图出现两个「最新」小片）。
        """
        lh = font.size + 4 * SS
        th = lh * len(lines) + 2 * 4 * SS
        tw = max((d.textlength(s, font=font) for s in lines), default=0.0)
        w = tw + 2 * 8 * SS
        if w > box[2] - box[0]:
            return None
        bx = min(max(cx - w / 2, box[0]), box[2] - w)
        if side == "up":
            by = cy - CHART_DOT_R * SS - 5 * SS - th
        else:
            by = cy + CHART_DOT_R * SS + 5 * SS
        rect = (bx, by, bx + w, by + th)
        if rect[1] < box[1] or rect[3] > box[3]:
            return None
        return rect

    @staticmethod
    def _draw_chart_label(img, d, rect, lines: list[str], font) -> None:
        """把已定好位的标注小片画出来：底色小片 + 居中两行（数值行 / 时间行）。

        底色用面板底色 —— 折线与网格穿字而过时读不清（维护者 2026-10-23 的原始诉求），
        压一层底再写字。
        """
        _translucent_fill(img, rect, PANEL_BG, 0.86, 6 * SS)
        d.rectangle(list(rect), outline=PANEL_LINE, width=max(1, SS // 2))
        lh = font.size + 4 * SS
        cy = rect[1] + 4 * SS + lh / 2
        for i, s in enumerate(lines):
            d.text(((rect[0] + rect[2]) / 2, cy + i * lh), s, font=font, fill=INK, anchor="mm")

    @staticmethod
    def _draw_volumes(d, counts, x, top, base, font) -> None:
        peak = max((v for v in counts if v is not None), default=0)
        left, right = x(0), x(len(counts) - 1)
        color = _mix(PANEL_ALT, CYAN, 0.83)
        width = min(18 * SS, (x(1) - left) * 0.70)
        label_x = left - 12 * SS
        d.text(
            (label_x, (top + base) / 2),
            chart_volume_label(),
            font=font,
            anchor="rm",
            fill=INK_DIM,
        )
        d.text((label_x, base), "0", font=font, anchor="rm", fill=INK_DIM)
        d.line([(left, base), (right, base)], fill=PANEL_LINE, width=SS)
        if peak:
            d.line([(left, top), (right, top)], fill=PANEL_LINE, width=SS)
            peak_label = str(peak) if peak < 100000 else f"{peak:.1g}"
            d.text((label_x, top), peak_label, font=font, anchor="rm", fill=INK_DIM)
        for i, count in enumerate(counts):
            if count is None:
                continue
            cx = x(i)
            start, end = cx - width / 2, cx + width / 2
            if count == 0:
                d.line([(start, base), (end, base)], fill=color, width=2 * SS)
                continue
            height = max(SS, (base - top) * count / peak)
            d.rounded_rectangle(
                (start, base - height, end, base),
                radius=min(2 * SS, height / 3, width / 3),
                fill=color,
            )

    def _draw_chart(
        self,
        img,
        d,
        chart: dict,
        x0: float,
        x1: float,
        y: float,
        h: float,
        accent,
        label_font,
        title_font,
    ) -> None:
        """价格趋势折线图（§CHART 行）：坐标轴 + 网格 + 折线 + 可选成交量柱 + 关键点标注。

        坐标：``x0/x1`` 是横向可用区（光栅像素），``y`` 是行顶、``h`` 是行高。
        画法固定四层：底板 → 网格与刻度 → 折线 → 三个关键点标注。配色全部取
        主题槽位（底板 PANEL_ALT、网格 PANEL_LINE、刻度 INK_DIM、折线 accent），
        所以**亮暗主题都成立**（主题改的是这些槽位本身，不是写死的颜色）。
        空值（该小时/该日无成交）用浅色虚线示意跨度，不连成假实线。
        """
        vals: list[Optional[float]] = chart.get("values") or []
        labs: list[str] = chart.get("labels") or []
        volumes = chart.get("volumes")
        unit = chart.get("unit") or ""
        n = len(vals)
        px0 = x0 + CHART_PAD_L * SS
        px1 = x1 - CHART_PAD_R * SS
        py0 = y + CHART_PAD_T * SS
        baseline = y + h - (CHART_PAD_B + (CHART_AXIS_GAP if volumes else 0)) * SS
        py1 = baseline - (CHART_VOLUME_H * SS if volumes else 0)
        if n < 2 or px1 - px0 < 60 * SS or py1 - py0 < 40 * SS:
            return
        plot = (px0, py0, px1, py1)
        # —— 底板：整行一块圆角板，折线不会「浮」在背景图上 ——
        _translucent_fill(img, (x0, y + 2 * SS, x1, y + h - 2 * SS), PANEL_ALT, 1.0, 10 * SS)
        d.rounded_rectangle(
            (x0, y + 2 * SS, x1, y + h - 2 * SS), radius=10 * SS, outline=PANEL_LINE, width=SS
        )
        # —— 标题带（超宽截断：标题来自机器行字段，长度不受本函数控制）——
        ttl = chart.get("title") or ""
        if unit:
            ttl = f"{ttl}（{unit}）"
        if ttl:
            ttl = _fit_title(d, title_font, ttl, (x1 - 14 * SS) - (x0 + 14 * SS))
            d.text((x0 + 14 * SS, y + 5 * SS), ttl, font=title_font, fill=INK_DIM)
        # —— 纵轴值域：上下各留 8% 余量，全等序列也要有高度（否则除零）——
        lo, hi = chart_bounds(vals)

        def _xv(i: int) -> float:
            return px0 + (px1 - px0) * i / (n - 1)

        def _yv(v: float) -> float:
            return py1 - (py1 - py0) * (v - lo) / (hi - lo)

        # —— 网格 + 纵轴刻度（含顶/底）——
        for gi in range(CHART_AXIS_LINES):
            t = gi / (CHART_AXIS_LINES - 1)
            gy = py1 - (py1 - py0) * t
            d.line([(px0, gy), (px1, gy)], fill=PANEL_LINE, width=max(1, SS // 2))
            # 刻度标签纵向收进画区：顶/底那条网格线的标签居中画会探进标题带
            # 与横轴标签带（2026-10-23 实测「48h 中位走势」被 270p 压住）。
            _lh = label_font.size
            ly = min(max(gy, py0 + _lh / 2), py1 - _lh / 2)
            d.text(
                (px0 - 12 * SS, ly),
                f"{_fmt_num(lo + (hi - lo) * t)}{unit}",
                font=label_font,
                fill=INK_DIM,
                anchor="rm",
            )
        if volumes:
            self._draw_volumes(d, volumes, _xv, py1 + 22 * SS, baseline, label_font)
        # —— 横轴刻度：首/中/尾三点，避免 48 个小时标签糊成一片 ——
        # 首点左对齐、末点右对齐：居中画会有一半探进左侧价格沟里（与底部的
        # 纵轴刻度标签叠在一起）。
        for ti in sorted({0, n // 2, n - 1}):
            lab = labs[ti] if ti < len(labs) else ""
            if not lab:
                continue
            d.text(
                (_xv(ti), baseline + 6 * SS),
                lab,
                font=label_font,
                fill=INK_FAINT,
                anchor="la" if ti == 0 else ("ra" if ti == n - 1 else "ma"),
            )
        # —— 折线：相邻观测用实线，缺口用浅色虚线示意跨度 ——
        prev: Optional[tuple[int, tuple[float, float]]] = None
        for i, v in enumerate(vals):
            if v is None:
                continue
            pt = (_xv(i), _yv(v))
            if prev is not None:
                prev_idx, start = prev
                if prev_idx == i - 1:
                    d.line([start, pt], fill=accent, width=CHART_LINE_W * SS, joint="curve")
                else:
                    dx, dy = pt[0] - start[0], pt[1] - start[1]
                    count = max(2, round(math.hypot(dx, dy) / (10 * SS)))
                    for j in range(count):
                        d.line(
                            [
                                (start[0] + dx * k / count, start[1] + dy * k / count)
                                for k in (j, j + 0.45)
                            ],
                            fill=INK_FAINT,
                            width=max(1, SS * 2),
                        )
                    for x_pt, y_pt in (start, pt):
                        r = 3 * SS
                        d.ellipse((x_pt - r, y_pt - r, x_pt + r, y_pt + r), fill=accent)
            prev = (i, pt)
        # —— 三个关键点：最高 / 最低 / 最新，各自标数值 + 时间 ——
        idx = [i for i, v in enumerate(vals) if v is not None]
        hi_i = max(idx, key=lambda i: vals[i])
        lo_i = min(idx, key=lambda i: vals[i])
        last_i = idx[-1]
        # 同一索引可能身兼数职：单调上升的序列上「最高」就是「最新」，全程持平的序列
        # 「最高」就是「最低」。合成一条标注 —— 拆成两条会抢同一位置，去重逻辑只留先放的
        # 那条，用户就看不到「最新」了（2026-10-23 实测）。
        roles: dict[int, list[str]] = {}
        for _tag, _i in (("hi", hi_i), ("lo", lo_i), ("last", last_i)):
            roles.setdefault(_i, []).append(_tag)
        marks = []
        for _i, _tags in roles.items():  # dict 保序 = 最高 → 最低 → 最新（先放的占好位置）
            if "lo" in _tags and "hi" not in _tags:
                _col, _side = RED, ("down", "up")
            elif "hi" in _tags:
                _col, _side = GREEN, ("up", "down")
            else:
                _col, _side = GOLD_BRIGHT, ("up", "down")
            _names = {"hi": ui("chart.high"), "lo": ui("chart.low"), "last": ui("chart.latest")}
            marks.append((_i, _col, "·".join(_names[_t] for _t in _tags), _side))
        placed: list[tuple[float, float, float, float]] = []
        for mi, mcol, mtag, sides in marks:
            mv = vals[mi]
            cx, cy = _xv(mi), _yv(mv)
            d.ellipse(
                [
                    cx - CHART_DOT_R * SS,
                    cy - CHART_DOT_R * SS,
                    cx + CHART_DOT_R * SS,
                    cy + CHART_DOT_R * SS,
                ],
                fill=mcol,
                outline=PANEL_BG,
                width=SS,
            )
            lab = labs[mi] if mi < len(labs) else ""
            head = f"{mtag} {_fmt_num(mv)}{unit}"
            # 两行小片（数值行 + 时间行）比一行窄近一半 —— 48 小时序列上「最高」与
            # 「最新」常常只隔几个点，一行装不下两个标注。
            variants = [[head, lab] if lab else [head], [head]]
            # 先按偏好面（最高朝上、最低朝下、最新朝上）放；放不下或撞上已放的标注就
            # 翻面，再不行丢掉时间行 —— 宁可少一行时间，也不把字压出画区或互相盖住。
            rect: Optional[tuple[float, float, float, float]] = None
            chosen: list[str] = []
            for side in sides:
                for lines_ in variants:
                    cand = self._chart_label_rect(d, cx, cy, lines_, label_font, side, plot)
                    if cand is not None and not any(
                        cand[0] < p[2] and cand[2] > p[0] and cand[1] < p[3] and cand[3] > p[1]
                        for p in placed
                    ):
                        rect, chosen = cand, lines_
                        break
                if rect is not None:
                    break
            if rect is not None:
                self._draw_chart_label(img, d, rect, chosen, label_font)
                placed.append(rect)

    # 语法文档类卡片（指令一览等 _plain_body）的配色：
    # 指令列亮色 + 说明列次色，合并词条「A / B / C」逐个异色（2026-09-14 维护者要求
    # 「介绍和指令别混在一起」「本质三个指令的用三个颜色」）。
    _HELP_CMD_COLORS = (GOLD_BRIGHT, CYAN, VIOLET, GREEN)

    def _draw_aligned_cells(
        self,
        d,
        cells,
        offsets,
        x,
        y,
        font,
        right,
        *,
        header=False,
        plain=False,
        dim=False,
        help_fragments=None,
    ):
        """旧字符串表的列坐标和绘制范围。"""
        for i, (offset, cell) in enumerate(zip(offsets, cells, strict=False)):
            left = x + offset
            edge = x + offsets[i + 1] - 4 * SS if i + 1 < len(offsets) else right
            if header and "⟦" not in cell:
                d.text((left, y), cell, font=font, fill=INK_FAINT)
            elif plain:
                self._draw_plain_cell(d, i, cell, left, y, font, help_fragments)
            else:
                color = INK_FAINT if header else INK_DIM if dim and i else INK
                self._draw_tokens(d, cell, left, y, font, color, right if header else edge)

    def _measure_table(
        self,
        roles,
        payload,
        members,
        measure,
        body_font,
        head_font,
        timer_font,
        *,
        legacy_part_spacing=False,
    ):
        """计算正文列、胶囊和独立计时槽的自然宽度，单位为设计像素。"""
        widths = [0.0] * (len(roles) - (roles[-1] == "timer"))
        timer_width = 0.0
        if roles == _FISSURE_COLS:
            members = timer_column(members)
        for _, cells, timer, header in members:
            font = head_font if header and not legacy_part_spacing else body_font
            for i, cell in enumerate(cells):
                if not header and roles[i] == "chip":
                    width = self._table_chip_width(measure, font, cell)
                else:
                    width = _inline_width(measure, font, cell) / SS
                widths[i] = max(widths[i], width if legacy_part_spacing else math.ceil(width) + 3)
            if timer:
                timer_width = max(
                    timer_width, math.ceil(_tlen(measure, timer_font, timer) / SS) + 24
                )
        return {
            "roles": roles,
            "payload": payload,
            "members": members,
            "widths": widths,
            "timer": timer_width,
            "natural": sum(widths) + 24 * (len(widths) - 1) + timer_width,
            "cell_padding": 3 if legacy_part_spacing else 0,
        }

    def _table_chip_width(self, measure, font, text, *, mark_chips=True):
        width = _inline_width(measure, font, text) / SS
        for match in _find_card_tokens(text):
            token = match.group()
            if mark_chips and token in _mark_chip_colors():
                gap, pad = _MARK_CHIP_METRICS
                width += (
                    _tlen(measure, self._mark_chip_font(font), token) - _tlen(measure, font, token)
                ) / SS + 2 * (gap + pad)
            elif _token_style(token)[1]:
                gap, pad = _BRACKET_CHIP_METRICS
                width += 2 * (gap + pad)
        return width

    def _plan_card_tables(self, specs, budget, body_font, head_font, *, spare_rows=None):
        planned = {}
        for spec in specs:
            widths, roles = spec["widths"], spec["roles"]
            available = budget - spec["timer"]
            gap = 24 if spec["natural"] <= budget else 14
            minimum = [
                min(width, 124) if role in _TABLE_FLEX_ROLES else width
                for width, role in zip(widths, roles, strict=False)
            ]
            groups = [[]]
            used = 0.0
            for i, width in enumerate(minimum):
                if groups[-1] and used + gap + width > available:
                    groups.append([])
                    used = 0.0
                used += (gap if groups[-1] else 0) + width
                groups[-1].append(i)
            # 极宽的表分组绘制，每组保留自己的表头、原值和计时槽。
            if len(groups) > 1 and spec["payload"]:
                name_width = minimum[0] + gap
                regrouped = [[0]]
                used = minimum[0]
                for i in range(1, len(widths)):
                    if len(regrouped[-1]) > 1 and used + gap + minimum[i] > available:
                        regrouped.append([0])
                        used = name_width - gap
                    regrouped[-1].append(i)
                    used += gap + minimum[i]
                groups = regrouped
            for group_index, indices in enumerate(groups):
                members = spec["members"]
                if group_index and spare_rows is not None:
                    if spare_rows < 2:
                        break
                    members = members[:spare_rows]
                    spare_rows -= len(members)
                natural = sum(widths[i] for i in indices)
                floor = sum(minimum[i] for i in indices)
                room = available - gap * (len(indices) - 1)
                fraction = min(1, max(0, (room - floor) / max(1, natural - floor)))
                scale = min(1, room / max(1, floor)) if len(indices) > 1 else 1
                offset, columns = 0.0, []
                # Only distribute spare width. A tight table keeps the original wrapping budget.
                surplus = max(0.0, room - natural)
                weights = [0.0] * len(indices)
                if (
                    not group_index
                    and len(groups) == 1
                    and len(indices) > 2
                    and not spec["payload"]
                ):
                    if "reward" in roles and "ducats" in roles:
                        weights = [
                            2.6 if roles[i] == "reward" else 0.28 if roles[i] == "chip" else 1.0
                            for i in indices
                        ]
                    elif "name" in roles and roles[0] == "value" and "value" in roles[1:]:
                        weights = [2.1 if roles[i] == "name" else 1.0 for i in indices]
                    elif roles == _FISSURE_COLS:
                        weights = [0.35, 0.8, 1.2, 1.35, 0.5]
                total_weight = sum(weights) or 1.0
                for i, weight in zip(indices, weights, strict=True):
                    width = minimum[i] * scale + (widths[i] - minimum[i]) * fraction
                    width += surplus * weight / total_weight
                    cell_width = min(width + spec["cell_padding"], available)
                    columns.append((offset, cell_width, roles[i]))
                    offset += width + gap
                primary = _ranges_band_col(spec["payload"]["primary"]) if spec["payload"] else None
                spans = spec["payload"]["spans"] if spec["payload"] else []
                for index, cells, timer, header in members:
                    selected = [cells[i] for i in indices]
                    decorated = []
                    for cell, (_, _, role) in zip(selected, columns, strict=True):
                        if role == "mission_faction" and not header:
                            mission, suffix = _MISSION_FACTION_RE.fullmatch(cell).groups()
                            cell = f"⟦y⟧{mission}⟦/y⟧⟦n⟧{suffix or ''}⟦/n⟧"
                        decorated.append(cell)
                    font = head_font if header else body_font
                    wrapped = []
                    for i, cell, (_, width, role) in zip(indices, decorated, columns, strict=True):
                        # 单列已用尽整行。多列数值对照表保留同排省略样式。
                        compressed = len(indices) == 1 and widths[i] > width
                        if compressed and role == "chip" and not header:
                            parts = self._wrap(
                                cell,
                                font,
                                width - 2,
                                chip_width=lambda s: self._table_chip_width(
                                    _measure_draw(), font, s
                                ),
                            )
                        elif header or role in _TABLE_FLEX_ROLES or compressed:
                            parts = self._wrap_cached(cell, font, width - 2, strict=True)
                        else:
                            parts = [cell]
                        wrapped.append(parts)
                    row = {
                        "text": "　".join(selected) if header else "· " + "　".join(selected),
                        "cells": selected,
                        "icon": False,
                        "timer": timer if group_index == 0 and not header else "",
                        "table_timer_label": timer if group_index == 0 and header else "",
                        "level": "",
                        "kind": "normal",
                        "indent": 0,
                        "thead": header,
                        "table_columns": columns,
                        "right_align": {
                            k
                            for k, (_, _, role) in enumerate(columns)
                            if any(weights)
                            and k
                            and role in {"value", "ducats"}
                            and ("reward" in roles or k == len(columns) - 1)
                            and roles != _FISSURE_COLS
                        },
                        "faction_column": roles == _FISSURE_COLS,
                        "table_lines": wrapped,
                        "_extra_h": (max(map(len, wrapped)) - 1) * RH_CONT,
                    }
                    if header and spans and primary in indices:
                        start, width, _ = columns[indices.index(primary)]
                        row["table_band"] = (start, width, spans[primary - 1])
                    target = index if group_index == 0 else spec["members"][-1][0]
                    planned.setdefault(target, []).append(row)
        return planned

    def _draw_card_table_row(self, d, row, x, y, font):
        header = row["thead"]
        for column, ((offset, width, role), parts) in enumerate(
            zip(row["table_columns"], row["table_lines"], strict=True)
        ):
            left = x + offset * SS
            edge = left + width * SS
            for line, text in enumerate(parts):
                if not text:
                    continue
                top = y + line * RH_CONT * SS
                measured = (
                    self._table_chip_width(d, font, text) * SS
                    if role == "chip" and not header
                    else _inline_width(d, font, text)
                )
                left = x + offset * SS
                if column in row.get("right_align", ()):
                    left = max(left, edge - measured - 2 * SS)
                if role == "faction" and row.get("faction_column") and not header:
                    # Give faction names the same visual anchor without a new faction colour.
                    middle = (
                        top + (sum(d.textbbox((0, 0), "国Ag", font=font, anchor="la")[1::2])) / 2
                    )
                    marker = left - 10 * SS
                    d.line(
                        [(marker, middle - 8 * SS), (marker, middle + 8 * SS)],
                        fill=_mix(GOLD_DIM, INK_DIM, 0.55),
                        width=2 * SS,
                    )
                if measured > (width - 1) * SS:
                    plain = _POL_MARK_RE.sub("", _SEG_MARK_RE.sub("", text))
                    fitted = _fit_title(d, font, plain, (width - 2) * SS)
                    color = INK_FAINT if header else INK
                    if mark := re.match(r"⟦([a-z])⟧", text):
                        color = _span_color(mark[1])
                    if fitted:
                        d.text((left, top), fitted, font=font, fill=color)
                    continue
                if row["thead"] or role in {"reward", "name", "ducats", "value"}:
                    color = INK_FAINT if header else INK
                    if _SEG_MARK_RE.search(text):
                        self._draw_tokens(d, text, left, top, font, color, edge)
                    elif role == "value" and not header:
                        self._draw_tokens(d, text, left, top, font, color, edge)
                    else:
                        d.text((left, top), text, font=font, fill=color)
                elif role == "chip":
                    self._draw_tokens(d, text, left, top, font, INK, edge, mark_chips=True)
                elif role in {"prose", "mission_faction"}:
                    self._draw_tokens(d, text, left, top, font, INK, edge)
                elif role == "rating":
                    grade, _, median = text.partition(" ")
                    label = grade.strip("[]").rstrip("*＊")
                    color = _token_style(label)[3] or INK
                    d.text((left, top), grade, font=font, fill=color)
                    if median:
                        d.text(
                            (left + _tlen(d, font, grade + " "), top),
                            median,
                            font=font,
                            fill=INK,
                        )
                else:
                    color = {
                        "mission": MISSION_TYPE_COLOR,
                        "faction": _mix(FACTION_COLOR, INK, 0.48)
                        if row.get("faction_column")
                        else FACTION_COLOR,
                    }.get(role, INK)
                    d.text((left, top), text, font=font, fill=color)

    def _draw_tokens(
        self, d, text: str, x: float, y: float, font, base_color, max_w: float, *, mark_chips=False
    ):
        """按语义 token 上色绘制（行内高亮）+ 行内极性图标。

        文本含 ``⟦pol:<key>⟧`` 标记时，就地画小图标再继续画后面的文本；
        无标记时与原实现完全一致（零行为变化）。返回绘制结束的 x。
        """
        color = None
        for span in _SEG_MARK_RE.split(text):
            if not span:
                continue
            if mark := re.fullmatch(r"⟦(/?)([a-z])⟧", span):
                color = None if mark[1] else _span_color(mark[2])
            elif color is not None:
                d.text((x, y), span, font=font, fill=color)
                x += _tlen(d, font, span)
            else:
                for i, part in enumerate(_POL_MARK_RE.split(span) if "⟦pol:" in span else (span,)):
                    if i % 2:
                        x += self._draw_polarity_icon(d, part, x, y, font)
                    elif part:
                        x = self._draw_tokens_text(
                            d, part, x, y, font, base_color, max_w, mark_chips=mark_chips
                        )
        return x

    # 缓存缩放后的透明度；图标颜色每次从当前主题取。
    _ICON_SCALED: dict = {}

    def _draw_tokens_text(
        self, d, text: str, x: float, y: float, font, base_color, max_w: float, *, mark_chips=False
    ):
        """按语义 token 上色绘制（行内高亮）。超过 3 个方括号 token 的行降级为
        纯色词条（避免芯片墙溢出）；芯片超出右缘时同样回退纯文本。"""
        plain_body = getattr(self, "_plain_body", False)
        brackets = len(re.findall(r"\[[^\]]*\]", text))
        chip_ok = brackets <= 3
        pos = 0
        panel_elements = getattr(self, "_panel_elements", False)
        cycle = getattr(self, "_cycle_tokens", False)
        marks = _mark_chip_colors() if mark_chips and not plain_body else {}
        for m in _find_card_tokens(text, panel_elements=panel_elements):
            if m.start() > pos:
                seg = text[pos : m.start()]
                d.text((x, y), seg, font=font, fill=base_color)
                x += _tlen(d, font, seg)
            tok = m.group(0)
            # 上色判定走模块级记忆化（_token_style，与旧版逐条试规则等价）：
            # has_inner / chip_capable / chip_color / special_color
            has_inner, chip_capable, chip_color, special = _token_style(tok)
            if tok == "Cold" and (panel_elements or _COLD_BONUS_RE.match(text, m.end())):
                special = ELEMENT_COLOR
            elif (
                tok in {"Day", "Night", "Warm", "Cold", "Fass", "Vome", "法斯", "沃姆"}
                and not cycle
                and tok != text.strip()
                and not any(
                    zone in text
                    for zone in ("Orb Vallis", "Plains of Eidolon", "Cambion Drift", "Earth")
                )
            ):
                special = None
            elif getattr(self, "_in_note", False) and tok in _STEEL_LABELS:
                special = None
            elif (tok in {"Archon", "执刑官"} or tok in _TC_ARCHON_WORDS) and tok != text.strip():
                special = None
            elif _CREDIT_TOKEN.fullmatch(tok) and not getattr(self, "_baro_mode", False):
                special = None
            elif special == MISSION_TYPE_COLOR and getattr(self, "_conclave_mode", False):
                special = None
            elif tok == "Corrupted" and re.match(r"\s+Holokeys\b", text[m.end() :]):
                special = None
            elif cycle and tok == "渡域" and tok == text.strip():
                special = None
            if tok.startswith(("▲", "▼")) and not plain_body:
                if getattr(self, "_analysis_mode", False) and (
                    value := _ARROW_VALUE_RE.search(tok)
                ):
                    name = tok[: value.start(1)]
                    d.text((x, y), name, font=font, fill=special)
                    x += _tlen(d, font, name)
                    d.text((x, y), value[1], font=font, fill=INK)
                    x += _tlen(d, font, value[1])
                    pos = m.end()
                    continue
                if getattr(self, "_trend_mode", False) and _PCT_RE.fullmatch(tok[1:]):
                    base_color = INK_DIM
            color, chip = base_color, False
            if has_inner:
                if not plain_body and chip_ok and chip_capable:
                    # 只有真正的遗物等级 / 物品大类才做词条芯片，
                    # 语法文档里的 [...] 保持朴素
                    color, chip = chip_color, True
            elif not plain_body:
                # 语义配色优先（任务类型 / 元素 / 派系 / 加成%）——
                # 用集合直查，不走正则表，避免和评级、平台等 token 抢匹配。
                # 赏金卡例外：Grineer/Corpus 保持正文色（见 _BOUNTY_PLAIN_FACTION）。
                if special is not None and not (
                    getattr(self, "_bounty_mode", False) and tok in _BOUNTY_PLAIN_FACTION
                ):
                    color = special
            wch = _tlen(d, font, tok)  # ★ 记忆化：高频 token（生存/剩余…）只测一次
            if not has_inner and tok in marks:
                # 小号标记芯片（钢铁 / 九重天）：比正文小一号、描边 + 淡底，不再整词大红字
                mcol = marks[tok]
                mf = self._mark_chip_font(font)
                mw = _tlen(d, mf, tok)
                gap, pad = (v * SS for v in _MARK_CHIP_METRICS)
                mh = int(getattr(mf, "size", 40) * 1.5)
                if pos > 0:
                    x += gap
                tail_w = self._table_chip_width(d, font, text[m.end() :]) * SS
                if x + mw + pad * 2 + gap + tail_w <= max_w:
                    ref = d.textbbox((0, 0), "国Ag", font=font, anchor="la")
                    cy = y + (ref[1] + ref[3]) / 2
                    cb = (int(x), int(cy - mh / 2), int(x + mw + pad * 2), int(cy + mh / 2))
                    _chamfer(d, cb, 5 * SS, fill=_tint(mcol, 56), outline=mcol)
                    mb = d.textbbox((0, 0), tok, font=mf, anchor="la")
                    d.text(
                        (x + pad, cy - (mb[1] + mb[3]) / 2),
                        tok,
                        font=mf,
                        fill=mcol,
                    )
                    x = cb[2] + gap
                    pos = m.end()
                    continue
                x -= gap if pos > 0 else 0
            if chip:
                gap, pad = (v * SS for v in _BRACKET_CHIP_METRICS)
                bh = 40 * SS
                if pos > 0:
                    x += gap
                tail_w = self._table_chip_width(d, font, text[m.end() :], mark_chips=False) * SS
                if x + wch + pad + gap + tail_w > max_w:
                    chip = False
                    x -= gap if pos > 0 else 0
            if chip:
                # 芯片竖向对齐到正文行的视觉中心（旧版固定偏上 3px，纪元芯片比文字略高）
                ref = d.textbbox((0, 0), "国Ag", font=font, anchor="la")
                cy = y + (ref[1] + ref[3]) / 2
                cb = (int(x - pad), int(cy - bh / 2), int(x + wch + pad), int(cy + bh / 2))
                _chamfer(d, cb, 8 * SS, fill=_tint(color, 72), outline=color)
                d.text((x, y), tok, font=font, fill=color)
                x = cb[2] + gap
            else:
                d.text((x, y), tok, font=font, fill=color)
                x += wch
            pos = m.end()
        if pos < len(text):
            tail = text[pos:]
            d.text((x, y), tail, font=font, fill=base_color)
            x += _tlen(d, font, tail)
        return x

    def _mark_chip_font(self, font):
        owner = getattr(font, "_wf_fonts", lambda: None)() or self.fonts
        return owner.get("bold", max(14, int(getattr(font, "size", 60) / SS * 0.66)))


# ===========================================================================
# 主题（运维面板「外观」，2026-10-16 维护者要求：可调颜色 / 背景图 / 角标，附实时预览）
# ===========================================================================
# 设计：
#   · 默认主题 = 上面的常量原值；**不覆盖任何项时像素级不变**（tests/test_render_* 的对拍依赖这一点）。
#   · 颜色常量大多在绘制时按全局名读取，直接改模块全局即可；但 TIER_COLOR / TITLE_THEME / _TOKEN_RULES
#     等表在 import 时就把颜色值抄进去了 ⇒ 首次换肤时给这些表拍快照，每次 apply_theme 从快照
#     按「原值 → 新值」重建（只换 _CONTAINER_CONSTS 里那些色，警示竖条与琥珀同值，不能混在一起换）。
#   · 派生色（GOLD_DIM / PANEL_ALT / INK_FAINT …）只在其来源色被改时才按比例重算，系数按默认值反推。
#   · 主题是**模块级**状态：主渲染器与面板预览共用 —— 预览要在 main 的渲染锁里「套用→渲染→还原」。
THEME_SLOTS: list[tuple[str, str, str, str, str]] = [
    # (键, 名称, 影响的部分, 常量名, 分组)
    ("bg", "背景", "整张卡的底色（竖向渐变，底部自动压暗一档）", "BG_TOP", "base"),
    (
        "accent",
        "强调色",
        "外框描边、表头分隔线、KV 标签、未单独配色的栏目色条 / 页码 / 序号底；水印与注释竖条按它自动推算",
        "GOLD",
        "base",
    ),
    (
        "highlight",
        "高亮色",
        "四角金饰、分区标题文字、序号数字、★ / 满级 / 杜卡德 100 档",
        "GOLD_BRIGHT",
        "base",
    ),
    ("ink", "正文", "标题与正文文字", "INK", "base"),
    (
        "ink_dim",
        "次要文字",
        "副行、派系、多列的非首列、页脚；注释文字与分隔细线按它自动推算",
        "INK_DIM",
        "base",
    ),
    ("panel", "面板", "正文面板底色；斑马纹、注释面板、档位框按它自动推算", "PANEL_BG", "base"),
    ("line", "描边线", "面板描边、分区标题后的延伸线", "PANEL_LINE", "base"),
    ("warn", "警示", "含 ⚠ 的警示面板左侧竖条（面板底色自动推算）", "WARN_BAR", "base"),
    ("cyan", "青", "任务类型、裂隙 / 仲裁栏目、寒冷", "CYAN", "adv"),
    ("violet", "紫", "赏金挑战、MOD、夜晚、安魂", "VIOLET", "adv"),
    ("red", "红", "后纪、钢铁、S 级、下跌 ▼、警报 / 赤毒栏目", "RED", "adv"),
    ("green", "绿", "上涨 ▲、在线、A 级、已抵达", "GREEN", "adv"),
    (
        "amber",
        "琥珀",
        "倒计时、白天、平原 / 赏金 / 突击 / 入侵栏目、「剩 / 已结束」",
        "AMBER",
        "adv",
    ),
    ("blue", "蓝", "染色段、点位、新闻栏目", "BLUE", "adv"),
    ("magenta", "品红", "电波 / 对话栏目、外观 / 精英标签", "MAGENTA", "adv"),
    ("teal", "青绿", "伤害元素类型、先锋纪元、特惠栏目", "TEAL", "adv"),
    ("steel", "钢蓝", "前纪、罕见 / 常驻标签、页码", "STEEL", "adv"),
    ("blueprint", "橙金", "蓝图 ▣", "BLUEPRINT", "adv"),
    (
        "rarity_gold",
        "金",
        "杜卡德 100 档部件、换肤后的古纪 / 全能芯片（与高亮色互相独立）",
        "RARITY_GOLD",
        "adv",
    ),
    ("rarity_silver", "银", "杜卡德 45 / 65 档部件", "RARITY_SILVER", "adv"),
    ("rarity_bronze", "铜", "杜卡德 15 / 25 档部件", "RARITY_BRONZE", "adv"),
]
_DERIVED = (
    "BG_BOT",
    "GOLD_DIM",
    "NOTE_BAR",
    "TIER_FRAME_LINE",
    "BONUS_COLOR",
    "INK_FAINT",
    "HAIR",
    "PANEL_ALT",
    "NOTE_BG",
    "TIER_FRAME_FILL",
    "WARN_BG",
    "MISSION_TYPE_COLOR",
    "CHALLENGE_COLOR",
    "ELEMENT_COLOR",
)
# 会被抄进表里的颜色（重建表时按「原值 → 新值」替换）；值两两不同，替换不会串
_CONTAINER_CONSTS = (
    "GOLD",
    "GOLD_BRIGHT",
    "AMBER",
    "CYAN",
    "VIOLET",
    "RED",
    "GREEN",
    "BLUE",
    "MAGENTA",
    "TEAL",
    "STEEL",
    "BLUEPRINT",
    "INK",
    "INK_DIM",
    "INK_FAINT",
    "FACTION_COLOR",
    "TIME_DIM",
    "RARITY_GOLD",
    "RARITY_SILVER",
    "RARITY_BRONZE",
)
# 旧固定色也要跟随对应槽位；槽位未改时保留原像素，默认主题不换色。
_THEME_COLOR_ALIASES = {
    (232, 154, 138): "RED",  # 后纪
    (224, 130, 74): "AMBER",  # 突击 / 入侵栏目
    (232, 150, 96): "AMBER",  # 白天 / 法斯
    (168, 148, 112): "GOLD",  # 信用点
    (140, 190, 240): "BLUE",  # 天/小时短时长
    (150, 200, 150): "GREEN",  # B 级
}
_CONTAINERS = (
    "TIER_COLOR",
    "GROUP_CHIP_COLOR",
    "_SPAN_COLORS",
    "TITLE_THEME",
    "_TOKEN_RULES",
    "_TOKEN_RULES_TC",
    "_MARK_CHIPS",
    "_MARK_CHIPS_TC",
)
_THEME_DEFAULTS: dict[str, tuple[int, int, int]] = {
    n: globals()[n]
    for n in {c for *_, c, _g in THEME_SLOTS} | set(_DERIVED) | set(_CONTAINER_CONSTS)
}
_THEME_SNAPSHOT: dict = {}
_THEME: dict = {
    "bg_image": None,
    "bg_dim": 0.55,
    "panel_alpha": 1.0,
    "logo": None,
    "colors": {},
    "bg_fit": "cover",
    "bg_pos": "c",
    "bg_scale": 60,
}
# 背景图显示方式：铺满裁切（默认）/ 适应宽度（顶部对齐，不够长纵向重复）/ 完整显示（留边）/
# 平铺 / 自定义（按卡片宽度的百分比缩放，放在所选位置）
BG_FITS = ("cover", "width", "contain", "tile", "custom")


def theme_defaults() -> dict[str, str]:
    """各槽位默认色（#rrggbb）。"""
    return {k: "#%02x%02x%02x" % _THEME_DEFAULTS[c] for k, _l, _w, c, _g in THEME_SLOTS}


def parse_hex_color(v) -> Optional[tuple[int, int, int]]:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(v or "").strip())
    if not m:
        return None
    h = m.group(1)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def apply_theme(
    colors: Optional[dict] = None,
    bg_image=None,
    bg_dim: float = 0.55,
    panel_alpha: float = 1.0,
    logo=None,
    bg_fit: str = "cover",
    bg_pos: str = "c",
    bg_scale: float = 60,
) -> None:
    """套用主题（colors：槽位键 → RGB 或 #hex；不给的用默认）。幂等，可反复调用 / 还原。

    bg_image / logo：PIL Image 或 None；bg_dim：背景图上压一层底色的不透明度（越大越暗、文字越清楚）；
    panel_alpha：有背景图时面板的不透明度（1 = 不透明，背景只在边框与留白处露出）。
    """
    g = globals()
    if not _THEME_SNAPSHOT:
        _THEME_SNAPSHOT.update({n: g[n] for n in _CONTAINERS})
        _THEME_SNAPSHOT["_HELP_CMD_COLORS"] = ImageRenderer._HELP_CMD_COLORS
    vals = dict(_THEME_DEFAULTS)
    changed: set[str] = set()
    for key, _l, _w, const, _g in THEME_SLOTS:
        raw = (colors or {}).get(key)
        rgb = raw if isinstance(raw, tuple) else parse_hex_color(raw)
        if rgb is not None and tuple(rgb) != _THEME_DEFAULTS[const]:
            vals[const] = tuple(rgb)
            changed.add(key)
    v = vals
    # 浅底主题（背景亮度过半）：底部只轻压一档，注释/警示面板贴着面板色推算，
    # 不能沿用暗色主题「往更深的底色混」的口径，否则下半张卡与警示面板发灰发脏。
    light = "bg" in changed and sum(v["BG_TOP"]) / 3 > 140
    if "bg" in changed:
        v["BG_BOT"] = _mix(v["BG_TOP"], (0, 0, 0), 0.07 if light else 0.24)
    if changed & {"accent", "bg", "panel"}:
        v["GOLD_DIM"] = _mix(v["GOLD"], v["BG_BOT"], 0.46)
        v["NOTE_BAR"] = _mix(v["GOLD"], v["PANEL_BG"], 0.62)
        v["TIER_FRAME_LINE"] = _mix(v["GOLD"], v["PANEL_BG"], 0.72)
    # 金档部件不跟随高亮色：面板只保存与默认不同的值，「跟随」会让面板显示的金色与出图不一致，
    # 也没法把金档固定回默认金。浅色等需要深金的主题在预设里显式给 rarity_gold。
    if "highlight" in changed:
        v["BONUS_COLOR"] = v["GOLD_BRIGHT"]
    if changed & {"ink_dim", "panel"}:
        v["INK_FAINT"] = _mix(v["INK_DIM"], v["PANEL_BG"], 0.12 if light else 0.24)
        v["HAIR"] = _mix(v["PANEL_BG"], v["INK_DIM"], 0.14)
    if changed & {"panel", "ink", "bg"}:
        v["PANEL_ALT"] = _mix(v["PANEL_BG"], v["INK"], 0.025)
        v["NOTE_BG"] = (
            _mix(v["PANEL_BG"], v["BG_TOP"], 0.6)
            if light
            else _mix(v["PANEL_BG"], v["BG_BOT"], 0.4)
        )
        v["TIER_FRAME_FILL"] = _mix(v["PANEL_BG"], v["INK"], 0.018)
    if changed & {"warn", "bg", "panel"}:
        v["WARN_BG"] = (
            _mix(v["WARN_BAR"], v["PANEL_BG"], 0.88)
            if light
            else _mix(v["WARN_BAR"], v["BG_BOT"], 0.87)
        )
    v["MISSION_TYPE_COLOR"], v["CHALLENGE_COLOR"], v["ELEMENT_COLOR"] = (
        v["CYAN"],
        v["VIOLET"],
        v["TEAL"],
    )
    if "accent" in changed:
        v["TIME_DIM"] = v["GOLD"]
    if "ink_dim" in changed:
        v["FACTION_COLOR"] = v["INK_DIM"]
    for name, rgb in v.items():
        g[name] = rgb
    cmap = {_THEME_DEFAULTS[c]: v[c] for c in _CONTAINER_CONSTS if v[c] != _THEME_DEFAULTS[c]}
    cmap.update(
        {old: v[c] for old, c in _THEME_COLOR_ALIASES.items() if v[c] != _THEME_DEFAULTS[c]}
    )
    for name in _CONTAINERS:
        g[name] = _sub_colors(_THEME_SNAPSHOT[name], cmap)
    # 古纪 / 全能芯片默认借强调色 / 高亮色；换肤后这两槽常被改成主题色（赤毒的红、虚空的青），
    # 会和后纪 / 前纪撞色 ⇒ 改用金档色，保持「金色系纪元」可辨。
    if changed & {"accent", "highlight", "rarity_gold"}:
        for k in ("古纪", "Lith", "万灵", "Omnia", "全能"):
            g["TIER_COLOR"][k] = v["RARITY_GOLD"]
    ImageRenderer._HELP_CMD_COLORS = _sub_colors(_THEME_SNAPSHOT["_HELP_CMD_COLORS"], cmap)
    g["_BG_COL"] = None
    _TOKEN_STYLE.clear()
    _THEME.update(
        bg_image=bg_image,
        bg_dim=max(0.0, min(0.95, float(bg_dim))),
        panel_alpha=max(0.3, min(1.0, float(panel_alpha))),
        logo=logo,
        colors={k: "#%02x%02x%02x" % v[c] for k, _l, _w, c, _g in THEME_SLOTS if k in changed},
        bg_fit=bg_fit if bg_fit in BG_FITS else "cover",
        bg_pos=bg_pos if bg_pos in BG_POSITIONS else "c",
        bg_scale=_clamp_scale(bg_scale),
    )


def theme_state() -> dict:
    """当前生效的主题（预览后还原用）。"""
    return {
        "colors": dict(_THEME["colors"]),
        "bg_image": _THEME["bg_image"],
        "bg_dim": _THEME["bg_dim"],
        "panel_alpha": _THEME["panel_alpha"],
        "logo": _THEME["logo"],
        "bg_fit": _THEME["bg_fit"],
        "bg_pos": _THEME["bg_pos"],
        "bg_scale": _THEME["bg_scale"],
    }


def _with_bg_image(
    canvas: "Image.Image",
    src: "Image.Image",
    dim: float,
    fit: str = "cover",
    pos: str = "c",
    scale: float = 60,
) -> "Image.Image":
    """背景图按显示方式铺到画布上，再压一层底色渐变（dim = 底色的不透明度），保证文字对比度。

    fit：cover = 等比放大铺满，按位置裁切（默认居中）；width = 宽度对齐画布、从顶部开始，
    图不够长时纵向重复（长卡不会把图放得很大）；contain = 整张图完整显示在所选位置、其余露底色；
    tile = 按原尺寸（设计像素）重复铺满；custom = 图宽为画布宽 × scale%，放在所选位置。
    """
    W_, H_ = canvas.size
    sw, sh = src.size
    fx, fy = _anchor(pos)
    if min(W_, H_, sw, sh) <= 0 or W_ * H_ > MAX_CANVAS_PIXELS:
        return canvas
    if fit == "width":
        k = W_ / sw
    elif fit == "contain":
        k = min(W_ / sw, H_ / sh)
    elif fit == "custom":
        k = W_ * _clamp_scale(scale) / 100 / sw
    elif fit == "tile":
        k = SS
    else:
        k = max(W_ / sw, H_ / sh)

    # vw/vh 只参与坐标计算；实际重采样的尺寸最多是一块画布。
    vw, vh = max(1, int(sw * k + 0.5)), max(1, int(sh * k + 0.5))
    w, h = min(W_, vw), min(H_, vh)
    repeat_y = fit in ("width", "tile")
    x, y = (0, 0) if repeat_y else (int((W_ - vw) * fx), int((H_ - vh) * fy))
    sx, sy = max(0, -x), max(0, -y)
    left, top = sx * sw / vw, sy * sh / vh
    right, bottom = (sx + w) * sw / vw, (sy + h) * sh / vh
    # 多取双线性滤波的相邻像素，保证九宫格边沿与先缩放再裁切一致。
    dx, dy = math.ceil(sw / vw), math.ceil(sh / vh)
    x0, y0 = max(0, int(left) - dx), max(0, int(top) - dy)
    x1, y1 = min(sw, math.ceil(right) + dx), min(sh, math.ceil(bottom) + dy)
    # 同时覆盖裁剪、转色和 Pillow 横纵分步重采样的中间尺寸。
    if max(w, x1 - x0) * max(h, y1 - y0) > MAX_CANVAS_PIXELS:
        return canvas
    with ExitStack() as images:
        visible = src
        if (x0, y0, x1, y1) != (0, 0, sw, sh):
            visible = images.enter_context(closing(src.crop((x0, y0, x1, y1))))
        if visible.mode != "RGB":
            visible = images.enter_context(closing(visible.convert("RGB")))
        tile = visible.resize(
            (w, h), Image.BILINEAR, box=(left - x0, top - y0, right - x0, bottom - y0)
        )
    if tile.size == canvas.size:
        layer = tile
    else:
        layer = canvas.copy()
        xs = range(0, W_, vw) if fit == "tile" else (max(0, x),)
        ys = range(0, H_, vh) if repeat_y else (max(0, y),)
        with closing(tile):
            for ty in ys:
                for tx in xs:
                    layer.paste(tile, (tx, ty))
    if dim <= 0:
        return layer
    with closing(layer):
        return Image.blend(layer, canvas, min(1.0, dim))


def _translucent_fill(img: "Image.Image", rect, color, alpha: float, radius: int) -> None:
    """半透明填充：按形状画遮罩，用纯色带遮罩贴上去（PIL 的 paste+mask 就是 alpha 混合）。"""
    x0, y0, x1, y1 = (int(round(x)) for x in rect)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    m = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(m)
    a = int(255 * max(0.0, min(1.0, alpha)))
    if radius:
        md.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=a)
    else:
        md.rectangle([0, 0, w - 1, h - 1], fill=a)
    img.paste(tuple(color), (x0, y0, x0 + w, y0 + h), m)


def _paste_logo(img: "Image.Image", logo: "Image.Image", right: int, yc: int, height: int) -> None:
    lg = logo.convert("RGBA")
    k = height / max(1, lg.height)
    lg = lg.resize((max(1, int(lg.width * k)), height), Image.LANCZOS)
    img.paste(lg, (right - lg.width, int(yc - height / 2)), lg)
