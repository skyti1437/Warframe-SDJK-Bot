"""汇总各栏目并隔离单栏故障。"""

from __future__ import annotations

import time
from typing import Optional

from ..logging_compat import logger

from .alerts import _parse_alerts, _parse_invasions
from .bounties import _parse_syndicate_missions
from .calendar import _parse_calendar
from .conquests import _parse_archimedea
from .cycles import cetus_cycle, duviri_cycle, earth_cycle, vallis_cycle, zariman_cycle
from .descendia import _parse_descendia
from .events import _parse_conclave, _parse_goals, _parse_void_storms
from .missions import _parse_fissures
from .news import _parse_construction, _parse_news
from .nightwave import _parse_nightwave
from .sorties import _parse_sortie
from .synthesis import _parse_synth
from .times import _current_entry, _iso_of, _ms
from .vendors import (
    _parse_clan_rewards,
    _parse_daily_deals,
    _parse_flash_sales,
    _parse_prime_vault,
    _parse_void_trader,
)


# ---------------------------------------------------------------------------
# 总入口
# ---------------------------------------------------------------------------


# 各 section 解析失败时的空值（与正常产物同型，下游 `or {}` / `or []` 照常工作）
_SECTION_EMPTY_LIST = frozenset(
    {
        "fissures",
        "dailyDeals",
        "alerts",
        "invasions",
        "news",
        "synthTargets",
        "syndicateMissions",
        "voidStorms",
        "goals",
        "conclaveChallenges",
        "clanRewards",
        "flashSales",
    }
)


