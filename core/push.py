"""后台推送引擎（Daemon 协程）。

工作方式：
1. 定期（默认 45s）按平台拉取 WorldState 快照（经 TTL 缓存，不额外加压）；
2. 与上次快照做差量比对（新裂隙出现 / 夜灵入夜 / 奸商抵离 / 仲裁换节点…）；
3. 命中群内订阅规则（含裂隙筛选、免打扰时间窗、时长/次数）则主动广播。

事件与检查函数见 notifications.dispatch，订阅期校验见 notifications.rules。
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import re
import threading
import time
from pathlib import Path
from typing import Awaitable, Callable, Optional
from weakref import WeakValueDictionary

from . import arbi, de_worldstate, display_time, i18n
from .api_client import WarframeClient
from .formatters import (
    palladino_shop as palladino_shop,
    parse_iso,
    steel_shop as steel_shop,
    utc_today as utc_today,
)
from .logging_compat import mask_in_text, mask_umo
from .messaging import LiteralProgress, literal_progress
from .notifications.batch import EventBatch
from .notifications.bounty_rules import (
    bounty_rule_hit as bounty_rule_hit,
    bounty_type_of as bounty_type_of,
    parse_bounty_rule as parse_bounty_rule,
)
from .notifications.dispatch import HANDLERS
from .notifications.parts import (
    _bounty_parts_for,
    _bounty_parts_text,
    _bounty_retry_chunks,
    _bounty_round,
    _delivery_sections,
    _section_parts,
    _valid_push_parts,
)
from .notifications.rules import (
    BASELINE_KEYS,
    EVENT_CODES as EVENT_CODES,
    PUSH_ALIAS as PUSH_ALIAS,
    PUSH_ALIAS_PRESET as PUSH_ALIAS_PRESET,
    PUSH_EVENTS as PUSH_EVENTS,
    _fissure_spec,
    alias_preset as alias_preset,
    build_cancel_selector as build_cancel_selector,
    canonical_rule as canonical_rule,
    compatible_rule as compatible_rule,
    decoded_rule,
    event_code,
    event_route as event_route,
    normalize_event as normalize_event,
    subscription_event as subscription_event,
    subscription_rule as subscription_rule,
)
from .parser import (
    FissureFilter,
    parse_fissure_filter,
    TIER_CN as TIER_CN,
    MISSION_CN as MISSION_CN,
)
from .de_worldstate import DUVIRI_STATES as DUVIRI_STATES
from .sources.bounties import ORACLE_REGIONS as ORACLE_REGIONS
from .store import Subscription, SubscriptionStore, finish_write, write_json_atomic


SendFunc = Callable[[str, str, Optional[list]], Awaitable[None]]


def push_restriction(plugin, target: str) -> str | None:
    """由宿主提供主动投递策略，独立业务调用沿用原有群开关。"""
    policy = getattr(plugin, "_push_restriction", None)
    return policy(target) if policy is not None else None


# 基线（重启补推）：落盘快照在此秒数内视为有效
BASELINE_MAX_AGE = 30 * 60

# 发送失败：待发队列最多重投轮数 / 事件过期秒数；会话连续失败多少轮 ⇒ 暂停推送
PENDING_MAX_TRIES = 3

PENDING_TTL = 15 * 60

FAIL_PURGE_THRESHOLD = 5

# ★ 连续失败达阈值不再直接清理订阅，改为「暂停」该会话推送 ——
#   暂停期间不发送；每 PAUSE_RETRY_SECS 到点试发一次，成功即恢复；
#   自暂停起满 PAUSE_PURGE_SECS 仍失败才清理订阅。
PAUSE_RETRY_SECS = 6 * 3600

PAUSE_PURGE_SECS = 7 * 86400


class _InvalidPause(dict):
    """只在读取副本中标记坏暂停；不写回存档，也不当成未暂停而试发。"""


class _SendBusy(Exception):
    """同一会话的上一笔发送尚未退出，本笔还没有调用适配器。"""


class _CheckpointFailed(Exception):
    """等待推送状态恢复可写后，再发送剩余正文。"""


def _pause_number(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("暂停数值类型不合法")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("暂停数值应为非负有限数")
    return number


# 能识别为「目标会话已不存在」的发送异常 ⇒ 立即清理该会话订阅
_FATAL_SEND_RE = re.compile(
    r"群.{0,6}(不存在|已解散|解散)|被踢|踢出|不在群|已退群|退出了群|"
    r"not in group|kicked|chat not found|group (not found|does not exist)|no such group",
    re.I,
)


def _delivery_failure_reason(err: BaseException) -> str:
    return "delivery_timeout" if isinstance(err, TimeoutError) else "delivery_failed"


def at_targets(platform_name: Optional[str], ids) -> list[str]:
    """推送 @ 目标过滤（A1，2026-10-03 用户批准的特例）。

    **aiocqhttp / qq_official / qq_official_webhook（QQ）** 支持 At；其余平台/解析不到平台名返回空表
    ⇒ 调用方回落纯文本（不得因 @ 不支持而丢推送）。**绝不含 @全体**
    （`all` 一律剔除）；去重保序。
    """
    if not ids or (platform_name or "").lower() not in {
        "aiocqhttp",
        "qq_official",
        "qq_official_webhook",
    }:
        return []
    return list(dict.fromkeys(s for s in (str(x).strip() for x in ids) if s and s.lower() != "all"))


# ---------------------------------------------------------------------------
# ★ 进程级活跃守护登记（2026-09-26 修「重复推送」）
# ---------------------------------------------------------------------------
# 事故：同一时刻连发两条（04:00 仲裁 / 05:02 裂隙 / 08:00 仲裁 + 08:02 裂隙同内容）。
# 真因 = **推送守护跨实例叠加**：原来 start() 的幂等只看**实例级** ``self._task``，
# 插件重载时新实例的 ``_task`` 是 None，**感知不到旧实例仍存活的 daemon** ——
# 若某次重载没走到 terminate()（或 stop 未生效），旧 daemon 存活 → 两个 daemon 并存
# → 同一事件各推一次。实测时序吻合：最后一次「守护已启动」= 02:41:08，重复全在其后。
#
# 修法：把登记提到**模块级**（进程内共享），start() 先取消任何仍活跃的旧 daemon 再启动新的。
_LIVE_DAEMONS: "set[asyncio.Task]" = set()

# 守护协程的限定名（扫描用；与代码版本/模块对象无关，见 `_live_daemon_tasks`）
_DAEMON_CORO_MARK = "PushDaemon._run"


def _live_daemon_tasks() -> list:
    """扫事件循环里所有**仍在跑**的推送守护协程（跨实例、跨代码版本）。

    为什么不能只靠 :data:`_LIVE_DAEMONS`：那张表是本版本引入的，**修复前泄漏的守护
    当年创建时还没登记**，于是既看不见也取消不掉 —— 线上实测就是这样：日志只有一条
    「已推送」，群里却收到两条（旧守护没有派发日志，静默推送）。
    协程的 ``__qualname__`` 只由类名与方法名决定，所以「修复前启动的守护」同样能被这里找到。
    """
    try:
        tasks = asyncio.all_tasks()
    except RuntimeError:  # 没有运行中的事件循环（离线测试/CLI）：退回登记表
        return []
    out = []
    for t in tasks:
        try:
            # Task.get_coro() -> 协程对象，其 __qualname__ 形如 "PushDaemon._run"
            name = getattr(t.get_coro(), "__qualname__", "") or ""
        except Exception:  # noqa: BLE001 - 取不到协程信息就当它不是守护
            continue
        if _DAEMON_CORO_MARK in name:
            out.append(t)
    return out


class _PushOwnership:
    def __init__(self):
        self.current = None
        self.sending = {}
        self.lock = threading.Lock()


_PUSH_PATHS = WeakValueDictionary()


def _push_ownership(path):
    if path is None:
        return _PushOwnership()
    # AstrBot 可以重新导入整个插件包。旧回执与新实例仍属同一宿主事件循环。
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        registry = _PUSH_PATHS
    else:
        registry = getattr(loop, "_sdjk_push_paths", None)
        if registry is None:
            loop._sdjk_push_paths = registry = _PUSH_PATHS
    return registry.setdefault(Path(path).resolve(), _PushOwnership())


def _subscriber_ids(subscriptions: list[Subscription]) -> list[str]:
    return list(dict.fromkeys(s.created_by for s in subscriptions if s.created_by))


class PushDaemon:
    SEND_TIMEOUT = 20.0

    def __init__(
        self,
        client: WarframeClient,
        store: SubscriptionStore,
        send: SendFunc,
        logger,
        interval: int = 45,
        groups=None,
        state_path=None,
        tick_hook: Optional[Callable[[float], Awaitable[None]]] = None,
        *,
        display_timezone: str = display_time.DEFAULT,
        locales=None,
        can_push: Callable[[str], bool] | None = None,
    ):
        """groups：GroupStore（或任何有 ``get(umo)->dict`` 的对象），用来在派发前查群推送开关；
        state_path：基线快照落盘路径（运行目录；不传则不落盘）。"""
        self.locales = locales
        self.client = client
        self.store = store
        self.send = send
        self.can_push = can_push
        self.log = logger
        self.interval = max(15, interval)
        self._task: Optional[asyncio.Task] = None
        self._last: dict[str, dict] = {}  # platform -> 上次快照摘要
        self._filters: dict[str, FissureFilter] = {}  # sub.sid -> 裂隙筛选缓存
        self._matched: dict[str, set[str]] = {}  # 事件key -> 本轮筛选命中的 sub.sid
        self._text_for: dict = {}  # 事件key -> 按会话命中订阅现算文本的回调（赏金合并）
        self._event_meta: dict = {}  # (事件类型, key) -> 重投所需的源到期时间/赏金分行
        self.groups = groups
        self.tick_hook = tick_hook
        self.display_timezone = display_timezone
        self.state_path = Path(state_path) if state_path else None
        self._state_lock = asyncio.Lock()
        self._state_warned = False
        self._subs_save_pending = False
        self._baseline_ts = 0.0  # 仅保存重投队列时沿用，避免延长旧基线的有效期
        self._tick_no = 0
        # 零订阅时 tick 不更新基线文件，面板从内存读取最近一次运行时间。
        self.last_tick_at: Optional[float] = None
        self.last_tick_completed_at: Optional[float] = None
        self._sending: dict[str, asyncio.Future] = {}
        self._receipt_tasks: set[asyncio.Task] = set()
        self._receipts: list[dict] = []
        self._saved_last: dict = {}  # 中途落盘游标时沿用整轮已提交的基线
        self.last_tick_idle = False
        self._tick_ok = 0
        self._tick_fail = 0
        self._fail_streak = 0  # 数据源整体失败的连续 tick 数（指数退避）
        self._dead: set[str] = set()  # 本 tick 内已消费 / 已移除的订阅 sid
        self._purged_umos: set[str] = set()
        self._pending: list[dict] = []  # 发送失败待重投的事件
        self._fail_count: dict[str, int] = {}  # umo -> 连续失败轮数
        self._fail_tick: dict[str, int] = {}  # umo -> 最近一次记失败的 tick 序号
        # ★ 2026-10-17：umo -> 暂停记录。只在拿不到 GroupStore 时使用；有 GroupStore 时它就是真源
        self._pause: dict[str, dict] = {}
        self._bad_pause_warned: set[str] = set()
        self._retired = False
        self._owner = _push_ownership(getattr(store, "path", self.state_path))
        with self._owner.lock:
            previous = self._owner.current
            self._owner.current = self
        if previous is not None:
            previous.retire()
        for saved, attr in ((store, "store"), (groups, "groups")):
            bind_writer = getattr(saved, "bind_writer", None)
            if bind_writer is not None:
                bind_writer(
                    self._replace_owned,
                    reload=previous is not None and getattr(previous, attr) is not saved,
                )
        self._load_state()
        if previous is not None:
            # 分片回执可能已更新内存游标，旧代的检查点写入却尚未完成。
            for record in previous._pending:
                if record.get("confirmed", 0):
                    restored = self._pending_for(record)
                    if (
                        restored is not None
                        and record["created"] == restored["created"]
                        and record["confirmed"] > restored.get("confirmed", 0)
                    ):
                        self._discard_pending(restored)
                        self._restore_pending([record], time.time())
            # 平台已经确认、但旧代还在等待订阅锁或回执写盘。由本代幂等重放。
            for receipt in previous._receipts:
                if receipt not in self._receipts:
                    self._receipts.append(copy.deepcopy(receipt))
                pending = self._pending_for(receipt)
                if pending is not None:
                    self._discard_pending(pending)

    def retire(self):
        self._retired = True

    def _replace_owned(self, tmp, path):
        with self._owner.lock:
            if self._owner.current is not self:
                raise OSError("推送存档已由新实例接管")
            tmp.replace(path)

    def _pending_for(self, event):
        identity = (event["umo"], event_code(event["kind"]), event["key"])
        return next(
            (p for p in self._pending if (p["umo"], event_code(p["kind"]), p["key"]) == identity),
            None,
        )

    # ------------------------------------------------------------------
    def _set_baseline(self, last: dict, key: str, value, kind: str = "truthy") -> None:
        """只在**有效**响应时更新基线（2026-09-26 加固，非重复推送的根因）。

        源降级/限流/超时后常返回**空结构**；若把空值写进基线，下一轮拿到正常数据时
        这些事件会被**当成新的再推一遍**（跨轮重推）。所以空值一律**保留旧基线**；
        ``ids`` 类另加**骤降判据**：新值不足旧值一半 → 视为源降级，同样保留旧基线。
        两种拒绝都记日志，等源恢复后自然对齐（代价：真实骤减时基线会多留一轮，
        方向偏保守 —— 宁可少推，不可重推）。
        """
        if kind == "ids":
            prev = last.get(key) or []
            ok = bool(value) and (not prev or len(value) >= max(1, len(prev) // 2))
        elif kind == "bool":
            ok = value is not None
        else:
            ok = bool(value)
        if ok:
            last[key] = value
        else:
            self.log.warning("%s 响应为空/骤降（%r），保留旧基线不更新（防跨轮重推）", key, value)

    @property
    def task(self) -> Optional[asyncio.Task]:
        """当前守护任务（供宿主挂 done-callback）。"""
        return self._task

    def start(self) -> None:
        """启动守护；**进程级**幂等 —— 先清掉任何仍活跃的旧 daemon（跨实例泄漏）。"""
        if self._retired:
            return
        for dead in [x for x in _LIVE_DAEMONS if x.done()]:
            _LIVE_DAEMONS.discard(dead)  # 已结束的登记顺手清掉，防集合膨胀
        # ★ 2026-09-26 二次修复（线上实测：只记一条日志、群里却收到两条）：
        #   `_LIVE_DAEMONS` 只装**本版本**注册过的守护 —— 修复前泄漏的守护当年创建时
        #   还没有这张表，所以既看不见、也取消不掉，会一直静默推下去（旧代码没有派发日志，
        #   日志里查不到它）。改为**直接扫事件循环**：凡协程名是 `PushDaemon._run` 的任务
        #   都是本类的守护（协程限定名与代码版本、模块对象无关），逐个取消。
        leaked = [x for x in _LIVE_DAEMONS if not x.done() and x is not self._task]
        leaked += [
            t
            for t in _live_daemon_tasks()
            if t is not self._task and t not in leaked and t not in _LIVE_DAEMONS
        ]
        for task in leaked:
            task.cancel()  # ★ 旧实例/旧版本泄漏的守护：取消，防重复推送
            _LIVE_DAEMONS.discard(task)
        if leaked:
            self.log.warning("发现 %d 个仍在运行的旧推送守护 → 已取消（防重复推送）", len(leaked))
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="warframe-push-daemon")
            _LIVE_DAEMONS.add(self._task)
            self.log.info(
                "推送守护协程已启动（间隔 %ss，实例 %s，活跃 %d）",
                self.interval,
                id(self),
                len(_LIVE_DAEMONS),
            )
        else:
            self.log.info(
                "推送守护已在运行（重复 start 幂等跳过，实例 %s，活跃 %d）",
                id(self),
                len(_LIVE_DAEMONS),
            )

    async def stop(self) -> None:
        """停止本实例的守护并**注销登记**（幂等；失败也记日志）。"""
        task = self._task
        if task is None and not self._sending and not self._receipt_tasks:
            return
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as exc:  # noqa: BLE001
                self.log.warning("推送守护停止时异常：%s", type(exc).__name__)
            finally:
                _LIVE_DAEMONS.discard(task)
                self._task = None
        # 适配器可能在取消后返回有效回执。先等发送退出，再等已经接手的游标写入和消费。
        if self._sending:
            _, still_sending = await asyncio.wait(
                set(self._sending.values()), timeout=self.SEND_TIMEOUT
            )
            # 已超时的 SDK 也可能卡在它自己的取消清理中。回执写入已经由独立任务接手。
            for sending in still_sending:
                sending.cancel()
            if still_sending:
                await asyncio.gather(*still_sending, return_exceptions=True)
        await self._wait_receipts()
        if self._pending or self._receipts:
            await self._save_state(None, checkpoint=True)
        self.log.info("推送守护已停止（仍活跃 %d）", len(_LIVE_DAEMONS))

    async def _run(self) -> None:
        try:
            while True:
                try:
                    await self.tick()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - 守护协程不允许退出
                    self.log.error("推送轮询异常：%s", type(exc).__name__)
                await asyncio.sleep(self.next_delay())
        except asyncio.CancelledError:
            self.log.info("推送守护协程被取消（实例 %s）", id(self))
            raise
        finally:
            # 退出（含被取消）时注销自己的登记，避免集合里留死引用
            cur = asyncio.current_task()
            if cur is not None:
                _LIVE_DAEMONS.discard(cur)

    # ------------------------------------------------------------------
    def filter_for(self, sub: Subscription) -> FissureFilter:
        if sub.sid not in self._filters:
            self._filters[sub.sid] = _fissure_spec(decoded_rule(sub)) or parse_fissure_filter(
                sub.rule
            )
        return self._filters[sub.sid]

    async def tick(self) -> None:
        if self._retired:
            return
        view = await self.locales.request() if self.locales else i18n.registry()
        with i18n.use_registry(view):
            await self._poll()
        self.last_tick_completed_at = time.time()

    async def _poll(self) -> None:
        now = time.time()
        self._tick_no += 1
        self.last_tick_at = now
        self._tick_ok = 0
        self._tick_fail = 0
        self._dead = set()  # 本 tick 内已消费 / 已移除的订阅 sid（防同 tick 超额派发）
        self._purged_umos = set()
        await self._wait_receipts()
        for receipt in self._receipts.copy():
            sids = set(receipt["sids"])
            delivered = [
                sub
                for sub in self.store.for_umo(receipt["umo"])
                if sub.event_id == event_code(receipt["kind"]) and sub.sid in sids
            ]
            await self._consume_receipt(receipt, delivered, replay=True)
        if self.tick_hook is not None:
            try:
                await self.tick_hook(now)
            except Exception as exc:  # noqa: BLE001 - 早报/统计失败不阻塞订阅
                self.log.warning("推送附加任务失败：%s", type(exc).__name__)
        await self._expire_sweep(now)
        # 不可投递不属于平台发送失败，旧记录保留，避免轮询、重试或累计失败误暂停。
        subs = [
            s
            for s in self.store.all()
            if not s.expired(now) and (self.can_push is None or self.can_push(s.umo))
        ]
        live_umos = {s.scope for s in subs}
        self._fail_tick.clear()
        for table in (self._fail_count, self._pause):
            for umo in table.keys() - live_umos:
                del table[umo]
        self._bad_pause_warned.intersection_update(live_umos)
        self.last_tick_idle = not subs
        if not subs:
            self._filters.clear()
            if self._last or self._pending:
                self._last.clear()  # 所有订阅清空 ⇒ 丢弃全部基线（防日后重订时拿陈旧基线 diff）
                self._pending.clear()
                await self._save_state(now)
            return
        # 订阅删掉后筛选缓存也要跟着走，长期运行才不会慢慢漏内存
        live_sids = {s.sid for s in subs}
        for sid in [k for k in self._filters if k not in live_sids]:
            self._filters.pop(sid, None)
        # v1.3.1：基线按「平台 × 显示语言」分组。中文组沿用旧键（pc），英文组用 pc|en ——
        #   推送文本在差量比对时生成，两种语言的群各比对、各渲染一份；
        #   数据请求走客户端缓存，不会因为多一种语言而多打上游。
        groups = sorted({self._baseline_key(s) for s in subs})
        for gone in [p for p in self._last if p not in groups]:
            self._last.pop(gone, None)  # 该平台 / 语言已无订阅：基线作废
        had_pending = bool(self._pending)
        await self._flush_pending(now, subs)
        deliveries = {}
        for group in groups:
            group_subs = [s for s in subs if self._baseline_key(s) == group]
            platform = group_subs[0].platform
            with (
                i18n.use_lang(group_subs[0].preferred_lang()),
                display_time.use_zone(self.display_timezone),
            ):
                await self._collect_deliveries(platform, group, group_subs, deliveries)
        for (umo, kind, key), jobs in deliveries.items():
            if len(jobs) == 1:
                lang, recipients, body, text_for, meta = jobs[0]
                with i18n.use_lang(lang), display_time.use_zone(self.display_timezone):
                    await self._deliver(umo, kind, key, body, recipients, now, text_for, meta=meta)
                continue
            recipients = []
            sections = []
            expiry = []
            for lang, matches, body, text_for, meta in jobs:
                if not (eligible := self._eligible(matches, key)):
                    continue
                sids = {sub.sid for sub in eligible}
                with i18n.use_lang(lang):
                    body = text_for(sids) if text_for else body
                if not body:
                    continue
                section = {"locale": lang, "sids": sorted(sids), "text": body}
                if "parts" in meta:
                    section["parts"] = _bounty_parts_for(meta["parts"], sids)
                if meta.get("expires") is not None:
                    expiry.append(meta["expires"])
                recipients.extend(eligible)
                sections.append(section)
            if sections:
                meta = {"sections": sections}
                if expiry:
                    meta["expires"] = min(expiry)
                await self._deliver(
                    umo,
                    kind,
                    key,
                    "\n\n".join(row["text"] for row in sections),
                    recipients,
                    now,
                    meta=meta,
                )
        # 数据源整体失败 ⇒ tick 级指数退避；有任何一类成功即复位
        if self._tick_ok:
            self._fail_streak = 0
        elif self._tick_fail:
            self._fail_streak += 1
        if self._tick_ok or had_pending or self._pending:
            await self._save_state(now if self._tick_ok else None)

    async def _arbi_line_en(self, sl: dict) -> str:
        """仲裁推送的英文节点行：节点（星球） · 类型 · 派系 + 评级；取不到英文表时回落中文原行。"""
        if i18n.uses_tc_pack():
            key = sl["key"]
            node = de_worldstate.sol_node(key)
            return " · ".join(
                filter(
                    None,
                    (
                        de_worldstate._node_name(key),
                        de_worldstate.fissure_mission(key, node.get("type", ""))[0],
                        de_worldstate.faction_name(node.get("enemy", "")),
                    ),
                )
            )
        try:
            from .commands.arbitration import _arb_en_node

            _sched, nodes, tier_of = await arbi.fetch_tables(self.client)
            name, system, mission, faction = _arb_en_node(nodes, sl["key"])
        except Exception:  # noqa: BLE001 - 取不到就用 arbi 的原行，不阻断推送
            return sl["line"]
        head = " · ".join(
            p for p in (f"{name} ({system})" if system else name, mission, faction) if p
        )
        tv = arbi.tier_label(sl["key"], tier_of)
        return f"{head}　[{tv}]" if tv else head

    @staticmethod
    def _baseline_key(sub: Subscription) -> str:
        lang = sub.stored_lang()
        return sub.platform if lang == "zh" else f"{sub.platform}|{lang}"

    async def _collect_deliveries(
        self, platform: str, group: str, subs: list[Subscription], deliveries: dict
    ) -> None:
        events = await self._snapshot_diff(platform, subs, baseline_key=group)
        if not events:
            return
        by_event: dict[str, list[Subscription]] = {}
        for sub in subs:
            if sub.platform == platform:
                by_event.setdefault(sub.event_id, []).append(sub)
        for kind, key, text in events:
            cands = by_event.get(event_code(kind), [])
            # 同群多条筛选只派发给自身规则命中的订阅，保留原有回退与存储顺序。
            matched = self._matched.get(key)
            prefer = cands
            if matched:
                prefer = [s for s in cands if s.sid in matched] or cands
            by_umo: dict[str, list[Subscription]] = {}
            for sub in prefer:
                by_umo.setdefault(sub.scope, []).append(sub)
            for umo, recipients in by_umo.items():
                deliveries.setdefault((umo, kind, key), []).append(
                    (
                        i18n.current_lang(),
                        recipients,
                        text,
                        self._text_for.get(key),
                        self._event_meta.get((kind, key), {}),
                    )
                )

    def next_delay(self) -> float:
        """下一次 tick 前的等待秒数：数据源持续失败时指数退避（上限 10 分钟），恢复即复位。"""
        if self._fail_streak <= 0:
            return float(self.interval)
        return float(min(self.interval * (2 ** min(self._fail_streak, 6)), max(self.interval, 600)))

    # ------------------------------------------------------------------
    # 基线落盘（重启补推）
    # ------------------------------------------------------------------
    def _load_state(self) -> None:
        """读运行目录里的基线快照：30 分钟内沿用（重启后正常 diff 补推停机期间的新事件），
        更旧 / 损坏则丢弃（只重新建基线、不推存量）。"""
        p = self.state_path
        if p is None:
            return
        try:
            if not p.exists():
                return
            data = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("推送快照应为对象")
        except Exception as exc:  # noqa: BLE001
            self.log.warning("推送快照不可用（%s），本次重新建基线", type(exc).__name__)
            return
        receipts = data.get("receipts", [])
        if isinstance(receipts, list):
            for receipt in receipts:
                self._restore_receipt(receipt)
        now = time.time()
        self._restore_pending(data.get("pending", []), now)
        try:
            ts = _pause_number(data.get("ts"))
            last = data.get("last")
            if not isinstance(last, dict) or not all(isinstance(v, dict) for v in last.values()):
                raise ValueError("last 结构不对")
        except (ValueError, OverflowError) as exc:
            self.log.warning("推送基线快照不可用（%s），本次重新建基线", type(exc).__name__)
            return
        age = now - ts
        if 0 <= age <= BASELINE_MAX_AGE:
            self._last = last
            self._saved_last = copy.deepcopy(last)
            self._baseline_ts = ts
            self.log.info("已载入推送基线快照（%d 秒前），停机期间的新事件将补推", int(age))
        else:
            self.log.info("推送基线快照已过期（%d 秒前，>30 分钟），只重建基线不补推", int(age))

    def _restore_receipt(self, receipt) -> None:
        if not isinstance(receipt, dict) or not all(
            isinstance(receipt.get(k), str) and receipt[k] for k in ("umo", "kind", "key")
        ):
            return
        sids, stamp = receipt.get("sids"), receipt.get("ts")
        if (
            not isinstance(sids, list)
            or not sids
            or not all(isinstance(s, str) and s for s in sids)
        ):
            return
        if type(stamp) not in (int, float):
            return
        try:
            stamp = _pause_number(stamp)
        except (ValueError, OverflowError):
            return
        self._receipts.append(
            {k: receipt[k] for k in ("umo", "kind", "key", "sids")} | {"ts": stamp}
        )

    def _restore_pending(self, items, now: float) -> None:
        """队列损坏不影响旧基线；仅恢复未过期、未耗尽且仍有对应订阅的待发项。"""
        if not isinstance(items, list):
            self.log.warning("待重投队列结构不对，已忽略（保留基线）")
            return
        live = {s.sid: s for s in self.store.all() if not s.expired(now)}
        for it in items:
            if not isinstance(it, dict):
                continue
            if not all(
                isinstance(it.get(k), str) and it[k] for k in ("umo", "kind", "key", "text")
            ):
                continue
            created, tries, sids = it.get("created"), it.get("tries"), it.get("sids")
            if (
                not isinstance(sids, list)
                or not sids
                or not all(isinstance(s, str) and s for s in sids)
            ):
                continue
            chunks, confirmed = it.get("chunks"), it.get("confirmed")
            if "chunks" in it or "confirmed" in it:
                if (
                    not isinstance(chunks, list)
                    or not chunks
                    or not all(isinstance(chunk, str) and chunk for chunk in chunks)
                    or "".join(chunks) != it["text"]
                    or type(confirmed) is not int
                    or not 0 <= confirmed <= len(chunks)
                ):
                    continue
                if confirmed == len(chunks):
                    # 旧版快照的末片可能迟到。已确认整条的消费不受重投 TTL、窗口和预算限制。
                    self._restore_receipt({**it, "ts": created})
                    continue
            if type(created) not in (int, float) or not now - PENDING_TTL <= created <= now:
                continue
            if type(tries) is not int or not 0 <= tries < PENDING_MAX_TRIES:
                continue
            eligible_sids = [
                sid
                for sid in sids
                if sid in live
                and live[sid].scope == it["umo"]
                and live[sid].event_id == event_code(it["kind"])
                and it["key"] not in live[sid].notified
            ]
            if eligible_sids:
                record = {
                    **{k: it[k] for k in ("umo", "kind", "key", "text", "created", "tries")},
                    "sids": eligible_sids,
                }
                if it.get("unattempted") is True:
                    record["unattempted"] = True
                if chunks:
                    record.update(chunks=chunks, confirmed=confirmed)
                if "expires" in it:
                    try:
                        if type(it["expires"]) not in (int, float):
                            continue
                        record["expires"] = _pause_number(it["expires"])
                    except (ValueError, OverflowError):
                        continue
                    if record["expires"] <= now:
                        continue
                if "sections" in it:
                    sections = it["sections"]
                    if not _valid_push_parts(sections, set(sids)) or any(
                        row.get("locale") not in ("zh", "en", "tc")
                        or (
                            "parts" in row and not _valid_push_parts(row["parts"], set(row["sids"]))
                        )
                        for row in sections
                    ):
                        continue
                    if {sid for row in sections for sid in row["sids"]} != set(sids):
                        continue
                    if it["text"] != "\n\n".join(row["text"] for row in sections):
                        continue
                    record["sections"] = sections
                elif "parts" in it:
                    parts = it["parts"]
                    if (
                        event_code(it["kind"]) != "bounties"
                        or not isinstance(parts, list)
                        or not parts
                    ):
                        continue
                    if any(
                        not isinstance(part, dict)
                        or not isinstance(part.get("text"), str)
                        or not part["text"]
                        or not isinstance(part.get("sids"), list)
                        or not part["sids"]
                        or any(not isinstance(sid, str) or sid not in sids for sid in part["sids"])
                        for part in parts
                    ):
                        continue
                    surviving = set(eligible_sids)
                    record["parts"] = _bounty_parts_for(parts, surviving)
                    covered = {sid for part in record["parts"] for sid in part["sids"]}
                    if covered != surviving:
                        # 分行缺失时不能把没有对应正文的订阅一起 @ 或消费。
                        continue
                    if record.get("confirmed") and surviving != set(sids):
                        with i18n.use_lang(live[eligible_sids[0]].preferred_lang()):
                            body = _bounty_parts_text(record["parts"], surviving)
                        try:
                            progress = _bounty_retry_chunks(
                                LiteralProgress(record["chunks"], record["confirmed"]),
                                parts,
                                surviving,
                                body,
                            )
                        except ValueError:
                            continue
                        record.update(
                            text=body, chunks=progress.chunks, confirmed=progress.confirmed
                        )
                elif event_code(it["kind"]) == "bounties" and set(eligible_sids) != set(sids):
                    # 老队列只有合并正文，收件集合改变后无法安全拆回各订阅，保留订阅而跳过旧条目。
                    continue
                self._pending.append(record)

    async def _save_state(self, now: float | None, *, checkpoint=False, required=False) -> None:
        """中途写入待发项或回执时，只带上已经完整派发过的那轮基线。"""
        if self.state_path is None or self._owner.current is not self:
            return

        async def write():
            state = {
                "last": self._saved_last if checkpoint else self._last,
                "pending": self._pending,
            }
            if self._receipts:
                state["receipts"] = self._receipts
            snapshot = copy.deepcopy(state)
            snapshot["ts"] = self._baseline_ts if now is None else now
            await asyncio.to_thread(
                write_json_atomic, self.state_path, snapshot, replace=self._replace_owned
            )
            self._baseline_ts = snapshot["ts"]
            self._saved_last = snapshot["last"]

        try:
            async with self._state_lock:
                await finish_write(write())
        except Exception as exc:  # noqa: BLE001 - 落盘失败不影响推送
            if not self._state_warned:
                self._state_warned = True
                self.log.warning("推送状态落盘失败：%s", type(exc).__name__)
            if required:
                raise _CheckpointFailed from exc

    # ------------------------------------------------------------------
    # 到期提醒
    # ------------------------------------------------------------------
    async def _expire_sweep(self, now: float) -> None:
        """gc 过期订阅；被清理的在该群发一条简短提醒（@ 订阅人，同群同 tick 合并）。"""
        try:
            gone = self.store.expired_list(now)
        except Exception as exc:  # noqa: BLE001
            self.log.warning("扫描过期订阅失败：%s", type(exc).__name__)
            gone = []
        try:
            removed = 0
            if gone:
                removed = await self.store.remove(lambda s: s.expired(now), retain_on_failure=True)
            if self._subs_save_pending and not removed:
                await self.store.save()
            self._subs_save_pending = False
        except Exception as exc:  # noqa: BLE001 - 写盘失败：内存已清，下次再落盘
            self._subs_save_pending = True
            self.log.warning("订阅状态补写失败：%s", type(exc).__name__)
        by_umo: dict[str, list[Subscription]] = {}
        for s in gone:
            if self.can_push is None or self.can_push(s.umo):
                by_umo.setdefault(s.scope, []).append(s)
        for umo, items in by_umo.items():
            if not self._group_on(umo):
                continue  # 暂停中的群不打扰
            by_lang: dict[str, list[Subscription]] = {}
            for s in items:
                by_lang.setdefault(s.preferred_lang(), []).append(s)
            sections = []
            for lang, matches in by_lang.items():
                with i18n.use_lang(lang):
                    sections.append(self._expire_text(matches))
            text = "\n\n".join(sections)
            at_ids = _subscriber_ids(items)
            try:
                await self._send_once(umo, text, at_ids, target=items[0].umo)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 提醒发不出去不重试（订阅本就结束了）
                self.log.warning(
                    "到期提醒发送失败（%s）：%s",
                    mask_umo(umo),
                    _delivery_failure_reason(exc),
                )
            else:
                # 记录成功投递，保持与普通推送的日志口径一致。
                self.log.info(
                    "到期提醒已发出（%s）：%d 条 %s",
                    mask_umo(umo),
                    len(items),
                    " ".join(f"#{s.sid}" for s in items),
                )

    @staticmethod
    def _expire_text(items: list[Subscription]) -> str:
        """到期提醒正文（当前语言由调用方用 use_lang 包住）。"""
        from .commands.dun import _ev_name, _rule_en, subscription_rule_display

        parts = []
        for item in items:
            if i18n.uses_tc_pack():
                rule = subscription_rule_display(item)
            elif i18n.is_en():
                rule = _rule_en(item.rule, item.event)
            else:
                rule = item.rule
            label = i18n.format_ui(
                "subscription.expired_item", sid=item.sid, event=_ev_name(item.event)
            )
            if rule:
                label = i18n.format_ui("subscription.expired_rule", item=label, rule=rule)
            parts.append(label)
        return i18n.format_ui(
            "subscription.expired",
            count=len(items),
            items=(", " if i18n.current_lang() == "en" else "、").join(parts),
        )

    # ------------------------------------------------------------------
    # 派发
    # ------------------------------------------------------------------
    def _group_on(self, umo: str) -> bool:
        """群推送开关（`.关闭 推送` = 订阅暂停，不消费、不记 notified）。"""
        if self.can_push is not None and not self.can_push(umo):
            return False
        if self.groups is None:
            return True
        try:
            return bool(self.groups.get(umo).get("push"))
        except Exception:  # noqa: BLE001 - 查不到开关就按开处理（宁可多推，不丢推送）
            return True

    # ---- 连续失败「暂停推送」（2026-10-17）--------------------------------
    def _pause_of(self, umo: str) -> Optional[dict]:
        """该会话的暂停记录；没有 ⇒ None。

        有 GroupStore 时**只认它**（``set_pause`` 写盘成功后发布内存快照）：
        若另存一份守护内存镜像，群内 ``.开启 推送`` 清了存档却清不到镜像，会话会继续被暂停到重载。
        拿不到 GroupStore（离线 / 测试桩）才退回守护内存表。
        """
        if self.groups is not None:
            try:
                info = self.groups.pause_of(umo)
            except Exception:  # noqa: BLE001 - 读不到按未暂停处理（宁可多推，不丢推送）
                return None
        else:
            info = self._pause.get(umo)
        if not isinstance(info, dict):
            self._bad_pause_warned.discard(umo)
            return None
        normalized = dict(info)
        try:
            for key in ("since", "next_try", "fails"):
                value = info.get(key)
                if value is None:
                    continue  # 历史缺省字段保留原有 now/0 回退语义。
                number = _pause_number(value)
                if key == "fails":
                    if not number.is_integer():
                        raise ValueError("暂停次数应为整数")
                    normalized[key] = int(number)
                else:
                    normalized[key] = number
        except (ValueError, OverflowError):
            if umo not in self._bad_pause_warned:
                self._bad_pause_warned.add(umo)
                self.log.warning(
                    "%s：暂停记录字段不合法，仅跳过该会话；管理员可重新开启推送恢复",
                    mask_umo(umo),
                )
            return _InvalidPause()
        self._bad_pause_warned.discard(umo)
        return normalized

    async def _write_pause(self, umo: str, info: Optional[dict]) -> None:
        """通过 GroupStore 写入或解除暂停，缺少存储时使用守护内存表。"""
        if self.groups is None:
            if info is None:
                self._pause.pop(umo, None)
            else:
                self._pause[umo] = dict(info)
            return
        try:
            await self.groups.set_pause(umo, info)
        except Exception as exc:  # noqa: BLE001 - 下一次失败可重试写入暂停
            self.log.warning("暂停状态写盘失败（%s）：%s", mask_umo(umo), type(exc).__name__)

    async def _pause_or_purge(self, umo: str, err: BaseException, n_fail: int, now: float) -> None:
        """连续失败达阈值：未暂停 ⇒ 改为暂停推送；已暂停（本次是试发）⇒ 满 7 天才清理订阅。"""
        prev = self._pause_of(umo)
        if isinstance(prev, _InvalidPause):
            return
        if prev is None:
            await self._write_pause(
                umo,
                {
                    "since": now,
                    "next_try": now + PAUSE_RETRY_SECS,
                    "reason": _delivery_failure_reason(err),
                    "fails": n_fail,
                },
            )
            # 暂停期间不再重投 ⇒ 清掉该会话的待发队列（照 _purge_umo 的写法）
            self._pending[:] = [p for p in self._pending if p["umo"] != umo]
            self.log.warning(
                "%s：连续 %d 轮发送失败 → 已暂停该会话推送"
                "（%d 小时后重试；满 %d 天仍失败才清理，面板可手动恢复）",
                mask_umo(umo),
                n_fail,
                PAUSE_RETRY_SECS // 3600,
                PAUSE_PURGE_SECS // 86400,
            )
            return
        since = float(prev.get("since") or now)
        if now - since >= PAUSE_PURGE_SECS:
            await self._purge_umo(umo, f"暂停 {PAUSE_PURGE_SECS // 86400} 天仍发送失败")
            await self._write_pause(umo, None)
            return
        await self._write_pause(
            umo,
            {
                "since": since,
                "next_try": now + PAUSE_RETRY_SECS,
                "reason": _delivery_failure_reason(err),
                "fails": int(prev.get("fails") or 0) + 1,
            },
        )
        self.log.warning(
            "%s：暂停期间试发仍失败（暂停已 %d 天）→ %d 小时后再试",
            mask_umo(umo),
            int((now - since) // 86400),
            PAUSE_RETRY_SECS // 3600,
        )

    def _subscription_time(self, now: float):
        with display_time.use_zone(self.display_timezone):
            return display_time.local_datetime(now)

    def _can_deliver(self, umo: str, now: float) -> bool:
        if self._retired or not self._group_on(umo):
            return False
        pause = self._pause_of(umo)
        return pause is None or (
            not isinstance(pause, _InvalidPause) and now >= float(pause.get("next_try") or 0)
        )

    def _eligible(self, subs_u: list[Subscription], key: str) -> list[Subscription]:
        """本事件对这批（同会话）订阅里：仍存活 / 当前时间窗允许 / 没就此事件通知过的那些。"""
        now = time.time()
        local = self._subscription_time(now)
        out = []
        for s in subs_u:
            if s.sid in self._dead or key in s.notified:
                continue
            if s.expired(now):
                # 本轮取数或前面的发送可能跨过到期点；留给下一轮正常 gc 和到期提醒。
                self._dead.add(s.sid)
                continue
            if not self.store.has(s.sid, unnotified=key):
                # 迟到回执可能更新了上轮持有的订阅对象，派发前以当前存档复查。
                continue
            if not s.time_window().allows(local):
                continue
            out.append(s)
        return out

    async def _deliver(
        self,
        umo: str,
        kind: str,
        key: str,
        text: str,
        subs_u: list[Subscription],
        now: float,
        text_for=None,
        retry: Optional[dict] = None,
        *,
        meta: Optional[dict] = None,
    ) -> str:
        """向一个会话派发一条事件；返回 ok（已送达）、fail（发送失败）、defer（延后）或 skip（无需发）。

        · 只合并 @「本事件命中、时间窗当前允许、尚未就此事件通知过、仍存活」的订阅，
          被合并的订阅同样记 notified 并按各自时长语义消费（一次性的被 @ 即消费）；
        · 群开关关闭 ⇒ 整体跳过（不消费、不记 notified）；
        · 瞬时发送失败 ⇒ 进待发队列下一轮重投（有重试次数与过期上限）。
        """
        if not self._can_deliver(umo, now):
            return "skip"
        if retry is None and any(
            (p["umo"], event_code(p["kind"]), p["key"]) == (umo, event_code(kind), key)
            for p in (*self._pending, *self._receipts)
        ):
            return "defer"  # 重启后旧基线可能再次检出已登记的事件。
        meta = (
            retry
            if retry is not None
            else meta
            if meta is not None
            else self._event_meta.get((kind, key), {})
        )
        if meta.get("expires") is not None and time.time() >= meta["expires"]:
            return "skip"
        if retry is not None and umo in self._owner.sending:
            return "defer"
        elig = self._eligible(subs_u, key)
        if not elig:
            return "skip"
        elig_sids = {s.sid for s in elig}
        sections = None
        if "sections" in meta:
            sections = _delivery_sections(meta["sections"], elig_sids)
            body = "\n\n".join(row["text"] for row in sections)
        elif event_code(kind) == "bounties" and retry is not None:
            if "parts" in retry:

                def text_for(sids):
                    return _bounty_parts_text(retry["parts"], sids)
            elif elig_sids != set(retry["sids"]):
                return "skip"  # 旧的不透明合并正文不能在收件集合改变后原样转发。
        if sections is None:
            body = text_for(elig_sids) if text_for else text
        if not body:
            return "skip"
        progress = LiteralProgress(meta.get("chunks", []), meta.get("confirmed", 0))
        if progress.chunks and body != text:
            if progress.confirmed:
                try:
                    parts = (
                        _section_parts(meta["sections"])
                        if "sections" in meta
                        else meta.get("parts")
                    )
                    if parts is None:
                        return "skip"
                    progress = _bounty_retry_chunks(progress, parts, elig_sids, body)
                except ValueError:
                    self.log.warning("待重投赏金分行与原文不符，键=%s", key)
                    return "skip"
            else:
                progress = LiteralProgress()
        # 宿主回退也只收到未确认后缀。原生桥沿用分片边界，不受重载或配置变化影响。
        remaining = "".join(progress.chunks[progress.confirmed :]) if progress.chunks else body
        at_ids = _subscriber_ids(elig)
        record = retry
        if record is None:
            record = {
                "umo": umo,
                "kind": kind,
                "key": key,
                "created": now,
                "tries": 0,
                "unattempted": True,
            }
            self._pending.append(record)
        record.update(text=body, sids=[s.sid for s in elig])
        if "expires" in meta:
            record["expires"] = meta["expires"]
        if "parts" in meta:
            record["parts"] = _bounty_parts_for(meta["parts"], elig_sids)
        if sections is not None:
            record["sections"] = sections
        if progress.chunks:
            record.update(chunks=progress.chunks, confirmed=progress.confirmed)
        else:
            record.pop("chunks", None)
            record.pop("confirmed", None)

        async def confirmed(cursor: LiteralProgress):
            # 在取得回执的协程内同步更新状态并把写入交给守护，覆盖等订阅锁的阶段。
            active = self._owner.current
            pending = record if active is self else active._pending_for(record)
            if cursor.complete:
                receipt = {k: record[k] for k in ("umo", "kind", "key", "sids")}
                receipt["ts"] = now
                active._receipts.append(receipt)
                if pending is not None:
                    active._discard_pending(pending)
                work = active._consume_receipt(receipt, elig)
            elif pending is not None:
                if "sections" in record and pending["sids"] != record["sids"]:
                    sids = set(pending["sids"])
                    sections = _delivery_sections(record["sections"], sids)
                    body = "\n\n".join(row["text"] for row in sections)
                    cursor = _bounty_retry_chunks(
                        cursor, _section_parts(record["sections"]), sids, body
                    )
                    pending.update(sections=sections, text=body)
                elif "parts" in record and pending["sids"] != record["sids"]:
                    cursor = _bounty_retry_chunks(
                        cursor, record["parts"], set(pending["sids"]), pending["text"]
                    )
                pending.update(chunks=cursor.chunks, confirmed=cursor.confirmed)
                work = active._save_state(None, checkpoint=True, required=True)
            else:
                return
            task = asyncio.create_task(work)
            active._receipt_tasks.add(task)
            task.add_done_callback(active._receipt_finished)
            await asyncio.shield(task)

        progress.on_confirm = confirmed
        if progress.complete:
            await confirmed(progress)
            return "ok"
        try:
            await self._save_state(None, checkpoint=True, required=True)
        except _CheckpointFailed:
            return "defer"
        if record not in self._pending:
            return "defer"  # 等待检查点期间，迟到回执已接手此事件。
        if self.state_path is not None:
            # 排队写快照期间可能有取消、窗口截止或轮换到期。
            ready_at = time.time()
            if (
                not self._can_deliver(umo, ready_at)
                or ready_at - record["created"] > PENDING_TTL
                or record.get("expires") is not None
                and ready_at >= record["expires"]
            ):
                self._discard_pending(record)
                return "skip"
            live = self._eligible(elig, key)
            if len(live) != len(elig):
                if not live:
                    self._discard_pending(record)
                    return "skip"
                return await self._deliver(umo, kind, key, body, live, now, retry=record)
        result = await self._send_guarded(umo, remaining, at_ids, now, progress, target=elig[0].umo)
        if result == "fail":
            if not record.pop("unattempted", False):
                record["tries"] += 1
            if umo in self._purged_umos or self._pause_of(umo) is not None:
                self._discard_pending(record)
        return result

    def _discard_pending(self, record: dict) -> None:
        if record in self._pending:
            self._pending.remove(record)

    def _receipt_finished(self, task: asyncio.Task) -> None:
        self._receipt_tasks.discard(task)
        if not task.cancelled():
            task.exception()

    async def _wait_receipts(self) -> None:
        while self._receipt_tasks:
            await asyncio.wait(self._receipt_tasks.copy())

    async def _wait_send(self, task: asyncio.Task) -> bool:
        done, _ = await asyncio.wait({task}, timeout=self.SEND_TIMEOUT)
        return bool(done)

    async def _send_once(
        self,
        umo: str,
        body: str,
        at_ids: list,
        progress: LiteralProgress | None = None,
        *,
        target: str | None = None,
    ) -> None:
        """每个会话最多一笔在途发送。适配器延迟响应取消也有界返回。"""
        if self._retired or umo in self._owner.sending:
            raise _SendBusy("上次发送仍未退出")

        async def transmit():
            token = literal_progress.set(progress)
            try:
                if await self.send(target or umo, body, at=at_ids) is False:
                    raise RuntimeError("发送回调明确返回未发送")
                if progress is not None:
                    await progress.confirm_message(body)
            finally:
                literal_progress.reset(token)

        task = asyncio.create_task(transmit())
        self._sending[umo] = self._owner.sending[umo] = task

        def finished(done):
            self._sending.pop(umo, None)
            self._owner.sending.pop(umo, None)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(finished)
        try:
            done = await self._wait_send(task)
        finally:
            if not task.done():
                if progress is not None:
                    progress.stopped = True  # 即使适配器吞取消，也不能在后台继续投递后片。
                task.cancel()
        if progress is not None and progress.complete:
            await self._wait_receipts()
            return
        if not done:
            raise TimeoutError("发送超时，送达未确认")
        if task.cancelled():
            raise RuntimeError("发送被取消（非守护停止）")
        task.result()

    async def _send_guarded(
        self,
        umo: str,
        body: str,
        at_ids: list,
        now: float | None = None,
        progress: LiteralProgress | None = None,
        *,
        target: str | None = None,
    ) -> str:
        """真正发送一次；失败记 WARNING 并累计连续失败。

        · 识别出「群不在了」⇒ 照旧立即清理订阅；
        · 连续失败达 FAIL_PURGE_THRESHOLD ⇒ 暂停该会话推送（满 PAUSE_PURGE_SECS 才清理）。
        """
        now = time.time() if now is None else now
        try:
            await self._send_once(umo, body, at_ids, progress, target=target)
            return "ok"
        except (_SendBusy, _CheckpointFailed):
            return "defer"
        except Exception as exc:  # noqa: BLE001
            err = exc
            self.log.warning("推送失败（%s）：%s", mask_umo(umo), _delivery_failure_reason(err))
        if self._retired or (self.can_push is not None and not self.can_push(target or umo)):
            return "defer"
        # —— 失败累计（每会话每 tick 最多记一次）——
        if self._fail_tick.get(umo) != self._tick_no:
            self._fail_tick[umo] = self._tick_no
            self._fail_count[umo] = self._fail_count.get(umo, 0) + 1
        fatal = bool(_FATAL_SEND_RE.search(str(err)))
        n_fail = self._fail_count.get(umo, 0)
        if fatal:
            await self._purge_umo(umo, "发送目标不可达（群不存在/被踢类错误）")
        elif n_fail >= FAIL_PURGE_THRESHOLD:
            await self._pause_or_purge(umo, err, n_fail, now)
        return "fail"

    async def _purge_umo(self, umo: str, reason: str) -> None:
        """清理一个不可达会话的全部订阅（留 WARNING，之后不再刷屏）。"""
        sids = {s.sid for s in self.store.all() if s.scope == umo}
        try:
            n = await self.store.remove(lambda s: s.scope == umo, retain_on_failure=True)
        except Exception as exc:  # noqa: BLE001
            self._subs_save_pending = True
            n = len(sids)
            self.log.warning("清理 %s 的订阅时写盘失败：%s", mask_umo(umo), type(exc).__name__)
        self._dead |= sids
        self._purged_umos.add(umo)
        self._pending[:] = [p for p in self._pending if p["umo"] != umo]
        self._fail_count.pop(umo, None)
        self.log.warning("%s：%s → 已清理该会话 %d 条订阅", mask_umo(umo), reason, n)

    async def _consume_receipt(
        self, receipt: dict, delivered: list[Subscription], *, replay=False
    ) -> None:
        """先保存平台回执，再幂等消费订阅。订阅写入成功才撤销回执。"""
        if not replay:
            await self._save_state(None, checkpoint=True)
        if self._owner.current is not self:
            return
        try:
            self._dead.update(
                await self.store.consume_batch(
                    delivered,
                    receipt["key"],
                    receipt["ts"],
                    retain_on_failure=True,
                    persist_unchanged=replay,
                )
            )
        except Exception as exc:  # noqa: BLE001
            # 连内存消费都未能执行时，本轮也不能再向这些 SID 派发其他事件。
            self._dead.update(s.sid for s in delivered if receipt["key"] not in s.notified)
            self.log.warning("已送达的订阅状态写盘失败，下轮补写：%s", type(exc).__name__)
        else:
            self._receipts.remove(receipt)
            await self._save_state(None, checkpoint=True)
        if not replay and self._owner.current is self:
            umo = receipt["umo"]
            self._fail_count.pop(umo, None)
            if self._pause_of(umo) is not None:
                await self._write_pause(umo, None)
                self.log.info("%s：推送已恢复（试发成功，解除暂停）", mask_umo(umo))
            self.log.info(
                "已推送 事件=%s 键=%s → %s（实例 %s）",
                receipt["kind"],
                receipt["key"],
                mask_umo(umo),
                id(self),
            )

    async def _flush_pending(self, now: float, subs: list[Subscription]) -> None:
        """重投上一轮发送失败的事件：最多重试 PENDING_MAX_TRIES 轮，超过 PENDING_TTL 秒即丢。"""
        if not self._pending:
            return
        await self._wait_receipts()
        legacy_fissures = {}  # 本轮每平台最多补查一次，客户端 HTTP 缓存仍可复用。
        bounty_round = None
        checked_bounty = False
        for it in self._pending.copy():
            if it not in self._pending:
                continue
            expired = time.time() - it["created"] > PENDING_TTL
            if expired or it["tries"] >= PENDING_MAX_TRIES:
                self.log.warning(
                    "待重投事件放弃（%s 键=%s，已试 %d 次，%s）",
                    mask_umo(it["umo"]),
                    mask_in_text(it["key"], it["umo"]),
                    it["tries"],
                    "超过有效期" if expired else "达到重试次数上限",
                )
                self._discard_pending(it)
                continue
            # 用本 tick 的订阅对象（与主派发共用同一份内存状态，避免互相覆盖 notified / hits_left）
            subs_u = [s for s in subs if s.sid in it["sids"]]
            if not subs_u:
                self._discard_pending(it)
                continue
            if event_code(it["kind"]) == "bounties" and "expires" not in it:
                if not checked_bounty:
                    checked_bounty = True
                    try:
                        bounty_round = _bounty_round(await self.client.bounty_cycle())
                    except Exception:  # 源暂不可用时保留原 TTL 和次数
                        pass
                if bounty_round is None:
                    continue
                key, end = bounty_round
                if it["key"] != f"bounty-{key}":
                    self._discard_pending(it)
                    continue
                it["expires"] = end
            if event_code(it["kind"]) == "fissures" and "expires" not in it:
                platforms = {s.platform for s in subs_u}
                if len(platforms) != 1:
                    continue
                platform = next(iter(platforms))
                if platform not in legacy_fissures:
                    try:
                        snapshot = await self.client.fissures(platform)
                        if not isinstance(snapshot, list) or any(
                            not isinstance(f, dict)
                            or not isinstance(f.get("id"), str)
                            or not f["id"]
                            for f in snapshot
                        ):
                            raise ValueError("裂隙列表结构不合法")
                        legacy_fissures[platform] = snapshot
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        legacy_fissures[platform] = None
                snapshot = legacy_fissures[platform]
                if snapshot is None:
                    continue  # 源失败时保留原 created/tries/TTL。
                source = next((f for f in snapshot if f.get("id") == it["key"]), None)
                if source is None:
                    self._discard_pending(it)
                    continue
                expiry = source.get("expiry")
                end = parse_iso(expiry) if isinstance(expiry, str) else None
                if end is None:
                    continue
                it["expires"] = end.timestamp()
            with (
                i18n.use_lang(subs_u[0].preferred_lang()),
                display_time.use_zone(self.display_timezone),
            ):
                res = await self._deliver(
                    it["umo"], it["kind"], it["key"], it["text"], subs_u, now, None, retry=it
                )
            if res == "skip":
                self._discard_pending(it)

    # ------------------------------------------------------------------
    async def _snapshot_diff(
        self, platform: str, subs: list[Subscription], baseline_key: Optional[str] = None
    ) -> list[tuple[str, str, str]]:
        """拉取快照并产出 (事件类型, 去重键, 推送文本) 列表。

        每种事件类型的取数**各自 try/except**：一个源失败只丢该类型本轮，
        不拖累同一轮里排在它后面的其它类型（旧实现一个 try 包到底，
        裂隙源挂了夜灵 / 入侵 / 新闻全部饿死）。
        基线按「平台 × 事件类型」独立：某类型本轮无人订阅 ⇒ 丢弃其基线，
        之后再有人订阅的那一轮只建基线不推（不灌存量）。
        """
        wanted = {s.event_id for s in subs if s.platform == platform}
        out: list[tuple[str, str, str]] = []
        self._matched = {}  # 事件key -> 命中的 sub.sid（仅筛选类事件）
        self._text_for = {}  # 事件key -> 按「该会话命中的订阅」现算文本（赏金合并用）
        self._event_meta = {}
        last = self._last.setdefault(baseline_key or platform, {})
        for _ev, _keys in BASELINE_KEYS.items():
            if event_code(_ev) not in wanted:
                for _k in _keys:
                    last.pop(_k, None)
        for events, check in HANDLERS:
            if not any(event_code(e) in wanted for e in events):
                continue
            # 只取本组依赖的基线。本组失败时，半成品、去重键、筛选命中和到期时间一并丢弃。
            try:
                previous = {
                    key: copy.deepcopy(last[key])
                    for event in events
                    for key in BASELINE_KEYS[event]
                    if key in last
                }
                batch = EventBatch(platform, subs, wanted, previous)
                await check(self, batch)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # 单类型失败不阻塞后续事件
                self._tick_fail += 1
                self.log.warning(
                    "%s %s 快照拉取失败：%s", platform, "/".join(events), type(exc).__name__
                )
                continue
            last.update(batch.baseline)
            self._matched.update(batch.matches)
            self._text_for.update(batch.texts)
            self._event_meta.update(batch.metadata)
            out.extend(batch.events)
            self._tick_ok += 1
        return out
