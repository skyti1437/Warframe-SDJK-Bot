"""订阅统计、标识脱敏与推送控制。"""

from __future__ import annotations

import re
import time
from typing import Optional

from .operations import _panel_diagnostic, _panel_error
from .runtime import (
    _EV_EN,
    logger,
    mask_id,
    mask_umo,
    push_notice,
    push_pause_reason,
    push_restriction,
)


def session_key(umo: str) -> str:
    """会话的不透明键（订阅总览默认打码，操作接口按它回查真实 umo）。"""
    import hashlib

    return hashlib.sha1(str(umo).encode("utf-8")).hexdigest()[:12]


def pause_info(groups, umo: str) -> Optional[dict]:
    """该会话的「连续失败暂停」记录（面板展示用）；没有 ⇒ None。

    旧存档也只按已知原因码展示，避免带出平台异常里的标识或凭据。
    """
    if groups is None:
        return None
    try:
        info = groups.pause_of(umo)
    except Exception:  # noqa: BLE001 - 读不到按未暂停处理
        return None
    if not isinstance(info, dict):
        return None
    code = push_pause_reason(info.get("reason"))
    reason = "推送超时" if code == "delivery_timeout" else "推送失败"
    return {
        "since": info.get("since"),
        "next_try": info.get("next_try"),
        "reason": reason,
        "reason_code": code,
        "diagnostic": reason,
        "fails": info.get("fails"),
    }


def _delivery_blocks(plugin, scope, subscriptions):
    """不同成员可共用一个群开关，但其实际投递会话可能绑定了不同的配置。"""
    if block := push_restriction(plugin, scope):
        return block, {}
    targets = dict.fromkeys(sub.umo for sub in subscriptions)
    blocked = {
        target: reason
        for target in targets
        if target != scope and (reason := push_restriction(plugin, target))
    }
    if blocked and len(blocked) == len(targets):
        return next(iter(blocked.values())), {}
    return None, blocked


def subscriptions(
    store, groups=None, reveal: bool = False, now: Optional[float] = None, *, plugin=None
) -> dict:
    """蹲订阅总览：按会话分组；默认打码。"""
    now = time.time() if now is None else now
    hide = (lambda s: s) if reveal else mask_umo
    hide_user = (lambda s: s) if reveal else mask_id
    try:
        subs = list(store.all())
    except Exception as exc:  # noqa: BLE001
        return {
            "error": "读取订阅失败",
            "code": "subscriptions.read_failed",
            "params": {},
            "diagnostic": _panel_diagnostic(exc),
            "total": 0,
            "sessions": [],
        }

    def _group(umo: str) -> dict:
        # ★ 走 GroupStore.get：会补默认值（push 默认关）并归一化历史脏键；直接读 all() 会把「没记录」当成开
        try:
            return dict(groups.get(umo)) if groups is not None else {}
        except Exception:  # noqa: BLE001
            return {}

    by: dict[str, list] = {}
    for s in subs:
        by.setdefault(s.scope, []).append(s)
    sessions = []
    events: dict[str, int] = {}
    for umo, lst in sorted(by.items()):
        g = _group(umo)
        # 在脱敏前按实际地址判断。客户端仅收到原因键。
        block, blocked_targets = _delivery_blocks(plugin, umo, lst)
        items = []
        for s in sorted(lst, key=lambda x: x.created_at):
            events[s.event] = events.get(s.event, 0) + 1
            window = s.time_window()
            items.append(
                {
                    "sid": s.sid,
                    "event": s.event,
                    "rule": s.rule,
                    "platform": s.platform,
                    "until": s.until,
                    "window": {"zh": window.describe(), "en": window.describe("en")},
                    "window_spec": {
                        "start": window.start,
                        "end": window.end,
                        "days": sorted(window.days or ()),
                        "at_hour": window.at_hour,
                    },
                    "once": s.once,
                    "hits_left": s.hits_left,
                    "created_at": s.created_at,
                    "created_by": hide_user(s.created_by),
                    "expired": bool(s.expired(now)),
                }
            )
            if s.umo in blocked_targets:
                items[-1]["push_block"] = blocked_targets[s.umo]
        sessions.append(
            {
                "umo": hide(umo),
                "can_push": not block,
                "push_block": block,
                "key": session_key(umo),  # 打码后前端拿不到原 umo，操作按这个不透明键回查
                "push": bool(g.get("push")) if groups is not None else None,
                "quiet": g.get("quiet"),
                # 连续失败被暂停（2026-10-17）：None = 未暂停
                "paused": pause_info(groups, umo),
                "subs": items,
            }
        )
    return {
        "total": len(subs),
        "events": events,
        "event_names_en": {key: _EV_EN[key][1] for key in events if key in _EV_EN},
        "sessions": sessions,
    }


