"""Pair multi-line details with their task or headline, including all continuation lines."""

from __future__ import annotations

from dataclasses import dataclass

from .. import render as R
from .common import GUTTER, PAD, S, _panel, _px, _row

THEMES = frozenset({"NEWS FEED", "NIGHTWAVE"})


@dataclass(frozen=True)
class Entry:
    title: list[str]
    detail: list[str]
    reward: str
    mark: str
    expires: str


def layout(deck, rows, i, lines):
    row = rows[i]
    if row["kind"] != "normal" or row.get("cont") or not row["text"].startswith("· "):
        return None
    line = row.get("li")
    if (
        not isinstance(line, int)
        or not 0 <= line < len(lines) - 1
        or not lines[line].startswith("· ")
    ):
        return None
    news = deck.slug == "NEWS FEED"
    if not (lines[line + 1].startswith("　") and lines[line + 1].strip()):
        return None
    j = i + 1
    while j < len(rows) and rows[j].get("li") == line:
        j += 1
    if j >= len(rows) or not rows[j].get("sub") or rows[j].get("li") != line + 1:
        return None
    while j < len(rows) and rows[j].get("li") == line + 1:
        j += 1
    cells = row.get("cells") or ()
    if news:
        title = lines[line][2:]
        reward = mark = expires = ""
        width = deck.content - 115
    elif len(cells) in (2, 3) and row.get("timer"):
        title, reward = cells[:2]
        mark = cells[2] if len(cells) == 3 else ""
        expires = row["timer"]
        width = deck.content - 91 - deck.width(expires, deck.font(28, True))
        # If the upstream localized formatter emitted extra fields, keep
        # its full fallback instead of silently discarding one of them.
        if "".join(lines[line][2:].split()) != "".join(("".join(cells) + expires).split()):
            return None
    else:
        return None
    if width < 200:
        return None
    title_lines = deck.wrap(title, deck.font(32, True), width)
    detail = deck.wrap(
        lines[line + 1].strip(), deck.font(25 if news else 29), deck.content - (115 if news else 62)
    )
    if news:
        height = 42 + len(title_lines) * 45 + len(detail) * 35
    else:
        if (
            deck.width(reward, deck.font(26, True)) + deck.width(mark, deck.font(24, True)) + 130
            > deck.content
        ):
            return None
        height = 90 + len(title_lines) * 45 + len(detail) * 41
    return _row("story", height + GUTTER, Entry(title_lines, detail, reward, mark, expires)), j


def draw(deck, image, d, row, y):
    entry = row["items"]
    a = deck.accent
    right = deck.w - PAD
    news = deck.slug == "NEWS FEED"
    _panel(image, d, (PAD, y, right, y + row["height"] - GUTTER), R.PANEL_BG, 17)
    x = PAD + 30
    if news:
        x += 51
        # A small geometric link symbol uses no additional font glyphs.
        for dx, dy in ((-7, 6), (6, -7)):
            cx, cy = x - 38 + dx, y + 43 + dy
            d.rounded_rectangle(
                _px(cx - 10, cy - 9, cx + 10, cy + 9), radius=6 * S, outline=a, width=2 * S
            )
    else:
        d.text(
            _px(right - 28, y + 42),
            entry.expires,
            font=deck.font(28, True),
            anchor="rm",
            fill=R.AMBER,
        )
    cy = y + 41
    for title in entry.title:
        deck.literal(d, title, x, cy, deck.font(32, True), R.INK, right - 25)
        cy += 45
    for line in entry.detail:
        deck.literal(d, line, x, cy, deck.font(25 if news else 29), R.INK_DIM, right - 25)
        cy += 35 if news else 41
    if not news:
        d.text(_px(x, cy + 3), entry.reward, font=deck.font(26, True), anchor="lm", fill=a)
        if entry.mark:
            start = x + deck.width(entry.reward, deck.font(26, True)) + 25
            deck.tokens(d, entry.mark, start, cy + 3, deck.font(24, True), R.INK, right - 24)
