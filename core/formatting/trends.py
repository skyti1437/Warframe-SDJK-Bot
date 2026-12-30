"""市场走势与图表。"""

from __future__ import annotations

import sys

from .. import i18n
from ..card_document import chart_volume
from ..ui_messages import ui

from .ranks import _chart_line, _short_t


def normalize_trend_stats(stats: dict) -> dict:
    """同一组成交样本供摘要和折线使用。失效价格按既有协议记为缺点。"""

    def price(value):
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                return 0
        return value if type(value) in (int, float) and 0 < value <= sys.float_info.max else 0

    return {
        period: [
            {
                **row,
                "volume": chart_volume(row.get("volume")),
                **{field: price(row.get(field)) for field in ("median", "avg", "min", "max")},
            }
            for row in stats.get(period) or ()
            if isinstance(row, dict)
        ]
        for period in ("h48", "d90")
    }


def fmt_trend(name: str, stats: dict, summary: dict) -> tuple[str, list[str]]:
    """单个物品的价格趋势（v1 统计 48h + 90d）。"""
    h48 = stats.get("h48") or []
    d90 = stats.get("d90") or []
    title = ui("trend.title", name=f"{name}")
    if not h48 and not d90:
        return (
            title,
            [
                ui("trend.empty"),
                ui("trend.retry"),
            ],
        )
    lines = []
    s = summary
    count = s["vol48"] if not h48 or any(r.get("volume") is not None for r in h48) else "—"
    if s["median48"]:
        headline = ui("trend.trades_48h", value_1=f"{count}", value_2=f"{s['median48']}")
    elif i18n.uses_tc_pack():
        headline = f"◆ 近 48 小時：{count} 筆成交｜暫無有效中位價"
    elif i18n.is_en():
        headline = f"◆ Last 48h: {count} trades｜No valid median"
    else:
        headline = f"◆ 近 48 小时：{count} 笔成交｜暂无有效中位价"
    lines.append(
        headline + (ui("trend.average_90d", value_1=f"{s['avg90']}") if s.get("avg90") else "")
    )
    if s.get("change"):
        arrow = "▲" if s["change"] > 0 else "▼"
        span = s.get("base_span") or ui("trend.range")
        span_id = {"90 天": "trend.period_days", "48 小时": "trend.period_hours"}.get(span)
        if span_id:
            span = ui(span_id)
        values = {"arrow": arrow, "change": abs(s["change"]), "latest": s["last"]}
        if s.get("base"):
            lines.append(ui("trend.change_base", **values, period=span, base=s["base"]))
        else:
            lines.append(ui("trend.change_first", **values, base=s["first"]))
    charts = []
    if sum(1 for r in h48 if r["median"]) >= 2:
        charts.append(_chart_line(ui("trend.chart_48h"), h48, hourly=True))
    if sum(1 for r in d90 if r["median"]) >= 2:
        charts.append(_chart_line(ui("trend.chart_90d"), d90, hourly=False))
    if charts:
        lines.append(ui("trend.chart"))
        lines += charts
    rows = []
    best = [r for r in (d90 or h48) if r["volume"]]
    if best:
        peak = max(best, key=lambda r: r["volume"])
        rows.append(
            ui(
                "trend.peak",
                value_1=f"{_short_t(peak['t'], not d90)}",
                value_2=f"{peak['volume']}",
                value_3=f"{peak['median']}" if peak["median"] else "—",
            )
        )
    lo = min((r for r in h48 if r["min"]), key=lambda r: r["min"], default=None)
    if lo:
        rows.append(
            ui("trend.minimum", value_1=f"{lo['min']}", value_2=f"{_short_t(lo['t'], True)}")
        )
    if rows:
        lines.append(ui("trend.highlights"))
        lines += rows
    if not (s.get("median48") or s.get("avg90")):
        lines.append(ui("trend.source"))
    elif i18n.uses_tc_pack():
        lines.append(
            "※ warframe.market 成交統計｜48 小時取每小時中位價的平均值，90 天取每日均價的平均值。缺值不計。"
        )
    elif i18n.is_en():
        lines.append(
            "※ warframe.market trades · 48h averages hourly medians. "
            "90d averages daily means. Missing prices are excluded."
        )
    else:
        lines.append(
            "※ warframe.market 成交统计｜48 小时取每小时中位价的平均值，90 天取每日均价的平均值。缺值不计。"
        )
    return (title, lines)