def paused_session_count(push) -> int:
    """被「连续失败暂停」且**仍有订阅**的会话数（与推送页列表同口径）。

    暂停记录存在 GroupStore；订阅被删光后记录可能残留，那种会话推送页列不出来，也不该计数。
    """
    groups = getattr(push, "groups", None)
    store = getattr(push, "store", None)
    if groups is None:
        mem = getattr(push, "_pause", None)
        return len([u for u, v in mem.items() if v]) if isinstance(mem, dict) else 0
    try:
        live = {s.scope for s in store.all()} if store is not None else None
        return sum(
            1
            for umo, rec in (groups.all() or {}).items()
            if isinstance(rec, dict) and rec.get("push_pause") and (live is None or umo in live)
        )
    except Exception:  # noqa: BLE001
        return 0


def push_state(push) -> dict:
    """推送守护状态（只读属性；**不调用** tick/start/stop —— 那些会真的发消息）。"""
    task = getattr(push, "task", None)
    alive = bool(task) and not task.done()
    # 零订阅时 tick 不更新基线文件，面板使用内存中的 last_tick_at。
    last_ts = getattr(push, "last_tick_at", None)
    completed = getattr(push, "last_tick_completed_at", None)
    try:
        nxt = float(push.next_delay())
    except Exception:  # noqa: BLE001
        nxt = None
    return {
        "alive": alive,
        "interval": getattr(push, "interval", None),
        "ticks": getattr(push, "_tick_no", 0),
        # _tick_ok / _tick_fail 每轮清零：是「最近一轮」的数据源成败，不是累计
        "last_round_ok": getattr(push, "_tick_ok", 0),
        "last_round_fail": getattr(push, "_tick_fail", 0),
        "idle": bool(getattr(push, "last_tick_idle", False)),
        "fail_streak": getattr(push, "_fail_streak", 0),
        "next_delay": nxt,
        "pending": len(getattr(push, "_pending", []) or []),
        "failing_sessions": sum(1 for v in (getattr(push, "_fail_count", {}) or {}).values() if v),
        "paused_sessions": paused_session_count(push),
        "last_tick": last_ts,
        "last_tick_completed_at": completed,
        "last_tick_completed_age_secs": max(0, int(time.time() - completed))
        if completed is not None
        else None,
    }


class SubscriptionRoutes:
    # ---- 订阅操作 ----
    def _umo_of(self, key: str) -> Optional[str]:
        umos = {s.scope for s in self.p.subs.all()}
        try:
            groups = getattr(self.p, "groups", None)
            umos |= set(groups.all()) if groups is not None else set()
        except Exception:  # noqa: BLE001
            pass
        return next((u for u in umos if session_key(u) == key), None)

    async def sub_remove(self):
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        sid = str(body.get("sid") or "")
        if not re.fullmatch(r"[0-9a-f]{4,32}", sid):
            return _panel_error("subscriptions.invalid_id", "订阅 ID 不合法")
        n = await self.p.subs.remove(lambda s: s.sid == sid)
        logger.info("面板删除订阅 %s：%d 条", sid, n)
        if not n:
            return _panel_error("subscriptions.not_found", "没找到这条订阅（可能已过期被清理）")
        return {"removed": n}

    def _scope_block(self, umo):
        items = (s for s in self.p.subs.all() if s.scope == umo)
        return _delivery_blocks(self.p, umo, items)[0]

    async def group_push(self):
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        umo = self._umo_of(str(body.get("key") or ""))
        on = body.get("push")
        if umo is None or not isinstance(on, bool):
            return _panel_error("subscriptions.invalid_session_toggle", "会话或开关值不合法")
        groups = getattr(self.p, "groups", None)
        if groups is None:
            return _panel_error("subscriptions.groups_unavailable", "群设置不可用")
        if on and (block := self._scope_block(umo)):
            return _panel_error(block, push_notice(block), message_key=block)
        await groups.set_switch(umo, "push", on)
        logger.info("面板%s群推送：%s", "开启" if on else "关闭", mask_umo(umo))
        return {"push": on}

    async def push_resume(self):
        """手动恢复被「连续失败暂停」的会话推送：解除暂停并清零失败计数。"""
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        umo = self._umo_of(str(body.get("key") or ""))
        if umo is None:
            return _panel_error("subscriptions.invalid_session", "会话不合法")
        groups = getattr(self.p, "groups", None)
        if groups is None:
            return _panel_error("subscriptions.groups_unavailable", "群设置不可用")
        if block := self._scope_block(umo):
            return _panel_error(block, push_notice(block), message_key=block)
        await groups.set_pause(umo, None)
        push = getattr(self.p, "push", None)
        mem = getattr(push, "_pause", None)
        if isinstance(mem, dict):
            mem.pop(umo, None)  # 守护内存镜像同步（下次 tick 立刻恢复发送）
        fails = getattr(push, "_fail_count", None)
        if isinstance(fails, dict):
            fails.pop(umo, None)
        logger.info("面板手动恢复群推送：%s", mask_umo(umo))
        return {"resumed": True}
