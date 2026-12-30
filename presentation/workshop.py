"""Portable, inert card preferences. No executable templates, paths or image bytes."""

from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace

PARTS = ("world", "daily", "weekly", "other")
TINTS = ("bg", "accent", "ink")
COLOR_KEYS = frozenset(
    (
        *TINTS,
        "highlight",
        "ink_dim",
        "panel",
        "line",
        "warn",
        "cyan",
        "violet",
        "red",
        "green",
        "amber",
        "blue",
        "magenta",
        "teal",
        "steel",
        "blueprint",
        "rarity_gold",
        "rarity_silver",
        "rarity_bronze",
    )
)
_DEFAULT_ORDER = tuple(PARTS)
_SIGNATURE = re.compile(r"[\w\u3400-\u9fff\u3040-\u30ff· .\-]{0,16}", re.UNICODE)


@dataclass(frozen=True, slots=True)
class Style:
    density: str = "standard"
    extension: str = "inherit"
    order: tuple[str, ...] = _DEFAULT_ORDER
    signature: str = ""
    badge: bool = True
    colors: tuple[tuple[str, str], ...] = ()

    @classmethod
    def parse(cls, obj):
        if not isinstance(obj, dict) or set(obj) - {
            "density",
            "extension",
            "order",
            "signature",
            "badge",
            "colors",
        }:
            raise ValueError("Invalid style")
        density = obj.get("density", "standard")
        extension = obj.get("extension", "inherit")
        order = obj.get("order", list(PARTS))
        signature = obj.get("signature", "")
        badge = obj.get("badge", True)
        colors = obj.get("colors", {})
        if (
            type(density) is not str
            or density not in ("compact", "standard", "relaxed")
            or type(extension) is not str
            or extension not in ("inherit", "theme", "tint", "contour")
            or type(order) is not list
            or len(order) != len(PARTS)
            or not all(type(x) is str for x in order)
            or set(order) != set(PARTS)
            or type(signature) is not str
            or not _SIGNATURE.fullmatch(signature)
            or type(badge) is not bool
            or not isinstance(colors, dict)
            or set(colors) - COLOR_KEYS
            or any(
                not isinstance(v, str) or not re.fullmatch("#[0-9a-fA-F]{6}", v)
                for v in colors.values()
            )
        ):
            raise ValueError("Invalid style fields")
        return cls(
            density,
            extension,
            tuple(order),
            signature.strip(),
            badge,
            tuple(sorted(colors.items())),
        )

    def document(self, *, signature=True):
        return dict(
            density=self.density,
            extension=self.extension,
            order=list(self.order),
            signature=self.signature if signature else "",
            badge=self.badge,
            colors=dict(self.colors),
        )

    @property
    def gaps(self):
        return {"compact": (6, 8), "standard": (10, 14), "relaxed": (15, 22)}[self.density]

    def compression(self, count):
        if self.density == "compact":
            return 6
        if self.density == "relaxed" and count <= 40:
            return -5
        return 6 if count > 40 else 0


DEFAULT = Style()
_style = ContextVar("sdjk_card_style", default=DEFAULT)


def current() -> Style:
    return _style.get()


@contextmanager
def using(style: Style):
    token = _style.set(style)
    try:
        yield
    finally:
        _style.reset(token)


def arrange(request, style: Style):
    """Move only complete known timer sections. Never renumber tasks, trade rows or routes."""
    if style.order == PARTS or not request.lines:
        return request
    if "." in __package__:
        from ..core import formatters as fmt
        from ..core.ui_messages import ui
    else:
        from core import formatters as fmt
        from core.ui_messages import ui
    if request.title != ui("timers.title") or request.semantic is not None:
        return request
    cn, en, tc = fmt._TIMER_SECTIONS, fmt._TIMER_SECTIONS_EN, fmt._TC_TIMER_SECTIONS
    mapping = {
        name: k
        for k, (_, a), (_, b), (_, c) in zip(PARTS, cn, en, tc, strict=True)
        for name in (a, b, ui(c))
    }
    chunks = {}
    key = None
    tail = []
    for line in request.lines:
        if line.startswith("※"):
            tail.append(line)
        elif tail:
            return request
        elif line in mapping:
            key = mapping[line]
            if key in chunks:
                return request
            chunks[key] = [line]
        elif key is None or line.startswith("◆"):
            return request
        else:
            chunks[key].append(line)
    lines = [line for name in style.order for line in chunks.get(name, ())] + tail
    if len(lines) != len(request.lines):
        return request
    return replace(request, lines=tuple(lines))


def mark(original, draw, font, available, measure):
    signature = current().signature
    if not signature:
        return original
    sep = " · "
    if measure(draw, font, signature + sep + original) <= available:
        return signature + sep + original
    while signature:
        value = signature + "…" + sep + original
        if measure(draw, font, value) <= available:
            return value
        signature = signature[:-1]
    return original


def backdrop(canvas, settings):
    """Shared adaptive painter; when no override is set preserve each layout's own crop."""
    if current().extension == "inherit":
        return None
    from . import render

    return render._with_bg_image(
        canvas,
        settings["bg_image"],
        settings["bg_dim"],
        "adaptive",
        settings["bg_pos"],
        settings["bg_scale"],
        settings.get("bg_focus"),
        current().extension,
    )
