"""Category marks for the opt-in layout. Scale the original Fan Kit silhouettes to one grid."""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from ..resources import current

from PIL import Image

from .. import render as R
from .common import _ICONS, S, _era, _px

_THEMES = {
    "VOID STORMS": "IconRailjack",
    "TENET ROTATION": "IconTenets",
    "LICH LISTINGS": "IconKuvaLichTraded",
    "LICH AUCTIONS": "IconKuvaLichTraded",
    "SIMARIS TARGETS": "IconSimaris",
    "VALENCE FUSION": "IconFusion",
    "DAMAGE CALCULATOR": "IconWeapons",
    "CALCULATOR": "IconWeapons",
    "DEEP ARCHIMEDEA": "IconBuild",
    "TEMPORAL ARCHIMEDEA": "IconBuild",
    "ITEM SEARCH": "IconCephalon",
    "SYSTEM STATUS": "IconEnergy",
}
WORLDS = {
    "夜灵平野": "IconCetusElder",
    "夜靈平野": "IconCetusElder",
    "Plains of Eidolon": "IconCetusElder",
    "奥布山谷": "IconSolaris",
    "奧布山谷": "IconSolaris",
    "Orb Vallis": "IconSolaris",
    "魔胎之境": "IconEntrati",
    "Cambion Drift": "IconEntrati",
}
_FACTIONS = frozenset({"IconCorpus", "IconInfested", "IconGrineer", "IconOrokinOn"})
_MORE = frozenset((*_THEMES.values(), *WORLDS.values()))
_ORIGINAL = frozenset(_ICONS.values()) | {
    "IconRelatedItems",
    "IconRelicLith",
    "IconRelicMeso",
    "IconRelicNeo",
    "IconRelicAxi",
    "RequiemRelicIcon",
}


def glyph(deck, title):
    if deck.slug == "VOID RELICS":
        return _era(title)[0]
    return _THEMES.get(deck.slug, deck.icon)


@lru_cache(maxsize=128)
def _silhouette(key, px, skin):
    if key not in _ORIGINAL | _MORE | _FACTIONS:
        return None
    folder = "factions" if key in _FACTIONS else "void_icons" if key in _MORE else "menu"
    try:
        if skin is None or not (raw := skin.icon(folder, key)):
            return None
        with Image.open(BytesIO(raw)) as src:
            a = src.convert("RGBA").getchannel("A")
            bounds = a.getbbox()
            if not bounds:
                return None
            tight = a.crop(bounds)
            # A common visible box and a small optical correction for very dense silhouettes.
            coverage = sum(i * n for i, n in enumerate(tight.histogram())) / (
                255 * tight.width * tight.height
            )
            optical = min(1.04, max(0.93, 1 + (0.42 - coverage) * 0.19))
            k = px * optical / max(tight.size)
            return tight.resize(
                (max(1, round(tight.width * k)), max(1, round(tight.height * k))),
                Image.Resampling.LANCZOS,
            )
    except (OSError, ValueError):
        return None


def paint(image, key, x, y, size, color):
    shape = _silhouette(key, round(S * size), current())
    if shape is None:
        return
    w, h = shape.size
    x0, y0 = round(x * S - 0.5 * w), round(y * S - 0.5 * h)
    image.paste(color, (x0, y0, x0 + w, y0 + h), shape)


def _wings(d, x, y, unit):
    """Independent gilded accents. Leave a clear margin around the original mask."""
    ink = R._mix(R.GOLD, R.BG_TOP, 0.43)
    soft = R._mix(R.GOLD, R.BG_TOP, 0.70)
    bright = R._mix(R.GOLD_BRIGHT, R.INK, 0.18)
    gold = R._mix(R.GOLD, R.BG_TOP, 0.14)

    def curve(a, b, c):
        return [
            tuple(
                (1 - u / 20) ** 2 * p + 2 * (1 - u / 20) * (u / 20) * q + (u / 20) ** 2 * r
                for p, q, r in zip(a, b, c, strict=True)
            )
            for u in range(21)
        ]

    for side in (-1, 1):

        def points(pts, side=side):
            return [_px(x + side * u * unit * 0.01, y + v * unit * 0.01) for u, v in pts]

        outer = curve((19, 61), (57, 47), (89, -49))
        inner = curve((19, 61), (64, 48), (89, -49))
        d.polygon(points(outer + inner[::-1]), fill=ink)
        d.polygon(
            points(curve((83, -30), (83, -6), (60, 26)) + curve((60, 26), (75, -7), (83, -30))),
            fill=gold,
        )
        d.line(points(curve((47, 54), (78, 38), (103, -19))), fill=soft, width=S)
        d.polygon(points([(47, 54), (72, 30), (65, 41)]), fill=bright)
        d.polygon(points([(0, 71), (21, 62), (0, 66)]), fill=ink)


def heading(image, d, deck, title, right, free):
    if free < 116:
        return
    unit = min(110, max(82, deck.w * 0.079), free - 23)
    wings = free >= 2.1 * unit + 24
    x = right - min(free / 2, 1.3 * unit if wings else 0.68 * unit)
    y = 94 if wings else 102
    if wings:
        _wings(d, x, y, unit)
    paint(image, glyph(deck, title), x, y, unit, R._mix(R.GOLD_BRIGHT, R.INK, 0.18))
