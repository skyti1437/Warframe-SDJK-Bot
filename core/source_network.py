# -*- coding: utf-8 -*-
"""针对桌面代理 Fake-IP 基准测试网段的显式、窄范围兼容。

默认关闭；仅当用户显式开启 ``builtin_proxy_dns`` 且请求是发往随包固定匿名 HTTPS 源
的 GET（无鉴权/Cookie、端口 443）时，才允许经本机回环 HTTP/HTTPS 代理以 CONNECT 建连。
"""

from __future__ import annotations

import urllib.request
from ipaddress import IPv4Network, ip_address
from urllib.parse import urlsplit

BENCHMARK = IPv4Network("198.18.0.0/15")
SYNTHETIC_DNS = "域名解析到了基准测试网段，可能正在使用 Fake-IP"


def _bundled_snapshot_targets() -> frozenset[tuple[str | None, str]]:
    from .api_client import (
        COMMUNITY_ACRITHIS_URLS,
        COMMUNITY_FILES,
        COMMUNITY_NATAHGASA_URLS,
        COMMUNITY_VALENCE_URLS,
        _REPO_SLUG,
    )

    urls: list[str] = [
        *COMMUNITY_VALENCE_URLS,
        *COMMUNITY_ACRITHIS_URLS,
        *COMMUNITY_NATAHGASA_URLS,
    ]
    for name, _label in COMMUNITY_FILES:
        urls.extend(
            (
                f"https://raw.githubusercontent.com/{_REPO_SLUG}/bot-data/{name}",
                f"https://cdn.jsdelivr.net/gh/{_REPO_SLUG}@bot-data/{name}",
                f"https://gcore.jsdelivr.net/gh/{_REPO_SLUG}@bot-data/{name}",
            )
        )
    return frozenset((urlsplit(url).hostname, urlsplit(url).path) for url in urls)


_SNAPSHOTS: frozenset[tuple[str | None, str]] | None = None


def _snapshot_targets() -> frozenset[tuple[str | None, str]]:
    global _SNAPSHOTS
    if _SNAPSHOTS is None:
        _SNAPSHOTS = _bundled_snapshot_targets()
    return _SNAPSHOTS


def synthetic_only(ips) -> bool:
    """私网、回环、混合结果或字面 IP 都不符合 Fake-IP 条件。"""
    if not ips:
        return False
    try:
        return all(ip_address(ip) in BENCHMARK for ip in ips)
    except ValueError:
        return False


def system_https_proxy(environment, host: str):
    """macOS 上孤立 NO_PROXY 会遮蔽 getproxies() 里的系统代理；仅在显式允许时兜底。"""
    if set(environment) != {"no"}:
        return None
    read = getattr(urllib.request, "getproxies_macosx_sysconf", None)
    bypass = getattr(urllib.request, "proxy_bypass_macosx_sysconf", None)
    if not read or not bypass:
        return None
    try:
        if not bypass(host):
            return read().get("https")
    except (OSError, ValueError):
        pass
    return None


def local_proxy(proxy) -> bool:
    if proxy is None or proxy.url.scheme not in ("http", "https"):
        return False
    try:
        return ip_address(proxy.url.host).is_loopback
    except ValueError:
        return False


def fixed_source(request) -> bool:
    """仅放行发往随包固定匿名 HTTPS 源的 GET 请求，排除任意镜像与带凭据请求。"""
    url = request.url
    if (
        request.method != "GET"
        or url.scheme != "https"
        or url.port not in (None, 443)
        or url.userinfo
        or request.headers.get("host") != url.host
        or "authorization" in request.headers
        or "cookie" in request.headers
    ):
        return False
    host, path = url.host, url.path
    if (host, path) in _snapshot_targets():
        return True
    if host == "api.warframe.com":
        return path == "/cdn/worldState.php"
    if host == "api.warframestat.us":
        parts = path.split("/", 2)
        return len(parts) >= 2 and parts[1] in ("pc", "ps", "xb", "sw")
    if host == "api.warframe.market":
        return path.startswith(("/v1/", "/v2/"))
    if host == "browse.wf":
        return path == "/sp-incursions.txt" and not url.query
    if host == "oracle.browse.wf":
        return path in ("/bounty-cycle", "/location-bounties") and not url.query
    if host == "riven.market":
        return path == "/_modules/riven/showrivens.php"
    return False
