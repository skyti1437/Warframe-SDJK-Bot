"""裂隙卡真实指令、原子存储和单文件 Bridge 交互契约。"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import de_worldstate, fissure_view as fv  # noqa: E402
from core.commands.base import Reply  # noqa: E402
from core.commands.daily import DailyCommands  # noqa: E402
from core.commands.dun import DunCommands  # noqa: E402
from core.parser import parse  # noqa: E402
from core.render import text_card  # noqa: E402
from core.store import GroupStore, Subscription, SubscriptionStore  # noqa: E402


class Plugin(DailyCommands, DunCommands):
    pass


class Event:
    platform_meta = NS(support_ui_interaction=True)

    def __init__(self, owner="player-alpha", session="chat-alpha", instance="webchat"):
        self.owner, self.session, self.instance = owner, session, instance
        self.unified_msg_origin = f"{instance}:FriendMessage:webchat!{owner}!{session}"
        self.action = None

    def get_session_id(self):
        return f"webchat!{self.owner}!{self.session}"

    def get_sender_id(self):
        return self.owner

    def get_platform_id(self):
        return self.instance

    def get_ui_interaction(self):
        return self.action

    def view_result(self, **kwargs):
        return kwargs


def fissure(index, tier, end, **updates):
    return dict(
        dict(
            id=f"fid-{index}",
            tier=tier,
            missionType="捕获",
            missionKey="capture",
            node=f"节点 {index}",
            expiry=de_worldstate._iso(end),
            private_field="上游原始字段",
        ),
        **updates,
    )


class ViewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.plugin = Plugin()
        self.plugin.page_size = 12
        self.plugin.cfg = {}
        self.plugin.groups = GroupStore(root / "groups.json")
        self.plugin.subs = SubscriptionStore(root / "subs.json")
        self.event = Event()
        await self.plugin.groups.set_switch(self.event.unified_msg_origin, "push", True)
        self.now = 2_000_000_000_000
        clock = NS(time=lambda: self.now / 1000)
        from core import fissure_snapshot

        snapshots = patch.object(fissure_snapshot, "time", clock)
        snapshots.start()
        self.addCleanup(snapshots.stop)
        patcher = patch.object(fv, "time", clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        formatter_clock = patch.object(
            fv.formatters.display_time,
            "utc_now",
            lambda: datetime.fromtimestamp(clock.time(), timezone.utc),
        )
        formatter_clock.start()
        self.addCleanup(formatter_clock.stop)
        self.batch = [
            fissure(i, tier, self.now + 90000, isHard=i == 5, isStorm=i == 6)
            for i, tier in enumerate(("Lith", "Meso", "Neo", "Axi", "Requiem", "Omnia"), 1)
        ]
        self.batch += [
            fissure(7, "Lith", self.now - 1000),
            fissure(8, "Lith", self.now + 90000, activation=de_worldstate._iso(self.now + 60000)),
        ]
        self.plugin.client = NS(fissures=AsyncMock(return_value=self.batch))
        self.watch = fv.FissureWatch(self.plugin)
        self.addCleanup(self.watch.close)

    async def query(self, command="裂隙", event=None):
        parsed = parse(command)
        return await self.plugin._h_fissures(parsed, event or self.event, parsed.platform or "pc")

    async def open(self, command="裂隙"):
        reply = await self.query(command)
        return self.watch.open(self.event, replace(reply, footer=reply.footer))["data"]

    def click(
        self, data, kind, args=None, *, event=None, view_id="view-alpha", revision=None, iid=None
    ):
        event = event or self.event
        revision = data["revision"] if revision is None else revision
        event.action = NS(
            source="view",
            action_id=kind,
            interaction_id=iid or f"click-{revision}",
            view=NS(id=view_id, name=fv.NAME, version=1, revision=revision, data=data),
            data=args,
        )
        return self.watch.handle(event)

    async def test_one_fetch_same_text_semantics_and_bounded_fields(self):
        reply = await self.query("钢铁裂隙 T5 捕获 -ps")
        self.plugin.client.fissures.assert_awaited_once_with("ps")
        self.assertIsInstance(reply, Reply)
        result = self.watch.open(self.event, replace(reply, footer="来源"))
        self.assertEqual(result["name"], "fissure-watch")
        self.assertEqual(
            result["text"], text_card(reply.title, reply.lines, "来源", semantic=reply.card_page())
        )
        data = result["data"]
        self.assertEqual(data["fetched_at"], self.now)
        self.assertEqual(data["platform"], "ps")
        self.assertEqual(self.ids(data), ["fid-5"])
        self.assertEqual([r["node"] for r in reply.card_page().records], ["节点 5"])
        self.assertEqual(len(data["rows"]), 6)
        encoded = json.dumps(data, ensure_ascii=False)
        for private in ("private_field", self.event.owner, self.event.unified_msg_origin):
            self.assertNotIn(private, encoded)
        self.plugin.client.fissures.assert_awaited_once()

    @staticmethod
    def ids(data):
        return [data["rows"][i]["id"] for i in data["visible"]]

    async def test_filters_compare_with_actual_cards_without_refetch(self):
        self.plugin.locales = NS(request=AsyncMock(return_value=fv.i18n.registry()))
        data = await self.open()
        for query in (
            "T1",
            "T2",
            "T3",
            "T4",
            "T5",
            "T6",
            "普通",
            "钢铁",
            "九重天",
            "普通 捕获,钢铁 T5",
            "节点 5",
        ):
            with self.subTest(query=query):
                calls = self.plugin.client.fissures.await_count
                result = await self.click(data, fv.FILTER, {"query": query, "window": "22到8"})
                self.assertEqual(result.keys(), {"data"})
                data = result["data"]
                self.assertEqual(self.plugin.client.fissures.await_count, calls)
                text = await self.query("裂隙 " + query, NS())
                expected = [r["node"] for r in text.card_page().records]
                self.assertEqual([data["rows"][i]["node"] for i in data["visible"]], expected)
        self.plugin.locales.request.assert_awaited()

    async def test_eris_identity(self):
        self.batch[0].update(
            node="Akkad (Eris)", nodeKey=de_worldstate.node_display_keys()["akkad (eris)"]
        )
        data = await self.open()
        for name in ("死之阋神星", "Eris Mortem", "阋神星"):
            data = (await self.click(data, fv.FILTER, {"query": name, "window": ""}))["data"]
            self.assertEqual(len(data["visible"]), 1)
        await self.click(data, fv.CONFIRM)
        (row,) = self.plugin.subs.all()
        self.assertEqual(row.rule, "阋神星")

    async def test_preview_command_matches_manual_subscription(self):
        data = await self.open("裂隙 -xb")
        data = (
            await self.click(
                data, fv.FILTER, {"query": "钢铁 T5 捕获,九重天", "window": "周5 22到8"}
            )
        )["data"]
        self.assertFalse(self.plugin.subs.all())
        self.assertEqual(data["command"], "蹲 裂隙 钢铁 T5 捕获,九重天 周5 22到8 -xb")
        created = (await self.click(data, fv.CONFIRM))["data"]["confirmed"]
        (row,) = self.plugin.subs.all()
        self.assertEqual(
            (created["sid"], row.umo, row.created_by, row.platform),
            (row.sid, self.event.unified_msg_origin, self.event.owner, "xb"),
        )
        self.assertEqual(row.windows, {"start": 22, "end": 8, "days": [5], "at_hour": None})
        self.assertTrue(row.once)
        parsed = parse(data["command"])
        await self.plugin._h_dun(parsed, self.event, parsed.platform)
        (updated,) = self.plugin.subs.all()
        self.assertEqual(updated.to_dict(), row.to_dict())

    async def test_early_expiry_and_later_history_refresh(self):
        self.batch[0]["expiry"] = de_worldstate._iso(self.now + 5000)
        data = await self.open("裂隙 T1")
        self.now += 5000
        self.plugin.client.fissures.return_value = [fissure(10, "Lith", self.now + 120000)]
        result = (await self.click(data, fv.CONFIRM))["data"]
        self.assertFalse(self.plugin.subs.all())
        self.assertIn("再次确认", result["notice"])
        self.assertEqual(self.ids(result), ["fid-10"])
        self.assertEqual(self.plugin.client.fissures.await_count, 2)
        result = (await self.click(result, fv.CONFIRM))["data"]
        self.assertTrue(result["confirmed"])
        self.assertEqual(self.plugin.client.fissures.await_count, 2)
        self.watch.close()
        self.watch = fv.FissureWatch(self.plugin)
        self.now += 126000
        self.plugin.client.fissures.return_value = []
        result = (await self.click(result, fv.REFRESH))["data"]
        self.assertEqual(result["visible"], [])
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["fetched_at"], self.now)
        self.assertEqual(self.plugin.client.fissures.await_count, 3)

    async def test_distinct_refresh_deadline(self):
        data = await self.open()
        self.now = data["refresh_at"]
        data = (await self.click(data, fv.FILTER, {"query": "T2", "window": ""}))["data"]
        self.assertEqual(data["fetched_at"], self.now)
        data = (await self.click(data, fv.REFRESH))["data"]
        self.assertEqual(self.ids(data), ["fid-2"])
        self.assertEqual(self.plugin.client.fissures.await_count, 3)

    async def test_settings_pending_preserves_snapshot_but_never_authorizes_actions(self):
        reply = await self.query()
        ready = self.watch.open(self.event, reply)["data"]
        with patch.object(self.plugin, "groups", None):
            pending = self.watch.open(self.event, reply)
            data = pending["data"]
            self.assertEqual(data["rows"], ready["rows"])
            self.assertTrue(pending["text"])
            self.assertIs(data["can_subscribe"], False)
            self.assertIn("尚未就绪", data["push_blocked"])
            with fv.i18n.use_lang("en"):
                note = self.watch.open(self.event, reply)["data"]["push_blocked"]
                self.assertIn("Chat settings", note)
            for snapshot in (data, ready):
                for action in (fv.REFRESH, fv.CONFIRM):
                    with self.assertRaisesRegex(fv.FissureViewError, "尚未就绪"):
                        await self.click(snapshot, action)
            self.assertFalse(self.plugin.subs.all())
            self.plugin.client.fissures.assert_awaited_once()
        refreshed = (await self.click(data, fv.REFRESH))["data"]
        self.assertIs(refreshed["can_subscribe"], True)
        self.assertFalse(refreshed["push_blocked"])
        self.assertTrue((await self.click(refreshed, fv.CONFIRM))["data"]["confirmed"])
        self.assertEqual(len(self.plugin.subs.all()), 1)

    async def test_display_and_authorization_use_current_push_policy(self):
        origin = self.event.unified_msg_origin
        data = await self.open()
        self.assertIs(data["can_subscribe"], True)
        self.assertFalse(data["push_blocked"])
        await self.plugin.groups.set_switch(origin, "push", False)
        data = (await self.click(data, fv.REFRESH, iid="switch-off"))["data"]
        self.assertIs(data["can_subscribe"], False)
        self.assertIn("未开启", data["push_blocked"])
        forged = dict(data, can_subscribe=True, push_blocked="")
        with self.assertRaises(fv.FissureViewError):
            await self.click(forged, fv.CONFIRM)
        self.assertFalse(self.plugin.subs.all())
        await self.plugin.groups.set_switch(origin, "push", True)
        self.plugin.cfg["disabled_commands"] = ["dun"]
        data = (await self.click(data, fv.REFRESH, iid="command-off"))["data"]
        self.assertIs(data["can_subscribe"], False)
        self.assertIn("指令", data["push_blocked"])
        self.plugin.cfg["disabled_commands"] = []
        data = (await self.click(data, fv.REFRESH, iid="allowed"))["data"]
        self.assertIs(data["can_subscribe"], True)
        self.assertFalse(data["push_blocked"])
        self.assertTrue((await self.click(data, fv.CONFIRM))["data"]["confirmed"])

    async def test_refresh_rechecks_policy_before_returning_new_data(self):
        data = await self.open()
        self.now = data["refresh_at"]

        async def fetch(platform):
            self.plugin.cfg["disabled_commands"] = ["dun"]
            return self.batch

        self.plugin.client.fissures.side_effect = fetch
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM)
        self.assertFalse(self.plugin.subs.all())
        self.assertEqual(data["revision"], 1)
        self.plugin.cfg["disabled_commands"] = []
        self.plugin.client.fissures.side_effect = None
        updated = (await self.click(data, fv.REFRESH, iid="refresh-again"))["data"]
        self.assertEqual(updated["revision"], 2)

    async def test_double_click_lost_receipt_consumption_and_cancellation(self):
        data = await self.open()
        self.event.view_result = Mock(side_effect=RuntimeError("回执丢失"))
        with self.assertRaisesRegex(RuntimeError, "回执丢失"):
            await self.click(data, fv.CONFIRM, iid="same")
        del self.event.view_result
        (row,) = self.plugin.subs.all()
        await self.plugin.subs.consume_batch([row], "first-hit", time.time())
        self.assertFalse(self.plugin.subs.all())
        first, second = await asyncio.gather(
            self.click(data, fv.CONFIRM, iid="same"), self.click(data, fv.CONFIRM, iid="same")
        )
        self.assertEqual(first["data"]["confirmed"]["sid"], row.sid)
        self.assertEqual(first, second)
        self.assertFalse(self.plugin.subs.all())
        current = (await self.click(first["data"], fv.CONFIRM))["data"]
        self.assertEqual(current["confirmed"]["sid"], row.sid)
        self.assertFalse(self.plugin.subs.all())
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM, iid="different")

    async def test_concurrent_confirm_then_cancel_and_replay(self):
        # 两笔并发到达的同一确认只执行一次存储事务。
        data = await self.open()
        with patch.object(
            self.plugin.subs, "upsert_chat", wraps=self.plugin.subs.upsert_chat
        ) as store:
            a, b = await asyncio.gather(self.click(data, fv.CONFIRM), self.click(data, fv.CONFIRM))
            (row,) = self.plugin.subs.all()
            self.assertEqual(a["data"]["confirmed"]["sid"], row.sid)
            self.assertEqual(a, b)
            await self.plugin.subs.remove(lambda s: s.sid == row.sid)
            self.assertEqual(await self.click(data, fv.CONFIRM), a)
            self.assertFalse(self.plugin.subs.all())
            store.assert_awaited_once()

    async def test_replay_preserves_later_hit_count_deadline_and_notifications(self):
        data = await self.open("裂隙 T1")
        first = await self.click(data, fv.CONFIRM)
        await self.plugin._h_dun(parse("蹲 裂隙 T1 3次 2小时"), self.event, "pc")
        (row,) = self.plugin.subs.all()
        await self.plugin.subs.consume_batch([row], "delivered", time.time())
        (before,) = self.plugin.subs.all()
        self.assertEqual(before.hits_left, 2)
        self.assertEqual(await self.click(data, fv.CONFIRM), first)
        (after,) = self.plugin.subs.all()
        self.assertEqual(after.to_dict(), before.to_dict())

    async def test_cancellation_during_write_retains_the_receipt(self):
        data = await self.open()
        started, release = asyncio.Event(), asyncio.Event()
        upsert = self.plugin.subs.upsert_chat

        async def pause_after_write(*args, **kwargs):
            result = await upsert(*args, **kwargs)
            started.set()
            await release.wait()
            return result

        with patch.object(self.plugin.subs, "upsert_chat", side_effect=pause_after_write) as store:
            task = asyncio.create_task(self.click(data, fv.CONFIRM))
            try:
                await asyncio.wait_for(started.wait(), 5)
                task.cancel()
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
            (row,) = self.plugin.subs.all()
            await self.plugin.subs.remove(lambda s: s.sid == row.sid)
            receipt = await self.click(data, fv.CONFIRM)
            self.assertEqual(receipt["data"]["confirmed"]["sid"], row.sid)
            self.assertFalse(self.plugin.subs.all())
            store.assert_awaited_once()

    async def test_reject_changed_bindings_source_action_and_revision(self):
        data = await self.open()
        for actor in [Event(owner="other"), Event(session="other"), Event(instance="other")]:
            with self.assertRaises(fv.FissureViewError):
                await self.click(data, fv.CONFIRM, event=actor)
        for field in ("get_platform_id", "get_session_id", "get_sender_id"):
            actor = Event()
            setattr(actor, field, lambda: "different")
            with self.subTest(field=field), self.assertRaises(fv.FissureViewError):
                await self.click(data, fv.CONFIRM, event=actor)
        actor = Event()
        actor.unified_msg_origin = "other:GroupMessage:copy-target"
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM, event=actor)
        actor = Event()
        actor.get_extra = lambda key, default: (
            "different-history" if key == "view_session_id" else default
        )
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM, event=actor)
        for key in ("source", "name", "version"):
            call = self.click(data, fv.CONFIRM)
            if key == "source":
                self.event.action.source = "button"
            else:
                setattr(self.event.action.view, key, "other")
            with self.assertRaises(fv.FissureViewError):
                await call
        fresh = (await self.click(data, fv.FILTER, {"query": "T2", "window": ""}))["data"]
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM)
        with self.assertRaises(fv.FissureViewError):
            await self.click(fresh, fv.CONFIRM, view_id="other")
        with self.assertRaises(fv.FissureViewError):
            await self.click(fresh, fv.CONFIRM, revision=1)
        with self.assertRaises(fv.FissureViewError):
            await self.click(fresh, "other:confirm")
        self.assertFalse(self.plugin.subs.all())

    async def test_history_with_unavailable_language_rejects_action(self):
        data = await self.open()
        with self.assertRaisesRegex(fv.FissureViewError, "语言包已变更"):
            await self.click({**data, "lang": "missing-locale"}, fv.CONFIRM)
        self.assertFalse(self.plugin.subs.all())

    async def test_live_policy_checks(self):
        data = await self.open()
        origin = self.event.unified_msg_origin
        for key in ("fissures", "dun"):
            self.plugin.cfg["disabled_commands"] = [key]
            with self.assertRaises(fv.FissureViewError):
                await self.click(data, fv.CONFIRM)
            self.plugin.cfg["disabled_commands"] = []
            await self.plugin.groups.edit_option(origin, "disabled", lambda old: [key])
            with self.assertRaises(fv.FissureViewError):
                await self.click(data, fv.CONFIRM)
            await self.plugin.groups.edit_option(origin, "disabled", lambda old: [])
        await self.plugin.groups.set_switch(origin, "push", False)
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM)
        self.assertFalse(self.plugin.subs.all())
        await self.plugin.groups.set_switch(origin, "push", True)
        self.assertTrue((await self.click(data, fv.CONFIRM))["data"]["confirmed"])

    async def test_reject_foreign_fields_and_inequivalent_commands(self):
        data = await self.open()
        for args in ({"umo": "qq-group"}, {"query": "x"}, {"sid": "x"}, {"revision": 2}, []):
            with self.assertRaises(fv.FissureViewError):
                await self.click(data, fv.CONFIRM, args)
        for q, w in (("T7", ""), ("取消", ""), ("永久", ""), ("生存 -ps", ""), ("T5", "48到8")):
            data = (await self.click(data, fv.FILTER, {"query": q, "window": w}))["data"]
            self.assertFalse(data["command"])
            data = (await self.click(data, fv.CONFIRM))["data"]
            self.assertTrue(data["notice"])
        self.assertFalse(self.plugin.subs.all())

    async def test_notification_zone_requires_new_preview(self):
        self.plugin.cfg["display_timezone"] = "UTC+08:00"
        data = await self.open()
        data = (await self.click(data, fv.FILTER, {"query": "T1", "window": "22到8"}))["data"]
        self.assertEqual(data["zone"], "UTC+08:00")
        self.plugin.cfg["display_timezone"] = "UTC+02:00"
        data = (await self.click(data, fv.CONFIRM))["data"]
        self.assertEqual(data["zone"], "UTC+02:00")
        self.assertIn("时区", data["notice"])
        self.assertFalse(self.plugin.subs.all())
        self.assertTrue((await self.click(data, fv.CONFIRM))["data"]["confirmed"])

    async def test_shared_scope_and_actual_delivery_origin(self):
        event = self.event
        event.instance = "chat-adapter"
        event.session = "squad"
        event.unified_msg_origin = f"{event.instance}:GroupMessage:{event.owner}_squad"
        event.get_session_id = lambda: f"{event.owner}_squad"
        event.get_group_id = lambda: "squad"
        event.message_obj = NS(session_id="squad")
        scope = f"{event.instance}:GroupMessage:squad"
        await self.plugin.groups.set_switch(scope, "push", True)
        data = await self.open()
        event.get_group_id = lambda: "different-group"
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM)
        event.get_group_id = lambda: "squad"
        await self.click(data, fv.CONFIRM)
        (row,) = self.plugin.subs.all()
        self.assertEqual(row.scope, scope)
        self.assertEqual(row.umo, event.unified_msg_origin)

    async def test_history_requires_a_read_before_a_new_confirmation(self):
        data = await self.open()
        self.watch.close()
        self.watch = fv.FissureWatch(self.plugin)
        with self.assertRaises(fv.FissureViewError):
            await self.click(data, fv.CONFIRM)
        self.assertFalse(self.plugin.subs.all())
        data = (await self.click(data, fv.REFRESH))["data"]
        self.assertTrue((await self.click(data, fv.CONFIRM))["data"]["confirmed"])

    async def test_owner_and_group_quota_boundaries(self):
        scope = "group-adapter:GroupMessage:squad"
        self.event.unified_msg_origin = scope
        self.event.instance = "group-adapter"
        self.event.get_group_id = lambda: "squad"
        await self.plugin.groups.set_switch(scope, "push", True)
        for i in range(59):
            owner = self.event.owner if i < 4 else f"other-{i // 5}"
            await self.plugin.subs.add(
                Subscription(scope, "pc", "裂隙", rule=f"节点{i}", created_by=owner)
            )
        data = await self.open("裂隙 T1")
        data = (await self.click(data, fv.CONFIRM))["data"]
        self.assertTrue(data["confirmed"])
        self.assertEqual(len(self.plugin.subs.all()), 60)
        for owner, limit in [(self.event.owner, 5), ("new-member", 60)]:
            self.event.owner = owner
            data = await self.open("裂隙 T2")
            data = (await self.click(data, fv.CONFIRM))["data"]
            self.assertIn(str(limit), data["notice"])
            self.assertIsNone(data["confirmed"])
            self.assertEqual(len(self.plugin.subs.all()), 60)

    async def test_legacy_non_chatui_and_explicit_output_fallback(self):
        old = NS()
        other = Event()
        other.platform_meta = NS(support_ui_interaction=False)
        expected = await self.query("裂隙", old)
        for event, cmd in [
            (old, "裂隙"),
            (other, "裂隙"),
            (self.event, "裂隙 -w"),
            (self.event, "裂隙 -t"),
        ]:
            reply = await self.query(cmd, event)
            self.assertIs(type(reply), Reply)
            self.assertEqual(
                (reply.title, reply.lines, reply.footer),
                (expected.title, expected.lines, expected.footer),
            )
            self.assertIsNone(self.watch.open(event, reply))
        self.plugin.client.fissures.return_value = [self.batch[0]] * (fv.MAX_ROWS + 1)
        self.assertIs(type(await self.query()), Reply)

    async def test_text_fallback_through_host_dispatch(self):
        from test_dun import plugin as host

        bot = host.WarframeSDJK.__new__(host.WarframeSDJK)
        bot.cfg, bot.render_mode, bot.page_size = {}, "text", 12
        bot.client, bot.groups = self.plugin.client, self.plugin.groups
        parsed = parse("裂隙 T1")
        old = NS(plain_result=str, stop_event=Mock())
        non_chatui = NS(
            plain_result=str,
            stop_event=Mock(),
            platform_meta=NS(support_ui_interaction=False),
            view_result=Mock(side_effect=AssertionError("普通平台不应创建视图")),
        )
        expected = await self.query("裂隙 T1", old)
        fallback = text_card(
            expected.title, expected.lines, expected.footer, semantic=expected.card_page()
        )
        for event in (old, non_chatui):
            results = [r async for r in bot._dispatch(bot._h_fissures, parsed, event, "pc")]
            self.assertEqual(results, [fallback])
            event.stop_event.assert_called_once()


class BridgeTests(unittest.TestCase):
    def test_page_runs_with_v430_bridge(self):
        html = (ROOT / "views/fissure-watch/index.html").read_text()
        (script,) = re.findall(r'<script type="module">(.+?)</script>', html, re.S)
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertIn("--astrbot-color-primary", html)
        # 只有消息视图 SDK，时钟按步骤推进。evaluate 执行实际 HTML 的模块体。
        harness = r"""
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const {script, ids, actions, labels} = JSON.parse(fs.readFileSync(0, "utf8"));
const [filter, refresh, confirm] = actions;
class Element extends EventTarget {
  constructor() { super(); this.value = ""; this.children = []; this.style = {setProperty(k,v){this[k]=v;}}; this.dataset = {}; }
  setAttribute(k,v) { this[k]=v; }
  toggleAttribute(k,visible) { if(visible)this[k]=""; else delete this[k]; }
  parentElement = {};
  scrollIntoView() {}
  append(...nodes) { this.children.push(...nodes); }
  get cells() {return this.children;}
  get childElementCount() {return this.children.length;}
  replaceChildren(fragment) { this.children = fragment.children; }
  get lastElementChild() { return this.children.at(-1); }
  focus() {}
  select() { this.selected = true; }
  fire(name) { this.dispatchEvent(new Event(name)); }
}
async function main() {
  let now = 2000000000000, snapshotListener, contextListener, released = 0, copied = "";
  let revision = 1, calls = [], timers = new Map(), seq = 0, resolveAction;
  const elements = Object.fromEntries(ids.map(id => [id,new Element()]));
  const get = id => elements[id];
  for (const [id, value] of labels) get(id).dataset.t = value;
  if (get("sort")) get("sort").value="tier";
  class IntersectionObserver {
    constructor(cb) {this.cb=cb;}
    observe() {this.cb([{intersectionRatio:1}]);}
    disconnect(){}
  }
  const document = {addEventListener(){}, querySelector:()=>new Element(), querySelectorAll:()=>[], body:new Element(), getElementById:get, createElement:()=>new Element(),
    createDocumentFragment:()=>new Element(), documentElement:new Element()};
  const win = new Element(); win.IntersectionObserver=IntersectionObserver;
  const rows = [{tierLabel:"古纪", mission:"捕获", node:"节点甲", expiry:now+2000},
                {tierLabel:"安魂", mission:"生存", node:"节点乙", isHard:true, expiry:now+95000}];
  let state = {query:"",window:"",command:"蹲 裂隙 -pc",rows,visible:[0,1],fetched_at:now,
    refresh_at:now+45000,can_subscribe:true,confirmed:null,zone:"UTC",notice:""};
  const snap = () => ({id:"host-view",revision,data:{...state,revision,token:"test-token"}});
  const context = () => ({target:"chat_message",isDark:false,view:snap()});
  const publish = patch => {
    state = {...state,...patch}; revision++;
    snapshotListener(snap());
  };
  const bridge = {
    ready: async () => context(),
    onContext(fn) { contextListener = fn; return () => { released++; contextListener=null; }; },
    view: {
      subscribe(fn) { snapshotListener=fn; fn(snap()); return () => { released++; snapshotListener=null; }; },
      async action(kind, args) {
        calls.push([kind,args]);
        if (kind === filter) publish({...args,visible:[1],command:"蹲 裂隙 "+args.query+" "+args.window+" -pc"});
        else if (kind === refresh) publish({fetched_at:now,refresh_at:now+45000});
        else if (kind === confirm) {
          await new Promise(resolve => {resolveAction=resolve;});
          publish({confirmed:{sid:"test-sid",command:state.command}});
        } else throw new Error("未知动作");
      }
    }
  };
  win.AstrBotPluginView=bridge;
  const setTimer = (fn,ms) => { const id=++seq; timers.set(id,{fn,ms}); return id; };
  const wake = ms => {
    for (const [id,t] of [...timers]) if (t.ms===ms) {
      if (ms !== 1000) timers.delete(id);
      t.fn();
    }
  };
  const navigator = {clipboard:{async writeText(text){copied=text;}}};
  vm.runInNewContext(script,{window:win,document,navigator,AbortController,IntersectionObserver,
    matchMedia:()=>({matches:true}), performance:{now:()=>now},
    Date:class extends Date {static now(){return now;}},
    setInterval:setTimer, clearInterval:id=>timers.delete(id), setTimeout:setTimer, clearTimeout:id=>timers.delete(id)});
  const flush = () => new Promise(resolve=>setImmediate(resolve));
  await flush();
  assert.equal(calls.length,0);
  assert.equal(get("rows").children.length,2);
  assert.equal(get("rows").children[0].lastElementChild.textContent,get("sort")?"00:02":"0:02");
  now+=2000; wake(1000);
  assert.equal(get("rows").children[0].hidden,true);
  assert.match(get("count").textContent,/1$/);
  contextListener({...context(),isDark:true});
  if (get("sort")) assert.equal(document.documentElement["data-dark"],"");
  else assert.equal(document.documentElement.style.colorScheme,"dark");
  get("shortcuts").children[4].fire("click");
  get("window").value="22到8"; get("window").fire("input");
  assert.equal(get("confirm").disabled,true);
  wake(320); await flush();
  assert.equal(calls[0][0],filter);
  assert.deepEqual({...calls[0][1]},{query:"T5",window:"22到8"});
  assert.equal(get("rows").children.length,1);
  assert.equal(get("command").value,"蹲 裂隙 T5 22到8 -pc");
  get("copy").fire("click"); await flush();
  assert.equal(copied,get("command").value);
  get("confirm").fire("click"); get("confirm").fire("click");
  assert.equal(calls.filter(([k]) => k===confirm).length,1);
  assert.equal(calls.at(-1)[1],undefined);
  resolveAction(); await flush();
  assert.equal(get("confirm").disabled,true);
  assert.match(get("status").textContent,/test-sid/);
  get("refresh").fire("click"); await flush();
  assert.equal(calls.at(-1)[0],refresh);
  if (get("auto")) {assert.equal(get("auto").disabled,false); get("auto").checked=true;}
  now+=45000; wake(1000); await flush();
  assert.equal(calls.filter(([k]) => k===refresh).length,2);
  snapshotListener({id:"other",revision:900,data:{}});
  snapshotListener({id:"host-view",revision:1,data:{}});
  assert.match(get("command").value,/T5/);
  get("query").value="普通"; get("query").fire("input");
  win.fire("pagehide");
  assert.equal(released,2);
  assert.equal(timers.size,0);
  const before = calls.length;
  win.fire("pagehide"); get("refresh").fire("click"); wake(320);
  assert.equal(calls.length,before);
}
main().catch(error => {console.error(error);process.exitCode=1;});
"""
        result = subprocess.run(
            ["node", "-e", harness],
            input=json.dumps(
                {
                    "script": script,
                    "ids": ids,
                    "actions": fv.VIEW_SPEC["actions"],
                    "labels": re.findall(r' id="([^"]+)"[^>]* data-t="([^"]+)"', html),
                }
            ),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
