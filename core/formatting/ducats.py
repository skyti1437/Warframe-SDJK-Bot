"""杜卡德兑换。"""

from __future__ import annotations

from .. import i18n
from ..card_document import CardPage
from ..display_values import format_currency
from ..ui_messages import ui

from .items import _item_name


_DUCAT_TIER = {
    "金": {"name": "金垃圾（稀有部件 100 杜卡德）", "values": (100,)},
    "银": {"name": "银垃圾（非稀有部件 45-65 杜卡德）", "values": (45, 65)},
    "铜": {"name": "铜垃圾（常见部件 15-25 杜卡德）", "values": (15, 25)},
}

_DUCAT_TIER_NAME_EN = {
    "金": "Gold Parts (Rare parts, 100 Ducats)",
    "银": "Silver Parts (non-Rare parts, 45-65 Ducats)",
    "铜": "Bronze Parts (Common parts, 15-25 Ducats)",
}


def fmt_ducat_junk(
    tier: str,
    rows: list[dict],
    page: int = 1,
    pages: int = 1,
    total: int = 0,
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """杜卡德垃圾榜：列出「杜卡德/白金」最高的部件。

    ★ 2026-10-11 第二步改版：开头一行给榜单规模与翻页，榜单做成
    「序 / 部件 / 杜卡德 / 白金 / 杜/p」表（杜/p 的加权值并入同一格），注脚压成 1 条。

    Args:
        tier: ``金`` / ``银`` / ``铜``。
        rows: ``[{"name", "ducats", "dpp", "dpp_wa", "plat", "volume"}]``。
        page: 当前页码。
        pages: 总页数。
        total: 榜单总件数（0 = 不显示）。

    Returns:
        ``(标题, 行列表)``。
    """
    if i18n.uses_tc_pack() and tier in _DUCAT_TIER:
        name = ui("ducats.tier_" + {"金": "gold", "银": "silver", "铜": "bronze"}[tier])
    elif i18n.is_en():
        name = _DUCAT_TIER_NAME_EN.get(tier, f"{tier} Parts (Ducats)")
    else:
        name = _DUCAT_TIER.get(tier, {}).get("name", f"{tier}垃圾")
    if not rows:
        return (
            name,
            [ui("ducats.unavailable")],
        )
    head = ui("ducats.count", v1=total or len(rows))
    if pages > 1:
        head += ui("ducats.page", v1=page, v2=pages)
    card = semantic or CardPage("ducats", "ducats", "DUCAT DIRECTORY")
    lines = []
    card.summary(lines, head)
    card.heading(lines, ui("ducats.ratio_title"))
    table = card.table(
        lines,
        ("value", "name", "ducats", "value", "value"),
        ui("ducats.columns").lstrip("　").split("　"),
    )
    offset = total - len(rows) if total and page == pages else (page - 1) * len(rows)
    for i, r in enumerate(rows, offset + 1):
        ratio = f"{r['dpp']:.1f}"
        if r.get("dpp_wa"):
            ratio += ui("ducats.weighted", v1=f"{r['dpp_wa']:.1f}")
        table.append(
            lines,
            (
                str(i),
                _item_name(r) if i18n.uses_tc_pack() else r["name"],
                format_currency("ducats", r["ducats"], "compact"),
                f"{r['plat']:.0f}p",
                ratio,
            ),
        )
    lines.append(ui("ducats.ratio_note"))
    return (name, lines)
