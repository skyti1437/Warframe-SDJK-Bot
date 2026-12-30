"""市场订单、子件和交易私聊。"""

from __future__ import annotations

import sys
from typing import NamedTuple, Optional

from .. import i18n
from ..card_document import CardPage, DisplayRows
from ..market_contacts import ListingContact, item_text, public_name, whisper_target
from ..ui_messages import ui

from .common import page_window


# ---------------------------------------------------------------------------
# 市场输出
# ---------------------------------------------------------------------------


# 在线状态排序权重：游戏在线 > 网页在线 > 离线
_ONLINE_RANK = {"ingame": 0, "online": 1, "offline": 2}

_ONLINE_STATUSES = ("ingame", "online")

_REP_RANK = {"ingame": 0, "online": 0, "offline": 1}


def market_int(value) -> Optional[int]:
    """市场非负整数字段，兼容十进制串并保留零。"""
    if isinstance(value, str) and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            return None
    return value if type(value) is int and value >= 0 else None


def market_auctions(rows, *, riven: bool) -> list[dict]:
    """把有效报价统一为整数；缺价或词条结构损坏的挂单不能参与筛选和密语。"""
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        buyout = market_int(row.get("buyout_price"))
        start = market_int(row.get("starting_price"))
        if (row.get("buyout_price") is not None and not buyout) or not (buyout or start):
            continue
        item, owner = row.get("item"), row.get("owner") or {}
        if not isinstance(item, dict) or not isinstance(owner, dict):
            continue
        if not isinstance(owner.get("status", ""), str):
            continue
        if riven:
            attrs = item.get("attributes") or []
            if not isinstance(attrs, list) or any(
                not isinstance(a, dict)
                or not isinstance(a.get("url_name"), str)
                or type(a.get("positive")) is not bool
                or type(a.get("value")) not in (int, float)
                or not -sys.float_info.max <= a["value"] <= sys.float_info.max
                for a in attrs
            ):
                continue
        else:
            raw_el = item.get("element")
            item = {
                **item,
                "element": raw_el if isinstance(raw_el, str) else "",
                "damage": market_int(item.get("damage")),
                "having_ephemera": item.get("having_ephemera") is True,
            }
        result.append(
            {**row, "item": item, "owner": owner, "buyout_price": buyout, "starting_price": start}
        )
    return result


def active_auctions(rows: list[dict]) -> list[dict]:
    """仅保留可见、未关闭且可直接买断的一口价挂单（排除纯竞价与起拍单）。"""
    return [
        r
        for r in rows
        if r.get("visible") is not False
        and r.get("closed") is not True
        and market_int(r.get("buyout_price"))
    ]


