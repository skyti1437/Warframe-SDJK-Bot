"""紫卡拍卖。"""

from __future__ import annotations

from typing import Optional

from .. import display_time, i18n, riven_quotes
from ..card_document import CardPage, DisplayRows
from ..display_time import parse_iso
from ..market_contacts import auction_contact, public_name
from ..ui_messages import ui

from .common import page_window
from .market import (
    _ONLINE_RANK,
    _listing_summary,
    _rep_txt,
    _status_names,
    active_auctions,
    market_int,
)
from .riven_stats import _riven_stat_cn, _riven_stat_sid


def _riven_rolls(a: dict) -> Optional[int]:
    """WM v1 拍卖的洗数字段是 re_rolls（不是 rerolls）——取错会导致全显示 0 洗。"""
    item = a.get("item", {}) or {}
    v = item.get("re_rolls")
    if v is None:
        v = item.get("rerolls")
    return market_int(v)


def wr_sorted_auctions(
    auctions: list[dict], *, presorted: bool = False, exact_ids: Optional[set] = None
) -> list[dict]:
    """挂单和密语共用排序：仅保留可直接买断的一口价，按游戏在线、恰好命中、价格升序。"""
    auctions = active_auctions(auctions)
    if presorted:
        return auctions
    return sorted(
        auctions,
        key=lambda a: (
            _ONLINE_RANK.get((a.get("owner") or {}).get("status") or "offline", 3),
            0 if (exact_ids and a.get("id") in exact_ids) else 1,
            int(a["buyout_price"]),
        ),
    )


