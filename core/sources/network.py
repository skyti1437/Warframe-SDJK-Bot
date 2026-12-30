"""校验用户配置的目标、固定已验证地址并管理 TLS 连接。仅允许已声明的重定向策略。"""

from __future__ import annotations

import asyncio
import os
import threading
from contextlib import asynccontextmanager
from enum import Enum
from urllib.parse import urlsplit

from .. import source_network
from ..logging_compat import redact_httpcore_trace

from .endpoints import DEFAULT_DE_WORLDSTATE


try:  # 缺依赖时保持模块可导入（离线工具/测试），实例化时再给出明确提示
    import httpx
    import anyio
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]
    anyio = None


def public_ip_address(ip: str) -> bool:
    import ipaddress

    try:
        if "%" in ip:
            return False
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return (
        address.is_global
        and not address.is_private
        and not address.is_reserved
        and not address.is_multicast
        and not address.is_link_local
        and not getattr(address, "is_site_local", False)
        and getattr(address, "sixtofour", None) is None
        and not address.is_loopback
        and not address.is_unspecified
    )


async def resolve_public_url(url: str) -> tuple[str, tuple[str, ...]]:
    """校验自填地址；返回拒绝原因及同一次解析得到的公网 IP 元组。

    只收 http(s)；拒绝带账号密码的地址；IP 直写或 DNS 解析结果落在私网 / 回环 / 链路本地 /
    保留 / 组播段的一律拒绝（任一解析结果命中即拒）。下载方必须连接返回的 IP，
    不得再次按域名连接。
    """
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    try:
        u = urlsplit(str(url or ""))
        port = u.port
    except ValueError:
        return "地址格式不对", ()
    if u.scheme not in ("http", "https") or not u.hostname:
        return "只支持 http(s) 地址", ()
    if u.username is not None or u.password is not None:
        return "地址里不能带账号密码", ()

    host = u.hostname
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(
                host, port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM
            )
        except (OSError, UnicodeError, ValueError):
            return "域名解析失败", ()
        ips = [i[4][0] for i in infos]
        if source_network.synthetic_only(ips):
            return source_network.SYNTHETIC_DNS, ()
    if not ips or not all(public_ip_address(ip) for ip in ips):
        return "地址指向内网 / 本机（如确需使用内网镜像，在配置里开启 allow_private_urls）", ()
    return "", tuple(dict.fromkeys(ips))


async def private_url_reason(url: str) -> str:
    """配置保存前的地址预检；实际请求使用公网传输固定目标。"""
    reason, _ = await resolve_public_url(url)
    return reason


def official_asset_proxy_transport(proxy: str):
    """仅供已逐跳校验的官方资产源使用。目标域名交给显式代理解析。"""
    try:
        target = httpx.Proxy(proxy)
        if target.url.scheme not in {"http", "https", "socks5", "socks5h"}:
            raise ValueError
        return httpx.AsyncHTTPTransport(proxy=target, trust_env=False, verify=True)
    except (ValueError, ImportError, httpx.InvalidURL):
        # 代理配置可能带认证信息，不能让其出现在任务回执或日志中。
        raise httpx.ProxyError("官方资产代理配置无效") from None


def _order_pinned_ips(ips: tuple[str, ...], *, prefer_v6: bool = False) -> tuple[str, ...]:
    """双栈域名默认优先尝试首个已校验 IPv4，建连失败时仅回退首个已校验 IPv6（不重解析 DNS）；可按上次连通协议族保持优先。"""
    v4 = next((ip for ip in ips if ":" not in ip), None)
    v6 = next((ip for ip in ips if ":" in ip), None)
    if v4 and v6:
        return (v6, v4) if prefer_v6 else (v4, v6)
    return (ips[0],)


class PublicURLRejected(httpx.RequestError if httpx is not None else RuntimeError):
    """地址未通过公网检查，尚未尝试连接。"""


_SSL_LOCK = threading.Lock()
_SSL_CONTEXTS = {}


def _ssl_policy(trust_env):
    return (os.getenv("SSL_CERT_FILE"), os.getenv("SSL_CERT_DIR")) if trust_env else ()