def _listing_summary(pool, kind, *, total=None):
    """以最立即可交易档位作主答案；网页在线或离线档位标明仅参考。"""
    auction = kind == "auction"
    participant = "owner" if auction else "user"
    prices = {status: [] for status in _ONLINE_RANK}
    counts = dict.fromkeys(_ONLINE_RANK, 0)
    for row in pool:
        status = (row.get(participant) or {}).get("status")
        if status not in counts:
            status = "offline"
        counts[status] += 1
        value = market_int(row.get("buyout_price") if auction else row.get("platinum"))
        if value:
            prices[status].append(value)
    tier = next((s for s in _ONLINE_RANK if counts[s]), "offline")
    quotes = sorted(prices[tier])
    status = _status_names()[tier]
    lang = i18n.current_lang()
    label, median, reference = {
        "zh": (
            {"buy": "最高价", "sell": "最低价", "auction": "最低一口价"},
            "中位",
            "仅参考",
        ),
        "tc": (
            {"buy": "最高價", "sell": "最低價", "auction": "最低直購價"},
            "中位",
            "僅供參考",
        ),
    }.get(
        lang,
        (
            {"buy": "Highest price", "sell": "Lowest price", "auction": "Lowest buyout"},
            "Median",
            "reference only",
        ),
    )
    title = status
    if quotes:
        title = f"{label[kind]} ({status})" if lang == "en" else status + label[kind]
        value = f"{quotes[-1] if kind == 'buy' else quotes[0]}p"
    else:
        value = "—"
    if tier != "ingame":
        value += f" ({reference})" if lang == "en" else f"（{reference}）"
    if quotes and not auction and tier != "offline":
        mid = (quotes[(len(quotes) - 1) // 2] + quotes[len(quotes) // 2]) / 2
        value += f"｜{median} {mid:g}p"
    n, size = counts["ingame"], total if total is not None else len(pool)
    if lang == "en":
        count = f"{n} in game ({size} total)"
    elif lang == "tc":
        count = f"遊戲內 {n}／{size} 筆"
    else:
        count = f"游戏内 {n}/{size} {'条' if auction else '单'}"
    return f"◆ {title}" + ui("common.label_separator") + f"{value}｜{count}"


def _rep_txt(rep) -> str:
    """WM 信誉值展示：``信46``。"""
    try:
        return ui("market.orders.reputation", count=int(rep or 0))
    except (TypeError, ValueError, OverflowError):
        return ""


def wm_best_price(orders: list[dict], kind: str) -> Optional[int]:
    """取与单件查询**展示口径完全一致**的最优价。

    排序规则同 ``fmt_wm_orders``：在线档位优先（ingame > online > offline），
    同档在售取最低 / 收购取最高——即单独搜部件时列表第一行的那个价格
    （2026-09-14 玩家反馈套装部件参考价与单件查询对不上：之前取全量绝对
    最值，2p/10p 的离线陈年老单把数字拉低）。
    """
    pool = [o for o in orders if o.get("order_type") == kind and o.get("visible", True)]
    if not pool:
        return None
    if kind == "buy":
        pool.sort(
            key=lambda o: (
                _ONLINE_RANK.get((o.get("user") or {}).get("status", ""), 3),
                -o["platinum"],
            )
        )
    else:
        pool.sort(
            key=lambda o: (
                _ONLINE_RANK.get((o.get("user") or {}).get("status", ""), 3),
                o["platinum"],
            )
        )
    return pool[0]["platinum"]


def _strip_common_prefix(names: list[str]) -> list[str]:
    """去掉一组名称的公共前缀词（「圣英 Prime 枪管 / 圣英 Prime 刀刃」→「枪管 / 刀刃」）。

    按空格分词、逐词取最长公共前缀；至少保留每个名字的最后一个词；少于 2 个名字不剥。
    """
    toks = [n.split(" ") for n in names]
    if len(toks) < 2:
        return list(names)
    k = 0
    while all(len(t) > k + 1 for t in toks) and len({t[k] for t in toks}) == 1:
        k += 1
    return [" ".join(t[k:]) for t in toks]


def dps_removal_label(full, without, *, decimals: int = 0) -> str:
    """格式化同一工况下拆掉单张 MOD 后的 DPS 和相对变化。"""
    if without is None:
        return "⟦n⟧—⟦/n⟧"
    dps = f"{without:,.{decimals}f}"
    if not full:
        return dps
    change = round((without / full - 1) * 100, 1)
    if not change:
        return f"{dps} · ⟦n⟧0.0%⟦/n⟧"
    color = "m" if change < 0 else "y"
    return f"{dps} · ⟦{color}⟧{change:+.1f}%⟦/{color}⟧"


def dps_removal_columns(full, without, *, settled=True) -> tuple[str, str]:
    dps, _, change = dps_removal_label(full, without).partition(" · ")
    if without is not None and not settled:
        change = ui("riven.analysis.within_variation")
    return dps, change or "—"


def limit_notes(lines: list[str], limit: int = 3) -> list[str]:
    """把卡内所有「※ 注脚」收口到卡尾，且最多 ``limit`` 行（多出的并进最后一行，用「；」连接）。

    ``※ ⚠`` 警示行不参与合并（它是需要用户行动的判定，单独成行、排在注脚之后）。
    """
    body = [x for x in lines if not x.startswith("※")]
    notes = [x for x in lines if x.startswith("※") and not x.startswith("※ ⚠")]
    warns = [x for x in lines if x.startswith("※ ⚠")]
    if len(notes) > limit:
        tail = "；".join(x[1:].strip() for x in notes[limit - 1 :])
        notes = [*notes[: limit - 1], "※ " + tail]
    return [*body, *notes, *warns]


def fmt_wm_set_parts(
    rows: list[dict], *, semantic: CardPage | None = None, lines=None
) -> list[str]:
    """套装查询附带的「部件参考价」表（2026-09-14 维护者要求：查套装默认输出
    套装单的同时把分件价一起给；单独查「wm 席瓦蓝图」再走单件查询）。

    口径：每件部件取 ``wm_best_price``（在线档位优先、同档价格最优），
    **与单独搜该部件时列表第一行的价格完全一致**；不标注在线状态
    （同日玩家反馈「不用特地标记在不在线」）。

    排版（2026-10-11 卡片改版）：「部件｜在售｜收购」三列表，部件名去掉套装公共前缀
    （「圣英 Prime 枪管」→「枪管」）；没有的价格写「—」，两边都没有挂单的整行写「暂无挂单」。
    """
    lines = [] if lines is None else lines
    if not rows:
        return lines
    card = semantic or CardPage("wm", "market", "WARFRAME.MARKET")
    names = _strip_common_prefix([r.get("name") or "?" for r in rows])
    card.section(lines, ui("market.parts"))
    table = card.table(
        lines,
        ("product", "value", "value"),
        [ui(f"market.{key}") for key in ("part", "sell", "buy")],
    )
    for r, name in zip(rows, names):
        card.records.append(dict(r))
        if r.get("sell") is None and r.get("buy") is None:
            table.append(lines, (name, ui("market.no_orders")))
            continue
        sell = f"{r['sell']}p" if r.get("sell") is not None else "—"
        buy = f"{r['buy']}p" if r.get("buy") is not None else "—"
        table.append(lines, (name, sell, buy))
    lines.append(ui("market.single_part"))
    return lines


# 遗物精炼档（WM 订单的 subtype）与墨染标签——2026-09-25
_RELIC_SUBTYPE_CN = {"intact": "完整", "exceptional": "优良", "flawless": "无瑕", "radiant": "光辉"}

_RELIC_SUBTYPE_EN = {
    "intact": "Intact",
    "exceptional": "Exceptional",
    "flawless": "Flawless",
    "radiant": "Radiant",
}

_MORAN_SUBTYPE = "atragraph"  # 墨染 Mod（Foil/Atragraph）


def _status_names() -> dict:
    """普通挂单、紫卡和玄骸共用的 Warframe Market 状态名称。"""
    return {status: ui("market.status." + status) for status in ("ingame", "online", "offline")}


class _OrderTags(NamedTuple):
    quantity: str
    rank: str
    subtype: str
    status: str


def fmt_wm_orders(
    item_name: str,
    orders: list[dict],
    *,
    buy: bool = False,
    page: int = 1,
    page_size: int = 10,
    quantity: Optional[int] = None,
    rank: Optional[int] = None,
    refinement: Optional[str] = None,
    moran: bool = False,
    notes: Optional[list] = None,
    whisper_item: str = "",
    semantic: CardPage | None = None,
) -> tuple[str, list[str], Optional[dict], list[dict]]:
    """整理 WM 订单：在线优先、价格其次，并标注卖家信誉与在线状态。

    排序口径（玩家反馈「做了价格排序但没做在线排序」）：
      先按「在线状态」分档（游戏在线 > 网页在线 > 离线），档内再按价格升序
      （收购单为降序）。这样最上面永远是能立刻交易的人。

    过滤口径：
      · ``rank``：MOD/赋能的品级（0~maxRank；赋能满级是 5 不是 10）
      · ``refinement``：遗物精炼档（WM subtype：intact/exceptional/flawless/radiant）
      · ``moran``：只列墨染 Mod（subtype=atragraph）
      · ``notes``：调用方给卡面的补充说明（如「该物品没有精炼等级，已忽略」）

    Returns:
        ``(标题, 行, 最低价订单, 订单池)``——第三项用于 ``-r`` 密语生成；
        第四项是排序/filter 后的完整订单池（在线优先同展示顺序），2026-09-14
        维护者要求 ``-r`` 给前 5 个卖家各生成一条密语，不只第一个。
    """
    kind = "buy" if buy else "sell"
    pool = [o for o in orders if o.get("order_type") == kind and o.get("visible", True)]
    if rank is not None and rank >= 0:
        pool = [o for o in pool if market_int(o.get("mod_rank")) == rank]
    if quantity:
        pool = [o for o in pool if (market_int(o.get("quantity", 1)) or 0) >= quantity]
    if refinement:
        pool = [o for o in pool if str(o.get("subtype") or "") == refinement]
    if moran:
        pool = [o for o in pool if str(o.get("subtype") or "") == _MORAN_SUBTYPE]
    pool.sort(
        key=lambda o: (
            _ONLINE_RANK.get(o.get("user", {}).get("status", ""), 3),
            -o["platinum"] if buy else o["platinum"],
        )
    )
    status_cn = _status_names()
    total = len(pool)
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
    chunk = pool[(page - 1) * page_size : page * page_size]
    title = ui("market.orders.title." + kind, item=item_name, page=page, pages=pages, total=total)
    direction = ui("market.sort.descending" if buy else "market.sort.ascending")
    sort_note = ui("market.orders.sort_note", direction=direction)
    side = ui("market.orders.buyer" if buy else "market.orders.seller")
    if not pool:
        # 空结果：原因 + 怎么改（卡片化的「查不到」，见 AGENTS 行文法）
        lines = [ui("market.orders.empty." + kind)]
        lines += [f"※ {n}" for n in (notes or [])]
        lines.append(ui("market.orders.adjust_filters"))
        return (title, lines, None, pool)

    lines = []
    card = semantic or CardPage("wm", "market", "WARFRAME.MARKET")
    summary = _listing_summary(pool, kind)
    card.summary(lines, summary)

    # —— 明细表：整页全相同的列不写（相同的值并进区块标题）——
    def _tags(o: dict) -> _OrderTags:
        sub = str(o.get("subtype") or "")
        tag = (_RELIC_SUBTYPE_EN if i18n.is_en() else _RELIC_SUBTYPE_CN).get(sub) or (
            ui("market.atragraph_tag") if sub == _MORAN_SUBTYPE else ""
        )
        if i18n.uses_tc_pack() and sub in _RELIC_SUBTYPE_EN:
            from ..game_terms import language_term

            quality = dict(
                zip(_RELIC_SUBTYPE_EN, ("Bronze", "Silver", "Gold", "Platinum"), strict=True)
            )
            tag = language_term(f"/Lotus/Language/Relics/VoidProjectionQuality_{quality[sub]}").text
        rk = (
            ui("market.orders.rank_value", rank=o["mod_rank"])
            if o.get("mod_rank") is not None
            else ""
        )
        return _OrderTags(
            f"×{o['quantity']}" if (market_int(o.get("quantity")) or 0) > 1 else "",
            rk,
            tag,
            status_cn.get((o.get("user") or {}).get("status", ""), status_cn["offline"]),
        )

    rows_t = [_tags(o) for o in chunk]
    shared: list[str] = []  # 整页相同的等级 / 档位：并进区块标题
    cols: list[int] = []  # 要写的可变列：0 数量 / 1 等级 / 2 档位 / 3 状态
    for ci in range(4):
        vals = {r[ci] for r in rows_t}
        if ci == 0:
            if vals != {""}:  # 数量：任一行 >1 才出列
                cols.append(0)
        elif len(vals) > 1:
            cols.append(ci)
        elif ci != 3 and next(iter(vals)):
            shared.append(next(iter(vals)))
    state = "" if 3 in cols else rows_t[0][3]  # 整页同一状态：写进标题（「游戏在线卖单」）
    detail = "".join(f" · {value}" for value in shared)
    if i18n.uses_tc_pack():
        sec = ui("market.orders.section." + kind, state=state, detail=detail)
        sec += (
            ui("market.orders.details.price", direction=direction)
            if state
            else f"（遊戲中優先，價格{direction}）"
        )
    elif i18n.is_en():
        sec = f"◆ {state + ' ' if state else ''}{'Buy Orders' if buy else 'Sell Orders'}"
        sec += detail
        _dir = direction
        sec += f" (price {_dir})" if state else f" (in-game first, price {_dir})"
    else:
        sec = f"◆ {state}{'收购单' if buy else '卖单'}" + detail
        sec += (
            f"（{'价格降序' if buy else '价格升序'}）"
            if state
            else (f"（游戏在线优先，价格{'降序' if buy else '升序'}）")
        )
    card.heading(lines, sec)
    names = {
        0: ui("market.orders.quantity"),
        1: ui("market.orders.rank"),
        2: ui("market.orders.refine"),
        3: ui("market.orders.status"),
    }
    header = len(lines)
    lines.append(
        ui("market.orders.price_header")
        + "".join(f"　{names[c]}" for c in cols)
        + ui("market.orders.seller_header", side=side)
    )
    display = DisplayRows("wm", intro=[summary, sec])
    for o, r in zip(chunk, rows_t):
        user = o.get("user", {}) or {}
        price = f"{o['platinum']}p"
        seller = public_name(user) or "—"
        reputation = _rep_txt(user.get("reputation"))
        cells = [price, *[r[c] for c in cols], seller, reputation]
        # 展示顺序与原快捷密语号保持一致，密语、账号对象与站点用户 ID 不进入行数据。
        slot = len(display.items) + 1
        display.items.append(
            dict(
                key=f"{kind}-{page}-{slot}",
                number=str(slot),
                side=side,
                seller=seller,
                price=price,
                amount=o.get("platinum"),
                unit="p",
                quantity=r.quantity or ("×1" if market_int(o.get("quantity")) == 1 else "—"),
                details=" · ".join(filter(None, (r.rank, r.subtype))),
                status=r.status,
                reputation=reputation,
                ingame=user.get("status") == "ingame",
            )
        )
        card.listings[len(lines)] = ListingContact(
            user.get("status") == "ingame",
            build_whisper(o, whisper_item or item_name, sell=buy),
            buyer=buy,
        )
        lines.append("· " + "　".join(cells).rstrip("　"))
    card.table_from_lines(
        lines, ("value", *("value" for _ in cols), "name", "value"), header, len(lines)
    )
    lines.append(sort_note)
    for note in notes or []:
        lines.append(f"※ {note}")
    best = pool[0] if pool else None
    return (title, display.attach(lines), best, pool)


WM_WHISPER_BUY = '/w {name} Hi! I want to buy: "{item}" for {plat} platinum. (warframe.market)'

WM_WHISPER_SELL = '/w {name} Hi! I want to sell: "{item}" for {plat} platinum. (warframe.market)'


def build_whisper(order: dict, item_name: str, *, sell: bool = False) -> str:
    """生成快捷交易密语。

    尾部括号标注**数据来源站**：这些价格/在线状态来自 warframe.market，
    不是 warframe.com 官网（旧模板错写成 warframe.com，会被卖家当成骗子）。
    """
    name = public_name(order.get("user"))
    item = item_text(item_name)
    if not name or not item:
        return ""
    tmpl = WM_WHISPER_SELL if sell else WM_WHISPER_BUY
    return tmpl.format(
        name=whisper_target(name),
        item=item,
        plat=order.get("platinum", "?"),
    )
