"""排行榜摘要和详情。"""

from __future__ import annotations

import json
from datetime import timedelta, timezone

from .. import i18n
from ..card_document import chart_volume, DisplayRows
from ..display_time import local_datetime, parse_iso
from ..ui_messages import ui

from .items import _item_name


# 排行分类键（用户输入口径，别改）→ 英文分类名
_RANK_CAT_EN = {
    "甲": "Warframe",
    "武器": "Weapon",
    "卡": "MOD",
    "部件": "Parts",
    "赋能": "Arcane",
    "主武": "Primary",
    "副武": "Secondary",
    "近战": "Melee",
    "遗物": "Relic",
}


def _short_t(t: str, hourly: bool) -> str:
    """把统计时间戳压短：日线只留 MM-DD，小时线留 MM-DD HH时。

    ``hourly`` 由**调用方按序列口径**给（不能按序列长度猜：48 小时线有 48 个点，
    比 90 天日线的点数还多，长度启发式会把小时线判成日线 —— 2026-10-23 修）。
    """
    s = t.strip() if isinstance(t, str) else ""
    dt = parse_iso(s)
    if dt is None:
        return s
    if not hourly:
        return dt.strftime("%m-%d")
    try:
        local = local_datetime(dt)
    except (ValueError, OSError, OverflowError):
        return ""
    if local.minute:
        return local.strftime("%m-%d %H:%M")
    return local.strftime(ui("trend.hour"))


