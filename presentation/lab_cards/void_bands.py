"""A compact, single-sheet fissure list. Keep the command's order and all six fields."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

from .. import render as R, workshop
from . import void_marks
from .common import PAD, S, _era, _panel, _px, _row


@dataclass(frozen=True)
class Fissure:
    tier: str
    mission: str
    node: str
    faction: str
    flags: str
    time: str


@dataclass(frozen=True)
class Columns:
    starts: tuple
    fonts: tuple
    line: int
    node_width: int
    size: int


def _time(text):
    # The column itself carries the shared "Time left" label.
    return text.removeprefix("剩余 ").removeprefix("剩餘 ").removesuffix(" left")


def _columns(deck, labels, data):
    cap = deck.font(24, True)
    gap = 18
    left = PAD + 19
    available = deck.content - 38 - 5 * gap
    for size in (33, 31, 29, 27):
        fonts = (
            deck.font(size - 2, True),
            deck.font(size, True),
            deck.font(size - 2),
            deck.font(size - 4),
            deck.font(size - 5, True),
            deck.font(size, True),
        )
        widths = [deck.width(v, cap) + 2 for v in labels]
        for item in data:
            values = (
                item.tier,
                item.mission,
                item.node,
                item.faction,
                item.flags,
                _time(item.time),
            )
            for i, (value, font) in enumerate(zip(values, fonts, strict=True)):
                need = deck.width(value, font) + (52 if i == 0 else 0)
                widths[i] = max(widths[i], need + 2)
        # Reserve real label widths and the timer first. A rare very long
        # node may use a second line; no field may disappear to fit the grid.
        room = available - sum(widths) + widths[2]
        target = widths[2]
        if room < target and (size > 27 or room < max(170, deck.width(labels[2], cap))):
            continue
        widths[2] = room
        if target < room:
            extra = (room - target) * 0.16
            widths[2] -= extra * 3
            for j in (0, 1, 3):
                widths[j] += extra
        starts = [left]
        for width in widths[:-1]:
            starts.append(starts[-1] + width + gap)
        starts[-1] = deck.w - left
        count = len(data)
        height = 58 if count <= 36 else 52 if count <= 64 else 48
        height = max(size + 13, height + workshop.current().gaps[1] - 14)
        return Columns(tuple(starts), fonts, height, round(widths[2] - 1), size)
    return None


def plan(deck, table):
    if len(table) < 2 or not table[0].get("thead"):
        return None
    if any(
        [col[-1] for col in row["table_columns"]] != ["chip", "mission", "node", "faction", "chip"]
        or len(row["cells"]) != 5
        for row in table
    ):
        return None
    labels = (*table[0]["cells"], table[0].get("table_timer_label", ""))
    if not labels[-1]:
        return None
    data = []
    for row in table[1:]:
        if row.get("thead") or not row.get("timer"):
            return None
        name, mission, node, faction, tags = row["cells"]
        fields = Fissure(name.strip(" []"), mission, node, faction, tags, row["timer"])
        if not fields.tier or not fields.mission or not fields.node:
            return None
        data.append(fields)
    cols = _columns(deck, labels, data)
    if not cols:
        return None
    packed = {id(table[0]): _row("route_columns", 48, (cols, labels))}
    # Use one original relic glyph per run. Repeat its label on very long
    # runs so the era stays in sight when scrolling, not on every row.
    index = 1
    for _, group in groupby(data, key=lambda r: r.tier):
        run = list(group)
        chunk_size = 6
        while run:
            n = min(len(run), chunk_size)
            if len(run) == chunk_size + 1:
                n -= 1
            batch, run = run[:n], run[n:]
            for i, item in enumerate(batch):
                parts = deck.wrap(item.node, cols.fonts[2], cols.node_width)
                if not parts or any(
                    deck.width(s, cols.fonts[2]) > cols.node_width + 1 for s in parts
                ):
                    return None
                # Wrapping is strictly presentational. Reject any lossy planner.
                if "".join(parts).replace(" ", "") != item.node.replace(" ", ""):
                    return None
                height = cols.line + max(0, len(parts) - 1) * (cols.size + 5)
                packed[id(table[index])] = _row(
                    "route_compact", height, (cols, item, parts, i, len(batch))
                )
                index += 1
    return packed


def paint(deck, image, d, row, y):
    edge = deck.w - PAD
    cols, *args = row["items"]
    xs = cols.starts
    height = row["height"]
    if row["visual"] == "route_columns":
        if R._THEME["bg_image"] is not None:
            R._translucent_fill(image, _px(PAD, y, edge, y + height), R.BG_TOP, 0.8, 0)
        for i, label in enumerate(args[0]):
            d.text(
                _px(xs[i], y + height / 2),
                label,
                font=deck.font(24, True),
                fill=R.INK_FAINT,
                anchor="rm" if i == 5 else "lm",
            )
        return
    item, parts, j, count = args
    key, tone = _era(item.tier)
    fill = R._mix(R.PANEL_BG, R.PANEL_ALT, 0.59) if j % 2 else R.PANEL_BG
    _panel(image, d, (PAD, y, edge, y + height), fill, 0)
    py = y + height / 2
    if j == 0:
        d.line(_px(PAD, y, edge, y), fill=R._mix(R.PANEL_LINE, tone, 0.36), width=S)
        void_marks.paint(image, key, xs[0] + 20, py, 38, tone)
        d.text(_px(xs[0] + 52, py), item.tier, font=cols.fonts[0], fill=tone, anchor="lm")
    else:
        d.line(_px(xs[1], y, edge - 17, y), fill=R._mix(fill, R.PANEL_LINE, 0.6), width=S)
    d.line(
        _px(PAD + 1, y + (5 if j == 0 else 0), PAD + 1, y + height - (5 if j == count - 1 else 0)),
        fill=tone,
        width=3 * S,
    )
    d.text(_px(xs[1], py), item.mission, font=cols.fonts[1], fill=R.INK, anchor="lm")
    for i, part in enumerate(parts):
        d.text(
            _px(xs[2], py + (i - (len(parts) - 1) / 2) * (cols.size + 5)),
            part,
            font=cols.fonts[2],
            fill=R.INK_DIM,
            anchor="lm",
        )
    d.text(_px(xs[3], py), item.faction, font=cols.fonts[3], fill=R.INK_FAINT, anchor="lm")
    d.text(_px(xs[4], py), item.flags, font=cols.fonts[4], fill=R.TEAL, anchor="lm")
    d.text(_px(xs[5], py), _time(item.time), font=cols.fonts[5], fill=R.AMBER, anchor="rm")
