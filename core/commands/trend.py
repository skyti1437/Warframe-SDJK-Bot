# -*- coding: utf-8 -*-
"""按等级分档的价格趋势卡片（所有等级共用同一次统计请求）。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .. import i18n
from ..formatters import fmt_trend, market_int, normalize_trend_stats
from ..card_text import parse_chart
from .base import Reply

# 仅识别显式等级后缀，避免误伤「Lith R1」等遗物名。
RANK = re.compile(r"(?:等级|等級|rank=)([0-9]{1,2})$", re.I)


def item_rank(name):
    match = RANK.fullmatch(name.split()[-1]) if name else None
    if not match:
        return name, None
    return name[: -len(match[0])].strip(), int(match[1])


def _text(zh, tc, en):
    return tc if i18n.uses_tc_pack() else en if i18n.is_en() else zh


def trend_hint():
    return _text(
        "试试「走势 膛线」，末尾加「等级0」可查未升级的卡。",
        "試試「走勢 膛線」，末尾加「等級0」可查未升級的卡。",
        'Try "trend Serration". Append "rank=0" for an unranked mod.',
    )


def _label(rank):
    if rank is None:
        return _text("未分级", "未分級", "Unranked item")
    return _text(f"{rank} 级", f"{rank} 級", f"Rank {rank}")


def _arg(rank):
    return _text(f"等级{rank}", f"等級{rank}", f"rank={rank}")


@dataclass
class TrendReply(Reply):
    trend_rank: str = ""
    trend_cards: dict[str, tuple[str, list[str]]] = field(default_factory=dict)


def _group_trades(stats):
    groups = {}
    for period, rows in normalize_trend_stats(stats).items():
        for row in rows:
            rank = market_int(row.get("rank"))
            if row.get("rank") is not None and (rank is None or rank > 99):
                continue
            groups.setdefault(rank, {"h48": [], "d90": []})[period].append(row)
    return groups or {None: {"h48": [], "d90": []}}


def _activity(entry):
    rank, periods = entry
    return (
        *(sum(r["volume"] or 0 for r in periods[key] if r["median"]) for key in ("h48", "d90")),
        -1 if rank is None else rank,
    )


def trend_reply(name, stats, summarize, requested, footer):
    groups = _group_trades(stats)
    if requested is not None and requested not in groups:
        ordered = sorted(groups, key=lambda r: (r is not None, r or 0))
        available = " / ".join(_label(r) for r in ordered)
        return Reply(
            raw_text=_text(
                f"没有该等级的成交统计。当前可查 {available}。",
                f"沒有此等級的成交統計。目前可查 {available}。",
                f"No statistics for that rank. Available: {available}.",
            )
        )
    # 优先选 48h 成交最活跃、其次 90d 最活跃的等级，绝不把不同等级混在一条均价里。
    chosen = requested if requested is not None else max(groups.items(), key=_activity)[0]
    cards = {}
    for rank, periods in sorted(
        groups.items(), key=lambda pair: (pair[0] is not None, pair[0] or 0)
    ):
        label = _label(rank)
        suffix = f" · {label}" if rank is not None or len(groups) > 1 else ""
        title, lines = fmt_trend(name + suffix, periods, summarize(periods))
        cards[label] = (title, lines)
    title, raw = cards[_label(chosen)]
    lines = list(raw)
    if any(None in chart["values"] for line in raw if (chart := parse_chart(line))):
        lines.append(
            _text(
                "※ 虚线或空档表示该时段没有有效成交价，不计为零。",
                "※ 虛線或空白表示該時段沒有有效成交價，不計為零。",
                "※ Dashes or gaps mark missing trade prices. They do not count as zero.",
            )
        )
    others = " / ".join(_arg(r) for r in sorted(k for k in groups if k is not None and k != chosen))
    if others:
        lines.append(
            _text(
                f"※ 仅统计当前等级。末尾加 {others} 可切换等级。",
                f"※ 僅統計目前等級。末尾加 {others} 可切換等級。",
                f"※ All figures are for one rank. Append {others} to switch.",
            )
        )
    return TrendReply(title, lines, footer=footer, trend_cards=cards, trend_rank=_label(chosen))