# 图表行协议（见 core/render.py「图表行（§CHART）」一节）：格式层只产出**机器行**，
# 画图模式画真实折线图、文本模式展开回方块字 + 「最高/最低/最新」一行。
# JSON 一律 ASCII（ensure_ascii）—— 机器行不参与折行与列宽判定，含全角字符会撑爆卡宽。
def _timeline(rows: list[dict], *, hourly: bool) -> list[dict]:
    """仅在观测起止点之间补齐缺省时段，绝不凭空构造价格。"""
    if len(rows) < 2:
        return rows
    unit = timedelta(hours=1) if hourly else timedelta(days=1)
    max_steps = 48 if hourly else 90
    positions = []
    for row in rows:
        dt = parse_iso(row.get("t"))
        if dt is None:
            return rows
        try:
            pos = dt.astimezone(timezone.utc) if hourly else dt.date()
        except (ValueError, OverflowError):
            return rows
        if positions and (pos <= positions[-1] or (pos - positions[-1]) % unit):
            return rows
        positions.append(pos)
    if positions[-1] - positions[0] > unit * max_steps:
        return rows
    indexed = dict(zip(positions, rows, strict=True))
    timeline = []
    for index in range((positions[-1] - positions[0]) // unit + 1):
        slot = positions[0] + index * unit
        timeline.append(indexed.get(slot) or {"t": slot.isoformat(), "median": None})
    return timeline


def _chart_line(title: str, rows: list[dict], *, hourly: bool, unit: str = "p") -> str:
    """把统计行（``t`` / ``median`` / ``volume``）编成一条 §CHART 机器行。

    缺失或无效的中位价记作 ``null``，渲染时断开实线并以虚线提示中间无报价。
    """
    rows = _timeline(rows, hourly=hourly)
    labels = [_short_t(r.get("t") or "", hourly) for r in rows]
    values = [(r.get("median") or None) for r in rows]
    volumes = [chart_volume(r.get("volume")) for r in rows]
    data = {"title": title, "unit": unit, "labels": labels, "values": values}
    if any(v is not None for v in volumes):
        data["volumes"] = volumes
    return "§CHART" + json.dumps(data, ensure_ascii=True, separators=(",", ":"))


def _fmt_p(v) -> str:
    """价格显示：整数不带小数、小数留 1 位（118.667 → 118.7；空值 → —）。"""
    if not v:
        return "—"
    return f"{v:.1f}".rstrip("0").rstrip(".") + "p"


# 排行分类 → 标签判定（与 api_client.RANK_CATEGORIES 同口径，落盘行上直接过滤）
_RANK_TAG_PRED = {
    # 甲：WM 已下架整件 Prime 甲，实际交易物是套装
    "甲": lambda t: "warframe" in t and "set" in t and "mod" not in t,
    # 武器：整件（暮斩这类非 Prime 整件）+ 套装，排除蓝图/部件
    "武器": lambda t: (
        "weapon" in t and "mod" not in t and "blueprint" not in t and "component" not in t
    ),
    "卡": lambda t: "mod" in t,
    "部件": lambda t: "component" in t,
    "赋能": lambda t: "arcane_enhancement" in t,
    "主武": lambda t: "weapon" in t and "primary" in t and "mod" not in t,
    "副武": lambda t: "weapon" in t and "secondary" in t and "mod" not in t,
    "近战": lambda t: "weapon" in t and "melee" in t and "mod" not in t,
    "遗物": lambda t: "relic" in t,
}


def _rank_sort_key(r: dict) -> float:
    """排序价：只看当前价（48h 成交中位）—— 维护者明确要求按当前价格排序。"""
    return r.get("median48") or 0


# 价格排行入榜的最低 48h 成交笔数（2026-10-25 维护者定：MOD 榜首「均衡点 (Steam Pinnacle Pack)」1600p
# 只有零星成交，疑似 RMT 过账价）—— 冷门物品一两笔离谱成交不代表行情，不进榜
RANK_MIN_VOL48 = 3

RANK_MIN_VOL_NOTE = (
    f"※ 48 小时成交不足 {RANK_MIN_VOL48} 笔的物品不进榜（防冷门物品的刷单 / RMT 过账价把榜单带偏）"
)

_RANK_MIN_VOL_NOTE_EN = (
    f"※ Items with fewer than {RANK_MIN_VOL48} trades in 48h are left out "
    "(keeps wash trades / RMT prices on obscure items from skewing the rankings)"
)


def _rank_has_price(r: dict) -> bool:
    """无当前价（48h）的行不进榜（落盘层已滤，这里兜底）；成交笔数不足的也不进榜。"""
    if not r.get("median48"):
        return False
    vol = r.get("vol48")
    return vol is None or vol >= RANK_MIN_VOL48


def fmt_rank_overview(rows: list[dict]) -> tuple[str, list[str]]:
    """裸「排行」：甲 / 武器 / MOD卡 三组各前五（当前成交中位价降序）。

    卡组在落盘时已只保留 0 级成交（维护者要求「全部可交易的 0 级卡片」）。
    """
    groups = [
        ("甲", ui("rank.warframe")),
        ("武器", ui("rank.weapon")),
        ("卡", ui("rank.mod")),
    ]
    lines: list[str] = []
    tops: list[str] = []  # 卡首答案：各榜榜首
    empty = True
    for cat, title in groups:
        pred = _RANK_TAG_PRED[cat]
        sel = sorted(
            [r for r in rows if pred(set(r.get("tags") or [])) and _rank_has_price(r)],
            key=_rank_sort_key,
            reverse=True,
        )[:5]
        if not sel:
            continue
        empty = False
        # ◆ 行是 section（整行绘制、不参与列对齐），表头必须独立成行才能与
        # 数据列对齐
        lines.append(f"◆ {title}")
        lines.append(ui("rank.columns"))
        _tl = {
            "甲": ui("rank.warframes"),
            "武器": ui("rank.weapons"),
            "卡": ui("rank.mods"),
        }[cat]
        tops.append(f"{_tl} {_item_name(sel[0])} {_fmt_p(sel[0].get('median48'))}")
        for r in sel:
            name = _item_name(r)
            lines.append(
                "· "
                + "　".join(
                    [
                        name,
                        _fmt_p(r.get("median48")),
                        _fmt_p(r.get("min48")),
                        _fmt_p(r.get("max48")),
                        _fmt_p(r.get("median_prev")),
                    ]
                )
            )
    if empty:
        return (
            ui("rank.title"),
            [ui("rank.no_snapshot")],
        )
    # ★ 2026-10-03 口径注脚（选 A）：数据源 = statistics_closed 真实成交，
    #   不是 statistics_live 挂单价（第三方「加权平均价」实为后者，实测高 13~15%）。
    lines.insert(0, ui("rank.leaders") + "｜".join(tops))
    lines.append(ui("rank.overview_price_note"))
    lines.append(ui("rank.categories_note"))
    lines.append(ui("rank.trade_threshold", count=RANK_MIN_VOL48))
    return (ui("rank.overview_title"), lines)


def fmt_rank_table(category: str, rows: list[dict]) -> tuple[str, list[str]]:
    """分类价格榜：取 20 种按当前成交中位价降序。"""
    pred = _RANK_TAG_PRED.get(category)
    cat_title = (
        ui("rank.tc_category", category=ui("rank.category_" + _RANK_CAT_EN[category].lower()))
        if i18n.uses_tc_pack() and category in _RANK_CAT_EN
        else (
            f"{_RANK_CAT_EN.get(category, category)} Price Rankings"
            if i18n.is_en()
            else f"{category}价格排行"
        )
    )
    if not pred:
        return (cat_title, [ui("rank.unknown_category", v1=category)])
    sel = sorted(
        [r for r in rows if pred(set(r.get("tags") or [])) and _rank_has_price(r)],
        key=_rank_sort_key,
        reverse=True,
    )[:20]
    if not sel:
        return (
            cat_title,
            [ui("rank.no_trades")],
        )
    _top = sel[0]
    lines = [
        ui("rank.compact_leader", v1=_item_name(_top), v2=_fmt_p(_top.get("median48"))),
        ui("rank.compact_list_heading", v1=len(sel)),
        ui("rank.columns"),
    ]
    display = DisplayRows("rank")
    for r in sel:
        cells = (
            _item_name(r),
            *(_fmt_p(r.get(k)) for k in ("median48", "min48", "max48", "median_prev")),
        )
        lines.append("· " + "　".join(cells))
        display.items.append(
            dict(zip(("name", "price", "low", "high", "previous"), cells, strict=True))
        )
    # ★ 2026-10-03 口径注脚（同上）：真实成交↔挂单价 必须写明，防与挂单站对比误判。
    lines.append(ui("rank.list_price_note"))
    lines.append(ui("rank.trade_threshold", count=RANK_MIN_VOL48))
    return (cat_title, display.with_context(lines, 2, -2))
