"""面板底色与分组，自动对齐同一数据块内的列。"""

from __future__ import annotations

from dataclasses import dataclass

from .. import render as R
from .context import Card
from .frame import Canvas
from .layout import Body, Layout
from .measure import Grid


@dataclass(frozen=True, slots=True)
class Alignment:
    auto: dict
    table: list | None
    striped: set[int]


def _backgrounds(card: Card, grid: Grid, body: Body, layout: Layout, canvas: Canvas) -> set[int]:
    d, img = canvas.draw, canvas.image
    # —— 面板 + 斑马纹 ——
    zebra_rows: set = set()
    zebra_blocks: set = set()
    if body.deck:
        zebra_blocks = body.deck.panels(img, d, layout.placements, layout.blocks, canvas.top)
    else:
        for bi, (bk, b0, b1) in enumerate(layout.blocks):
            if bk == "none":
                continue
            rect = [
                grid.panel_left,
                canvas.top + b0 * R.SS,
                grid.panel_right,
                canvas.top + b1 * R.SS,
            ]
            if bk == "body":
                if R._panel_translucent():
                    R._translucent_fill(img, rect, R.PANEL_BG, R._THEME["panel_alpha"], 12 * R.SS)
                    d.rounded_rectangle(rect, radius=12 * R.SS, outline=R.PANEL_LINE, width=R.SS)
                else:
                    d.rounded_rectangle(
                        rect, radius=12 * R.SS, fill=R.PANEL_BG, outline=R.PANEL_LINE, width=R.SS
                    )
                items = [lay for lay in layout.placements if lay[4] == bi]
                has_kv = any(lay[0]["kind"] == "kv" for lay in items)
                n_items = sum(1 for lay in items if not lay[0].get("cont"))
                if not has_kv and n_items >= (2 if card.news else 4):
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
                            ry = canvas.top + lay[1] * R.SS
                            zr = [
                                grid.panel_left + R.SS,
                                ry,
                                grid.panel_right - R.SS,
                                ry + lay[3] * R.SS,
                            ]
                            if R._panel_translucent():
                                R._translucent_fill(
                                    img, zr, R.PANEL_ALT, R._THEME["panel_alpha"], 0
                                )
                            else:
                                d.rectangle(zr, fill=R.PANEL_ALT)
            else:
                fill = R.WARN_BG if bk == "warn" else R.NOTE_BG
                bar = R.WARN_BAR if bk == "warn" else R.NOTE_BAR
                if R._panel_translucent():
                    R._translucent_fill(img, rect, fill, R._THEME["panel_alpha"], 10 * R.SS)
                else:
                    d.rounded_rectangle(rect, radius=10 * R.SS, fill=fill)
                d.rectangle(
                    [
                        grid.panel_left,
                        rect[1] + 6 * R.SS,
                        grid.panel_left + 4 * R.SS,
                        rect[3] - 6 * R.SS,
                    ],
                    fill=bar,
                )

    return zebra_blocks


# These lists carry independent values. Leave prose, continuations, inline
# commands and key/value pairs at their measured offsets.
_SPREAD = {
    "PALLADINO SHOP",
    "ACRITHIS",
    "NATAHGASA",
    "CLAN REWARDS",
    "FARMING PLAN",
    "CONSTRUCTION",
    "CONCLAVE",
    "SORTIE",
    "ARCHON HUNT",
}


def _auto_columns(card: Card, grid: Grid, layout: Layout, canvas: Canvas):
    d = canvas.draw
    # 非表格卡：同一面板内 ≥2 行「≥3 格」的行 → 块内自动列对齐（统一网格）
    auto_cols: dict = {}
    if not card.renderer._table_mode and not card.renderer._plain_body:
        _by_blk: dict = {}
        for lay in layout.placements:
            _c = lay[0].get("cells")
            if (
                _c
                and len(_c) >= 2
                and lay[0]["kind"] == "normal"
                and not lay[0].get("table_columns")
                and not (grid.pair_col is not None and len(_c) == 2 and R._PAIR_RE.match(_c[1]))
            ):
                _by_blk.setdefault(lay[4], []).append(_c)
        for _bi, _cl in _by_blk.items():
            if len(_cl) < 3 and not any(len(c) >= 3 for c in _cl):
                continue
            _n = max(len(c) for c in _cl)
            _ws = [
                max(
                    (R._inline_width(d, card.fonts.body, c[i]) for c in _cl if len(c) > i),
                    default=0,
                )
                for i in range(_n)
            ]
            _pos, _acc = [], 0.0
            for ci, _w in enumerate(_ws):
                _pos.append(_acc)
                gap = (
                    40
                    if card.english and card.renderer._analysis_mode and _n == 4 and ci == 0
                    else 30
                )
                _acc += _w + gap * R.SS
            _tw_blk = max(
                (
                    R._tlen(d, card.fonts.timer, lay[0]["timer"]) + 40 * R.SS
                    for lay in layout.placements
                    if lay[4] == _bi and lay[0].get("timer")
                ),
                default=0.0,
            )
            free = canvas.edge - canvas.text - _tw_blk - (_acc - 30 * R.SS)
            if free >= 0:
                if card.slug in _SPREAD and _n > 1:
                    _pos = [left + round(free * i / (_n - 1)) for i, left in enumerate(_pos)]
                auto_cols[_bi] = _pos

    return auto_cols


