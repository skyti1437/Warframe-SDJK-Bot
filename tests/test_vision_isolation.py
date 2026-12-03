"""主动迁移后的严格路由与真实 handler 限流；所有渠道/OCR 均为内存桩。"""

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.commands.riven import RivenCommands
from core.commands.scan import ScanCommands
from core.commands import vision
from core.commands.vision import VisionCommands


class Provider:
    def __init__(self, name):
        self.name = name
        self.calls = []

    def meta(self):
        return SimpleNamespace(id=self.name)

    async def text_chat(self, **request):
        self.calls.append(request)
        text = (
            "+10% 暴击伤害\n+20% 攻击速度"
            if request["prompt"] == VisionCommands._RIVEN_LINE_PROMPT
            else '{"weapon":"欧玛","positive":[["暴击伤害",10],["攻击速度",20]]}'
        )
        return SimpleNamespace(completion_text=text)


class Host(ScanCommands, VisionCommands, RivenCommands):
    def __init__(self, cfg):
        self.cfg = cfg
        self._ocr_busy = set()
        self._ocr_last = {}
        self.providers = {name: Provider(name) for name in ("compat", "riven", "scan", "line")}
        self.lookups = []
        self.context = SimpleNamespace(
            get_provider_by_id=self.lookup, get_all_providers=self.enumerate
        )

    def lookup(self, name):
        self.lookups.append(name)
        return self.providers.get(name)

    @staticmethod
    def enumerate():
        raise AssertionError("隔离任务不应枚举自动渠道")

    @staticmethod
    def _safe_sender(event):
        return event.sender

    @staticmethod
    def _event_has_image(event):
        return True

    async def _image_data_urls(self, event):
        return ["synthetic-memory-image"]


class BrokenConfig(dict):
    def __init__(self, *args, broken=()):
        super().__init__(*args)
        self.broken = set(broken)

    def get(self, key, default=None):
        if key in self.broken:
            raise RuntimeError("合成配置读取失败")
        return super().get(key, default)


class IsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_ocr_is_explicit_and_preserves_local_priority(self):
        host = Host({"riven_single_ocr": True, "vision_routes_isolated": True})
        self.assertTrue(host._use_single_riven_ocr())
        reply = await host._h_riven_analysis(
            SimpleNamespace(content=[]), SimpleNamespace(sender="test"), "pc"
        )
        self.assertIn("主读渠道不可用", reply.raw_text)
        self.assertEqual(host.lookups, [])
        for enabled, ok in ((True, True), (False, False), (False, True)):
            host.local_ocr = SimpleNamespace(status=lambda: {"enabled": enabled, "ok": ok})
            self.assertEqual(host._use_single_riven_ocr(), ok and not enabled)

    def test_single_ocr_rereads_agree_without_overriding_a_digit(self):
        from core import riven_ocr_reader as reader

        def observation(lines, confirmed=False):
            obs = reader.Observation({"weapon": "合成名称", "lines": lines})
            if confirmed:
                pos, neg, legal, _ = VisionCommands._riven_lines_legal(lines)
                self.assertTrue(legal)
                obs.accepted = reader.Fields(pos, neg, 0)
            return obs

        clean = ["+20% 攻击速度", "+30% 暴击伤害", "-8% 暴击几率"]
        primary = observation(["+21% 攻击速度", *clean[1:]])
        second = observation(clean, True)
        third = observation(clean, True)
        self.assertIsNone(reader._select(primary, second, third))
        primary = observation(clean)
        self.assertTrue(reader._confirms(primary, second))
        self.assertIs(reader._select(primary, second, third), second)

    async def test_ocr_first_image_has_no_placeholder_or_automatic_retry(self):
        from unittest.mock import MagicMock
        from core import riven_ocr_reader as reader

        packet = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    index=0, delta=SimpleNamespace(content="原文"), finish_reason="stop"
                )
            ]
        )
        stream = MagicMock()
        stream.__aiter__.return_value = [packet]
        create = AsyncMock(return_value=stream)
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        provider = MagicMock()
        provider.client.with_options.return_value = client
        provider.get_model.return_value = "配置渠道"
        text = await reader.transcribe(provider, "image", "")
        self.assertEqual(text, "原文")
        provider.client.with_options.assert_called_once_with(max_retries=0)
        kwargs = create.await_args.kwargs
        self.assertEqual(
            kwargs["messages"],
            [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "image"}}]}],
        )
        self.assertEqual(
            (kwargs["temperature"], kwargs["max_tokens"], kwargs["stream"]), (0, 2048, True)
        )

    async def test_scan_equipment_uses_explicit_route_and_preserves_main(self):
        for isolated in (False, True):
            host = Host(
                {
                    "vision_routes_isolated": isolated,
                    "vision_provider_id_scan": "scan",
                    "vision_provider_id_scan_equipment": "equipment",
                }
            )
            equipment = host.providers["equipment"] = Provider("equipment")
            equipment.text_chat = AsyncMock(
                return_value=SimpleNamespace(completion_text='{"mods":[{"name":"合成装备"}]}')
            )
            observed = await host._read_scan_focus("synthetic-memory-image", "mods")
            self.assertEqual(observed["mods"][0]["name"], "合成装备")
            self.assertEqual(observed["_recognition"]["provider_id"], "equipment")
            self.assertEqual(equipment.text_chat.await_count, 1)
            self.assertFalse(host.providers["scan"].calls)
            self.assertEqual(host._scan_vision_providers(), [host.providers["scan"]])
            host.cfg["vision_provider_id_scan_equipment"] = "missing"
            self.assertIsNone(await host._read_scan_focus("synthetic-memory-image", "mods"))
            self.assertEqual(equipment.text_chat.await_count, 1)
            self.assertFalse(host.providers["scan"].calls)

    def test_scan_equipment_empty_inherits_scan_and_invalid_config_stops(self):
        for isolated in (False, True):
            host = Host({"vision_routes_isolated": isolated, "vision_provider_id_scan": "scan"})
            self.assertEqual(host._scan_equipment_providers(), [host.providers["scan"]])
            for invalid in (None, 8, [], {}):
                host.cfg["vision_provider_id_scan_equipment"] = invalid
                self.assertEqual(host._scan_equipment_providers(), [])
        host = Host({"vision_routes_isolated": True, "vision_provider_id": "compat"})
        self.assertEqual(host._scan_equipment_providers(), [])
        self.assertFalse(host.lookups)

    def test_missing_flag_and_explicit_false_preserve_legacy_inheritance(self):
        for extra in ({}, {"vision_routes_isolated": False}):
            host = Host({"vision_provider_id": "compat", **extra})
            self.assertFalse(host._vision_routes_isolated())
            for method in (
                host._riven_vision_providers,
                host._scan_vision_providers,
                host._line_vision_providers,
            ):
                self.assertEqual(method(), [host.providers["compat"]])
            host.cfg["vision_provider_id_line"] = "missing"
            self.assertEqual(host._line_vision_providers(), [host.providers["compat"]])

    async def test_empty_strict_routes_never_call_compat_or_automatic_provider(self):
        host = Host({"vision_routes_isolated": True, "vision_provider_id": "compat"})
        self.assertEqual(host._riven_vision_providers(), [])
        self.assertEqual(host._scan_vision_providers(), [])
        self.assertEqual(host._line_vision_providers(), [])
        self.assertIsNone(await host._extract_riven_from_image("synthetic-memory-image"))
        self.assertEqual(host.lookups, [])
        self.assertFalse(any(p.calls for p in host.providers.values()))

    def test_strict_explicit_routes_are_independent(self):
        host = Host(
            {
                "vision_routes_isolated": True,
                "vision_provider_id": "compat",
                "vision_provider_id_riven": "riven",
                "vision_provider_id_scan": "scan",
                "vision_provider_id_line": "line",
            }
        )
        self.assertEqual(host._riven_vision_providers(), [host.providers["riven"]])
        self.assertEqual(host._scan_vision_providers(), [host.providers["scan"]])
        self.assertEqual(host._line_vision_providers(), [host.providers["line"]])
        host.cfg["vision_provider_id_riven"] = "missing"
        self.assertEqual(host._riven_vision_providers(), [])
        self.assertEqual(host._line_vision_providers(), [host.providers["line"]])
        self.assertEqual(host._scan_vision_providers(), [host.providers["scan"]])

    async def test_strict_empty_line_inherits_only_riven_and_missing_line_does_not_fallback(self):
        host = Host(
            {
                "vision_routes_isolated": True,
                "vision_provider_id": "compat",
                "vision_provider_id_riven": "riven",
            }
        )
        await host._extract_riven_from_image("synthetic-memory-image")
        self.assertEqual(len(host.providers["riven"].calls), 2)
        self.assertFalse(host.providers["compat"].calls)
        host.providers["riven"].calls.clear()
        host.cfg["vision_provider_id_line"] = "missing"
        await host._extract_riven_from_image("synthetic-memory-image")
        self.assertEqual(len(host.providers["riven"].calls), 1)
        self.assertEqual(
            host.providers["riven"].calls[0]["prompt"], VisionCommands._RIVEN_JSON_PROMPT
        )

    def test_invalid_flag_types_and_unreadable_flag_fail_closed(self):
        configs = [
            {"vision_provider_id": "compat", "vision_routes_isolated": value}
            for value in (None, 0, 1, "false", "true", [], {})
        ]
        configs.append(
            BrokenConfig({"vision_provider_id": "compat"}, broken=("vision_routes_isolated",))
        )
        for cfg in configs:
            with self.subTest(cfg=cfg):
                host = Host(cfg)
                self.assertTrue(host._vision_routes_isolated())
                self.assertEqual(host._riven_vision_providers(), [])
                self.assertEqual(host._scan_vision_providers(), [])
                self.assertEqual(host._line_vision_providers(), [])
                self.assertEqual(host.lookups, [])

    async def test_broken_or_nonstring_strict_line_setting_is_not_treated_as_empty(self):
        for cfg in (
            BrokenConfig(
                {"vision_routes_isolated": True, "vision_provider_id_riven": "riven"},
                broken=("vision_provider_id_line",),
            ),
            {
                "vision_routes_isolated": True,
                "vision_provider_id_riven": "riven",
                "vision_provider_id_line": 1,
            },
        ):
            host = Host(cfg)
            await host._extract_riven_from_image("synthetic-memory-image")
            self.assertEqual(len(host.providers["riven"].calls), 1)

    async def test_enabled_local_ocr_still_returns_before_any_cloud_selector(self):
        host = Host({"vision_routes_isolated": True})
        host.local_ocr = SimpleNamespace(
            status=lambda: {"enabled": True, "ok": True},
            recognize=AsyncMock(
                return_value={"state": "partial", "structured": {"weapon": "欧玛"}}
            ),
        )
        result = await host._extract_riven_from_image("data:image/png;base64,eA==")
        self.assertEqual(result["_local_ocr"]["state"], "partial")
        host.local_ocr.recognize.assert_awaited_once_with(b"x")
        self.assertEqual(host.lookups, [])
        self.assertFalse(any(p.calls for p in host.providers.values()))

    async def test_failure_refunds_only_its_own_task_cooldown_through_handlers(self):
        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        parsed = SimpleNamespace(content=[])
        host = Host({"vision_routes_isolated": True, "scan_cooldown": 60})
        host._vision_gate(event, "识卡", task="scan")
        scan_stamp = host._vision_last("scan")["user"]
        host._extract_riven_from_image = AsyncMock(return_value=None)
        await host._h_riven_analysis(parsed, event, "pc")
        self.assertEqual(host._vision_last("scan")["user"], scan_stamp)
        self.assertNotIn("user", host._vision_last("riven"))
        host._vision_last("scan").clear()
        host._vision_gate(event, "紫卡", task="riven")
        riven_stamp = host._vision_last("riven")["user"]
        host._extract_loadout_validated = AsyncMock(return_value=None)
        await host._h_scan(parsed, event, "pc")
        self.assertEqual(host._vision_last("riven")["user"], riven_stamp)
        self.assertNotIn("user", host._vision_last("scan"))

    def test_refund_does_not_remove_a_later_request_stamp(self):
        last = {"user": 2.0}
        Host._vision_refund(last, "user", 1.0)
        self.assertEqual(last, {"user": 2.0})

    async def test_cancel_during_local_recognition_refunds_only_its_stamp(self):
        host = Host({"vision_routes_isolated": True, "scan_cooldown": 60})
        host._image_data_urls = AsyncMock(return_value=["data:image/png;base64,eA=="])
        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        parsed = SimpleNamespace(content=[])
        entered = asyncio.Event()

        async def recognize(image):
            self.assertEqual(image, b"x")
            entered.set()
            await asyncio.Future()

        host.local_ocr = SimpleNamespace(
            status=lambda: {"enabled": True, "ok": True}, recognize=AsyncMock(side_effect=recognize)
        )
        last = host._vision_last("riven")
        for newer in (False, True):
            entered.clear()
            task = asyncio.create_task(host._h_riven_analysis(parsed, event, "pc"))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                if newer:
                    replacement = last["user"] + 1
                    last["user"] = replacement
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertEqual(last, {"user": replacement} if newer else {})
            self.assertFalse(host._ocr_busy)
        self.assertEqual(host.local_ocr.recognize.await_count, 2)

    async def test_cloud_failure_cooldown_starts_at_completion(self):
        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        for failure in ("empty", "parse", "timeout", "error"):
            with self.subTest(failure=failure):
                host = Host(
                    {
                        "vision_routes_isolated": True,
                        "vision_provider_id_riven": "riven",
                        "vision_provider_id_line": "missing",
                        "scan_cooldown": 60,
                    }
                )
                now = [10.0]

                async def chat(**kwargs):
                    now[0] += 80
                    if failure == "timeout":
                        raise asyncio.TimeoutError
                    if failure == "error":
                        raise RuntimeError
                    return SimpleNamespace(completion_text="{" if failure == "parse" else "")

                provider = host.providers["riven"]
                provider.text_chat = AsyncMock(side_effect=chat)
                with patch.object(vision, "time", SimpleNamespace(monotonic=lambda: now[0])):
                    await host._h_riven_analysis(SimpleNamespace(content=[]), event, "pc")
                    self.assertEqual(host._vision_last("riven"), {"user": 90})
                    self.assertIsNotNone(host._vision_gate(event, "紫卡", task="riven")[0])
                    provider.text_chat.assert_awaited_once()

    async def test_scan_cancel_before_and_after_dispatch_fences_children(self):
        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        for dispatched in (False, True):
            host = Host({"scan_cooldown": 60})
            provider = host.providers["scan"]
            entered, release = asyncio.Event(), asyncio.Event()
            children = []

            async def late():
                await release.wait()
                await vision._vision_chat(provider, prompt="late")

            async def extract(image):
                children.append(asyncio.create_task(late()))
                if dispatched:
                    await vision._vision_chat(provider, prompt="first")
                entered.set()
                await asyncio.Future()

            host._extract_loadout_validated = extract
            now = [1.0]
            with patch.object(vision, "time", SimpleNamespace(monotonic=lambda: now[0])):
                task = asyncio.create_task(host._h_scan(SimpleNamespace(content=[]), event, "pc"))
                await asyncio.wait_for(entered.wait(), 1)
                now[0] = 80.0
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                release.set()
                with self.assertRaises(asyncio.CancelledError):
                    await children[0]
            self.assertEqual(len(provider.calls), int(dispatched))
            self.assertEqual(host._ocr_last, {"user": 80.0} if dispatched else {})
            self.assertFalse(host._ocr_busy)

    async def test_dual_read_and_local_fallback_charge_the_shared_account(self):
        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        for fallback, expected in ((None, 2), (True, 2), (False, 0)):
            with self.subTest(fallback=fallback):
                host = Host(
                    {
                        "vision_routes_isolated": True,
                        "vision_provider_id_riven": "riven",
                        "vision_provider_id_line": "line",
                        "riven_local_cloud_fallback": fallback,
                    }
                )
                providers = [host.providers[k] for k in ("riven", "line")]
                for provider in providers:
                    provider.provider_config = {"provider_source_id": "same-account"}
                    provider.text_chat = AsyncMock(return_value=SimpleNamespace(completion_text=""))
                if fallback is not None:
                    host._image_data_urls = AsyncMock(return_value=["data:image/png;base64,eA=="])
                    host.local_ocr = SimpleNamespace(
                        status=lambda: {"enabled": True, "ok": True},
                        recognize=AsyncMock(return_value={"state": "partial"}),
                    )
                with patch.dict(vision._VISION_LIMITS, provider=2):
                    await host._h_riven_analysis(SimpleNamespace(content=[]), event, "pc")
                    self.assertEqual(sum(p.text_chat.await_count for p in providers), expected)
                    key = host.vision_provider_budget_key(providers[0])
                    self.assertEqual(host.reserve_vision_provider_budget(key), not expected)
                if fallback is not None:
                    host.local_ocr.recognize.assert_awaited_once()
                self.assertEqual(bool(host._vision_last("riven")), bool(expected))

    async def test_partial_dual_dispatch_retains_cooldown_and_panel_charge(self):
        host = Host({"vision_routes_isolated": True, "vision_provider_id_riven": "riven"})
        provider = host.providers["riven"]
        provider.text_chat = AsyncMock(return_value=SimpleNamespace(completion_text=""))
        key = host.vision_provider_budget_key(provider)
        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        with patch.dict(vision._VISION_LIMITS, provider=2):
            self.assertTrue(host.reserve_vision_provider_budget(key))
            reply = await host._h_riven_analysis(SimpleNamespace(content=[]), event, "pc")
            self.assertIn("次数已达上限", reply.raw_text)
            provider.text_chat.assert_awaited_once()
            self.assertFalse(host.reserve_vision_provider_budget(key))
            self.assertIn("user", host._vision_last("riven"))
            self.assertEqual(host._vision_budget.counts[("sender", "user")], 1)
            self.assertEqual(host._vision_budget.counts[("scope", "room")], 1)

    async def test_sdk_views_charge_only_dispatched_calls(self):
        from core import riven_ocr_reader as reader

        event = SimpleNamespace(unified_msg_origin="room", sender="user")
        for limit in (0, 1, 2, 3):
            with self.subTest(limit=limit):
                host = Host(
                    {
                        "vision_routes_isolated": True,
                        "vision_provider_id_riven": "riven",
                        "riven_single_ocr": True,
                    }
                )
                provider = host.providers["riven"]
                provider.client = MagicMock()
                provider.get_model = lambda: "model"
                create = AsyncMock(return_value=MagicMock())
                provider.client.with_options.return_value.chat.completions.create = create
                with (
                    patch.dict(vision._VISION_LIMITS, provider=limit),
                    patch.object(reader, "_prepare_original", return_value="original"),
                    patch.object(reader, "_enhance", return_value=("enhanced", (50, 50))),
                ):
                    reply = await host._h_riven_analysis(SimpleNamespace(content=[]), event, "pc")
                    self.assertEqual(create.await_count, limit)
                    self.assertEqual(bool(host._vision_last("riven")), bool(limit))
                    self.assertEqual("次数已达上限" in reply.raw_text, limit < 3)
                    self.assertEqual(
                        list(host._vision_budget.counts.values()),
                        [limit] * 3 if limit else [],
                    )
                    self.assertFalse(
                        host.reserve_vision_provider_budget(
                            host.vision_provider_budget_key(provider)
                        )
                    )
                    for index, call in enumerate(create.await_args_list):
                        parts = call.kwargs["messages"][0]["content"]
                        self.assertEqual(
                            parts[0]["image_url"]["url"], "original" if index == 0 else "enhanced"
                        )
                        self.assertEqual(len(parts), 2 if index == 2 else 1)

    async def test_sdk_setup_failure_refunds_and_inflight_cancel_keeps_cooldown(self):
        from core import riven_ocr_reader as reader

        host = Host(
            {
                "vision_routes_isolated": True,
                "vision_provider_id_riven": "riven",
                "riven_single_ocr": True,
            }
        )
        provider = host.providers["riven"]
        provider.client = MagicMock()
        entered = asyncio.Event()

        async def blocked(**kwargs):
            entered.set()
            await asyncio.Future()

        create = AsyncMock(side_effect=blocked)
        provider.client.with_options.return_value.chat.completions.create = create
        args = (
            SimpleNamespace(content=[]),
            SimpleNamespace(unified_msg_origin="room", sender="user"),
            "pc",
        )
        with patch.object(reader, "_prepare_original", return_value="original"):
            provider.get_model = MagicMock(side_effect=ValueError)
            await host._h_riven_analysis(*args)
            self.assertFalse(host._vision_last("riven"))
            create.assert_not_awaited()
            provider.get_model = lambda: "model"
            task = asyncio.create_task(host._h_riven_analysis(*args))
            await asyncio.wait_for(entered.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            create.assert_awaited_once()
            self.assertIn("user", host._vision_last("riven"))

    async def test_sender_group_and_account_are_independent_sliding_windows(self):
        host = Host({"scan_cooldown": 0})
        provider = host.providers["scan"]
        now = [1.0]

        def group_event(user, group):
            return SimpleNamespace(
                unified_msg_origin=f"bot:GroupMessage:{user}_{group}",
                sender=user,
                get_platform_id=lambda: "bot",
                get_group_id=lambda: group,
                message_obj=SimpleNamespace(session_id=group),
            )

        async def scan(user, group):
            before = len(provider.calls)
            await host._h_scan(SimpleNamespace(content=[]), group_event(user, group), "pc")
            return len(provider.calls) - before

        async def extract(image):
            try:
                await vision._vision_chat(provider, prompt="scan")
            except ValueError:
                pass

        host._extract_loadout_validated = extract
        with (
            patch.dict(vision._VISION_LIMITS, sender=1, scope=2, provider=3),
            patch.object(vision, "time", SimpleNamespace(monotonic=lambda: now[0])),
        ):
            self.assertEqual(await scan("first", "a"), 1)
            self.assertEqual(await scan("first", "b"), 0)
            now[0] += 5
            self.assertEqual(await scan("second", "a"), 1)
            self.assertEqual(await scan("third", "a"), 0)
            self.assertEqual(await scan("third", "b"), 1)
            self.assertEqual(await scan("fourth", "c"), 0)
            key = host.vision_provider_budget_key(provider)
            self.assertFalse(host.reserve_vision_provider_budget(key))
            now[0] = 61
            self.assertTrue(host.reserve_vision_provider_budget(key))
            self.assertEqual(await scan("first", "a"), 0)
            now[0] = 66
            self.assertEqual(await scan("first", "a"), 1)
            self.assertEqual(host._ocr_last, {})

    async def test_panel_reservations_share_one_atomic_limit_across_threads(self):
        host = Host({})
        with patch.dict(vision._VISION_LIMITS, provider=5):
            admitted = await asyncio.gather(
                *(
                    asyncio.to_thread(host.reserve_vision_provider_budget, "shared")
                    for _ in range(24)
                )
            )
        self.assertEqual(sum(admitted), 5)

    def test_budget_capacity_and_unidentified_providers(self):
        host = Host({})
        key = host.vision_provider_budget_key(object())
        self.assertEqual(key, host.vision_provider_budget_key(SimpleNamespace()))
        now = [1.0]
        with (
            patch.object(vision, "_VISION_MAX_DISPATCHES", 1),
            patch.dict(vision._VISION_LIMITS, provider=1),
            patch.object(vision, "time", SimpleNamespace(monotonic=lambda: now[0])),
        ):
            self.assertTrue(host.reserve_vision_provider_budget(key))
            self.assertFalse(host.reserve_vision_provider_budget("other"))
            self.assertFalse(host.reserve_vision_provider_budget(key))
            now[0] += vision._VISION_WINDOW_S
            self.assertTrue(host.reserve_vision_provider_budget("other"))
            self.assertEqual(len(host._vision_budget.counts), 1)

    async def test_real_riven_handler_unique_slots_respect_cap_and_independent_release(self):
        for isolated in (False, True):
            host = Host(
                {"vision_routes_isolated": isolated, "scan_cooldown": 0, "scan_max_concurrent": 2}
            )
            entered = []

            async def blocked(image):
                entered.append(image)
                await asyncio.Future()

            host._extract_riven_from_image = blocked
            event = SimpleNamespace(unified_msg_origin="same-room", sender="same-user")
            parsed = SimpleNamespace(content=[])
            tasks = [
                asyncio.create_task(host._h_riven_analysis(parsed, event, "pc")) for _ in range(4)
            ]
            try:
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                self.assertEqual(len(entered), 2)
                self.assertEqual(len(host._ocr_busy), 2)
                self.assertTrue(all("并发上限" in t.result().raw_text for t in tasks[2:]))
                tasks[0].cancel()
                await asyncio.gather(tasks[0], return_exceptions=True)
                self.assertEqual(len(host._ocr_busy), 1)
                tasks.append(asyncio.create_task(host._h_riven_analysis(parsed, event, "pc")))
                await asyncio.sleep(0)
                self.assertEqual(len(entered), 3)
                self.assertEqual(len(host._ocr_busy), 2)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            self.assertFalse(host._ocr_busy)

    async def test_scan_session_serial_and_machine_budget_remain_shared(self):
        host = Host({"vision_routes_isolated": True, "scan_cooldown": 0, "scan_max_concurrent": 2})
        parsed = SimpleNamespace(content=[])
        event = SimpleNamespace(unified_msg_origin="room", sender="user")

        async def blocked(image):
            await asyncio.Future()

        host._extract_loadout_validated = blocked
        host._extract_riven_from_image = blocked
        tasks = [asyncio.create_task(host._h_scan(parsed, event, "pc"))]
        try:
            await asyncio.sleep(0)
            reply = await host._h_scan(parsed, event, "pc")
            self.assertIn("上一张配卡", reply.raw_text)
            tasks.append(asyncio.create_task(host._h_riven_analysis(parsed, event, "pc")))
            await asyncio.sleep(0)
            reply = await host._h_riven_analysis(parsed, event, "pc")
            self.assertIn("机器共享资源预算", reply.raw_text)
            self.assertEqual(len(host._ocr_busy), 2)
            waiting = SimpleNamespace(unified_msg_origin="other-room", sender="other-user")
            tasks.append(asyncio.create_task(host._h_scan(parsed, waiting, "pc")))
            await asyncio.sleep(0)
            self.assertTrue(host._scan_requests().is_waiting("other-room"))
            tasks[1].cancel()
            await asyncio.gather(tasks[1], return_exceptions=True)
            self.assertIn("other-room", host._ocr_busy)
            self.assertEqual(len(host._ocr_busy), 2)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.assertFalse(host._ocr_busy)

    async def test_scan_queue_bounds_fifo_and_cancel_with_empty_origin(self):
        for isolated in (False, True):
            host = Host(
                {"vision_routes_isolated": isolated, "scan_cooldown": 0, "scan_max_concurrent": 0}
            )
            parsed = SimpleNamespace(content=[])
            entered, replies = [], [[] for _ in range(7)]
            started = [asyncio.Event() for _ in replies]
            notified = [asyncio.Event() for _ in replies]
            releases = [asyncio.Event() for _ in replies]

            def make_event(index):
                async def send(text):
                    replies[index].append(text)
                    notified[index].set()

                return SimpleNamespace(
                    unified_msg_origin="",
                    sender="same-user",
                    index=index,
                    send=send,
                    plain_result=lambda text: text,
                )

            async def blocked(index):
                entered.append(index)
                started[index].set()
                await releases[index].wait()

            host._image_data_urls = AsyncMock(side_effect=lambda event: [event.index])
            host._extract_loadout_validated = blocked
            tasks = [
                asyncio.create_task(host._h_scan(parsed, make_event(index), "pc"))
                for index in range(7)
            ]
            try:
                for event in notified[3:6]:
                    await asyncio.wait_for(event.wait(), 2)
                self.assertEqual(entered, [0, 1, 2])
                self.assertEqual(len(host._ocr_busy), 3)
                self.assertEqual(host._image_data_urls.await_count, 3)
                for index in range(3, 6):
                    self.assertIn(f"第 {index - 2} 位", replies[index][0])
                self.assertIn("排队已满", (await asyncio.wait_for(tasks[6], 2)).raw_text)
                tasks[4].cancel()
                await asyncio.gather(tasks[4], return_exceptions=True)
                releases[0].set()
                await asyncio.wait_for(started[3].wait(), 2)
                self.assertEqual(entered, [0, 1, 2, 3])
                tasks[1].cancel()
                await asyncio.wait_for(started[5].wait(), 2)
                self.assertEqual(entered, [0, 1, 2, 3, 5])
                self.assertEqual(len(host._ocr_busy), 3)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            self.assertFalse(host._ocr_busy)


if __name__ == "__main__":
    unittest.main(verbosity=2)
