"""Opt-in Prism. Unknown tables keep the complete existing renderer."""

from __future__ import annotations

import re
from dataclasses import replace

from .. import render as R
from ..card_render.layout import Body
from . import prism_routes as routes
from .common import PAD, S
from .prism_surface import END, WIDTH, Cell, Prism


def _plain(value):
    return R._SEG_MARK_RE.sub("", value).strip()


def _text(deck, line):
    line = _plain(line)
    if line.startswith("◆ "):
        deck.heading(line[2:])
    elif line:
        deck.text(line, size=35 if line.startswith("※") else 40, inset=line.startswith("※"))


def _market(deck, lines, table):
    # Only merge a single, confirmed in-game sale. Preserve buy orders, web/offline
    # references, non-unit totals, filtered pages and auctions in the full table.
    if len(table.members) != 2 or table.roles not in (
        ("value", "name", "value"),
        ("value", "value", "name", "value"),
    ):
        return False
    (start, labels, head), (index, cells, heading) = table.members
    if (
        not head
        or heading
        or start != 2
        or index != 3
        or len(lines) <= index
        or len(labels) != len(table.roles)
        or len(cells) > len(labels)
        or len(cells) < len(labels) - 1
    ):
        return False
    if deck.semantic.page_position not in (None, (1, 1)):
        return False
    contact = deck.semantic.listings.get(index)
    if contact and (not contact.ingame or contact.buyer):
        return False
    summary = _plain(lines[0]).removeprefix("◆ ").split("｜")
    price = cells[0]
    if (
        len(summary) != 3
        or not re.fullmatch(r"\d+p", price)
        or not re.search(r"(?:最低价|最低價|Lowest price)", summary[0], re.I)
        or not all(t.endswith(" " + price) or t.endswith("：" + price) for t in summary[:2])
        or not re.search(r"中位|median", summary[1], re.I)
        or re.findall(r"\d+", summary[2]) != ["1", "1"]
    ):
        return False
    section = _plain(lines[1]).removeprefix("◆ ")
    if not re.search(r"游戏在线|游戏内|遊戲內|In Game|In-game|Ingame", section, re.I):
        return False
    if len(table.roles) == 4 and not re.fullmatch(r"×\d+", cells[1]):
        return False
    values = (*cells, *("—" for _ in range(len(labels) - len(cells))))
    quantity = values[1] if len(labels) == 4 else "×1"
    deck.caption = summary[2]
    deck.line(
        Cell(PAD, 500, deck.tr("在线最低价", "Lowest in game", "遊戲內最低價"), 40, R.INK_DIM),
        Cell(558, END - 558, section, 40, R.BLUE, True, "end"),
        minimum=127,
        rule=False,
    )
    deck.line(
        Cell(PAD, 462, price, 107, R.GOLD_BRIGHT, True),
        Cell(
            520,
            END - 520,
            deck.tr("与在线中位价相同", "Matches online median", "與上線中位數相同"),
            40,
            R.INK_DIM,
            False,
            "end",
        ),
        minimum=185,
    )
    deck.line(
        Cell(PAD, 560, values[-2], 51, R.INK, True),
        Cell(614, 246, deck.tr("数量 ", "Qty ", "數量 ") + quantity, 44, R.INK_DIM, False, "end"),
        Cell(882, END - 882, values[-1], 44, R.INK, True, "end"),
        minimum=143,
        rule=False,
    )
    for text in lines[index + 1 :]:
        if not text.startswith(("※ 状态顺序", "※ 依遊戲內上線", "※ Status order")):
            _text(deck, text)
    return True


def _relic(deck, lines, table):
    if table.roles != ("chip", "reward", "ducats", "value", "value") or len(table.members) < 2:
        return False
    start, labels, header = table.members[0]
    if not header or len(labels) != 5:
        return False
    for n, s in enumerate(lines[:start]):
        if n == 0 and s.startswith("◆ ") and deck.width(s, deck.font(33)) < 930:
            deck.caption = _plain(s).removeprefix("◆ ")
        else:
            _text(deck, s)
    deck.line(
        Cell(PAD, 850, " · ".join((labels[1], labels[2], labels[3])), 38, R.INK_DIM),
        Cell(930, END - 930, labels[4], 40, R.GOLD_BRIGHT, True, "end"),
        minimum=84,
    )
    last = start
    for i, values, is_header in table.members[1:]:
        if is_header or len(values) != 5 or i != last + 1 or i >= len(lines):
            return False
        rank, title, ducats, price, rate = map(_plain, values)
        deck.line(
            Cell(PAD, 915, title, 50, R.INK, True),
            Cell(
                973, END - 973, rate, 51, R.GOLD_BRIGHT if rate != "—" else R.INK_DIM, True, "end"
            ),
            minimum=99,
            rule=False,
        )
        info = (
            ducats + "   ·   " + price
            if (ducats, price) != ("—", "—")
            else deck.tr("暂无报价", "No quote", "暫無報價")
        )
        deck.line(
            Cell(PAD, 240, rank.strip("[]"), 38, R.INK_DIM, True),
            Cell(300, END - 300, info, 40, R.INK_DIM),
            minimum=83,
        )
        last = i
    for s in lines[last + 1 :]:
        _text(deck, s)
    return True


def _help(deck, lines):
    deck.caption = deck.tr("常用指令", "Command guide", "常用指令")
    for i, line in enumerate(lines):
        parts = line.removeprefix("· ").split("　")
        if i in deck.semantic.help_commands and len(parts) == 2:
            deck.text(_plain(parts[0]), strong=True, tone=R.INK, size=48, minimum=89)
            deck.line(
                Cell(PAD + 9, deck.content - 18, _plain(parts[1]), 41, R.INK_DIM),
                minimum=82,
                space=21,
            )
        elif i == 0 and line.startswith("※ "):
            deck.text(line[2:], size=36, inset=True)
        else:
            _text(deck, line)
    return bool(deck.rows)


def _plan(deck, lines):
    if deck.slug in {"TIMERS OVERVIEW", "OPEN WORLD CYCLES"}:
        return routes.timers(deck, lines)
    if not deck.semantic:
        return False
    if deck.variant == "help":
        return _help(deck, lines)
    if len(deck.semantic.tables) != 1:
        return False
    table = deck.semantic.tables[0]
    if deck.variant == "fissure" and table.roles == routes.ROLES:
        return routes.fissures(deck, lines, table)
    if deck.variant == "market":
        return _market(deck, lines, table)
    if deck.variant == "relic_rewards":
        return _relic(deck, lines, table)
    return False


def prepare(card, lines, grid):
    """Return None before drawing if the complete data needs the standard grid."""
    deck = Prism(card)
    try:
        if not _plan(deck, lines):
            return None
    except ValueError:
        # A font may not be able to split a grapheme at a narrow column edge.
        return None
    pixels = WIDTH * (sum(row["height"] for row in deck.rows) + deck.head + 170) * S * S
    if pixels > R.MAX_CANVAS_PIXELS:
        return None
    grid = replace(
        grid, width=WIDTH, left=PAD * S, right=END * S, panel_left=PAD * S, panel_right=END * S
    )
    return grid, Body(deck.rows, [], 0, deck)
