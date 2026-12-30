"""Safe support summaries. Never stringify host objects or their exceptions."""

from .feeds import STATES
from ..profile import PROFILE
from .. import __version__

ORDER = ("error", "warn", "ok", "info")


def check(label, state, value, action="", panel=""):
    return dict(label=label, state=state, value=value, action=action, panel=panel)


def host_checks(background, freshness, *, scheduled=True):
    # Whitelist the few fields we use. In particular, exclude URLs, raw
    # exceptions, command breakdowns, user names and all subscription data.
    rows = []
    for label, source, page, action in (
        ("后台任务", background, "overview", "查看失败或降级的任务"),
        ("数据时效", freshness, "data", "核对快照日期和来源"),
    ):
        if label == "后台任务" and not scheduled:
            rows.append(check(label, "info", "已暂停定时任务", "手动查询仍可用", "settings"))
            source = [
                r
                for r in (source or [])
                if isinstance(r, dict) and r.get("key") in {"manual_rank", "manual_riven", "font"}
            ]
            if not any(r.get("status") in ("stale", "warn") for r in source):
                continue
            label = "手动任务"
        if not isinstance(source, list) or not source:
            rows.append(check(label, "warn", "未取得状态", "稍后重新检查", page))
            continue
        status = [r.get("status") if isinstance(r, dict) else None for r in source]
        pending = sum(
            isinstance(r, dict) and r.get("status") == "info" and bool(r.get("lab_pending"))
            for r in source
        )
        if pending:
            rows.append(check("首次同步", "info", f"{pending} 项待拉取", "查看数据来源", page))
        failed = status.count("stale")
        other = sum(s not in ("ok", "stale", "info") for s in status)
        if failed + other:
            rows.append(
                check(
                    label, "error" if failed else "warn", f"{failed + other} 项需处理", action, page
                )
            )
        elif status.count("ok"):
            rows.append(check(label, "ok", f"{status.count('ok')} 项正常", "", page))
        else:
            rows.append(check(label, "info", "暂无运行记录", "", page))
    return rows


def report(catalog, feeds, host_rows=()):
    parts = sum(len(it["parts"]) for it in catalog.items.values())
    rows = [
        *host_rows,
        check(
            "遗物目录",
            "ok",
            f"{len(catalog.items)} 个目标 · {parts} 种部件",
            "掉落表 " + catalog.snapshot["drops"],
        ),
    ]
    for name, label in [("world", "远征裂隙"), ("market", "远征查价")]:
        status = feeds.health()[name]
        state = (
            "ok"
            if status == "ok"
            else "info"
            if status in ("idle", "disabled", "closed")
            else "warn"
        )
        action = {
            "limited": "等待服务端冷却，切勿连续重试",
            "unavailable": "检查网络，离线计划仍可用",
            "stale": "等待下一份世界状态",
            "invalid": "核对接口结构，不采用异常数据",
            "disabled": "可在设置中开启",
            "idle": "按需读取，无后台轮询",
            "ok": "最近一次数据读取成功",
        }.get(status, "")
        rows.append(check(label, state, STATES[status], action))
    rows.sort(key=lambda r: ORDER.index(r["state"]))
    title = f"{PROFILE.brand} {__version__} · 游戏数据 {catalog.snapshot['game']}"
    share = "\n".join([title] + [r["label"] + " · " + r["value"] for r in rows])
    return {
        "rows": rows,
        "share": share,
        "attention": sum(r["state"] in ("error", "warn") for r in rows),
    }
