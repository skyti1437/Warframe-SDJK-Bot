"""Masthead and divider typography."""

import math
from functools import lru_cache

from .. import render as R
from ..card_render.labels import category
from .common import PAD, S, _center, _era, _panel, _px, icon


@lru_cache(maxsize=32)
def _ramp(start, end, dark, tint):
    """Merge adjacent equal-colour strokes of the title gradient."""
    bands = []
    step = end - start
    shift = (S - 1) // 2
    for x in range(start, end):
        color = R._mix(dark, tint, ((x - start) / step) ** 1.6)
        if not bands or color != bands[-1][1]:
            left = x * S - shift
            bands.append((left, color))
    return tuple(
        (
            (
                left,
                33 * S,
                (bands[n + 1][0] if n + 1 < len(bands) else end * S - shift) - 1,
                214 * S,
            ),
            color,
        )
        for n, (left, color) in enumerate(bands)
    )


@lru_cache(maxsize=16)
def _orbits(cx, cy):
    # Geometry only. No rendered text, font, account or palette survives here.
    paths = []
    for rx, ry, skew in ((141, 30, -0.3), (117, 55, 0.19)):
        pts = []
        for deg in range(0, 361, 4):
            angle = math.radians(deg)
            x = rx * math.cos(angle)
            pts.append(_px(cx + x, cy + ry * math.sin(angle) + skew * x))
        paths.append(tuple(pts))
    return tuple(paths)


def header(deck, image, d, title, page):
    # Leave the original background visible through the edges. No external
    # images, generated IDs, account details or random frame-to-frame noise.
    edge = deck.w - PAD
    accent = deck.accent
    dark = R._mix(R.BG_TOP, R.PANEL_BG, 0.66)
    tint = R._mix(R.PANEL_BG, accent, 0.14)
    box = (PAD, 32, edge, 215)
    _panel(image, d, box, dark, 24, R._mix(R.PANEL_BG, accent, 0.34))
    if not R._panel_translucent():
        # Meet the gradient at the cap's centre, inside the one-pixel outline.
        d.rounded_rectangle(_px(edge - 47, 33, edge - 1, 214), radius=23 * S, fill=tint)
        for rect, fill in _ramp(deck.w // 3, edge - 24, dark, tint):
            d.rectangle(rect, fill=fill)
    tx = PAD + 38
    pf = deck.font(22, True)
    chip = deck.width(page, pf) + 32 if page else 0
    limit = edge - 30 - tx
    kicker = category(deck.slug)
    kf = deck.font(22, True)
    start = tx + 40
    step = 2
    if deck.width(kicker, kf) + len(kicker) * step + chip + 64 > limit:
        step = 0
        kicker = R._fit_title(d, kf, kicker, (limit - chip - 64) * S)
    d.rounded_rectangle(_px(tx, 72, tx + 27, 78), radius=3 * S, fill=accent)
    end = start
    for ch in kicker:
        d.text(_px(end, 75), ch, font=kf, fill=accent, anchor="lm")
        end += deck.width(ch, kf) + step
    if page:
        left = end + 22
        d.rounded_rectangle(
            _px(left, 56, left + chip, 94), radius=12 * S, fill=R._mix(dark, accent, 0.16)
        )
        d.text(_px(left + chip / 2, 75), page, font=pf, fill=R.INK, anchor="mm")
        end = left + chip
    for size in (54, 50, 46, 42, 38, 34, 30, 28):
        tf = deck.font(size, True)
        if deck.width(title, tf) <= limit:
            break
    else:
        title = R._fit_title(d, tf, title, limit * S)
    d.text(_px(tx, 146), title, font=tf, fill=R.INK, anchor="lm")
    free = edge - max(end, tx + deck.width(title, tf))
    name = deck.icon
    if deck.slug == "VOID RELICS":
        name = _era(title)[0]
    if free >= 344:
        _orbit(deck, image, d, edge - 166, 123, name, free)
    elif free >= 123:
        icon(image, name, edge - 70, 123, 70, accent)


def _orbit(deck, image, d, cx, cy, name, free):
    a = deck.accent
    line = R._mix(R.PANEL_BG, a, 0.45)
    faint = R._mix(R.PANEL_BG, a, 0.25)
    for rad in (61, 73, 84):
        d.arc(
            _px(cx - rad, cy - rad, cx + rad, cy + rad),
            197 if rad == 84 else 0,
            351 if rad == 84 else 360,
            fill=faint if rad != 73 else line,
            width=S,
        )
    for pts, color in zip(_orbits(cx, cy), (line, faint), strict=True):
        d.line(pts, fill=color, width=S)
    for i in range(34):
        dx = ((i * 97) % 431) - 296
        dy = ((i * 59) % 144) - 72
        if dx < 192 - free or dx * dx + dy * dy < 76**2:
            continue
        ink = (faint, line, R.GOLD_DIM, R.INK_DIM)[i % 4]
        x, y = cx + dx, cy + dy
        if i % 7 == 0:
            d.line(_px(x - 4, y, x + 4, y), fill=ink, width=S)
            d.line(_px(x, y - 4, x, y + 4), fill=ink, width=S)
        else:
            d.ellipse(_px(x - 1, y - 1, x + 1, y + 1), fill=ink)
    for x, y, r, c in (
        (-141, 42, 3, a),
        (141, -42, 4, R.GOLD_BRIGHT),
        (-66, -31, 2.5, a),
        (64, 34, 3, R.INK),
    ):
        d.ellipse(_px(cx + x - r, cy + y - r, cx + x + r, cy + y + r), fill=c)
    d.ellipse(
        _px(cx - 60, cy - 60, cx + 60, cy + 60),
        fill=R._mix(R.BG_TOP, a, 0.10),
        outline=faint,
        width=2 * S,
    )
    icon(image, name, cx, cy, 80, R._mix(a, R.INK, 0.46))


def section(deck, d, text, cy, cont, font, start, end):
    yc = cy / S
    a = deck.accent
    if not cont:
        d.rounded_rectangle(_px(PAD + 2, yc - 12, PAD + 9, yc + 12), radius=3 * S, fill=a)
        d.rounded_rectangle(
            _px(PAD + 14, yc - 6, PAD + 18, yc + 6), radius=2 * S, fill=R._mix(a, R.PANEL_BG, 0.4)
        )
    xe = deck.renderer._draw_tokens(d, text, start, _center(d, font, yc), font, R.INK, end)
    if xe < end - 60 * S:
        d.line(_px(xe / S + 22, yc, deck.w - PAD, yc), fill=R.PANEL_LINE, width=S)
