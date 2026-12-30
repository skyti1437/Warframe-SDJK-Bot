"""卡片中有确定含义的列与图例。绘制时读取当前配色，不改变指令文本。"""

from __future__ import annotations

import re

from .. import card_topics
from .. import render as R

# 同一个颜色只承担同一个分类任务。物品的杜卡德档位与掉落稀有度是两件事。
_RANKS = (
    ("普通", "常见", "常見", "Common"),
    ("罕见", "罕見", "Uncommon"),
    ("稀有", "Rare"),
    ("传说", "傳說", "Legendary"),
)
_RANK = {word: i for i, names in enumerate(_RANKS) for word in names}
_ERA = re.compile(
    r"(古[纪紀]|前[纪紀]|中[纪紀]|[后後][纪紀]|安魂|鎮魂|Lith|Meso|Neo|Axi|Requiem)"
    r"\s*(?:[A-Z]\d+|[IV]+)(?:\s*(?:遗物|遺物|Relic))?"
)
_RELICS = {"PART SOURCES", "FARMING PLAN", "VOID RELICS"}
_SHOPS = {"PALLADINO SHOP", "ACRITHIS", "NATAHGASA", "STEEL ESSENCE SHOP"}
_SLOT_WORDS = ("槽位", "槽", " slot")
_KIND = {
    "钢铁": "shield",
    "鋼韌": "shield",
    "鋼韌之道": "shield",
    "Steel Path": "shield",
    "九重天": "storm",
    "虛空風暴": "storm",
    "Void Storms": "storm",
    "速刷": "quick",
    "快速": "quick",
    "Quick": "quick",
    "无尽": "endless",
    "無盡": "endless",
    "Endless": "endless",
    "精英": "elite",
    "菁英": "elite",
    "Elite": "elite",
}


def category(slug, lang=None):
    return card_topics.for_theme(slug, lang or R.i18n.current_lang()) or R.CARD_BRAND


def section_color(slug, default):
    # 只给星图版的通用金色栏目分组，保留传入的专用配色。
    if default != R.GOLD:
        return default
    return {
        "riven": R.VIOLET,
        "market": R.CYAN,
        "build": R.STEEL,
        "rotation": R.GREEN,
        "guide": R.TEAL,
    }.get(card_topics.topic(slug), default)


def faction_color(text):
    if text in {"Corpus", "CORPUS"}:
        return R.STEEL
    if text in {"Grineer", "GRINEER"}:
        return R.AMBER
    if text in {"Infested", "Infestation", "感染体", "感染者", "Infested 生物"}:
        return R.VIOLET
    if text in {"Corrupted", "Orokin", "堕落者", "墮落者", "奥罗金", "Orokin 帝國"}:
        return R.GOLD_BRIGHT
    return R.FACTION_COLOR


def rank_color(rank):
    return (R.INK_DIM, R.CYAN, R.GOLD_BRIGHT, R.VIOLET)[rank]


def era_color(text):
    key = R._CHIP_ALIASES_TC.get(text, text)
    if key in {"全能", "万灵", "Omnia"}:
        return R.TEAL
    return R.TIER_COLOR.get(key, R.TEAL)


def rarity(text):
    for suffix in _SLOT_WORDS:
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    return _RANK.get(text)


def _mark(d, kind, x, y, ink):
    """约 18px 的模式符号，居中绘制，文字始终保留。"""

    def p(a, b):
        return round(x + a * R.SS), round(y + b * R.SS)

    def stroke(*points):
        d.line([p(*xy) for xy in points], width=2 * R.SS, fill=ink, joint="curve")

    if kind == "shield":
        stroke((0, -9), (8, -6), (7, 2), (4, 6), (0, 9), (-4, 6), (-7, 2), (-8, -6), (0, -9))
        stroke((0, -5), (0, 5))
    elif kind == "quick":
        for a in (-8, 0):
            stroke((a, -7), (a + 7, 0), (a, 7))
    elif kind == "endless":
        stroke(
            (-4, -5),
            (4, 5),
            (7, 5),
            (10, 2),
            (10, -2),
            (7, -5),
            (4, -5),
            (-4, 5),
            (-7, 5),
            (-10, 2),
            (-10, -2),
            (-7, -5),
            (-4, -5),
        )
    elif kind == "storm":
        d.polygon([p(0, -10), p(9, 7), p(0, 3), p(-9, 7)], fill=ink)
    elif kind == "elite":
        d.polygon([p(-9, -5), p(-4, -1), p(0, -9), p(4, -1), p(9, -5), p(7, 4), p(-7, 4)], fill=ink)
        stroke((-6, 7), (6, 7))


