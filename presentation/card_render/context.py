"""每次出图的语言、语义、字体和页眉信息。颜色在调用时取当前主题。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .. import render as R
from . import labels

OUTER = 22
GUTTER = 48
TEXT_PAD = 58


@dataclass(frozen=True, slots=True)
class Typefaces:
    family: Any
    body: Any
    section: Any
    note: Any
    title: Any
    timer: Any
    thead: Any
    key: Any

    @classmethod
    def load(cls, family):
        body = family.get("regular", R.FS_BODY)
        section = family.get("bold", R.FS_BODY + 1)
        note = family.get("regular", R.FS_NOTE)
        title = family.get("bold", 46)
        timer = family.get("bold", 27)
        if not all((body, section, note, title, timer, family.get("regular", 19))):
            return None
        return cls(
            family,
            body,
            section,
            note,
            title,
            timer,
            family.get("bold", R.FS_NOTE),
            family.get("bold", R.FS_BODY - 2),
        )


@dataclass(frozen=True, slots=True)
class Card:
    renderer: R.ImageRenderer
    semantic: R.CardPage | None
    measure: Any
    fonts: Typefaces
    guarded_fonts: Any
    atlas: bool
    title: str
    page_chip: str
    slug: str
    accent: tuple
    tc: bool
    english: bool
    lookup_title: str
    nightwave: bool
    news: bool
    events: bool
    filter_prefix: str
    damage_kv_sections: set[str]
    calendar: bool
    buff_override: str
    trait_table: bool
    build_card: bool
    aligned_rows: dict
    plat_chip: str
    foot_notes: list[str]


def describe(
    renderer: R.ImageRenderer,
    title: str,
    lines: list[str],
    footer: str,
    semantic,
    fonts,
    atlas: bool,
) -> Card | None:
    faces = Typefaces.load(fonts if fonts is not None else renderer.fonts)
    if faces is None:
        return None
    renderer._wrap_cache = {}
    # —— 页码芯片 & 主题 ——
    title, page_chip = R._image_page_title(title, semantic)
    if atlas and semantic and semantic.page_position == (1, 1):
        page_chip = ""
    tc = R.i18n.uses_tc_pack()
    slug = semantic.theme if semantic and semantic.theme else R._card_slug(title)
    accent = R._card_accent(title, slug)
    if atlas:
        accent = labels.section_color(slug, accent)
    _tl = title.lower() if R.i18n.is_en() else ""
    lookup_title = R._layout_title(title)
    renderer._panel_elements = slug in {
        "DAMAGE CALCULATOR",
        "LOADOUT SCAN",
        "BUILD RECOMMENDATIONS",
    }
    renderer._card_theme = slug
    renderer._labels = labels.Style(slug, atlas)
    renderer._cycle_tokens = slug in {"OPEN WORLD CYCLES", "TIMERS OVERVIEW"}
    renderer._conclave_mode = slug == "CONCLAVE"
    renderer._analysis_mode = slug == "RIVEN ANALYSIS"
    renderer._trend_mode = slug == "PRICE TREND"
    nightwave = slug == "NIGHTWAVE"
    news = title == R.ui("news.title")
    events = title == R.ui("events.active_title")
    subscription = title == R.ui("subscription.created_title")
    filter_prefix = R.ui("subscription.filter", rule="") if subscription else ""
    english = R.i18n.locale_spec().id == "en"
    damage_kv_sections = (
        {
            R.ui("damage.card_lines.per_shot"),
            R.ui("damage.card_lines.per_hit"),
            R.ui("damage.card_lines.input").removeprefix("◆ "),
        }
        if english and renderer._panel_elements
        else set()
    )
    calendar = slug == "1999 CALENDAR"
    buff_override = R.ui("calendar.section_upgrade") if calendar else ""
    renderer._plain_body = (
        semantic.variant == "help"
        if semantic and semantic.variant
        else R._is_plain_body_title(title)
    )
    # 赏金卡：地区行做横幅、等级右对齐成列、同组行之间不画分隔线
    renderer._bounty_mode = (
        semantic.variant == "bounty"
        if semantic and semantic.variant
        else ("赏金任务" in lookup_title or "bounties" in _tl)
    )
    # 奸商卡允许更宽的双列货单，商品列按表头选择文案绘制方式。
    renderer._baro_mode = (
        semantic.variant == "baro"
        if semantic and semantic.variant
        else ("虚空商人" in lookup_title or "void trader" in _tl)
    )
    renderer._fissure_grid_mode = (
        semantic.variant == "farming"
        if semantic and semantic.variant
        else any(k in lookup_title for k in ("开核桃建议", "刷取规划"))
        or (bool(_tl) and ("crack relics" in _tl or "farming plan" in _tl))
    )
    # 侵袭卡的 4 列（类型/派系/等级/地点）走既有列对齐机制；
    # 价格榜 / 紫卡热度榜的多列数字同样按全角空格切列对齐
    # 遗物三张列表卡（入库/出库/列表）同样是网格排版：不开这个模式的话
    # 单元格只会顺序拼接，「Lith A1/Lith A10/…」长短不一会导致列位抖动
    # （维护者 2026-09-17：「排版有点干燥，也没对齐」）。
    # 部件反查卡（2026-09-18）是「遗物 / 槽位 / 状态」三列，同理。
    trait_table = any(
        line
        in {
            "◆ 实时参考配装 · 全词条",
            "◆ Live reference builds · All traits",
            R.ui("riven.traits.live_reference_builds_all_traits"),
        }
        for line in lines
    )
    renderer._table_mode = (
        semantic.variant
        in {"relic_list", "relic_piece", "baro", "help", "synthesis", "arbitration", "rank"}
        if semantic and semantic.variant
        else R.is_table_title(title)
    ) or trait_table
    aligned_rows = (
        {
            i: (cells, header)
            for table in semantic.tables
            if table.aligned
            for i, cells, header in table.members
        }
        if semantic
        else {}
    )
    build_card = title.startswith(
        ("配卡推荐 · ", "Build recommendations · ", R.ui("render.riven_build") + " · ")
    )
    plat_chip, foot_notes = renderer._parse_footer(R.display_footer(footer))

    return Card(
        renderer,
        semantic,
        R._measure_draw(),
        faces,
        fonts,
        atlas,
        title=title,
        page_chip=page_chip,
        slug=slug,
        accent=accent,
        tc=tc,
        english=english,
        lookup_title=lookup_title,
        nightwave=nightwave,
        news=news,
        events=events,
        filter_prefix=filter_prefix,
        damage_kv_sections=damage_kv_sections,
        calendar=calendar,
        buff_override=buff_override,
        trait_table=trait_table,
        build_card=build_card,
        aligned_rows=aligned_rows,
        plat_chip=plat_chip,
        foot_notes=foot_notes,
    )
