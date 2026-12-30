"""Measured MOD groups shared by the Atlas and classic card layouts."""

from __future__ import annotations

from .. import render as R

_GAP = 13
_INSET = 26


def plan(card, grid, item):
    """Measure each run in its actual face. Long localizations wrap inside the same group."""
    scale = R.SS
    width = (grid.panel_right - grid.panel_left) / scale - 2 * _INSET
    family = card.fonts.family
    name = family.get("bold", 33)
    tag = family.get("regular", 23)
    number = family.get("bold", 27)
    body = family.get("regular", 26)
    note = family.get("regular", 23)
    runs = []

    def length(text, font):
        return R._tlen(card.measure, font, text) / scale

    def wrap(text, font, space):
        return card.renderer._wrap_cached(text, font, space, strict=True)

    groups = wrap(item["group"], tag, width * 0.36)
    right = max(length(label, tag) for label in groups)
    titles = wrap(item["name"], name, width - right - 28)
    for i, title in enumerate(titles):
        runs.append((0, 39 + 44 * i, title, name, R.INK))
    for i, label in enumerate(groups):
        runs.append((width - length(label, tag), 39 + 35 * i, label, tag, card.accent))

    y = 23 + max(44 * len(titles), 35 * len(groups))
    x = 0
    for stat in item["effects"]:
        value = stat.get("value", "")
        label = stat["text"][len(value) :].strip()
        gap = length(value, number) + 10 if value else 0
        size = gap + length(label, body)
        if x and (not value or x + size > width):
            y += 39
            x = 0
        if value:
            color = R.TEAL if stat["tone"] == "up" else R.RED
            runs.append((x, y + 18, value, number, color))
        parts = wrap(label, body, width - x - gap)
        for i, text in enumerate(parts):
            runs.append((x + gap, y + 18 + 37 * i, text, body, R.INK_DIM))
        y += (len(parts) - 1) * 37
        x = x + size + 40 if value and len(parts) == 1 else width
    y += 39
    if hint := item.get("note"):
        y += 4
        for text in wrap(hint, note, width):
            runs.append((0, y + 15, text, note, R.GOLD_BRIGHT))
            y += 33
    return dict(kind="mod", li=item["start"], text="", runs=runs, height=y + 16 + _GAP)


def paint(card, grid, canvas, row, top):
    scale = R.SS
    d = canvas.draw
    x0, x1 = grid.panel_left, grid.panel_right
    bottom = top + (row["height"] - _GAP) * scale
    rect = (x0, top, x1, bottom)
    radius = (16 if card.atlas else 9) * scale
    fill = R.PANEL_BG
    if R._panel_translucent():
        R._translucent_fill(canvas.image, rect, fill, R._THEME["panel_alpha"], radius)
        fill = None
    d.rounded_rectangle(rect, radius=radius, fill=fill, outline=R.PANEL_LINE, width=scale)
    d.rounded_rectangle(
        (x0, top + 24 * scale, x0 + 5 * scale, top + 54 * scale),
        radius=2 * scale,
        fill=card.accent,
    )
    for x, y, text, font, color in row["runs"]:
        pos = (x0 + (x + _INSET) * scale, canvas.baseline(font, top + y * scale))
        d.text(pos, text, font=font, fill=color)