def _gem(d, x, y, rank, ink=None):
    """用轮廓和切面区分奖励等级，缩放或灰度显示时也容易辨认。"""
    ink = ink or rank_color(rank)
    shade = R._mix(ink, R.PANEL_BG, 0.43)
    light = R._mix(ink, R.INK, 0.35)

    def shape(color, *pairs):
        d.polygon([(round(x + a * R.SS), round(y + b * R.SS)) for a, b in pairs], fill=color)

    if rank == 0:
        shape(shade, (0, -9), (8, 0), (0, 9), (-8, 0))
        shape(ink, (0, -9), (0, 9), (-8, 0))
    elif rank == 1:
        shape(shade, (0, -12), (9, -4), (9, 4), (0, 12), (-9, 4), (-9, -4))
        shape(ink, (0, -12), (9, -4), (0, 1), (-9, -4))
        shape(light, (0, 1), (-9, -4), (-9, 4), (0, 12))
    elif rank == 3:
        # 传说级是六角星，普通遗物奖励只使用前三档。
        shape(
            shade,
            (0, -15),
            (4, -7),
            (13, -7),
            (9, 0),
            (13, 7),
            (4, 7),
            (0, 15),
            (-4, 7),
            (-13, 7),
            (-9, 0),
            (-13, -7),
            (-4, -7),
        )
        shape(ink, (0, -15), (4, -7), (13, -7), (0, 0), (-13, -7), (-4, -7))
        shape(ink, (-13, 7), (0, 0), (13, 7), (4, 7), (0, 15), (-4, 7))
        shape(light, (0, -6), (5, 0), (0, 6), (-5, 0))
    else:
        shape(shade, (0, -15), (5, -5), (14, 0), (5, 5), (0, 15), (-5, 5), (-14, 0), (-5, -5))
        shape(ink, (0, -15), (5, -5), (14, 0), (0, 0), (-5, -5))
        shape(light, (0, 15), (-5, 5), (-14, 0), (0, 0))
        shape(ink, (0, -5), (4, 0), (0, 5), (-4, 0))


def framed(renderer, d, token, x, y, font, color, advance, pad):
    """经典卡片保留切角金属线。用原方括号的空间放切面，避免挤压后面的列。"""
    label = token[1:-1]
    family = getattr(font, "_wf_fonts", lambda: None)() or renderer.fonts
    face = family.get("bold", round(font.size / R.SS * 0.87)) or font
    width = R._tlen(d, face, label)
    if width > advance:
        face, width = font, R._tlen(d, font, label)
    rank = rarity(label)
    gap = 26 * R.SS if rank is not None and advance - width >= 26 * R.SS else 0
    top, bottom = d.textbbox((0, 0), "国Ag", font=font, anchor="la")[1::2]
    cy = round(y + (top + bottom) / 2)
    right = int(x + width + gap + pad)
    half = 19 * R.SS
    box = (int(x - pad), cy - half, right, cy + half)
    R._chamfer(d, box, 5 * R.SS, fill=R._tint(color, 23), outline=color)
    if gap:
        _gem(d, x + 9 * R.SS, cy, rank, color)
    asc, desc = d.textbbox((0, 0), label, font=face, anchor="la")[1::2]
    d.text((x + gap, cy - (asc + desc) / 2), label, font=face, fill=color)
    return right


def slot_symbol(d, text, x, y):
    rank = rarity(text)
    if rank is not None:
        _gem(d, x, y, rank)


# Match only a calculated value followed by the game's five-step disposition scale.
_SCALE = re.compile(r"(?<=[0-9])(?:（([●○]{5})）| \(([●○]{5})\))")


