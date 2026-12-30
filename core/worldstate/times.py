"""DE 时间值、有效区间和记录标识。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from ..display_values import format_countdown


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _ms(value: Any) -> Optional[int]:
    """{"$date": {"$numberLong": "..."}} / {"$date": ISO 串或数字} / 秒级整数 -> 毫秒时间戳。

    ★ 2026-10-11（B6 健壮性）：Mongo 扩展 JSON 的 ``$date`` 也可能直接是 ISO 字符串
    （``{"$date": "2026-10-11T01:00:00Z"}``）或裸数字；旧实现对字符串调 ``.get`` 抛
    AttributeError ⇒ 整包解析失败。现在三种形态都认，认不出返回 None。
    """
    mongo_ms = False
    if isinstance(value, dict):
        value = value.get("$date")
        if isinstance(value, dict):
            value = value.get("$numberLong")
            mongo_ms = True
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip().lstrip("-").isdigit():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        try:
            ms = (dt - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(milliseconds=1)
            return ms if -62135596800000 <= ms < 253402300800000 else None
        except (ValueError, OSError, OverflowError):
            return None
    try:
        num = value if isinstance(value, float) else int(value)
        if not mongo_ms and abs(num) < 10**11:
            num *= 1000
        ms = int(num)
    except (TypeError, ValueError, OverflowError):
        return None
    return ms if -62135596800000 <= ms < 253402300800000 else None


def _iso(ms: Optional[int]) -> str:
    if ms is None:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def _iso_of(raw: dict, key: str) -> str:
    return _iso(_ms((raw or {}).get(key)))


def _in_window(row: dict, now_ms: int, start_key="Activation", end_key="Expiry") -> bool:
    """仅有一个边界的旧记录按该边界判断。"""
    start, end = _ms(row.get(start_key)), _ms(row.get(end_key))
    return (row.get(start_key) in (None, "") or start is not None and start <= now_ms) and (
        row.get(end_key) in (None, "") or end is not None and now_ms < end
    )


def _current_entry(rows, now_ms: int) -> dict:
    return max(
        (r for r in rows if isinstance(r, dict) and _in_window(r, now_ms)),
        key=lambda r: _ms(r.get("Activation")) or 0,
        default={},
    )


def _oid(raw: Any) -> str:
    if isinstance(raw, dict):
        inner = raw.get("_id") or raw.get("$oid")
        if isinstance(inner, dict):
            inner = inner.get("$oid")
        return str(inner or "")
    return str(raw or "")


# ---------------------------------------------------------------------------
# 周期算法（与 wfcd warframe-worldstate-parser 对齐）
# ---------------------------------------------------------------------------


def _fmt_left(ms_left: int) -> str:
    """毫秒差 → 「Xh Ym / Xm Ys / Xs」。

    ★ 2026-09-27（审核 §三）：**负值不再静默钳成 0**。旧写法 ``max(0, …)`` 把
    已过期条目显示成「剩 0s」—— 线上实测 6 条风暴显示 0s，实为 DE 保留下发的
    **上一批已结束**条目（审核拉 worldState 钉死：12 条 = 两批、各 6 条、存活
    90 分钟、相隔 60 分钟，前一批已过期 8 分钟）。负值一律返回「已结束」，
    由调用方决定过滤（`_parse_void_storms` 已过滤）或标注。
    """

    return format_countdown(ms_left / 1000, "source")
