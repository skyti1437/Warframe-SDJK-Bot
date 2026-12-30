"""Read-only status summaries shared by the two administration views.

Loading these functions needs no SDK, panel instance, renderer or credentials.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any, Optional

if "." in __package__:
    from ..core import baro, data_registry, paths, source_status
    from ..core.api_client import (
        ACRITHIS_WEEK_NAME,
        NATAHGASA_WEEK_NAME,
        RANKS_NAME,
        RIVEN_RT_NAME,
        RIVEN_WEEKLY_NAME,
        WarframeClient,
        community_acrithis_ok,
        community_natahgasa_ok,
    )
    from ..core.logging_compat import logger
else:
    from core import baro, data_registry, paths, source_status
    from core.api_client import (
        ACRITHIS_WEEK_NAME,
        NATAHGASA_WEEK_NAME,
        RANKS_NAME,
        RIVEN_RT_NAME,
        RIVEN_WEEKLY_NAME,
        WarframeClient,
        community_acrithis_ok,
        community_natahgasa_ok,
    )
    from core.logging_compat import logger

# 状态四档：ok 新鲜 / warn 该刷了但不影响功能 / stale 已过期（卡面会受影响）/ info 静态快照仅供参考
OK, WARN, STALE, INFO = "ok", "warn", "stale", "info"


def _parse_iso(s: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _age_text(d: Optional[datetime], now: datetime) -> str:
    if d is None:
        return "未知"
    sec = (now - d).total_seconds()
    if sec < 0:
        return "刚刚"
    if sec < 3600:
        return f"{int(sec // 60)} 分钟前"
    if sec < 86400 * 2:
        return f"{sec / 3600:.0f} 小时前"
    return f"{sec / 86400:.0f} 天前"


def _load_snapshot(name: str, run_dir: Path | None = None) -> tuple[Any, tuple[str, str, dict]]:
    """来源标签与数据共用一次路径选择，含坏 JSON 回退到种子的情况。"""
    try:
        path = paths.read_path(name, root=run_dir)
        origin = "用的是随包种子" if path == paths.PKG_DATA / name else "用的是更新过的快照"
        return paths.load_json(path), (
            ("seed", origin, {}) if path == paths.PKG_DATA / name else ("snapshot", origin, {})
        )
    except Exception:  # noqa: BLE001
        return {}, ("origin_unknown", "来源无法判定", {})


def _load(name: str, run_dir: Path | None = None) -> Any:
    return _load_snapshot(name, run_dir)[0]


# 「数据新鲜度」每行的用途：哪些指令 / 推送读这份数据、过期时卡面怎样（按各指令实际读取处整理）
FRESH_USED = {
    "信条元素加成": "「信条」卡的元素与加成数值；过期时卡面标「上一轮快照，数值可能已变」（换批时间按固定周期推算，不受影响）",
    "终幕元素加成": "「终幕」卡的本批元素与加成数值；过期时卡面标「上一轮快照，数值可能已变」（换批时间按固定周期推算，不受影响）",
    "言录使本周货单": "「言录使」卡的本周货单；过期后不再展示本周货单",
    "娜塔喀萨本周货单": "「娜塔喀萨」卡的本周货单；过期后标明上期或等待更新，不自动顺延",
    "紫卡周报（DE 官方）": "「紫卡排行」周报卡的成交排行",
    "紫卡 WM 现价（手动拉取）": "「紫卡排行」卡末尾的「WM挂单 / 变化」两列（仅 PC）",
    "WM 价格排行": "「排行」及「甲 / 卡 / 部件 / 赋能 / 主武 / 副武 / 近战 / 遗物排行」",
    "奸商到访历史": "「奸商」卡的历史到访与「奸商 预测」",
    "仲裁评级（社区实测）": "「仲裁」「仲裁表」的评级列，「时效」里的仲裁，「蹲 仲裁」按评级筛选",
    "掉落表": "「遗物」「部件」的掉落与出库判断，wiki 简介卡的获取途径",
}


_FRESH_ITEMS = dict(
    zip(
        FRESH_USED,
        (
            "tenet",
            "coda",
            "acrithis",
            "natahgasa",
            "riven_weekly",
            "riven_rt",
            "wm_ranks",
            "baro",
            "arbitration",
            "drops",
        ),
        strict=True,
    )
)


def _fresh_part(code, text, **params):
    return code, text, params


def _row(item: str, status: str, snapshot: str, parts: list[tuple[str, str, dict]]) -> dict:
    key = _FRESH_ITEMS.get(item, "overview")
    return {
        "item": item,
        "status": status,
        "snapshot": snapshot,
        "detail": "；".join(text for _, text, _ in parts),
        "details": [{"reason_code": code, "params": params} for code, _, params in parts],
        "reason_code": parts[0][0],
        "params": parts[0][2],
        "action_code": "view_ledger"
        if key == "overview"
        else "review"
        if status in (WARN, STALE)
        else "none",
        "observed_at": snapshot or None,
        "label_key": f"freshness.item.{key}",
        "used_key": f"freshness.used.{key}",
        "used": FRESH_USED.get(item, ""),
    }


def freshness(now: Optional[datetime] = None, *, run_dir: Path | None = None) -> list[dict]:
    """各数据快照的新鲜度（纯读盘，不联网）。"""
    now = now or datetime.now(timezone.utc)
    rows: list[dict] = []

    def add(label, name, data, fields, describe, *, section=""):
        # 缺文件时 _load 返回 {}，沿用原来的「尚未获取」口径。存在但类型错误才报警。
        path = section or "根节点"
        if section and isinstance(data, dict):
            data = data.get(section, {})
        if not isinstance(data, dict):
            rows.append(
                _row(
                    label,
                    WARN,
                    "",
                    [
                        _fresh_part(
                            "invalid_object",
                            f"{name} 的 {path} 结构异常，应为对象",
                            file=name,
                            section=section,
                        ),
                    ],
                )
            )
            return
        bad = [key for key, types in fields.items() if key in data and type(data[key]) not in types]
        if not bad:
            try:
                values = describe(data)
                row = _row(label, *values)
                row["provenance"] = source_status.indicator(
                    _FRESH_ITEMS.get(label, "unknown"), data, values[2]
                )
                rows.append(row)
                return
            except (ArithmeticError, AttributeError, OSError, ValueError, TypeError, LookupError):
                # 例如类型正确但超过日期范围的时间戳。只报告字段名，不回显运行数据。
                bad = list(fields)
        names = "、".join(f"{section}.{key}" if section else key for key in bad)
        rows.append(
            _row(
                label,
                WARN,
                "",
                [
                    _fresh_part(
                        "invalid_fields",
                        f"{name} 的 {names} 结构异常",
                        file=name,
                        fields=names.split("、"),
                    )
                ],
            )
        )

    def valence(d):
        snap = d.get("valence_snapshot") or ""
        stale = not d.get("epoch") or WarframeClient.valence_is_stale(d, now)
        same = not stale and WarframeClient.valence_values_stale(d, now)
        src = d.get("valence_source") or ""
        window = (
            _fresh_part("valence_expired", "已过本轮窗口，卡面会提示过期")
            if stale
            else _fresh_part("valence_previous", "已换轮但数值疑似仍是上一轮（wiki 未完整更新）")
            if same
            else _fresh_part("valence_current", "在本轮窗口内")
        )
        source = (
            _fresh_part("source", f"来源 {src}", source=src)
            if src
            else _fresh_part("source_unknown", "来源未记录")
        )
        return STALE if stale or same else OK, snap, [window, source]

    rot = _load("rotations.json", run_dir)
    for sec, label in (("tenet", "信条元素加成"), ("coda", "终幕元素加成")):
        add(
            label,
            "rotations.json",
            rot,
            {
                "epoch": (str,),
                "period_hours": (int, str),
                "valence_snapshot": (str,),
                "valence_source": (str,),
                "batches": (list,),
                "batch_values_since": (list,),
                "valence_values_since": (str,),
                "anchor_idx": (int, str),
            },
            valence,
            section=sec,
        )

    def acrithis(acw):
        current, _ = community_acrithis_ok(acw, now)
        parts = []
        if observed := acw.get("observed"):
            parts.append(_fresh_part("observed", f"观测于 {observed}", time=observed))
        parts.append(
            _fresh_part("acrichis_current", "未到轮换时间")
            if current
            else _fresh_part("acrichis_expired", "已过轮换时间，卡面不再展示本周货单")
        )
        return OK if current else STALE, str(acw.get("expiry") or ""), parts

    add(
        "言录使本周货单",
        ACRITHIS_WEEK_NAME,
        _load(ACRITHIS_WEEK_NAME, run_dir),
        {"expiry": (str,), "observed": (str,), "items": (list,)},
        acrithis,
    )

    def natahgasa(nw):
        ok, _ = community_natahgasa_ok(nw, now)
        parts = []
        if observed := nw.get("observed"):
            parts.append(_fresh_part("observed", f"观测于 {observed}", time=observed))
        parts.append(
            _fresh_part("natahgasa_current", "未到轮换时间")
            if ok
            else _fresh_part("natahgasa_expired", "已过期或待更新，卡面标明上期或等待更新")
        )
        return OK if ok else STALE, str(nw.get("expiry") or ""), parts

    add(
        "娜塔喀萨本周货单",
        NATAHGASA_WEEK_NAME,
        _load(NATAHGASA_WEEK_NAME, run_dir),
        {"expiry": (str,), "observed": (str,), "items": (list,)},
        natahgasa,
    )

    def weekly(rw):
        stamp = rw.get("fetched")
        at = datetime.fromtimestamp(float(stamp), timezone.utc) if stamp is not None else None
        return (
            INFO,
            at.isoformat(timespec="seconds") if at else "",
            [
                _fresh_part("age", _age_text(at, now), time=at.isoformat(), now=now.timestamp())
                if at
                else _fresh_part("weekly_new", "还没查询过"),
                _fresh_part("weekly_refresh", "超过 6 小时下次查询时自动刷新"),
            ],
        )

    add(
        "紫卡周报（DE 官方）",
        RIVEN_WEEKLY_NAME,
        _load(RIVEN_WEEKLY_NAME, run_dir),
        {"fetched": (int, float, str)},
        weekly,
    )

    def rank(data, *, riven=False):
        ts = data.get("ts") or ""
        at = _parse_iso(ts)
        cov = f"{float(data['coverage']):.0%}" if data.get("coverage") is not None else ""
        retry = len(data.get("retry", []))
        retry_note = (
            [_fresh_part("rank_retry", f"待补 {retry} 项（下次先补）", count=retry)]
            if retry
            else []
        )
        age = [_fresh_part("age", _age_text(at, now), time=ts, now=now.timestamp())] if at else []
        total = data.get("total", "?")
        if riven:
            n = len(data.get("rows", {}))
            count = (
                _fresh_part("riven_progress", f"已收录 {n}/{total} 把", done=n, total=total)
                if at
                else (_fresh_part("riven_incomplete", f"还没拉完过一整轮（已收录 {n} 把）", done=n))
            )
            coverage = (
                [
                    _fresh_part(
                        "riven_coverage", f"上轮覆盖率 {cov}（< 80% 不刷新时间戳）", coverage=cov
                    )
                ]
                if cov
                else []
            )
            return (
                INFO,
                ts,
                [
                    *age,
                    count,
                    *coverage,
                    *retry_note,
                    _fresh_part(
                        "riven_refresh",
                        "不自动抓：大更后由管理员「紫卡排行 刷新」或点上方按钮手动拉；重抓保护 10 分钟，耗时看进度",
                    ),
                ],
            )
        low = data.get("low_coverage")
        coverage = (
            [
                _fresh_part(
                    "rank_low_coverage",
                    f"上轮覆盖率不足（{cov} < 80%），时间未刷新，旧行照常展示",
                    coverage=cov,
                )
            ]
            if low
            else [_fresh_part("rank_coverage", f"上轮覆盖率 {cov}", coverage=cov)]
            if cov
            else []
        )
        done = data.get("done", "?")
        progress = (
            _fresh_part("rank_progress", f"进度 {done}/{total}", done=done, total=total)
            if at
            else _fresh_part("rank_incomplete", "还没跑完过一整轮")
        )
        return (
            WARN if low or (at and now - at > timedelta(hours=60)) else OK if at else INFO,
            ts,
            [
                *coverage,
                *retry_note,
                *age,
                progress,
                _fresh_part(
                    "rank_refresh", "约每两天在凌晨 2–7 点空闲时段重爬（也可点上方按钮立即抓）"
                ),
            ],
        )

    rank_fields = {
        "rows": (dict,),
        "retry": (list,),
        "ts": (str, type(None)),
        "coverage": (int, float, str, type(None)),
        "total": (int,),
    }
    add(
        "紫卡 WM 现价（手动拉取）",
        RIVEN_RT_NAME,
        _load(RIVEN_RT_NAME, run_dir),
        rank_fields,
        partial(rank, riven=True),
    )
    add(
        "WM 价格排行",
        RANKS_NAME,
        _load(RANKS_NAME, run_dir),
        {**rank_fields, "done": (int,), "low_coverage": (bool,)},
        rank,
    )

    history, baro_origin = _load_snapshot("baro_history.json", run_dir)

    def baro_history(history):
        missed = baro.missed_visits(now, grace_hours=baro.STALE_GRACE_HOURS, history=history)
        if missed is None:
            detail = _fresh_part("baro_unknown", "末次到访日期缺失或无效，无法判定漏访次数")
        elif missed:
            detail = _fresh_part(
                "baro_missed", f"快照后已有 {missed} 次到访超过 3 天仍未收录", count=missed
            )
        elif baro.missed_visits(now, history=history):
            detail = _fresh_part(
                "baro_recent",
                "本次到访进行中或刚结束，wiki 通常 1–3 天内收录，过 3 天仍未收录再提示",
            )
        else:
            detail = _fresh_part("baro_current", "已含最近一次到访")
        return (
            INFO if missed == 0 else WARN,
            str(history.get("fetched") or ""),
            [detail, baro_origin, _fresh_part("community_refresh", "每 3 小时检查社区快照")],
        )

    add(
        "奸商到访历史",
        "baro_history.json",
        history,
        {"visits": (list,), "fetched": (str,), "period_days": (int, str)},
        baro_history,
    )
    ratings, ratings_origin = _load_snapshot("arb_ratings.json", run_dir)
    add(
        "仲裁评级（社区实测）",
        "arb_ratings.json",
        ratings,
        {"_updated": (str,)},
        lambda d: (
            INFO,
            d.get("_updated", ""),
            [ratings_origin, _fresh_part("community_refresh", "每 3 小时检查社区快照")],
        ),
    )
    add(
        "掉落表",
        "drops.json",
        _load("drops.json", run_dir),
        {"updated": (str,)},
        lambda d: (
            INFO,
            d.get("updated", ""),
            [_fresh_part("drops_release", "官方掉落表快照，随版本更新")],
        ),
    )
    for row in rows:
        if "provenance" not in row:
            # A malformed record is still a source to inspect. Do not reuse its label or URL.
            identity = _FRESH_ITEMS[row["item"]]
            row["provenance"] = {
                "key": identity,
                "origin": source_status.ORIGINS[identity],
                "via": "unknown",
            }
    return rows


def _data_check_error(check, exc):
    reason = type(exc).__name__
    logger.warning("%s 检查失败（%s）", check, reason)
    return {"code": "check_failed", "reason": reason}


def registry_rows(run_dir: Path | None = None) -> list[dict]:
    """数据登记表判定（``core/data_registry.evaluate``；出错不拖垮整页）。

    运行期刷新 / 社区快照类看实际生效的那份（``paths.read_path``）；``tracked_files=()``：
    面板不做「未登记」扫描（不起 git 子进程），完整性由测试与打包闸门把关。"""
    try:
        return data_registry.evaluate(
            tracked_files=(), resolve=partial(paths.read_path, root=run_dir)
        )
    except Exception as exc:  # noqa: BLE001
        error = _data_check_error("data_registry.evaluate", exc)
        return [
            {
                "file": "data_registry.evaluate",
                "group": "—",
                "policy": "—",
                "risk": "high",
                "status": "invalid",
                "reason_code": "row_unavailable",
                "diagnostic": error["reason"],
                "check_error": error,
            }
        ]