def parse_worldstate(raw: dict, now_ms: Optional[int] = None) -> dict:
    """DE 原始 worldstate -> 归一化 bundle（键与 warframestat.us 端点同名）。

    每个 section 经 :func:`_section` 独立兜底（失败置空 + 记日志，不整包失败）。
    """
    # 同一线程可嵌套处理另一份快照。每次解析持有自己的故障集合。
    failed: set[str] = set()

    def _section(name, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # 单栏失败时返回同类型空值，其他栏目继续处理。
            logger.warning("worldstate section %s 解析失败，已置空：%r", name, exc)
            failed.add(name)
            if name == "timestamp":
                return ""
            return [] if name in _SECTION_EMPTY_LIST else {}

    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    raw = raw if isinstance(raw, dict) else {}

    def _list(key: str) -> list:
        v = raw.get(key)
        return v if isinstance(v, list) else []

    by_tag: dict[str, list] = {}
    for row in _list("SyndicateMissions"):
        if isinstance(row, dict) and isinstance(tag := row.get("Tag"), str):
            by_tag.setdefault(tag, []).append(row)
    syndicates = {tag: _current_entry(rows, now_ms) for tag, rows in by_tag.items()}
    cetus_end = _ms(syndicates.get("CetusSyndicate", {}).get("Expiry"))
    if cetus_end is None:
        # 旧的赏金板仍可作为平原昼夜的时间锚点；任务与种子仅取当前轮。
        cetus_end = max(
            (
                end
                for row in by_tag.get("CetusSyndicate", [])
                if (end := _ms(row.get("Expiry"))) is not None and end <= now_ms
            ),
            default=None,
        )
    cetus = _section("cetusCycle", cetus_cycle, cetus_end, now_ms)
    zariman = syndicates.get("ZarimanSyndicate") or {}

    def _conquest(kind: str) -> dict:
        entries = (c for c in _list("Conquests") if isinstance(c, dict) and c.get("Type") == kind)
        return _parse_archimedea(_current_entry(entries, now_ms), kind)

    def _sortie(key: str) -> dict:
        entry = _current_entry(_list(key), now_ms)
        return _parse_sortie(entry, archon=key == "LiteSorties") if entry else {}

    def _trader() -> dict:
        visits = [
            r
            for r in _list("VoidTraders")
            if isinstance(r, dict)
            and (start := _ms(r.get("Activation"))) is not None
            and (end := _ms(r.get("Expiry"))) is not None
            and start < end
        ]
        entry = _current_entry(visits, now_ms) or min(
            (r for r in visits if _ms(r["Activation"]) > now_ms),
            key=lambda r: _ms(r["Activation"]),
            default={},
        )
        return _parse_void_trader(entry, now_ms)

    bundle = {
        "timestamp": _section("timestamp", _iso_of, raw, "Time"),
        "cetusCycle": cetus,
        "earthCycle": _section("earthCycle", earth_cycle, cetus),
        "zarimanCycle": _section(
            "zarimanCycle",
            lambda: zariman_cycle(zariman.get("Seed"), _ms(zariman.get("Expiry")), now_ms),
        ),
        "vallisCycle": _section("vallisCycle", vallis_cycle, now_ms),
        "cambionCycle": {
            "state": "fass" if cetus["isDay"] else "vome",
            "expiry": cetus["expiry"],
            "timeLeft": cetus["timeLeft"],
        }
        if cetus
        else {},
        "duviriCycle": _section("duviriCycle", duviri_cycle, now_ms),
        "fissures": _section("fissures", _parse_fissures, raw),
        "sortie": _section("sortie", _sortie, "Sorties"),
        "archonHunt": _section("archonHunt", _sortie, "LiteSorties"),
        "voidTrader": _section("voidTrader", _trader),
        "dailyDeals": _section("dailyDeals", _parse_daily_deals, raw),
        "nightwave": _section("nightwave", _parse_nightwave, raw.get("SeasonInfo") or {}),
        "alerts": _section("alerts", _parse_alerts, raw),
        "invasions": _section("invasions", _parse_invasions, raw, now_ms),
        "news": _section("news", _parse_news, raw),
        "constructionProgress": _section("constructionProgress", _parse_construction, raw, now_ms),
        "synthTargets": _section("synthTargets", _parse_synth, raw),
        "syndicateMissions": _section(
            "syndicateMissions",
            _parse_syndicate_missions,
            {"SyndicateMissions": syndicates.values()},
        ),
        "deepArchimedea": _section("deepArchimedea", _conquest, "CT_LAB"),
        "temporalArchimedea": _section("temporalArchimedea", _conquest, "CT_HEX"),
        "descendia": _section("descendia", _parse_descendia, _list("Descents"), now_ms),
        "calendar": _section(
            "calendar",
            lambda: _parse_calendar(_current_entry(_list("KnownCalendarSeasons"), now_ms), now_ms),
        ),
        "voidStorms": _section("voidStorms", _parse_void_storms, raw, now_ms),
        "goals": _section("goals", _parse_goals, raw, now_ms),
        "conclaveChallenges": _section("conclaveChallenges", _parse_conclave, raw, now_ms),
        "primeVault": _section("primeVault", _parse_prime_vault, raw, now_ms),
        "clanRewards": _section("clanRewards", _parse_clan_rewards, raw, now_ms),
        "flashSales": _section("flashSales", _parse_flash_sales, raw, now_ms),
        "arbitration": None,  # 同上
        "steelPath": None,  # 钢铁之路轮换为外部数据
    }
    if "cetusCycle" in failed:  # 地球 / 魔胎之境由希图斯派生，母段坏了它们也不可信
        failed |= {"earthCycle", "cambionCycle"}
    bundle["_failed"] = sorted(failed)
    return bundle


def next_update_ms(raw: dict, bundle: dict, now_ms: int) -> Optional[int]:
    """原包可继续复用，栏目在最早的开场、结束或换相边界重算。"""
    edges = [
        _ms((bundle.get(key) or {}).get("expiry"))
        for key in ("cetusCycle", "vallisCycle", "duviriCycle")
    ]
    for key in (
        "SyndicateMissions",
        "VoidStorms",
        "Sorties",
        "LiteSorties",
        "Invasions",
        "VoidTraders",
        "Conquests",
        "Descents",
        "KnownCalendarSeasons",
        "Goals",
        "PrimeVaultTraders",
    ):
        rows = raw.get(key)
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    edges.extend(
                        _ms(row.get(field)) for field in ("Activation", "Expiry", "GracePeriod")
                    )
    return min((v for v in edges if v is not None and v > now_ms), default=None)
