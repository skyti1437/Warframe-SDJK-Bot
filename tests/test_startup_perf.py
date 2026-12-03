"""启动、首次检索与长期使用中的缓存边界。"""

import asyncio
import gzip
import json
import os
from itertools import count
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from test_message_output import plugin

from core import api_client, damage_calc, matching, paths, render, search
from core.commands.wiki_misc import WikiMiscCommands
from core.parser import parse


class SearchIndexTests(unittest.TestCase):
    def setUp(self):
        search._index.cache_clear()
        self.addCleanup(search._index.cache_clear)

    def test_all_rows_and_exact_postings(self):
        expected = search._build_rows()
        with patch.object(search, "_build_rows", side_effect=AssertionError("投影未命中")):
            rows, exact = search._build_index()
        self.assertIs(rows, search._index())
        self.assertEqual(rows, expected)
        postings = {}
        for i, (_, shown, second, _) in enumerate(expected):
            for key in dict.fromkeys(map(matching.normalize_name, (shown, second))):
                if key:
                    postings.setdefault(key, []).append(i)
        self.assertEqual(exact, postings)

    def test_changed_sources_and_damaged_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            alias = Path(tmp) / "aliases.json"
            alias.write_text(json.dumps({"wm_items": {"测试别名": "fixture_pistol"}}))
            with patch.object(search, "_ALIAS_FILE", alias):
                self.assertIsNone(search._packed_rows())
                self.assertEqual(search.best("测试别名")["en"], "fixture pistol")
            packed = Path(tmp) / "rows.gz"
            with patch.object(search, "_PACKED_INDEX", packed):
                self.assertIsNone(search._packed_rows())
                original = (paths.PKG_DATA / "search_rows.tsv.gz").read_bytes()
                header, row = gzip.decompress(original).splitlines(keepends=True)[:2]
                for raw in (
                    original[:-8],
                    b"broken",
                    gzip.compress(b"outdated\n"),
                    gzip.compress(header + row),
                ):
                    packed.write_bytes(raw)
                    self.assertIsNone(search._packed_rows())

    def test_fuzzy_cache_size_ownership_and_generation(self):
        rows = (("fixture pistol", "旧名称", "fixture pistol", "官方"),)
        with patch.object(search, "_packed_rows", return_value=rows):
            rank = search._get_snapshot()[1]
            search.search("fixture pi")[0]["name"] = "改写"
            self.assertEqual(search.best("fixture pi")["name"], "旧名称")
            for i in range(search._FUZZY_CACHE_SIZE + 5):
                search.search(f"miss-{i}")
            self.assertEqual(rank.cache_info().currsize, search._FUZZY_CACHE_SIZE)
            before = rank.cache_info()
            search.search("z" * 129)
            search.search("fixture pi", 100)
            self.assertEqual(rank.cache_info(), before)
        search._index.cache_clear()
        rows = (("fixture pistol", "新名称", "fixture pistol", "官方"),)
        with patch.object(search, "_packed_rows", return_value=rows):
            self.assertEqual(search.best("fixture pi")["name"], "新名称")
            self.assertIsNot(search._get_snapshot()[1], rank)

    def test_name_projection_reuses_only_an_existing_full_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "drops.json"
            path.write_text('{"items":{"Forma":[1,2]}}')
            with patch.object(search, "_DROPS_FILE", path):
                self.assertEqual(search._drop_names(), ("Forma",))
                self.assertNotIn(str(path.resolve()), paths._JSON_CACHE)
                table = paths.load_json(path)
                with patch.object(Path, "read_text", side_effect=AssertionError("重复解码")):
                    self.assertEqual(search._drop_names(), ("Forma",))
                    self.assertIs(paths.load_json(path, retain=False), table)


