"""Card layouts share assets but never write each other's colours."""

from __future__ import annotations

LAYOUTS = ("atlas", "classic", "void", "prism")
DEFAULT_PRESET = {
    "atlas": {"key": "starsea", "name": "星海（默认）", "colors": {}},
    "prism": {"key": "navy", "name": "深空蓝（默认）", "colors": {}},
    "void": {"key": "starlight", "name": "星辉（默认）", "colors": {}},
    "classic": {"key": "orokin", "name": "奥罗金（默认）", "colors": {}},
}

# RGB values from the pinned v1.4.7 renderer. Derived tones also need the
# original values. Approximating them by applying a custom preset loses the
# bronze frame, the warm footer, and the dark gradient of the original.
OROKIN = {
    "BG_TOP": (12, 15, 22),
    "BG_BOT": (9, 11, 17),
    "GOLD": (212, 176, 106),
    "GOLD_BRIGHT": (240, 215, 154),
    "GOLD_DIM": (122, 100, 62),
    "INK": (236, 232, 222),
    "INK_DIM": (168, 176, 190),
    "INK_FAINT": (132, 140, 154),
    "TIME_DIM": (170, 148, 106),
    "VIOLET": (180, 143, 232),
    "RED": (216, 100, 88),
    "TEAL": (88, 184, 168),
    "PANEL_BG": (19, 24, 35),
    "PANEL_ALT": (24, 30, 43),
    "PANEL_LINE": (52, 47, 38),
    "HAIR": (40, 44, 54),
    "NOTE_BG": (15, 19, 28),
    "NOTE_BAR": (92, 80, 56),
    "FACTION_COLOR": (176, 182, 194),
    "TIER_FRAME_FILL": (23, 27, 37),
    "TIER_FRAME_LINE": (74, 64, 46),
}


VOID = {
    "BG_TOP": (15, 25, 40),
    "BG_BOT": (7, 13, 22),
    "PANEL_BG": (18, 30, 46),
    "PANEL_ALT": (24, 39, 57),
    "PANEL_LINE": (49, 68, 85),
    "GOLD": (231, 199, 146),
    "GOLD_BRIGHT": (249, 223, 177),
    "GOLD_DIM": (144, 121, 86),
    "INK": (246, 244, 239),
    "INK_DIM": (187, 204, 220),
    "INK_FAINT": (157, 175, 192),
    "TEAL": (133, 220, 209),
    "AMBER": (255, 218, 169),
    "HAIR": (47, 66, 86),
    "NOTE_BG": (21, 33, 48),
    "NOTE_BAR": (122, 151, 177),
}


PRISM = {
    "BG_TOP": (11, 19, 32),
    "BG_BOT": (9, 16, 28),
    "PANEL_BG": (15, 26, 42),
    "PANEL_ALT": (19, 32, 51),
    "PANEL_LINE": (42, 59, 81),
    "GOLD": (234, 199, 142),
    "GOLD_BRIGHT": (246, 211, 147),
    "INK": (233, 239, 249),
    "INK_DIM": (188, 204, 225),
    "INK_FAINT": (166, 184, 206),
    "RED": (255, 153, 123),
    "AMBER": (255, 194, 137),
    "BLUE": (159, 207, 253),
    "VIOLET": (211, 179, 239),
    "TEAL": (146, 212, 211),
    "HAIR": (39, 55, 75),
    "NOTE_BG": (17, 28, 44),
}


def overrides(theme):
    """Old saves only contain explicitly changed slots. Split them on first save."""
    source = theme if isinstance(theme, dict) else {}
    atlas = source.get("colors") or {}
    classic = source.get("classic_colors", atlas)
    void = source.get("void_colors")
    prism = source.get("prism_colors")
    return {
        "atlas": dict(atlas) if isinstance(atlas, dict) else {},
        "classic": dict(classic) if isinstance(classic, dict) else {},
        "prism": dict(prism) if isinstance(prism, dict) else {},
        "void": dict(void) if isinstance(void, dict) else {},
    }
