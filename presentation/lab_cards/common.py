"""Atlas layout. Share source data, locales and token colors with render.

Geometry is in final pixels until the last draw call. The opaque, downsampled
output and the TC glyph guard follow the same path as the standard layout.
"""

from __future__ import annotations

import re
from functools import lru_cache
from io import BytesIO
from ..resources import current

from PIL import Image

from .. import render as R, workshop
from ..card_render.labels import era_color

S = R.SS
PAD = 42
GUTTER = 14

# Menu Categories, Digital Extremes Fan Kit. Only static names from this
# table reach the filesystem. Text is always drawn even without the graphics.
_ICON_GROUPS = {
    "IconCommand": ("COMMAND CODEX", "NEWS FEED", "SYSTEM STATUS"),
    "IconFavorite": ("SUBSCRIBE CODEX",),
    "IconLimitedTime": (
        "TODAY",
        "TIMERS OVERVIEW",
        "OPEN WORLD CYCLES",
        "1999 CALENDAR",
        "ARBITRATION SCHEDULE",
    ),
    "IconMods": ("MOD SEARCH",),
    "IconRivenMod": (
        "RIVEN AUCTIONS",
        "RIVEN LISTINGS",
        "RIVEN ANALYSIS",
        "RIVEN DISPOSITION",
        "RIVEN TRAITS",
        "RIVEN SPLICING",
        "RIVEN RANGES",
    ),
    "IconPurchase": (
        "WARFRAME.MARKET",
        "PRICE TREND",
        "PRICE RANKINGS",
        "RIVEN TRENDS",
        "LICH AUCTIONS",
        "LICH LISTINGS",
        "DAILY DEALS",
    ),
    "IconRelic": ("VOID FISSURES", "VOID RELICS", "RELIC CRACKING", "VOID STORMS"),
    "IconPrimeParts": (
        "PRIME PARTS",
        "DROP TABLES",
        "PART SOURCES",
        "DUCAT DIRECTORY",
        "PRIME VAULT",
        "VOID TRADER",
    ),
    "IconTactical": (
        "CHECKLIST",
        "SORTIE",
        "ARCHON HUNT",
        "CONCLAVE",
        "STEEL PATH",
        "INVASIONS",
        "ALERTS",
        "SYNDICATE BOUNTIES",
    ),
    "IconLab": ("DEEP ARCHIMEDEA", "TEMPORAL ARCHIMEDEA", "VALENCE FUSION"),
    "IconBlueprint": ("BUILD RECOMMENDATIONS", "LOADOUT SCAN", "CONSTRUCTION"),
    "IconGift": (
        "CLAN REWARDS",
        "STORE BUNDLES",
        "STEEL ESSENCE SHOP",
        "PALLADINO SHOP",
        "ACRITHIS",
        "NATAHGASA",
        "LIVE EVENTS",
    ),
    "QuestPickerActive": ("NIGHTWAVE", "SIMARIS TARGETS", "DESCENDIA"),
    "IconGear": ("MASTERY", "INCARNON ROTATION", "TENET ROTATION", "CODA ROTATION"),
}
_ICONS = {slug: name for name, group in _ICON_GROUPS.items() for slug in group}
_ERAS = (
    ("IconRelicLith", ("古纪", "古紀", "Lith")),
    ("IconRelicMeso", ("前纪", "前紀", "Meso")),
    ("IconRelicNeo", ("中纪", "中紀", "Neo")),
    ("IconRelicAxi", ("后纪", "後紀", "Axi")),
    ("RequiemRelicIcon", ("安魂", "鎮魂", "Requiem")),
)
_MARKET = {"market", "auctions"}


@lru_cache(maxsize=48)
def _mask(name, px, skin):
    try:
        if skin is None or not (raw := skin.icon("menu", name)):
            return None
        with Image.open(BytesIO(raw)) as source:
            if source.size not in {(256, 256), (512, 512)} or source.mode != "RGBA":
                return None
            mask = source.getchannel("A")
            mask = mask.crop(mask.getbbox())
            mask.thumbnail((px, px), Image.Resampling.LANCZOS)
            return mask
    except (OSError, ValueError):
        return None


def icon(image, name, x, y, size, ink):
    mask = _mask(name, int(size * S), current())
    if mask is None:
        return
    w, h = mask.size
    a, b = round(x * S - w / 2), round(y * S - h / 2)
    image.paste(ink, (a, b, a + w, b + h), mask)


def _px(*coords):
    return tuple(round(n * S) for n in coords)


def _panel(image, d, box, color, radius=18, edge=None):
    rect = _px(*box)
    if R._panel_translucent():
        R._translucent_fill(image, rect, color, R._THEME["panel_alpha"], radius * S)
        color = None
    if color is not None or edge is not None:
        d.rounded_rectangle(rect, radius=radius * S, fill=color, outline=edge, width=S)


def _row(visual, height, items):
    if visual in {"strip", "stats", "clocks", "guide", "route"}:
        height += workshop.current().gaps[1] - 14
    return {"kind": "atlas", "text": "", "visual": visual, "height": height, "items": items}


def _era(label):
    for name, terms in _ERAS:
        if any(re.search(r"(?<![a-zA-Z])" + word + r"(?![a-zA-Z])", label) for word in terms):
            return name, era_color(terms[0])
    return "IconRelic", R.TEAL


def _center(d, font, yc):
    bb = d.textbbox((0, 0), "国Ag", font=font, anchor="la")
    return yc * S - (bb[1] + bb[3]) / 2


class Canvas:
    def __init__(self, renderer, fonts, width, slug, accent, semantic, measure):
        self.renderer = renderer
        self.fonts = fonts
        self.w = width
        self.content = width - 2 * PAD
        self.semantic = semantic
        self.variant = getattr(semantic, "variant", "")
        self.slug = slug
        self.accent = accent
        self.measure = measure
        self.icon = _ICONS.get(slug, "IconRelatedItems")
        if self.variant == "farming":
            self.icon = "IconMaterials"
        elif self.variant == "bundles":
            self.icon = "IconGift"

    def font(self, size, bold=False):
        return self.fonts.get("bold" if bold else "regular", size)

    def width(self, text, font):
        return R._inline_width(self.measure, font, text) / S

    def tokens(self, d, text, x, y, font, color, edge):
        return self.renderer._draw_tokens(
            d, text, x * S, _center(d, font, y), font, color, edge * S
        )

    def wrap(self, text, font, width):
        return self.renderer._wrap(text, font, width, strict=True, prose=True, trim_edges=False)

    def literal(self, d, text, x, y, font, color, edge):
        return self.renderer._draw_tokens(
            d, text, x * S, _center(d, font, y), font, color, edge * S, literal=True
        )