class CacheTests(unittest.TestCase):
    def test_missing_polarity_icons_have_a_bounded_cache(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(render, "POLARITY_DIR", Path(tmp)),
            patch.object(render, "_POL_ICONS", type(render._POL_ICONS)()) as icons,
        ):
            for i in range(32):
                self.assertIsNone(render._polarity_icon(str(i)))
            render._polarity_icon("0")
            render._polarity_icon("next")
            render._polarity_icon("z" * 129)
            self.assertEqual(len(icons), 32)
            self.assertIn("0", icons)
            self.assertNotIn("1", icons)
            self.assertNotIn("z" * 129, icons)

    def test_rendered_pixels_match_full_box_resize(self):
        expected = []
        reduce = render.Image.Image.reduce

        def observe(canvas, factor, *args, **kwargs):
            if factor == (2, 1):
                size = canvas.width // 2, canvas.height // 2
                expected.append(canvas.resize(size, render.Image.Resampling.BOX).tobytes())
            return reduce(canvas, factor, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            renderer = render.ImageRenderer(Path(tmp) / "cards")
            with patch.object(render.Image.Image, "reduce", observe):
                path = renderer.render("测试", ["◆ 火星 · Corpus", "· 进度　46%"], "平台：PC")
            with render.Image.open(path) as image:
                self.assertEqual(expected, [image.tobytes()])

    def test_font_lru_is_per_owner_for_both_font_types(self):
        sc = render._Fonts(system=False)
        tc = render._TCFonts("v", b"regular", b"bold", frozenset(), frozenset())
        with patch.object(
            render.ImageFont, "truetype", side_effect=lambda *a, **kw: SimpleNamespace()
        ):
            for owner in (sc, tc):
                kept = owner.get("regular", 10)
                evicted = owner.get("regular", 11)
                for size in range(12, 12 + owner._cache.LIMIT):
                    self.assertIs(owner.get("regular", 10), kept)
                    owner.get("regular", size)
                self.assertEqual(len(owner._cache), owner._cache.LIMIT)
                self.assertIsNot(owner.get("regular", 11), evicted)
                self.assertIs(kept._wf_fonts(), owner)

    def test_size_and_recency_limit_wiki_bodies(self):
        client = object.__new__(api_client.WarframeClient)
        body = "测试正文" * 20
        client.WIKI_CACHE_BYTES = 2 * sys.getsizeof(body)
        cache = {}
        for url in ("a", "b"):
            client._cache_wiki_body(cache, url, 60, body)
        self.assertEqual(client._wiki_cached(cache, "a", 60), body)
        client._cache_wiki_body(cache, "c", 60, body)
        self.assertEqual(list(cache), ["a", "c"])
        client._cache_wiki_body(cache, "c", 60, body * 3)
        self.assertEqual(list(cache), ["a"])

    def test_mutable_alias_and_variant_results_are_isolated(self):
        a, b = api_client.load_aliases(), api_client.load_aliases()
        a["wm_items"].clear()
        self.assertTrue(b["wm_items"])
        expected = matching.expand_variants("沙皇赤毒")
        matching.expand_variants("沙皇赤毒").clear()
        self.assertEqual(matching.expand_variants("沙皇赤毒"), expected)
        before = damage_calc._norm_cached.cache_info()
        self.assertEqual(damage_calc._norm("A-" * 2000), "a" * 2000)
        self.assertEqual(damage_calc._norm("Ａ－" * 2000), "a" * 2000)
        self.assertEqual(damage_calc._norm_cached.cache_info(), before)

    def test_damage_salvages_earliest_longest_span(self):
        hits = {"aa bb", "bb cc", "cc"}
        spec = {"unknown": ["原有"]}
        with patch.object(
            damage_calc, "find_weapon", side_effect=lambda s: (s in hits or None, [])
        ):
            result = damage_calc._salvage_weapon(["xx", "aa", "bb", "cc"], spec)
        self.assertEqual(result, ["aa", "bb"])
        self.assertEqual(spec["unknown"], ["原有", "xx", "cc"])


# 受控 runner 设置 WF_STARTUP_PERF=1，同时验真实 50 ms 心跳延迟。
_MEASURE_LATENCY = os.environ.get("WF_STARTUP_PERF") == "1"


async def pulse():
    if _MEASURE_LATENCY:
        loop = asyncio.get_running_loop()
        due = loop.time() + 0.05
        await asyncio.sleep(0.05)
        lag = loop.time() - due
        print(f"启动心跳延迟 {lag * 1000:.2f} ms")
        if lag > 0.5:
            raise AssertionError("事件循环心跳超时")
    else:
        await asyncio.sleep(0)


class WorkerGate:
    """工作线程等待事件循环连续推进后再继续。"""

    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.entered = asyncio.Event()
        self.release = threading.Event()

    def wait(self):
        self.loop.call_soon_threadsafe(self.entered.set)
        if not self.release.wait(10):
            raise AssertionError("工作期间事件循环未推进")

    async def heartbeat(self):
        try:
            await asyncio.wait_for(self.entered.wait(), timeout=10)
            for _ in range(2):
                await pulse()
        finally:
            self.release.set()


class StartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_cpu_bound_cold_index_allows_heartbeats(self):
        search._index.cache_clear()
        self.addCleanup(search._index.cache_clear)
        if not _MEASURE_LATENCY:
            # 在冷建真正交出线程的两个批次，各等一次事件循环回执。
            gates = [WorkerGate(), WorkerGate()]
            pending = iter(gates)

            def yield_batch(_delay):
                gate = next(pending, None)
                if gate is not None:
                    gate.wait()

            clock = SimpleNamespace(monotonic=count().__next__, sleep=yield_batch)
            with patch.object(search, "time", clock):
                building = asyncio.create_task(asyncio.to_thread(search._index))
                try:
                    for gate in gates:
                        await asyncio.wait_for(gate.entered.wait(), 10)
                        await pulse()
                        self.assertFalse(building.done())
                        gate.release.set()
                finally:
                    for gate in gates:
                        gate.release.set()
                    await building
            return

        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(1)
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        calls = 0
        normalize = matching.normalize_name

        def busy_normalize(name):
            nonlocal calls
            calls += 1
            if calls == 1:
                loop.call_soon_threadsafe(entered.set)
            if calls % 128 == 0:
                end = time.thread_time() + 0.001
                while time.thread_time() < end:
                    pass
            return normalize(name)

        with patch.object(matching, "normalize_name", busy_normalize):
            building = asyncio.create_task(asyncio.to_thread(search._index))
            try:
                await asyncio.wait_for(entered.wait(), timeout=5)
                for _ in range(2):
                    await pulse()
                    self.assertFalse(building.done(), "CPU 冷建期间未收到心跳")
            finally:
                await building

    async def test_initialize_and_first_wiki_lookup(self):
        search._index.cache_clear()
        self.addCleanup(search._index.cache_clear)
        host = object.__new__(plugin.WarframeSDJK)
        host.push = SimpleNamespace(start=lambda: None, task=None)
        host.renderer = SimpleNamespace(available=True)
        host.render_mode, host._routes = "text", {}
        for name in (
            "_rank_autoloop",
            "_valence_autoloop",
            "_revision_autoloop",
            "_community_autoloop",
            "_boot_warm",
        ):
            setattr(host, name, AsyncMock())
        gate = WorkerGate()
        with patch.object(damage_calc, "warmup", side_effect=gate.wait):
            heartbeat = asyncio.create_task(gate.heartbeat())
            await host.initialize()
            await asyncio.gather(host._warm_task, heartbeat)
        self.assertEqual(search._index.cache_info().currsize, 0)
        status = host._background_status["warmup"]
        self.assertEqual(status["result"], "ok")
        self.assertEqual(
            next(s["result"] for s in status["segments"] if s["name"] == "检索索引"), "deferred"
        )

        owner = WikiMiscCommands()
        owner._wiki_intro_on = lambda: False
        owner.client = SimpleNamespace(
            wiki_clarify=lambda query: "", wiki_lookup=lambda query: None
        )
        gate = WorkerGate()
        read = search._source_hashes

        def read_hashes():
            gate.wait()
            return read()

        with patch.object(search, "_source_hashes", side_effect=read_hashes):
            reply, _ = await asyncio.gather(
                owner._h_wiki(parse("wiki 战败旗帜"), None, "pc"), gate.heartbeat()
            )
        self.assertTrue(reply)
        self.assertEqual(search._index.cache_info().misses, 1)

    async def test_wm_cold_build_is_single_flight_off_loop(self):
        client = api_client.WarframeClient()
        self.addAsyncCleanup(client.close)
        raw = [{"id": "test", "slug": "fixture", "i18n": {"en": {"name": "Fixture"}}}]
        client._wm_v2 = AsyncMock(return_value=raw)
        gate = WorkerGate()

        def families(names):
            gate.wait()
            return frozenset()

        with patch.object(matching, "family_prefixes", side_effect=families) as build:
            a, b, _ = await asyncio.gather(client.wm_items(), client.wm_items(), gate.heartbeat())
            self.assertIs(a, b)
            self.assertEqual(a.by_slug["fixture"]["en"], "Fixture")
            self.assertEqual(build.call_count, 1)

    async def test_close_prevents_late_market_table_publication(self):
        for method, builder, table_attr in (
            ("wm_items", "_WMItems", "_wm_item_tables"),
            ("wm_riven_weapons", "_RivenWeapons", "_riven_tables"),
        ):
            with self.subTest(method=method):
                client = api_client.WarframeClient()
                self.addAsyncCleanup(client.close)
                raw = [{"id": "test", "slug": "fixture", "i18n": {"en": {"name": "Fixture"}}}]
                client._wm_v2 = AsyncMock(return_value=raw)
                constructor = getattr(api_client, builder)

                def close_during_build(*args):
                    client.begin_close()
                    return constructor(*args)

                with (
                    patch.object(api_client, builder, side_effect=close_during_build),
                    self.assertRaises(api_client.WarframeAPIError),
                ):
                    await getattr(client, method)()
                self.assertFalse(getattr(client, table_attr))

    async def test_market_language_tables_evict_least_recent(self):
        client = api_client.WarframeClient()
        self.addAsyncCleanup(client.close)
        raw = [{"id": "test", "slug": "fixture", "i18n": {"zh-hans": {"name": "测试"}}}]
        client._wm_v2 = AsyncMock(return_value=raw)
        client.MARKET_TABLE_LIMIT = 2
        for fetch, cache in (
            (client.wm_items, client._wm_item_tables),
            (client.wm_riven_weapons, client._riven_tables),
        ):
            with (
                patch.object(paths, "load_json", return_value={}),
                patch.object(client, "_lang_code", side_effect=["a", "b", "a", "c", "b"]),
            ):
                a = await fetch()
                b = await fetch()
                self.assertIs(await fetch(), a)
                await fetch()
                self.assertEqual(list(cache), ["a", "c"])
                self.assertEqual(await fetch(), b)

    async def test_large_http_json_decodes_off_loop(self):
        client = api_client.WarframeClient()
        self.addAsyncCleanup(client.close)
        loop_thread = threading.get_ident()
        seen = []
        decode = json.loads

        def observed(response):
            seen.append(threading.get_ident())
            return decode(response)

        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))
        for length in (16, 256 * 1024):
            url = f"https://fixture.test/{length}"
            body = {"value": "x" * length}
            response = httpx.Response(200, json=body, request=httpx.Request("GET", url))
            with patch.object(json, "loads", observed):
                self.assertEqual(await client._fetch_json(url, ttl=60, retries=0), body)
        self.assertEqual(seen[0], loop_thread)
        self.assertNotEqual(seen[1], loop_thread)


if __name__ == "__main__":
    unittest.main()
