"""宽度优先测量。表格、成对属性、格位和图片使用相同的字号与边距。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .. import render as R
from .context import GUTTER, OUTER, TEXT_PAD, Card

# 表头、数据行和换行片段共用一组坐标。可独立阅读的列分摊余宽，
# 带计时列的卡片保留右侧的倒计时位置。
_SPREAD_TABLES = {
    "TODAY",
    "PRIME PARTS",
    "MASTERY",
    "CHECKLIST",
    "DROP TABLES",
    "VOID RELICS",
    "PART SOURCES",
    "RIVEN AUCTIONS",
    "RIVEN LISTINGS",
    "LICH LISTINGS",
    "WARFRAME.MARKET",
    "DUCAT DIRECTORY",
    "DAILY DEALS",
    "PRIME VAULT",
    "STEEL PATH",
    "SORTIE",
    "ARCHON HUNT",
    "STORE BUNDLES",
    "SIMARIS TARGETS",
    "RIVEN TRENDS",
}


@dataclass(frozen=True, slots=True)
class Measurements:
    needed: float
    col_max: list[float]
    trait_cells: dict
    trait_widths: dict
    pair_cells: list
    two_cells: list
    kv_label_w: float
    kv_val_w: float
    kv_rows: int
    descent_cells: list
    grid_rows: list
    cleaned: list[tuple[str, str, bool]]
    summary_count: int
    relic_summary: bool
    src: list
    table_blocks: list
    lines: list[str]


@dataclass(frozen=True, slots=True)
class Grid:
    width: int
    grid_need: float
    pair_col: float | None
    descent_col: tuple | None
    help_table: bool
    help_wrap: dict
    trait_columns: dict
    table_rows: dict
    section_x: int
    section_w: float
    left: int
    right: int
    panel_left: int
    panel_right: int


def collect(card: Card, lines: list[str]) -> Measurements:
    """只预处理一次原始行。后续折行沿用同一组去图标/语义标记的宽度。"""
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
        card.slug == "RELIC CRACKING" and lines and lines[0].startswith(R.ui("relic_open.drops"))
    )
    summary_count = 0
    if card.slug == "RIVEN DISPOSITION" and lines and lines[0].startswith("◆ "):
        rule_prefix = R.ui(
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
    src, table_blocks = R._card_table_blocks(
        lines or [""], limited=not card.trait_table, semantic=card.semantic
    )
    table_indices = {i for _, _, members in table_blocks for i, *_ in members}
    cleaned: list[tuple[str, str, bool]] = []
    for _li, raw in enumerate(src):
        clean, had_icon = (
            (raw.strip(), False) if card.guarded_fonts is not None else R._strip_emoji(raw)
        )
        if card.filter_prefix and clean.startswith(card.filter_prefix):
            clean = card.filter_prefix + R._subscription_filter_chips(
                clean[len(card.filter_prefix) :]
            )
        cleaned.append((raw, clean, had_icon))
        if _li in table_indices:
            continue
        # 点位机器行：按「三块总宽」计入卡宽（块内文字最大宽 + 内边距×2，
        # 等宽三块 + 块间距），不走下面的普通行宽口径
        if clean.startswith("⟦tents⟧"):
            _blocks = R._tents_of(clean) or []
            _tw = max(
                (R._tlen(card.measure, card.fonts.body, s) for b in _blocks for s in b), default=0.0
            )
            _nb = max(1, len(_blocks))
            needed = max(
                needed,
                (_nb * (_tw + 2 * R._TENT_PAD_X * R.SS) + (_nb - 1) * R._TENT_GAP * R.SS) / R.SS
                + 10,
            )
            continue
        # 图表机器行：内容是 JSON，按原文测宽会把卡撑爆 —— 只保证图表有最小可用宽度，
        # 实际绘图铺满正文区（其余正文行照常决定卡宽）。
        if clean.startswith("§CHART"):
            needed = max(needed, R.CHART_MIN_W)
            continue
        aligned = card.aligned_rows.get(_li)
        if "　" in clean or aligned or (card.semantic and _li in card.semantic.grids):
            _cells = (
                list(card.semantic.grids[_li])
                if card.semantic and _li in card.semantic.grids
                else list(aligned[0])
                if aligned
                else R._split_cells(clean)
            )
            if (
                _cells
                and len(_cells) >= 3
                and clean.lstrip().startswith("·")
                and not card.renderer._plain_body
                and not card.renderer._table_mode
            ):
                # 非表格卡的「· 列表项」多格行：块内自动列对齐（见 auto_cols）要的是
                # **整张网格**的宽度，不是单行宽度；这里先按去掉计时后的格子累计列宽，
                # 稍后并入卡宽 / 折行预算，避免带标记的长行被误折成孤字。
                _gt = R._TIMER_RE.search(clean) or R._TIMER_ALT_RE.search(clean)
                _gw = 0.0
                if _gt:
                    _gw = R._tlen(card.measure, card.fonts.timer, _gt.group(0).strip()) / R.SS + 40
                    _gc = R._split_cells((clean[: _gt.start()] + clean[_gt.end() :]).rstrip(" ·"))
                else:
                    _gc = _cells
                grid_rows.append((_gc or _cells, _gw))
            if _cells:
                if len(_cells) == 2 and R._PAIR_RE.match(_cells[1]):
                    pair_cells.append(_cells)
                if len(_cells) == 3 and R._DESC_HEAD_RE.match(_cells[0]):
                    descent_cells.append(_cells)
                if card.renderer._table_mode and card.renderer._plain_body and len(_cells) == 2:
                    two_cells.append((_li, _cells[0], _cells[1]))
                if (
                    not card.renderer._table_mode
                    and not card.renderer._plain_body
                    and len(_cells) == 2
                    and clean.lstrip().startswith("·")
                ):
                    kv_rows += 1
                    if len(_cells[0]) <= 8:
                        kv_label_w = max(
                            kv_label_w,
                            R._tlen(
                                card.measure, card.fonts.body, R._SEG_MARK_RE.sub("", _cells[0])
                            )
                            / R.SS,
                        )
                        kv_val_w = max(
                            kv_val_w,
                            R._tlen(
                                card.measure, card.fonts.body, R._SEG_MARK_RE.sub("", _cells[1])
                            )
                            / R.SS,
                        )
        # PIL 的 textlength 拒绝测多行串；而 handler 拼出来的行可能自带 \n
        # （例如 wiki 的「标题\n链接」）。这里取最长的一行作为该行的宽度需求。
        # ★ 注脚（※）行画的是 note_font（25px），量宽度也必须用它：
        #   按 body_font（30px）量会虚高 20%，把卡宽硬生生撑大 ——
        #   部件反查卡实测行内容只到 810px、卡宽却被注脚撑到 1416px，
        #   右半边空着（与折行字号那处是同一个 bug 的两半）。
        _lf = (
            card.fonts.note
            if clean.startswith("※")
            else card.fonts.section
            if clean.startswith("◆")
            else card.fonts.body
        )
        # 极性图标标记：按图标宽度计入、字符串本身剥离（同 _wrap 口径）
        w_line = (
            max((R._inline_width(card.measure, _lf, s) for s in clean.splitlines()), default=0)
            / R.SS
        )
        if "[" in clean and "]" in clean:
            w_line += 52
        if raw.startswith("　") and not clean.lstrip().startswith(("·", "▸", "◆", "※")):
            w_line += R._INDENT_PX + 30  # 从属行缩进一级（见 _classify_rows）
        if (
            not card.events
            and not clean.startswith(("※", "◆"))
            and not (card.semantic and _li in card.semantic.task_lines)
        ):
            mt = (
                R._TIMER_RE.search(clean)
                or R._TIMER_ALT_RE.search(clean)
                or R._AGE_RE.search(clean)
            )
            if mt and card.fonts.timer:
                w_line += R._tlen(card.measure, card.fonts.timer, mt.group(0).strip()) / R.SS + 30
        # ★ 2026-10-24（词条范围四列并排）：**表模式卡的注释不参与卡宽**。
        #   注释绘制时按 x_right 折行 ⇒ 拿它的未折行原文算宽度，等于为一条
        #   永远不会以那个宽度出现的行买宽（实测「词条范围」卡被一条 1118px 的
        #   注释撑到上限 1260，而表格只用到 ~40% 宽度）。
        if card.renderer._table_mode and clean.startswith("※"):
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
            card.renderer._table_mode
            and not card.build_card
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
            cells = R._split_cells(clean)
            if card.trait_table and len(cells) >= 4:
                trait_cells[_li] = cells
                widths = trait_widths.setdefault(len(cells), [0.0] * len(cells))
            else:
                widths = None
            for ci, cell in enumerate(cells):
                width = R._inline_width(card.measure, card.fonts.body, cell) / R.SS
                if ci >= len(col_max):
                    col_max.append(0.0)
                col_max[ci] = max(col_max[ci], width)
                if widths is not None:
                    widths[ci] = max(widths[ci], width + 4)
    return Measurements(
        needed=needed,
        col_max=col_max,
        trait_cells=trait_cells,
        trait_widths=trait_widths,
        pair_cells=pair_cells,
        two_cells=two_cells,
        kv_label_w=kv_label_w,
        kv_val_w=kv_val_w,
        kv_rows=kv_rows,
        descent_cells=descent_cells,
        grid_rows=grid_rows,
        cleaned=cleaned,
        summary_count=summary_count,
        relic_summary=relic_summary,
        src=src,
        table_blocks=table_blocks,
        lines=lines,
    )


def columns(card: Card, stats: Measurements) -> Grid:
    """按最长单元格和计时区预算选定画布与列宽。超过上限时允许普通文本换行。"""
    needed = stats.needed
    col_max = stats.col_max
    # 「· 标签　值」块内列对齐后的宽度也计入卡宽（不超过卡宽上限）：值列起点
    # 被最长标签推后，只按整行原文定宽会让对齐后的行放不下而被迫折行。
    if stats.kv_rows >= 3 and not card.renderer._table_mode and not card.renderer._plain_body:
        needed = max(needed, stats.kv_label_w + 30 + stats.kv_val_w)
    if card.renderer._table_mode and len(col_max) > 1:
        # 列对齐时每列按「该列最大宽度」绘制、列间固定 24px 间隙，
        # 故整表实际宽度 = Σ列宽 + 24×(列数-1)，必须整体参与卡宽计算。
        needed = max(needed, sum(col_max) + 24 * (len(col_max) - 1))
    # 元素/加成两列对齐：列位 = 第 1 格实测最大宽 + 间隙，整行宽按两格之和重算
    pair_col = None
    if len(stats.pair_cells) >= 2:
        pair_col = (
            max(R._tlen(card.measure, card.fonts.body, c[0]) for c in stats.pair_cells) + 30 * R.SS
        )
        _w2 = max(R._tlen(card.measure, card.fonts.body, c[1]) for c in stats.pair_cells)
        needed = max(needed, (pair_col + _w2) / R.SS)

    grid_need = 0.0
    if stats.grid_rows:
        _n = max(len(c) for c, _ in stats.grid_rows)
        _cw = [
            max(
                (
                    R._inline_width(card.measure, card.fonts.body, c[i])
                    for c, _ in stats.grid_rows
                    if len(c) > i
                ),
                default=0,
            )
            / R.SS
            for i in range(_n)
        ]
        grid_need = sum(_cw) + 30 * _n + max(g for _, g in stats.grid_rows)
        if card.english and card.renderer._analysis_mode and _n == 4:
            grid_need += 10
        needed = max(needed, grid_need)

    # 沉沦之地（炼狱塔）的三列：炼狱[N] / 任务类型 / 目标 ——
    # 同样按实测像素拉列，并且**任务类型列统一上类型色**
    # （玩家反馈「任务类型有的标记有的不标记」：之前靠 token 规则，
    #   传承种捕获/压力锅这类模式名不在词表里就没色）。
    descent_col = None
    if len(stats.descent_cells) >= 2:
        c0 = (
            max(R._tlen(card.measure, card.fonts.body, c[0]) for c in stats.descent_cells)
            + 30 * R.SS
        )
        c1 = (
            max(R._tlen(card.measure, card.fonts.body, c[1]) for c in stats.descent_cells)
            + 30 * R.SS
        )
        c2 = max(R._tlen(card.measure, card.fonts.body, c[2]) for c in stats.descent_cells)
        descent_col = (c0, c1)
        needed = max(needed, (c0 + c1 + c2) / R.SS)
    title_min = R._tlen(card.measure, card.fonts.title, card.title) / R.SS + 42 + 26 + 200
    help_table = card.renderer._table_mode and card.renderer._plain_body and len(col_max) == 2
    w_cap = R.CARD_W_MAX
    if card.renderer._table_mode and len(col_max) > 1 and not help_table:
        _tbl_need = sum(col_max) + 24 * (len(col_max) - 1) + TEXT_PAD * 2 + 60
        _tbl_cap = (
            R.CARD_W_BARO_MAX if getattr(card.renderer, "_baro_mode", False) else R.CARD_W_TABLE_MAX
        )
        if 5 in stats.trait_widths:
            _tbl_cap = R.CARD_W_TRAITS_MAX
            _tbl_need = max(
                sum(widths) + 24 * (count - 1) + TEXT_PAD * 2 + 60
                for count, widths in stats.trait_widths.items()
            )
        w_cap = int(
            max(R.CARD_W_MAX, min(_tbl_cap, int(_tbl_need) + 1))
        )  # +1：向上取整，防安全阀差 1px 误关
    elif grid_need:
        # 列表网格（自动列对齐）放不进常规卡宽时，同表格卡一样放宽到 1500，
        # 宁可卡宽也不放弃对齐（对齐是这类行的存在意义）
        _grid_cap = (
            R.CARD_W_FISSURE_MAX
            if getattr(card.renderer, "_fissure_grid_mode", False)
            else R.CARD_W_TABLE_MAX
        )
        # 裂隙卡的网格估算比块内实际对齐所需略小（标记芯片的内边距没计入），留 60px 余量，
        # 否则卡宽正好卡在估算值上、块内对齐差几十像素又被放弃
        _slack = 60 if getattr(card.renderer, "_fissure_grid_mode", False) else 0
        w_cap = int(
            max(R.CARD_W_MAX, min(_grid_cap, int(grid_need + TEXT_PAD * 2 + 56 + _slack) + 1))
        )
    legacy_part_spacing = bool(card.semantic and card.semantic.variant == "relic_piece")
    table_specs = [
        card.renderer._measure_table(
            roles,
            payload,
            members,
            card.measure,
            card.fonts.body,
            card.fonts.thead,
            card.fonts.timer,
            legacy_part_spacing=legacy_part_spacing,
        )
        for roles, payload, members in stats.table_blocks
    ]
    table_width = max((spec["natural"] + 176 for spec in table_specs), default=0)
    if table_width:
        if card.renderer._baro_mode:
            table_cap = R.CARD_W_BARO_MAX
        elif card.renderer._fissure_grid_mode or card.lookup_title.startswith(
            ("虚空裂隙", "Void Fissures")
        ):
            table_cap = R.CARD_W_FISSURE_MAX
        else:
            table_cap = R.CARD_W_TABLE_MAX
        w_cap = max(w_cap, min(table_cap, math.ceil(table_width)))
        needed = max(needed, table_width - TEXT_PAD * 2 - 96)
    W = int(max(R.CARD_W_MIN, min(w_cap, needed + TEXT_PAD * 2 + 96)))
    if grid_need and getattr(card.renderer, "_fissure_grid_mode", False):
        # 裂隙卡：卡宽至少取到网格所需（含余量），保住块内列对齐；小卡不被撑到上限
        W = max(W, min(w_cap, int(grid_need + TEXT_PAD * 2 + 56 + 60) + 1))
    W = int(max(W, min(title_min + 120, w_cap)))
    if card.build_card:
        W = R.CARD_W_MAX
    # 表格模式按整表宽度计算卡宽，避免折行切断颜色标记，超宽仍受 w_cap 限制。
    if card.renderer._table_mode and len(col_max) > 1 and not help_table:
        W = int(max(W, min(w_cap, int(_tbl_need) + 1)))
    if card.atlas and card.semantic and card.semantic.variant == "help":
        W = 1480
    help_wrap: dict[int, list[tuple[str, str]]] = {}
    table_budget = W - (2 * TEXT_PAD + 60)
    if help_table:
        help_wrap, col_max = R._plan_help_columns(
            stats.two_cells,
            lambda t, b, *, strict=False: card.renderer._wrap_cached(
                t, card.fonts.body, b, strict=strict
            ),
            lambda t: R._inline_width(card.measure, card.fonts.body, t) / R.SS,
            table_budget,
        )
    # 安全阀：卡宽有 960/1260 上下限，列对齐即便按上面的公式也可能在
    # 极端数据下仍放不进正文区。此时放弃列对齐、退回逐行折行，
    # 宁可少一点对齐观感，也不能把文字压出面板边框。
    if (
        card.renderer._table_mode
        and not card.trait_table
        and len(col_max) > 1
        and (sum(col_max) + 24 * (len(col_max) - 1)) > table_budget
    ):
        card.renderer._table_mode = False
    trait_columns = {}
    for count, widths in stats.trait_widths.items():
        gap = 24
        scale = min(1.0, (W - 2 * TEXT_PAD - 56 - gap * (count - 1)) / sum(widths))
        offset, columns = 0.0, []
        for width in widths:
            width *= scale
            columns.append((offset, width))
            offset += width + gap
        trait_columns[count] = columns

    table_rows = card.renderer._plan_card_tables(
        table_specs,
        W - 176,
        card.fonts.body,
        card.fonts.thead,
        spare_rows=None if card.trait_table else R.MAX_BODY_LINES - len(stats.src),
        spread=card.slug in _SPREAD_TABLES and not any(spec["timer"] for spec in table_specs),
    )

    # —— 预排版：剥离行尾计时（右对齐成时间列）后折行 ——
    X0 = (OUTER + GUTTER) * R.SS
    X1 = (W - OUTER - GUTTER) * R.SS
    PX0, PX1 = X0 - 16 * R.SS, X1 + 16 * R.SS
    section_x = PX0 + 26 * R.SS
    section_w = (X1 - section_x) / R.SS
    return Grid(
        width=W,
        grid_need=grid_need,
        pair_col=pair_col,
        descent_col=descent_col,
        help_table=help_table,
        help_wrap=help_wrap,
        trait_columns=trait_columns,
        table_rows=table_rows,
        section_x=section_x,
        section_w=section_w,
        left=X0,
        right=X1,
        panel_left=PX0,
        panel_right=PX1,
    )
