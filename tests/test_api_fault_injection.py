# -*- coding: utf-8 -*-
"""api_client 上游故障注入测试：python3 tests/test_api_fault_injection.py

模拟上游数据源各类故障（超时 / 断网 / 非标准 JSON / 空数据 / 限速），
验证插件的容错重试、单飞缓存与降级提示是否符合预期。
所有 Mock 只打在系统边界（HTTP 响应），不碰内部实现。
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from source_cases import market_clock  # noqa: E402

import httpx  # noqa: E402

from core.api_client import (
    WarframeAPIError,
    WarframeClient,  # noqa: E402
    parse_url_list,
    public_error_text,
    wm_retry_after_seconds,
)

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


class FakeResponse(httpx.Response):
    def __init__(self, status: int = 200, payload=None, bad_json: bool = False):
        super().__init__(
            status, content=b"<html>503</html>" if bad_json else json.dumps(payload).encode()
        )


def mock_get(client, handler):
    client.get = handler

    @asynccontextmanager
    async def stream(method, url, **kwargs):
        response = await client.get(url, **kwargs)
        response.request = httpx.Request(method, url)
        yield response

    client.stream = stream


def make_client(**kw) -> WarframeClient:
    return WarframeClient(flare_enabled=False, **kw)


# ---------------------------------------------------------------- 1. 超时
async def t_timeout():
    calls = {"n": 0}

    async def boom(*a, **k):
        calls["n"] += 1
        raise httpx.ReadTimeout("read timed out")

    c = make_client()
    mock_get(c._http, boom)
    try:
        await c._fetch_json("https://x.test/ws", ttl=30, retries=2)
        check("超时最终抛 WarframeAPIError", False, "未抛出")
    except WarframeAPIError as e:
        check("超时最终抛 WarframeAPIError", True)
        check("超时错误信息可读（含 URL）", "x.test" in str(e), str(e))
    except Exception as e:
        check("超时最终抛 WarframeAPIError", False, f"抛出其他异常: {type(e).__name__}")
    check("超时按 retries=2 共尝试 3 次", calls["n"] == 3, f"实际 {calls['n']}")
    await c.close()


# ---------------------------------------------------------------- 2. 断网
async def t_connect_error():
    async def boom(*a, **k):
        raise httpx.ConnectError("connection refused")

    c = make_client()
    mock_get(c._http, boom)
    try:
        await c._fetch_json("https://x.test/ws", ttl=30, retries=1)
        check("断网最终抛 WarframeAPIError", False, "未抛出")
    except WarframeAPIError as e:
        check("断网最终抛 WarframeAPIError", True)
        check("断网不泄露内部栈（仅外层包装信息）", "Traceback" not in str(e), str(e))
    await c.close()


# ---------------------------------------------------------------- 3. 非标准 JSON
async def t_bad_json():
    calls = {"n": 0}

    async def bad(*a, **k):
        calls["n"] += 1
        return FakeResponse(200, bad_json=True)

    c = make_client()
    mock_get(c._http, bad)
    try:
        await c._fetch_json("https://x.test/ws", ttl=30, retries=2)
        check("非标准 JSON 最终抛 WarframeAPIError", False, "未抛出")
    except WarframeAPIError:
        check("非标准 JSON 最终抛 WarframeAPIError", True)
    check("非标准 JSON 也走重试（3 次）", calls["n"] == 3, f"实际 {calls['n']}")
    await c.close()


# ---------------------------------------------------------------- 4. 404 不重试
async def t_404_no_retry():
    calls = {"n": 0}

    async def nf(*a, **k):
        calls["n"] += 1
        return FakeResponse(404)

    c = make_client()
    mock_get(c._http, nf)
    try:
        await c._fetch_json("https://x.test/gone", ttl=30, retries=2)
        check("404 抛 WarframeAPIError", False, "未抛出")
    except WarframeAPIError as e:
        check("404 抛 WarframeAPIError", True)
        check("404 提示「接口不存在」", "不存在" in str(e), str(e))
    check("404 不重试（1 次即失败）", calls["n"] == 1, f"实际 {calls['n']}")
    await c.close()


# ---------------------------------------------------------------- 5. 429 退避后成功
async def t_429_then_ok():
    calls = {"n": 0}

    async def limited(*a, **k):
        calls["n"] += 1
        if calls["n"] <= 2:
            return FakeResponse(429)
        return FakeResponse(200, payload={"ok": True})

    c = make_client()
    mock_get(c._http, limited)
    data = await c._fetch_json("https://x.test/wm", ttl=30, retries=2)
    check("429×2 后成功返回数据", data == {"ok": True}, str(data))
    check("429 路径共尝试 3 次", calls["n"] == 3, f"实际 {calls['n']}")
    await c.close()


# ---------------------------------------------------------------- 6. 空数据降级
def community_payload(**overrides):
    from datetime import datetime, timezone

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "fissures": [],
        "sortie": {},
        "nightwave": {},
        "voidTrader": {"activation": "2026-01-01T00:00:00Z", "expiry": "2026-01-04T00:00:00Z"},
        "constructionProgress": {"fomorianProgress": 0, "razorbackProgress": 0},
        **overrides,
    }


async def t_empty_data():
    async def empty_dict(*a, **k):
        return FakeResponse(200, payload={})

    c = make_client()
    mock_get(c._http, empty_dict)
    try:
        await c._de_bundle()
        check("DE 源返回空 dict → 抛降级提示", False, "未抛出")
    except WarframeAPIError as e:
        check("DE 源返回空 dict → 抛降级提示", "稍后重试" in str(e), str(e))

    c2 = make_client(worldsource="warframestat")

    async def empty_fissures(*a, **k):
        return FakeResponse(200, payload=community_payload())

    mock_get(c2._http, empty_fissures)
    data = await c2.worldstate("pc", "fissures")
    check("warframestat 有效整包的空裂隙列表保留来源", data == [] and "warframestat" in data.source)
    await c.close()
    await c2.close()


async def t_community_contract_guard():
    from unittest.mock import AsyncMock, patch
    from core import i18n
    from core.api_client import _WORLDSTATE_BUNDLE_SECTIONS

    for fault in ("timeout", "network", "timestamp", "missing"):
        client = make_client(worldsource="warframestat")
        calls = []

        async def respond(url, **kwargs):
            calls.append((url, kwargs["params"]["language"]))
            if not url.endswith("/pc"):
                return FakeResponse(200, payload={"raw": True})
            if fault == "timeout":
                raise httpx.ReadTimeout("fixture")
            if fault == "network":
                raise httpx.ConnectError("fixture")
            return FakeResponse(
                200,
                payload=community_payload(timestamp="2000-01-01T00:00:00Z")
                if fault == "timestamp"
                else community_payload(),
            )

        mock_get(client.http, respond)
        try:
            with patch("core.api_client.asyncio.sleep", new=AsyncMock()):
                sections = _WORLDSTATE_BUNDLE_SECTIONS if fault != "missing" else ("calendar",)
                for endpoint in sections:
                    try:
                        await client.worldstate("pc", endpoint)
                    except WarframeAPIError as exc:
                        assert endpoint in str(exc)
                        if fault == "missing":
                            assert "未提供" in str(exc)
                        else:
                            assert "整包不可用" in str(exc) and exc.__cause__ is not None
                    else:
                        raise AssertionError((fault, endpoint))
            check(
                f"社区整包 {fault} 时契约栏目只请求整包",
                bool(calls) and all(url.endswith("/pc") and lang == "zh" for url, lang in calls),
            )
            calls.clear()
            for lang in ("zh", "en"):
                with i18n.use_lang(lang):
                    assert await client.steel_path("pc") == {"raw": True}
            check(
                "社区扩展端点直接使用 zh/en 参数",
                calls
                == [(f"{client.worldstate_base}/pc/steelPath", lang) for lang in ("zh", "en")],
            )
        finally:
            await client.close()


# ---------------------------------------------------------------- 7. 并发单飞：失败也共享
async def t_singleflight_failure():
    calls = {"n": 0}
    fetching, joined = asyncio.Event(), asyncio.Event()
    followers = 0

    async def boom(*a, **k):
        fetching.set()
        await asyncio.wait_for(joined.wait(), 10)
        calls["n"] += 1
        raise httpx.ConnectError("down")

    c = make_client()
    mock_get(c._http, boom)
    get_or_fetch = c.cache.get_or_fetch

    async def observe(key, *args, **kwargs):
        nonlocal followers
        if key in c.cache._inflight:
            followers += 1
            if followers == 9:
                joined.set()
        return await get_or_fetch(key, *args, **kwargs)

    c.cache.get_or_fetch = observe

    def request():
        return c._fetch_json("https://x.test/ws", ttl=30, retries=0)

    first = asyncio.create_task(request())
    await asyncio.wait_for(fetching.wait(), 10)
    results = await asyncio.gather(first, *(request() for _ in range(9)), return_exceptions=True)
    assert joined.is_set() and followers == 9
    check(
        "10 并发失败全部拿到 WarframeAPIError",
        all(isinstance(r, WarframeAPIError) for r in results),
        str([type(r).__name__ for r in results]),
    )
    check("10 并发只回源 1 次（单飞）", calls["n"] == 1, f"实际 {calls['n']}")
    # 错误不缓存：稍后再调应重新回源
    try:
        await c._fetch_json("https://x.test/ws", ttl=30, retries=0)
    except WarframeAPIError:
        pass
    check("失败不缓存（再次调用重新回源）", calls["n"] == 2, f"实际 {calls['n']}")
    await c.close()


# ---------------------------------------------------------------- 8. 缓存命中：成功后不重复回源
async def t_cache_hit():
    calls = {"n": 0}

    async def ok(*a, **k):
        calls["n"] += 1
        return FakeResponse(200, payload={"v": 1})

    c = make_client()
    mock_get(c._http, ok)
    a = await c._fetch_json("https://x.test/cache", ttl=30)
    b = await c._fetch_json("https://x.test/cache", ttl=30)
    check("TTL 内第二次走缓存", calls["n"] == 1 and a == b, f"calls={calls['n']}")
    await c.close()


# ---------------------------------------------------------------- 9. 会话生命周期
async def t_close():
    c = make_client()
    check("初始会话未关闭", not c._http.is_closed)
    await c.close()
    check("close() 后会话关闭", c._http.is_closed)
    await c.close()  # 二次 close 不应抛
    check("close() 幂等（二次调用不抛）", True)


# ---------------------------------------------------------------- 9.5 单飞失败无 asyncio 警告（BUG-1 回归）
async def t_future_exception_consumed():
    """BUG-1：单飞失败后 GC 不应打印 "Future exception was never retrieved"。"""
    import gc

    captured: list[dict] = []
    loop = asyncio.get_running_loop()
    old = loop.get_exception_handler()
    loop.set_exception_handler(lambda l, ctx: captured.append(ctx))
    try:
        c = make_client()

        async def boom(*a, **k):
            await asyncio.sleep(0)
            raise httpx.ConnectError("down")

        mock_get(c._http, boom)
        try:
            await c._fetch_json("https://x.test/fut", ttl=30, retries=0)
        except WarframeAPIError:
            pass
        await c.close()
        for _ in range(3):  # 让 GC 有机会回收 future 并触发 handler
            gc.collect()
            await asyncio.sleep(0)
        hits = [x for x in captured if "never retrieved" in str(x.get("message", ""))]
        check("单飞失败无 never-retrieved 警告（BUG-1 回归）", not hits, str(hits[:1]))
    finally:
        loop.set_exception_handler(old)


# ---------------------------------------------------------------- 10. 配置项 parse_url_list 边界
def t_parse_url_list():
    check("空字符串 → 空列表", parse_url_list("") == [])
    check("None → 空列表", parse_url_list(None) == [])
    check(
        "逗号分隔",
        parse_url_list("http://a:1/v1, http://b:2/v1") == ["http://a:1/v1", "http://b:2/v1"],
    )
    check(
        "换行分隔",
        parse_url_list("http://a:1/v1\nhttp://b:2/v1") == ["http://a:1/v1", "http://b:2/v1"],
    )
    check("缺 /v1 自动补", parse_url_list("http://a:8191") == ["http://a:8191/v1"])
    check(
        "非 http 内容被丢弃",
        parse_url_list("not-a-url, ftp://x") == [],
        str(parse_url_list("not-a-url, ftp://x")),
    )
    check("去重", parse_url_list("http://a/v1, http://a/v1") == ["http://a/v1"])
    check("尾部斜杠归一", parse_url_list("http://a:8191/v1/") == ["http://a:8191/v1"])
    check("超长输入不崩", parse_url_list("http://a/" + "x" * 100000)[0].endswith("/v1"))


# ------------------------------------------- WM 上游抖动重试节奏（2026-10-26）
async def t_wm_retry_pacing():
    """WM 与别的数据源**不能**共用一套重试节奏（线上实测 2026-10-26）：

    * WM 的 429 是「约 90 s 窗口约 8 次」的**整窗**封禁 ⇒ 1.2 s 级重试必然再吃一次 429，
      只会把窗口拖长。⇒ WM 侧 429 **不重试**，直接抛可执行提示。
    * WM 超时/5xx 实测会持续 45–120 s ⇒ 退避必须逐次拉长（否则三次尝试全落在同一个坏窗口）。
    """
    # ① WM 429：一次就抛，且给的是可执行提示（不是「HTTP 429」这种术语）
    calls = {"n": 0}

    async def always_429(*a, **k):
        calls["n"] += 1
        return FakeResponse(429)

    c = make_client()
    mock_get(c._http, always_429)
    try:
        await c._fetch_json("https://x.test/wm429", ttl=30, retries=2, wm_rate_limit=True)
        check("WM 429 抛出", False, "未抛出")
    except WarframeAPIError as e:
        check("WM 429 抛出", True)
        check("WM 429 用可执行提示", str(e) == WarframeClient.WM_RATE_LIMIT_HINT, str(e))
        check("WM 429 不重试（只打 1 次）", calls["n"] == 1, f"实际 {calls['n']}")
    await c.close()

    # ② 非 WM 源（如社区快照镜像）的 429 仍保留原重试：它们恢复比 WM 快
    calls2 = {"n": 0}

    async def raw_429(*a, **k):
        calls2["n"] += 1
        return FakeResponse(429)

    c2 = make_client()
    mock_get(c2._http, raw_429)
    try:
        await c2._fetch_json("https://x.test/raw429", ttl=30, retries=2)
        check("非 WM 429 抛出", False, "未抛出")
    except WarframeAPIError:
        check("非 WM 429 仍重试（共 3 次）", calls2["n"] == 3, f"实际 {calls2['n']}")
    await c2.close()

    # ③ WM 超时：退避逐次拉长（测试里把常量压到 0.01 s，只验次数与口径）
    calls3 = {"n": 0}

    async def boom(*a, **k):
        calls3["n"] += 1
        raise httpx.ReadTimeout("read timed out")

    c3 = make_client()
    c3.WM_RETRY_BACKOFF_S = 0.01
    mock_get(c3._http, boom)
    try:
        await c3._fetch_json("https://x.test/wmto", ttl=30, retries=2, wm_rate_limit=True)
        check("WM 超时抛出", False, "未抛出")
    except WarframeAPIError as e:
        check("WM 超时抛出", True)
        check("WM 超时重试 3 次", calls3["n"] == 3, f"实际 {calls3['n']}")
        check("WM 超时提示可执行", "重发一次" in public_error_text(e), public_error_text(e))
    await c3.close()


# ---------------------------------------------------------------- 报错脱敏（2026-10-10 L2）
def t_public_error_text():
    """发到群里的报错不得带上游 URL / 内网地址 / httpx 原文，但要说清是哪个数据源。"""
    cases = [
        (
            "请求失败（https://api.warframe.market/v2/orders/item/x?a=1）："
            "All connection attempts failed",
            "warframe.market 暂时不可用（连接或响应异常），请稍后重发一次",
        ),
        (
            "接口不存在或暂未开放：https://api.warframestat.us/pc/steelPath",
            "warframestat.us 接口不存在或暂未开放，请稍后再试",
        ),
        (
            "FlareSolverr 不可用/求解失败（[Errno 111] Connect call failed "
            "('172.17.0.1', 8191)；http://172.17.0.1:8191/v1）",
            "FlareSolverr（CF 绕过代理） 暂时不可用（连接或响应异常），请稍后重发一次",
        ),
        (
            "DE 紫卡周报拉取失败：Client error '403 Forbidden' for url "
            "'https://www-static.warframe.com/repos/weeklyRivensPC.json'",
            "DE 官方紫卡周报 拒绝访问（HTTP 403），请联系管理员检查数据源连接",
        ),
        (
            "WM v2 接口错误：{'detail': 'x'}",
            "warframe.market 暂时不可用（连接或响应异常），请稍后重发一次",
        ),
        (
            "请求失败（https://api.warframe.com/cdn/worldState.php）："
            "Client error '403 Forbidden' for url 'https://api.warframe.com/cdn/worldState.php'",
            "DE 官方接口 拒绝访问（HTTP 403），请联系管理员检查数据源连接",
        ),
        (
            "请求失败（https://api.warframe.com/cdn/worldState.php）：ReadTimeout",
            "DE 官方接口 请求超时，请稍后重发一次",
        ),
        (
            "请求失败（https://api.warframe.com/cdn/worldState.php）：Server error '503 Service Unavailable'",
            "DE 官方接口 服务异常（HTTP 503），请稍后重发一次",
        ),
        (
            "请求失败（https://api.warframe.com/cdn/worldState.php）：HTTP 429",
            "DE 官方接口 请求受限（HTTP 429），请稍后再试",
        ),
        # 插件自己写的降级提示：原样保留（不该被糊成通用句）
        ("warframe.market 限速（HTTP 429）", "warframe.market 限速（HTTP 429）"),
        (
            "FlareSolverr 已在配置里关闭（「启用 CF 绕过代理」= 否）",
            "FlareSolverr 已在配置里关闭（「启用 CF 绕过代理」= 否）",
        ),
        # 兜底：未知文本里混进的 URL / IP:端口 也要去掉
        ("奇怪错误 http://10.0.0.5:9000/x 与 192.168.1.2:80", "奇怪错误 上游接口 与 内部地址"),
    ]
    for raw, want in cases:
        got = public_error_text(WarframeAPIError(raw))
        check(f"脱敏：{raw[:24]}…", got == want, got)
        check(
            f"脱敏无 URL/IP：{raw[:24]}…",
            "http" not in got and "172.17" not in got and "8191" not in got,
            got,
        )
    from core.i18n import use_lang

    for lang in ("zh", "en", "zh-tw"):
        with use_lang(lang):
            text = public_error_text(
                RuntimeError("credential=TOKEN_FIXTURE user=USER_FIXTURE path=runtime-fixture.txt")
            )
            check(
                f"{lang} 未知异常使用安全默认提示",
                bool(text) and "FIXTURE" not in text and "runtime-fixture.txt" not in text,
            )


class VirtualWMClock:
    def __init__(self):
        import time

        self.value = time.monotonic()

    def monotonic(self):
        return self.value

    async def sleep(self, seconds):
        self.value += max(0.0, seconds)


async def virtual_wm_test(test):
    """让真实WM出口完整运行，同时把多组拍卖的补额等待推进为虚拟时间。"""
    import time
    from types import SimpleNamespace
    from unittest.mock import patch

    clock = VirtualWMClock()
    real_stream = httpx.AsyncClient.stream

    @asynccontextmanager
    async def virtual_http_stream(client, *args, **kwargs):
        try:
            async with real_stream(client, *args, **kwargs) as response:
                yield response
        finally:
            # 假HTTP保留1ms往返耗时，避免连续成功拍卖成为零RTT的15秒边界。
            clock.value += 0.001

    with (
        market_clock(SimpleNamespace(monotonic=clock.monotonic, time=time.time)),
        patch("core.api_client.asyncio.sleep", clock.sleep),
        patch.object(httpx.AsyncClient, "stream", virtual_http_stream),
    ):
        await test()


BOUNTY_GROUPS = {"ZarimanSyndicate": [{"node": "SolNode232", "challenge": "SurvivalChallenge"}]}


async def t_zariman_community_oracle():
    from datetime import datetime, timezone
    from unittest.mock import patch

    now = 1_800_000_000

    def stamp(seconds):
        return datetime.fromtimestamp(now + seconds, timezone.utc).isoformat()

    community_expiry = stamp(600)
    oracle_expiry = stamp(627.125)
    oracle = {
        "zarimanFaction": " fc_corpus ",
        "expiry": (now + 627) * 1000 + 125,
        "bounties": BOUNTY_GROUPS,
    }
    cases = (
        ("社区主源同窗口", "warframestat", community_expiry, oracle, True),
        ("DE 后备社区同窗口", "de", community_expiry, oracle, True),
        ("社区到期缺失", "warframestat", None, oracle, True),
        ("社区到期为空", "warframestat", "", oracle, True),
        ("窗口偏差恰好 180 秒", "warframestat", stamp(447.125), oracle, True),
        ("Oracle 超时", "warframestat", community_expiry, None, False),
        ("Oracle 空结果", "warframestat", community_expiry, {}, False),
        (
            "Oracle 未知派系",
            "warframestat",
            community_expiry,
            dict(oracle, zarimanFaction="FC_INFESTATION"),
            False,
        ),
        ("Oracle 到期无效", "warframestat", community_expiry, dict(oracle, expiry="bad"), False),
        ("Oracle 已到期", "warframestat", community_expiry, dict(oracle, expiry=stamp(0)), False),
        ("窗口偏差 181 秒", "warframestat", stamp(446.125), oracle, False),
        ("社区到期无法解析", "warframestat", "bad", oracle, False),
    )
    for label, source, expiry, oracle_response, corrected in cases:
        zariman = {"state": "grineer", "isCorpus": False, "timeLeft": "社区原倒计时"}
        if expiry is not None:
            zariman["expiry"] = expiry
        payload = community_payload(timestamp=stamp(0), zarimanCycle=zariman)
        calls = []

        def respond(request):
            calls.append((request.url.host, request.url.path))
            if request.url.host == "api.warframe.com":
                return httpx.Response(403)
            if request.url.host == "api.warframestat.us":
                return httpx.Response(200, json=payload)
            assert calls[-1] == ("oracle.browse.wf", "/bounty-cycle")
            if oracle_response is None:
                raise httpx.ReadTimeout("Oracle timeout", request=request)
            return httpx.Response(200, json=oracle_response)

        client = make_client(worldsource=source)
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            with patch("core.api_client.time.time", return_value=now):
                original = await client.worldstate("pc", "zarimanCycle")
                result = await client.cycle("pc", "zariman")
                reread = await client.worldstate("pc", "zarimanCycle")
            expected = dict(original, _name="zariman")
            if corrected:
                expected.update(
                    state="corpus",
                    stateCn="Corpus",
                    isCorpus=True,
                    expiry=oracle_expiry,
                    timeLeft="10m 27s",
                )
            expected_sources = [("api.warframestat.us", "/pc")]
            if source == "de":
                expected_sources.insert(0, ("api.warframe.com", "/cdn/worldState.php"))
            check(label, result == expected and reread == original, repr(result))
            check(
                f"{label}仅通过社区整包和赏金轮换取数",
                calls[: len(expected_sources)] == expected_sources
                and bool(calls[len(expected_sources) :])
                and set(calls[len(expected_sources) :]) == {("oracle.browse.wf", "/bounty-cycle")},
                repr(calls),
            )
        finally:
            await client.close()


async def t_zariman_de_skips_oracle():
    from unittest.mock import patch

    now = 1_800_000_000
    expiry = (now + 600) * 1000
    calls = []

    def respond(request):
        calls.append(request.url.host)
        assert request.url.host == "api.warframe.com"
        return httpx.Response(
            200,
            json={
                "Time": now,
                "SyndicateMissions": [{"Tag": "ZarimanSyndicate", "Seed": 34370, "Expiry": expiry}],
            },
        )

    client = make_client()
    await client._http.aclose()
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with (
            patch("core.api_client.time.time", return_value=now),
            patch.object(client, "bounty_cycle", wraps=client.bounty_cycle) as bounty_cycle,
        ):
            result = await client.cycle("pc", "zariman")
        bounty_cycle.assert_not_called()
        check(
            "DE 官方扎里曼派系由 Seed 算出且不请求 Oracle",
            result.get("state") == "grineer"
            and result.get("_name") == "zariman"
            and "_source" not in result
            and calls == ["api.warframe.com"],
            repr(result),
        )
    finally:
        await client.close()


async def t_bounty_expiry_cache():
    import time
    from unittest.mock import patch
    from datetime import datetime, timezone
    from core import api_client

    start = 1800000000
    now = start
    calls = []
    expiry = [
        str(1000 * (start + 3)),
        datetime.fromtimestamp(start + 6000, timezone.utc).isoformat(),
    ]

    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "rot": str(len(calls)),
                "expiry": expiry[min(len(calls) - 1, 1)],
                "bounties": BOUNTY_GROUPS,
            },
        )

    client = make_client()
    await client._http.aclose()
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with patch.object(api_client.time, "time", side_effect=lambda: now):
            first = await client.bounty_cycle()
            deadline = client.cache._store["oracle:bounty-cycle"][0]
            now += 2
            warm = await client.bounty_cycle()
            check(
                "赏金轮次内热查命中，TTL 按毫秒 expiry 截为 3 秒",
                first == warm and len(calls) == 1 and 0 < deadline - time.monotonic() <= 3,
            )
            now += 2
            new = await client.bounty_cycle()
            ttl = client.cache._store["oracle:bounty-cycle"][0] - time.monotonic()
            check(
                "未满 900 秒已跨轮则重新 HTTP，远期 ISO 截至 900 秒",
                new["rot"] == "2" and len(calls) == 2 and 899 < ttl <= 900,
            )
    finally:
        await client.close()


async def t_bounty_bad_cycle():
    from time import time
    from unittest.mock import AsyncMock

    good = {"expiry": int((time() + 3600) * 1000), "bounties": BOUNTY_GROUPS}
    bad = [
        json.dumps({**good, "rot": 1}),
        '{"expiry":1e309,"bounties":' + json.dumps(BOUNTY_GROUPS) + "}",
        *(
            json.dumps({**good, "expiry": expiry})
            for expiry in (float("nan"), 1e308, -1, 0, "cycle2", None)
        ),
        *(
            json.dumps({**good, "bounties": groups})
            for groups in (
                {},
                [{}],
                {"ZarimanSyndicate": []},
                {"ZarimanSyndicate": [{}]},
                {"ZarimanSyndicate": [{"node": "SolNode232"}]},
            )
        ),
    ]
    c = make_client()
    mock_get(
        c.http,
        AsyncMock(
            side_effect=[
                *(
                    httpx.Response(
                        200, content=body, request=httpx.Request("GET", "https://oracle.test")
                    )
                    for body in bad
                ),
                FakeResponse(payload=good),
            ]
        ),
    )
    try:
        for index, _ in enumerate(bad, 1):
            assert await c.bounty_cycle() == {}
            assert "oracle:bounty-cycle" not in c.cache._store and c.http.get.await_count == index
        assert await c.bounty_cycle() == await c.bounty_cycle() == good
        check(
            "非有限到期时间与残缺赏金轮次均不入缓存，下次有效轮次可立即采用",
            c.http.get.await_count == len(bad) + 1,
        )
    finally:
        await c.close()


async def t_location_bounties():
    import time
    from unittest.mock import patch
    from core import api_client

    client = make_client()
    await client._http.aclose()
    start = now = 1800000000
    path = "/Lotus/Types/Gameplay/Eidolon/Jobs/AttritionBountyLib"
    groups = {"CetusSyndicate": {f"Tent{tag}": [path] for tag in "ABC"}}
    responses = [
        {**groups, "expiry": "invalid"},
        {**groups, "expiry": start * 1000},
        {"expiry": (start + 4) * 1000},
        {"expiry": (start + 4) * 1000, "CetusSyndicate": {"TentA": ["not an asset"]}},
        {**groups, "expiry": (start + 4) * 1000, "SolarisSyndicate": []},
        {**groups, "expiry": (start + 4) * 1000},
        {**groups, "expiry": (start + 3600) * 1000},
    ]
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json=responses[len(calls) - 1])

    client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with (
            patch.object(api_client.time, "time", side_effect=lambda: now),
            patch.object(asyncio, "wait_for", wraps=asyncio.wait_for) as wait_for,
        ):
            key = "oracle:location-bounties"
            for invalid in responses[:5]:
                assert await client.location_bounties() == {}, invalid
                assert key not in client.cache._store
            assert await client.location_bounties() == responses[5]
            assert 0 < client.cache._store[key][0] - time.monotonic() <= 4
            assert await client.location_bounties() == responses[5] and len(calls) == 6
            now += 5
            assert await client.location_bounties() == responses[6]
            assert 899 < client.cache._store[key][0] - time.monotonic() <= 900
            assert all(call.kwargs["timeout"] == 3.5 for call in wait_for.call_args_list)
        check(
            "点位赏金校验、请求头及到期缓存通过",
            len(calls) == 7
            and all(
                str(req.url) == f"{api_client.DEFAULT_ORACLE_BASE}/location-bounties"
                for req in calls
            )
            and all(
                req.headers[k] == v for req in calls for k, v in api_client._ORACLE_HEADERS.items()
            ),
        )
    finally:
        await client.close()


async def t_bounty_baseline_recovery():
    from tempfile import TemporaryDirectory
    from time import time
    from unittest.mock import AsyncMock, Mock
    from core.push import PushDaemon
    from core.store import Subscription, SubscriptionStore

    c = make_client()
    expiry = int((time() + 3600) * 1000)
    first = {"expiry": expiry, "bounties": BOUNTY_GROUPS}
    later = {**first, "expiry": expiry + 900000}
    mock_get(
        c.http,
        AsyncMock(
            side_effect=[
                FakeResponse(payload=first),
                FakeResponse(payload={**later, "bounties": {}}),
                FakeResponse(payload={**later, "expiry": float("inf")}),
                FakeResponse(payload=later),
            ]
        ),
    )
    try:
        with TemporaryDirectory() as tmp:
            store = SubscriptionStore(Path(tmp) / "subs.json")
            await store.add(Subscription("fixture", "pc", "赏金", once=False))
            state = Path(tmp) / "baseline.json"
            send = AsyncMock()
            daemon = PushDaemon(c, store, send, Mock(), state_path=state)
            await daemon.tick()
            assert daemon._last["pc"]["bounty_exp"] == str(expiry)
            baseline = state.read_bytes()
            c.cache.drop_prefix("oracle:bounty-cycle")
            for _ in range(2):
                await daemon.tick()
                assert (
                    daemon._last["pc"]["bounty_exp"] == str(expiry)
                    and state.read_bytes() == baseline
                )
                send.assert_not_awaited()
            await daemon.tick()
            assert json.loads(state.read_bytes())["last"]["pc"]["bounty_exp"] == str(
                later["expiry"]
            )
            send.assert_awaited_once()
    finally:
        await c.close()


async def t_wm_item_rows():
    from time import monotonic
    from unittest.mock import AsyncMock

    good = {
        "id": "mod",
        "slug": "serration",
        "i18n": {"zh-hans": {"name": "膛线"}, "en": None},
        "tags": None,
        "gameRef": None,
    }
    bad_rows = [
        {"id": "other", "slug": 7},
        {"slug": "missing_id"},
        {"id": "missing_slug"},
        None,
        {**good, "i18n": {"en": {"name": 7}}},
        {**good, "tags": [{}]},
    ]
    c = make_client()
    c.WM_MIN_INTERVAL_S = 0
    mock_get(
        c.http,
        AsyncMock(
            side_effect=[
                *(FakeResponse(payload={"data": data}) for data in ({}, [], bad_rows)),
                FakeResponse(payload={"data": [*bad_rows, good]}),
            ]
        ),
    )
    try:
        for _ in range(3):
            try:
                await c.resolve_wm_item("膛线")
            except WarframeAPIError:
                assert not c.cache._store and not c._wm_item_tables
            else:
                raise AssertionError("坏物品整包进入了查价链路")
        item = await c.resolve_wm_item("膛线")
        items = await c.wm_items()
        assert len(items) == 1 and items.by_id["mod"] is item and item["url_name"] == "serration"
        deadline, _ = next(iter(c.cache._store.values()))
        check(
            "膛线与无关坏行共存时仍可热查 serration 24 小时",
            86399 < deadline - monotonic() <= 86400 and c.http.get.await_count == 4,
        )
    finally:
        await c.close()


async def t_wm_set_parts_refresh():
    from unittest.mock import AsyncMock
    from core.i18n import use_lang

    root = {"id": "root", "slug": "test_set"}
    barrel = {"id": "barrel", "slug": "test_barrel"}
    blueprint = {"id": "bp", "slug": "test_blueprint"}
    detail = {**root, "setRoot": True, "setParts": ["bp", "root", "barrel"]}
    for recovered in (True, False):
        calls = []

        async def get(url, **kwargs):
            lang = kwargs["headers"]["language"]
            if url.endswith("/items/test_set"):
                return FakeResponse(payload={"data": detail})
            assert url.endswith("/items")
            calls.append(lang)
            rows = [root, barrel]
            if recovered and calls.count(lang) == 2:
                rows.append(blueprint)
            return FakeResponse(payload={"data": rows})

        c = make_client()
        c.WM_MIN_INTERVAL_S = 0
        mock_get(c.http, AsyncMock(side_effect=get))
        try:
            with use_lang("en"):
                english = await c.wm_items()
            await c.wm_items()
            if recovered:
                parts = await c.wm_set_parts("test_set")
                assert [part["id"] for part in parts] == ["bp", "barrel"]
                assert await c.wm_set_parts("test_set") == parts
            else:
                try:
                    await c.wm_set_parts("test_set")
                except WarframeAPIError as exc:
                    assert "部件表暂不可用" in str(exc) and "1" in str(exc)
                    with use_lang("en"):
                        assert "set parts" in public_error_text(exc)
                else:
                    raise AssertionError("残缺部件表不能当作完整结果返回")
            with use_lang("en"):
                assert await c.wm_items() is english
            check(
                f"套装缺 ID 仅刷新一次且保留其它语言缓存，补全={recovered}",
                calls == ["en", "zh-hans", "zh-hans"],
            )
        finally:
            await c.close()


async def main():
    await t_rank_snapshot_io()
    await t_rank_checkpoint_recovery()
    await t_closing_fences_weekly_disk_write()
    await t_large_json_and_invalid_encoding()
    await t_de_timestamp_formats()
    await t_close_drains_worldstate_workers()
    await t_close_cancels_manual_crawls()
    await t_community_history_is_bounded()
    await t_de_mirror_history_follows_configuration()
    await t_wm_partial_detail_and_riven_table()
    await t_wm_statistics_numeric_fields()
    await t_lich_category_recovers()
    await t_weekly_refresh_preserves_valid_snapshot()
    await t_weekly_concurrent_refresh()
    await t_weekly_fallback_and_completion_clock()
    await t_de_cached_cycle_crosses_phase()
    await t_public_source_transport()
    await t_builtin_public_hops()
    await t_public_source_shutdown()
    await t_httpx_request_log_isolation()
    await t_bounded_json_response()
    await t_zariman_community_oracle()
    await t_zariman_de_skips_oracle()
    await t_bounty_expiry_cache()
    await t_bounty_bad_cycle()
    await t_location_bounties()
    await t_bounty_baseline_recovery()
    await t_wm_item_rows()
    await t_wm_set_parts_refresh()
    await t_data_source_probe()
    await t_wm_bounded_gate()
    await t_wm_origin_normalization()
    await t_wm_waiting_auction_and_http_policy()
    await t_wm_slot_cancellation()
    await t_wm_shared_governor()
    await t_timeout()
    await t_connect_error()
    await t_bad_json()
    await t_404_no_retry()
    await t_429_then_ok()
    await t_empty_data()
    await t_community_contract_guard()
    await t_singleflight_failure()
    await t_cache_hit()
    await t_close()
    await t_future_exception_consumed()
    t_parse_url_list()
    await t_wm_retry_pacing()
    t_public_error_text()
    await t_wm_schema_drift()
    await t_wm_rank_cache_identity()
    await t_loopback_fault_recovery()
    await t_cache_cancellation_recovery()
    await t_close_during_request_wait()
    await t_wm_bad_envelope_cache_recovery()
    await virtual_wm_test(t_wm_v1_content_recovery)
    await virtual_wm_test(t_wm_v1_shared_failure)
    await virtual_wm_test(t_wm_v1_auction_directions)
    await t_wm_auction_failure_boundaries()
    await t_wm_auction_attribute_fallback()
    await t_wm_auction_cooldown()
    await t_de_community_fallback()
    await t_community_sortie_and_assaults()
    await t_cancelled_worldstate_parsing()
    await t_custom_de_generation()
    await t_de_mirror_failover()
    await t_worldstate_failure_messages()
    await virtual_wm_test(t_bad_wm_orders_recover)
    await t_manual_crawl_lifecycle()
    await t_manual_crawl_round_results()
    await t_terminate_closes_admission_before_wait()

    print()
    if FAILED:
        print(f"共 {len(FAILED)} 项失败：{FAILED}")
        sys.exit(1)
    print("api_client 故障注入：全部断言通过")


async def t_wm_rank_cache_identity():
    """真实 httpx 请求构造：等级/平台/语言隔离，等价请求复用且凭据不进键。"""
    seen = []

    def respond(request):
        rank = request.url.params.get("rank")
        seen.append((request.url.path, dict(request.headers)))
        order = {"type": "sell", "platinum": 100 + int(rank or 0), "rank": int(rank or 0)}
        data = {"sell": [order], "buy": []} if rank is not None else [order]
        return httpx.Response(200, json={"data": data})

    c = make_client()
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        low, _ = await c.wm_orders("serration", "pc", rank=0)
        high, _ = await c.wm_orders("serration", "pc", rank=10)
        again, _ = await c.wm_orders("serration", "pc", rank=10)
        check(
            "WM 等级0/10请求分别返回对应挂单", low[0]["mod_rank"] == 0 and high[0]["mod_rank"] == 10
        )
        check("WM 同等级复用缓存", again == high and len(seen) == 2, str(len(seen)))
        await c._wm_v2("/orders/item/serration/top", ttl=60, platform="pc", params={"rank": 10})
        check(
            "WM query 整数/字符串等价值复用且等级不进请求头",
            len(seen) == 2 and all("rank" not in h for _, h in seen),
        )
        await c.wm_orders("serration", "ps4", rank=10)
        c.language = "en"
        await c.wm_orders("serration", "pc", rank=10)
        check("WM 平台与语言分别隔离", len(seen) == 4)
        normal, _ = await c.wm_orders("serration", "pc")
        await c.wm_orders("serration", "pc")
        check(
            "WM 默认订单路径与同请求复用保持",
            normal[0]["mod_rank"] == 0
            and len(seen) == 5
            and seen[-1][0].endswith("/orders/item/serration")
            and "rank" not in seen[-1][1],
        )
        path = "/orders/item/serration/top"
        await c._wm_v2(
            path,
            ttl=60,
            platform="pc",
            params={"rank": 10},
            headers={"Authorization": "Bearer fixture-one", "X-Filter": "a"},
        )
        await c._wm_v2(
            path,
            ttl=60,
            platform="pc",
            params={"rank": "10"},
            headers={"x-filter": "a", "authorization": "Bearer fixture-one"},
        )
        await c._wm_v2(
            path,
            ttl=60,
            platform="pc",
            params={"rank": 10},
            headers={"authorization": "Bearer fixture-two", "X-Filter": "a"},
        )
        check("WM 自定义头顺序/大小写等价复用，值变化隔离", len(seen) == 7)
        check(
            "WM 缓存键不含凭据原文",
            all("fixture-" not in key and "Bearer" not in key for key in c.cache._store),
        )
    finally:
        await c.close()


async def t_wm_schema_drift():
    """WM 响应缺字段时报告结构异常，避免被当作零条挂单。"""
    from core.api_client import WarframeClient as _WC

    async def _run(payload):
        c = _WC.__new__(_WC)
        c.wm_v2_base, c.language = "", "zh-hans"

        async def _fake(url, **kw):
            return payload

        c._fetch_json = _fake
        try:
            return await c.wm_orders("serration", "pc")
        except WarframeAPIError as exc:
            return str(exc)

    r1 = await _run({"apiVersion": "x"})
    check(
        "★ WM 缺 data 字段 ⇒ 报结构异常（不是零挂单）", isinstance(r1, str) and "结构异常" in r1, r1
    )
    r2 = await _run({"data": [{"id": 1, "user": {}}]})
    check("★ 订单全缺价格字段 ⇒ 报结构异常", isinstance(r2, str) and "结构异常" in r2, r2)
    r3 = await _run({"data": []})
    check("真实零挂单 ⇒ 空列表（不误报）", r3 == ([], {}), str(r3))
    r4 = await _run({"data": [{"platinum": 10, "type": "sell", "user": {}}]})
    check("正常订单照常解析", isinstance(r4, tuple) and r4[0][0]["platinum"] == 10, str(r4))


async def t_bad_wm_orders_recover():
    usable = [{"type": "sell", "platinum": 9}, {"type": "buy", "platinum": 4}]
    mixed = [
        *usable,
        {"platinum": 1},
        {"type": "buy", "platinum": None},
        {"type": "ask", "platinum": 2},
        {"type": "sell", "platinum": True},
    ]
    for bad, rank in (
        (None, None),
        ({"sell": [], "buy": []}, None),
        ({"sell": None, "buy": []}, 1),
        ({"asks": [], "bids": []}, 1),
        ({"sell": [{"type": "buy", "platinum": 9}], "buy": []}, 1),
        ([{"platinum": 1}], None),
    ):
        calls = []

        def respond(request):
            calls.append(request.url)
            good = (
                mixed
                if rank is None
                else {"sell": [mixed[0], mixed[2], *mixed[4:]], "buy": [mixed[1], mixed[3]]}
            )
            return httpx.Response(200, json={"data": bad if len(calls) == 1 else good})

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            try:
                await c.wm_orders("fixture", "pc", rank)
            except WarframeAPIError as exc:
                check("错误订单信封明确报错", "结构异常" in str(exc))
            else:
                check(f"拒绝错误订单信封 {bad}", False)
            rows, _ = await c.wm_orders("fixture", "pc", rank)
            check(
                "同一请求立即恢复，只保留真实买卖方向与价格",
                [(o["order_type"], o["platinum"]) for o in rows] == [("sell", 9), ("buy", 4)]
                and len(calls) == 2,
            )
            check(
                "正常响应进入缓存",
                (await c.wm_orders("fixture", "pc", rank))[0] == rows and len(calls) == 2,
            )
        finally:
            await c.close()


async def t_custom_de_generation():
    from unittest.mock import patch
    from core import de_worldstate

    calls = []

    def respond(request):
        calls.append(request.url)
        return httpx.Response(
            200, json={"BuildLabel": "same", "ActiveMissions": [{"_id": {"$oid": str(len(calls))}}]}
        )

    c = make_client(de_worldstate_url="https://custom.test/worldState.php")
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with (
            patch(
                "core.sources.http.public_url_transport", return_value=httpx.MockTransport(respond)
            ),
            patch.object(
                de_worldstate, "parse_worldstate", wraps=de_worldstate.parse_worldstate
            ) as parse,
        ):
            rows = await asyncio.gather(*(c.fissures("pc") for _ in range(6)))
            check(
                "自定义 DE 六路并发只请求和解析一次",
                len(calls) == parse.call_count == 1 and all(r[0]["id"] == "1" for r in rows),
            )
            c.cache.drop_prefix(c.de_worldstate_url)
            check(
                "缺 Time 的新原包立即更新裂隙",
                (await c.fissures("pc"))[0]["id"] == "2" and parse.call_count == 2,
            )
    finally:
        await c.close()


async def t_community_sortie_and_assaults():
    from datetime import datetime, timedelta, timezone
    from unittest.mock import AsyncMock
    from core import de_worldstate, formatters as fmt, i18n

    client = make_client(worldsource="warframestat")
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    sortie_key = de_worldstate.node_key_of("Ganymede", "Jupiter")
    payload = community_payload(
        sortie={"variants": [{"node": "Ganymede (Jupiter)"}, {"node": "Unknown node"}]},
        events=[
            {
                "description": "Fomorian Sabotage",
                "victimNode": "Larunda Relay (Mercury)",
                "health": 0.42,
                "expiry": expiry,
            },
            {
                "description": "利刃豺狼舰队",
                "victimNode": "Larunda Relay (Mercury)",
                "health": "75%",
                "expiry": expiry,
            },
            {"description": "Unknown Event", "victimNode": "Unknown node", "health": 0.8},
            {"description": "Razorback Armada", "victimNode": "Unknown node", "health": "invalid"},
        ],
    )
    mock_get(client.http, AsyncMock(return_value=FakeResponse(payload=payload)))
    try:
        for lang in ("zh", "en"):
            with i18n.use_lang(lang):
                variants = (await client.sortie("pc"))["variants"]
                official = de_worldstate._parse_sortie(
                    {"Variants": [{"node": sortie_key}]}, archon=False
                )["variants"][0]
                assert {k: variants[0][k] for k in ("node", "nodeKey", "level")} == {
                    k: official[k] for k in ("node", "nodeKey", "level")
                }
                assert official["level"] and variants[1]["nodeKey"] == "Unknown node"
                construction = await client.construction("pc")
                assert construction["assaults_unknown"] is False
                assaults = construction["assaults"]
                assert [row["health"] for row in assaults] == [0.42, 0.75]
                assert assaults[0]["victim"] == i18n.L(
                    "Larunda 中继站（水星）", "Larunda Relay (Mercury)"
                )
                assert assaults[0]["expiry"] == expiry
                card = "\n".join(fmt.fmt_construction(construction)[1])
                assert i18n.L("舰体完整度 42%", "Hull integrity 42%") in card
                assert i18n.L("利刃豺狼舰队", "Razorback Armada") in card
        check("社区突击补节点和等级，舰队只提取有效的两类袭击", True)
    finally:
        await client.close()


async def t_cancelled_worldstate_parsing():
    import threading
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock, patch
    from core import de_worldstate

    for mode in ("warframestat", "de"):
        c = make_client(worldsource=mode)
        community = mode == "warframestat"
        if community:
            raw = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "fissures": [{"id": "fixture"}],
                "sortie": {},
                "nightwave": {},
                "voidTrader": {},
                "constructionProgress": {},
            }
            owner, method = c, "_convert_community_ws"
        else:
            raw = {"ActiveMissions": [{"_id": {"$oid": "fixture"}}]}
            owner, method = de_worldstate, "parse_worldstate"
        mock_get(c.http, AsyncMock(return_value=FakeResponse(payload=raw)))
        convert = getattr(owner, method)
        fetch = c._fetch_json
        loop = asyncio.get_running_loop()
        fetched, started = asyncio.Event(), asyncio.Event()
        release = threading.Event()

        def blocked(*args):
            loop.call_soon_threadsafe(started.set)
            assert release.wait(5)
            return convert(*args)

        async def observe_fetch(*args, **kwargs):
            data = await fetch(*args, **kwargs)
            fetched.set()
            return data

        try:
            with (
                patch.object(c, "_fetch_json", observe_fetch),
                patch.object(owner, method, side_effect=blocked) as worker,
            ):
                for _ in range(3):
                    fetched.clear()
                    waiter = asyncio.create_task(c.fissures("pc"))
                    await asyncio.wait_for(fetched.wait(), 2)
                    await asyncio.wait_for(started.wait(), 2)
                    waiter.cancel()
                    result = await asyncio.gather(waiter, return_exceptions=True)
                    assert isinstance(result[0], asyncio.CancelledError)
                fetched.clear()
                fourth = asyncio.create_task(c.fissures("pc"))
                await asyncio.wait_for(fetched.wait(), 2)
                release.set()
                rows = await asyncio.wait_for(fourth, 3)
                assert rows[0]["id"] == "fixture" and await c.fissures("pc") == rows
                check(
                    f"{mode} 三次取消后第四次查询复用同一转换线程",
                    worker.call_count == c.http.get.await_count == 1 and not c._ws_parse_tasks,
                )
        finally:
            release.set()
            await c.close()


async def t_loopback_fault_recovery():
    """通过单连接池交换真实 HTTP 字节，验证故障、取消后的连接释放。"""
    calls, handlers, writers = {}, set(), set()
    entered, disconnected = asyncio.Event(), asyncio.Event()

    async def serve(reader, writer):
        task = asyncio.current_task()
        handlers.add(task)
        writers.add(writer)
        try:
            header = await reader.readuntil(b"\r\n\r\n")
            path = header.split(b" ")[1].decode()
            calls[path] = calls.get(path, 0) + 1
            if path in ("/timeout", "/cancel") and calls[path] == 1:
                entered.set()
                await reader.read()  # 客户端超时/取消必须关闭 socket，不能占满单连接池。
                disconnected.set()
                return
            status, body = 200, b'{"ok":true}'
            if calls[path] == 1 and path == "/bad-json":
                body = b"<html>broken</html>"
            if calls[path] == 1 and path == "/limited":
                status, body = 429, b"{}"
            writer.write(
                f"HTTP/1.1 {status} Test\r\nContent-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n".encode()
                + body
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()
            writers.discard(writer)
            handlers.discard(task)

    limits = httpx.Limits(max_connections=1)
    transport = None
    try:
        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        base = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    except PermissionError:
        import socket

        from anyio.abc import UNIXSocketStream
        from httpcore._backends.anyio import AnyIOBackend, AnyIOStream

        class LocalSocketPair(AnyIOBackend):
            async def connect_tcp(self, host, port, **kwargs):
                assert (host, port) == ("127.0.0.1", 80)
                client_sock, peer = socket.socketpair()
                reader, writer = await asyncio.open_connection(sock=peer)
                handlers.add(asyncio.create_task(serve(reader, writer)))
                return AnyIOStream(await UNIXSocketStream.from_socket(client_sock))

        # 只替换建连。httpx/httpcore 的协议、超时、单连接池和服务端断开断言照常运行。
        print("[SKIP] 系统拒绝 TCP 回环监听，同一组 HTTP 断言改用本地 socketpair")
        server, base = None, "http://127.0.0.1"
        transport = httpx.AsyncHTTPTransport(limits=limits, trust_env=False)
        transport._pool._network_backend = LocalSocketPair()
    c = make_client(allow_private_urls=True)
    await c._http.aclose()
    c._http = httpx.AsyncClient(timeout=1, trust_env=False, limits=limits, transport=transport)
    try:
        for path in ("/timeout", "/bad-json", "/limited"):
            try:
                await c._fetch_json(
                    base + path, community_mirror=True, ttl=30, retries=0, timeout=0.05
                )
                check(f"真实HTTP {path} 首次故障有明确异常", False)
            except WarframeAPIError:
                check(f"真实HTTP {path} 首次故障有明确异常", True)
            recovered = await asyncio.wait_for(
                c._fetch_json(base + path, community_mirror=True, ttl=30, retries=0), 2
            )
            cached = await c._fetch_json(base + path, community_mirror=True, ttl=30, retries=0)
            check(
                f"真实HTTP {path} 后同客户端恢复并缓存，未占死连接池",
                recovered == cached == {"ok": True} and calls[path] == 2,
            )
        await asyncio.wait_for(disconnected.wait(), 2)
        check("真实读超时后服务端观察到连接断开", True)
        entered.clear()
        disconnected.clear()
        task = asyncio.create_task(
            c._fetch_json(base + "/cancel", community_mirror=True, ttl=30, retries=0)
        )
        try:
            await asyncio.wait_for(entered.wait(), 2)
            task.cancel()
            result = await asyncio.gather(task, return_exceptions=True)
            await asyncio.wait_for(disconnected.wait(), 2)
            check(
                "真实HTTP取消传播且释放连接和单飞登记",
                isinstance(result[0], asyncio.CancelledError) and not c.cache._inflight,
            )
            recovered = await asyncio.wait_for(
                c._fetch_json(base + "/cancel", community_mirror=True, ttl=30, retries=0), 2
            )
            check("真实HTTP取消后下一次同键调用成功", recovered == {"ok": True})
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    finally:
        await c.close()
        if server is not None:
            server.close()
            await server.wait_closed()
        for writer in tuple(writers):
            writer.close()
        if handlers:
            await asyncio.wait_for(asyncio.gather(*tuple(handlers), return_exceptions=True), 2)
    check(
        "loopback探针收尾无连接、处理任务或单飞残留",
        not handlers and not writers and not c.cache._inflight,
    )


async def t_cache_cancellation_recovery():
    """取消等待者不影响生产者；取消生产者唤醒全体且下次可回源。"""
    from core.cache import TTLCache

    for cancel_creator in (False, True):
        cache = TTLCache()
        entered, release = asyncio.Event(), asyncio.Event()
        calls = 0

        async def fetch():
            nonlocal calls
            calls += 1
            entered.set()
            await release.wait()
            return {"value": calls}

        creator = asyncio.create_task(cache.get_or_fetch("key", 30, fetch))
        await asyncio.wait_for(entered.wait(), 2)
        waiter = asyncio.create_task(cache.get_or_fetch("key", 30, fetch))
        survivor = asyncio.create_task(cache.get_or_fetch("key", 30, fetch))
        await asyncio.sleep(0)  # 两个等待者均已进入 shield(fut)。
        tasks = (creator, waiter, survivor)
        try:
            tasks[0 if cancel_creator else 1].cancel()
            if not cancel_creator:
                await asyncio.gather(waiter, return_exceptions=True)
                check(
                    "取消单个缓存等待者不取消共享future", not creator.done() and not survivor.done()
                )
            release.set()
            results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 2)
            if cancel_creator:
                check(
                    "取消缓存生产者唤醒全部等待者",
                    isinstance(results[0], asyncio.CancelledError)
                    and all(isinstance(x, RuntimeError) for x in results[1:]),
                )
            else:
                check(
                    "缓存其余等待者正常收到唯一回源结果",
                    results[0] == results[2] == {"value": 1} and calls == 1,
                )
            check("缓存取消后锁与单飞登记释放", not cache._lock.locked() and not cache._inflight)
            result = await asyncio.wait_for(cache.get_or_fetch("key", 30, fetch), 2)
            check("缓存取消后同键可继续使用", result == {"value": 2 if cancel_creator else 1})
        finally:
            release.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def t_close_during_request_wait():
    """真实请求入口在重试/限速等待时卸载，后续不能再访问关闭的连接池。"""
    import time
    from unittest.mock import patch

    real_sleep = asyncio.sleep
    for mode in ("timeout", "limited", "wm-throttle"):
        c = make_client(worldsource="warframestat")
        await c._http.aclose()
        entered, release = asyncio.Event(), asyncio.Event()
        sends = 0

        async def transport(request):
            if mode == "timeout":
                raise httpx.ReadTimeout("fixture", request=request)
            return httpx.Response(429, json={}, request=request)

        c._http = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        original_stream = c._http.stream

        @asynccontextmanager
        async def counted_stream(*args, **kwargs):
            nonlocal sends
            sends += 1
            async with original_stream(*args, **kwargs) as response:
                yield response

        c._http.stream = counted_stream
        if mode == "wm-throttle":
            c._wm_last = time.monotonic()

        async def paused_sleep(_delay):
            entered.set()
            await release.wait()

        def request():
            return c.wm_items() if mode == "wm-throttle" else c.worldstate("pc", "fissures")

        tasks = []
        try:
            with patch("core.api_client.asyncio.sleep", paused_sleep):
                tasks.append(asyncio.create_task(request()))
                await asyncio.wait_for(entered.wait(), 2)
                tasks.append(asyncio.create_task(request()))
                await real_sleep(0)
                await c.close()
                release.set()
                results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 2)
            check(
                f"{mode} 等待期间卸载，创建者与跟随者均收到关闭提示",
                all(isinstance(r, WarframeAPIError) and "已关闭" in str(r) for r in results),
                str(results),
            )
            check(
                f"{mode} 卸载后不再调用 HTTP 连接池",
                sends == (0 if mode == "wm-throttle" else 1),
                str(sends),
            )
            check(
                f"{mode} 卸载后单飞登记清空且失败不入缓存",
                not c.cache._inflight and not c.cache._store,
            )
        finally:
            release.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await c.close()


async def t_wm_bad_envelope_cache_recovery():
    """实际 HTTP transport：坏信封不能阻塞上游恢复，旧坏缓存仅失效对应身份。"""
    for label, bad in (("缺data", {}), ("error", {"error": "temporary failure"})):
        calls = []
        entered, release = asyncio.Event(), asyncio.Event()
        valid = {"data": [{"id": "probe", "slug": "probe", "i18n": {}}]}

        async def respond(request):
            calls.append(request.url.path)
            if len(calls) == 1:
                entered.set()
                await release.wait()
                return httpx.Response(200, json=bad)
            return httpx.Response(200, json=valid)

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        tasks = []
        try:
            tasks.append(asyncio.create_task(c.wm_items()))
            await entered.wait()
            tasks.append(asyncio.create_task(c.wm_items()))
            await asyncio.sleep(0)
            release.set()
            results = await asyncio.gather(*tasks, return_exceptions=True)
            check(
                f"WM{label}：并发调用均报告错误且只回源一次",
                all(isinstance(r, WarframeAPIError) for r in results) and len(calls) == 1,
            )
            check(
                f"WM{label}：失败不入缓存且单飞登记释放",
                not c.cache._store and not c.cache._inflight,
            )
            recovered = await asyncio.gather(c.wm_items(), c.wm_items())
            check(
                f"WM{label}：上游恢复后并发查询立即成功",
                all(r[0]["url_name"] == "probe" for r in recovered) and len(calls) == 2,
            )
            check(
                f"WM{label}：成功响应继续命中缓存",
                (await c.wm_items()) == recovered[0] and len(calls) == 2,
            )
            key = next(iter(c.cache._store))
            # 夹具模拟升级前已写入的坏缓存；相邻身份与非WM键必须保留。
            await c.cache.set(key, bad, 86400)
            await c.cache.set(key + "-other", {"unchanged": True}, 86400)
            await c.cache.set("other-source", {"unchanged": True}, 86400)
            again = await c.wm_items()
            check(
                f"WM{label}：旧坏缓存同次调用完成重新回源",
                again == recovered[0] and len(calls) == 3,
            )
            check(
                f"WM{label}：只清理坏key保留其它缓存",
                (await c.cache.get(key + "-other")) == {"unchanged": True}
                and (await c.cache.get("other-source")) == {"unchanged": True},
            )
        finally:
            release.set()
            await asyncio.gather(*tasks, return_exceptions=True)
            await c.close()
    c = make_client()
    await c._http.aclose()
    requests = []

    def non_wm(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={"error": "source-specific field"})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(non_wm))
    try:
        first = await c._fetch_json("https://source.invalid/test", ttl=60)
        second = await c._fetch_json("https://source.invalid/test", ttl=60)
        check(
            "非WM请求不套用WM信封校验且正常缓存",
            first == second == {"error": "source-specific field"} and len(requests) == 1,
        )
        for data in (None, [], {"sell": [], "buy": []}):
            c._validate_wm_v2({"data": data})
        check("WM合法data形态不额外收紧", True)
    finally:
        await c.close()


async def t_manual_crawl_lifecycle():
    """真实启动器/爬取入口：关闭守卫、任务异常回收与取消传播，零网络。"""
    from unittest.mock import AsyncMock, patch

    from core import api_client as api

    for state in ("closing", "closed"):
        c = make_client()
        await c._http.aclose()
        calls = []

        def transport(request):
            calls.append(str(request.url))
            return httpx.Response(200, json={"data": []})

        c._http = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        if state == "closing":
            c.begin_close()
        else:
            await c.close()
        try:
            for name in ("_fetch_json", "crawl_wm_ranks", "crawl_riven_realtime"):
                try:
                    await (
                        c._fetch_json("https://probe.invalid/data", ttl=0)
                        if name == "_fetch_json"
                        else getattr(c, name)()
                    )
                except WarframeAPIError:
                    check(f"生命周期{state}/{name}：拒绝新外呼与抓取", True)
                else:
                    check(f"生命周期{state}/{name}：拒绝新外呼与抓取", False)
            for name in ("start_rank_crawl", "start_riven_rt_crawl"):
                try:
                    getattr(c, name)()
                except WarframeAPIError:
                    check(f"生命周期{state}/{name}：拒绝后台启动", True)
                else:
                    check(f"生命周期{state}/{name}：拒绝后台启动", False)
            check(
                f"生命周期{state}：不发请求也不分配手动任务",
                calls == []
                and not hasattr(c, "_rank_crawl_task")
                and not hasattr(c, "_riven_rt_crawl_task"),
            )
        finally:
            await c.close()

    for kind in ("rank", "riven"):
        c = make_client()
        attr = "_rank_crawl_task" if kind == "rank" else "_riven_rt_crawl_task"
        start = c.start_rank_crawl if kind == "rank" else c.start_riven_rt_crawl
        if kind == "rank":
            c.wm_items = AsyncMock(side_effect=WarframeAPIError("synthetic-private-token"))
        else:
            c.de_weekly_rivens = AsyncMock(side_effect=WarframeAPIError("synthetic-private-token"))
        try:
            with patch.object(api.logger, "warning") as warning:
                start()
                task = getattr(c, attr)
                await asyncio.wait({task}, timeout=2)
                await asyncio.sleep(0)
                logged = str(warning.call_args_list)
                check(
                    f"手动{kind}：完成回调及时取回异常并只记录类型",
                    task.done()
                    and not getattr(task, "_log_traceback", True)
                    and "WarframeAPIError" in logged
                    and "synthetic-private-token" not in logged,
                )
                outcome = task._wf_crawl_status
                check(
                    f"手动{kind}：异常结果绑定本任务",
                    outcome["result"] == "error"
                    and outcome["last_error"] == "WarframeAPIError"
                    and outcome["last_finished"] >= outcome["last_attempt"],
                )
                task.exception()
        finally:
            await c.close()

        c = make_client()
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked(*args, **kwargs):
            entered.set()
            await release.wait()
            return [] if kind == "rank" else {"entries": []}

        if kind == "rank":
            c.wm_items = blocked
        else:
            c.de_weekly_rivens = blocked
        start = c.start_rank_crawl if kind == "rank" else c.start_riven_rt_crawl
        task = None
        try:
            with patch.object(api.logger, "warning") as warning:
                start()
                task = getattr(c, attr)
                await asyncio.wait_for(entered.wait(), 2)
                start()
                check(f"手动{kind}：仍运行时重复启动沿用同一任务", getattr(c, attr) is task)
                task.cancel()
                result = (await asyncio.gather(task, return_exceptions=True))[0]
                check(
                    f"手动{kind}：主动取消保持取消且不记异常",
                    isinstance(result, asyncio.CancelledError)
                    and task.cancelled()
                    and warning.call_count == 0,
                )
        finally:
            release.set()
            if task is not None:
                await asyncio.gather(task, return_exceptions=True)
            await c.close()

    c = make_client()
    c.wm_items = AsyncMock(return_value=[])
    try:
        c.start_rank_crawl()
        task = c._rank_crawl_task
        task.cancel()  # 不让出事件循环，包装协程尚未执行。
        result = (await asyncio.gather(task, return_exceptions=True))[0]
        meta = task._wf_crawl_status
        check(
            "手动任务未开工取消：不调用上游且补齐结束状态和时间",
            isinstance(result, asyncio.CancelledError)
            and c.wm_items.await_count == 0
            and meta["state"] == "cancelled"
            and meta["result"] is None
            and meta["last_finished"] >= meta["last_attempt"],
        )
    finally:
        await c.close()


async def t_terminate_closes_admission_before_wait():
    """提取真实卸载方法，验证等待旧资源前同步封住任务入口及旧适配器兼容。"""
    import ast
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    source = Path(__file__).resolve().parent.parent / "main.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    method = next(
        node
        for cls in tree.body
        if isinstance(cls, ast.ClassDef)
        for node in cls.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "terminate"
    )
    cls = ast.ClassDef(name="Host", bases=[], keywords=[], body=[method], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
    scope = {"asyncio": asyncio, "logger": Mock()}
    exec(compile(module, str(source), "exec"), scope)
    for legacy in (False, True):
        c = SimpleNamespace(close=AsyncMock()) if legacy else make_client()
        host = scope["Host"]()
        entered, release = asyncio.Event(), asyncio.Event()

        async def stop():
            entered.set()
            await release.wait()

        host.client = c
        host.push = SimpleNamespace(stop=stop)
        work = asyncio.create_task(host.terminate())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            check(
                f"卸载入口{'旧适配器' if legacy else '真实client'}：等待资源前标closing",
                c._closing is True and not work.done(),
            )
            if not legacy:
                try:
                    c.start_rank_crawl()
                except WarframeAPIError:
                    check("卸载等待中群刷新不能启动新任务", not hasattr(c, "_rank_crawl_task"))
                else:
                    check("卸载等待中群刷新不能启动新任务", False)
            release.set()
            await asyncio.wait_for(work, 2)
        finally:
            release.set()
            await asyncio.gather(work, return_exceptions=True)
            await c.close()


async def t_manual_crawl_round_results():
    """真实爬取本轮结果进入当前Task：空源、覆盖率、落盘失败与正常整数返回。"""
    import tempfile
    from functools import partial
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch

    from core import api_client as api, paths
    from core.webpanel import WebPanel

    previous = paths._RUN
    try:
        with tempfile.TemporaryDirectory(prefix="wf-manual-round-") as directory:
            paths.set_run_dir(directory)
            for kind in ("rank", "riven"):
                for mode, want in (
                    ("success", "ok"),
                    ("partial", "degraded"),
                    ("fetch_fail", "degraded"),
                    ("save_fail", "error"),
                    ("empty", "degraded"),
                ):
                    c = make_client()
                    c.RIVEN_RT_GAP_S = c.RIVEN_RT_FAIL_BACKOFF_S = 0
                    c.wm_items = AsyncMock(
                        return_value=[]
                        if mode == "empty"
                        else [{"url_name": "probe", "tags": ["mod"], "zh": "probe", "en": "Probe"}]
                    )
                    stats = {
                        "payload": {
                            "statistics_closed": {
                                "48h": [{"median": 10, "volume": 1}],
                                "90days": [],
                            }
                        }
                    }
                    c.wm_statistics = (
                        AsyncMock(side_effect=WarframeAPIError("synthetic failure"))
                        if mode == "fetch_fail"
                        else AsyncMock(return_value=stats)
                    )
                    c.de_weekly_rivens = AsyncMock(return_value={"entries": []})
                    c.wm_riven_weapons = AsyncMock(return_value=[])
                    c.wm_riven_auctions = (
                        AsyncMock(side_effect=WarframeAPIError("synthetic failure"))
                        if mode == "fetch_fail"
                        else AsyncMock(
                            return_value=[{"buyout_price": 10, "owner": {"status": "online"}}]
                        )
                    )
                    name = api.RANKS_NAME if kind == "rank" else api.RIVEN_RT_NAME
                    path = paths.write_path(name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("{}")
                    if mode == "save_fail":
                        c._save_json_file = lambda *args: False
                    if mode == "partial":
                        # 无参适配器限制本轮工作量，手动启动器仍按原签名调用。
                        if kind == "rank":
                            c.crawl_wm_ranks = partial(c.crawl_wm_ranks, limit=0)
                        else:
                            c.crawl_riven_realtime = partial(c.crawl_riven_realtime, limit=0)
                    panel = WebPanel(SimpleNamespace(client=c), "probe")
                    try:
                        with patch(
                            "core.sources.rankings.riven_realtime_targets",
                            return_value=[] if mode == "empty" else ["probe"],
                        ):
                            if kind == "rank":
                                c.start_rank_crawl()
                                task = c._rank_crawl_task
                            else:
                                c.start_riven_rt_crawl(force=True)
                                task = c._riven_rt_crawl_task
                            value = await asyncio.wait_for(task, 3)
                            outcome = dict(task._wf_crawl_status)
                            check(
                                f"手动本轮{kind}/{mode}：保持整数接口并记录准确结果",
                                type(value) is int and outcome["result"] == want,
                                str(outcome),
                            )
                            row = next(
                                r for r in panel.background_rows() if r["key"] == "manual_" + kind
                            )
                            check(
                                f"手动本轮{kind}/{mode}：面板状态与结果一致",
                                row["result"] == want
                                and row["status"]
                                == {"ok": "ok", "degraded": "warn", "error": "stale"}[want],
                                str(row),
                            )
                            c.wm_statistics = AsyncMock(return_value=stats)
                            c.wm_riven_auctions = AsyncMock(return_value=[])
                            c.wm_items = AsyncMock(return_value=[])
                            # 自动调用公共crawl不会借用或覆盖已完成手动任务的结果字典。
                            await (
                                c.crawl_wm_ranks(limit=0)
                                if kind == "rank"
                                else c.crawl_riven_realtime(limit=0)
                            )
                            check(
                                f"手动本轮{kind}/{mode}：后续直接抓取不污染结果",
                                task._wf_crawl_status == outcome,
                            )
                    finally:
                        await c.close()
    finally:
        paths.set_run_dir(previous)


async def t_wm_v1_content_recovery():
    """v1 真实消费入口：错误信封不是空结果，恢复与旧缓存淘汰只影响当前身份。"""
    good_row = {"datetime": "2026-10-30T00:00:00Z", "median": 12, "volume": 7}
    auction = {"id": "fixture-auction", "buyout_price": 120}
    for kind in ("stats", "riven", "lich"):
        good = (
            {"payload": {"statistics_closed": {"48hours": [good_row], "90days": []}}}
            if kind == "stats"
            else {"payload": {"auctions": [auction]}}
        )
        wrong_rows = (
            {"payload": {"statistics_closed": {"48hours": ["broken-row"]}}}
            if kind == "stats"
            else {"payload": {"auctions": ["broken-row"]}}
        )
        empty = (
            {"payload": {"statistics_closed": {}}}
            if kind == "stats"
            else {"payload": {"auctions": []}}
        )
        for label, bad in (
            ("error", {"error": {"detail": "fixture 400 should not mark unsupported"}}),
            ("缺payload", {}),
            ("列表信封", []),
            ("空信封", None),
            ("坏行", wrong_rows),
        ):
            calls = []
            payload = bad

            def respond(request):
                calls.append(request.url.path)
                return httpx.Response(
                    200, content=json.dumps(payload), headers={"content-type": "application/json"}
                )

            c = make_client()
            await c._http.aclose()
            c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))

            def call():
                if kind == "stats":
                    return c.wm_statistics("fixture")
                if kind == "riven":
                    return c.wm_riven_auctions("fixture", sorts=("price_asc",))
                return c.wm_lich_auctions("fixture")

            try:
                first = (await asyncio.gather(call(), return_exceptions=True))[0]
                check(
                    f"v1 {kind}/{label}：结构错误不当空结果、不重试、不缓存",
                    isinstance(first, WarframeAPIError)
                    and "结构异常" in str(first)
                    and len(calls) == 1
                    and not c.cache._store
                    and not c.cache._inflight,
                    str(first),
                )
                if kind == "lich":
                    check(
                        f"v1 {kind}/{label}：坏内容不误记无拍卖类目",
                        not c.lich_unsupported("fixture"),
                    )
                payload = good
                recovered = await call()
                check(
                    f"v1 {kind}/{label}：上游恢复后立即成功并缓存",
                    bool(recovered.get("h48") if kind == "stats" else recovered)
                    and await call() == recovered
                    and len(calls) == 2,
                )
                key = next(iter(c.cache._store))
                await c.cache.set(key, bad, 86400)
                await c.cache.set(key + "-neighbor", {"keep": True}, 86400)
                await c.cache.set("other-source", {"keep": True}, 86400)
                results = await asyncio.gather(call(), call())
                check(
                    f"v1 {kind}/{label}：旧坏缓存同次恢复、并发仅回源一次",
                    results == [recovered, recovered] and len(calls) == 3,
                )
                check(
                    f"v1 {kind}/{label}：相邻身份和其它源缓存保留",
                    await c.cache.get(key + "-neighbor") == {"keep": True}
                    and await c.cache.get("other-source") == {"keep": True},
                )
                await c.cache.set(key, None, 0)
                payload = empty
                zero = await call()
                check(
                    f"v1 {kind}/{label}：合法空结果仍缓存",
                    zero == ({"h48": [], "d90": []} if kind == "stats" else [])
                    and await call() == zero
                    and len(calls) == 4,
                )
            finally:
                await c.close()


async def t_wm_v1_shared_failure():
    """共享回源的坏信封唤醒所有调用者，下一轮成功继续共享。"""
    for kind in ("stats", "riven", "lich"):
        entered, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def respond(request):
            calls.append(request.url.path)
            if len(calls) == 1:
                entered.set()
                await release.wait()
                return httpx.Response(200, json={"error": "fixture"})
            data = (
                {"payload": {"statistics_closed": {"48hours": [], "90days": []}}}
                if kind == "stats"
                else {"payload": {"auctions": []}}
            )
            return httpx.Response(200, json=data)

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))

        def call():
            if kind == "stats":
                return c.wm_statistics("fixture")
            if kind == "riven":
                return c.wm_riven_auctions("fixture", sorts=("price_asc",))
            return c.wm_lich_auctions("fixture")

        tasks = []
        try:
            tasks.append(asyncio.create_task(call()))
            await entered.wait()
            tasks.append(asyncio.create_task(call()))
            await asyncio.sleep(0)
            release.set()
            first = await asyncio.gather(*tasks, return_exceptions=True)
            check(
                f"v1 {kind}：坏信封的创建者与等待者共享错误且只请求一次",
                all(isinstance(x, WarframeAPIError) for x in first) and len(calls) == 1,
            )
            check(
                f"v1 {kind}：失败后无缓存与遗留单飞登记",
                not c.cache._store and not c.cache._inflight,
            )
            second = await asyncio.gather(call(), call())
            check(
                f"v1 {kind}：恢复后的并发合法空结果共享一次回源",
                second[0] == second[1] and len(calls) == 2,
            )
        finally:
            release.set()
            await asyncio.gather(*tasks, return_exceptions=True)
            await c.close()


async def t_wm_v1_auction_directions():
    """结构错不通过删除词条重试；desc 失败可降级、恢复后重新获取。"""
    for failed_direction in ("price_asc", "price_desc"):
        calls = []
        recovered = False
        rows = {direction: {"id": direction} for direction in ("price_asc", "price_desc")}

        def respond(request):
            params = dict(request.url.params)
            calls.append(params)
            direction = params["sort_by"]
            if direction == failed_direction and not recovered:
                return httpx.Response(200, json={"error": "fixture"})
            return httpx.Response(200, json={"payload": {"auctions": [rows[direction]]}})

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            first = (
                await asyncio.gather(
                    c.wm_riven_auctions("fixture", positives=("multishot",)),
                    return_exceptions=True,
                )
            )[0]
            check(
                f"v1 紫卡/{failed_direction}：首方向错误直报，次方向错误只降级",
                isinstance(first, WarframeAPIError)
                if failed_direction == "price_asc"
                else first == [rows["price_asc"]],
            )
            check(
                f"v1 紫卡/{failed_direction}：结构错不去词条重查、不增HTTP重试",
                len(calls) == (1 if failed_direction == "price_asc" else 2)
                and all(x.get("positive_stats") == "multishot" for x in calls),
            )
            recovered = True
            result = await c.wm_riven_auctions("fixture", positives=("multishot",))
            check(
                f"v1 紫卡/{failed_direction}：来源恢复后补齐双方向并正常缓存",
                {x["id"] for x in result} == set(rows)
                and await c.wm_riven_auctions("fixture", positives=("multishot",)) == result
                and len(calls) == 3,
            )
        finally:
            await c.close()


async def t_de_community_fallback():
    from datetime import datetime, timezone, timedelta
    import copy
    from core.formatters import fmt_construction, fmt_void_trader
    from core.baro import group_of_store

    deadline = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    relic_path = "/Lotus/Types/Game/Projections/T4VoidProjectionS1"
    payload = {
        "events": [
            {
                "id": "thermia",
                "description": "Thermia Fractures",
                "expiry": deadline,
                "node": "Orb Vallis (Venus)",
                "currentScore": 8,
                "maximumScore": 100,
            }
        ],
        "vaultTrader": {
            "character": "Varzia",
            "expiry": deadline,
            "inventory": [{"uniqueName": relic_path, "ducats": None, "credits": 1}],
            "schedule": [],
        },
        "clanWeeklyInitiative": {
            "week": 665,
            "regionUniqueName": "/Lotus/Language/Locations/Fortress",
            "rewwards": [{"PointThreshold": 500, "ItemCount": 12, "Reward": relic_path}],
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "fissures": [{"node": "Larunda Relay (Mercury)"}, {"node": "Unknown node"}],
        "sortie": {"variants": [{"node": "Larunda Relay (Mercury)"}]},
        "constructionProgress": {"fomorianProgress": "25.5", "razorbackProgress": "60"},
        "nightwave": {
            "activeChallenges": [
                {
                    "title": "Meltdown",
                    "id": "1793404800000seasondailykillenemieswithcorrosive",
                    "reputation": 1000,
                },
                {
                    "title": "Unknown",
                    "id": "123unknownchallenge",
                    "desc": "Unknown description",
                    "reputation": 4500,
                },
            ]
        },
        "archonHunt": {
            "boss": "Archon Nira",
            "variants": [],
            "missions": [
                {"node": "Larunda Relay (Mercury)", "type": kind}
                for kind in ("Rescue", "Interception", "Assassination")
            ],
        },
        "voidTrader": {
            "character": "EvilBaroWeek3",
            "location": "Larunda Relay (Mercury)",
            "inventory": [
                {
                    "uniqueName": "/Lotus/StoreItems/Upgrades/Skins/Necramech/MechWeapon/EvilBaroMausolonSkin",
                    "item": "Evil Baro Mausolon Skin",
                    "ducats": 134,
                    "credits": 341876,
                },
                {
                    "uniqueName": "/Lotus/StoreItems/Types/Keys/MummyQuestKeyBlueprint",
                    "item": "Sands Of Inaros Blueprint",
                    "ducats": 100,
                    "credits": 25000,
                },
                {
                    "uniqueName": "/Unknown/Unmapped",
                    "item": "Unknown original",
                    "ducats": 1,
                    "credits": 2,
                },
            ],
            "activation": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "expiry": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        },
    }
    from unittest.mock import AsyncMock, patch

    custom = {k: v for k, v in payload.items() if k != "vaultTrader"}
    custom["primeVault"] = {"items": [{"name": "custom relic"}]}
    c = make_client(worldsource="warframestat", worldstate_base="https://community.test")
    mock_get(c.http, AsyncMock(return_value=FakeResponse(payload=custom)))
    try:
        rows = await c.fissures("pc")
        vault = await c.prime_vault("pc")
        check(
            "自定义社区包只有 primeVault 时裂隙和在售表均正常",
            rows[0]["node"] == "Larunda 中继站（水星）"
            and vault["items"] == custom["primeVault"]["items"]
            and c.http.get.await_count == 1
            and c.http.get.await_args.args == ("https://community.test/pc",),
        )
        c.cache.drop_prefix("ws-fallback|")
        c.http.get.return_value = FakeResponse(
            payload={**custom, "vaultTrader": {**payload["vaultTrader"], "schedule": [None]}}
        )
        assert await c.fissures("pc") == rows
        try:
            await c.prime_vault("pc")
        except WarframeAPIError as exc:
            assert "primeVault" in str(exc)
        else:
            raise AssertionError("坏 schedule 应报告本栏目失败")
    finally:
        await c.close()

    for mode in ("403", "429", "timeout"):
        calls = []

        def respond(request):
            calls.append(str(request.url))
            if "worldState.php" in str(request.url):
                if mode == "timeout":
                    raise httpx.ReadTimeout("fixture", request=request)
                return httpx.Response(int(mode))
            return httpx.Response(200, json=payload)

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            if mode == "429":
                try:
                    await c._de_raw()
                except WarframeAPIError as exc:
                    check(
                        "DE 429 保留来源、状态和原因",
                        "DE 世界状态" in str(exc)
                        and "warframe.market" not in str(exc)
                        and exc.__cause__.response.status_code == 429,
                    )
                else:
                    check("DE 限速应报错", False)
                calls.clear()
            with patch.object(c, "_convert_community_ws", wraps=c._convert_community_ws) as convert:
                rows = await asyncio.gather(*(c.construction("pc") for _ in range(6)))
                check(
                    f"DE {mode} 六路并发只转换一次且进入冷却",
                    convert.call_count == 1 and len(calls) == 2 and c._de_retry_at > 0,
                )
            check(f"DE {mode} 并发后备整包单飞", len([x for x in calls if "language=" in x]) == 1)
            check(f"DE {mode} 后备舰队百分比", rows[0]["projects"][0]["pct"] == 25.5)
            check(f"DE {mode} 未伪称无袭击", "未知" in "".join(fmt_construction(rows[0])[1]))
            check(f"DE {mode} 奸商按时间窗口", (await c.void_trader("pc"))["active"])
            trader = await c.void_trader("pc")
            check(
                f"DE {mode} 奸商路径中文与分类",
                trader["inventory"][0]["item"] == "终劫惩戒者外观"
                and group_of_store(trader["inventory"][0]["store"]) == "外观"
                and trader["inventory"][1]["item"] == "Inaros 之沙蓝图",
            )
            check(
                f"DE {mode} 奸商角色地点与未知回退",
                trader["character"] == "Baro Ki'Teer"
                and trader["location"] == "Larunda 中继站（水星）"
                and trader["inventory"][2]["item"] == "Unknown original"
                and len(trader["inventory"]) == len(payload["voidTrader"]["inventory"])
                and [(r["ducats"], r["credits"]) for r in trader["inventory"]]
                == [(r["ducats"], r["credits"]) for r in payload["voidTrader"]["inventory"]],
            )
            check(
                f"DE {mode} 奸商格式化内部角色名消失",
                "EvilBaroWeek3" not in str(fmt_void_trader(trader)),
            )
            fissures = await c.fissures("pc")
            check(
                f"DE {mode} 裂隙突击节点中文与未知回退",
                fissures[0]["node"] == "Larunda 中继站（水星）"
                and fissures[1]["node"] == "Unknown node"
                and (await c.sortie("pc"))["variants"][0]["node"] == "Larunda 中继站（水星）",
            )
            nightwave = await c.nightwave("pc")
            check(
                f"DE {mode} 电波任务保留声望", nightwave["activeChallenges"][0]["standing"] == 1000
            )
            check(
                f"DE {mode} 电波精确匹配中文与未知回退",
                nightwave["activeChallenges"][0]["title"] == "熔毁"
                and nightwave["activeChallenges"][0]["required"] == 150
                and "|COUNT|" in nightwave["activeChallenges"][0]["desc"]
                and nightwave["activeChallenges"][1]["title"] == "Unknown"
                and nightwave["activeChallenges"][1]["desc"] == "Unknown description",
            )
            hunt = await c.archon_hunt("pc")
            check(
                f"DE {mode} 执刑官保留三阶段与源力石代码",
                len(hunt["variants"]) == 3
                and hunt["bossCode"] == "Nira"
                and hunt["variants"][0]["node"] == "Larunda 中继站（水星）"
                and hunt["variants"][2]["missionType"] == "Assassination"
                and hunt["variants"][2]["level"] == "145-150级",
            )
            n = len(calls)
            await c.fissures("pc")
            check(f"DE {mode} 冷却不重打", len(calls) == n)
            goals = await c.goals("pc")
            check(
                f"社区 {mode} 活动保留到期和进度",
                len(goals) == 1 and goals[0]["count"] == 8 and goals[0]["goal"] == 100,
            )
            vault = await c.prime_vault("pc")
            check(
                f"社区 {mode} Varzia 只列本期和准确币种",
                vault["evergreen_unavailable"]
                and len(vault["items"]) == 1
                and not vault["items"][0]["prime_currency"]
                and vault["items"][0]["prime"] == 1,
            )
            clan = await c.clan_rewards("pc")
            check(
                f"社区 {mode} 氏族周奖励复用官方契约",
                clan[0]["week"] == 665 and clan[0]["rewards"][0]["points"] == 500,
            )
            check(f"社区 {mode} 结合目标使用随包静态表", bool(await c.synth_targets("pc")))
        finally:
            await c.close()
    broken = copy.deepcopy(payload)
    del broken["voidTrader"]["expiry"]
    broken["constructionProgress"]["fomorianProgress"] = "?"
    c = make_client(worldsource="warframestat")
    await c._http.aclose()
    calls = []

    def broken_trader(request):
        calls.append(request.url)
        return httpx.Response(200, json=broken)

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(broken_trader))
    try:
        for endpoint in ("voidTrader", "constructionProgress"):
            try:
                await c.worldstate("pc", endpoint)
            except WarframeAPIError as exc:
                check(
                    f"坏栏目 {endpoint} 明确报告局部解析失败",
                    endpoint in str(exc) and "解析失败" in str(exc),
                )
            else:
                check(f"坏栏目 {endpoint} 应报错", False)
        check(
            "好突击仍可查且坏栏目未触发整包冷却",
            (await c.sortie("pc"))["variants"][0]["node"] == "Larunda 中继站（水星）"
            and len(calls) == 1
            and not c._ws_failure_until,
        )
    finally:
        await c.close()

    c = make_client(worldsource="warframestat")
    await c._http.aclose()
    start = datetime.fromisoformat(payload["timestamp"]).timestamp()
    window = copy.deepcopy(payload)

    def iso(offset):
        return datetime.fromtimestamp(start + offset, timezone.utc).isoformat()

    window["voidTrader"].update(activation=iso(2), expiry=iso(5))
    window["fissures"] = [{"isStorm": True, "expiry": iso(4), "timeLeft": "old"}]
    c._http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=window))
    )
    try:
        for offset, active, storm_count in ((0, False, 1), (3, True, 1), (6, False, 0)):
            with patch("core.api_client.time.time", return_value=start + offset):
                trader = await c.void_trader("pc")
                storms = await c.void_storms("pc")
                check(
                    f"同包推进 {offset} 秒后按窗口判定奸商、风暴及倒计时",
                    trader["active"] == active
                    and len(storms) == storm_count
                    and (not storms or storms[0]["timeLeft"] != "old"),
                )
    finally:
        await c.close()

    # 网络故障注入走真实 HTTP 边界和赏金 handler；不替换适配器/格式化器。
    from types import SimpleNamespace
    from unittest.mock import patch
    from core.commands.rotations import RotationCommands

    bounty_payload = copy.deepcopy(payload)
    bounty_payload["syndicateMissions"] = [
        {
            "syndicate": "Ostrons",
            "jobs": [
                {
                    "id": "ReclamationBountyTheft1793378461440",
                    "uniqueName": "/Lotus/Types/Game/MissionDecks/EidolonJobMissionRewards/TierATableARewards",
                    "type": "Reclaim the Stolen Artifact",
                    "enemyLevels": [5, 15],
                }
            ],
        }
    ]
    c = make_client()
    await c._http.aclose()
    network_calls = []
    outage = False

    def intermittent(request):
        if "worldState.php" in str(request.url):
            return httpx.Response(403)
        if request.url.host == "oracle.browse.wf":
            return httpx.Response(200, json={})
        network_calls.append(str(request.url))
        if outage or len(network_calls) == 1:
            raise httpx.ReadTimeout("community fixture outage", request=request)
        return httpx.Response(200, json=bounty_payload)

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(intermittent))
    try:
        handler = RotationCommands()
        handler.client = c
        parsed = SimpleNamespace(preset="", content_str="地球", page=1)
        reply = await handler._h_bounty(parsed, None, "pc")
        check("社区瞬时ReadTimeout重试恢复", len(network_calls) == 2)
        check(
            "真实赏金入口恢复官方任务名与奖励",
            any("取回被偷的器物" in line for line in reply.lines)
            and any("Gara机体蓝图" in line for line in reply.lines),
        )
        check(
            "真实赏金入口保留社区源与原始快照时间",
            "社区 warframestat（DE 后备）" in reply.footer
            and bounty_payload["timestamp"] in reply.footer,
        )
        key = next(iter(c._ws_last_good))
        await c.cache.set(key, None, ttl=0)
        outage = True
        recovered = await c.fissures("pc")
        check(
            "持续超时两次后沿用有效成功快照",
            len(network_calls) == 4 and recovered[0]["node"] == "Larunda 中继站（水星）",
        )
        check(
            "沿用快照不刷新原始时间戳",
            c._ws_last_good[key]["timestamp"] == bounty_payload["timestamp"],
        )
        await c.fissures("pc")
        check("有效快照失败冷却期间不重打", len(network_calls) == 4)
        # 不睡十分钟：推进校验器墙钟，原始快照超过600秒必须拒绝。
        original_epoch = datetime.fromisoformat(bounty_payload["timestamp"]).timestamp()
        with patch("core.api_client.time.time", return_value=original_epoch + 601):
            try:
                await c.fissures("pc")
                check("冷却期间成功快照过期拒绝", False)
            except WarframeAPIError:
                check("冷却期间成功快照过期拒绝", len(network_calls) == 4)
        # 原pc/zh快照仍有效，也不能拿给别的平台、语言或源地址。
        for name, platform, language, base in (
            ("平台", "ps4", c.language, c.worldstate_base),
            ("语言", "pc", "en", c.worldstate_base),
            ("源地址", "pc", "zh", "https://another-community.test"),
        ):
            c.language = language
            c.worldstate_base = base
            before = len(network_calls)
            try:
                await c.fissures(platform)
                check(f"成功快照{name}隔离", False)
            except WarframeAPIError:
                check(f"成功快照{name}隔离", len(network_calls) == before + 2)
            before = len(network_calls)
            try:
                await c.fissures(platform)
            except WarframeAPIError:
                pass
            check(f"无可用快照{name}失败冷却", len(network_calls) == before)
    finally:
        await c.close()

    # 社区 /fissures 中的九重天仍留在裂隙卡，同时投影给独立风暴指令。
    from core.commands.daily import DailyCommands

    storms_payload = copy.deepcopy(payload)
    future = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    storms_payload["fissures"] = [
        {
            "id": "later",
            "node": "Larunda Relay (Mercury)",
            "isStorm": True,
            "tier": "Lith",
            "missionType": "Skirmish",
            "expiry": (datetime.now(timezone.utc) + timedelta(minutes=40)).isoformat(),
        },
        {
            "id": "storm",
            "node": "Larunda Relay (Mercury)",
            "isStorm": True,
            "tier": "Lith",
            "missionType": "Skirmish",
            "expiry": future,
        },
        {"id": "ordinary", "node": "Unknown ordinary", "isStorm": False, "expiry": future},
        {"id": "steel", "node": "Unknown steel", "isHard": True, "expiry": future},
        {"id": "expired", "node": "Unknown expired", "isStorm": True, "expiry": past},
    ]
    for invalid_expiry in (False, None, "missing", "invalid", "2026-10-30T00:00:00"):
        current = copy.deepcopy(storms_payload)
        if invalid_expiry is not False:
            current["fissures"].append(
                {"id": "invalid", "node": "Unknown", "isStorm": True, "expiry": invalid_expiry}
            )
            if invalid_expiry == "missing":
                current["fissures"][-1].pop("expiry")
        c = make_client()
        await c._http.aclose()

        def storms_response(request):
            if "worldState.php" in str(request.url):
                return httpx.Response(403)
            return httpx.Response(200, json=current)

        c._http = httpx.AsyncClient(transport=httpx.MockTransport(storms_response))
        try:
            check(
                "风暴投影不改变裂隙整表语义",
                len(await c.fissures("pc")) == len(current["fissures"]),
            )
            if invalid_expiry is False:
                storms = await c.void_storms("pc")
                check(
                    "风暴仅保留未过期isStorm真值条目及中文节点",
                    [s["id"] for s in storms] == ["storm", "later"]
                    and 0 < storms[0]["_msLeft"] < storms[1]["_msLeft"]
                    and storms[0]["nodeCn"] == "Larunda 中继站（水星）"
                    and storms[0]["tier"] == "Lith"
                    and storms[0]["missionType"] == "前哨战"
                    and storms[0]["missionKey"] == "Skirmish",
                )
                handler = DailyCommands()
                handler.client = c
                reply = await handler._h_voidstorms(SimpleNamespace(), None, "pc")
                text = "\n".join(reply.lines)
                check(
                    "真实风暴入口经过格式化保留任务与中文地点",
                    "Larunda 中继站" in text
                    and "前哨战" in text
                    and "Unknown" not in text
                    and "进行中：2 处" in text,
                )
                check(
                    "真实风暴入口保留社区来源与原始时间戳",
                    "社区 warframestat（DE 后备）" in reply.footer
                    and current["timestamp"] in reply.footer,
                )
            else:
                try:
                    await c.void_storms("pc")
                    check("非法风暴expiry明确局部失败", False)
                except WarframeAPIError as exc:
                    check(
                        "非法风暴expiry明确局部失败",
                        "voidStorms" in str(exc) and "社区世界状态" in str(exc),
                    )
                check("非法风暴expiry不污染其他世界状态", bool(await c.sortie("pc")))
        finally:
            await c.close()

    # 两个平台/语言整包不能互串；失败冷却后必须恢复；解析失败不触发转源。
    c = make_client()
    await c._http.aclose()
    calls = []
    healthy = False

    def changing(request):
        calls.append(str(request.url))
        if "worldState.php" in str(request.url):
            return httpx.Response(403)
        return httpx.Response(200, json=payload if healthy else {})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(changing))
    try:
        for _ in range(2):
            try:
                await c.fissures("pc")
            except WarframeAPIError:
                pass
        check("社区坏响应失败冷却不重复请求", len(calls) == 2)
        healthy = True
        c._ws_failure_until.clear()
        await c.fissures("pc")
        check("社区冷却后恢复且坏响应未缓存", len(calls) == 3)
        await c.fissures("ps4")
        c.language = "en"
        await c.fissures("pc")
        check(
            "平台与语言缓存身份隔离",
            len(calls) == 5 and any("/ps4?" in x for x in calls) and "language=en" in calls[-1],
        )

        async def parsed_failure(url):
            return {"_failed": ["fissures"], "fissures": []}

        c._de_bundle = parsed_failure
        c._de_url_retry_at.clear()
        try:
            await c.fissures("pc")
            check("DE解析段失败不能转源", False)
        except WarframeAPIError as exc:
            check("DE解析段失败不能转源", "解析失败" in str(exc) and len(calls) == 5)

        async def recovered_de(url):
            return {"fissures": [{"id": "DE恢复"}]}

        c._de_bundle = recovered_de
        check("DE冷却到期恢复优先官方源", (await c.fissures("pc"))[0]["id"] == "DE恢复")
    finally:
        await c.close()
    for bad in (
        [],
        {},
        dict(payload, timestamp="bad"),
        dict(payload, timestamp="2000-01-01T00:00:00Z"),
        dict(payload, timestamp="2100-01-01T00:00:00Z"),
        dict(payload, fissures={}),
    ):
        try:
            WarframeClient._validate_community_ws(copy.deepcopy(bad))
            check("社区坏结构/过期/未来拒绝", False)
        except WarframeAPIError:
            check("社区坏结构/过期/未来拒绝", True)


async def t_worldstate_failure_messages():
    from core import i18n
    from core.api_client import DEFAULT_DE_WORLDSTATE, public_error_text

    for de_status, stamp, hint in (
        (403, "2000-01-01T00:00:00Z", "社区世界状态快照已过期"),
        (429, "2000-01-01T00:00:00Z", "社区世界状态快照已过期"),
        (403, "2100-01-01T00:00:00Z", "社区世界状态快照的时间超前"),
        (None, "2000-01-01T00:00:00Z", "社区世界状态快照已过期"),
    ):
        host_calls = []

        def respond(request):
            host_calls.append(request.url.host)
            if str(request.url) == DEFAULT_DE_WORLDSTATE:
                return httpx.Response(de_status)
            return httpx.Response(200, json=community_payload(timestamp=stamp))

        client = make_client(worldsource="de" if de_status else "warframestat")
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            messages = []
            for _ in range(2):
                try:
                    await client.fissures("pc")
                except WarframeAPIError as exc:
                    with i18n.use_lang("zh"):
                        zh = public_error_text(exc)
                    with i18n.use_lang("en"):
                        en = public_error_text(exc)
                        repeated_failure = "expired" if "2000-" in stamp else "future"
                        check(
                            "英文分别展示社区快照成因与 DE 403",
                            repeated_failure in en and ("HTTP 403" in en) == (de_status == 403),
                        )
                    messages.append(zh)
            check(
                f"DE {de_status} 社区时间异常在真实裂隙入口及冷却期间均保留",
                len(messages) == 2
                and messages[0] == messages[1]
                and hint in messages[0]
                and ("HTTP 403" in messages[0]) == (de_status == 403)
                and "https://" not in messages[0]
                and len(host_calls) == (2 if de_status else 1),
                repr(messages),
            )
        finally:
            await client.close()


async def t_de_mirror_failover():
    import time
    from unittest.mock import patch
    from core import de_worldstate
    from core.api_client import DEFAULT_DE_WORLDSTATE, DEFAULT_WORLDSTATE_BASE

    official = DEFAULT_DE_WORLDSTATE
    mirror = "https://de.test:8443/mirror-private-path/worldState.php?key=secret"
    private = "http://127.0.0.1:8080/worldState.php"
    raw = json.loads((Path(__file__).parent / "fixtures" / "de_worldstate.json").read_text())
    for fault in (403, 429, "timeout", "bad-json", {}, {"ActiveMissions": "bad"}, "stale"):
        first, second = (official, mirror) if fault in (403, 429, "timeout") else (mirror, official)
        calls = []

        def respond(request):
            url = str(request.url)
            calls.append(url)
            assert request.extensions["timeout"]["read"] == 8
            if url == second:
                return httpx.Response(200, json=raw)
            assert url == first
            if fault == "timeout":
                raise httpx.ReadTimeout("secret", request=request)
            if fault == "bad-json":
                return httpx.Response(200, content=b"<html>error</html>")
            if fault == "stale":
                return httpx.Response(200, json={**raw, "Time": raw["Time"] - 3600})
            return (
                httpx.Response(fault) if isinstance(fault, int) else httpx.Response(200, json=fault)
            )

        c = make_client(de_worldstate_url=f" \n{first},\r\n {second} , {official}/ , {mirror}\n")
        try:
            with (
                patch("time.time", return_value=raw["Time"]),
                patch(
                    "core.sources.http.public_url_transport",
                    return_value=httpx.MockTransport(respond),
                ) as guard,
            ):
                check("DE 地址混合分隔、去重、首地址兼容", c.de_worldstate_url == first)
                bundle = await c._resilient_de_bundle("pc")
                check(
                    f"DE 首地址故障 {fault}：后备原包保留小帐篷种子、阿耶常驻、氏族排期",
                    any(row.get("seed") is not None for row in bundle["syndicateMissions"])
                    and bool(bundle["primeVault"]["evergreen"])
                    and len(bundle["clanRewards"]) == len(raw["WeeklyVaultBonusRewards"]) == 2
                    and "_source" not in bundle,
                )
                await c._resilient_de_bundle("pc")
                check(
                    f"DE 首地址故障 {fault}：严格按序请求，冷却仅命中故障地址",
                    calls == [first, second]
                    and guard.call_count == 2
                    and c._de_url_retry_at[first] > time.monotonic()
                    and second not in c._de_url_retry_at,
                )
        finally:
            await c.close()

    calls = []
    statuses = {official: 403, mirror: 503}
    raw["Time"] = int(time.time())

    def respond(request):
        url = str(request.url)
        calls.append(url)
        if url.startswith(DEFAULT_WORLDSTATE_BASE):
            assert request.url.path == "/pc"
            return httpx.Response(200, json=community_payload())
        status = statuses[url]
        return httpx.Response(status) if status != 200 else httpx.Response(200, json=raw)

    c = make_client(de_worldstate_url=f"{official}, {mirror}")
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with patch(
            "core.sources.http.public_url_transport",
            side_effect=lambda *_: httpx.MockTransport(respond),
        ):
            bundle = await c._resilient_de_bundle("pc")
            await c._resilient_de_bundle("pc")
            check(
                "DE 官方和镜像均失败：社区整包单飞，冷却内不打两个 DE 地址",
                "DE 后备" in bundle["_source"]
                and len(calls) == 3
                and calls[:2] == [official, mirror]
                and calls[2].startswith(DEFAULT_WORLDSTATE_BASE + "/pc?")
                and c._de_retry_at == min(c._de_url_retry_at.values()) > time.monotonic(),
            )
            statuses[mirror] = 200
            c._de_url_retry_at[mirror] = 0
            bundle = await c._resilient_de_bundle("pc")
            check(
                "只到期的镜像恢复后直接采用 DE，官方仍冷却",
                calls[3:] == [mirror] and "_source" not in bundle and c._de_retry_at == 0,
            )
            c.de_worldstate_url = f"\n {mirror} \n {official}"
            check(
                "运行期给首地址属性赋值更新全部候选",
                c.de_worldstate_url == mirror and c._de_worldstate_urls() == [mirror, official],
            )
            c.de_worldstate_url = " ,\n "
            check("运行期清空 DE 地址恢复默认", c._de_worldstate_urls() == [official])
            c.de_worldstate_url = mirror
            statuses[mirror] = 429
            c.cache.drop_prefix(mirror)
            check(
                "运行期改用单条自填镜像，临时故障仍采用社区整包",
                "DE 后备" in (await c._resilient_de_bundle("pc"))["_source"]
                and calls[4:] == [mirror],
            )
    finally:
        await c.close()

    calls = []

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(
            200, json={**raw, "Time": raw["Time"] + int(str(request.url) == private)}
        )

    c = make_client(de_worldstate_url=f"{private}, {official}")
    source_http = c._http
    private_http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    # 官方地址走公网夹具，私网首跳仍通过真实分类器拒绝。
    from core import api_client as api

    async def guarded(request):
        if str(request.url) == private:
            reason, _ = await api.resolve_public_url(private)
            assert reason
            raise api.PublicURLRejected(reason, request=request)
        return respond(request)

    try:
        for allow, expected_calls in ((False, [official]), (True, [private]), (False, [])):
            c.allow_private_urls = allow
            c._http = private_http if allow else source_http
            calls.clear()
            with patch(
                "core.sources.http.public_url_transport", return_value=httpx.MockTransport(guarded)
            ):
                bundle = await c._resilient_de_bundle("pc")
            check(
                f"DE 回环镜像 allow_private_urls={allow} 按当前策略预检及采用缓存",
                calls == expected_calls
                and de_worldstate._ms(bundle["timestamp"]) == (raw["Time"] + int(allow)) * 1000,
            )
    finally:
        await c.close()

    await private_http.aclose()
    c = make_client(de_worldstate_url=mirror)
    await c._http.aclose()

    def redirect(request):
        assert str(request.url) == mirror
        return httpx.Response(302, headers={"Location": private})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=True)
    try:
        with patch(
            "core.sources.http.public_url_transport", return_value=httpx.MockTransport(redirect)
        ):
            try:
                await c._de_raw()
            except WarframeAPIError as exc:
                check(
                    "DE 自填镜像拒绝重定向，错误保留数据源和状态且隐藏地址",
                    "DE 世界状态" in public_error_text(exc)
                    and "HTTP 302" in str(exc)
                    and all(word not in str(exc) for word in ("de.test", "secret", "127.0.0.1")),
                )
            else:
                check("DE 自填镜像拒绝重定向", False)
    finally:
        await c.close()


async def t_wm_auction_failure_boundaries():
    """真实 HTTP 边界：非400失败不删除词条，重试次数由调用方决定。"""
    from unittest.mock import patch

    clock = VirtualWMClock()
    no_sleep = clock.sleep

    for status in (429, 401, 403, 404, 500, "timeout"):
        for retries in (0, 1):
            calls = []

            def respond(request):
                calls.append(dict(request.url.params))
                if status == "timeout":
                    raise httpx.ReadTimeout("fixture", request=request)
                return httpx.Response(status)

            c = make_client()
            await c._http.aclose()
            c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
            try:
                with (
                    patch("core.api_client.asyncio.sleep", no_sleep),
                    patch("core.api_client.time.monotonic", clock.monotonic),
                ):
                    result = (
                        await asyncio.gather(
                            c.wm_riven_auctions(
                                "fixture",
                                positives=("multishot",),
                                sorts=("price_asc",),
                                retries=retries,
                            ),
                            return_exceptions=True,
                        )
                    )[0]
                expected = 1 if status in (429, 401, 403, 404) else retries + 1
                check(
                    f"拍卖{status}/retries={retries}不去词条且遵循重试次数",
                    isinstance(result, WarframeAPIError)
                    and len(calls) == expected
                    and all(x.get("positive_stats") == "multishot" for x in calls),
                    f"calls={calls}",
                )
                if status == 429:
                    check(
                        "拍卖429保留HTTP状态cause",
                        isinstance(result.__cause__, httpx.HTTPStatusError)
                        and result.__cause__.response.status_code == 429,
                    )
            finally:
                await c.close()


async def t_wm_auction_attribute_fallback():
    from unittest.mock import patch

    clock = VirtualWMClock()
    no_sleep = clock.sleep

    for allowed, require_negative in ((True, False), (False, False), (True, True)):
        calls = []
        timeouts = []

        def respond(request):
            params = dict(request.url.params)
            calls.append(params)
            timeouts.append(request.extensions["timeout"])
            if "positive_stats" in params or "negative_stats" in params:
                return httpx.Response(400)
            return httpx.Response(503)

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            with (
                patch("core.api_client.asyncio.sleep", no_sleep),
                patch("core.api_client.time.monotonic", clock.monotonic),
            ):
                result = (
                    await asyncio.gather(
                        c.wm_riven_auctions(
                            "fixture",
                            positives=() if require_negative else ("multishot",),
                            require_negative=require_negative,
                            sorts=("price_asc",),
                            retries=0,
                            allow_attribute_fallback=allowed,
                            timeout=1.5,
                        ),
                        return_exceptions=True,
                    )
                )[0]
            check(
                f"拍卖400回退开关={allowed}/任意负={require_negative}遵循retries=0和timeout",
                isinstance(result, WarframeAPIError)
                and len(calls) == (2 if allowed else 1)
                and all(all(v == 1.5 for v in item.values()) for item in timeouts)
                and (
                    not allowed or not {"positive_stats", "negative_stats"}.intersection(calls[-1])
                ),
                f"calls={calls},timeouts={timeouts}",
            )
        finally:
            await c.close()

    # 常规wr仍兼容400词条拒绝；降序任何错误不得再加一次去条件请求。
    for failure in (400, 429, 500, "timeout", "envelope"):
        calls = []

        def respond(request):
            params = dict(request.url.params)
            calls.append(params)
            if params["sort_by"] == "price_asc":
                if "positive_stats" in params:
                    return httpx.Response(400)
                return httpx.Response(200, json={"payload": {"auctions": [{"id": "asc"}]}})
            if failure == "timeout":
                raise httpx.ReadTimeout("fixture", request=request)
            if failure == "envelope":
                return httpx.Response(200, json={"error": "fixture"})
            return httpx.Response(failure)

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            with (
                patch("core.api_client.asyncio.sleep", no_sleep),
                patch("core.api_client.time.monotonic", clock.monotonic),
            ):
                result = await c.wm_riven_auctions(
                    "fixture",
                    positives=("multishot",),
                    retries=0,
                )
            check(
                f"升序400兼容回退且降序{failure}保留升序、不再去条件",
                result == [{"id": "asc"}]
                and len(calls) == 3
                and calls[-1].get("positive_stats") == "multishot",
                f"calls={calls}",
            )
        finally:
            await c.close()


async def t_wm_auction_cooldown():
    from types import SimpleNamespace
    from unittest.mock import patch

    for retry_after, duration in (
        (None, 90),
        ("12", 12),
        ("0000000000012", 12),
        ("999999999999", 999999999999),
        ("nan", 90),
        ("-3", 90),
        ("1.5", 90),
    ):
        clock = [100.0]

        async def no_sleep(seconds):
            clock[0] += seconds

        calls = []

        def respond(request):
            params = dict(request.url.params)
            calls.append((request.url.path, params))
            if params.get("weapon_url_name") == "limited":
                headers = {} if retry_after is None else {"Retry-After": retry_after}
                return httpx.Response(429, headers=headers)
            return httpx.Response(200, json={"payload": {"auctions": [{"id": "cached"}]}})

        c = make_client()
        await c._http.aclose()
        c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            with (
                market_clock(SimpleNamespace(monotonic=lambda: clock[0])),
                patch("core.api_client.asyncio.sleep", no_sleep),
            ):
                cached = await c.wm_riven_auctions("cached", sorts=("price_asc",), retries=0)
                limited = (
                    await asyncio.gather(
                        c.wm_riven_auctions(
                            "limited", positives=("multishot",), sorts=("price_asc",), retries=0
                        ),
                        return_exceptions=True,
                    )
                )[0]
                blocked = (
                    await asyncio.gather(
                        c.wm_lich_auctions("different", element="heat"),
                        return_exceptions=True,
                    )
                )[0]
                hit = await c.wm_riven_auctions("cached", sorts=("price_asc",), retries=0)
                other = (
                    await asyncio.gather(
                        c._fetch_json(f"{c.wm_base}/items", ttl=30, wm_rate_limit=True),
                        return_exceptions=True,
                    )
                )[0]
                clock[0] += duration - 0.1
                still_blocked = (
                    await asyncio.gather(
                        c.wm_riven_auctions("different", sorts=("price_asc",), retries=0),
                        return_exceptions=True,
                    )
                )[0]
                count_before_expiry = len(calls)
                clock[0] += 0.2
                recovered = await c.wm_riven_auctions("different", sorts=("price_asc",), retries=0)
            check(
                f"拍卖冷却Retry-After={retry_after}跨条件/玄骸、缓存可用、其他WM也冷却、到期恢复",
                isinstance(limited, WarframeAPIError)
                and isinstance(blocked, WarframeAPIError)
                and isinstance(still_blocked, WarframeAPIError)
                and hit == cached
                and isinstance(other, WarframeAPIError)
                and count_before_expiry == 2
                and len(calls) == 3
                and recovered == cached,
                f"calls={calls},before_expiry={count_before_expiry}",
            )
        finally:
            await c.close()

    # 当前请求已发出后，另一个在途请求建立了更长冷却；迟到429不能缩短它。
    c = make_client()
    await c._http.aclose()

    def late_429(request):
        c._wm_auction_cool_until = 400.0
        return httpx.Response(429, headers={"Retry-After": "12"})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(late_429))
    try:
        with market_clock(SimpleNamespace(monotonic=lambda: 100.0)):
            result = (
                await asyncio.gather(
                    c.wm_riven_auctions("late", sorts=("price_asc",), retries=0),
                    return_exceptions=True,
                )
            )[0]
        check(
            "迟到拍卖429不缩短已有更长冷却",
            isinstance(result, WarframeAPIError) and c._wm_auction_cool_until == 400.0,
            f"cool_until={c._wm_auction_cool_until}",
        )
    finally:
        await c.close()

    # 第二请求已进入WM节流等待，首请求随后429；等待结束必须再次检查冷却。
    first_entered, release_first, queued, first_finished = (asyncio.Event() for _ in range(4))
    calls = []

    async def respond(request):
        calls.append(str(request.url))
        first_entered.set()
        await release_first.wait()
        return httpx.Response(429)

    async def queued_sleep(_seconds):
        queued.set()
        await first_finished.wait()

    c = make_client()
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    tasks = []
    try:
        with (
            market_clock(SimpleNamespace(monotonic=lambda: 100.0)),
            patch("core.api_client.asyncio.sleep", queued_sleep),
        ):
            tasks.append(
                asyncio.create_task(c.wm_riven_auctions("first", sorts=("price_asc",), retries=0))
            )
            await first_entered.wait()
            tasks.append(
                asyncio.create_task(c.wm_riven_auctions("queued", sorts=("price_asc",), retries=0))
            )
            await queued.wait()
            release_first.set()
            first = (await asyncio.gather(tasks[0], return_exceptions=True))[0]
            first_finished.set()
            second = (await asyncio.gather(tasks[1], return_exceptions=True))[0]
        check(
            "WM排队请求在等待结束后再次检查拍卖冷却",
            len(calls) == 1
            and isinstance(first, WarframeAPIError)
            and isinstance(second, WarframeAPIError),
        )
    finally:
        release_first.set()
        first_finished.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        await c.close()


async def t_wm_bounded_gate():
    """从公开请求入口验证额度和槽的超时、取消、关闭及归还。"""
    from types import SimpleNamespace
    from unittest.mock import patch
    from test_messaging import deadline_after

    entered, resume = asyncio.Event(), asyncio.Event()

    async def exercise(request, action):
        entered.clear()
        resume.clear()
        task = asyncio.create_task(request)
        try:
            await asyncio.wait_for(entered.wait(), 10)
            assert not task.done()
            if action == "cancel":
                task.cancel()
            if action == "close":
                c.begin_close()
            resume.set()
            (result,) = await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 10)
            if action == "cancel":
                assert task.cancelled()
            return result
        finally:
            resume.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    clock = VirtualWMClock()
    clock.value = 100.0
    calls = []
    c = make_client(timeout=15)
    await c._http.aclose()

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"payload": {"auctions": []}})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    c._wm_auction_tokens = 0.0
    c._wm_auction_updated = clock.value

    async def wait_quota(delay):
        assert delay == 0.25
        entered.set()
        await resume.wait()
        await clock.sleep(delay)

    local = SimpleNamespace(**(vars(asyncio) | {"sleep": wait_quota}))
    try:
        with market_clock(clock, local):
            for action in ("timeout", "cancel", "close"):
                result = await exercise(
                    c.wm_riven_auctions(action, sorts=("price_asc",), retries=0, timeout=0.25),
                    action,
                )
                if action != "cancel":
                    assert isinstance(result, WarframeAPIError)
                    assert ("额度繁忙" if action == "timeout" else "已关闭") in str(result)
                check(f"额度等待 {action} 不GET且不漏槽", not calls and c._wm_slots._value == 3)
    finally:
        await c.close()

    release, occupied = asyncio.Event(), asyncio.Event()
    sends = []

    async def held(request):
        sends.append(str(request.url))
        if len(sends) == 3:
            occupied.set()
        await release.wait()
        return httpx.Response(200, json={"data": []})

    c = make_client(timeout=15)
    # 隔离槽门禁，让三条普通查询占满真实 HTTP 槽。
    c.WM_MIN_INTERVAL_S = 0
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(held))
    tasks = []
    try:
        tasks = [asyncio.create_task(c.wm_orders(str(i), "pc")) for i in range(3)]
        await asyncio.wait_for(occupied.wait(), 10)
        clock.value = float(int(c._wm_last) + 2)
        acquire = c._wm_slots.acquire

        async def acquire_slot():
            assert c._wm_slots.locked()
            entered.set()
            return await acquire()

        local = SimpleNamespace(
            **(vars(asyncio) | {"wait_for": deadline_after(resume, c._wm_gate_timeout)})
        )
        with (
            patch.object(c._wm_slots, "acquire", acquire_slot),
            market_clock(clock, local),
        ):
            for action in ("timeout", "cancel", "close"):
                result = await exercise(c.wm_orders(action, "pc"), action)
                if action != "cancel":
                    assert isinstance(result, WarframeAPIError)
                    assert ("额度繁忙" if action == "timeout" else "已关闭") in str(result)
                check(f"三槽占满 {action} 不发第四次GET", len(sends) == 3 and c._wm_slots.locked())
        release.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        check(
            "槽等待取消关闭到期不GET且收尾回到3槽",
            isinstance(result, WarframeAPIError)
            and "已关闭" in str(result)
            and len(sends) == 3
            and c._wm_slots._value == 3,
        )
    finally:
        release.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await c.close()


async def t_wm_origin_normalization():
    import time

    c = make_client(wm_base="https://WM.EXAMPLE/v1", wm_v2_base="https://WM.EXAMPLE/v2")
    calls = []
    await c._http.aclose()

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    c._wm_auction_cool_until = time.monotonic() + 900
    try:
        for url in ("https://wm.example/v1/items", "HTTPS://WM.EXAMPLE:443/v2/items"):
            result = (
                await asyncio.gather(
                    c._fetch_json(url, ttl=30, wm_rate_limit=False), return_exceptions=True
                )
            )[0]
            check(
                "WM大小写与默认443归属同一origin/" + url,
                isinstance(result, WarframeAPIError) and not calls,
            )
        for url in (
            "https://wm.example.evil/v1/items",
            "https://wm.example/v1evil/items",
            "https://wm.example:444/v1/items",
        ):
            result = await c._fetch_json(url, ttl=30, wm_rate_limit=False)
            check("WM伪前缀或不同端口不误判/" + url, result == {"ok": True})
        check("origin兜底只阻断真实WM", len(calls) == 3)
    finally:
        await c.close()


async def t_wm_waiting_auction_and_http_policy():
    from unittest.mock import patch

    clock = VirtualWMClock()
    parked, resume = asyncio.Event(), asyncio.Event()
    sent = []
    policy = [200, 200, 200, 200, 503]

    async def respond(request):
        sent.append(request.url.path)
        status = policy.pop(0)
        return httpx.Response(
            status,
            headers={"Retry-After": "900"} if status == 503 else {},
            json={"payload": {"auctions": []}, "data": [{"id": "probe", "slug": "probe"}]},
        )

    async def sleep(seconds):
        deadline = clock.value + seconds
        if seconds > 1:
            parked.set()
            await resume.wait()
        clock.value = max(clock.value, deadline)

    c = make_client()
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    task = None
    try:
        with (
            patch("core.api_client.time.monotonic", clock.monotonic),
            patch("core.api_client.asyncio.sleep", sleep),
        ):
            await c.wm_riven_auctions("a", sorts=("price_asc",), retries=0)
            await c.wm_riven_auctions("b", sorts=("price_asc",), retries=0)
            task = asyncio.create_task(c.wm_riven_auctions("c", sorts=("price_asc",), retries=0))
            await parked.wait()
            await c.wm_items()
            check(
                "拍卖等额度不占锁槽堵普通查询",
                len(sent) == 3 and c._wm_slots._value == 3 and not c._wm_lock.locked(),
            )
            resume.set()
            await task
            before = clock.value
            result = (await asyncio.gather(c.wm_orders("503", "pc"), return_exceptions=True))[0]
            check(
                "503 Retry-After共享长冷却不重试",
                isinstance(result, WarframeAPIError)
                and len(sent) == 5
                and c._wm_auction_cool_until >= before + 900,
            )
    finally:
        resume.set()
        if task:
            await asyncio.gather(task, return_exceptions=True)
        await c.close()

    sends = []
    c = make_client()
    await c._http.aclose()

    def redirect(request):
        sends.append(request.url)
        return httpx.Response(302, headers={"Location": "/uncounted"})

    c._http = httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=True)
    try:
        result = (await asyncio.gather(c.wm_items(), return_exceptions=True))[0]
        check("WM重定向不产生未计数HTTP", isinstance(result, WarframeAPIError) and len(sends) == 1)
    finally:
        await c.close()


async def t_wm_slot_cancellation():
    from unittest.mock import patch

    clock = VirtualWMClock()
    real_sleep = asyncio.sleep
    entered = asyncio.Event()
    release = asyncio.Event()
    active = 0
    peak = 0

    async def respond(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        if active == 3:
            entered.set()
        try:
            await release.wait()
            return httpx.Response(200, json={"data": []})
        finally:
            active -= 1

    async def advance(seconds):
        await clock.sleep(seconds)
        await real_sleep(0)

    c = make_client()
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    tasks = []
    try:
        with (
            patch("core.api_client.time.monotonic", clock.monotonic),
            patch("core.api_client.asyncio.sleep", advance),
        ):
            tasks = [asyncio.create_task(c.wm_orders(str(i), "pc")) for i in range(5)]
            await asyncio.wait_for(entered.wait(), 2)
            await real_sleep(0)
            check("WM所有入口最多3在途", peak == 3 and active == 3)
            tasks[0].cancel()
            await real_sleep(0)
            c.begin_close()
            release.set()
            results = await asyncio.gather(*tasks, return_exceptions=True)
            check("取消与关闭释放所有槽", c._wm_slots._value == 3 and active == 0)
            check(
                "等待槽后重查关闭不发新HTTP",
                peak == 3 and any(isinstance(r, WarframeAPIError) for r in results),
            )
    finally:
        release.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await c.close()


async def t_wm_shared_governor():
    from unittest.mock import patch
    import math

    check("Retry-After长秒数不截断", wm_retry_after_seconds("000999999") == 999999)
    check("Retry-After超长数字安全", math.isinf(wm_retry_after_seconds("9" * 5000)))
    check(
        "Retry-After HTTP-date",
        wm_retry_after_seconds("Wed, 21 Oct 2015 07:28:00 GMT", now=1445412420) == 60,
    )
    check(
        "Retry-After旧HTTP-date",
        wm_retry_after_seconds("Wed Oct 21 07:28:00 2015", now=1445412420) == 60,
    )
    check("Retry-After无效回落", wm_retry_after_seconds("-1") == 90)
    clock = VirtualWMClock()
    sends = []
    statuses = [200, 200, 200, 200, 503, 200, 429]

    def respond(request):
        sends.append((clock.value, request.url.path))
        return httpx.Response(statuses.pop(0), json={"payload": {"auctions": []}, "data": []})

    c = make_client()
    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with (
            patch("core.api_client.time.monotonic", clock.monotonic),
            patch("core.api_client.asyncio.sleep", clock.sleep),
        ):
            for slug in ("a", "b", "c"):
                await c.wm_riven_auctions(slug, sorts=("price_asc",), retries=0)
            await c._fetch_json(c.wm_v2_base + "/items", ttl=30, wm_rate_limit=False)
            await c.wm_orders("fixture", "pc")
            try:
                await c.wm_statistics("fixture")
            except WarframeAPIError:
                pass
            times = [t for t, _ in sends]
            check(
                "共享出口普通间隔严格低于3/s",
                all(b - a >= 0.349999 for a, b in zip(times, times[1:])),
                str(times),
            )
            # 浮点单调时钟相减可能留下尾差，与上面的间隔断言共用 1 微秒容差。
            check(
                "拍卖双burst后等待补额",
                times[1] - times[0] < 1 and times[2] - times[0] >= 15 - 1e-6,
                str(times),
            )
            check("网络重试重新计额度", len(sends) == 7, str(sends))
            hit = await c._fetch_json(c.wm_v2_base + "/items", ttl=30, wm_rate_limit=False)
            check("429期间缓存仍可读", hit.get("data") == [] and len(sends) == 7)
            try:
                await c.wm_orders("blocked", "pc")
            except WarframeAPIError:
                pass
            check("普通429阻断其它WM出口", len(sends) == 7)
            check("出口释放所有在途槽", c._wm_slots._value == 3)
    finally:
        await c.close()


async def t_data_source_probe():
    """数据源探测：网络全部 MockTransport，不使用业务缓存或刷新入口。"""
    import time
    from unittest.mock import patch

    from core.api_client import COMMUNITY_VALENCE_URLS

    c = make_client()
    source_http = c._http
    calls = []

    def success(request):
        calls.append(request)
        return httpx.Response(200, content=b"not-json")

    async def transport(handler, *, redirects=True):
        if c._http is not source_http:
            await c._http.aclose()
        c._http = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=redirects
        )

    try:
        await transport(success)
        result = await c.probe_data_source("community")
        check(
            "探测社区完整枚举四通道",
            result["ok"] and len(calls) == len(COMMUNITY_VALENCE_URLS) == 4,
        )
        check(
            "探测社区沿用真实候选顺序",
            [str(r.url).split("&cb=")[0] for r in calls] == list(COMMUNITY_VALENCE_URLS),
        )
        check(
            "探测GitHubAPI使用raw媒体头",
            calls[1].headers["Accept"] == "application/vnd.github.raw+json",
        )
        check("社区首通道超时按总预算分摊", 0 < calls[0].extensions["timeout"]["read"] <= 7.5)
        clock = [100.0]
        calls.clear()

        def exhaust_budget(request):
            calls.append(request)
            clock[0] += 31.0
            return httpx.Response(200)

        await transport(exhaust_budget)
        with patch("core.api_client.time.monotonic", lambda: clock[0]):
            result = await c.probe_data_source("community")
        check(
            "社区预算耗尽仍列出后续通道且不请求",
            len(calls) == 1
            and len(result["attempts"]) == 4
            and all(
                row.get("skipped_reason") == "budget_exhausted" for row in result["attempts"][1:]
            ),
        )
        await transport(success)
        result = await c.probe_data_source("worldstate")
        check("世界状态探测不解析业务正文", result["ok"])
        from core.api_client import DEFAULT_DE_WORLDSTATE

        mirror = "https://probe.test:8443/secret-path/worldState.php?token=secret-query"
        private = "http://127.0.0.1/secret-path"
        c.de_worldstate_url = f"{mirror},\n {DEFAULT_DE_WORLDSTATE}, {private}"
        from core import api_client

        def public_fixture(request):
            if str(request.url) in (mirror, DEFAULT_DE_WORLDSTATE):
                return success(request)
            raise api_client.PublicURLRejected("fixture private", request=request)

        calls.clear()
        with (
            patch.object(c, "_http", source_http),
            patch(
                "core.sources.http.public_url_transport",
                side_effect=lambda *_: httpx.MockTransport(public_fixture),
            ),
        ):
            result = await c.probe_data_source("worldstate")
        check(
            "DE 探测逐条列出结果，公开镜像仅回传 origin，回环地址跳过",
            [str(r.url) for r in calls] == [mirror, DEFAULT_DE_WORLDSTATE]
            and [row["label"] for row in result["attempts"]]
            == ["DE 镜像 1", "DE 官方", "DE 镜像 2"]
            and [row["url"] for row in result["attempts"]]
            == ["https://probe.test:8443", "https://api.warframe.com", ""]
            and result["attempts"][2].get("skipped_reason") == "private_url"
            and "secret" not in str(result),
        )
        c.allow_private_urls = True
        calls.clear()
        result = await c.probe_data_source("worldstate")
        check(
            "DE 探测允许内网时请求全部地址并隐藏自填镜像 URL",
            [str(r.url) for r in calls] == [mirror, DEFAULT_DE_WORLDSTATE, private]
            and all(row["ok"] for row in result["attempts"])
            and [row["url"] for row in result["attempts"]] == ["", "https://api.warframe.com", ""],
        )
        c.de_worldstate_url = DEFAULT_DE_WORLDSTATE
        c.allow_private_urls = False
        c.worldsource = "warframestat"
        result = await c.probe_data_source("worldstate", "ps4")
        check(
            "世界状态探测使用指定平台", result["ok"] and calls[-1].url.path.endswith("/ps4/events")
        )
        c.community_base = "https://custom.example/secret"
        c.allow_private_urls = True
        calls.clear()
        result = await c.probe_data_source("community")
        check(
            "自填社区探测不回退且地址脱敏",
            len(calls) == 1 and result["attempts"][0]["url"] == "",
        )

        def redirect(request):
            calls.append(request)
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/private"})

        calls.clear()
        await transport(redirect)
        result = await c.probe_data_source("community")
        check("自填社区拒绝私网重定向", not result["ok"] and len(calls) == 1)
        calls.clear()
        c.allow_private_urls = False
        c.community_base = "http://127.0.0.1/private"
        with patch.object(c, "_http", source_http):
            result = await c.probe_data_source("community")
        check(
            "自填社区私网请求前拦截",
            not result["ok"]
            and not calls
            and not result["attempts"][0]["url"]
            and result["attempts"][0].get("skipped_reason") == "private_url"
            and "受限网络" in result["attempts"][0]["error"],
        )

        def public_redirect(request):
            calls.append(request)
            if request.url.path != "/probe-final":
                return httpx.Response(302, headers={"Location": "/probe-final"})
            return httpx.Response(200)

        c.community_base = ""
        calls.clear()
        await transport(public_redirect)
        result = await c.probe_data_source("community")
        check(
            "默认社区镜像继承合法重定向",
            sum(row["ok"] for row in result["attempts"]) == 3 and len(calls) == 7,
        )
        calls.clear()
        result = await c.probe_data_source("worldstate")
        check("世界状态继承合法重定向", result["ok"] and len(calls) == 2)
        calls.clear()
        result = await c.probe_data_source("market")
        check("WM保持真实链拒绝重定向", not result["ok"] and len(calls) == 1)
        c._wm_last = time.monotonic()
        before = len(calls)
        result = await c.probe_data_source("market")
        check(
            "WM繁忙探测零请求", result["skipped_reason"] == "wm_quota_busy" and len(calls) == before
        )
        c._wm_last = -float("inf")
        c._wm_auction_cool_until = time.monotonic() + 60
        result = await c.probe_data_source("market")
        check(
            "WM冷却探测零请求统一原因",
            result["skipped_reason"] == "wm_quota_busy" and len(calls) == before,
        )
        c._wm_auction_cool_until = 0
        await transport(lambda request: httpx.Response(429, headers={"Retry-After": "25"}))
        result = await c.probe_data_source("market")
        check(
            "WM探测429反馈共享冷却并归还槽",
            not result["ok"]
            and c._wm_auction_cool_until > time.monotonic() + 24
            and c._wm_slots._value == 3,
        )
        started = asyncio.Event()

        async def blocking(request):
            started.set()
            await asyncio.Event().wait()

        await transport(blocking)
        c._wm_auction_cool_until = 0
        c._wm_last = -float("inf")
        task = asyncio.create_task(c.probe_data_source("market"))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        check("WM探测取消归还槽", c._wm_slots._value == 3)

        def wiki_response(request):
            calls.append(request)
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        "status": "ok",
                        "solution": {"status": 201, "headers": {}, "response": "source"},
                    },
                )
            return httpx.Response(403)

        calls.clear()
        await transport(wiki_response)
        c._flare_enabled = False
        result = await c.probe_data_source("wiki")
        check("wiki关闭FS不发请求", result["skipped_reason"] == "disabled" and not calls)
        c._flare_enabled = True
        with patch.object(c, "WIKI_MIN_INTERVAL_S", 0):
            result = await c.probe_data_source("wiki")
        check(
            "wiki探测复用FS且不伪造源站状态",
            result["ok"]
            and result["attempts"][0]["via"] == "flaresolverr"
            and result["attempts"][0]["status"] is None,
        )
        check(
            "探测不写FS或业务源缓存",
            not c._flare_cache and not c.__dict__.get("_wiki_source_cache") and not c.community_log,
        )
        await transport(lambda request: httpx.Response(503))
        result = await c.probe_data_source("worldstate")
        check("探测HTTP错误返回失败", not result["ok"] and result["attempts"][0]["status"] == 503)

        def timeout(request):
            raise httpx.ReadTimeout("secret", request=request)

        await transport(timeout)
        result = await c.probe_data_source("worldstate")
        check("探测超时脱敏失败", not result["ok"] and "secret" not in str(result))
        commands = []

        def broken_fs(request):
            if request.method == "POST":
                commands.append(json.loads(request.content)["cmd"])
                return httpx.Response(200, json={"status": "error", "message": "session not found"})
            return httpx.Response(403)

        await transport(broken_fs)
        c._flare_url = ""
        with patch.object(c, "WIKI_MIN_INTERVAL_S", 0):
            result = await c.probe_data_source("wiki")
        check("wiki探测FS失败不恢复会话不切候选", not result["ok"] and commands == ["request.get"])
        calls.clear()

        def close_on_response(request):
            calls.append(request)
            c.begin_close()
            return httpx.Response(403)

        await transport(close_on_response)
        closed = False
        try:
            with patch.object(c, "WIKI_MIN_INTERVAL_S", 0):
                await c.probe_data_source("wiki")
        except WarframeAPIError:
            closed = True
        check("wiki探测关闭后不转FS", closed and len(calls) == 1)
        c._closing = False
        calls.clear()
        await transport(close_on_response)
        closed = False
        try:
            await c.probe_data_source("community")
        except WarframeAPIError:
            closed = True
        check("社区探测关闭后不打下一通道", closed and len(calls) == 1)
        c._closing = False
        calls.clear()
        await transport(success)

        async def close_before_post(url):
            c.begin_close()

        closed = False
        with patch.object(c, "_wiki_wait", close_before_post):
            try:
                await c.fetch_via_flaresolver(
                    "https://wiki.warframe.com/w/Coda_Weapons?action=raw",
                    ttl=0,
                    cache_result=False,
                    probe_only=True,
                )
            except WarframeAPIError:
                closed = True
        check("FS探测post前检查关闭闸门", closed and not calls)
    finally:
        await source_http.aclose()
        await c.close()


async def t_close_drains_worldstate_workers():
    import threading
    from unittest.mock import AsyncMock, patch
    from core import de_worldstate

    c = make_client()
    mock_get(c.http, AsyncMock(return_value=FakeResponse(payload={"ActiveMissions": []})))
    loop = asyncio.get_running_loop()
    started, release = asyncio.Event(), threading.Event()

    def parse(raw):
        loop.call_soon_threadsafe(started.set)
        assert release.wait(5)
        return {"fissures": []}

    with patch.object(de_worldstate, "parse_worldstate", side_effect=parse):
        query = asyncio.create_task(c.fissures("pc"))
        try:
            await asyncio.wait_for(started.wait(), 2)
            query.cancel()
            await asyncio.gather(query, return_exceptions=True)
            closing = asyncio.create_task(c.close())
            await asyncio.sleep(0)
            check("客户端关闭等待已无调用方的世界状态解析", not closing.done())
        finally:
            release.set()
            await c.close()
        await closing
        (result,) = await asyncio.gather(c.fissures("pc"), return_exceptions=True)
        check(
            "关闭后解析已退出且不发布旧代结果",
            not c._ws_parse_tasks and not c._ws_parsed and isinstance(result, WarframeAPIError),
        )


async def t_community_history_is_bounded():
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock

    c = make_client(worldsource="warframestat", allow_private_urls=True)
    c.WS_CACHE_LIMIT = 3
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "fissures": [],
        "sortie": {},
        "nightwave": {},
        "voidTrader": {},
        "constructionProgress": {"fomorianProgress": 0, "razorbackProgress": 0},
    }
    mock_get(c.http, AsyncMock())
    try:
        for i in range(8):
            c.worldstate_base = f"https://community.test/{i}"
            c.http.get.return_value = FakeResponse(payload=payload)
            assert await c.fissures("pc") == []
            c.http.get.return_value = FakeResponse(payload={})
            (failure,) = await asyncio.gather(c.fissures("ps4"), return_exceptions=True)
            assert isinstance(failure, WarframeAPIError)
        last_calls = c.http.get.await_count
        assert await c.fissures("pc") == []
        (failure,) = await asyncio.gather(c.fissures("ps4"), return_exceptions=True)
        check(
            "社区源变更后成功快照、转换结果和失败冷却有界，近期结果仍复用",
            max(len(c._ws_last_good), len(c._ws_failure_until), len(c._ws_parsed))
            <= c.WS_CACHE_LIMIT
            and isinstance(failure, WarframeAPIError)
            and c.http.get.await_count == last_calls,
        )
    finally:
        await c.close()


async def t_close_cancels_manual_crawls():
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from core import paths

    c = make_client()
    entered = [asyncio.Event(), asyncio.Event()]

    async def block(started):
        started.set()
        await asyncio.Event().wait()

    with TemporaryDirectory() as folder, patch.object(paths, "_RUN", Path(folder)):
        c.crawl_wm_ranks = lambda: block(entered[0])
        c.crawl_riven_realtime = lambda: block(entered[1])
        c.start_rank_crawl()
        c.start_riven_rt_crawl()
        tasks = (c._rank_crawl_task, c._riven_rt_crawl_task)
        try:
            await asyncio.wait_for(asyncio.gather(*(event.wait() for event in entered)), 2)
            await c.close()
            check("关闭连接池时两类手动抓取均已取消并退出", all(task.cancelled() for task in tasks))
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await c.close()


async def t_wm_partial_detail_and_riven_table():
    from unittest.mock import AsyncMock

    for kind, bad, good in (
        ("detail", [], {"slug": "part", "setRoot": False}),
        ("detail", {"message": "partial"}, {"slug": "part"}),
        ("detail", {"slug": "part", "setRoot": "false"}, {"slug": "part", "setRoot": False}),
        (
            "detail",
            {"slug": "part", "setRoot": True, "setParts": "bp"},
            {"slug": "part", "setRoot": True, "setParts": ["bp"]},
        ),
        ("weapons", {"message": "partial"}, [{"slug": "vectis"}]),
        ("weapons", [{"slug": "vectis"}, None], [{"slug": "vectis"}]),
    ):
        c = make_client()
        c.WM_MIN_INTERVAL_S = 0
        mock_get(
            c.http,
            AsyncMock(side_effect=[FakeResponse(payload={"data": value}) for value in (bad, good)]),
        )

        def call():
            return c.wm_item_detail("part") if kind == "detail" else c.wm_riven_weapon_slugs()

        try:
            (error,) = await asyncio.gather(call(), return_exceptions=True)
            check(
                f"WM {kind} 残缺响应进入统一错误且不缓存",
                isinstance(error, WarframeAPIError) and not c.cache._store,
            )
            (recovered,) = await asyncio.gather(call(), return_exceptions=True)
            expected = (
                recovered.get("set_parts") == good.get("setParts", [])
                if kind == "detail" and isinstance(recovered, dict)
                else recovered == {"vectis"}
            )
            check(
                f"WM {kind} 下次请求可在上游恢复后取到正常数据",
                expected and c.http.get.await_count == 2,
            )
        finally:
            await c.close()


async def t_weekly_refresh_preserves_valid_snapshot():
    from tempfile import TemporaryDirectory
    from unittest.mock import AsyncMock, patch
    from core import api_client as api, paths

    c = make_client()
    good = [{"itemType": "Rifle Riven Mod", "compatibility": "Vectis", "median": 30}]
    req = httpx.Request("GET", "https://weekly.test")
    mock_get(c.http, AsyncMock())
    try:
        with TemporaryDirectory() as folder, patch.object(paths, "_RUN", Path(folder)):
            c.http.get.return_value = httpx.Response(200, json=good, request=req)
            assert (await c.de_weekly_rivens("pc", force=True))["entries"] == good
            path = paths.write_path(api.RIVEN_WEEKLY_NAME)
            original = path.read_bytes()
            clock = VirtualWMClock()
            for bad in (
                [],
                {"error": "unavailable"},
                [good[0], None],
                [{}],
                [{**good[0], "pop": "broken"}],
                [{**good[0], "itemType": []}],
                [{"compatibility": None}],
            ):
                c.http.get.return_value = httpx.Response(200, json=bad, request=req)
                clock.value += api._WEEKLY_REFRESH_SECONDS + 1
                with patch.object(api.time, "monotonic", clock.monotonic):
                    (error,) = await asyncio.gather(
                        c.de_weekly_rivens("pc", force=True), return_exceptions=True
                    )
                check(
                    "DE 周报坏响应保留上次完整文件",
                    isinstance(error, WarframeAPIError) and path.read_bytes() == original,
                )
            c.http.get.return_value = httpx.Response(200, json=good, request=req)
            old = json.loads(original)
            path.write_text(json.dumps({**old, "entries": [None]}))
            c.http.get.reset_mock()
            result = await c.de_weekly_rivens()
            check(
                "已有残缺缓存回源修复后才命中",
                result["entries"] == good
                and await c.de_weekly_rivens() == result
                and c.http.get.await_count == 1,
            )
    finally:
        await c.close()


async def t_weekly_concurrent_refresh():
    from tempfile import TemporaryDirectory
    from unittest.mock import AsyncMock, patch
    from core import paths

    c = make_client()
    entered, release = asyncio.Event(), asyncio.Event()

    async def respond(url, **kw):
        entered.set()
        await release.wait()
        return httpx.Response(
            200, json=[{"compatibility": "Vectis", "median": 30}], request=httpx.Request("GET", url)
        )

    mock_get(c.http, AsyncMock(side_effect=respond))
    try:
        with TemporaryDirectory() as folder, patch.object(paths, "_RUN", Path(folder)):
            first = asyncio.create_task(c.de_weekly_rivens("ps", force=True))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                reader = asyncio.create_task(c.de_weekly_rivens("ps4"))
                second = asyncio.create_task(c.de_weekly_rivens("PS4", force=True))
                await asyncio.sleep(0)
                first.cancel()
                await asyncio.gather(first, return_exceptions=True)
            finally:
                release.set()
            a, b = await asyncio.gather(second, reader)
            check(
                "同平台冷缓存读取复用在途刷新，别名不重复请求或落盘",
                a == b
                and (await c.de_weekly_rivens("ps", force=True)).get("refresh_cached")
                and c.http.get.await_count == 1,
            )
    finally:
        await c.close()


async def t_weekly_fallback_and_completion_clock():
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace
    from unittest.mock import patch
    import time
    from core import api_client as api, paths

    c = make_client()
    entered, release = asyncio.Event(), asyncio.Event()
    count = {"PC": 0, "PS4": 0}
    clock = VirtualWMClock()
    fail = False

    async def respond(request):
        platform = "PC" if "weeklyRivensPC" in request.url.path else "PS4"
        count[platform] += 1
        if platform == "PS4":
            return httpx.Response(404)
        entered.set()
        await release.wait()
        return (
            httpx.Response(500)
            if fail
            else httpx.Response(200, json=[{"compatibility": "Vectis", "median": 10}])
        )

    await c._http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with (
            TemporaryDirectory() as folder,
            patch.object(paths, "_RUN", Path(folder)),
            patch(
                "core.sources.riven_reports.time",
                SimpleNamespace(time=time.time, monotonic=clock.monotonic),
            ),
        ):
            pc = asyncio.create_task(c.de_weekly_rivens("pc", force=True))
            await asyncio.wait_for(entered.wait(), 1)
            host = asyncio.create_task(c.de_weekly_rivens("ps4", force=True))
            clock.value += api._WEEKLY_REFRESH_SECONDS * 2
            release.set()
            primary, fallback = await asyncio.gather(pc, host)
            assert primary["platform"] == fallback["platform"] == "PC"
            assert fallback["fallback_from"] == "PS4" and count == {"PC": 1, "PS4": 1}
            assert not (Path(folder) / "_cache/riven_weekly_ps4.json").exists()
            clock.value += api._WEEKLY_REFRESH_SECONDS - 1
            assert (await c.de_weekly_rivens("pc", force=True))["refresh_cached"]
            assert count["PC"] == 1
            clock.value += 2
            fail = True
            for _ in range(2):
                (error,) = await asyncio.gather(
                    c.de_weekly_rivens("PC", force=True), return_exceptions=True
                )
                assert isinstance(error, WarframeAPIError)
            assert count["PC"] == 2 and (await c.de_weekly_rivens()) == primary
            fail = False
            clock.value += api._WEEKLY_FAILURE_SECONDS + 1
            assert (await c.de_weekly_rivens("pc", force=True))["entries"] == primary["entries"]
            assert count["PC"] == 3
        check("PC 回落共享在途刷新，成功冷却和失败退避从实际完成起算", True)
    finally:
        release.set()
        await c.close()


async def t_de_cached_cycle_crosses_phase():
    from unittest.mock import AsyncMock, patch
    from core import de_worldstate as dw

    c = make_client()
    end = 1789193984656
    now = end - 3_001_000
    raw = {"SyndicateMissions": [{"Tag": "CetusSyndicate", "Expiry": end}]}
    mock_get(c.http, AsyncMock(return_value=FakeResponse(payload=raw)))
    parse = dw.parse_worldstate
    try:
        with (
            patch.object(dw, "parse_worldstate", side_effect=lambda data: parse(data, now_ms=now)),
            patch("core.api_client.time.time", side_effect=lambda: now / 1000),
        ):
            assert (await c.cycle("pc", "cetus"))["state"] == "day"
            now += 1000
            after = await c.cycle("pc", "cetus")
            check(
                "DE 原包仍在缓存时按轮换时刻切换夜间",
                after["state"] == "night"
                and after["expiry"] == dw._iso(end)
                and c.http.get.await_count == 1,
            )
    finally:
        await c.close()


async def t_rank_snapshot_io():
    import threading
    from tempfile import TemporaryDirectory
    from unittest.mock import AsyncMock, patch
    from core import api_client as api, paths

    c = make_client()
    loop_thread = threading.get_ident()
    on_loop = set()

    def observe(fn):
        def record(path, *args):
            if threading.get_ident() == loop_thread:
                on_loop.add((Path(path).name, fn.__name__))
            return fn(path, *args)

        return record

    weekly = [{"compatibility": "Vectis", "median": 10}]
    mock_get(
        c.http,
        AsyncMock(
            return_value=httpx.Response(
                200, json=weekly, request=httpx.Request("GET", "https://weekly.test")
            )
        ),
    )
    c.wm_items = AsyncMock(return_value=[{"url_name": "vectis", "tags": ["weapon"]}])
    c.wm_statistics = AsyncMock(return_value={"h48": [{"median": 10}], "d90": []})
    c.wm_riven_weapons = AsyncMock(
        return_value=[{"url_name": "vectis", "en": "Vectis", "game_ref": "Vectis"}]
    )
    c.wm_riven_auctions = AsyncMock(return_value=[{"buyout_price": 10}])
    c.RIVEN_RT_GAP_S = 0
    try:
        with (
            TemporaryDirectory() as folder,
            patch.object(paths, "_RUN", Path(folder)),
            patch.object(paths, "PKG_DATA", Path(folder) / "package"),
            patch.object(c, "_load_json_file", side_effect=observe(c._load_json_file)),
            patch.object(c, "_save_json_file", side_effect=observe(c._save_json_file)),
        ):
            seed = paths.PKG_DATA / api.RIVEN_RT_NAME
            seed.parent.mkdir()
            seed.write_bytes(b"{}\n")
            assert await c.crawl_wm_ranks() == 1
            await c.de_weekly_rivens()
            with patch("core.sources.rankings.riven_realtime_targets", return_value=["vectis"]):
                assert await c.crawl_riven_realtime() == 1
            check("从种子启动紫卡排行时只写运行副本", seed.read_bytes() == b"{}\n")
            assert all(
                (Path(folder) / name).is_file()
                for name in (api.RANKS_NAME, api.RIVEN_RT_NAME, api.RIVEN_WEEKLY_NAME)
            )
            check("两类榜单与 DE 周报在工作线程读写检查点", not on_loop, str(on_loop))
    finally:
        await c.close()


async def t_large_json_and_invalid_encoding():
    import threading
    from unittest.mock import AsyncMock

    loop_thread = threading.get_ident()
    decoded = []

    from unittest.mock import patch

    decode = json.loads

    def observed(body):
        decoded.append(threading.get_ident())
        return decode(body)

    c = make_client()
    url = "https://fixture.test/table"
    req = httpx.Request("GET", url)
    bad = httpx.Response(200, content=b'["\xff"]', request=req)
    good = httpx.Response(200, json={"table": "x" * 512_000}, request=req)
    mock_get(c.http, AsyncMock(side_effect=[bad, good]))
    try:
        (failure,) = await asyncio.gather(
            c._fetch_json(url, ttl=60, retries=0), return_exceptions=True
        )
        check(
            "无效编码统一上报并保留解码根因",
            isinstance(failure, WarframeAPIError)
            and isinstance(failure.__cause__, UnicodeDecodeError),
        )
        with patch.object(json, "loads", observed):
            result = await c._fetch_json(url, ttl=60)
        check(
            "大响应在工作线程解码一次，正常结果命中缓存",
            len(result["table"]) == 512_000
            and await c._fetch_json(url, ttl=60) is result
            and len(decoded) == 1
            and decoded[0] != loop_thread,
        )
    finally:
        await c.close()


async def t_rank_checkpoint_recovery():
    from tempfile import TemporaryDirectory
    from unittest.mock import AsyncMock, patch
    from core import api_client as api, paths

    c = make_client()
    c.RIVEN_RT_GAP_S = 0
    c.wm_items = AsyncMock(return_value=[{"url_name": "vectis", "tags": ["weapon"]}])
    c.wm_statistics = AsyncMock(return_value={"h48": [{"median": 10}], "d90": []})
    c.de_weekly_rivens = AsyncMock(return_value={"entries": []})
    c.wm_riven_weapons = AsyncMock(return_value=[])
    c.wm_riven_auctions = AsyncMock(return_value=[{"buyout_price": 10}])
    try:
        with (
            TemporaryDirectory() as folder,
            patch.object(paths, "_RUN", Path(folder)),
            patch("core.sources.rankings.riven_realtime_targets", return_value=["vectis"]),
        ):
            for name, crawl in (
                (api.RANKS_NAME, c.crawl_wm_ranks),
                (api.RIVEN_RT_NAME, c.crawl_riven_realtime),
            ):
                path = paths.write_path(name)
                for bad in (
                    ["partial"],
                    {"rows": [None], "cursor": "broken"},
                    {"rows": {"bad": None}, "cursor": -10, "retry": [{}], "round_failed": 2},
                ):
                    path.write_text(json.dumps(bad))
                    (result,) = await asyncio.gather(crawl(), return_exceptions=True)
                    check(
                        f"{name} 可从损坏的断点继续并写入完整行情",
                        result == 1 and "vectis" in json.loads(path.read_text())["rows"],
                        str(result),
                    )
            check(
                "两类行情的读取入口均返回恢复后的记录",
                c.rank_rows()[0]["slug"] == "vectis"
                and "vectis" in c.riven_realtime_rows()["rows"],
            )
    finally:
        await c.close()


async def t_de_timestamp_formats():
    import time
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock

    now = int(time.time())
    for stamp, ok in (
        (str(now - 601), False),
        ({"$date": {"$numberLong": str((now - 601) * 1000)}}, False),
        ("invalid", False),
        (True, False),
        (str(now), True),
        (datetime.fromtimestamp(now, timezone.utc).isoformat(), True),
    ):
        c = make_client()
        raw = {"Time": stamp, "ActiveMissions": []}
        mock_get(c.http, AsyncMock(return_value=FakeResponse(payload=raw)))
        try:
            (result,) = await asyncio.gather(c._de_raw(), return_exceptions=True)
            check(
                f"DE 快照时间校验 {stamp}",
                result == raw
                if ok
                else isinstance(result, WarframeAPIError) and not c.cache._store,
            )
        finally:
            await c.close()


async def t_wm_statistics_numeric_fields():
    from unittest.mock import AsyncMock

    c = make_client()
    c.WM_MIN_INTERVAL_S = 0
    row = {"median": 12.5, "volume": 0, "min_price": None}
    mock_get(c.http, AsyncMock())
    try:
        for bad in ({"volume": "two"}, {"median": "12p"}, {"avg_price": float("nan")}):
            result = {"statistics_closed": {"48hours": [{**row, **bad}]}}
            c.http.get.return_value = FakeResponse(payload={"payload": result})
            (error,) = await asyncio.gather(c.wm_statistics("vectis"), return_exceptions=True)
            check(
                "异常成交数值在写缓存前拒绝",
                isinstance(error, WarframeAPIError) and not c.cache._store,
            )
        c.http.get.return_value = FakeResponse(
            payload={"payload": {"statistics_closed": {"48hours": [row]}}}
        )
        good = c.http.get.return_value
        c.http.get.return_value = FakeResponse(
            payload={"payload": {"statistics_closed": {"48hours": [row, {**row, "median": "?"}]}}}
        )
        partial = await c.wm_statistics("vectis", for_trend=True)
        check(
            "趋势可取局部损坏的一批成交，后续行情请求仍须回源",
            len(partial["h48"]) == 2 and partial["h48"][0]["median"] == 12.5 and not c.cache._store,
        )
        c.http.get.return_value = good
        stats = await c.wm_statistics("vectis")
        check("合法成交数值立即恢复并可用于价格汇总", c.summarize_stats(stats)["median48"] == 12.5)
    finally:
        await c.close()


async def t_lich_category_recovers():
    from unittest.mock import AsyncMock

    c = make_client()
    c.LICH_CATEGORY_LIMIT = 3
    c.WM_MIN_INTERVAL_S = 0
    c.WM_AUCTION_REFILL_S = 0.001
    req = httpx.Request("GET", "https://market.test/auctions")
    mock_get(c.http, AsyncMock(return_value=httpx.Response(400, request=req)))
    try:
        for i in range(6):
            assert await c.wm_lich_auctions(f"item-{i}") == []
        check(
            "玄骸类目只保留近期查询",
            not c.lich_unsupported("item-0") and c.lich_unsupported("item-5"),
        )
        c.http.get.return_value = httpx.Response(
            200, json={"payload": {"auctions": []}}, request=req
        )
        check(
            "类目恢复后真实空挂单清除旧的无类目标记",
            await c.wm_lich_auctions("item-5") == [] and not c.lich_unsupported("item-5"),
        )
    finally:
        await c.close()


async def t_de_mirror_history_follows_configuration():
    from unittest.mock import patch
    from core.api_client import DEFAULT_DE_WORLDSTATE

    c = make_client()
    calls = []

    def respond(request):
        calls.append(str(request.url))
        if calls[-1] == DEFAULT_DE_WORLDSTATE:
            return httpx.Response(200, json={"ActiveMissions": []})
        return httpx.Response(503)

    await c.http.aclose()
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        with patch(
            "core.sources.http.public_url_transport",
            side_effect=lambda *_: httpx.MockTransport(respond),
        ):
            for i in range(6):
                mirror = f"https://mirror.test/worldstate-{i}"
                c.de_worldstate_url = f"{mirror},{DEFAULT_DE_WORLDSTATE}"
                assert await c.fissures("pc") == []
            before = len(calls)
            assert await c.fissures("pc") == []
            check(
                "移除的 DE 镜像释放退避记录，现用镜像保留冷却",
                set(c._de_url_retry_at) == {mirror} and len(calls) == before,
            )
    finally:
        await c.close()


async def t_closing_fences_weekly_disk_write():
    import os
    import threading
    from tempfile import TemporaryDirectory
    from unittest.mock import AsyncMock, patch
    from core import api_client as api, paths

    old, new = make_client(), make_client()
    entered, release = asyncio.Event(), threading.Event()
    req = httpx.Request("GET", "https://weekly.test")
    loop, fsync = asyncio.get_running_loop(), os.fsync

    def slow_fsync(fd):
        if not entered.is_set():
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(5)
        fsync(fd)

    mock_get(
        old.http,
        AsyncMock(return_value=httpx.Response(200, json=[{"compatibility": "Old"}], request=req)),
    )
    mock_get(
        new.http,
        AsyncMock(return_value=httpx.Response(200, json=[{"compatibility": "New"}], request=req)),
    )
    with (
        TemporaryDirectory() as folder,
        patch.object(paths, "_RUN", Path(folder)),
        patch.object(os, "fsync", side_effect=slow_fsync),
    ):
        reader = asyncio.create_task(old.de_weekly_rivens(force=True))
        waiting = asyncio.create_task(entered.wait())
        try:
            await asyncio.wait((reader, waiting), timeout=2, return_when=asyncio.FIRST_COMPLETED)
            old.begin_close()
            current = await new.de_weekly_rivens(force=True)
            release.set()
            (error,) = await asyncio.gather(reader, return_exceptions=True)
            check(
                "关闭时正在刷盘的旧周报不能替换新实例的快照",
                entered.is_set()
                and isinstance(error, WarframeAPIError)
                and json.loads(paths.read_path(api.RIVEN_WEEKLY_NAME).read_text()) == current,
            )
        finally:
            release.set()
            waiting.cancel()
            await asyncio.gather(reader, waiting, return_exceptions=True)
            await old.close()
            await new.close()


async def t_public_source_transport():
    from collections import deque
    from unittest.mock import patch

    import httpcore

    from core import api_client, riven_sale

    address = "8.8.8.8"
    public = "data-source.example"
    mixed = "mixed-source.example"
    contexts = []
    dns_calls, connections, tls_names, sent = [], [], [], []
    responses = deque(
        json.dumps(payload).encode()
        for payload in (
            {"WorldSeed": 1},
            {},
            {"fixture": "community"},
            [{"weapon": "Lex", "positive": "CC"}],
        )
    )

    class Wire(httpcore.AsyncNetworkStream):
        async def write(self, buffer, timeout=None):
            sent.append(buffer)

        async def read(self, max_bytes, timeout=None):
            payload = responses.popleft()
            return f"HTTP/1.1 200 OK\r\nContent-Length: {len(payload)}\r\n\r\n".encode() + payload

        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            contexts.append(ssl_context)
            tls_names.append(server_hostname)
            return self

        async def aclose(self):
            pass

        def get_extra_info(self, info):
            return None

    class Backend(httpcore.AsyncNetworkBackend):
        async def connect_tcp(self, host, port, **kwargs):
            connections.append((host, port))
            return Wire()

    async def dns(host, port, **kwargs):
        dns_calls.append((host, port))
        ips = [address] if host == public else [address, "127.0.0.1"]
        return [(None, None, None, None, (ip, port)) for ip in ips]

    source = f"https://{public}:8443"
    client = make_client(de_worldstate_url=f"{source}/worldstate", community_base=source)
    original_transport = api_client.public_url_transport

    def test_transport(_proxy, **kwargs):
        return original_transport("", network_backend=Backend(), **kwargs)

    try:
        with (
            patch.object(asyncio.get_running_loop(), "getaddrinfo", dns),
            patch("core.sources.http.public_url_transport", test_transport),
            patch.object(riven_sale, "public_url_transport", test_transport),
        ):
            assert await client._de_raw() == {"WorldSeed": 1}
            assert (await client.probe_data_source("worldstate"))["ok"]
            assert await client._community_json(("https://fixture.invalid/custom.json",)) == {
                "fixture": "community"
            }
            sale = await riven_sale.RivenSaleSource().lookup(
                f"{source}/sale", {"name": "Lex", "category": "secondary"}
            )
            assert sale.row.positive == "CC"
            check(
                "公网独立连接池复用校验上下文",
                len(contexts) == 4
                and len({id(ctx) for ctx in contexts}) == 1
                and contexts[0].check_hostname,
            )
            assert not responses
            assert dns_calls == [(public, 8443)] * 4
            assert connections == [(address, 8443)] * 4
            assert tls_names == [public] * 4
            assert b"".join(sent).lower().count(f"host: {public}:8443".encode()) == 4

            client.de_worldstate_url = f"https://{mixed}/worldstate"
            blocked = (await client.probe_data_source("worldstate"))["attempts"][0]
            assert blocked["skipped_reason"] == "private_url" and not blocked["url"]
            client.community_base = f"https://{mixed}"
            assert await client._community_json(("https://fixture.invalid/custom.json",)) is None
            assert dns_calls[-2:] == [(mixed, 443)] * 2 and len(connections) == 4

        source_http = client._http
        private_requests = []

        def private_response(request):
            private_requests.append(request.url.host)
            return httpx.Response(200, json={"fixture": "private"})

        client._http = httpx.AsyncClient(transport=httpx.MockTransport(private_response))
        client.community_base = "http://127.0.0.1"
        client.allow_private_urls = True
        urls = ("https://fixture.invalid/custom.json",)
        assert await client._community_json(urls) == {"fixture": "private"}
        await client._http.aclose()
        client._http = source_http
        client.allow_private_urls = False
        assert await client._community_json(urls) is None
        assert private_requests == ["127.0.0.1"]
    finally:
        await client.close()
    check("运行数据源仅连接单次校验的公网 IP，并保留域名语义与私网设置隔离", True)

    assert api_client._order_pinned_ips(
        ("2606:2800:220:1:248:1893:25c8:1946", "93.184.216.34")
    ) == (
        "93.184.216.34",
        "2606:2800:220:1:248:1893:25c8:1946",
    )
    assert api_client._order_pinned_ips(
        ("93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"), prefer_v6=True
    ) == (
        "2606:2800:220:1:248:1893:25c8:1946",
        "93.184.216.34",
    )
    dual_dns_calls = []
    dual_attempts = []
    fail_family = {"v4": False, "v6": False, "v4_403": False, "v6_403": False}

    class DualWire(httpcore.AsyncNetworkStream):
        def __init__(self, payload: bytes):
            self._payload = payload
            self._done = False

        async def write(self, buffer, timeout=None):
            pass

        async def read(self, max_bytes, timeout=None):
            if self._done:
                return b""
            self._done = True
            return self._payload

        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            return self

        async def aclose(self):
            pass

        def get_extra_info(self, info):
            return None

    class DualBackend(httpcore.AsyncNetworkBackend):
        async def connect_tcp(
            self, host, port, timeout=None, local_address=None, socket_options=None
        ):
            dual_attempts.append(host)
            if fail_family["v4"] and ":" not in host:
                raise httpcore.ConnectError("no ipv4 route")
            if fail_family["v6"] and ":" in host:
                raise httpcore.ConnectError("no ipv6 route")
            if fail_family["v4_403"] and ":" not in host:
                return DualWire(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 6\r\n\r\ndenied")
            if fail_family["v6_403"] and ":" in host:
                return DualWire(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 6\r\n\r\ndenied")
            return DualWire(b'HTTP/1.1 200 OK\r\nContent-Length: 15\r\n\r\n{"WorldSeed":2}')

        async def sleep(self, seconds):
            await asyncio.sleep(0)

    async def dual_dns(host, port, *args, **kwargs):
        dual_dns_calls.append((host, port))
        return [
            (None, None, None, None, ("2606:2800:220:1:248:1893:25c8:1946", port)),
            (None, None, None, None, ("93.184.216.34", port)),
        ]

    tr = original_transport("", network_backend=DualBackend())
    try:
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", dual_dns):
            async with httpx.AsyncClient(transport=tr) as hc:
                # 1. 默认优先 IPv4
                r1 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r1.status_code == 200 and dual_attempts == ["93.184.216.34"]
                # 2. IPv4 失败回退 IPv6，并记住连通的 IPv6
                fail_family["v4"] = True
                r2 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r2.status_code == 200 and dual_attempts[-2:] == [
                    "93.184.216.34",
                    "2606:2800:220:1:248:1893:25c8:1946",
                ]
                # 3. 后续同域名与新双栈域名均直接沿用 IPv6（不再重复吃 IPv4 失败）
                r3 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r3.status_code == 200 and dual_attempts[-1:] == [
                    "2606:2800:220:1:248:1893:25c8:1946"
                ]
                r4 = await hc.get("https://other-dual.fixture.invalid/worldstate")
                assert r4.status_code == 200 and dual_attempts[-1:] == [
                    "2606:2800:220:1:248:1893:25c8:1946"
                ]
                # 4. 当 IPv6 不可达且 IPv4 恢复时，回退到 IPv4 并切回保持 IPv4
                fail_family["v4"] = False
                fail_family["v6"] = True
                r5 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r5.status_code == 200 and dual_attempts[-2:] == [
                    "2606:2800:220:1:248:1893:25c8:1946",
                    "93.184.216.34",
                ]
                r6 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r6.status_code == 200 and dual_attempts[-1:] == ["93.184.216.34"]
                # 5. IPv4 返回 HTTP 403 而 IPv6 返回 200 时，自动切到 IPv6 并记住 IPv6
                fail_family["v6"] = False
                fail_family["v4_403"] = True
                r7 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r7.status_code == 200 and dual_attempts[-2:] == [
                    "93.184.216.34",
                    "2606:2800:220:1:248:1893:25c8:1946",
                ]
                r8 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r8.status_code == 200 and dual_attempts[-1:] == [
                    "2606:2800:220:1:248:1893:25c8:1946"
                ]
                # 6. IPv4 与 IPv6 均返回 403 时，如实返回 403 以触发上层社区源回退
                fail_family["v6_403"] = True
                r9 = await hc.get("https://dual.fixture.invalid/worldstate")
                assert r9.status_code == 403 and dual_attempts[-2:] == [
                    "2606:2800:220:1:248:1893:25c8:1946",
                    "93.184.216.34",
                ]
                assert len(dual_dns_calls) == 9
    finally:
        await tr.aclose()
    check("双栈公网固定传输默认优先 IPv4、403/建连失败回退并保持当前连通协议族", True)

    v4, v6 = "93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"
    official = api_client.DEFAULT_DE_WORLDSTATE
    fail_family.update(v4_403=False, v6_403=False)

    def dual_transport(_proxy, **kw):
        return original_transport("", network_backend=DualBackend(), **kw)

    opted = make_client(de_prefer_ipv6=True)
    other = make_client()
    malformed = make_client(de_prefer_ipv6="false")
    try:
        with (
            patch.object(asyncio.get_running_loop(), "getaddrinfo", dual_dns),
            patch("core.sources.http.public_url_transport", dual_transport),
        ):
            dual_attempts.clear()
            # 真实取数和面板探测分别新建传输，不依赖连接池中的上次成功记录。
            assert (await opted._de_raw())["WorldSeed"] == 2
            probe = await opted.probe_data_source("worldstate")
            assert probe["attempts"][0]["ip_families"] == [6]
            assert dual_attempts == [v6, v6]
            await other._de_raw()
            await malformed._de_raw()
            assert dual_attempts == [v6, v6, v4, v4]
            dual_attempts.clear()
            async with opted._public_source_client() as hc:
                for url in (
                    official,
                    official + ".bak",
                    "https://mirror.example/cdn/worldState.php",
                ):
                    await hc.get(url)
            assert dual_attempts == [v6, v4, v4]
            for fault in ("v6", "v6_403"):
                dual_attempts.clear()
                fail_family[fault] = True
                probe = await opted.probe_data_source("worldstate")
                fail_family[fault] = False
                assert probe["ok"] and probe["attempts"][0]["ip_families"] == [6, 4]
                await opted.probe_data_source("worldstate")
                assert dual_attempts == [v6, v4, v6]
    finally:
        await asyncio.gather(opted.close(), other.close(), malformed.close())
    check("DE 官方直连独立优先 IPv6，保留故障回退，其他实例与镜像不受影响", True)


async def t_builtin_public_hops():
    from unittest.mock import patch
    import httpcore
    from core import api_client as api

    calls, resolutions = [], []
    answers, replies = [], []

    async def dns(host, port, **kw):
        resolutions.append(host)
        return [(0, 0, 0, "", (ip, port)) for ip in answers.pop(0)]

    async def exchange(pool, request):
        headers = httpx.Headers(request.headers)
        calls.append((request.url.host.decode(), headers["Host"], dict(headers)))
        status, location = replies.pop(0)
        h = [(b"Location", location.encode())] if location else []
        return httpcore.Response(status, headers=h, content=httpx.ByteStream(b"{}"))

    c = make_client(proxy=None)
    original = api.public_url_transport
    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo", dns),
        patch.object(httpcore.AsyncConnectionPool, "handle_async_request", exchange),
        patch("core.sources.http.public_url_transport", side_effect=lambda proxy: original("")),
    ):
        try:
            url = "https://source.example/first"
            answers[:] = [["8.8.8.8"], ["8.8.4.4"], ["1.1.1.1"]]
            replies[:] = [(302, "/next"), (307, "https://cdn.example/final"), (200, "")]
            assert (
                await c._fetch_json(
                    url,
                    ttl=0,
                    retries=0,
                    headers={"Authorization": "Bearer fixture", "X-Api-Key": "fixture"},
                )
                == {}
            )
            assert resolutions == ["source.example", "source.example", "cdn.example"]
            assert [(r[0], r[1]) for r in calls] == [
                ("8.8.8.8", "source.example"),
                ("8.8.4.4", "source.example"),
                ("1.1.1.1", "cdn.example"),
            ]
            assert (
                "authorization" in calls[1][2]
                and "authorization" not in calls[2][2]
                and "x-api-key" not in calls[2][2]
            )
            for location, follow_answers in (
                ("/next", [["8.8.8.8", "10.0.0.1"]]),
                ("http://cdn.example/x", []),
                ("https://user@cdn.example/x", []),
            ):
                answers[:] = [["8.8.8.8"], *follow_answers]
                replies[:] = [(302, location)]
                before = len(calls)
                (error,) = await asyncio.gather(
                    c._fetch_json(url, ttl=0, retries=0), return_exceptions=True
                )
                assert (
                    isinstance(error, WarframeAPIError) and len(calls) == before + 1 and not answers
                )
            answers[:] = [["8.8.8.8"]] * 6
            replies[:] = [(301, "/again")] * 6
            (error,) = await asyncio.gather(
                c._fetch_json(url, ttl=0, retries=0), return_exceptions=True
            )
            assert isinstance(error, WarframeAPIError) and not answers and not replies
            # 实际入口逐一送入混合 DNS 回执，任何一次越过策略都会进入 exchange。
            base_count = len(calls)
            c.worldsource = "warframestat"
            c.WM_MIN_INTERVAL_S = 0
            for expected, action in (
                ([api.DEFAULT_DE_WORLDSTATE], lambda: c._de_raw()),
                ([c.worldstate_base + "/pc"], lambda: c._community_ws_bundle("pc")),
                (
                    [c.worldstate_base + "/pc/fixture-section"],
                    lambda: c.worldstate("pc", "fixture-section"),
                ),
                (
                    [api.DEFAULT_ORACLE_BASE + "/bounties"],
                    lambda: c._oracle_bounties("bounties", lambda _: None),
                ),
                ([api.DE_RIVEN_WEEKLY.format(plat="PC")], lambda: c.de_weekly_rivens(force=True)),
                ([api.WFHELPER_VALENCE_URL], c._wfhelper_valence_parsed),
                (["https://browse.wf/sp-incursions.txt"], lambda: c._fetch_incursions(0)),
                ([c.wm_v2_base + "/items"], lambda: c._wm_v2("/items", ttl=0)),
                (
                    list(api.COMMUNITY_VALENCE_URLS),
                    lambda: c._community_json(api.COMMUNITY_VALENCE_URLS),
                ),
                (
                    list(api.COMMUNITY_ACRITHIS_URLS),
                    lambda: c._community_json(api.COMMUNITY_ACRITHIS_URLS),
                ),
                (
                    list(api.community_static_urls("arb_ratings.json")),
                    lambda: c.refresh_community_static(("arb_ratings.json",)),
                ),
                (
                    list(api.community_static_urls("baro_history.json")),
                    lambda: c.refresh_community_static(("baro_history.json",)),
                ),
                (list(api.COMMUNITY_VALENCE_URLS), lambda: c.probe_data_source("community")),
            ):
                resolutions.clear()
                answers[:] = [["8.8.8.8", "127.0.0.1"] for _ in expected]
                await asyncio.gather(action(), return_exceptions=True)
                assert resolutions == [httpx.URL(u).host for u in expected], (expected, resolutions)
                assert len(calls) == base_count
        finally:
            await c.close()
    check("内置源公网固定、跨源头隔离及逐跳终止", True)


async def t_bounded_json_response():
    from types import SimpleNamespace
    from unittest.mock import patch

    import anyio

    class Body(httpx.AsyncByteStream):
        def __init__(self, blocks):
            self.blocks = blocks
            self.reads = 0
            self.closed = False

        async def __aiter__(self):
            for block in self.blocks:
                self.reads += 1
                yield block

        async def aclose(self):
            self.closed = True

    scopes = []

    @contextmanager
    def observe_deadline(seconds):
        assert seconds == 8
        with anyio.fail_after(None) as scope:
            scopes.append(scope)
            yield scope

    class SlowBody(Body):
        async def __aiter__(self):
            yield b"{"
            scopes[0].deadline = float("-inf")
            await asyncio.Event().wait()

    too_large = Body([b"x" * 6] * 3)
    promised = Body([b"unused"])
    encoded = Body([b"unused"])
    redirect = Body([b"unused"])
    good = Body([b"{}", b" " * 8])
    slow = SlowBody([])
    responses = iter(
        [
            httpx.Response(200, stream=too_large),
            httpx.Response(200, headers={"Content-Length": "11"}, stream=promised),
            httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=encoded),
            httpx.Response(302, headers={"Location": "/final"}, stream=redirect),
            httpx.Response(200, stream=good),
            httpx.Response(200, stream=slow),
        ]
    )

    async def respond(request):
        assert request.headers["Accept-Encoding"] == "identity"
        auth = (b"PROXY_USER_FIXTURE", b"PROXY_TOKEN_FIXTURE")
        info = {"auth": auth}
        await request.extensions["trace"]("setup_socks5_connection.started", info)
        assert info["auth"] == auth and "FIXTURE" not in repr(info["auth"])
        return next(responses)

    client = make_client()
    await client._http.aclose()
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond), follow_redirects=True)
    try:
        with patch("core.sources.http._MAX_JSON_RESPONSE_BYTES", 10):
            for path in ("stream", "length", "encoding"):
                result = await asyncio.gather(
                    client._fetch_json(f"https://source.example/{path}", ttl=0),
                    return_exceptions=True,
                )
                assert isinstance(result[0], WarframeAPIError)
            assert await client._fetch_json("https://source.example/valid", ttl=0) == {}
        assert [body.reads for body in (too_large, promised, encoded, redirect, good)] == [
            2,
            0,
            0,
            0,
            2,
        ]
        assert all(body.closed for body in (too_large, promised, encoded, redirect, good))
        client.de_worldstate_url = "https://fixture.example/drip"
        client.allow_private_urls = True
        with patch("core.sources.http.anyio", SimpleNamespace(fail_after=observe_deadline)):
            result = await asyncio.wait_for(
                asyncio.gather(
                    client._fetch_json(client.de_worldstate_url, ttl=0, timeout=8, retries=0),
                    return_exceptions=True,
                ),
                timeout=10,
            )
        assert len(scopes) == 1 and scopes[0].cancel_called
        assert isinstance(result[0].__cause__, httpx.ReadTimeout) and slow.closed
    finally:
        await client.close()
    check("JSON 请求拒绝超限和未协商编码，释放响应并保留上限内结果", True)


async def t_public_source_shutdown():
    from unittest.mock import AsyncMock, patch

    entered, stopped = asyncio.Event(), asyncio.Event()
    client = make_client(de_worldstate_url="https://mirror.example/state", proxy=None)

    async def pending_dns(_url):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    with patch("core.sources.network.resolve_public_url", pending_dns):
        request = asyncio.create_task(client._de_raw())
        await asyncio.wait_for(entered.wait(), 1)
        await asyncio.wait_for(client.close(), 1)
        result = await asyncio.gather(request, return_exceptions=True)
        assert isinstance(result[0], asyncio.CancelledError)
        assert stopped.is_set() and not client._public_clients and not client.cache._store

    entered.clear()
    release = asyncio.Event()
    client = make_client(de_worldstate_url="https://mirror.example/state")

    async def late_response(_request):
        entered.set()
        await release.wait()
        return httpx.Response(200, json={"WorldSeed": 1})

    transport = httpx.MockTransport(late_response)
    transport.aclose = AsyncMock()
    with patch("core.sources.http.public_url_transport", return_value=transport):
        request = asyncio.create_task(client._de_raw())
        await asyncio.wait_for(entered.wait(), 1)
        await asyncio.wait_for(client.close(), 1)
        transport.aclose.assert_awaited_once()
        release.set()
        result = await asyncio.gather(request, return_exceptions=True)
        assert isinstance(result[0], WarframeAPIError)
        assert not client._public_clients and not client.cache._store
        transport.aclose.assert_awaited_once()
    check("关闭客户端收回公网镜像连接，DNS 取消且迟到响应不发布缓存", True)


async def t_httpx_request_log_isolation():
    import logging
    from unittest import TestCase
    from unittest.mock import patch

    from core import riven_sale
    from core.logging_compat import suppress_httpx_request_log

    public = "https://mirror.example/state?signature=SIGNED_PUBLIC_FIXTURE"
    private = "http://127.0.0.1/state?signature=SIGNED_PRIVATE_FIXTURE"
    sale = "https://sales.example/sale?signature=SIGNED_SALE_FIXTURE"
    entered, release = asyncio.Event(), asyncio.Event()
    calls = []
    httpx_logger = logging.getLogger("httpx")
    original_filters = tuple(httpx_logger.filters)

    def plain_response(_request):
        return httpx.Response(200, json={"ok": True})

    http_client = httpx.AsyncClient
    async with http_client(transport=httpx.MockTransport(plain_response)) as other:

        async def respond(request):
            calls.append(str(request.url))
            if len(calls) == 1:
                entered.set()
                await asyncio.create_task(other.get("https://other.example/nested"))
                httpx_logger.info("非请求诊断保留")
                await release.wait()
            payload = (
                {"weapons": [{"weapon": "Lex", "positive": "CC"}]}
                if request.url.path == "/sale"
                else {"WorldSeed": 1}
            )
            return httpx.Response(
                200, json=payload, extensions={"reason_phrase": b"SIGNED_REASON_FIXTURE"}
            )

        async def independent_request():
            await entered.wait()
            with suppress_httpx_request_log():
                await other.get("https://mirror.example/second?signature=SIGNED_CONCURRENT_FIXTURE")
            await other.get("https://other.example/parallel")
            release.set()

        client = make_client(de_worldstate_url=public)
        await client._http.aclose()
        client._http = http_client(transport=httpx.MockTransport(respond))

        async def plugin_requests():
            assert await client._de_raw() == {"WorldSeed": 1}
            assert (await client.probe_data_source("worldstate"))["ok"]
            client.de_worldstate_url = private
            client.allow_private_urls = True
            assert await client._de_raw() == {"WorldSeed": 1}
            assert (await client.probe_data_source("worldstate"))["ok"]

        try:
            with (
                patch(
                    "core.sources.http.public_url_transport",
                    side_effect=lambda *_: httpx.MockTransport(respond),
                ),
                TestCase().assertLogs("httpx", level="INFO") as records,
            ):
                await asyncio.wait_for(
                    asyncio.gather(plugin_requests(), independent_request()), timeout=2
                )
                with patch.object(
                    riven_sale,
                    "public_url_transport",
                    return_value=httpx.MockTransport(respond),
                ):
                    result = await riven_sale.RivenSaleSource().lookup(
                        sale, {"name": "Lex", "category": "secondary"}
                    )
                    assert result.row.positive == "CC"
                await other.get("https://other.example/after")
            assert calls == [public, public, private, private, sale]
            output = "\n".join(records.output)
            assert "SIGNED_" not in output
            assert all(
                line in output for line in ("/nested", "/parallel", "/after", "非请求诊断保留")
            )
            assert tuple(httpx_logger.filters) == original_filters
        finally:
            await client.close()
    check("HTTPX 标准日志隐藏签名源地址，保留其他并发请求与诊断", True)


if __name__ == "__main__":
    from core import api_client, source_network, tau_terms

    check(
        "Fake-IP 198.18.0.0/15 仅在全为合成地址时判定为 synthetic_only",
        source_network.synthetic_only(["198.18.0.42", "198.19.1.5"])
        and not source_network.synthetic_only(["198.18.0.42", "127.0.0.1"])
        and not source_network.synthetic_only([]),
    )
    check(
        "内建源固定清单包含 natahgasa_week.json 且拒绝自定义源",
        source_network.fixed_source(
            httpx.Request(
                "GET",
                f"https://raw.githubusercontent.com/{api_client._REPO_SLUG}/bot-data/natahgasa_week.json",
            )
        )
        and not source_network.fixed_source(
            httpx.Request("GET", "https://example.invalid/natahgasa_week.json")
        ),
    )
    check(
        "tau_terms 45.0.3+ 官方译名与 45.0.4 霰弹翻转口径准确",
        tau_terms.resolve_identity("Caustic Reach").zh == "腐蚀剑风"
        and tau_terms.resolve_identity("主要·衰弱").zh == "主要·衰变"
        and tau_terms.mission_name("Convoy Defense", "zh") == "车队"
        and "+150%" in tau_terms.model_hint("shotguncrossbuff", "en")
        and "+200%" not in tau_terms.model_hint("shotguncrossbuff", "en"),
    )
    for old, new in [
        ("Alator (Mars)", "暗猎区"),
        ("Odin（水星）", "奥丁号"),
        ("Akkad (Eris)", "Akkad（死之阋神星）"),
        ("Xini（阋神星）", "Xini (Eris Mortem)"),
    ]:
        key = WarframeClient._community_node_key(old)
        check(old + " 社区反查", bool(key) and key == WarframeClient._community_node_key(new))
    asyncio.run(main())
