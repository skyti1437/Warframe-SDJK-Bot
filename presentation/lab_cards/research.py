"""Deep / Temporal Archimedea. Use the original localized rows verbatim."""

from __future__ import annotations

from dataclasses import dataclass

from .. import render as R
from .common import GUTTER, PAD, S, _panel, _px, _row

THEMES = frozenset({"DEEP ARCHIMEDEA", "TEMPORAL ARCHIMEDEA"})


@dataclass(frozen=True)
class Stage:
    number: int
    values: list[list[str]]
    captions: list[list[str]]


def missions(deck, rows, i):
    """Three columns, equal field baselines. Unsupported shapes use the host grid."""
    header = rows[i]
    if (
        not header.get("thead")
        or len(header.get("cells") or ()) != 5
        or len(rows) < i + 4
        or any("⟦" in col for col in header["cells"])
    ):
        return None
    sample = rows[i + 1 : i + 4]
    if not all(
        not row.get("cont")
        and not row.get("thead")
        and len(row.get("cells") or ()) == 5
        and not row.get("level")
        and not row.get("timer")
        and not any("⟦" in c for c in row["cells"])
        for row in sample
    ):
        return None
    if len(rows) > i + 4 and rows[i + 4]["kind"] not in ("section", "note"):
        return None
    width = (deck.content - 2 * GUTTER) / 3
    inside = width - 50
    labels = [
        deck.wrap(col, deck.font(23, True), inside - (55 if not k else 0))
        for k, col in enumerate(header["cells"])
    ]
    stages = []
    for number, row in enumerate(sample, 1):
        values = [
            deck.wrap(cell, deck.font(34 if k == 0 else 29, k == 0), inside)
            for k, cell in enumerate(row["cells"])
        ]
        stages.append(Stage(number, values, labels))
    lines = [max(len(stage.values[k]) for stage in stages) for k in range(5)]
    heights = [
        len(label) * 31 + count * (44 if k == 0 else 38) + 20
        for k, (label, count) in enumerate(zip(labels, lines, strict=True))
    ]
    return _row("missions", sum(heights) + 26 + GUTTER, (width, heights, stages))


def paint_missions(deck, image, d, row, y):
    w, heights, stages = row["items"]
    h = row["height"] - GUTTER
    a = deck.accent
    for i, stage in enumerate(stages):
        x = PAD + i * (w + GUTTER)
        _panel(image, d, (x, y, x + w, y + h), R.PANEL_BG, 18, R._mix(a, R.PANEL_BG, 0.78))
        _panel(
            image,
            d,
            (x + 7, y + 7, x + w - 7, y + heights[0] + 21),
            R._mix(R.PANEL_BG, a, 0.095),
            13,
        )
        d.text(
            _px(x + w - 24, y + 39),
            f"{stage.number:02}",
            font=deck.font(28, True),
            fill=a,
            anchor="rm",
        )
        cy = y + 38
        for k, height in enumerate(heights):
            if k > 1:
                d.line(
                    _px(x + 24, cy - 24, x + w - 24, cy - 24),
                    fill=R._mix(R.PANEL_BG, R.PANEL_LINE, 0.65),
                    width=S,
                )
            yy = cy
            for label in stage.captions[k]:
                d.text(
                    _px(x + 24, yy), label, font=deck.font(23, True), fill=R.INK_FAINT, anchor="lm"
                )
                yy += 31
            yy += 7
            for value in stage.values[k]:
                d.text(
                    _px(x + 24, yy),
                    value,
                    font=deck.font(34 if k == 0 else 29, k == 0),
                    fill=R.MISSION_TYPE_COLOR if not k else R.INK,
                    anchor="lm",
                )
                yy += 44 if k == 0 else 38
            cy += height


def effects(deck, rows, i, lines):
    """Keep each name beside its definition, regardless of wrapping in the legacy grid."""
    result = []
    j = i
    label = min(290, int(deck.content * 0.29))
    while j + 1 < len(rows):
        r = rows[j]
        line = r.get("li")
        if not (
            r["kind"] == "normal"
            and not r.get("cells")
            and not r.get("cont")
            and isinstance(line, int)
            and 0 <= line < len(lines) - 1
            and lines[line].startswith("· ")
            and rows[j + 1].get("sub")
            and rows[j + 1].get("li") == line + 1
        ):
            break
        end = j + 2
        while end < len(rows) and rows[end].get("li") == line + 1:
            end += 1
        name = lines[line][2:].strip()
        value = lines[line + 1].strip()
        if not value or not name or not lines[line + 1].startswith("　"):
            break
        labels = deck.wrap(name, deck.font(29, True), label - 24)
        descriptions = deck.wrap(value, deck.font(29), deck.content - label - 84)
        result.append((labels, descriptions, max(len(labels), len(descriptions)) * 42 + 36))
        j = end
    if not result:
        return None
    return _row("effects", sum(item[-1] for item in result) + GUTTER, (label, result)), j


def paint_effects(deck, image, d, row, y):
    label, effects = row["items"]
    x = PAD
    _panel(image, d, (x, y, x + deck.content, y + row["height"] - GUTTER), R.PANEL_BG)
    for i, (names, descriptions, h) in enumerate(effects):
        if i:
            d.line(
                _px(x + 25, y, x + deck.content - 25, y),
                fill=R._mix(R.PANEL_BG, R.PANEL_LINE, 0.8),
                width=S,
            )
        yc = y + h / 2
        d.rounded_rectangle(
            _px(x + 25, yc - 10, x + 30, yc + 10),
            radius=2 * S,
            fill=R._mix(R.PANEL_BG, deck.accent, 0.68),
        )
        for k, line in enumerate(names):
            deck.literal(
                d,
                line,
                x + 49,
                yc + (k - (len(names) - 1) / 2) * 42,
                deck.font(29, True),
                R.INK,
                x + label + 35,
            )
        for k, line in enumerate(descriptions):
            deck.literal(
                d,
                line,
                x + label + 50,
                yc + (k - (len(descriptions) - 1) / 2) * 42,
                deck.font(29),
                R.INK_DIM,
                x + deck.content - 25,
            )
        y += h
