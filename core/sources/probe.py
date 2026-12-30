"""复用真实来源策略执行手动连通性检查，不写入业务缓存。"""

from __future__ import annotations

import asyncio
import time
from typing import Optional
from urllib.parse import urlsplit

from ..riven_listings import LIST_URL

from .endpoints import (
    COMMUNITY_BUDGET,
    COMMUNITY_PER_CHANNEL,
    COMMUNITY_VALENCE_API_URL,
    COMMUNITY_VALENCE_URLS,
    DEFAULT_DE_WORLDSTATE,
    WIKI_RAW_CODA,
    _ORACLE_HEADERS,
    _WIKI_BYTES,
    _WIKI_TOTAL_SECONDS,
    parse_de_worldstate_urls,
)
from .errors import _JSONResponseRejected, _WikiRequestRejected, _WikiRetryLater
from .http import _wait_with_timeout, read_limited_body, wm_retry_after_seconds
from .network import PublicURLRejected, _source_policy, anyio, httpx


class SourceDiagnostics:
    async def probe_data_source(
        self,
        target: str,
        platform: str = "pc",
        worldsource: Optional[str] = None,
        de_worldstate_url: Optional[str] = None,
        riven_market_enabled: bool = False,
    ) -> dict:
        """只探测传输，不采用、解析或缓存业务数据；WM 探测计入普通查询额度。

        面板可传入已保存、待重载的世界状态来源和 DE 地址。
        """
        self._ensure_open()
        if target not in {"worldstate", "community", "wiki", "market", "riven_market"}:
            raise ValueError("未知数据源测试项")
        source = worldsource if worldsource in ("de", "warframestat") else self.worldsource
        de_probe = target == "worldstate" and source == "de"
        if de_probe:
            candidates = (
                self._de_worldstate_urls()
                if de_worldstate_url is None
                else parse_de_worldstate_urls(de_worldstate_url)
            )
            urls = []
            mirrors = 0
            for url in candidates:
                if url == DEFAULT_DE_WORLDSTATE:
                    urls.append(("DE 官方", url))
                else:
                    mirrors += 1
                    urls.append((f"DE 镜像 {mirrors}", url))
        elif target == "worldstate":
            urls = (("世界状态", f"{self._ws_base(platform)}/{platform}/events"),)
        elif target == "community":
            urls = (
                (("自填地址", f"{self.community_base}/valence.json"),)
                if self.community_base
                else tuple((urlsplit(u).hostname or "社区通道", u) for u in COMMUNITY_VALENCE_URLS)
            )
        elif target == "wiki":
            if not self.flare_enabled:
                return {
                    "ok": False,
                    "code": "connection.wiki_disabled",
                    "params": {},
                    "detail": "FlareSolverr 已关闭，未测试源页重抓",
                    "attempts": [],
                    "skipped_reason": "disabled",
                }
            urls = (("wiki 源页", self._wiki_request_url(WIKI_RAW_CODA)),)
        elif target == "riven_market":
            urls = (("Riven.Market", LIST_URL),)
        else:
            reason = await self._wm_try_acquire()
            if reason:
                return {
                    "ok": False,
                    "code": "connection.market_" + reason,
                    "params": {},
                    "detail": "WM 冷却中，未测试"
                    if reason == "cooldown"
                    else "WM 额度繁忙，未测试",
                    "attempts": [],
                    "skipped_reason": "wm_quota_busy",
                }
            urls = (("warframe.market", f"{self.wm_v2_base}/items"),)
        attempts = []
        deadline = time.monotonic() + COMMUNITY_BUDGET if target == "community" else None
        try:
            for index, (label, url) in enumerate(urls):
                self._ensure_open()
                started = time.perf_counter()
                row = {"label": label, "ok": False, "status": None, "error": "", "url": ""}
                custom = (de_probe and url != DEFAULT_DE_WORLDSTATE) or (
                    target == "community" and bool(self.community_base)
                )
                try:
                    allows_private = self.allow_private_urls
                    # 只回传 origin；已允许访问内网的自填地址整条隐藏。
                    if not (custom and allows_private):
                        parts = urlsplit(url)
                        host = parts.hostname or ""
                        if ":" in host:
                            host = f"[{host}]"
                        row["url"] = f"{parts.scheme}://{host}" + (
                            f":{parts.port}" if parts.port else ""
                        )
                    if target == "riven_market":
                        return await self._riven_listings.probe(
                            platform, enabled=riven_market_enabled, attempt=row
                        )
                    timeout = 8.0 if de_probe else self._http.timeout.read
                    headers = _ORACLE_HEADERS if target == "community" else None
                    if target == "community":
                        left = deadline - time.monotonic()
                        if left <= 1.0:
                            row.update(
                                error="本次社区探测预算已耗尽，未测试",
                                skipped_reason="budget_exhausted",
                                ms=0,
                            )
                            attempts.append(row)
                            continue
                        timeout = min((left - 0.5) / (len(urls) - index), COMMUNITY_PER_CHANNEL)
                        if url == COMMUNITY_VALENCE_API_URL and not self.community_base:
                            headers = {
                                **_ORACLE_HEADERS,
                                "Accept": "application/vnd.github.raw+json",
                                "X-GitHub-Api-Version": "2026-03-10",
                            }
                            url += f"&cb={int(time.time() // 60)}"
                    if target == "wiki":
                        wiki_deadline = time.monotonic() + _WIKI_TOTAL_SECONDS
                        await _wait_with_timeout(self._wiki_wait(url), _WIKI_TOTAL_SECONDS)
                        timeout = min(10.0, max(0, wiki_deadline - time.monotonic()))
                        headers = {"Accept": "application/json, text/plain;q=0.9"}
                    policy = _source_policy(
                        mirror=custom,
                        allow_private=allows_private,
                        redirects=target not in {"wiki", "market"}
                        and urlsplit(url).hostname != "api.github.com",
                    )
                    try:
                        async with self._source_stream(
                            url, policy, headers=headers, timeout=timeout
                        ) as response:
                            self._ensure_open()
                            row["status"] = response.status_code
                            if de_probe and "de_ip_families" in response.extensions:
                                row["ip_families"] = response.extensions["de_ip_families"]
                            if target == "market" and (
                                response.status_code == 429
                                or (
                                    response.status_code >= 500
                                    and response.headers.get("Retry-After")
                                )
                            ):
                                seconds = wm_retry_after_seconds(
                                    response.headers.get("Retry-After", "")
                                )
                                async with self._wm_lock:
                                    self._wm_auction_cool_until = max(
                                        self._wm_auction_cool_until, time.monotonic() + seconds
                                    )
                            if target == "wiki":
                                self._wiki_check_response(
                                    url,
                                    response.status_code,
                                    response.headers,
                                    allow_challenge=True,
                                )
                            response.raise_for_status()
                            if target == "wiki":
                                await read_limited_body(response, _WIKI_BYTES)
                            row["ok"] = 200 <= response.status_code < 300
                    except (
                        _WikiRetryLater,
                        _WikiRequestRejected,
                        PublicURLRejected,
                        _JSONResponseRejected,
                    ):
                        raise
                    except Exception:
                        self._ensure_open()
                        if target != "wiki" or not self.flare_enabled:
                            raise
                        with anyio.fail_after(max(0, wiki_deadline - time.monotonic())):
                            await self.fetch_via_flaresolver(
                                url, ttl=0, cache_result=False, probe_only=True
                            )
                        row["ok"] = True
                        row["status"] = None
                        row["via"] = "flaresolverr"
                        row["label"] = "wiki 源页（FlareSolverr）"
                except PublicURLRejected:
                    row.update(
                        url="",
                        error="数据源地址或跳转指向受限网络，本通道已停止",
                        skipped_reason="private_url",
                    )
                except Exception as exc:  # noqa: BLE001 - 对外只给脱敏摘要
                    self._ensure_open()
                    if isinstance(exc, (httpx.TimeoutException, asyncio.TimeoutError)):
                        row.update(error_code="timeout", error="请求超时")
                    elif row["status"]:
                        row["error"] = f"HTTP {row['status']}"
                    else:
                        row.update(error_code="connection_or_response", error="连接或响应异常")
                row["ms"] = int((time.perf_counter() - started) * 1000)
                attempts.append(row)
        finally:
            if target == "market":
                self._wm_slots.release()
        ok = any(row["ok"] for row in attempts)
        used_flare = ok and any(row.get("via") == "flaresolverr" for row in attempts)
        return {
            "ok": ok,
            "code": "connection."
            + ("solved" if used_flare else "reachable" if ok else "unreachable"),
            "params": {},
            "detail": (
                "经 FlareSolverr 连通（求解器内部可能产生多条请求；不验证数据有效性或新鲜度）"
                if used_flare
                else "HTTP 连通（不验证数据有效性或新鲜度）"
                if ok
                else "所测通道未连通"
            ),
            "attempts": attempts,
            "skipped_reason": "",
        }
