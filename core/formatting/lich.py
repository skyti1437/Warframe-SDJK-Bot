"""赤毒玄骸与信条武器。"""

from __future__ import annotations

from typing import Optional

from .. import i18n
from ..card_document import CardPage, DisplayRows
from ..game_terms import language_term
from ..market_contacts import auction_contact, public_name
from ..ui_messages import ui

from .common import page_window
from .market import _listing_summary, _status_names, active_auctions, market_int


# ---------------------------------------------------------------------------
# 玄骸拍卖（Kuva / Tenet / Coda）
# ---------------------------------------------------------------------------
# 玄骸武器的元素只有这几种（WM 的 item.element 取值）。卡面显示中文，
# 用户输入中英文都认（维护者 2026-09-18：「只有伤害加成，没有元素」——
# 其实是显示成了英文 radiation/toxin，中文玩家对不上）。
LICH_ELEM_CN = {
    "magnetic": "磁力",
    "electricity": "电击",
    "toxin": "毒素",
    "heat": "火焰",
    "cold": "冰冻",
    "impact": "冲击",
    "slash": "切割",
    "radiation": "辐射",
}

LICH_ELEM_EN = {v: k for k, v in LICH_ELEM_CN.items()}

# 玩家可能写单字或英文
LICH_ELEM_ALT = {
    "电": "电击",
    "毒": "毒素",
    "火": "火焰",
    "冰": "冰冻",
    "辐": "辐射",
    "磁": "磁力",
    "冲": "冲击",
    "切": "切割",
    "electric": "电击",
    "toxic": "毒素",
    "fire": "火焰",
    "ice": "冰冻",
    "rad": "辐射",
    "mag": "磁力",
}

_LICH_ELEM_DISP_EN = {k: k.capitalize() for k in LICH_ELEM_CN}

_LICH_ELEMENT_KEYS = {
    "impact": "IMPACT",
    "puncture": "PUNCTURE",
    "slash": "SLASH",
    "heat": "FIRE",
    "cold": "FREEZE",
    "electricity": "ELECTRICITY",
    "toxin": "POISON",
    "magnetic": "MAGNETIC",
    "radiation": "RADIATION",
}


def lich_element_name(element: str) -> str:
    if not i18n.uses_tc_pack():
        table = _LICH_ELEM_DISP_EN if i18n.is_en() else LICH_ELEM_CN
        return table.get(element, element or "?")
    if not element:
        return "?"
    key = _LICH_ELEMENT_KEYS.get(element)
    return (
        language_term(f"/Lotus/Language/Game/DT_{key}_NoIcon").text if key else ui("term.missing")
    )


def fmt_lich_cells(auction: dict) -> list[str]:
    """玄骸拍卖的一行拆成列：[价格, 元素, 伤害, 状态, 信用, 幻纹]（缺字段用「?」/空串占位）。

    2026-09-18 维护者要求补三样：**元素（中文）**、**在线情况**、**信用等级**，
    这些数据本来就在 WM 返回的 item/owner 里，原实现只取了价格与伤害。
    """
    it = auction.get("item") or {}
    ow = auction.get("owner") or {}
    price = auction.get("buyout_price") or auction.get("starting_price") or 0
    raw_elem = str(it.get("element") or "")
    elem = lich_element_name(raw_elem)
    dmg = it.get("damage")
    dmg_s = f"{int(dmg)}%" if isinstance(dmg, (int, float)) else "?"
    status = _status_names().get(ow.get("status"), ui("lich.status_offline"))
    rep = market_int(ow.get("reputation"))
    rep_s = ui("lich.rep_amount", count=rep) if rep is not None else ""
    eph = ui("lich.ephemera_present") if it.get("having_ephemera") else ""
    return [f"{price}p", elem, dmg_s, status, rep_s, eph]


def fmt_lich_row(i: int, auction: dict) -> str:
    """玄骸拍卖的一行（单行写法，列用全角空格分隔；``i`` 仅为兼容旧签名）。"""
    return "· " + "　".join(c for c in fmt_lich_cells(auction) if c)


def fmt_lich_table(
    pool: list[dict],
    *,
    total: Optional[int] = None,
    page: int = 1,
    page_size: int = 12,
    whisper_item: str = "",
    semantic: CardPage | None = None,
) -> list[str]:
    """玄骸挂单卡正文：卡首答案 + 明细表（整页全相同的列不写，含卖家列）+ 注脚。"""
    card = semantic or CardPage("xh", "auctions", "LICH LISTINGS")
    pool = active_auctions(pool)
    if not pool:
        card.page_position = (1, 1)
        return [ui("lich.no_listings"), ui("lich.no_listings_fix")]
    page, pages = page_window(page, len(pool), page_size)
    card.page_position = (page, pages)
    lines = []
    card.summary(lines, _listing_summary(pool, "auction", total=total))
    chunk = pool[(page - 1) * page_size : page * page_size]
    rows = [fmt_lich_cells(a) for a in chunk]
    names = [
        ui("lich.price"),
        ui("lich.element"),
        ui("lich.damage"),
        ui("market.status"),
        ui("lich.reputation"),
        ui("lich.ephemera"),
    ]
    keep = [0, 1, 2]  # 价格 / 元素 / 伤害 恒写
    state = ""
    vals3 = {c[3] for c in rows}
    if len(vals3) > 1:
        keep.append(3)
    else:
        state = next(iter(vals3)) if vals3 else ""
    if any(c[4] for c in rows):
        keep.append(4)
    if any(c[5] for c in rows):
        keep.append(5)
    if i18n.uses_tc_pack():
        order = "（傷害遞減 → 價格遞增）" if state else "（遊戲中優先 → 傷害遞減 → 價格遞增）"
    elif i18n.is_en():
        order = (
            " (damage descending, price ascending)"
            if state
            else " (in-game first, damage descending, price ascending)"
        )
        if state:
            state += " "
    else:
        order = "（伤害降序 → 价格升序）" if state else "（游戏在线优先 → 伤害降序 → 价格升序）"
    card.heading(lines, ui("riven.listings", state=state, shared="") + order)
    table = card.table(
        lines,
        [*("value" for _ in keep), "name"],
        [*(names[k] for k in keep), ui("market.orders.seller")],
    )
    display = DisplayRows("xh")
    for a, row in zip(chunk, rows, strict=True):
        item = a.get("item") or {}
        parts = [whisper_item]
        if item.get("damage"):
            parts.append(f"{item['damage']}%")
        el_key = item.get("element")
        parts.append(_LICH_ELEM_DISP_EN.get(el_key, "") if isinstance(el_key, str) else "")
        if item.get("having_ephemera"):
            parts.append("with Ephemera")
        title = " ".join(filter(None, parts)) if whisper_item else ""
        card.listings[len(lines)] = auction_contact(a, title)
        seller = public_name(a.get("owner")) or "—"
        table.append(lines, [*(row[k] for k in keep), seller])
        display.items.append(
            dict(
                price=row[0],
                element=row[1],
                bonus=row[2],
                status=row[3],
                reputation=row[4],
                ephemera=row[5],
                seller=seller,
            )
        )
    if i18n.uses_tc_pack():
        note = "信譽為賣家的交易信譽值。★ 代表附有幻紋。只列可直接購買的掛單。"
    elif i18n.is_en():
        note = "Rep is seller reputation. ★ indicates an ephemera. Only buyout listings are shown."
    else:
        note = "信用为卖家的交易信誉值。★ 表示带幻纹。只列可直接买断的挂单。"
    lines.append("※ " + note)
    return display.with_context(lines, 2, -1)
