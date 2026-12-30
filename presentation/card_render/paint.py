"""逐行出字，统一处理计时与等级列。优先绘制显式表格，再处理普通文本。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .. import render as R
from . import charts
from .context import Card
from .frame import Canvas
from .layout import Body, Layout
from .measure import Grid, Measurements
from .panels import Alignment


@dataclass(frozen=True, slots=True)
class Position:
    block: int
    y: int
    height: int
    center: float
    first: bool


def paint(
    card: Card,
    stats: Measurements,
    grid: Grid,
    body: Body,
    layout: Layout,
    canvas: Canvas,
    align: Alignment,
) -> None:
    d, img = canvas.draw, canvas.image
    last_block = None
    for r_, ry, bh, tot, bi in layout.placements:
        t = r_["text"]
        k = r_["kind"]
        y = canvas.top + ry * R.SS
        h = bh * R.SS
        yc = y + h / 2
        if k == "mod":
            from . import mods

            mods.paint(card, grid, canvas, r_, y)
            continue
        if body.deck and k == "atlas":
            body.deck.draw(img, d, r_, y / R.SS)
            continue
        if body.deck and k == "section":
            body.deck.section(
                d, t, yc, r_.get("cont"), card.fonts.section, grid.section_x, grid.right
            )
            continue
        if body.deck and r_.get("offer"):
            from ..lab_cards import listings

            listings.draw(body.deck, img, d, r_["offer"], yc / R.SS)
            continue
        if k == "section":
            if not r_.get("cont"):
                d.polygon(
                    card.renderer._diamond(grid.panel_left + 8 * R.SS, yc, 8 * R.SS),
                    fill=card.accent,
                )
            xe = card.renderer._draw_tokens(
                d,
                t,
                grid.section_x,
                canvas.baseline(card.fonts.section, yc),
                card.fonts.section,
                R.GOLD_BRIGHT,
                grid.right,
            )
            if r_["section_last"] and xe < grid.right - 40 * R.SS:
                d.line(
                    [(xe + 18 * R.SS, yc), (grid.panel_right, yc)], fill=R.PANEL_LINE, width=R.SS
                )
            continue
        if bi != last_block:
            last_block = bi
            first = True
        else:
            first = False
        if k == "note":
            nf = card.fonts.note
            card.renderer._in_note = True
            try:
                card.renderer._draw_tokens(
                    d,
                    t.lstrip("※").strip(),
                    canvas.text - 8 * R.SS,
                    canvas.baseline(nf, yc),
                    nf,
                    R.INK_DIM if r_.get("warn") else R.INK_FAINT,
                    canvas.edge,
                )
            finally:
                card.renderer._in_note = False
            continue
        if k == "tents":
            card.renderer._draw_tent_blocks(
                d,
                r_.get("tents") or [],
                canvas.text - R._TIER_FRAME_L * R.SS,
                y,
                tot * R.SS,
                (grid.right + 10 * R.SS) - (canvas.text - R._TIER_FRAME_L * R.SS),
                card.fonts.body,
                card.fonts.family.get("bold", 29),
                card.accent,
            )
            continue
        if k == "chart":
            charts.draw_chart(
                img,
                d,
                r_.get("chart") or {},
                canvas.text - 6 * R.SS,
                canvas.edge + 6 * R.SS,
                y,
                tot * R.SS,
                card.accent,
                card.fonts.note,
                card.fonts.family.get("bold", 22),
            )
            continue

        pos = Position(bi, y, h, yc, first)
        if _row(card, stats, grid, canvas, align, r_, pos):
            _trailing(card, body, canvas, r_, yc)


def _row(
    card: Card,
    stats: Measurements,
    grid: Grid,
    canvas: Canvas,
    align: Alignment,
    r_: dict,
    pos: Position,
) -> bool:
    """返回这一行是否还需要绘制等级或计时列。"""
    d = canvas.draw
    t, k = r_["text"], r_["kind"]
    y, h, yc, first, bi = pos.y, pos.height, pos.center, pos.first, pos.block
    if r_.get("table_columns"):
        header = r_["thead"]
        font = card.fonts.thead if header else card.fonts.body
        card.renderer._draw_card_table_row(d, r_, canvas.text, canvas.baseline(font, yc), font)
        if label := r_["table_timer_label"]:
            d.text(
                (canvas.edge - R._tlen(d, font, label), canvas.baseline(font, yc)),
                label,
                font=font,
                fill=R.INK_FAINT,
            )
        if header:
            d.line(
                [(grid.panel_left + 12 * R.SS, y + h), (grid.panel_right - 12 * R.SS, y + h)],
                fill=R.HAIR,
                width=R.SS,
            )
    elif r_.get("build_columns"):
        header = r_.get("thead", False)
        font = card.fonts.family.get("bold", R.FS_NOTE) if header else card.fonts.body
        columns = r_["build_columns"]
        if columns == R._BUILD_EQUIPMENT_COLUMNS:
            table_x = canvas.text
            d.ellipse(
                [canvas.bullet - 3 * R.SS, yc - 3 * R.SS, canvas.bullet + 3 * R.SS, yc + 3 * R.SS],
                fill=R.GOLD_DIM,
            )
        elif r_.get("trait_table"):
            table_x = canvas.text
        else:
            table_x = (grid.panel_left + grid.panel_right - sum(columns[-1]) * R.SS) / 2
        card.renderer._draw_build_cells(
            d, r_, table_x, canvas.baseline(font, yc), font, header, canvas.edge
        )
        if header:
            d.line(
                [(grid.panel_left + 12 * R.SS, y + h), (grid.panel_right - 12 * R.SS, y + h)],
                fill=R.HAIR,
                width=R.SS,
            )
    elif k == "kv":
        lab, val = r_["kv"]
        if not first and not r_.get("cont"):
            d.line(
                [(canvas.text - 20 * R.SS, y), (grid.right + 4 * R.SS, y)], fill=R.HAIR, width=R.SS
            )
        lab_col = R.GOLD
        xk = grid.left + 4 * R.SS
        if not val:
            card.renderer._draw_tokens(
                d,
                lab,
                xk,
                canvas.baseline(card.fonts.key, yc),
                card.fonts.key,
                lab_col,
                canvas.edge,
            )
            return False
        if lab in R._STEEL_LABELS:
            lab_col = R.RED
        if lab:
            d.text(
                (xk, canvas.baseline(card.fonts.key, yc)), lab, font=card.fonts.key, fill=lab_col
            )
        xv = xk + r_["kv_x"]
        vt, _tail = R._parse_color_segs(val)
        if stats.relic_summary and r_.get("li") == 1:
            xe = card.renderer._draw_tokens(
                d,
                vt,
                xv,
                canvas.baseline(card.fonts.body, yc),
                card.fonts.body,
                R.INK,
                canvas.edge,
                mark_chips=True,
            )
        else:
            xe = card.renderer._draw_tokens(
                d, vt, xv, canvas.baseline(card.fonts.body, yc), card.fonts.body, R.INK, canvas.edge
            )
        for _st, _sc in _tail:
            d.text((xe, canvas.baseline(card.fonts.body, yc)), _st, font=card.fonts.body, fill=_sc)
            xe += R._tlen(d, card.fonts.body, _st)
        # 计时/等级列照旧
    elif k == "numbered":
        num, rest = t.split(".", 1)
        nb = card.fonts.family.get("bold", 22)
        bw_, bh_ = 38 * R.SS, 30 * R.SS
        bx0 = grid.left - 4 * R.SS
        d.rounded_rectangle(
            [bx0, yc - bh_ / 2, bx0 + bw_, yc + bh_ / 2],
            radius=8 * R.SS,
            fill=R._tint(card.accent, 46),
        )
        d.text(
            (bx0 + (bw_ - R._tlen(d, nb, num)) / 2, canvas.baseline(nb, yc)),
            num,
            font=nb,
            fill=R.GOLD_BRIGHT,
        )
        card.renderer._draw_tokens(
            d,
            rest.strip(),
            canvas.number,
            canvas.baseline(card.fonts.body, yc),
            card.fonts.body,
            R.INK,
            canvas.edge,
        )
    elif r_.get("thead") and (align.table is not None or bi in align.auto):
        hf = card.fonts.family.get("bold", R.FS_NOTE)
        xt = canvas.text + r_.get("indent", 0) * R._INDENT_PX * R.SS
        _cols = align.table if align.table is not None else align.auto[bi]
        card.renderer._draw_aligned_cells(
            d, r_["cells"], _cols, xt, canvas.baseline(hf, yc), hf, canvas.edge, header=True
        )
        d.line(
            [(grid.panel_left + 12 * R.SS, y + h), (grid.panel_right - 12 * R.SS, y + h)],
            fill=R.HAIR,
            width=R.SS,
        )

    else:
        return _normal(card, grid, canvas, align, r_, pos)
    return True


def _normal(
    card: Card, grid: Grid, canvas: Canvas, align: Alignment, r_: dict, pos: Position
) -> bool:
    d, t = canvas.draw, r_["text"]
    yc, bi = pos.center, pos.block
    xt = canvas.text + r_.get("indent", 0) * R._INDENT_PX * R.SS
    ty = canvas.baseline(card.fonts.body, yc)
    if r_.get("incarnon_evolutions") and (r_.get("cont") or t.startswith("· ")):
        if not r_.get("cont"):
            name, sep, effect = t[2:].partition(" · ")
            d.ellipse(
                [canvas.bullet - 3 * R.SS, yc - 3 * R.SS, canvas.bullet + 3 * R.SS, yc + 3 * R.SS],
                fill=R.GOLD_DIM,
            )
            d.text((xt, ty), name, font=card.fonts.body, fill=R.GOLD_BRIGHT)
            xt += R._tlen(d, card.fonts.body, name)
            t = sep + effect
        card.renderer._draw_tokens(d, t, xt, ty, card.fonts.body, R.INK_DIM, canvas.edge)
        return False
    if r_["icon"]:
        d.polygon(card.renderer._diamond(canvas.bullet, yc, 6 * R.SS), fill=card.accent)
    elif r_.pop("_tier_head", False):
        t = t.lstrip("　")[1:].strip()
    elif t.startswith(("·", "▸")):
        t = t[1:].strip()
        if r_.get("news_title") or (
            bi not in align.striped
            and bi not in align.auto
            and not (align.table is not None and r_.get("cells"))
        ):
            d.ellipse(
                [canvas.bullet - 3 * R.SS, yc - 3 * R.SS, canvas.bullet + 3 * R.SS, yc + 3 * R.SS],
                fill=R.GOLD_DIM,
            )
    t, _tail_segs = R._parse_color_segs(t)
    if task := r_.get("bounty_task"):
        label, mission, challenges = task
        d.text((xt, ty), label, font=card.fonts.body, fill=R.INK_DIM)
        card.renderer._draw_bounty_task(
            d, mission, challenges[0], xt + R._tlen(d, card.fonts.body, label), ty, card.fonts.body
        )
        for n, line in enumerate(challenges[1:], 1):
            d.text(
                (xt, ty + n * R.RH_CONT * R.SS), line, font=card.fonts.body, fill=R.CHALLENGE_COLOR
            )
        return False
    if card.renderer._bounty_mode and r_.get("level") and not r_["icon"]:
        prefix = card.semantic.mission_prefixes.get(r_.get("li"), "") if card.semantic else ""
        if prefix and t.startswith(prefix):
            _mt, _rest = prefix, t[len(prefix) :].lstrip(" ")
        else:
            _mt, _rest = R._split_leading_type(t)
        if _mt:
            d.text((xt, ty), _mt, font=card.fonts.body, fill=R.MISSION_TYPE_COLOR)
            _gap = "" if _mt.endswith(("：", ":")) else " "
            xt += R._tlen(d, card.fonts.body, _mt) + R._tlen(d, card.fonts.body, _gap)
            t = _rest
    if r_.get("timer") and t.endswith("："):
        t = t[:-1]

    _cells_or_text(card, grid, canvas, align, r_, pos, t, xt, ty, _tail_segs)
    return True


def _cells_or_text(
    card: Card,
    grid: Grid,
    canvas: Canvas,
    align: Alignment,
    r_: dict,
    pos: Position,
    t: str,
    xt,
    ty,
    _tail_segs,
):
    d, bi = canvas.draw, pos.block
    head, sep, rest = R._kv_partition(t)
    _x_end = None
    # 已按列对齐的分格行（表格列 / 非表格卡块内列）一律走列绘制：
    # 值里出现「形态：…」时不能把「标签　形态」当成「标签：值」截走。
    _aligned = bool(
        r_.get("cells")
        and (align.table is not None or (bi in align.auto and len(r_["cells"]) >= 2))
    )
    if R._is_label_row(head, bool(sep), _aligned):
        if not rest.strip():
            # 值被抽成右侧计时列：整句当标题，去掉悬空的冒号
            _x_end = card.renderer._draw_tokens(
                d, head, xt, ty, card.fonts.body, R.INK, canvas.edge
            )
        elif (
            rest.startswith("暂无")
            or re.match(r"None\b", rest)
            or (card.tc and rest.startswith(R._EMPTY_PREFIX_TC))
        ):
            d.text((xt, ty), head + sep, font=card.fonts.body, fill=R.INK)
            d.text(
                (xt + R._tlen(d, card.fonts.body, head + sep), ty),
                rest,
                font=card.fonts.body,
                fill=R.INK_FAINT,
            )
        else:
            d.text((xt, ty), head + sep, font=card.fonts.body, fill=R.INK_DIM)
            adv = R._tlen(d, card.fonts.body, head + sep)
            if card.renderer._bounty_mode and (
                head in ("任务", "Task") or (card.tc and head == R.ui("bounty.task_label"))
            ):
                card.renderer._draw_task_rest(d, rest, xt + adv, ty, card.fonts.body, canvas.edge)
            else:
                _x_end = card.renderer._draw_tokens(
                    d, rest, xt + adv, ty, card.fonts.body, R.INK, canvas.edge
                )
    elif align.table is not None and r_.get("cells"):
        card.renderer._draw_aligned_cells(
            d,
            r_["cells"],
            align.table,
            xt,
            ty,
            card.fonts.body,
            canvas.edge,
            plain=card.renderer._plain_body,
            help_fragments=r_.get("help_fragments"),
        )
    else:
        _cells = r_.get("cells")
        if (
            grid.descent_col is not None
            and _cells
            and len(_cells) == 3
            and R._DESC_HEAD_RE.match(_cells[0])
        ):
            card.renderer._draw_tokens(d, _cells[0], xt, ty, card.fonts.body, R.INK, canvas.edge)
            card.renderer._draw_tokens(
                d,
                _cells[1],
                xt + grid.descent_col[0],
                ty,
                card.fonts.body,
                R.INK if _cells[0].endswith((" [7]", " [14]", " [21]")) else R.MISSION_TYPE_COLOR,
                canvas.edge,
            )
            card.renderer._draw_tokens(
                d,
                _cells[2],
                xt + grid.descent_col[0] + grid.descent_col[1],
                ty,
                card.fonts.body,
                R.INK,
                canvas.edge,
            )
        elif (
            grid.pair_col is not None
            and _cells
            and len(_cells) == 2
            and R._PAIR_RE.match(_cells[1])
        ):
            card.renderer._draw_tokens(d, _cells[0], xt, ty, card.fonts.body, R.INK, canvas.edge)
            card.renderer._draw_tokens(
                d, _cells[1], xt + grid.pair_col, ty, card.fonts.body, R.INK, canvas.edge
            )
        elif _cells and bi in align.auto and len(_cells) >= 2:
            card.renderer._draw_aligned_cells(
                d, _cells, align.auto[bi], xt, ty, card.fonts.body, canvas.edge, dim=True
            )
        elif _cells and len(_cells) >= 2 and not card.renderer._table_mode:
            # 非表格卡的「名称　说明」双格：第二格弱化，形成主次
            xe = card.renderer._draw_tokens(
                d, _cells[0], xt, ty, card.fonts.body, R.INK, canvas.edge
            )
            rest2 = "　".join(_cells[1:])
            card.renderer._draw_tokens(
                d,
                rest2,
                xe + R._tlen(d, card.fonts.body, "　"),
                ty,
                card.fonts.body,
                R.INK_DIM,
                canvas.edge,
            )
        elif card.nightwave and r_.get("sub"):
            d.text((xt, ty), t, font=card.fonts.body, fill=R.INK_DIM)
            _x_end = xt + R._tlen(d, card.fonts.body, t)
        else:
            _x_end = card.renderer._draw_tokens(
                d,
                t,
                xt,
                ty,
                card.fonts.body,
                R.INK_DIM if r_.get("sub") else R.INK,
                canvas.edge,
                literal=bool(r_.get("sub") and card.renderer._cycle_tokens),
            )
    if _tail_segs and _x_end is not None:
        for _seg_txt, _seg_col in _tail_segs:
            d.text((_x_end, ty), _seg_txt, font=card.fonts.body, fill=_seg_col)
            _x_end += R._tlen(d, card.fonts.body, _seg_txt)


def _trailing(card: Card, body: Body, canvas: Canvas, r_: dict, yc):
    d = canvas.draw
    lv = r_.get("level")
    if lv and not r_.get("timer"):
        tw = R._tlen(d, card.fonts.timer, lv)
        bw = max(body.level_width, tw + 28 * R.SS)
        dh = 36 * R.SS
        if card.atlas:
            d.text((canvas.edge, yc), lv, font=card.fonts.timer, fill=R.CYAN, anchor="rm")
        else:
            d.rounded_rectangle(
                (canvas.edge - bw, yc - dh / 2, canvas.edge, yc + dh / 2),
                radius=8 * R.SS,
                fill=R._tint(R.STEEL, 40),
            )
            d.text((canvas.edge - bw / 2, yc), lv, font=card.fonts.timer, fill=R.STEEL, anchor="mm")
    if r_.get("timer"):
        tv = r_["timer"]
        main_txt, paren = tv, ""
        mp = R._TIMER_PAREN_RE.search(tv)
        if mp:
            main_txt, paren = tv[: mp.start()], tv[mp.start() :]
        tw_main = R._tlen(d, card.fonts.timer, main_txt)
        tw_par = R._tlen(d, card.fonts.note, paren) if paren else 0
        tx0 = canvas.edge - tw_main - (tw_par + 8 * R.SS if paren else 0)
        d.text(
            (tx0, canvas.baseline(card.fonts.timer, yc)),
            main_txt,
            font=card.fonts.timer,
            fill=R.AMBER,
        )
        if paren:
            d.text(
                (tx0 + tw_main + 8 * R.SS, canvas.baseline(card.fonts.note, yc)),
                paren,
                font=card.fonts.note,
                fill=R.TIME_DIM,
            )
