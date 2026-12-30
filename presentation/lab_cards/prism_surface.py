"""Drawing primitives for the opt-in, column-aligned Prism cards."""

from __future__ import annotations

from dataclasses import dataclass

from .. import render as R, workshop
from . import void_marks
from .common import PAD, Canvas, S, _panel, _px, _row

WIDTH = 1200
END = WIDTH - PAD


@dataclass(frozen=True)
class Cell:
    x: int
    width: int
    text: str
    size: int
    color: tuple
    bold: bool = False
    align: str = "left"
    icon: str = ""
    badge: bool = False


@dataclass(frozen=True)
class Run:
    cell: Cell
    font: object
    lines: tuple[str, ...]
    icon_width: int
    spacing: int
    height: int


class Prism(Canvas):
    """Measure every free-form cell with the actual output font before painting."""

    head = 208

    def __init__(self, card):
        super().__init__(
            card.renderer,
            card.fonts.family,
            WIDTH,
            card.slug,
            card.accent,
            card.semantic,
            card.measure,
        )
        self.card = card
        self.rows = []
        self.caption = ""
        self.light = sum(R.PANEL_BG) > 420

    def tr(self, zh, en, tc):
        return en if self.card.english else tc if self.card.tc else zh

    def _measure(self, cell):
        text = cell.text
        icon_width = cell.size + 12 if cell.icon else 0
        available = cell.width - icon_width - (20 if cell.badge else 0) - 4
        for size in range(cell.size, max(26, cell.size - 6) - 1, -2):
            f = self.font(size, cell.bold)
            if self.width(text, f) <= available:
                break
        else:
            f = self.font(max(26, cell.size - 6), cell.bold)
        segments = tuple(self.wrap(text, f, max(1, available))) if text else ("",)
        if not segments or any(self.width(t, f) > available + 1 for t in segments):
            raise ValueError("Unbreakable label")
        if "".join(segments).replace(" ", "") != text.replace(" ", ""):
            raise ValueError("Lossy split")
        spacing = round(cell.size * 1.24)
        height = spacing * len(segments) + (10 if cell.badge else 0)
        return Run(cell, f, segments, icon_width, spacing, height)

    def line(self, *fields, minimum=94, space=14, rule=True, section=False, inset=False):
        runs = [self._measure(c) for c in fields if c.text or c.icon]
        offset = workshop.current().gaps[1] - 14
        height = max([minimum + offset * 2] + [x.height + max(6, space + offset) for x in runs])
        self.rows.append(_row("prism", height, (runs, rule, section, inset)))

    def text(self, value, *, size=39, tone=None, strong=False, minimum=78, inset=False):
        if value:
            self.line(
                Cell(PAD + 8, self.content - 16, value, size, tone or R.INK_DIM, strong),
                minimum=minimum,
                rule=False,
                inset=inset,
            )

    def heading(self, value, icon="", tone=None, small=False):
        if not value:
            return
        self.line(
            Cell(
                PAD + 4,
                self.content - 12,
                value,
                36 if small else 43,
                tone or R.GOLD,
                True,
                icon=icon or "diamond",
            ),
            minimum=76 if small else 104,
            rule=False,
            section=True,
        )

    def _glyph(self, img, d, key, x, y, size, tone):
        if key == "diamond":
            a = size * 0.25
            d.polygon([_px(x - a, y), _px(x, y - a), _px(x + a, y), _px(x, y + a)], fill=tone)
        elif key:
            void_marks.paint(img, key, x, y, size, tone)

    def _run(self, img, d, run, cy, section):
        c = run.cell
        w = max(self.width(s, run.font) for s in run.lines) + run.icon_width
        x = (
            c.x + (c.width - w) / 2
            if c.align == "center"
            else c.x + c.width - w - 2
            if c.align == "end"
            else c.x + 2
        )
        if c.badge:
            y = cy - run.height / 2
            bg = R._mix(R.PANEL_BG, c.color, 0.12 if self.light else 0.15)
            d.rectangle(_px(c.x, y, c.x + c.width, y + run.height), fill=bg)
            d.line(_px(c.x, y, c.x, y + run.height), fill=c.color, width=3 * S)
        if c.icon:
            self._glyph(img, d, c.icon, x + c.size / 2, cy, c.size, c.color)
            x += run.icon_width
        for i, s in enumerate(run.lines):
            y = cy + (i - (len(run.lines) - 1) / 2) * run.spacing
            if c.align == "end":
                d.text(_px(c.x + c.width - 2, y), s, font=run.font, fill=c.color, anchor="rm")
            elif c.align == "center":
                d.text(
                    _px(c.x + (c.width + run.icon_width) / 2, y),
                    s,
                    font=run.font,
                    fill=c.color,
                    anchor="mm",
                )
            else:
                d.text(_px(x, y), s, font=run.font, fill=c.color, anchor="lm")
        if section and x + w - run.icon_width + 70 < END:
            d.line(
                _px(x + w - run.icon_width + 28, cy, END, cy),
                fill=R._mix(R.PANEL_LINE, c.color, 0.26),
                width=2 * S,
            )

    def panels(self, image, d, placements, blocks, by):
        if R._THEME["bg_image"] is not None:
            _panel(
                image,
                d,
                (PAD - 18, by / S, END + 18, by / S + sum(row["height"] for row in self.rows)),
                R.PANEL_BG,
                0,
            )
        return set()

    def draw(self, img, d, row, y):
        runs, rule, section, inset = row["items"]
        bottom = y + row["height"]
        if inset:
            _panel(img, d, (PAD, y, END, bottom), R.PANEL_ALT, 0)
        if rule and row is not self.rows[-1]:
            d.line(_px(PAD, bottom - 1, END, bottom - 1), fill=R.PANEL_LINE, width=2 * S)
        for run in runs:
            self._run(img, d, run, (y + bottom) / 2, section)

    def header(self, img, d, title, page):
        # Keep a calm horizon and the Fan Kit emblem relevant to this command.
        tone = R._mix(R.BG_TOP, R.BLUE, 0.073 if not self.light else 0.02)
        if R._THEME["bg_image"] is None:
            for y in range(254):
                d.line(
                    _px(0, y, WIDTH, y), fill=R._mix(tone, R.BG_TOP, 0.28 * (1 - y / 253)), width=S
                )
        else:
            R._translucent_fill(img, _px(0, 0, WIDTH, 254), R.BG_TOP, 0.84, 0)
        d.line(_px(0, 254, WIDTH, 254), fill=R.PANEL_LINE, width=S * 3)
        self._glyph(img, d, "diamond", PAD + 16, 254, 56, R.GOLD)
        glyph = "IconCommand" if self.variant == "help" else void_marks.glyph(self, title)
        self._glyph(img, d, glyph, WIDTH - 117, 128, 114, R.GOLD)
        for x, y in ((958, 45), (1151, 207), (998, 181), (873, 88), (762, 204), (1073, 33)):
            d.ellipse(_px(x - 2, y - 2, x + 2, y + 2), fill=R._mix(tone, R.INK_DIM, 0.55))
        note = "   ·   ".join(v for v in (self.caption, page) if v)
        for text, y, sizes, bold, color in (
            (title, 91 if note else 128, (73, 65, 57, 48, 42, 37, 33), True, R.INK),
            (note, 184, (41, 38, 34, 30, 27), False, R.INK_DIM),
        ):
            if not text:
                continue
            room = WIDTH - PAD - 232
            for size in sizes:
                face = self.font(size, bold)
                if self.width(text, face) <= room:
                    break
            else:
                text = R._fit_title(d, face, text, room * S)
            d.text(_px(PAD + 8, y), text, font=face, fill=color, anchor="lm")
