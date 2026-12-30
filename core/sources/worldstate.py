"""DE 世界状态整包、共享解析任务、社区回退和时效。"""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any

from .. import de_worldstate, i18n, source_status
from ..logging_compat import logger

from .bounties import bounty_expiry
from .endpoints import (
    DEFAULT_DE_WORLDSTATE,
    TTL_DE_RAW,
    TTL_WORLDSTATE_FAST,
    _WORLDSTATE_BUNDLE_SECTIONS,
    parse_de_worldstate_urls,
)
from .errors import (
    WarframeAPIError,
    _DEWorldstateRejected,
    _EXTERNAL_ONLY,
    _WorldstateFallbackError,
)
from .missions import MissionSource
from .network import httpx
from .warframestat import WarframeStatSource


class WorldstateSource(WarframeStatSource, MissionSource):
    WS_CACHE_LIMIT = 32

    @property
    def de_worldstate_url(self) -> str:
        """兼容旧调用方读取首地址，赋值时更新整组候选。"""
        return self._de_urls[0]

    @de_worldstate_url.setter
    def de_worldstate_url(self, value: str) -> None:
        self._de_urls = tuple(parse_de_worldstate_urls(value))

    def _de_worldstate_urls(self) -> list[str]:
        return list(self._de_urls)

    def _ws_base(self, platform: str) -> str:
        return self.worldstate_base

    # ------------------------------------------------------------------
    # 世界状态：DE 直连模式（默认）
    # ------------------------------------------------------------------
    async def _de_raw(self, url: str | None = None) -> dict:
        url = url or self.de_worldstate_url
        return await self._fetch_json(
            url,
            ttl=TTL_DE_RAW,
            retries=0,
            timeout=8,
            validator=self._validate_de_ws,
            de_worldstate=True,
        )

    @staticmethod
    def _validate_de_ws(data: Any) -> None:
        sections = (
            "ActiveMissions",
            "Sorties",
            "SyndicateMissions",
            "Events",
            "Goals",
            "VoidTraders",
            "KnownCalendarSeasons",
        )
        seed = data.get("WorldSeed") if isinstance(data, dict) else None
        if not isinstance(data, dict) or not (
            type(seed) is int
            or (isinstance(seed, str) and seed.strip())
            or any(isinstance(data.get(key), list) for key in sections)
        ):
            raise _DEWorldstateRejected("DE 世界状态缺少有效的原包字段，请稍后重试")
        if "Time" in data:
            try:
                stamp = de_worldstate._ms(data["Time"])
            except (OSError, OverflowError, ValueError):
                stamp = None
            now = time.time()
            if (
                stamp is None
                or not (now - source_status.WORLD_TTL) * 1000
                < stamp
                <= (now + source_status.WORLD_FUTURE) * 1000
            ):
                raise _DEWorldstateRejected("DE 世界状态快照过期或时间超前，请稍后重试")

    @staticmethod
    def _temporary_de_error(exc: Exception) -> bool:
        if isinstance(exc, _DEWorldstateRejected):
            return True
        cause = exc.__cause__
        if isinstance(cause, httpx.HTTPStatusError):
            response = cause.response
            return response is not None and (
                response.is_redirect
                or response.status_code in (403, 429)
                or response.status_code >= 500
            )
        return isinstance(cause, httpx.TransportError)

    def _remember_ws(self, cache, key, value):
        cache.pop(key, None)
        cache[key] = value
        if len(cache) > self.WS_CACHE_LIMIT:
            del cache[next(iter(cache))]

    async def _parsed_ws_bundle(self, raw: dict, source: str, *, fallback: bool | None) -> dict:
        self._ensure_open()
        registry = i18n.registry()
        current = self._ws_parse_registry
        if current is None or registry.revision > current.revision:
            self._ws_parse_registry = registry
            for stale in [
                k
                for k, value in self._ws_parsed.items()
                if k[1] not in registry.specs
                or value[3] != (registry.views[k[1]].generation if k[1] in registry.views else None)
            ]:
                self._ws_parsed.pop(stale)
        key = (source, i18n.current_lang(), fallback)
        cached = self._ws_parsed.get(key)
        generation = i18n.generation()
        if (
            cached is not None
            and cached[0] is raw
            and time.time() < cached[2]
            and cached[3] == generation
        ):
            return cached[1]
        task_key = (key, id(raw), registry.revision, generation)
        task = self._ws_parse_tasks.get(task_key)
        if task is None:

            async def parse():
                try:
                    # 等待者可以取消；线程、并发额度和结果发布均由共享任务持有。
                    async with self._parse_lock:
                        self._ensure_open()
                        if fallback is None:
                            now_ms = int(time.time() * 1000)
                            bundle = await asyncio.to_thread(de_worldstate.parse_worldstate, raw)
                            edge = await asyncio.to_thread(
                                de_worldstate.next_update_ms, raw, bundle, now_ms
                            )
                            valid_until = edge / 1000 if edge is not None else math.inf
                        else:
                            bundle, valid_until = await asyncio.to_thread(
                                self._convert_community_ws, raw, fallback, time.time()
                            )
                        self._ensure_open()
                        current = self._ws_parse_registry
                        if current is registry:
                            self._remember_ws(
                                self._ws_parsed, key, (raw, bundle, valid_until, generation)
                            )
                        return bundle
                finally:
                    self._ws_parse_tasks.pop(task_key, None)

            task = asyncio.create_task(parse())
            self._ws_parse_tasks[task_key] = task
            # 所有等待者均已离开时也消费后台异常。
            task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        return await asyncio.shield(task)

    async def _resilient_de_bundle(self, platform: str) -> dict:
        async with self._ws_lock:
            urls = self._de_worldstate_urls()
            policy_changed = self._de_retry_allows_private != self.allow_private_urls
            self._de_retry_allows_private = self.allow_private_urls
            retained = {url for url in urls if not policy_changed or url == DEFAULT_DE_WORLDSTATE}
            for stale in self._de_url_retry_at.keys() - retained:
                del self._de_url_retry_at[stale]
            self._de_denied_urls.intersection_update(retained)
            for index, url in enumerate(urls, 1):
                if time.monotonic() < self._de_url_retry_at.get(url, 0):
                    continue
                self._de_denied_urls.discard(url)
                try:
                    bundle = await self._de_bundle(url)
                    self._de_url_retry_at.pop(url, None)
                    self._de_retry_at = 0.0
                    self._world_receipt = source_status.WorldReceipt.read(
                        bundle,
                        "de" if url == DEFAULT_DE_WORLDSTATE else "de-configured",
                        fallback=index > 1,
                    )
                    return bundle
                except WarframeAPIError as exc:
                    if not self._temporary_de_error(exc):
                        raise
                    self._de_url_retry_at[url] = time.monotonic() + 120
                    cause = exc.__cause__
                    if (
                        isinstance(cause, httpx.HTTPStatusError)
                        and cause.response.status_code == 403
                    ):
                        self._de_denied_urls.add(url)
                    logger.warning("DE 世界状态地址 %d 本轮不可用：%s", index, exc)
            self._de_retry_at = min(self._de_url_retry_at[url] for url in urls)
            denied = bool(self._de_denied_urls)
        try:
            return await self._community_ws_bundle(platform)
        except WarframeAPIError as exc:
            if denied:
                raise _WorldstateFallbackError(exc) from exc
            raise

    async def _de_bundle(self, url: str | None = None) -> dict:
        raw = await self._de_raw() if url is None else await self._de_raw(url)
        return await self._parsed_ws_bundle(raw, "de", fallback=None)

    # ------------------------------------------------------------------
    # 世界状态统一入口
    # ------------------------------------------------------------------
    async def today_bundle(self, platform: str) -> dict:
        """读取单份已校验的世界状态整包，避免混用不同来源时间戳。"""
        if self.worldsource == "de":
            return await self._resilient_de_bundle(platform)
        return await self._community_ws_bundle(platform, fallback=False)

    async def worldstate(
        self, platform: str, endpoint: str, ttl: float = TTL_WORLDSTATE_FAST
    ) -> Any:
        if self.worldsource == "de":
            bundle = await self._resilient_de_bundle(platform)
            if endpoint in _EXTERNAL_ONLY and not bundle.get(endpoint):
                raise WarframeAPIError(_EXTERNAL_ONLY[endpoint])
        elif endpoint in _WORLDSTATE_BUNDLE_SECTIONS:
            try:
                bundle = await self._community_ws_bundle(platform, fallback=False)
            except WarframeAPIError as exc:
                raise WarframeAPIError(
                    f"无法查询「{endpoint}」：社区世界状态整包不可用。{exc}"
                ) from exc
        else:
            url = f"{self._ws_base(platform)}/{platform}/{endpoint}"
            language = i18n.upstream_lang(
                "community", builtin_default="en" if self.language == "en" else "zh"
            )
            return await self._fetch_json(url, ttl=ttl, params={"language": language})
        if endpoint in (bundle.get("_failed") or ()):
            source_name = "社区世界状态" if "_source" in bundle else "DE 世界状态"
            raise WarframeAPIError(
                f"{source_name}的「{endpoint}」这一段解析失败（数据格式可能有变），"
                "其余功能不受影响，请稍后重试"
            )
        if endpoint not in bundle:
            raise WarframeAPIError(f"当前世界状态源未提供「{endpoint}」，暂不可用")
        if "_source" in bundle:
            return self._community_value(bundle, endpoint)
        return bundle[endpoint]

    async def cycle(self, platform: str, name: str) -> dict:
        """name: cetus / vallis / cambion / earth / duviri / zariman"""
        data = await self.worldstate(platform, f"{name}Cycle", ttl=TTL_WORLDSTATE_FAST)
        if not isinstance(data, dict):
            return data
        data = dict(data, _name=name)
        if name != "zariman" or not data.get("_source"):
            return data

        oracle = await self.bounty_cycle()
        if not isinstance(oracle, dict) or not oracle:
            return data
        faction = str(oracle.get("zarimanFaction") or "").strip().upper()
        if faction not in ("FC_GRINEER", "FC_CORPUS"):
            return data
        oracle_expiry = bounty_expiry(oracle.get("expiry"))
        if oracle_expiry is None or oracle_expiry.tzinfo is None:
            return data
        oracle_timestamp = oracle_expiry.timestamp()
        remaining = oracle_timestamp - time.time()
        if remaining <= 0:
            return data

        ws_expiry = data.get("expiry")
        if isinstance(ws_expiry, str):
            ws_expiry = ws_expiry.strip()
        # 社区到期时间可能截断到整分，留出 3 分钟供同轮对齐。
        if ws_expiry not in (None, ""):
            try:
                ws_expiry_ms = de_worldstate._ms(ws_expiry)
                if ws_expiry_ms is None or abs(oracle_timestamp - ws_expiry_ms / 1000.0) > 180:
                    return data
            except (OverflowError, OSError, ValueError):
                return data

        state = "grineer" if faction == "FC_GRINEER" else "corpus"
        data.update(
            state=state,
            stateCn="Grineer" if state == "grineer" else "Corpus",
            isCorpus=state == "corpus",
            expiry=oracle_expiry.isoformat(),
            timeLeft=de_worldstate._fmt_left(int(remaining * 1000)),
        )
        return data
