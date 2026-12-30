"""启动、首次检索与长期使用中的缓存边界。"""

import edition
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
from core.sources import market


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


class TableTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def client(self, **kw):
        c = api_client.WarframeClient(reference_dir=self.root, **kw)
        self.addAsyncCleanup(c.close)
        return c

    async def test_dictionary_persist_scope_and_force(self):
        calls = []

        async def get(url, **kw):
            calls.append((url, kw["headers"]["language"]))
            return {"data": [{"slug": "sample", "id": str(len(calls))}]}

        first = self.client()
        first._fetch_json = get
        items = await asyncio.gather(*(first.wm_items() for _ in range(8)))
        self.assertTrue(all(x is items[0] for x in items))
        self.assertEqual(len(calls), 1)
        await first.close()
        c = self.client()
        c._fetch_json = get
        self.assertEqual((await c.wm_items())[0]["id"], "1")
        self.assertEqual(len(calls), 1)
        with api_client.i18n.use_lang("en"):
            self.assertEqual((await c.wm_items())[0]["id"], "2")
        other = self.client(wm_v2_base="https://example.org/v2")
        other._fetch_json = get
        self.assertEqual((await other.wm_items())[0]["id"], "3")
        self.assertEqual((await c.wm_items(refresh=True))[0]["id"], "4")
        self.assertEqual(len(calls), 4)
        for file in (self.root / "reference_cache").glob("items*.json"):
            file.write_bytes(b"{")
        c = self.client()
        c._fetch_json = get
        self.assertEqual((await c.wm_items())[0]["id"], "5")
        self.assertEqual(len(calls), 5)
        c._fetch_json = AsyncMock(return_value={"data": []})
        with self.assertRaises(api_client.WarframeAPIError):
            await c.wm_items(refresh=True)
        self.assertEqual((await self.client().wm_items())[0]["id"], "5")

    async def test_first_forced_lookup_after_restart_bypasses_disk(self):
        old = self.client()
        old._fetch_json = AsyncMock(return_value={"data": [{"id": "old", "slug": "first"}]})
        await old.wm_items()
        await old.close()
        fresh = self.client()
        fresh._fetch_json = AsyncMock(return_value={"data": [{"id": "new", "slug": "second"}]})
        rows = await asyncio.gather(*(fresh.wm_items(refresh=True) for _ in range(6)))
        fresh._fetch_json.assert_awaited_once()
        self.assertTrue(all(x[0]["id"] == "new" for x in rows))
        final = self.client()
        final._fetch_json = AsyncMock(side_effect=AssertionError("unexpected fetch"))
        self.assertEqual((await final.wm_items())[0]["id"], "new")

    async def test_bad_first_schedule_does_not_block_recovery(self):
        from core import arbi

        c = self.client()
        series = [
            {"startTs": time.time() - 10, "nodes": ["A"], "seq": indexes}
            for indexes in ([], [0, 0])
        ]

        async def get(url, **kwargs):
            if url.endswith("schedule.v2.json"):
                return series.pop(0)
            if url.endswith("nodes.zh.json"):
                return {"nodes": {"A": {"nameZh": "甲"}}}
            return {"tierBuckets": {"S": ["A"]}}

        c._fetch_json = get
        with self.assertRaises(api_client.WarframeAPIError):
            await arbi.fetch_tables(c)
        self.assertFalse((self.root / "reference_cache/arb-schedule.json").exists())
        schedule, nodes, _ = await arbi.fetch_tables(c)
        self.assertEqual(nodes[arbi.key_at(schedule)[0]]["nameZh"], "甲")
        self.assertEqual(series, [])

    async def test_no_orders_or_custom_headers_saved(self):
        c = self.client()
        c._fetch_json = AsyncMock(return_value={"data": []})
        await c._wm_v2("/orders/item/sample", ttl=90)
        c._fetch_json.return_value = {"data": [{"id": "i", "slug": "s"}]}
        await c._wm_v2("/items", ttl=86400, headers={"x-variant": "demo"})
        self.assertFalse((self.root / "reference_cache").exists())

    async def test_arbitration_week_and_expiry(self):
        from core import arbi

        week = 7 * 86400
        self.assertEqual(arbi.TABLE_TTL, week)
        now = int(time.time())
        day = 86400
        sched = {"startTs": now - 10, "stepSec": 3600, "seq": [0] * 24 * 10, "nodes": ["A"]}
        tables = {
            "arbys.schedule.v2.json": sched,
            "arbys.nodes.zh.json": {"nodes": {"A": {"nameZh": "甲"}}},
            "tierlist.default.json": {"tierBuckets": {"S": ["A"]}},
        }
        calls = []

        async def fetch(url, **kw):
            calls.append(url)
            return tables[url.rsplit("/", 1)[1]]

        with patch("time.time", return_value=now) as wall:
            c = self.client()
            c._fetch_json = fetch
            await asyncio.gather(*(arbi.fetch_tables(c) for _ in range(6)))
            self.assertEqual(len(calls), 3)
            await c.close()
            c = self.client()
            c._fetch_json = fetch
            wall.return_value = now + week - 1
            self.assertEqual((await arbi.fetch_tables(c))[0], sched)
            self.assertEqual(len(calls), 3)
            wall.return_value += 1
            await arbi.fetch_tables(c)
            await asyncio.gather(*c.reference_tables.jobs.values())
            self.assertEqual(len(calls), 6)
            wall.return_value = now + 10 * day
            with self.assertRaises(api_client.WarframeAPIError):
                await arbi.fetch_tables(c)

    async def test_stale_read_does_not_wait_or_replace_on_failure(self):
        wall = int(time.time())
        c = self.client()
        cache = c.reference_tables

        async def broken():
            await wait.wait()
            raise OSError("offline")

        wait = asyncio.Event()
        with patch("time.time", return_value=wall) as clock:
            good = AsyncMock(return_value={"value": "old"})

            def check(value):
                self.assertIsInstance(value, dict)

            await cache.get("probe", 60, good, check)
            path = self.root / "reference_cache/probe.json"
            before = path.read_bytes()
            clock.return_value += 61
            for _ in range(3):
                row = await asyncio.wait_for(cache.get("probe", 60, broken, check), 2)
                self.assertEqual(row, {"value": "old"})
            self.assertEqual(len(cache.jobs), 1)
            wait.set()
            await asyncio.gather(*cache.jobs.values(), return_exceptions=True)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(await cache.get("probe", 60, good, check), row)
            good.assert_awaited_once()

    async def test_no_result_after_close_or_write_on_symlink(self):
        client = self.client()
        gate = asyncio.Event()

        async def delayed():
            gate.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(client.reference_tables.get("test", 30, delayed, lambda d: None))
        await gate.wait()
        await client.close()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse((self.root / "reference_cache").exists())
        target = self.root / "other"
        target.mkdir()
        (self.root / "reference_cache").symlink_to(target, target_is_directory=True)
        val = await self.client().reference_tables.get(
            "test", 30, AsyncMock(return_value=[1]), lambda d: None
        )
        self.assertEqual(val, [1])
        self.assertFalse(list(target.iterdir()))

    async def test_incursions_reuse_across_restart(self):
        day = int(time.time() // 86400) * 86400
        c = self.client()
        c._source_text = AsyncMock(return_value=f"{day};One,Two")
        self.assertEqual((await c.steel_path_incursions("pc"))["nodes"], ["One", "Two"])
        await c.close()
        other = self.client()
        other._source_text = AsyncMock(return_value=f"{day + 86400};Three")
        self.assertEqual((await other.steel_path_incursions("pc"))["nodes"], ["One", "Two"])
        other._source_text.assert_not_awaited()
        with patch("time.time", return_value=day + 86401):
            self.assertEqual((await other.steel_path_incursions("pc"))["nodes"], ["Three"])
        other._source_text.assert_awaited_once()

    async def test_queries_that_do_not_need_the_market(self):
        from core.commands.market import MarketCommands

        c = self.client()
        c.wm_items = AsyncMock(return_value=[{"zh": "补充译名", "game_ref": "/missing"}])
        c.worldstate = AsyncMock(
            return_value={"days": [{"events": [{"ref": "/missing", "name": "已译"}]}]}
        )
        await c.calendar("pc")
        await c.calendar("pc", resolve_rewards=False)
        c.wm_items.assert_not_awaited()
        with patch("core.sources.missions.store_item_zh", return_value="现有名"):
            alerts = [{"mission": {"reward": {"items": ["/known"]}}}]
            await c._resolve_alert_items(alerts)
            self.assertEqual(alerts[0]["mission"]["reward"]["item"], "现有名")
        await c._fill_variant_zh([{"en": "Probe", "url_name": "probe", "zh": ""}])
        c.wm_items.assert_not_awaited()
        c.worldstate.return_value = {"days": [{"events": [{"ref": "/missing"}]}]}
        await c.calendar("pc", resolve_rewards=False)
        c.wm_items.assert_not_awaited()
        self.assertEqual((await c.calendar("pc"))["days"][0]["events"][0]["name"], "补充译名")
        c.wm_items.assert_awaited_once()
        bot = MarketCommands()
        bot.page_size = 10
        bot.client = SimpleNamespace(
            wm_veiled_stats=AsyncMock(
                return_value={"Rifle": {"median": 5, "min": 2, "max": 6, "vol": 9}}
            )
        )
        result = await bot._h_riven_rank(parse("紫卡排行 未开"), None, "pc")
        self.assertIn("warframe.market", result.footer)

    async def test_warmup_without_rankings(self):
        host = object.__new__(plugin.WarframeSDJK)
        host._background_status = {}
        host._refresh_from_community = AsyncMock()
        host._refresh_static_community = AsyncMock()
        host.client = SimpleNamespace(
            wm_items=AsyncMock(return_value=[1]), wm_riven_weapons=AsyncMock(return_value=[1])
        )
        await host._boot_warm(include_community=False)
        host.client.wm_items.assert_awaited_once()
        host.client.wm_riven_weapons.assert_awaited_once()
        host._refresh_from_community.assert_not_awaited()
        host._refresh_static_community.assert_not_awaited()
        self.assertEqual(host._background_status["boot"]["result"], "ok")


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

    async def test_snapshot_default_keeps_delivery_and_expensive_work_separate(self):
        schema = json.loads((edition.ROOT / "_conf_schema.json").read_bytes())
        if not edition.MODERN:
            self.assertNotIn("lab_extended_updates", schema)
            self.assertNotIn("lab_background", schema)
            policy = await plugin.BUNDLE.start(SimpleNamespace())
            self.assertTrue(policy.data and policy.push)
            return
        from ui_modern import bundle

        self.assertIs(schema["lab_background"]["default"], True)
        self.assertIs(schema["lab_extended_updates"]["default"], False)
        self.assertIs(schema["lab_push_enabled"]["default"], False)
        self.assertIs(schema["asset_auto_download"]["default"], False)
        for enabled, extended, push in (
            (True, False, False),
            (True, False, True),
            (True, True, False),
            (False, True, False),
            (False, False, True),
        ):
            host = object.__new__(plugin.WarframeSDJK)
            host.lab_background, host.lab_extended_updates = enabled, extended
            host.lab_push_enabled = push
            host._background_status = {}
            host._refresh_from_community = AsyncMock(return_value={"shop": "refreshed"})
            host._refresh_static_community = AsyncMock(return_value={"ratings": "fresh"})
            host._community_autoloop = AsyncMock()
            with patch.object(bundle.expedition, "attach", AsyncMock()):
                policy = await plugin.BUNDLE.start(host)
                self.assertIs(policy.push, push)
                self.assertIs(policy.data, enabled and extended)
                self.assertIs(policy.warmup, enabled)
                task = getattr(host, "_community_task", None)
                if enabled and not extended:
                    await plugin.BUNDLE.start(host)
                    self.assertIs(task, host._community_task)
                    await asyncio.wait_for(task, 2)
                    self.assertEqual(host._background_status["community"]["result"], "ok")
                else:
                    self.assertIsNone(task)
                for work in (
                    host._refresh_from_community,
                    host._refresh_static_community,
                    host._community_autoloop,
                ):
                    self.assertEqual(work.await_count, int(enabled and not extended))

    async def test_snapshot_failure_does_not_prevent_next_tick_or_clean_shutdown(self):
        if not edition.MODERN:
            host = object.__new__(plugin.WarframeSDJK)
            host._background_status = {}
            host._refresh_from_community = AsyncMock(return_value={"shop": "failed"})
            host._refresh_static_community = AsyncMock(return_value={"baro": "fresh"})
            host.client = SimpleNamespace(
                wm_items=AsyncMock(return_value=["item"]),
                wm_riven_weapons=AsyncMock(return_value=["weapon"]),
            )
            await host._boot_warm()
            self.assertEqual(host._background_status["boot"]["result"], "degraded")
            host._refresh_static_community.assert_awaited_once()
            return
        from ui_modern import bundle

        host = object.__new__(plugin.WarframeSDJK)
        host._background_status = {}
        host._refresh_from_community = AsyncMock(side_effect=TimeoutError("offline"))
        host._refresh_static_community = AsyncMock(return_value={"baro": "fresh"})
        host._community_autoloop = AsyncMock()
        await bundle._sync_snapshots(host)
        self.assertEqual(host._background_status["community"]["result"], "degraded")
        self.assertEqual(host._community_autoloop.await_count, 1)
        self.assertEqual(host._refresh_static_community.await_count, 1)
        blocked, closed = asyncio.Event(), asyncio.Event()

        async def pending():
            blocked.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()

        host._refresh_from_community = pending
        task = asyncio.create_task(bundle._sync_snapshots(host))
        await asyncio.wait_for(blocked.wait(), timeout=2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(closed.is_set())
        self.assertEqual(host._background_status["community"]["state"], "cancelled")
        self.assertEqual(host._community_autoloop.await_count, 1)

    async def test_initialize_and_first_wiki_lookup(self):
        search._index.cache_clear()
        self.addCleanup(search._index.cache_clear)
        host = object.__new__(plugin.WarframeSDJK)
        if edition.MODERN:
            host.cfg = {}
            host.client = SimpleNamespace()
            host.lab_background = True
            host.lab_extended_updates = True
            host.lab_push_enabled = False
        host.push = SimpleNamespace(start=lambda: None, task=None)
        host.renderer = SimpleNamespace(available=True)
        host._card_renderer = plugin.BUNDLE.image_port(host.renderer)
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
            port = host._card_renderer
            with patch.object(port, "probe", wraps=port.probe) as probe:
                await host.initialize()
                probe.assert_called_once_with()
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
                constructor = getattr(market, builder)

                def close_during_build(*args):
                    client.begin_close()
                    return constructor(*args)

                with (
                    patch.object(market, builder, side_effect=close_during_build) as build,
                    self.assertRaises(api_client.WarframeAPIError),
                ):
                    await getattr(client, method)()
                build.assert_called_once()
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


class ReloadMemoryTests(unittest.IsolatedAsyncioTestCase):
    def host(self):
        host = object.__new__(plugin.WarframeSDJK)
        host.push = SimpleNamespace(stop=AsyncMock())
        host.client = SimpleNamespace(close=AsyncMock())
        host._generation = plugin.plugin_cache.register_instance(host)
        host._active_requests = set()
        return host

    async def test_last_generation_and_repeated_cold_load(self):
        from core import de_worldstate, drops, tents
        import weakref
        import tracemalloc

        lifecycle = plugin.plugin_cache
        if not tracemalloc.is_tracing():
            tracemalloc.start()
            self.addCleanup(tracemalloc.stop)
        refs = []
        sizes = []
        with patch.object(lifecycle, "_trim_heap") as trim:
            for idx in range(5):
                old, current = self.host(), self.host()
                refs.append(weakref.ref(old))
                await asyncio.to_thread(damage_calc.warmup)
                self.assertTrue(de_worldstate.nodes_zh())
                self.assertTrue(drops.relic_tables()[0])
                self.assertEqual(len(tents.fornax_bounties(96706)), 16)
                if idx == 0:
                    self.assertTrue(await asyncio.to_thread(search._index))
                await old.terminate()
                self.assertTrue(damage_calc._cache)
                del old
                await asyncio.gather(current.terminate(), current.terminate())
                current.client.close.assert_awaited_once()
                self.assertFalse(damage_calc._cache)
                self.assertFalse(paths._JSON_CACHE)
                self.assertEqual(search._index.cache_info().currsize, 0)
                self.assertEqual(trim.call_count, idx + 1)
                sizes.append(tracemalloc.get_traced_memory()[0])
            self.assertTrue(all(ref() is None for ref in refs), sizes)

    async def test_drain_before_cleanup(self):
        host = self.host()
        done = asyncio.get_running_loop().create_future()
        host._active_requests.add(done)
        rendered = asyncio.Event()
        host._card_render_tasks = {asyncio.create_task(rendered.wait())}
        host.renderer = SimpleNamespace(release_cached_data=lambda: setattr(host, "released", True))
        await host.terminate()
        self.assertFalse(hasattr(host, "released"))
        host._active_requests.remove(done)
        done.set_result(None)
        rendered.set()
        await host._release_task
        self.assertTrue(host.released)

    async def test_warm_thread_and_caller_cancellation(self):
        host = self.host()
        gate = WorkerGate()
        host._warm_task = asyncio.create_task(asyncio.to_thread(gate.wait))
        await gate.entered.wait()
        caller = asyncio.create_task(host.terminate())
        await asyncio.sleep(0)
        caller.cancel()
        gate.release.set()
        with self.assertRaises(asyncio.CancelledError):
            await caller
        self.assertFalse(host._warm_task.cancelled())
        host.client.close.assert_awaited_once()

    def test_optional_trim(self):
        import ctypes
        from unittest.mock import Mock

        lifecycle = plugin.plugin_cache
        with patch.object(sys, "platform", "linux"), patch.object(ctypes, "CDLL") as libc:
            trim = Mock(return_value=1)
            libc.return_value = SimpleNamespace(malloc_trim=trim)
            self.assertEqual(lifecycle._trim_heap(), 1)
            trim.assert_called_once_with(0)
            libc.return_value = SimpleNamespace()
            self.assertIsNone(lifecycle._trim_heap())
            libc.side_effect = OSError
            self.assertIsNone(lifecycle._trim_heap())
        with patch.object(sys, "platform", "darwin"), patch.object(ctypes, "CDLL") as libc:
            self.assertIsNone(lifecycle._trim_heap())
            libc.assert_not_called()

    async def test_late_release_and_isolated_failure(self):
        host = self.host()
        gate = asyncio.Event()
        host._warm_task = asyncio.create_task(gate.wait())
        wait = asyncio.wait

        async def short(tasks, **kw):
            return await wait(tasks, timeout=0.05)

        with patch.object(asyncio, "wait", short):
            await host.terminate()
        self.assertFalse(host._release_task.done())
        current = self.host()
        gate.set()
        await host._release_task
        with (
            patch.object(matching, "_release_cached_data", side_effect=ValueError),
            patch.object(paths, "_release_cached_data") as clear,
        ):
            await current.terminate()
            clear.assert_called_once()

    async def test_ssl_single_flight(self):
        api_client._clear_ssl_contexts()
        self.addCleanup(api_client._clear_ssl_contexts)
        gate = WorkerGate()
        create = httpx.create_ssl_context

        def cold(**kwargs):
            gate.wait()
            return create(**kwargs)

        with patch.object(httpx, "create_ssl_context", side_effect=cold) as init:
            requests = asyncio.gather(*(api_client._public_ssl_context() for _ in range(8)))
            await gate.heartbeat()
            contexts = await requests
            self.assertTrue(all(ctx is contexts[0] for ctx in contexts))
            init.assert_called_once_with(verify=True, trust_env=True)
        self.assertIsNot(api_client._get_ssl_context(False), contexts[0])
        with patch.dict(os.environ, {"SSL_CERT_FILE": "invalid-test-path"}):
            with self.assertRaises(OSError):
                await api_client._public_ssl_context()
        self.assertIs(await api_client._public_ssl_context(), contexts[0])
        api_client._clear_ssl_contexts()
        self.assertIsNot(await api_client._public_ssl_context(), contexts[0])


if __name__ == "__main__":
    unittest.main()