def fmt_wr_auctions(
    weapon: str,
    auctions: list[dict],
    page: int = 1,
    page_size: int = 8,
    riven_type: str = "",
    group: str = "",
    *,
    presorted: bool = False,
    exact_ids: Optional[set] = None,
    approximate: bool = False,
    dual: bool = False,
    whisper_item: str = "",
    semantic: CardPage | None = None,
) -> tuple[str, list[str], Optional[dict]]:
    """紫卡一口价挂单列表。"""

    def age_of(a: dict) -> str:
        """挂单上架时长（WM `created`）→ 分/时/天；解析失败返回空串。"""
        t = parse_iso(a.get("created"))
        if t is None:
            return ""
        secs = max(0.0, (display_time.utc_now() - t).total_seconds())
        if secs < 60:
            return f"{int(secs)}s"
        if secs < 3600:
            return f"{int(secs // 60)}m"
        hours = secs / 3600
        return f">{int(hours // 100) * 100}h" if hours >= 100 else f"{int(hours)}h"

    pool = wr_sorted_auctions(auctions, presorted=presorted, exact_ids=exact_ids)
    rank_max = 8  # 紫卡满级 8 级
    total = len(pool)
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
    chunk = pool[(page - 1) * page_size : page * page_size]
    title = riven_quotes.title(weapon, page, pages, total)
    if not pool:
        return (
            title,
            [
                ui("riven.auctions_empty"),
                ui("riven.auctions_retry"),
            ],
            None,
        )
    status_name = _status_names()
    card = semantic or CardPage("wr", "auctions", "RIVEN LISTINGS")
    lines = []
    card.summary(lines, _listing_summary(pool, "auction"))

    # —— 明细行：整页全相同的列不写（相同的值并进区块标题）——
    recs = []
    for a in chunk:
        item = a.get("item", {}) or {}
        owner = a.get("owner", {}) or {}
        attrs = []
        for at in item.get("attributes") or []:
            mark = "▲" if at.get("positive") else "▼"
            if i18n.is_en():
                from .. import riven_analysis as _RA

                _sid = _riven_stat_sid(at.get("url_name", ""), riven_type, group)
                _val = at.get("value", 0) or 0
                _plus = bool(at.get("positive")) != bool(_RA.is_inverted(_sid))
                attrs.append(
                    f"{mark}{_riven_stat_cn(at.get('url_name', ''), riven_type, group)} "
                    f"{'+' if _plus else '-'}{_RA.fmt_value(_sid, abs(_val))}"
                )
                continue
            attrs.append(
                f"{mark}"
                f"{_riven_stat_cn(at.get('url_name', ''), riven_type, group)}"
                f"{abs(at.get('value', 0)):g}"
            )
        rank = item.get("mod_rank")
        rolls = _riven_rolls(a)
        recs.append(
            {
                "price": f"{int(a['buyout_price'])}p",
                "state": status_name.get(owner.get("status"), ui("market.offline")),
                "source": "RM" if dual and a.get("_source") == "rm" else "WM",
                "who": public_name(owner) or "—",
                "roll": ui(
                    "riven.roll_count",
                    count=rolls,
                    plural="s" if i18n.current_lang() == "en" and rolls != 1 else "",
                )
                if rolls is not None
                else "—",
                "lv": ui("riven.rank_ratio", rank=f"{rank}", rank_max=f"{rank_max}")
                if rank is not None
                else "",
                "rep": "—"
                if dual and a.get("_source") == "rm"
                else _rep_txt(owner.get("reputation")),
                "age": age_of(a),
                "attrs": attrs,
            }
        )
    shared: list[str] = []
    cols: list[str] = []
    for key in ("state", "roll", "lv"):
        vals = {r[key] for r in recs}
        if len(vals) > 1:
            cols.append(key)
        elif key in ("roll", "lv") and next(iter(vals)):
            shared.append(next(iter(vals)))
    state = "" if "state" in cols else recs[0]["state"]
    state_label = f"{state} " if state and i18n.current_lang() == "en" else state
    sec = ui("riven.listings", state=state_label, shared="".join(f" · {x}" for x in shared))
    exact = ui("riven.sort_exact") if exact_ids else ""
    sec += riven_quotes.order_note(exact, approximate=approximate, same_status=bool(state))
    card.heading(lines, sec)
    if dual:
        cols.insert(0, "source")
    hdr = {
        "source": riven_quotes.source_column(),
        "state": ui("market.status"),
        "roll": ui("riven.rerolls"),
        "lv": ui("market.rank"),
    }
    headers = (
        ui("riven.buyout_column")
        + "".join(f"　{hdr[c]}" for c in cols)
        + ui("riven.seller_columns")
    )
    table = card.table(
        lines,
        ("value", *("value" for _ in cols), "name", "value", "timer"),
        headers.lstrip("　").split("　"),
    )
    display = DisplayRows("wr")
    for a, r in zip(chunk, recs, strict=True):
        name = (a.get("item") or {}).get("name") or whisper_item or weapon
        if (
            whisper_item
            and isinstance(name, str)
            and name
            and a.get("_source") != "rm"
            and not name.casefold().startswith(whisper_item.casefold())
        ):
            name = f"{whisper_item} {name}"
        card.listings[len(lines)] = auction_contact(a, name, dual=dual)
        cells = [r["price"], *[r[c] for c in cols], r["who"], r["rep"]]
        row = "· " + "　".join(cells).rstrip("　")
        age = ui("riven.listed_age", value_1=r["age"]) if r["age"] else ""
        table.members.append((len(lines), (*cells, age.lstrip("　")), False))
        display.items.append(
            dict(
                price=r["price"],
                seller=r["who"],
                reputation=r["rep"],
                status=r["state"],
                details=" · ".join(
                    v for v in (r["source"] if dual else "", r["roll"], r["lv"]) if v
                ),
                attributes="　".join(r["attrs"][:6]),
                age=age.strip(),
            )
        )
        row += age
        lines.append(row)
        if r["attrs"]:
            lines.append("　" + "　".join(r["attrs"][:6]))
    lines.append(ui("riven.stats_legend"))
    best = pool[0] if pool else None
    return (title, display.with_context(lines, table.members[0][0], -1), best)
