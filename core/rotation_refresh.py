"""查询轮换时的共享读取策略。仅处理数据和并发，与消息平台、渲染和推送无关。"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from .logging_compat import logger

if TYPE_CHECKING:
    from .api_client import WarframeClient

# 普通查询不等完整的多镜像超时。单个等待者离开后，其他等待者可复用同次取数。
FIRST_WAIT = 5.0
EXPLICIT_WAIT = 12.0
FETCH_LIMIT = 40.0
RETRY_DELAY = 30.0
BUTTON_DELAY = 15.0
RECHECK_INTERVAL = 6 * 3600.0
FILES = {
    "acrichis": "acrithis_week.json",
    "natahgasa": "natahgasa_week.json",
    "valence": "valence.json",
}
ROUTES = {"tenet": "valence", "coda": "valence", "acrichis": "acrichis", "natahgasa": "natahgasa"}


class RotationRefresh:
    """同一插件内按资源和数据源代次合并请求。按需读取只使用已配置的轻量数据源。"""

    def __init__(self, client: WarframeClient):
        self.client = client
        self.jobs: dict[tuple[int, str], asyncio.Task[str]] = {}
        self._retry: dict[str, float] = {}
        self._button: dict[str, float] = {}
        self._checked: dict[str, float] = {}
        self._generation = client._community_generation

    def _sync_generation(self):
        if self._generation != self.client._community_generation:
            self._generation = self.client._community_generation
            self._retry.clear()
            self._button.clear()
            self._checked.clear()

    def due(self, key: str) -> bool:
        """旧缓存没有本进程的检查时间。首次读取后按间隔复核，遇到换周直接查。"""
        self._sync_generation()
        now = time.monotonic()
        return now >= self._checked.setdefault(key, now) + RECHECK_INTERVAL

    def checked(self, key: str) -> None:
        self._sync_generation()
        self._checked[key] = time.monotonic()
        self._retry.pop(key, None)

    async def request(self, route: str, *, explicit: bool = False) -> str:
        key = ROUTES[route]
        self.client._ensure_open()
        self._sync_generation()
        current = not self.client.rotation_expired(key)
        check = current and key == "natahgasa" and self.due(key)
        if current and not (explicit or check):
            return "local"
        identity = (self._generation, key)
        task = self.jobs.get(identity)
        if task is None or task.done():
            now = time.monotonic()
            if explicit:
                if now < self._button.get(key, 0):
                    return "cooldown"
                self._button[key] = now + BUTTON_DELAY
            elif now < self._retry.get(key, 0):
                return "cooldown"
            task = asyncio.create_task(self._fetch(identity, force=explicit or check))
            self.jobs[identity] = task
            task.add_done_callback(lambda done: self._finished(identity, done))
        try:
            outcome = await asyncio.wait_for(
                asyncio.shield(task), EXPLICIT_WAIT if explicit else FIRST_WAIT
            )
            return outcome if identity[0] == self.client._community_generation else "failed"
        except asyncio.TimeoutError:
            return "pending"

    def _finished(self, identity, done):
        if self.jobs.get(identity) is done:
            del self.jobs[identity]
        if not done.cancelled():
            done.exception()

    async def _fetch(self, identity: tuple[int, str], *, force: bool) -> str:
        generation, key = identity
        client = self.client
        if generation != client._community_generation:
            return "failed"
        try:
            method = (
                client.refresh_valence
                if key == "valence"
                else client.refresh_acrichis_week
                if key == "acrichis"
                else client.refresh_natahgasa_week
            )
            result = await asyncio.wait_for(method(community_only=True, force=force), FETCH_LIMIT)
            if generation != client._community_generation:
                return "failed"
            if (
                result == "fresh" or str(result).startswith("refreshed")
            ) and not client.rotation_expired(key):
                self.checked(key)
                return "fresh" if result == "fresh" else "updated"
        except Exception as exc:  # 单源故障不影响查看其余数据，日志不包含自定义地址。
            logger.info("按需检查轮换 %s 未成功（%s）", key, type(exc).__name__)
            result = "failed"
        if generation == client._community_generation:
            self._retry[key] = time.monotonic() + RETRY_DELAY
        return "stale" if str(result).startswith("not-updated") else "failed"