def _table_columns(card: Card, body: Body, canvas: Canvas):
    d = canvas.draw
    # 列对齐（同旧版口径）
    arb_cols = None
    if card.renderer._table_mode and not card.build_card and not card.trait_table:
        split_rows = [
            r["cells"]
            for r in body.rows
            if r.get("cells") and r["kind"] in ("normal", "numbered") and not r.get("table_columns")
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
                (R._inline_width(d, card.fonts.body, r[ci]) for r in split_rows if len(r) > ci),
                default=0,
            )
            arb_cols.append(acc)
            acc += wpx + 24 * R.SS
        if not split_rows:
            arb_cols = None
        elif (
            body.deck
            and card.slug
            in {
                "PRICE RANKINGS",
                "CLAN REWARDS",
                "PALLADINO SHOP",
                "ACRITHIS",
                "NATAHGASA",
                "RIVEN TRENDS",
            }
            and ncol > 1
        ):
            free = canvas.edge - canvas.text - (acc - 24 * R.SS)
            if free > 0:
                arb_cols = [left + round(free * i / (ncol - 1)) for i, left in enumerate(arb_cols)]

    return arb_cols


def _tiers(grid: Grid, body: Body, layout: Layout, canvas: Canvas) -> None:
    d = canvas.draw
    # 赏金档位框（沿用旧逻辑，坐标改由 layout 给出）
    if body.tiers:
        pos = {id(lay[0]): lay for lay in layout.placements}
        for start, end in body.tiers:
            ls, le = pos.get(id(start)), pos.get(id(end))
            if not ls or not le:
                continue
            fy0 = canvas.top + ls[1] * R.SS - R._TIER_PAD * R.SS
            fy1 = canvas.top + (le[1] + le[2]) * R.SS + R._TIER_PAD * R.SS
            if body.deck:
                from ..lab_cards.tables import tier

                tier(body.deck, canvas.image, d, fy0 / R.SS, fy1 / R.SS, ls[2])
                continue
            d.rounded_rectangle(
                (canvas.text - R._TIER_FRAME_L * R.SS, fy0, grid.right + 10 * R.SS, fy1),
                radius=10 * R.SS,
                fill=R.TIER_FRAME_FILL,
                outline=R.TIER_FRAME_LINE,
                width=R.SS,
            )


def _bands(layout: Layout, canvas: Canvas) -> None:
    d, img = canvas.draw, canvas.image
    # 组合色底带和正文共用同一区块的列坐标。
    for hi, (row, start, _, _, _) in enumerate(layout.placements):
        band = row.get("table_band")
        if not band:
            continue
        offset, width, shade = band
        end = hi
        for j in range(hi + 1, len(layout.placements)):
            if layout.placements[j][0].get("table_columns") is not row["table_columns"]:
                break
            end = j
        rect = (
            canvas.text + (offset - 5) * R.SS,
            canvas.top + start * R.SS,
            canvas.text + (offset + width + 5) * R.SS,
            canvas.top + (layout.placements[end][1] + layout.placements[end][3]) * R.SS,
        )
        fill = R._tint(R._span_color(shade, R.INK) or R.INK, 14)
        if R._panel_translucent():
            R._translucent_fill(img, rect, fill, R._THEME["panel_alpha"], 0)
        else:
            d.rectangle(rect, fill=fill)


def paint(card: Card, grid: Grid, body: Body, layout: Layout, canvas: Canvas) -> Alignment:
    striped = _backgrounds(card, grid, body, layout, canvas)
    auto = _auto_columns(card, grid, layout, canvas)
    table = _table_columns(card, body, canvas)
    _tiers(grid, body, layout, canvas)
    _bands(layout, canvas)
    return Alignment(auto, table, striped)
