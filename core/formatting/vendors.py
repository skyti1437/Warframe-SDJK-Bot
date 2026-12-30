"""虚空商人与每日特惠。"""

from __future__ import annotations

from typing import Iterable, Optional

from .. import i18n
from ..card_document import CardPage, DisplayRows
from ..display_values import format_currency
from ..ui_messages import ui

from .common import _in_en, _left, countdown
from .items import official_item_display


def _baro_cash(credits) -> str:
    return format_currency("credits", credits, "compact")


_BARO_GROUP_EN = {
    "武器": "Weapons",
    "MOD": "Mods",
    "外观": "Cosmetics",
    "装饰": "Decor",
    "遗物": "Relics",
    "消耗品": "Consumables",
    "礼包": "Bundles",
    "其他": "Other",
}


def _baro_group(g: str) -> str:
    """商品类别显示名（baro.py 的类别键是中文；英文模式换成英文）。"""
    if i18n.uses_tc_pack():
        category = dict(
            zip(
                _BARO_GROUP_EN,
                (
                    "weapon",
                    "mod",
                    "cosmetic",
                    "decoration",
                    "relic",
                    "consumable",
                    "bundle",
                    "other",
                ),
            )
        )
        return ui("baro.category_" + category.get(g, "other"))
    return _BARO_GROUP_EN.get(g, g) if i18n.is_en() else g


