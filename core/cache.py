# -*- coding: utf-8 -*-
"""异步安全的 TTL + LRU 内存缓存。

所有频繁请求的第三方接口（世界状态 / WM 市场 / 物品搜索）都经由本缓存，
以降低对他人服务器的压力，并让重复查询的响应稳定在毫秒级。
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import weakref
from collections import OrderedDict
from typing import Any, Callable, Coroutine, Optional

from .logging_compat import logger


class TTLCache:
    """带过期时间的 LRU 缓存，读多写少场景下用一把 asyncio 锁保证协程安全。"""

    def __init__(self, maxsize: int = 512):
        self._maxsize = maxsize
        self._store: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()
        self._lock = asyncio.Lock()
        # 同 key 并发回源时做单飞（singleflight），避免缓存击穿
        self._inflight: dict[str, asyncio.Future[Any]] = {}
        self._hits = 0
        self._misses = 0

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            return self._get_locked(key)

    def _get_locked(self, key: str) -> Optional[Any]:
        item = self._store.get(key)
        if item is None:
            self._misses += 1
            return None
        exp, value = item
        if exp <= time.monotonic():
            self._store.pop(key, None)
            self._misses += 1
            return None
        self._store.move_to_end(key)
        self._hits += 1
        return value

    async def set(self, key: str, value: Any, ttl: float) -> None:
        async with self._lock:
            self._set_locked(key, value, ttl)

    def _set_locked(self, key: str, value: Any, ttl: float) -> None:
        self._store[key] = (time.monotonic() + max(0.0, ttl), value)
        self._store.move_to_end(key)
        while len(self._store) > self._maxsize:
            self._store.popitem(last=False)

    def drop_prefix(self, prefix: str) -> int:
        """丢掉某个前缀下的全部条目（同步：只在事件循环线程里调，dict 操作本身原子）。返回丢掉的条数。"""
        keys = [k for k in self._store if str(k).startswith(prefix)]
        for k in keys:
            self._store.pop(k, None)
        # 已开始的调用仍可完成，但新调用不能加入旧请求，旧结果也不能重新填充缓存。
        for k in [k for k in self._inflight if str(k).startswith(prefix)]:
            self._inflight.pop(k, None)
        return len(keys)

    async def get_or_fetch(
        self,
        key: str,
        ttl: float | Callable[[Any], float],
        fetch: Callable[[], Coroutine[Any, Any, Any]],
        *,
        cache_if: Callable[[Any], bool] | None = None,
    ) -> Any:
        # 命中查询与单飞登记共用一把锁。
        async with self._lock:
            value = self._get_locked(key)
            if value is not None:
                return value
            fut = self._inflight.get(key)
            if fut is None:
                fut = asyncio.get_running_loop().create_future()
                self._inflight[key] = fut
                creator = True
            else:
                creator = False
        if not creator:
            return await asyncio.shield(fut)
        try:
            value = await fetch()
            async with self._lock:
                if self._inflight.get(key) is fut and (cache_if is None or cache_if(value)):
                    self._set_locked(key, value, ttl(value) if callable(ttl) else ttl)
            if not fut.done():
                fut.set_result(value)
            return value
        except BaseException as exc:  # noqa: BLE001 - 需要唤醒所有等待者
            if not fut.done():
                # 首个调用方的取消只属于它自己。共享等待者可以重试同一键。
                fut.set_exception(
                    RuntimeError("共享回源已取消，可重试")
                    if isinstance(exc, asyncio.CancelledError)
                    else exc
                )
                # 立即消费一次异常：没有等待者时（单调用者失败场景必然如此），
                # asyncio 会在 GC 时打印 "Future exception was never retrieved"
                # 带完整 Traceback 的警告，上游一抖就刷屏（BUG-1，2026-09-18 验收）。
                # 调用 exception() 即标记已检索；等待者经 shield 拿异常不受影响。
                fut.exception()
            raise
        finally:
            async with self._lock:
                if self._inflight.get(key) is fut:
                    self._inflight.pop(key, None)

    def stats(self) -> dict:
        total = self._hits + self._misses
        return {
            "size": len(self._store),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(self._hits / total, 3) if total else 0.0,
        }


# 每个实例独立持有一代标识。旧代延迟结束时，仍须与新实例登记互斥。
_lifecycle_lock = threading.Lock()
_instances = weakref.WeakValueDictionary()


def register_instance(host):
    token = object()
    with _lifecycle_lock:
        _instances[token] = host
    return token


def _trim_heap():
    if not sys.platform.startswith("linux"):
        return None
    try:
        import ctypes

        trim = getattr(ctypes.CDLL(None), "malloc_trim", None)
        if trim is not None:
            trim.argtypes = [ctypes.c_size_t]
            trim.restype = ctypes.c_int
            return trim(0)
    except Exception as exc:
        logger.debug("[sdjk] malloc_trim 跳过 %s", type(exc).__name__)
    return None


def _clear_shared():
    # 只访问本插件已加载模块。装饰器持有的源表和派生索引一起失效。
    prefix = __package__ + "."
    for name, module in tuple(sys.modules.items()):
        if not name.startswith(prefix) or module is None:
            continue
        try:
            reset = getattr(module, "_release_cached_data", None)
            if reset:
                reset()
            for fn in tuple(vars(module).values()):
                if (
                    callable(fn)
                    and getattr(fn, "__module__", None) == name
                    and hasattr(fn, "cache_clear")
                ):
                    fn.cache_clear()
        except Exception as exc:
            logger.warning("[sdjk] 缓存释放失败 %s %s", name, type(exc).__name__)


def release_instance(host, token):
    import gc

    with _lifecycle_lock:
        if _instances.get(token) is not host:
            return
        del _instances[token]
        if _instances:
            return
        started = time.monotonic()
        _clear_shared()
    collected = gc.collect()
    trimmed = _trim_heap()
    logger.debug(
        "[sdjk] 卸载回收 %d，trim=%s，耗时 %.1f ms",
        collected,
        trimmed,
        (time.monotonic() - started) * 1000,
    )
