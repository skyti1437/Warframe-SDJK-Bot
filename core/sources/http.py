"""共享的 HTTP 读写、体积上限、超时与重试策略，所有来源复用同一连接池。"""

from __future__ import annotations

import asyncio
import json
import math
import random
import re
import time
from contextlib import asynccontextmanager
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlsplit

from ..logging_compat import private_httpx_stream, redact_httpcore_trace

from .endpoints import DEFAULT_DE_WORLDSTATE
from .errors import (
    WarframeAPIError,
    _DEWorldstateRejected,
    _JSONResponseRejected,
    _SourceURLRejected,
)
from .network import (
    PublicURLRejected,
    _SourcePolicy,
    _source_policy,
    _source_url,
    anyio,
    httpx,
    public_url_transport,
)

_JSON_THREAD_BYTES = 256 * 1024


async def _wait_with_timeout(coro, timeout: float):
    """兼容 Python 3.10 的超时等待：避免内部任务同拍完成时吞掉外部取消（gh-86296）。"""
    if hasattr(asyncio, "timeout"):
        async with asyncio.timeout(timeout):
            return await coro
    task = asyncio.ensure_future(coro)
    try:
        _, pending = await asyncio.wait({task}, timeout=timeout)
    except asyncio.CancelledError:
        if not task.done():
            task.cancel()
            try:
                await task
            except BaseException:
                pass
        elif not task.cancelled():
            task.exception()
        raise
    if pending:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            if not task.done():
                raise
        raise asyncio.TimeoutError
    return task.result()


_MAX_JSON_RESPONSE_BYTES = 16 * 1024 * 1024


async def read_limited_body(response, limit: int) -> bytearray:
    """先验证响应头，再按原始传输字节计数。完整接收后才交给调用方解码。"""
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise _JSONResponseRejected("响应使用了未协商的压缩编码")
    length = response.headers.get("content-length")
    if length is not None and (not re.fullmatch(r"[0-9]{1,18}", length) or int(length) > limit):
        raise _JSONResponseRejected("响应长度无效或超过读取上限")
    body = bytearray()
    if response.is_stream_consumed:
        # HTTPX 的内存响应（包括 MockTransport）已经持有完整的 identity 正文。
        if len(response.content) > limit:
            raise _JSONResponseRejected("响应超过读取上限")
        body.extend(response.content)
    else:
        async for block in response.aiter_raw():
            if len(body) + len(block) > limit:
                raise _JSONResponseRejected("响应超过读取上限")
            body.extend(block)
    if length is not None and len(body) != int(length):
        raise _JSONResponseRejected("响应正文与声明长度不符")
    return body


def wm_retry_after_seconds(value, *, now=None, fallback=90.0) -> float:
    """解析 WM 的 Retry-After；长等待不截短，超出浮点范围按无限等待处理。"""
    text = str("" if value is None else value).strip()
    if re.fullmatch(r"[0-9]+", text):
        digits = text.lstrip("0") or "0"
        return float(digits) if len(digits) < 309 else math.inf
    try:
        stamp = parsedate_to_datetime(text)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return max(0.0, stamp.timestamp() - (time.time() if now is None else now))
    except (ValueError, TypeError, OverflowError):
        return float(fallback)