def _get_ssl_context(trust_env=True):
    with _SSL_LOCK:
        policy = _ssl_policy(trust_env)
        current = _SSL_CONTEXTS.get(trust_env)
        if not current or current[0] != policy:
            context = httpx.create_ssl_context(verify=True, trust_env=trust_env)
            _SSL_CONTEXTS[trust_env] = (policy, context)
            return context
        return current[1]


def _clear_ssl_contexts():
    with _SSL_LOCK:
        _SSL_CONTEXTS.clear()


async def _public_ssl_context():
    current = _SSL_CONTEXTS.get(True)
    if current and current[0] == _ssl_policy(True):
        return current[1]
    return await asyncio.to_thread(_get_ssl_context)


def public_url_transport(
    proxy: str | None = None,
    *,
    network_backend=None,
    ssl_context=None,
    dns_timeout: float = 8.0,
    resolver=None,
    bearer_token="",
    builtin_proxy_dns: bool = False,
    de_prefer_ipv6: bool = False,
):
    """公网直链传输：HTTPX 保留域名语义，HTTPcore 仅连接已校验 IP。

    只用公开 transport/pool/backend 接口；后端注入供离线协议测试，不参与面板配置。
    池按原域名隔离，代理的 CONNECT / SOCKS 目标也固定，TLS 始终校验原域名。
    """
    import httpcore
    from urllib.request import getproxies, proxy_bypass

    # 不能让 AsyncClient 的环境代理 mount 绕过此传输；在这里选择环境代理。
    environment = getproxies() if proxy is None else {}
    core_errors = (
        httpcore.TimeoutException,
        httpcore.NetworkError,
        httpcore.ProtocolError,
        httpcore.ProxyError,
        httpcore.UnsupportedProtocol,
    )

    def mapped(exc, request):
        kind = getattr(httpx, type(exc).__name__, httpx.TransportError)
        return kind(str(exc), request=request)

    class Stream(httpcore.AsyncNetworkStream):
        def __init__(self, stream, tls_names):
            self.stream, self.tls_names = stream, list(tls_names)

        async def read(self, max_bytes, timeout=None):
            return await self.stream.read(max_bytes, timeout)

        async def write(self, buffer, timeout=None):
            await self.stream.write(buffer, timeout)

        async def aclose(self):
            await self.stream.aclose()

        def get_extra_info(self, info):
            return self.stream.get_extra_info(info)

        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            if not self.tls_names:
                raise httpcore.ConnectError("公网连接出现额外 TLS 层")
            hostname = self.tls_names.pop(0)
            stream = await self.stream.start_tls(ssl_context, hostname, timeout)
            return Stream(stream, self.tls_names)

    class Backend(httpcore.AsyncNetworkBackend):
        def __init__(self, tls_names):
            self.base = network_backend or httpcore.AnyIOBackend()
            self.tls_names = tls_names

        async def connect_tcp(
            self, host, port, timeout=None, local_address=None, socket_options=None
        ):
            stream = await self.base.connect_tcp(
                host,
                port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )
            return Stream(stream, self.tls_names)

        async def sleep(self, seconds):
            await self.base.sleep(seconds)

    class Body(httpx.AsyncByteStream):
        def __init__(self, stream, request):
            self.stream, self.request = stream, request

        async def __aiter__(self):
            try:
                async for chunk in self.stream:
                    yield chunk
            except core_errors as exc:
                raise mapped(exc, self.request) from exc

        async def aclose(self):
            await self.stream.aclose()

    class Transport(httpx.AsyncBaseTransport):
        def __init__(self):
            self.pools = {}
            self.connecting = set()
            self.closed = False
            self._preferred_family: dict[tuple[str, int | None], int] = {}
            self._default_family = 4

        async def handle_async_request(self, request):
            if self.closed:
                raise httpx.RequestError("公网传输已关闭", request=request)
            task = asyncio.create_task(self._request(request))
            self.connecting.add(task)
            try:
                return await task
            finally:
                self.connecting.discard(task)

        async def _request(self, request):
            connect_timeout = request.extensions.get("timeout", {}).get("connect")
            limit = dns_timeout if connect_timeout is None else min(dns_timeout, connect_timeout)
            try:
                reason, ips = await asyncio.wait_for(
                    (resolver or resolve_public_url)(str(request.url)), timeout=limit
                )
            except asyncio.TimeoutError:
                raise httpx.ConnectTimeout("公网地址解析超时", request=request) from None
            may_delegate = (
                reason == source_network.SYNTHETIC_DNS
                and builtin_proxy_dns is True
                and not bearer_token
                and source_network.fixed_source(request)
            )
            if reason and not may_delegate:
                raise PublicURLRejected(reason, request=request)
            selected = proxy
            if selected is None and not proxy_bypass(request.url.netloc.decode("ascii")):
                selected = environment.get(request.url.scheme) or environment.get("all")
                if may_delegate and not selected:
                    selected = source_network.system_https_proxy(environment, request.url.host)
            parsed_proxy = httpx.Proxy(selected) if selected else None
            if may_delegate:
                if not source_network.local_proxy(parsed_proxy):
                    raise PublicURLRejected(reason, request=request)
                ips = (request.url.host,)
            # 仅尝试本次单次解析且全部通过公网校验的地址；直连双栈默认优先 IPv4，建连切换后保持连通协议族，失败时仍可回退另一族。
            host_key = (request.url.host, request.url.port)
            # 仅对官方世界状态直连覆盖顺序，避免影响同域其他路径和重定向目标。
            de_v6 = (
                de_prefer_ipv6 is True
                and parsed_proxy is None
                and request.method in ("GET", "HEAD")
                and str(request.url) == DEFAULT_DE_WORLDSTATE
            )
            prefer_v6 = de_v6 or self._preferred_family.get(host_key, self._default_family) == 6
            candidates = (ips[0],) if parsed_proxy else _order_pinned_ips(ips, prefer_v6=prefer_v6)
            headers = [(k, v) for k, v in request.headers.raw if k.lower() != b"host"]
            if bearer_token:
                headers.append((b"Authorization", ("Bearer " + bearer_token).encode("ascii")))
            headers.append((b"Host", request.headers["Host"].encode("ascii")))
            base_extensions = dict(request.extensions)
            base_extensions.pop("sni_hostname", None)  # 两层代理 TLS 由 Stream 分别处理。
            base_extensions.setdefault("trace", redact_httpcore_trace)
            response = None
            fallback_403 = None
            context = ssl_context if ssl_context is not None else await _public_ssl_context()
            for idx, ip in enumerate(candidates):
                key = (request.url.scheme, request.url.host, request.url.port, ip, selected)
                pool = self.pools.get(key)
                if pool is None:
                    names = []
                    if parsed_proxy and parsed_proxy.url.scheme == "https":
                        names.append(parsed_proxy.url.host)
                    if request.url.scheme == "https":
                        names.append(request.url.host)
                    opts = dict(
                        ssl_context=context,
                        network_backend=Backend(names),
                        http2=False,
                        max_keepalive_connections=0,
                    )
                    if parsed_proxy:
                        pu = parsed_proxy.url
                        opts.update(
                            proxy_url=httpcore.URL(
                                scheme=pu.raw_scheme,
                                host=pu.raw_host,
                                port=pu.port,
                                target=pu.raw_path,
                            ),
                            proxy_auth=parsed_proxy.raw_auth,
                        )
                        if pu.scheme in ("http", "https"):
                            pool = httpcore.AsyncHTTPProxy(
                                **opts,
                                proxy_headers=parsed_proxy.headers.raw,
                                proxy_ssl_context=parsed_proxy.ssl_context,
                            )
                        elif pu.scheme in ("socks5", "socks5h"):
                            pool = httpcore.AsyncSOCKSProxy(**opts)
                        else:
                            raise httpx.ProxyError("不支持的公网下载代理类型", request=request)
                    else:
                        pool = httpcore.AsyncConnectionPool(**opts)
                    self.pools[key] = pool
                # HTTPcore 1.x 的代理 authority 不自动括 IPv6；仅代理的远端目标需括号。
                host = ip
                if parsed_proxy and parsed_proxy.url.scheme in ("http", "https") and ":" in ip:
                    host = f"[{ip}]"
                extensions = dict(base_extensions)
                if idx + 1 < len(candidates):
                    t = dict(extensions.get("timeout") or {})
                    cur_connect = t.get("connect")
                    t["connect"] = 2.0 if cur_connect is None else min(cur_connect, 2.0)
                    extensions["timeout"] = t
                req = httpcore.Request(
                    method=request.method,
                    url=httpcore.URL(
                        scheme=request.url.raw_scheme,
                        host=host.encode("ascii"),
                        port=request.url.port,
                        target=request.url.raw_path,
                    ),
                    headers=headers,
                    content=request.stream,
                    extensions=extensions,
                )
                try:
                    response = await pool.handle_async_request(req)
                    if (
                        response.status == 403
                        and request.method in ("GET", "HEAD")
                        and idx + 1 < len(candidates)
                    ):
                        fallback_403 = response
                        continue
                    if fallback_403 is not None:
                        await fallback_403.aclose()
                        fallback_403 = None
                    if (
                        not de_v6
                        and not parsed_proxy
                        and len(candidates) > 1
                        and response.status != 403
                    ):
                        family = 6 if ":" in ip else 4
                        if (
                            host_key not in self._preferred_family
                            and len(self._preferred_family) >= 64
                        ):
                            self._preferred_family.pop(next(iter(self._preferred_family)), None)
                        self._preferred_family[host_key] = family
                        if idx > 0:
                            self._default_family = family
                    break
                except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                    if idx + 1 < len(candidates):
                        continue
                    if fallback_403 is not None:
                        response = fallback_403
                        fallback_403 = None
                        break
                    raise mapped(exc, request) from exc
                except core_errors as exc:
                    if fallback_403 is not None:
                        await fallback_403.aclose()
                    raise mapped(exc, request) from exc
            extensions = response.extensions
            if de_v6:
                # 面板探测仅报告实际尝试的地址族，不返回解析出的 IP。
                extensions = dict(
                    extensions,
                    de_ip_families=[6 if ":" in addr else 4 for addr in candidates[: idx + 1]],
                )
            return httpx.Response(
                response.status,
                headers=response.headers,
                stream=Body(response.stream, request),
                extensions=extensions,
            )

        async def aclose(self):
            self.closed = True
            connecting = tuple(self.connecting)
            for task in connecting:
                task.cancel()
            await asyncio.gather(*connecting, return_exceptions=True)
            for pool in self.pools.values():
                await pool.aclose()

    return Transport()


