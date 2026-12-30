# -*- coding: utf-8 -*-
"""群级配置与蹲订阅的本地持久化（JSON，原子写）。"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import time
import uuid
from bisect import bisect_left
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import i18n
from .logging_compat import logger
from .parser import TimeWindow
from .paths import atomic_write_text


async def finish_write(write, *, report_write_failure=False):
    """等待原子写盘收尾，按调用方策略传播取消或写入异常。"""
    writer = asyncio.create_task(write)
    cancelled = False
    while not writer.done():
        try:
            await asyncio.shield(writer)
        except asyncio.CancelledError:
            # to_thread 取消不了已运行的线程；包括重复取消在内，都等写盘收口再放锁。
            cancelled = True
        except Exception:
            break  # 下方统一提取线程异常，避免后台异常无人读取。
    try:
        result = writer.result()
    except Exception as exc:
        if cancelled and not report_write_failure:
            raise asyncio.CancelledError from exc
        raise
    if cancelled:
        raise asyncio.CancelledError
    return result


def write_json_atomic(
    path: Path, snapshot: Any, *, indent: int | None = None, replace=None
) -> None:
    """在线程内完成序列化和原子写；同一实例由 save 的锁串行保护。"""
    atomic_write_text(
        path, json.dumps(snapshot, ensure_ascii=False, indent=indent), sync=True, replace=replace
    )


def push_pause_reason(value) -> str:
    """暂停原因只使用约定的投递异常分类。"""
    return "delivery_timeout" if value == "delivery_timeout" else "delivery_failed"


class JsonStore:
    """极简 JSON 存储：加载到内存，保存时先写临时文件再原子替换。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = asyncio.Lock()
        self._data: Any = None
        self._replace = None
        self.load()

    def bind_writer(self, replace, *, reload=False):
        self._replace = replace
        if reload:
            self._data = None
            self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                # 兼容文本编辑器给手工修改的存档加上的 UTF-8 BOM。
                self._data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            except Exception as exc:  # noqa: BLE001 - 损坏：先留底再按空处理
                self._data = None
                self._quarantine(f"JSON 解析失败：{exc!r}")

    def _quarantine(self, reason: str) -> None:
        """把坏文件改名为 ``<原名>.bak-<时间戳>`` 并 WARNING，再由调用方按空处理。

        旧实现静默按空处理 ⇒ 下一次 save 直接覆盖原文件，全部订阅/群设置无声丢光、
        也没有任何可追溯的备份。
        """
        try:
            bak = self.path.with_name(f"{self.path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
            n = 1
            while bak.exists():  # 同秒多次损坏不互相覆盖
                bak = self.path.with_name(
                    f"{self.path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}-{n}"
                )
                n += 1
            self.path.rename(bak)
            logger.warning(
                "存储文件 %s 损坏（%s）→ 已备份为 %s，按空数据继续",
                self.path,
                reason,
                bak,
            )
        except OSError as exc:
            logger.warning(
                "存储文件 %s 损坏（%s），且备份失败：%s；按空数据继续",
                self.path,
                reason,
                exc,
            )

    async def save(self) -> None:
        async with self._lock:
            # 仅在事件循环内复制：后台序列化期间，调用方仍可修改内存中的嵌套记录。
            snapshot = copy.deepcopy(self._data)
            await self._write_locked(snapshot)

    async def _write_locked(self, snapshot, *, publish=False, report_write_failure=False) -> None:
        """持锁写入独立快照；需要时在原子替换成功后同时发布内存版本。"""

        async def write():
            await asyncio.to_thread(self._write_atomic, snapshot)
            if publish:
                self._data = snapshot

        await finish_write(write(), report_write_failure=report_write_failure)

    def _write_atomic(self, snapshot: Any) -> None:
        write_json_atomic(self.path, snapshot, indent=1, replace=self._replace)


def _legacy_group_parts(event):
    """只使用已知适配器的成员、群组合格式。"""
    try:
        sep = {"aiocqhttp": "_", "slack": "_", "matrix": "_", "lark": "%"}.get(
            event.get_platform_name()
        )
        group = event.get_group_id()
        if sep and group:
            return f"{event.get_platform_id()}:GroupMessage:", sep, str(group)
    except Exception:
        pass
    return None


def legacy_group_scope(event):
    """只接受能由当前事件独立重建，且同时绑定成员与群的旧键。"""
    parts = _legacy_group_parts(event)
    if parts:
        prefix, sep, group = parts
        try:
            user = event.get_sender_id()
        except Exception:
            return None
        if user and event.unified_msg_origin == f"{prefix}{user}{sep}{group}":
            return event.unified_msg_origin
    return None


def group_scope(event, groups=None):
    """隔离群以实例和原始群号共享策略，普通会话及话题沿用原标识。"""
    origin = event.unified_msg_origin
    group = getattr(event, "get_group_id", None)
    instance = getattr(event, "get_platform_id", None)
    if not callable(group) or not callable(instance):
        return origin
    group_id = group()
    if not group_id:
        return origin
    prefix = f"{instance()}:GroupMessage:"
    raw_session = getattr(getattr(event, "message_obj", None), "session_id", None)
    if not raw_session or not origin.startswith(prefix) or origin == f"{prefix}{raw_session}":
        return origin
    shared = f"{prefix}{group_id}"
    if isinstance(groups, GroupStore) and shared not in groups.all() and origin in groups.all():
        if origin == legacy_group_scope(event):
            return origin
    return shared


class GroupStore(JsonStore):
    """每个会话（群/私聊，键为 unified_msg_origin）的设置。"""

    # lang=None 表示本会话没单独设置语言，跟随全局默认（运行时读配置，改默认不用重载）。
    DEFAULTS = {"platform": "pc", "push": False, "quiet": False, "lang": None}

    # 用户可见的开关名 -> 存储键。
    # ⚠️ 早期版本把「推送」这个**中文显示名**直接当键写进了存档，
    #    而读取端用的是 `push` —— 于是「.开启 推送」永远读不回来，
    #    「蹲」一直提示"本群推送功能未开启"。
    SWITCH_KEYS = {"推送": "push", "聊天": "quiet"}

    def __init__(self, path: Path, default_platform: str = "pc"):
        super().__init__(path)
        self._default_platform = default_platform

    def load(self) -> None:
        super().load()
        if not isinstance(self._data, dict):
            if self._data is not None:
                self._quarantine(f"顶层应为对象，实为 {type(self._data).__name__}")
            self._data = {}

    def get(self, umo: str) -> dict:
        rec = dict(self.DEFAULTS)
        rec["platform"] = self._default_platform
        # 归一化历史脏键（「推送」-> push），否则老存档开了也读不到
        stored = self._data.get(umo)
        for k, v in (stored if isinstance(stored, dict) else {}).items():
            key = self.SWITCH_KEYS.get(k, k)
            if k in self.SWITCH_KEYS and key in stored:
                continue  # 规范键优先，与历史 JSON 的键顺序无关；只读不改用户存档。
            rec[key] = v
        return rec

    def platform(self, umo: str) -> str:
        return self.get(umo)["platform"]

    async def set_platform(self, umo: str, platform: str) -> None:
        await self.edit_option(umo, "platform", lambda old: platform)

    def lang(self, umo: str) -> Optional[str]:
        """本会话显式设置的显示语言；没设置或存档值非法返回 None（跟随全局默认）。"""
        value = self.get(umo).get("lang")
        return i18n.normalize_lang(value)

    async def set_lang(self, umo: str, lang: Optional[str]) -> None:
        """设置本会话语言；传 None 清除设置，恢复跟随全局默认。"""
        await self.edit_option(umo, "lang", lambda old: lang)

    async def _update_record(self, umo: str, edit: Callable[[dict], Any]) -> Any:
        """持锁准备并写入快照，原子替换成功后发布。"""
        async with self._lock:
            previous = self._data.get(umo)
            rec = copy.deepcopy(previous) if isinstance(previous, dict) else {}
            result = edit(rec)
            if rec == previous:
                return result
            snapshot = copy.deepcopy({**self._data, umo: rec})
            await self._write_locked(snapshot, publish=True, report_write_failure=True)
            return result

    async def edit_option(self, umo: str, key: str, edit: Callable[[Any], Any]) -> Any:
        def change(rec):
            new = edit(rec.get(key))
            if new is None:
                rec.pop(key, None)
            else:
                rec[key] = new
            return new

        return await self._update_record(umo, change)

    def disabled_commands(self, umo: str) -> set[str]:
        value = self.get(umo).get("disabled")
        return (
            {command for command in value if isinstance(command, str)}
            if isinstance(value, list)
            else set()
        )

    def command_aliases(self, umo: str) -> dict[str, str]:
        value = self.get(umo).get("aliases")
        return (
            {key: target for key, target in value.items() if isinstance(target, str)}
            if isinstance(value, dict)
            else {}
        )

    async def set_switch(self, umo: str, key: str, value: bool) -> None:
        """写开关。key 必须是存储键（push/quiet），传入显示名会自动归一化。"""
        key = self.SWITCH_KEYS.get(key, key)

        def change(rec):
            rec[key] = value
            for legacy, canonical in self.SWITCH_KEYS.items():
                if canonical == key:
                    rec.pop(legacy, None)
            if key == "push" and value:
                # 手动重新开启推送，同时解除发送失败的暂停记录。
                rec.pop("push_pause", None)

        await self._update_record(umo, change)

    # ---- 「连续失败暂停」记录（2026-10-17）-----------------------------------
    # 会话连续 FAIL_PURGE_THRESHOLD 轮发送失败后不再清理订阅，而是写一条暂停记录；
    # 记录形如 {"since": ts, "next_try": ts, "reason": code, "fails": int}。
    # 与 push/quiet 同存一个 umo 记录里：`get()` 会把它一并带出来（调用方只读已知键，不受影响）。
    async def set_pause(self, umo: str, info: Optional[dict]) -> None:
        """写入 / 解除暂停记录（info=None 表示解除并 pop 掉该键）。"""
        updated = dict(info) if info is not None else None
        if updated is not None and "reason" in updated:
            updated["reason"] = push_pause_reason(updated["reason"])
        await self.edit_option(umo, "push_pause", lambda old: updated)

    def pause_of(self, umo: str) -> Optional[dict]:
        """读该会话的暂停记录；没有 / 类型不对 ⇒ None。"""
        rec = self._data.get(umo)
        p = rec.get("push_pause") if isinstance(rec, dict) else None
        return dict(p) if isinstance(p, dict) else None

    def all(self) -> dict:
        return self._data


_STAT_OUTCOMES = ("success", "error", "api_error", "no_reply")
_LEGACY_STAT_BUCKETS = 18
_STAT_LATENCY_MS = (
    1,
    5,
    10,
    20,
    35,
    50,
    75,
    100,
    150,
    250,
    350,
    500,
    750,
    1000,
    1500,
    2000,
    3000,
    5000,
    10000,
    30000,
    60000,
    120000,
    300000,
    600000,
)


class CommandStats(JsonStore):
    """UTC 日桶，保存指令键、结果计数、处理器耗时直方图与累计耗时。"""

    def __init__(self, path: Path, commands: Iterable[str]):
        super().__init__(path)
        self._commands = frozenset(commands)
        if not isinstance(self._data, dict):
            if self._data is not None:
                self._quarantine("指令统计顶层不是对象")
            self._data = {}
        clean = {}
        for day, rows in self._data.items():
            try:
                if datetime.strptime(day, "%Y-%m-%d").date().isoformat() != day:
                    continue
            except (TypeError, ValueError):
                continue
            if not isinstance(rows, dict):
                continue
            entries = {}
            for command, row in rows.items():
                if command not in self._commands or not isinstance(row, dict):
                    continue
                counts, hist = row.get("counts"), row.get("hist")
                if (
                    isinstance(counts, list)
                    and len(counts) == len(_STAT_OUTCOMES)
                    and isinstance(hist, list)
                    and len(hist) in (_LEGACY_STAT_BUCKETS, len(_STAT_LATENCY_MS))
                    and all(type(n) is int and n >= 0 for n in counts + hist)
                    and sum(counts) == sum(hist)
                ):
                    total_ms = row.get("total_ms")
                    if type(total_ms) not in (int, float) or not 0 <= total_ms < math.inf:
                        total_ms = None if sum(counts) else 0.0
                    # 旧日桶只用了前 18 档。保留原计数，补空的高耗时档。
                    entries[command] = {
                        "counts": counts,
                        "hist": hist + [0] * (len(_STAT_LATENCY_MS) - len(hist)),
                        "total_ms": total_ms,
                    }
            if entries:
                clean[day] = entries
        self._revision = int(clean != self._data)
        self._saved_revision = 0
        self._last_flush = time.monotonic()
        self._data = clean
        self._prune(time.time())

    @staticmethod
    def _day(now: float, offset: int = 0) -> str:
        return (
            datetime.fromtimestamp(now, timezone.utc).date() - timedelta(days=offset)
        ).isoformat()

    def _prune(self, now: float) -> None:
        limit = self._day(now, 29)
        for day in list(self._data):
            if day < limit:
                del self._data[day]
                self._revision += 1

    def record(self, command: str, outcome: str, elapsed_ms: float) -> None:
        if command not in self._commands or outcome not in _STAT_OUTCOMES:
            return
        now = time.time()
        day = self._day(now)
        if day not in self._data:
            self._prune(now)
        rows = self._data.setdefault(day, {})
        row = rows.get(command)
        if row is None:
            row = rows[command] = {
                "counts": [0] * len(_STAT_OUTCOMES),
                "hist": [0] * len(_STAT_LATENCY_MS),
                "total_ms": 0.0,
            }
        row["counts"][_STAT_OUTCOMES.index(outcome)] += 1
        bucket = min(bisect_left(_STAT_LATENCY_MS, elapsed_ms), len(_STAT_LATENCY_MS) - 1)
        row["hist"][bucket] += 1
        if row["total_ms"] is not None:
            row["total_ms"] += elapsed_ms
        self._revision += 1

    async def flush(self, *, force: bool = False) -> None:
        self._prune(time.time())
        now = time.monotonic()
        if self._revision == self._saved_revision or (not force and now - self._last_flush < 3600):
            return
        revision = self._revision
        try:
            await self.save()
        except OSError:
            self._last_flush = -math.inf
            logger.warning("指令统计落盘失败")
        else:
            self._last_flush = time.monotonic()
            self._saved_revision = revision

    @staticmethod
    def _percentile(hist: list[int], fraction: float) -> float:
        size = sum(hist)
        if not size:
            return 0.0
        # 把每个样本放在其秩区间中央，单样本桶取中点，再按桶宽线性插值。
        rank = 0.5 + (size - 1) * fraction
        lower = 0
        for upper, count in zip(_STAT_LATENCY_MS, hist):
            if rank <= count:
                return lower + (upper - lower) * rank / count
            rank -= count
            lower = upper
        return float(lower)

    def summary(self, days: int, now: Optional[float] = None) -> list[dict]:
        now = time.time() if now is None else now
        first, last = self._day(now, min(max(days, 1), 30) - 1), self._day(now)
        totals: dict = {}
        for day, rows in self._data.items():
            if first <= day <= last:
                for command, row in rows.items():
                    total_ms = row["total_ms"]
                    if command not in totals:
                        totals[command] = (row["counts"], row["hist"], total_ms)
                    else:
                        counts, hist, previous_ms = totals[command]
                        totals[command] = (
                            [a + b for a, b in zip(counts, row["counts"])],
                            [a + b for a, b in zip(hist, row["hist"])],
                            previous_ms + total_ms
                            if previous_ms is not None and total_ms is not None
                            else None,
                        )
        return sorted(
            (
                {
                    "command": command,
                    "count": sum(counts),
                    **dict(zip(_STAT_OUTCOMES, counts)),
                    "avg_ms": total_ms / sum(counts) if total_ms is not None else None,
                    "p50_ms": self._percentile(hist, 0.50),
                    "p95_ms": self._percentile(hist, 0.95),
                }
                for command, (counts, hist, total_ms) in totals.items()
                if sum(counts)
            ),
            key=lambda row: (-row["count"], row["command"]),
        )


@dataclass
class Subscription:
    """一条“蹲”订阅。"""

    umo: str  # 会话标识（推送目标）
    platform: str  # 订阅平台（推送按平台差量比对）
    event: str  # 蹲类型：裂隙/夜灵/奸商/突击/执刑官/仲裁/...
    rule: str = ""  # 筛选规则原文（裂隙筛选等）
    windows: dict = field(default_factory=dict)  # TimeWindow 序列化
    until: float = -1.0  # 过期时间戳；-1 永久
    once: bool = True  # 未写时长 -> 命中一次后取消
    hits_left: Optional[int] = None  # None=不限次数
    created_by: str = ""
    created_at: float = field(default_factory=time.time)
    sid: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    notified: dict = field(default_factory=dict)  # 去重：事件key -> ts
    # v1.3.1：订阅创建时固化显示语言与区服。旧存档没有这两个字段，一律按 v1.3.0 的
    # 「国际服 + 中文」解释 —— 这里写死常量，不读当前配置，避免改默认值后旧订阅换语言。
    lang: str = "zh"
    region: str = "intl"
    rule_spec: dict | None = None
    group_key: str = ""
    quota_scope: str = ""  # 仅沿用旧成员级推送设置时，另记可核对的共享群键

    @property
    def scope(self) -> str:
        return self.group_key or self.umo

    @property
    def event_id(self):
        from .push import event_code

        return event_code(self.event)

    def to_dict(self) -> dict:
        result = asdict(self)
        if not self.quota_scope:
            result.pop("quota_scope")
        if not self.group_key:
            result.pop("group_key")
        if self.rule_spec is None:
            result.pop("rule_spec")
        else:
            result["event_id"] = self.event_id
        if (preference := getattr(self, "_saved_lang", None)) and self.lang == "zh":
            result["lang"] = preference
        return result

    def stored_lang(self) -> str:
        return getattr(self, "_saved_lang", None) or self.lang

    def preferred_lang(self) -> str:
        return i18n.coerce_lang(self.stored_lang())

    @classmethod
    def from_dict(cls, d: dict) -> "Subscription":
        flds = {f for f in cls.__dataclass_fields__}  # noqa: C416
        sub = cls(**{k: copy.deepcopy(v) for k, v in d.items() if k in flds})
        # dataclass 不校验类型；在进入推送循环前隔离会导致比较、集合或窗口运算崩溃的记录。
        # 仅归一化旧可选字段的空值；不修改调用方原始存档对象。
        for name in ("umo", "platform", "event", "sid"):
            if not isinstance(getattr(sub, name), str) or not getattr(sub, name):
                raise ValueError(f"{name} 应为非空字符串")
        requested = i18n.normalize_lang(sub.lang)
        if not requested:
            sub._saved_lang = i18n.saved_lang(sub.lang)
        sub.lang = requested or i18n.DEFAULT_LANG
        if sub.region != "intl":
            sub.region = "intl"
        for name in ("rule", "created_by", "group_key", "quota_scope"):
            if getattr(sub, name) is None:
                setattr(sub, name, "")
            if not isinstance(getattr(sub, name), str):
                raise ValueError(f"{name} 应为字符串")

        def number(value):
            return type(value) in (int, float) and math.isfinite(value)

        if not number(sub.until) or not number(sub.created_at):
            raise ValueError("until / created_at 应为有限数值")
        if not isinstance(sub.once, bool):
            raise ValueError("once 应为布尔值")
        if sub.hits_left is not None and type(sub.hits_left) is not int:
            raise ValueError("hits_left 应为整数或空值")
        if sub.windows is None:
            sub.windows = {}
        if not isinstance(sub.windows, dict):
            raise ValueError("windows 应为对象")
        for name in ("start", "end", "at_hour"):
            value = sub.windows.get(name)
            if value is not None and (
                type(value) is not int or not 0 <= value <= (24 if name == "end" else 23)
            ):
                raise ValueError("windows 小时字段不合法")
        days = sub.windows.get("days")
        if days is not None and (
            not isinstance(days, list)
            or any(type(day) is not int or not 1 <= day <= 7 for day in days)
        ):
            raise ValueError("windows days 应为星期列表")
        if not isinstance(sub.notified, dict) or any(
            not isinstance(key, str) or not number(value) for key, value in sub.notified.items()
        ):
            raise ValueError("notified 应为事件到有限时间数值的对象")
        return sub

    def time_window(self) -> TimeWindow:
        w = self.windows or {}
        days = w.get("days")
        if w.get("start") == 0 and w.get("end") == 0 and not days and w.get("at_hour") is None:
            # 旧版把「0到24」解析成 0/0（取模丢了 24），实际只放行 0 点一个小时；
            # 存档里的这种窗口一律按用户当初的本意（全天）处理。
            return TimeWindow()
        return TimeWindow(
            start=w.get("start"),
            end=w.get("end"),
            days=set(days) if days else None,
            at_hour=w.get("at_hour"),
        )

    def expired(self, now: Optional[float] = None) -> bool:
        if self.until < 0:
            return False
        return (now or time.time()) >= self.until

    def consume(self) -> bool:
        """命中一次；返回是否仍需保留。"""
        if self.hits_left is not None:
            self.hits_left -= 1
            return self.hits_left > 0
        return not self.once


def _subscription_condition(sub):
    from .push import decoded_rule

    spec = decoded_rule(sub)
    if spec is None:
        rule = " ".join(sub.rule.casefold().split())
    elif sub.event_id == "fissures":
        # 每个分支内部各字段同时满足，只忽略 OR 的顺序和重复项。
        branches = []
        for group in spec["branches"]:
            branch = {}
            for key, value in group.items():
                if isinstance(value, list):
                    value = sorted(set(value))
                elif key == "substr":
                    value = value.casefold()
                branch[key] = value
            branches.append(json.dumps(branch, sort_keys=True))
        rule = frozenset(branches)
    else:
        rule = {k: frozenset(v) for k, v in spec.items() if k != "version"}
    return sub.platform, sub.region, sub.event_id, rule, sub.time_window()


@dataclass(frozen=True)
class SubscriptionUpsert:
    status: str
    sid: str = ""
    hits_left: int | None = None
    blocked_by: str | None = None


class SubscriptionStore(JsonStore):
    BAD_WARNING_LIMIT = 128

    def load(self):
        self._bad_warned: set[str] = set()
        super().load()
        if not isinstance(self._data, list):
            if self._data is not None:
                self._quarantine(f"顶层应为数组，实为 {type(self._data).__name__}")
            self._data = []

    def _load_one(self, d) -> Optional[Subscription]:
        """坏条目（缺必填字段/类型不对）返回 None 并 WARNING 一次，不拖垮整个推送。"""
        try:
            if not isinstance(d, dict):
                raise TypeError(f"条目不是对象：{type(d).__name__}")
            return Subscription.from_dict(d)
        except Exception as exc:  # noqa: BLE001
            if len(self._bad_warned) >= self.BAD_WARNING_LIMIT:
                return None
            tag = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str)[:200]
            if tag not in self._bad_warned:
                self._bad_warned.add(tag)
                # 日志只列字段名，避免暴露会话号等内容，去重仍按完整内容。
                keys = sorted(d) if isinstance(d, dict) else [type(d).__name__]
                logger.warning(
                    "订阅存档含坏条目，已跳过（%s）：字段 %s",
                    exc,
                    ",".join(map(str, keys)),
                )
                if len(self._bad_warned) == self.BAD_WARNING_LIMIT:
                    logger.warning(
                        "坏订阅告警已达 %d 条，重读存档后继续报告",
                        self.BAD_WARNING_LIMIT,
                    )
            return None

    def all(self) -> list[Subscription]:
        return [s for s in (self._load_one(d) for d in self._data) if s is not None]

    def for_umo(self, umo: str) -> list[Subscription]:
        return [s for s in self.all() if s.scope == umo]

    def has(self, sid: str, *, unnotified: str | None = None) -> bool:
        """检查 SID 是否仍在存档，派发前可同时复查指定事件的去重键。"""
        for row in self._data:
            if isinstance(row, dict) and row.get("sid") == sid:
                notified = row.get("notified", {})
                if unnotified is None or isinstance(notified, dict) and unnotified not in notified:
                    return True
        return False

    async def add(self, sub: Subscription) -> None:
        await self.add_with_limit(sub, limit=None)

    async def add_with_limit(self, sub: Subscription, limit: int | None) -> bool:
        """在同一笔写入内检查会话配额，满额时返回 False。"""
        async with self._lock:
            if limit is not None and len(self.for_umo(sub.scope)) >= limit:
                return False
            await self._write_locked([*self._data, sub.to_dict()], publish=True)
            return True

    OWNER_LIMIT = 5
    SCOPE_LIMIT = 60

    async def upsert_chat(
        self, sub: Subscription, *, event=None, restriction: Callable[[], str | None] | None = None
    ) -> SubscriptionUpsert:
        """聊天创建和等价更新与推送消费共用一把锁，磁盘替换成功后发布。"""
        if not isinstance(sub.created_by, str) or not sub.created_by.strip():
            return SubscriptionUpsert("missing_owner")
        scope = sub.quota_scope or sub.scope
        legacy_parts = _legacy_group_parts(event) if event is not None else None
        if legacy_parts:
            prefix, sep, group = legacy_parts
            if scope != prefix + group:
                legacy_parts = None
        async with self._lock:
            # 等锁期间管理员可能停用了推送，创建和等价续订都要重新核对。
            if restriction is not None and (block := restriction()):
                return SubscriptionUpsert("blocked", blocked_by=block)
            condition = _subscription_condition(sub)
            scope_count = owner_count = 0
            for index, row in enumerate(self._data):
                current = self._load_one(row)
                if current is None:
                    continue
                current_scope = current.quota_scope or current.scope
                if current_scope != scope:
                    if not legacy_parts or current.quota_scope or current.group_key:
                        continue
                    # 旧成员级 UMO 需能由同一实例、群及已知成员完整重建。
                    # 空 owner 最多按当前事件的原投递键计入群总数。
                    if current.created_by:
                        legacy_origin = f"{prefix}{current.created_by}{sep}{group}"
                    else:
                        legacy_origin = legacy_group_scope(event)
                    if current.umo != legacy_origin:
                        continue
                    if current.created_by == sub.created_by and legacy_origin != sub.umo:
                        # 相似的原生会话键不能成为跨会话更新的依据。
                        scope_count += 1
                        owner_count += 1
                        continue
                scope_count += 1
                if current.created_by != sub.created_by:
                    continue
                owner_count += 1
                if _subscription_condition(current) != condition:
                    continue
                hits = sub.hits_left
                if current.hits_left is not None and hits is not None:
                    hits = min(current.hits_left, hits)
                updated = replace(
                    sub,
                    sid=current.sid,
                    created_at=current.created_at,
                    umo=current.umo,
                    group_key=sub.scope if sub.scope != current.umo else "",
                    notified=current.notified,
                    hits_left=hits,
                )
                rows = self._data.copy()
                rows[index] = updated.to_dict()
                await self._write_locked(rows, publish=True)
                return SubscriptionUpsert("updated", updated.sid, hits)
            if owner_count >= self.OWNER_LIMIT:
                return SubscriptionUpsert("owner_limit")
            if scope_count >= self.SCOPE_LIMIT:
                return SubscriptionUpsert("scope_limit")
            await self._write_locked([*self._data, sub.to_dict()], publish=True)
            return SubscriptionUpsert("created", sub.sid, sub.hits_left)

    async def _replace_rows(self, rows: list, retain_on_failure: bool) -> None:
        if retain_on_failure:
            # 玩家已收到推送，消费立即生效；守护在下一轮补写。
            self._data = rows
        await self._write_locked(rows, publish=True)

    async def consume_batch(
        self,
        delivered: list[Subscription],
        key: str,
        now: float,
        *,
        retain_on_failure=False,
        persist_unchanged=False,
    ) -> set[str]:
        """按当前存档消费一次送达。保留并发修改，跳过已取消或已消费的 SID。"""
        by_sid = {s.sid: s for s in delivered}
        dead = set(by_sid)
        async with self._lock:
            rows = []
            changed = False
            for row in self._data:
                sid = row.get("sid") if isinstance(row, dict) else None
                current = self._load_one(row) if isinstance(sid, str) and sid in by_sid else None
                if current is None:
                    rows.append(row)
                    continue
                if key in current.notified:
                    rows.append(row)
                    dead.discard(sid)
                else:
                    current.notified[key] = now
                    if len(current.notified) > 200:
                        for old in sorted(current.notified, key=current.notified.get)[:100]:
                            del current.notified[old]
                    if current.consume():
                        rows.append(current.to_dict())
                        dead.discard(sid)
                    changed = True
                # 同一轮的后续派发仍持有送达前的订阅对象。
                by_sid[sid].notified = current.notified
                by_sid[sid].hits_left = current.hits_left
            # 上次写盘失败时消费可能只在内存中生效。重放回执仍须把这份状态写实。
            if changed or persist_unchanged:
                await self._replace_rows(rows, retain_on_failure)
        return dead

    async def remove_one(
        self, sid: str, *, scopes: set[str], actor: str = "", admin: bool = False
    ) -> bool:
        """按回执编号精确移除单条订阅：当前会话内唯一且权限匹配才删，写盘后生效。"""
        if not sid or not scopes or (not admin and not actor):
            return False
        async with self._lock:
            match = None
            for index, row in enumerate(self._data):
                if not isinstance(row, dict) or row.get("sid") != sid:
                    continue
                sub = self._load_one(row)
                if sub is None or sub.scope not in scopes:
                    continue
                if match is not None or (not admin and sub.created_by != actor):
                    return False
                match = index
            if match is None:
                return False
            keep = self._data.copy()
            keep.pop(match)
            await self._write_locked(keep, publish=True)
            return True

    async def remove(self, predicate, *, retain_on_failure=False) -> int:
        async with self._lock:
            keep = []
            for row in self._data:
                sub = self._load_one(row)
                if sub is None or not predicate(sub):
                    keep.append(row)
            removed = len(self._data) - len(keep)
            if removed:
                await self._replace_rows(keep, retain_on_failure)
            return removed

    async def update(self, sub: Subscription, *, retain_on_failure=False) -> None:
        """按 sid 原位回写一条订阅。"""
        async with self._lock:
            for i, row in enumerate(self._data):
                if isinstance(row, dict) and row.get("sid") == sub.sid:
                    rows = self._data.copy()
                    rows[i] = sub.to_dict()
                    await self._replace_rows(rows, retain_on_failure)
                    break

    async def sync(self, subs: list[Subscription]) -> None:
        async with self._lock:
            await self._write_locked([s.to_dict() for s in subs], publish=True)

    def expired_list(self, now: Optional[float] = None) -> list[Subscription]:
        """已过期（尚未 gc）的订阅，供到期提醒用。"""
        now = now or time.time()
        return [s for s in self.all() if s.expired(now)]

    def gc(self, now: Optional[float] = None) -> bool:
        """清理过期订阅，返回是否有变化。"""
        now = now or time.time()
        before = len(self._data)
        keep = []
        for d in self._data:
            sub = self._load_one(d)
            if sub is not None and sub.expired(now):
                continue
            keep.append(d)
        self._data = keep
        return len(self._data) != before