class HTTPRequests:
    @property
    def http(self):
        """共享的 httpx.AsyncClient（供其他需要长连接的子模块复用连接池）。"""
        return self._http

    @asynccontextmanager
    async def _public_source_client(self):
        self._ensure_open()
        options = {}
        if self.builtin_proxy_dns:
            options["builtin_proxy_dns"] = True
        if self.de_prefer_ipv6 is True:
            options["de_prefer_ipv6"] = True
        transport = public_url_transport(self._proxy, **options)
        client = httpx.AsyncClient(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            headers=self._default_headers,
            timeout=self._http.timeout,
        )
        self._public_clients.add(client)
        try:
            yield client
        finally:
            try:
                await client.aclose()
            finally:
                self._public_clients.discard(client)

    @asynccontextmanager
    async def _source_stream(self, url, policy, *, timeout=None, headers=None, params=None):
        target = _source_url(url, policy)
        headers = httpx.Headers(headers)
        headers["Accept-Encoding"] = "identity"
        budget = self._http.timeout.read if timeout is None else timeout
        try:
            with anyio.fail_after(budget):
                for hop in range(6):
                    self._ensure_open()
                    async with private_httpx_stream(
                        self._http,
                        "GET",
                        str(target),
                        headers=headers,
                        params=params,
                        timeout=budget,
                        follow_redirects=False,
                        extensions={"trace": redact_httpcore_trace, "source_policy": policy},
                    ) as response:
                        if (
                            policy is not _SourcePolicy.PUBLIC_REDIRECTS
                            or not response.has_redirect_location
                        ):
                            yield response
                            return
                        if hop == 5:
                            raise PublicURLRejected("数据源重定向次数过多")
                        location = response.headers["Location"]
                        next_target = _source_url(
                            urljoin(str(response.request.url), location), policy
                        )
                        if target.scheme == "https" and next_target.scheme != "https":
                            raise PublicURLRejected("数据源重定向降低了连接安全性")
                        if (target.scheme, target.netloc) != (
                            next_target.scheme,
                            next_target.netloc,
                        ):
                            headers = httpx.Headers(
                                {
                                    k: v
                                    for k, v in headers.items()
                                    if k.lower()
                                    in {
                                        "accept",
                                        "accept-encoding",
                                        "accept-language",
                                        "user-agent",
                                    }
                                }
                            )
                        target, params = next_target, None
        except TimeoutError:
            raise httpx.ReadTimeout("数据源响应超时") from None

    async def _source_text(self, url, *, timeout=None):
        async with self._source_stream(
            url, _SourcePolicy.PUBLIC_REDIRECTS, timeout=timeout
        ) as response:
            response.raise_for_status()
            raw = await read_limited_body(response, _MAX_JSON_RESPONSE_BYTES)
            return raw.decode(response.encoding or "utf-8")

    # ------------------------------------------------------------------
    # 底层请求：带缓存、重试与指数退避
    # ------------------------------------------------------------------
    async def _fetch_json(
        self,
        url: str,
        *,
        ttl: float | Callable[[Any], float],
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        retries: int = 2,
        cache_key: Optional[str] = None,
        wm_rate_limit: bool = False,
        timeout: Optional[float] = None,
        follow_redirects: Optional[bool] = None,
        validator: Optional[Callable[[Any], None]] = None,
        de_worldstate: bool = False,
        community_mirror: bool = False,
    ) -> Any:
        key = cache_key or (
            url
            + "|"
            + json.dumps(params or {}, sort_keys=True, ensure_ascii=False)
            + "|"
            + json.dumps(headers or {}, sort_keys=True)
        )

        ensure_open = self._ensure_open
        ensure_open()
        de_request = de_worldstate or url in self._de_worldstate_urls()
        de_mirror = de_request and url != DEFAULT_DE_WORLDSTATE
        custom_mirror = de_mirror or community_mirror
        allow_private = self.allow_private_urls
        if de_mirror:
            key += "|de-mirror-private" if allow_private else "|de-mirror-public"
        if community_mirror:
            key += f"|{url}|{'private' if allow_private else 'public'}"

        # 按URL归属兜底，避免新增入口遗漏标志；比较origin及路径边界，拒绝伪前缀。
        def normalized_origin(parts):
            scheme = parts.scheme.lower()
            port = parts.port or {"https": 443, "http": 80}.get(scheme)
            return scheme, (parts.hostname or "").lower(), port

        try:
            target = urlsplit(url)
            if de_mirror and (target.scheme not in ("https", "http") or not target.hostname):
                raise ValueError("DE 镜像需要 HTTP(S) 地址")
            for base in (self.wm_base, self.wm_v2_base):
                origin = urlsplit(base)
                prefix = origin.path.rstrip("/")
                if normalized_origin(target) == normalized_origin(origin) and (
                    target.path == prefix or target.path.startswith(prefix + "/")
                ):
                    wm_rate_limit = True
                    break
        except ValueError:
            if de_mirror:
                raise _DEWorldstateRejected("DE 镜像地址格式错误") from None
            raise
        auction_search = (
            wm_rate_limit and target.path == urlsplit(f"{self.wm_base}/auctions/search").path
        )

        async def _do() -> Any:
            last_exc: Exception | None = None
            for attempt in range(retries + 1):
                # 退避或 WM 限速等待期间可能发生卸载，不能再使用已关闭的连接池。
                ensure_open()
                try:
                    # httpx 收到取消后仍可能等待连接清理。为单次请求设置超时，
                    # 避免单条社区通道耗尽总预算。
                    if wm_rate_limit:
                        await self._wm_acquire(auction_search, timeout)
                    try:
                        policy = _source_policy(
                            mirror=custom_mirror,
                            allow_private=allow_private and self.allow_private_urls,
                            redirects=not wm_rate_limit and follow_redirects is not False,
                        )
                        async with self._source_stream(
                            url,
                            policy,
                            params=params,
                            headers=headers,
                            timeout=timeout,
                        ) as resp:
                            body = (
                                await read_limited_body(resp, _MAX_JSON_RESPONSE_BYTES)
                                if resp.is_success
                                else b""
                            )
                        ensure_open()
                    finally:
                        if wm_rate_limit:
                            self._wm_slots.release()
                    if de_request and not 200 <= resp.status_code < 300:
                        try:
                            resp.raise_for_status()
                        except httpx.HTTPStatusError as exc:
                            raise WarframeAPIError(
                                f"请求失败（DE 世界状态）：HTTP {resp.status_code}"
                            ) from exc
                    if wm_rate_limit and 300 <= resp.status_code < 400:
                        raise WarframeAPIError("WM 重定向已拒绝，请检查接口地址")
                    retry_after = getattr(resp, "headers", {}).get("Retry-After", "")
                    if wm_rate_limit and (
                        resp.status_code == 429 or (resp.status_code >= 500 and retry_after)
                    ):
                        seconds = wm_retry_after_seconds(retry_after)
                        self._wm_auction_cool_until = max(
                            self._wm_auction_cool_until, time.monotonic() + seconds
                        )
                        try:
                            resp.raise_for_status()
                        except httpx.HTTPStatusError as exc:
                            raise WarframeAPIError(self.WM_RATE_LIMIT_HINT) from exc
                    if wm_rate_limit and 400 <= resp.status_code < 500:
                        try:
                            resp.raise_for_status()
                        except httpx.HTTPStatusError as exc:
                            raise WarframeAPIError(
                                f"WM 请求被拒绝（HTTP {resp.status_code}）"
                            ) from exc
                    if resp.status_code == 404:
                        try:
                            resp.raise_for_status()
                        except httpx.HTTPStatusError as exc:
                            raise WarframeAPIError(f"接口不存在或暂未开放：{url}") from exc
                    # 限速：WM 是整窗封禁，短退避重试无益（见 WM_RETRY_BACKOFF_S 注释）；
                    # 非 WM 源（社区镜像等）恢复快，保留原有重试。
                    if resp.status_code == 429:
                        if attempt < retries:
                            await asyncio.sleep(1.2 * (attempt + 1))
                            continue
                        try:
                            resp.raise_for_status()
                        except httpx.HTTPStatusError as exc:
                            raise WarframeAPIError(f"{target.hostname} 限速（HTTP 429）") from exc
                    resp.raise_for_status()
                    try:
                        if len(body) >= _JSON_THREAD_BYTES:
                            data = await asyncio.to_thread(json.loads, body)
                        else:
                            data = json.loads(body)
                    except (ValueError, RecursionError) as exc:
                        if de_request:
                            raise _DEWorldstateRejected(
                                "DE 世界状态返回无效 JSON，请稍后重试"
                            ) from None
                        if isinstance(exc, UnicodeDecodeError):
                            raise
                        raise httpx.DecodingError(
                            "JSON 响应格式无效", request=resp.request
                        ) from None
                    if validator is not None:
                        validator(data)
                    ensure_open()
                    return data
                except _JSONResponseRejected as exc:
                    if de_request:
                        raise _DEWorldstateRejected(f"DE 世界状态响应不可采用（{exc}）") from exc
                    raise
                except WarframeAPIError:
                    raise
                except PublicURLRejected as exc:
                    if de_request:
                        raise _DEWorldstateRejected("DE 数据源地址受限，本轮停止获取") from exc
                    raise _SourceURLRejected("数据源未通过网络策略") from exc
                except httpx.InvalidURL:
                    if de_request:
                        raise _DEWorldstateRejected("DE 数据源地址格式错误") from None
                    raise
                except (httpx.HTTPError, UnicodeDecodeError) as exc:
                    last_exc = exc
                    if attempt < retries:
                        if wm_rate_limit:
                            # WM：退避逐次拉长（5 s、10 s…），让后续尝试有机会落到坏窗口之后
                            await asyncio.sleep(
                                self.WM_RETRY_BACKOFF_S * (attempt + 1) + random.random() * 2.0
                            )
                        else:
                            await asyncio.sleep(0.6 * (attempt + 1) + random.random() * 0.3)
            # 超时异常可能没有文本，此时用异常类型名填充日志和面板原因。
            source = "DE 世界状态" if de_request else url
            why = "未知错误"
            if last_exc is not None:
                why = (
                    "" if de_request or isinstance(last_exc, UnicodeDecodeError) else str(last_exc)
                ) or type(last_exc).__name__
            raise WarframeAPIError(f"请求失败（{source}）：{why}") from last_exc

        data = await self.cache.get_or_fetch(key, ttl, _do)
        if validator is not None:
            try:
                validator(data)
            except WarframeAPIError:
                # 兼容升级前留下的坏响应：只淘汰本次完整缓存身份，再正常单飞回源。
                await self.cache.set(key, None, ttl=0)
                return await self.cache.get_or_fetch(key, ttl, _do)
        return data