def fmt_void_trader(
    trader: Optional[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """虚空商人（当期在售）。

    排版（2026-09-18 维护者要求「借鉴别人家的设计」）：**两列**。
    每行左右各一个商品，共 6 列（名称 / 杜卡德 / 现金 ×2），交给渲染层的
    表格列对齐（_table_mode）统一列位。杜卡德用「N杜」缩写、现金用「N万现金」。

    ★ 2026-10-11 第二步改版：开头先给答案（状态 / 地点 / 离开或抵达倒计时 / 件数），
    货单加表头；颜色：名称暖白（默认）、杜卡德金色、现金青色（render 的 token 规则）。

    ★ 2026-10-16 第三版：按商品类别分组（武器 / MOD / 外观 / 装饰 / 遗物 / 消耗品 / 礼包 / 其他），
    每行两件同组商品、行首彩色类别芯片；类别由 DE 商品路径判定（core/baro.py::group_of_store）。
    """
    title = ui("baro.title")
    card = semantic or CardPage("voidtrader", "baro", "VOID TRADER")
    if not trader:
        return (title, [ui("common.data_unavailable")])
    active = trader.get("active", False)
    loc = trader.get("location", "?")
    lines = []
    if active:
        trader_name = trader.get("character", "Baro Ki'Teer")
        card.summary(lines, ui("baro.arrived", trader_name=trader_name, loc=loc))
        card.summary(lines, ui("baro.departs") + _left(countdown(trader.get("expiry", ""))))
        inv = trader.get("inventory") or []
        if not inv:
            card.summary(lines, ui("baro.stock_syncing"))
            return (title, lines)
        # ★ 2026-10-16 维护者要求「同种类的商品放一块，用异色标记，像赏金那样」：
        #   按 DE 商品路径分组（baro.group_of_store），固定组序；每组先一行彩色类别芯片
        #   （render 的 GROUP_CHIP_COLOR），下面每行两件**同组**商品，奇数组末行单件，绝不跨组拼行。
        #   ⚠ 芯片**单独占一行**、不做成每行行首的一列：实测加一列后 55 件货单表宽超过渲染层安全阀
        #   （1322），列对齐被整体放弃、长名折行；单格的芯片行只占第一列，而第一列本来就被商品名撑宽。
        from ..baro import STORE_GROUP_ORDER, group_of_store

        groups: dict[str, list] = {g: [] for g in STORE_GROUP_ORDER}
        for it in inv:
            groups.setdefault(group_of_store(it.get("store") or ""), []).append(it)
        counts = " · ".join(f"{_baro_group(g)} {len(v)}" for g, v in groups.items() if v)
        card.summary(lines, ui("baro.stock_count", count=len(inv), counts=counts))

        def cells(it: dict) -> tuple[str, str, str]:
            return (
                it.get("item") or "?",
                format_currency("ducats", it.get("ducats", "?"), "compact"),
                _baro_cash(it.get("credits")),
            )

        display = DisplayRows("voidtrader", intro=list(lines))
        card.section(lines, ui("baro.inventory"))
        copies = 2 if len(inv) > 1 else 1
        headers = [ui(key) for key in ("baro.product", "relic.ducats", "baro.credits")]
        table = card.table(
            lines,
            ("product", "value", "value") * copies,
            headers * copies,
            split=3 if copies == 2 else 0,
        )
        for g, items in groups.items():
            if items:
                lines.append(f"· [{_baro_group(g)}]")
            for i in range(0, len(items), 2):
                chunk = items[i : i + 2]
                rendered = [cells(it) for it in chunk]
                for name, ducats, credits in rendered:
                    display.items.append(
                        dict(section=_baro_group(g), offer=name, ducats=ducats, credits=credits)
                    )
                table.append(lines, tuple(value for row in rendered for value in row))
                card.records.extend(
                    {
                        "item": it.get("store") or it.get("item"),
                        "group": g,
                        "ducats": it.get("ducats"),
                        "credits": it.get("credits"),
                    }
                    for it in chunk
                )
        lines.append(ui("baro.color_legend"))
        lines = display.attach(lines)
    else:
        for summary in (
            ui("baro.not_arrived"),
            ui("baro.arrival_location", loc=f"{loc}"),
            ui("baro.arrives")
            + (
                _in_en(countdown(trader.get("activation", "")))
                if i18n.is_en()
                else f"剩余 {countdown(trader.get('activation', ''))}"
            ),
        ):
            card.summary(lines, summary)
    return (title, lines)


def fmt_baro_predict(
    rows: list[dict],
    next_est: str = "",
    visits: int = 0,
    last: str = "",
    names_zh: Optional[dict] = None,
    snapshot: str = "",
    missed: int = 0,
) -> tuple[str, list[str]]:
    """奸商下期库存「预测」（**统计推测，非官方**）。

    ★ 2026-10-11：卡面注明**历史快照日期**与快照后未入库的到访次数（静默次数已同步加上）。
    ★ 2026-10-11 第二步改版：开头先给「下次 / 上次到访 + 样本」，候选做成
    「[大类] 名称　杜卡德」+ 缩进依据行（成对并入同一条斑马纹），注脚压到 2 条。

    汉化：物品名走 DE 官方双语词表（`core/data/baro_names_zh.json`），
    词表里确实没有的才回落英文原名；大类（MOD/武器/装饰…）全中文，渲染层做成配色芯片。

    口径（卡上也写）：`回归度 = 已静默次数 ÷ 该物品历史平均上架间隔`，
    越接近 1 越「该回来了」；静默超过历史最大间隔 2 倍的已剔除（那多半是停售）。
    """
    if not rows:
        return (
            ui("baro.predict_title"),
            [
                ui("baro.predict_unavailable"),
                ui("baro.predict_refresh_hint"),
            ],
        )
    zh = names_zh or {}
    S = "　"

    def nm(r: dict) -> str:
        if i18n.uses_tc_pack():
            english = r["name"]
            return official_item_display(
                english, zh.get(english) or r.get("name_cn") or "", official_en=english
            )
        if i18n.is_en():
            return r["name"]
        return zh.get(r["name"]) or r.get("name_cn") or r["name"]

    lines: list[str] = []
    if next_est:
        lines.append(ui("baro.predict_next_visit", date=next_est))
    head = []
    if last:
        head.append(ui("baro.predict_last", date=last))
    if visits:
        head.append(ui("baro.predict_sample", visits=visits))
    if head:
        lines.append(ui("baro.predict_history", summary=" ｜ ".join(head)))
    lines.append(ui("baro.predict_candidates"))
    for r in rows:
        grp = _baro_group(r.get("group") or "其他")
        cost = format_currency("ducats", r["ducats"]) if r.get("ducats") else "—"
        lines.append(f"· [{grp}]{S}⟦w⟧{nm(r)}⟦/w⟧{S}{cost}")
        lines.append(
            ui(
                "baro.predict_row_compact",
                last=r["last"],
                silent=r["silent"],
                gap=r["gap"],
                score=r["score"],
            )
        )
    lines.append(ui("baro.predict_compact_note"))
    if snapshot:
        tail = ui("baro.predict_missed_tail", missed=missed) if missed else ""
        lines.append(ui("baro.predict_snapshot", snapshot=snapshot, tail=tail))
    return (ui("baro.predict_title_est"), lines)


def _deal_stock(d: dict) -> str:
    """每日特惠库存：剩余量 / 总量（DE 下发 AmountTotal 与 AmountSold）。

    ★ 2026-10-11：旧写法只印总量「库存200」，看不出还剩多少（已售字段一直有，没用上）。
    """
    total, sold = d.get("total"), d.get("sold")
    try:
        return ui(
            "deals.stock", value_1=f"{max(0, int(total) - int(sold or 0))}", value_2=f"{int(total)}"
        )
    except (TypeError, ValueError):
        return ui("deals.stock_total", value_1=f"{(total if total is not None else '?')}")


def fmt_daily_deals(deals: Iterable[dict]) -> tuple[str, list[str]]:
    """每日特惠：答案先行（件数）+ 「商品 / 折后 / 原价 / 余量」表，倒计时右对齐。"""
    ds = list(deals or [])
    title = ui("deals.title")
    if not ds:
        return (title, [ui("deals.empty")])
    lines = [
        ui("deals.count", count=f"{len(ds)}"),
        ui("deals.section"),
        ui("deals.columns"),
    ]
    display = DisplayRows("dailydeals", intro=lines[:1])
    for d in ds:
        remaining = _left(countdown(d.get("expiry", ""), "compact"))
        display.items.append(
            dict(
                offer=str(d.get("item", "?")),
                sale=f"{d.get('salePrice', '?')}p",
                original=f"{d.get('originalPrice', '?')}p",
                stock=_deal_stock(d),
                remaining=remaining,
            )
        )
        lines.append(
            ui(
                "deals.row",
                item=f"{d.get('item', '?')}",
                sale_price=f"{d.get('salePrice', '?')}",
                original_price=f"{d.get('originalPrice', '?')}",
                value_4=f"{_deal_stock(d)}",
            )
            + remaining
        )
    return (title, display.attach(lines))