def draw_scale(renderer, d, text, x, y, font, base, max_w):
    if text.count("●") + text.count("○") != 5:
        return None
    match = _SCALE.search(text)
    if not match:
        return None
    dots = match[1] or match[2]
    lead, tail = text[: match.start()], text[match.end() :]
    em = font.size
    available = min(
        R._tlen(d, font, match[0]), max_w - x - R._tlen(d, font, lead) - R._tlen(d, font, tail)
    )
    if available < 2.5 * em:
        return None
    x = renderer._draw_tokens_text(d, lead, x, y, font, base, max_w)
    top, bottom = d.textbbox((0, 0), "国Ag", font=font, anchor="la")[1::2]
    cy = round(y + (top + bottom) / 2)
    step = min(available / 5.6, em * 0.75)
    half = round(em * 0.14)
    for i, dot in enumerate(dots):
        start = x + (i + 0.4) * step
        box = (round(start), cy - half, round(start + 0.80 * step), cy + half)
        if dot == "●":
            d.rounded_rectangle(box, radius=R.SS * 2, fill=R.VIOLET)
        else:
            d.rounded_rectangle(box, radius=R.SS * 2, outline=R.INK_FAINT, width=2 * R.SS)
    x += step * 5.6
    return renderer._draw_tokens_text(d, tail, x, y, font, base, max_w) if tail else x


class Style:
    def __init__(self, slug, atlas):
        self.slug = slug
        self.atlas = atlas
        self.research = R.ui("synthesis.research") if slug == "SIMARIS TARGETS" else ""
        self.states = {}
        if slug in _RELICS:
            more = R.ui("farm.more_relics", v1="__COUNT__")
            self.more = re.compile(re.escape(more).replace("__COUNT__", r"[0-9]+") + r"\Z")
            self.states = {
                R.ui("parts.state_" + key): ink
                for key, ink in (
                    ("drop", R.GREEN),
                    ("varzia", R.VIOLET),
                    ("vaulted", R.INK_FAINT),
                    ("unknown", R.AMBER),
                )
            }

    def cell(self, text, index, count):
        """仅识别指定页面的完整单元格。名称、帮助、搜索词与注脚不参与猜测。"""
        if self.slug in _RELICS:
            if (
                self.slug == "PART SOURCES"
                and count == 3
                or self.slug == "FARMING PLAN"
                and count == 4
            ):
                if index == count - 2 and (rank := rarity(text)) is not None:
                    return rank_color(rank)
                if index == count - 1:
                    return self.states.get(self.more.sub("", text))
            if index == 0 or (self.slug == "FARMING PLAN" and index == 1):
                if match := _ERA.fullmatch(text):
                    return era_color(match[1])
        if self.slug in {"SORTIE", "ARCHON HUNT"} and count == 3 and index == 1:
            if (rank := rarity(text)) is not None:
                return rank_color(rank)
        if self.slug in _SHOPS:
            if index == 1 and text[:1].isnumeric():
                return R.GOLD_BRIGHT
            if self.slug == "PALLADINO SHOP" and index == 2:
                return R.INK_FAINT if text == "—" else R.TEAL
        if self.slug == "CLAN REWARDS" and index == 0 and text[:1].isnumeric():
            return R.GOLD_BRIGHT
        if self.slug == "CONCLAVE" and index == 0:
            return R.CYAN
        if self.slug == "CONSTRUCTION" and index == 2 and text.endswith("%"):
            return R.TEAL
        if self.slug == "STEEL PATH" and index == 2:
            return R.GOLD_BRIGHT
        return None

    def inline(self, renderer, d, word, x, y, font, color, edge, *, marker=False):
        """只在已解析的标签上绘制。根据实际字体留空，列宽不足时优先保留文字。"""
        label = word if marker else word[1:-1]
        key = R._CHIP_ALIASES_TC.get(label, label)
        if key in R.TIER_COLOR:
            color = era_color(key)
        elif (rank := rarity(label)) is not None:
            color = rank_color(rank)
        kind = _KIND.get(label)
        family = getattr(font, "_wf_fonts", lambda: None)() or renderer.fonts
        face = (
            renderer._mark_chip_font(font)
            if marker
            else family.get("bold", round(font.size / R.SS * 0.93))
        )
        width = R._tlen(d, face, label)
        if width > edge - x:
            regular = R._tlen(d, font, label)
            if regular < width:
                face, width = font, regular
        ref = d.textbbox((0, 0), "国Ag", font=font, anchor="la")
        cy = y + (ref[1] + ref[3]) / 2
        if kind and x + width + 24 * R.SS <= edge:
            _mark(d, kind, x + 10 * R.SS, cy, color)
            x += 24 * R.SS
        mb = d.textbbox((0, 0), label, font=face, anchor="la")
        d.text((x, cy - (mb[1] + mb[3]) / 2), label, font=face, fill=color)
        return x + width
