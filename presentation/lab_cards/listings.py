"""以商品名为主轴。只有字段完整且放得下时，才将右侧数值独立对齐。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .. import render as R
from .common import PAD, S, _panel, _px

ROTATIONS = {"TENET ROTATION", "CODA ROTATION"}
VALUE_LISTS = ROTATIONS | {"STEEL ESSENCE SHOP"}
_BONUS = re.compile(r"(.+?)\s+([0-9]+(?:\.[0-9]+)?%)")
_PRICE = re.compile(r"[0-9]+\s*(?:精华|精華|Essence)")
_PERCENT = re.compile(r"(?<![\d.+−-])(\d{1,3}(?:\.\d+)?)%")


@dataclass(frozen=True, slots=True)
class Offer:
    name: str
    field: str
    value: str
    size: int


def offer(deck, row):
    cells = row.get("cells")
    if deck.slug not in VALUE_LISTS or not cells or len(cells) != 2 or row.get("thead"):
        return None
    if row["kind"] != "normal" or any(
        row.get(key)
        for key in (
            "cont",
            "timer",
            "level",
            "table_columns",
            "build_columns",
            "indent",
            "_extra_h",
            "icon",
        )
    ):
        return None
    name, value = cells
    field = ""
    if deck.slug in ROTATIONS:
        if m := _BONUS.fullmatch(value):
            field, value = m.groups()
        elif not value or any(ch.isnumeric() for ch in value):
            return None
    elif not _PRICE.fullmatch(value):
        return None
    # Conservative width check includes both paddings, the gap and the value chip.
    need = deck.width(name, deck.font(R.FS_BODY)) + deck.width(field, deck.font(26)) + 160
    for size in (31, 28, 26):
        if need + deck.width(value, deck.font(size, True)) <= deck.content:
            return Offer(name, field, value, size)
    return None


# Only the rotation's explicit bonus column carries element colour. Resolve
# slots at draw time so an operator's palette change is immediately visible.
_BONUS_INKS = {
    label: role
    for role, labels in (
        ("AMBER", ("火焰", "heat")),
        ("CYAN", ("冰冻", "冰凍", "cold")),
        ("GREEN", ("毒素", "toxin")),
        ("VIOLET", ("电击", "電擊", "electricity")),
        ("BLUE", ("磁力", "magnetic")),
        ("TEAL", ("辐射", "輻射", "radiation")),
        ("STEEL", ("冲击", "衝擊", "impact")),
    )
    for label in labels
}


def bonus_ink(label):
    return getattr(R, _BONUS_INKS.get(label.strip().casefold(), "INK_DIM"))


def draw(deck, image, d, info, y):
    x1 = deck.w - PAD - 30
    face = deck.font(info.size, True)
    left = x1 - deck.width(info.value, face) - 32
    amount = info.field or deck.slug not in ROTATIONS
    ink = R.GOLD_BRIGHT if amount else R.INK_DIM
    _panel(image, d, (left, y - 22, x1, y + 22), R._mix(R.PANEL_BG, ink, 0.085), 12)
    end = left - 20
    if info.field:
        field_font = deck.font(26)
        deck.literal(
            d,
            info.field,
            end - deck.width(info.field, field_font),
            y,
            field_font,
            bonus_ink(info.field),
            end,
        )
        end -= deck.width(info.field, field_font) + 14
    deck.literal(d, info.name, PAD + 36, y, deck.font(R.FS_BODY), R.INK, end)
    deck.literal(d, info.value, left + 16, y, face, ink, x1 - 12)


def progress(slug, cells):
    """只用明确的双方进度或建造进度，不把奖励、阈值、过期备注当成进度。"""
    if slug == "INVASIONS" and len(cells) == 3:
        values = _PERCENT.findall(cells[1])
        if len(values) == 2:
            left, right = map(float, values)
            if 0 <= left <= 100 and 0 <= right <= 100 and abs(left + right - 100) < 0.11:
                return left / 100
    if slug == "CONSTRUCTION" and len(cells) == 4:
        match = _PERCENT.fullmatch(cells[2])
        if match and float(match[1]) <= 100:
            return float(match[1]) / 100
    return None


def bar(deck, d, ratio, y):
    x0 = PAD + 39
    x1 = deck.w - PAD - 38
    end = x0 + round(ratio * (x1 - x0))
    track = R._mix(R.PANEL_BG, R.GOLD, 0.8) if deck.slug == "INVASIONS" else R.PANEL_LINE
    d.rounded_rectangle(_px(x0, y - 3, x1, y + 3), radius=3 * S, fill=track)
    if end > x0:
        d.rounded_rectangle(_px(x0, y - 3, end, y + 3), radius=3 * S, fill=R.CYAN)
    if x0 + 3 < end < x1 - 3:
        d.line(_px(end, y - 5, end, y + 5), fill=R.PANEL_BG, width=4 * S)
