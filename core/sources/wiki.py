"""Wiki 直读、代理会话生命周期和本地查表。"""

from __future__ import annotations

import asyncio
import difflib
import json
import math
import re
import sys
import time
from typing import Callable, Optional
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from .. import matching
from ..logging_compat import logger, private_httpx_stream

from .endpoints import TTL_FLARE, _FLARE_ENVELOPE_BYTES, _WIKI_BYTES, _WIKI_TOTAL_SECONDS
from .errors import WarframeAPIError, _JSONResponseRejected, _WikiRequestRejected, _WikiRetryLater
from .http import _wait_with_timeout, read_limited_body, wm_retry_after_seconds
from .network import anyio, httpx
from .wiki_tables import WikiTables


class WikiSource(WikiTables):
    # 本插件自行保守设置，并非 Wiki 官方公布的配额；HTTP 与 FS 求解共用。
    WIKI_MIN_INTERVAL_S = 1.0

    WIKI_CACHE_LIMIT = 32

    WIKI_CACHE_BYTES = 8 * 1024 * 1024

    async def _wiki_revisions(self, api_url: str, what: str) -> dict:
        """wiki 页面最近修订时间 ``{页面标题: UTC datetime}``；查询/解析失败返回 {}（调用方降级）。"""
        from datetime import datetime

        try:
            raw = await self.fetch_wiki_source(api_url, ttl=0)
        except Exception as exc:  # noqa: BLE001 - 查询失败降级，不阻断刷新
            logger.warning("%s页面修订查询失败（降级不按修订时间判定）：%s", what, exc)
            return {}
        text = raw if isinstance(raw, str) else str(raw)
        m = re.search(r"<pre>(.*?)</pre>", text, flags=re.S)
        if m:
            text = m.group(1)
        try:
            pages = (json.loads(text).get("query") or {}).get("pages") or {}
            out = {}
            for page in pages.values():
                revs = (page or {}).get("revisions") or []
                if revs:
                    ts = str(revs[0]["timestamp"]).replace("Z", "+00:00")
                    out[str(page.get("title"))] = datetime.fromisoformat(ts)
            return out
        except Exception as exc:  # noqa: BLE001
            logger.warning("%s页面修订解析失败（降级不按修订时间判定）：%s", what, exc)
            return {}

    # ★ FlareSolverr 调参（2026-09-25 事故：60s 偏紧 + 坏会话不自愈）
    _FLARE_SESSION = "sdjk"

    _FLARE_MAX_TIMEOUT = 120000  # CF 解页实测 ~61s，60000 会整轮卡在边缘

    # 仅会话/浏览器故障才恢复；CF 求解超时本身不是坏会话，不靠重建反复撞源。
    _FLARE_REBUILD_HINTS = ("session", "tab crashed", "chrome")

    @staticmethod
    def _wiki_source_text(raw: str) -> str:
        import html

        if not isinstance(raw, str) or not raw.strip() or len(raw.encode("utf-8")) > _WIKI_BYTES:
            raise WarframeAPIError("wiki 源正文为空或超过大小上限")
        # JSON/普通 wikitext 中也可能有 <pre>；只解包浏览器返回的外层 HTML。
        wrapper = re.match(r"\s*(?:<!doctype\s+html|<html(?:\s|>)|<pre(?:\s|>))", raw, re.I)
        match = re.search(r"<pre[^>]*>(.*?)</pre>", raw, flags=re.S | re.I) if wrapper else None
        text = html.unescape(match.group(1)) if match else raw
        if not text.strip() or re.match(r"\s*(?:<!doctype\s+html|<html(?:\s|>))", text, re.I):
            raise WarframeAPIError("wiki 返回 HTML/挑战页，未取得源正文")
        return text

    @staticmethod
    def _wiki_request_url(url: str) -> str:
        """MediaWiki API 主动声明 maxlag；raw 页面不附加无关参数。"""
        target = urlsplit(url)
        if not target.path.endswith("/api.php"):
            return url
        params = parse_qsl(target.query, keep_blank_values=True)
        maxlag = [(key, value) for key, value in params if key == "maxlag"]
        if maxlag == [("maxlag", "5")]:
            return url
        params = [(key, value) for key, value in params if key != "maxlag"]
        # 原 URL 没有 maxlag 时只追加，保留上游已有参数的编码和次序。
        query = (
            target.query + ("&" if target.query else "") + "maxlag=5"
            if not maxlag
            else urlencode(params + [("maxlag", "5")])
        )
        return urlunsplit(target._replace(query=query))

    @staticmethod
    def _wiki_host(url: str) -> str:
        return (urlsplit(url).hostname or "").lower().rstrip(".")

    def _wiki_defer(self, url: str, retry_after="") -> None:
        """共享单调时钟退避；短响应不能覆盖更长的等待。"""
        delay = wm_retry_after_seconds(retry_after, fallback=60.0)
        cooldown = self.__dict__.setdefault("_wiki_retry_until", {})
        host = self._wiki_host(url)
        cooldown[host] = max(cooldown.get(host, 0.0), time.monotonic() + max(1.0, delay))

    async def _wiki_wait(self, url: str) -> None:
        """按主机间隔启动 HTTP/FS 请求；缓存、会话管理不消耗源站名额。"""
        host = self._wiki_host(url)
        locks = self.__dict__.setdefault("_wiki_host_locks", {})
        lock = locks.setdefault(host, asyncio.Lock())
        last = self.__dict__.setdefault("_wiki_last_request", {})
        cooldown = self.__dict__.setdefault("_wiki_retry_until", {})
        async with lock:
            while True:
                self._ensure_open()
                now = time.monotonic()
                if cooldown.get(host, 0.0) > now:
                    raise _WikiRetryLater("wiki 上游处于 Retry-After 退避窗口")
                wait = last.get(host, -math.inf) + self.WIKI_MIN_INTERVAL_S - now
                if wait <= 0:
                    last[host] = now
                    return
                await asyncio.sleep(wait)

    def _wiki_check_response(
        self, url: str, status, headers=None, body: str = "", *, allow_challenge: bool = False
    ) -> None:
        """直连及 FS 源站响应使用相同的 HTTP/API 退避规则。"""
        try:
            code = int(status)
        except (TypeError, ValueError, OverflowError) as exc:
            raise _WikiRequestRejected("wiki 未提供有效的源站 HTTP 状态") from exc
        if isinstance(status, bool) or not 100 <= code <= 599:
            raise _WikiRequestRejected("wiki 未提供有效的源站 HTTP 状态")
        try:
            headers = httpx.Headers(headers or {})
        except (TypeError, ValueError, AttributeError) as exc:
            raise _WikiRequestRejected("wiki 源站响应头格式无效") from exc
        retry_after = headers.get("Retry-After", "")
        if code == 429 or code >= 500 or (code >= 400 and retry_after):
            self._wiki_defer(url, retry_after)
            raise _WikiRetryLater(f"wiki HTTP {code}：本轮停止获取，稍后重试")
        if not 200 <= code < 300 and not (allow_challenge and code == 403):
            raise _WikiRequestRejected(f"wiki HTTP {code}：本轮停止获取")
        if headers.get("cf-mitigated", "").lower() == "challenge":
            if allow_challenge:
                raise WarframeAPIError("wiki HTTP 返回 Cloudflare challenge")
            raise _WikiRequestRejected("wiki FS 返回 Cloudflare challenge，未取得源正文")
        if urlsplit(url).path.endswith("/api.php") and body:
            try:
                payload = json.loads(self._wiki_source_text(body))
            except (ValueError, WarframeAPIError):
                return  # 正文/业务校验由调用方执行，保留原接力行为。
            error = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(error, dict) and error.get("code") in {"maxlag", "ratelimited"}:
                self._wiki_defer(url, retry_after)
                raise _WikiRetryLater(f"wiki API {error['code']}：上游要求稍后重试")

    @staticmethod
    def _wiki_cached(cache, url, ttl):
        if ttl > 0 and (entry := cache.get(url)) is not None:
            saved, deadline, body = entry
            if not isinstance(body, str) or len(body.encode("utf-8")) > _WIKI_BYTES:
                cache.pop(url, None)
                return None
            if time.time() < min(deadline, saved + ttl):
                cache[url] = cache.pop(url)
                return body
        return None

    def _cache_wiki_body(self, cache, url, ttl, body):
        if ttl <= 0 or len(body.encode("utf-8")) > _WIKI_BYTES:
            return
        now = time.time()
        cache.pop(url, None)
        size = sys.getsizeof(body)
        if self.WIKI_CACHE_LIMIT <= 0 or size > self.WIKI_CACHE_BYTES:
            return
        for key in [key for key, (_, expiry, _) in cache.items() if expiry <= now]:
            del cache[key]
        size += sum(sys.getsizeof(entry[2]) for entry in cache.values())
        while len(cache) >= self.WIKI_CACHE_LIMIT or size > self.WIKI_CACHE_BYTES:
            size -= sys.getsizeof(cache.pop(next(iter(cache)))[2])
        cache[url] = (now, now + ttl, body)

    async def fetch_wiki_source(
        self, url: str, ttl: int = TTL_FLARE, *, validator: Optional[Callable[[str], None]] = None
    ) -> str:
        """普通 HTTP 优先，失败且开关允许时才用 FS；两路都通过正文校验才缓存。"""
        with anyio.fail_after(_WIKI_TOTAL_SECONDS):
            return await self._fetch_wiki_source(url, ttl, validator)

    @staticmethod
    def _wiki_time_left():
        remaining = anyio.current_effective_deadline() - anyio.current_time()
        if remaining <= 0:
            raise _WikiRequestRejected("Wiki 获取超过总时限")
        return remaining

    async def _fetch_wiki_source(self, url, ttl, validator):
        self._ensure_open()
        url = self._wiki_request_url(url)
        cache = self._wiki_source_cache

        def validate(raw):
            text = self._wiki_source_text(raw)
            if "/api.php?" in url:
                payload = self._wiki_json(text)
                error = payload.get("error") if isinstance(payload, dict) else None
                if isinstance(error, dict) and error.get("code") in {"maxlag", "ratelimited"}:
                    raise _WikiRetryLater(f"wiki API {error['code']}：上游要求稍后重试")
                self._wiki_revision_pages(text)
            if validator:
                validator(text)
            return text

        hit = self._wiki_cached(cache, url, ttl)
        if hit is not None:
            try:
                return validate(hit)
            except Exception:  # noqa: BLE001 - 本地缓存也必须服从当前业务校验
                cache.pop(url, None)
        await self._wiki_wait(url)
        retry_after = ""
        try:
            async with private_httpx_stream(
                self._http,
                "GET",
                url,
                timeout=10.0,
                headers={
                    "Accept": "application/json, text/plain;q=0.9",
                    "Accept-Encoding": "identity",
                },
                follow_redirects=False,
            ) as response:
                self._ensure_open()
                retry_after = response.headers.get("Retry-After", "")
                self._wiki_check_response(
                    url, response.status_code, response.headers, allow_challenge=True
                )
                response.raise_for_status()
                raw = await read_limited_body(response, _WIKI_BYTES)
                body = raw.decode(response.encoding or "utf-8")
                self._wiki_check_response(
                    url, response.status_code, response.headers, body, allow_challenge=True
                )
                text = validate(body)
        except _WikiRetryLater:
            self._wiki_defer(url, retry_after)
            raise
        except (_WikiRequestRejected, _JSONResponseRejected):
            raise
        except Exception as exc:  # noqa: BLE001 - 连接/正文失败才允许 FS 接力
            self._ensure_open()
            if not self.flare_enabled:
                raise WarframeAPIError(f"wiki HTTP 不可用且 FlareSolverr 已关闭：{exc}") from exc
            logger.debug("wiki HTTP 未取得有效源正文，尝试 FlareSolverr：%s", exc)
            try:
                text = validate(await self.fetch_via_flaresolver(url, ttl=0))
            except _WikiRetryLater:
                self._wiki_defer(url)
                raise
        self._ensure_open()
        self._wiki_time_left()
        self._cache_wiki_body(cache, url, ttl, text)
        return text

    async def fetch_via_flaresolver(
        self, url: str, ttl: int = TTL_FLARE, *, cache_result: bool = True, probe_only: bool = False
    ) -> str:
        """经 FlareSolverr 抓取被 Cloudflare 拦的页面，返回渲染后的 HTML。

        未配置 FlareSolverr（连接失败）时抛 WarframeAPIError，由调用方降级。
        结果按 URL 做 TTL 内存缓存（FlareSolverr 一次求解要数秒，别反复打）。
        """
        with anyio.fail_after(_WIKI_TOTAL_SECONDS):
            return await self._fetch_flare(url, ttl, cache_result, probe_only)

    async def _fetch_flare(self, url, ttl, cache_result, probe_only):
        url = self._wiki_request_url(url)
        if cache_result:
            hit = self._wiki_cached(self._flare_cache, url, ttl)
            if hit is not None:
                return hit

        async def _post(base: str, payload: dict) -> dict:
            self._ensure_open()
            remaining = self._wiki_time_left()
            if payload["cmd"] != "request.get":
                await self._flare_control(base, payload, min(60.0, remaining))
                return {}
            payload["maxTimeout"] = min(self._FLARE_MAX_TIMEOUT, max(1, int(remaining * 1000)))
            async with private_httpx_stream(
                self._http,
                "POST",
                base,
                json=payload,
                timeout=min(120.0, remaining),
                follow_redirects=False,
                headers={"Accept-Encoding": "identity"},
            ) as response:
                self._wiki_check_response(url, response.status_code, response.headers)
                response.raise_for_status()
                try:
                    raw = await read_limited_body(response, _FLARE_ENVELOPE_BYTES)
                except _JSONResponseRejected as exc:
                    raise _WikiRequestRejected(str(exc)) from exc
                return json.loads(raw)

        async def _recreate_session(base: str) -> None:
            # ★ 会话重建必须 destroy→create：对已存在的同名会话，
            # sessions.create 不会换掉崩掉的 Chromium（2026-09-25 事故：
            # tab crashed 后插件每小时拿坏会话重试、连败一整天）。
            # destroy 对不存在的会话会报错，属正常，忽略。
            for cmd in ("sessions.destroy", "sessions.create"):
                try:
                    await _post(base, {"cmd": cmd, "session": self._FLARE_SESSION})
                except Exception:  # noqa: BLE001 - 单步失败不阻断重建
                    continue

        async def _solve(base: str) -> dict:
            payload = {
                "cmd": "request.get",
                "url": url,
                "session": self._FLARE_SESSION,
            }
            for attempt in range(1 if probe_only else 2):
                await self._wiki_wait(url)
                try:
                    data = await _post(base, payload)
                except (_WikiRetryLater, _WikiRequestRejected):
                    raise
                except Exception:  # noqa: BLE001 - 连接/非 JSON 失败至多恢复一次
                    if probe_only or attempt:
                        raise
                    await _recreate_session(base)
                    continue
                # 顶层失败也可能携带源站响应，先服从限流，不能先重建再撞源站。
                if not isinstance(data, dict):
                    raise _WikiRequestRejected("FlareSolverr 响应结构无效")
                solution = data.get("solution")
                if solution is not None and not isinstance(solution, dict):
                    raise _WikiRequestRejected("FlareSolverr 源站响应结构无效")
                if solution is not None:
                    self._wiki_check_response(url, solution.get("status"), solution.get("headers"))
                    body = solution.get("response")
                    if isinstance(body, str) and len(body.encode("utf-8")) > _WIKI_BYTES:
                        raise _WikiRequestRejected("FlareSolverr 源正文超过大小上限")
                    self._wiki_check_response(
                        url,
                        solution.get("status"),
                        solution.get("headers"),
                        solution.get("response") or "",
                    )
                    if (
                        not isinstance(solution.get("response"), str)
                        or not solution["response"].strip()
                    ):
                        raise _WikiRequestRejected("FlareSolverr 源正文为空或格式无效")
                if data.get("status") == "ok":
                    if solution is None:
                        raise _WikiRequestRejected("FlareSolverr 缺少源站响应")
                    return data
                msg = str(data.get("message") or "")
                if (
                    probe_only
                    or attempt
                    or not any(h in msg.lower() for h in self._FLARE_REBUILD_HINTS)
                ):
                    break
                await _recreate_session(base)
            return data

        last_err: Exception | None = None
        err_msg = ""
        data: dict = {}
        if not self._flare_enabled:
            # 面板里关掉了：直接失败，让上层走它自己的降级提示（不静默空过）
            raise WarframeAPIError("FlareSolverr 已在配置里关闭（「启用 CF 绕过代理」= 否）")
        # 记住上次可用的地址，优先复用；全挂才报错
        candidates = ([self._flare_url] if self._flare_url else []) + [
            u for u in self._flare_urls if u != self._flare_url
        ]
        if probe_only:
            candidates = candidates[:1]
        for base in candidates:
            try:
                data = await _solve(base)
            except (_WikiRetryLater, _WikiRequestRejected):
                raise
            except Exception as e:  # noqa: BLE001 - 换下一个候选地址
                last_err = e
                data = {}
                continue
            self._flare_url = base
            if data.get("status") == "ok":
                break
            # 拿到了响应（哪怕 status=error）：连接是好的，它才是可信的失败原因——
            # 别让更早候选的 ConnectError 给它顶包（2026-09-25 事故：真因是 FS 的
            # tab crashed，日志却报「All connection attempts failed」）。
            err_msg = str(data.get("message") or "")
            last_err = None
            break
        if data.get("status") != "ok" or not (data.get("solution") or {}).get("response"):
            raise WarframeAPIError(
                f"FlareSolverr 不可用/求解失败（{err_msg or last_err or data.get('message')}）"
            )
        self._ensure_open()
        self._wiki_time_left()
        html = data["solution"]["response"]
        if cache_result:
            self._cache_wiki_body(self._flare_cache, url, ttl, html)
        return html

    @property
    def flare_enabled(self) -> bool:
        """面板开关状态（仅控制 HTTP 失败后的 FlareSolverr 接力）。"""
        return self._flare_enabled

    async def _flare_control(self, base, payload, timeout):
        async with private_httpx_stream(
            self._http,
            "POST",
            base,
            json=payload,
            timeout=timeout,
            follow_redirects=False,
            headers={"Accept-Encoding": "identity"},
        ) as response:
            response.raise_for_status()

    async def flare_reachable(self, timeout: float = 6.0) -> bool:
        """轻量探测：任一候选地址能应答 ``sessions.list`` 即视为「已部署可连」。

        与 :meth:`fetch_via_flaresolver` 的区别：**不做真实求解**（秒级返回），
        只用于**告警分级**——「没部署 FS」与「部署了但求解失败」是两类问题，
        前者不该让用户每小时收 WARN（issue #1 反馈，2026-09-25）。
        """
        if not self._flare_enabled:
            return False
        candidates = ([self._flare_url] if self._flare_url else []) + [
            u for u in self._flare_urls if u != self._flare_url
        ]
        deadline = time.monotonic() + timeout
        for base in candidates:
            try:
                await _wait_with_timeout(
                    self._flare_control(base, {"cmd": "sessions.list"}, timeout),
                    max(0, deadline - time.monotonic()),
                )
                self._flare_url = base
                return True
            except Exception:
                continue
        return False

    async def recycle_flare_session(self) -> bool:
        self._ensure_open()
        async with self._rotation_lock():
            self._ensure_open()
            return await self._recycle_flare_session_locked()

    async def _recycle_flare_session_locked(self) -> bool:
        """主动回收持久会话（destroy→create），防 Chromium 标签页长跑崩。

        2026-09-25 事故：02:18 那轮刷新用的标签页在 08:18 崩掉，插件随后每小时
        拿坏会话重试、连败。调用方（``_valence_autoloop``）改在**每轮快照刷新前**
        回收一次 —— 让每轮都用一个全新标签页；代价是该轮首解走冷启动
        （失败自有 destroy→create 重试兜底）。

        未启用 / 全部候选不可达时返回 False（不抛，best-effort）。
        """
        if not self._flare_enabled:
            return False
        candidates = ([self._flare_url] if self._flare_url else []) + [
            u for u in self._flare_urls if u != self._flare_url
        ]
        deadline = time.monotonic() + _WIKI_TOTAL_SECONDS
        for base in candidates:
            try:
                for cmd in ("sessions.destroy", "sessions.create"):
                    await _wait_with_timeout(
                        self._flare_control(
                            base, {"cmd": cmd, "session": self._FLARE_SESSION}, 60.0
                        ),
                        max(0, deadline - time.monotonic()),
                    )
                self._flare_url = base
                return True
            except Exception:  # noqa: BLE001 - 换下一个候选
                continue
        return False

    @staticmethod
    def _wiki_json(raw):
        import html

        text = str(raw)
        if text.lstrip().startswith(("{", "[")):
            return json.loads(text)
        match = re.search(r"<pre[^>]*>(.*?)</pre>", text, flags=re.S | re.I)
        return json.loads(html.unescape(match.group(1)) if match else text)

    # ------------------------------------------------------------------
    # Wiki（本地词库优先，搜不到给搜索链接）
    # ------------------------------------------------------------------
    def wiki_lookup(self, query: str) -> Optional[dict]:
        table = self._aliases.get("wiki", {})
        q = query.strip()
        # ★ C1（2026-10-03）：先做**归一化精确**（大小写/空格/中点/全半角无关，
        #   matching.normalize_name）——「花p/花P」类混用与「阿索代prime」类
        #   写法一并覆盖；归一化未中再走原精确/模糊链（零回归）。
        _nq = matching.normalize_name(q)
        if _nq:
            for k, v in table.items():
                if matching.normalize_name(k) == _nq:
                    return (
                        {"title": v.get("title", k), "url": v["url"], "en": v.get("en", "")}
                        if isinstance(v, dict)
                        else {"title": k, "url": v}
                    )
        # 「花p」这类小写 p 后缀 ≡ 「花P」（社区写法混用，2026-09-25）
        cands = [q]
        if len(q) > 1 and q.endswith(("p", "P")) and q[:-1] + "P" != q:
            cands.append(q[:-1] + "P")
        for c in cands:
            e = table.get(c)
            if e is None:
                continue
            return (
                {"title": e.get("title", c), "url": e["url"], "en": e.get("en", "")}
                if isinstance(e, dict)
                else {"title": c, "url": e}
            )
        close = difflib.get_close_matches(q, list(table), n=1, cutoff=0.8)
        if close and isinstance(table[close[0]], dict):
            return {
                "title": table[close[0]].get("title", close[0]),
                "url": table[close[0]]["url"],
                "en": table[close[0]].get("en", ""),
            }
        return None

    def wiki_clarify(self, query: str) -> str:
        """易混淆澄清（``aliases.json::clarify``）：命中返回一句话，否则空串。

        由来：战甲黑话清单里几组「问 A 答 B」高发区（花甲=Wisp 不是 Garuda、
        血妈=Garuda 不叫鸟妹、猫=Khora 而 Valkyr 是老猫甲、奶妈/奶爸、电=Volt
        与 高=Gauss 的「跑男」两代、明神=Limbo 的双关）——wiki 卡片与检索提示
        把这句话带上。
        """
        table = self._aliases.get("clarify") or {}
        q = (query or "").strip()
        if q in table:
            return str(table[q])
        if len(q) > 1 and q.endswith(("p", "P")) and (q[:-1] + "P") in table:
            return str(table[q[:-1] + "P"])
        return ""

    async def wiki_search_link(self, query: str) -> str:
        """本地词库未命中时的兜底：返回中文维基搜索链接。"""
        return "https://warframe.huijiwiki.com/w/index.php?search=" + quote(query)