font_url_transport = public_url_transport


class _SourcePolicy(Enum):
    PUBLIC_REDIRECTS = 1
    PUBLIC_NO_REDIRECTS = 2
    PRIVATE_MIRROR_NO_REDIRECTS = 3


class _SourceHTTPClient(httpx.AsyncClient if httpx else object):
    """按请求的来源策略选传输，控制端与其它共享客户端调用沿用普通连接。"""

    def __init__(self, *, public_client, **options):
        super().__init__(**options)
        self._public_client = public_client

    @asynccontextmanager
    async def stream(self, method, url, **options):
        extensions = dict(options.get("extensions") or {})
        policy = extensions.pop("source_policy", None)
        options["extensions"] = extensions
        if policy is not None and policy is not _SourcePolicy.PRIVATE_MIRROR_NO_REDIRECTS:
            async with (
                self._public_client() as client,
                client.stream(method, url, **options) as response,
            ):
                yield response
        else:
            async with super().stream(method, url, **options) as response:
                yield response


def _source_policy(*, mirror=False, allow_private=False, redirects=True):
    if mirror and allow_private:
        return _SourcePolicy.PRIVATE_MIRROR_NO_REDIRECTS
    if mirror or not redirects:
        return _SourcePolicy.PUBLIC_NO_REDIRECTS
    return _SourcePolicy.PUBLIC_REDIRECTS


def _source_url(url, policy):
    from ipaddress import ip_address

    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or "@" in parts.netloc
            or "\\" in url
            or any(ord(c) < 32 for c in url)
        ):
            raise ValueError
        target = httpx.URL(url)
    except (ValueError, httpx.InvalidURL):
        raise PublicURLRejected("数据源地址格式或凭据不符合策略") from None
    # 字面地址可在派发前直接拒绝。域名解析和实际建连使用同一次传输校验。
    if policy is not _SourcePolicy.PRIVATE_MIRROR_NO_REDIRECTS:
        try:
            ip_address(target.host)
        except ValueError:
            pass
        else:
            if not public_ip_address(target.host):
                raise PublicURLRejected("数据源地址指向受限网络")
    return target
