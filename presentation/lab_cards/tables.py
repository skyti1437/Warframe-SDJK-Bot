"""Measured table geometry and lower contrast content backgrounds."""

import re

from .. import render as R
from ..card_render.labels import slot_symbol
from . import listings
from .common import _MARKET, PAD, S, _era, _panel, _px, icon


def panels(deck, image, d, layout, blocks, by):
    by /= S
    groups = {}
    for item in layout:
        groups.setdefault(item[-1], []).append(item)
    result = set()
    for n, (kind, start, end) in enumerate(blocks):
        if kind in {"none", "atlas"}:
            continue
        x2 = deck.w - PAD
        box = (PAD, by + start, x2, by + end)
        items = groups[n]
        if kind != "body":
            warning = kind == "warn"
            fill = R.WARN_BG if warning else R.NOTE_BG
            ink = R.WARN_BAR if warning else R.NOTE_BAR
            _panel(image, d, box, fill, 15)
            cx, cy = PAD + 25, by + items[0][1] + items[0][2] / 2
            d.ellipse(_px(cx - 11, cy - 11, cx + 11, cy + 11), outline=ink, width=2 * S)
            if warning:
                d.line(_px(cx, cy - 6, cx, cy + 1), fill=ink, width=2 * S)
                cy += 5
            else:
                d.line(_px(cx, cy - 1, cx, cy + 6), fill=ink, width=2 * S)
                cy -= 5
            d.ellipse(_px(cx - 1.4, cy - 1.4, cx + 1.4, cy + 1.4), fill=ink)
            continue
        _panel(image, d, box, R.PANEL_BG, 18)
        if any(it[0].get("cells") for it in items):
            result.add(n)
        prior = None
        for i, (r, offset, bh, total, _) in enumerate(items):
            y = by + offset
            yc = y + bh / 2
            cells = r.get("cells") or []
            if r.get("thead"):
                _panel(
                    image,
                    d,
                    (PAD + 9, y - 4, x2 - 9, y + total),
                    R._mix(R.PANEL_BG, deck.accent, 0.105),
                    10,
                )
                prior = None
                continue
            if r.get("cont"):
                continue
            if i and not items[i - 1][0].get("thead"):
                d.line(
                    _px(PAD + 29, y, x2 - 23, y),
                    fill=R._mix(R.PANEL_BG, R.PANEL_LINE, 0.65),
                    width=S,
                )
            if r.get("progress") is not None:
                listings.bar(deck, d, r["progress"], y + total - 10)
            if not cells:
                continue
            label = cells[0].strip(" []")
            if (
                deck.slug in {"VOID FISSURES", "VOID STORMS", "RELIC CRACKING"}
                or deck.variant == "farming"
            ) and cells[0].startswith("["):
                name, a = _era(label)
                if prior is not None and prior != label:
                    d.line(_px(PAD + 12, y, x2 - 12, y), fill=R._mix(R.PANEL_BG, a, 0.48), width=S)
                icon(image, name, PAD + 29, yc, 30, a)
                prior = label
            elif deck.variant == "relic_rewards":
                slot_symbol(d, label, (PAD + 29) * S, yc * S)
            elif deck.variant in _MARKET and r.get("table_columns"):
                d.rounded_rectangle(
                    _px(PAD + 17, y + 9, PAD + 23, y + total - 9), radius=3 * S, fill=R.TEAL
                )
            elif deck.variant == "farming" or deck.slug in {"PART SOURCES", "PRIME VAULT"}:
                candidates = (
                    cells[:2]
                    if deck.variant == "farming" or deck.slug == "PRIME VAULT"
                    else cells[:1]
                )
                for candidate in candidates:
                    # An era label must start a relic code, not an item name.
                    if not re.fullmatch(
                        r"(?:古[纪紀]|前[纪紀]|中[纪紀]|[后後][纪紀]|Lith|Meso|Neo|Axi)\s*[A-Z][0-9]+(?:\s*(?:遗物|遺物|Relic))?",
                        candidate,
                    ):
                        continue
                    name, a = _era(candidate)
                    if name != "IconRelic":
                        icon(image, name, PAD + 29, yc, 29, a)
                        break
    return result


def tier(deck, image, d, top, bottom, heading):
    """同一档位共享内边距和一行底色，任务标题与奖励有明确分界。"""
    x1 = deck.w - PAD
    _panel(image, d, (PAD, top, x1, bottom), R.PANEL_BG, 18, R.PANEL_LINE)
    if bottom - top > heading + 20:
        _panel(
            image,
            d,
            (PAD + 8, top + 6, x1 - 8, top + heading + 6),
            R._mix(R.PANEL_BG, deck.accent, 0.075),
            12,
        )
    d.rounded_rectangle(
        _px(PAD + 22, top + 19, PAD + 28, top + heading - 4), radius=3 * S, fill=deck.accent
    )
