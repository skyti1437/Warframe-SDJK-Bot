"""配卡工作台的指令、引擎回执、交互归属及静态页面回归。"""

import asyncio
import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import damage_calc as dc, damage_engine as de, loadout_compare as lc  # noqa: E402
from core.commands.scan import ScanCommands  # noqa: E402
from core.commands.wiki_misc import WikiMiscCommands  # noqa: E402
from core.parser import parse  # noqa: E402
from core.request_queue import RequestQueue  # noqa: E402


class Event:
    unified_msg_origin = "webchat:FriendMessage:sample"
    platform_meta = SimpleNamespace(support_ui_interaction=True)
    sender = "player"
    interaction = None

    def get_sender_id(self):
        return self.sender

    def get_ui_interaction(self):
        return self.interaction

    def view_result(self, *, data, name=None, title="", text=""):
        if name is None:
            assert self.get_ui_interaction() is not None and not text
            return {"data": data}
        assert name and text.strip()
        return {"data": data, "name": name, "title": title, "text": text}


class Host(WikiMiscCommands, ScanCommands):
    def _safe_sender(self, event):
        return event.get_sender_id()


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.host = Host()
        self.host.cfg = {
            "damage_engine_url": "https://engine.example.test",
            "disabled_commands": [],
        }
        self.host.damage_engine = de.EngineService(Path(folder.name))
        self.addAsyncCleanup(self.host.damage_engine.close)
        self.addAsyncCleanup(lc.close_compare, self.host)
        self.event = Event()
        self.host.context = SimpleNamespace(
            conversation_manager=SimpleNamespace(
                get_curr_conversation_id=AsyncMock(return_value="dialog")
            ),
            agent=SimpleNamespace(run_turn=AsyncMock()),
        )
        self.fingerprint = de.PORTABLE_FINGERPRINT
        weapon = dc.find_weapon_exact("Braton Prime")
        self.serration = dc.find_mod_exact("膛线")["_source_unique_name"]
        self.weapon = {
            "nameEn": weapon["name"],
            "nameZh": "布莱顿 Prime",
            "path": weapon["uniqueName"],
            "available": True,
            "buildAvailable": True,
            "fireModes": [{"index": 0, "available": True}],
        }
        self.catalog = {
            "schemaVersion": 3,
            "buildLabel": de.PORTABLE_DATA,
            "weapons": [self.weapon],
            "enemies": [
                {
                    "nameEn": dc.DEFAULT_ENEMY,
                    "path": dc.DEFAULT_ENEMY_PATH,
                    "complete": True,
                    "scalingSupported": True,
                }
            ],
            "manualMods": [
                {"nameEn": "Serration", "nameZh": "膛线", "maxRank": 10, "path": self.serration},
                {"nameEn": "Second", "nameZh": "替换卡", "maxRank": 3, "path": "/Mod/B"},
                {"nameEn": "Other", "maxRank": 5, "path": "/Mod/C", "compatibility": "/Other"},
            ],
        }
        self.sent = []
        self.mutate = None
        network = patch.object(de, "_portable_http", self.engine)
        network.start()
        self.addCleanup(network.stop)
        self.reply = await self.host._h_damage(parse("伤害 布莱顿p 膛线"), self.event, "pc")
        self.view = lc.compare_view_result(self.event, self.reply)
        self.data = self.view["data"]
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.data["initial"]["windowDps"], 100)
        self.edited = [{"slot": 0, "rank": 3, "path": "/Mod/B"}]
        self.sent.clear()

    async def engine(self, port, path, body, **kwargs):
        self.assertEqual(port, de.portable_endpoint(self.host.cfg))
        if path == "/api/health":
            return {
                "ok": True,
                "schemaVersion": 3,
                "engineFingerprint": self.fingerprint,
                "buildLabel": de.PORTABLE_DATA,
            }
        if path == "/api/catalog":
            return self.catalog
        self.assertEqual(path, "/api/simulate")
        self.sent.append(copy.deepcopy(body))
        dps = sum((10 if m["path"] == self.serration else 40) * m["rank"] for m in body["mods"])
        mods = [{**m, "nameEn": "Mod", "nameZh": "膛线", "drain": 7} for m in body["mods"]]
        target = body["enemyEnhancements"]
        receipt = {
            "buildLabel": de.PORTABLE_DATA,
            "damageModel": body["damageModel"],
            "headshotMix": {"chance": body["headshotChance"]},
            "enemyEnhancements": target,
            "selection": {
                "weapon": self.weapon,
                "enemy": {"path": body["enemy"]},
                "fireMode": body["fireMode"],
                "targetLevel": body["level"],
                "steelPath": body["steelPath"],
                "mods": mods,
                "scenario": body.get("scenario", {}),
                "enemyEnhancements": target,
                "armourStrip": 0,
                "elementalArmourStrip": 0,
            },
            "loadoutValidation": {
                "assignments": mods,
                "valid": True,
                "capacity": 7,
                "capacityLimit": 60,
            },
            "targetDamage": {
                "perShot": dps / 2,
                "armour": 10,
                "health": 1000,
                "overguard": 0,
                "shield": 0,
            },
            "benchmarkTimeline": {
                "windowSeconds": body["windowSeconds"],
                "windowDps": dps,
                "totalWindowDamage": dps * body["windowSeconds"],
                "shots": 5,
                "reloads": 0,
                "context": {
                    "level": body["level"],
                    "steelPath": body["steelPath"],
                    "enemyPath": body["enemy"],
                    "enhancements": target,
                },
            },
        }
        if self.mutate:
            self.mutate(receipt)
        return receipt

    async def action(self, name, *, state=None, **params):
        state = self.data if state is None else state
        args = {"revision": state["revision"], **params}
        view = SimpleNamespace(
            name="loadout-compare", id="instance", version=1, revision=state["revision"], data=state
        )
        self.event.interaction = SimpleNamespace(
            view=view, action_id=name, interaction_id="click", source="view", data=args
        )
        return (await lc.handle_compare_action(self.host, self.event))["data"]

    async def test_original_text_and_initial_context(self):
        old = await self.host._h_damage(parse("伤害 布莱顿p 膛线"), None, "pc")
        self.assertEqual(
            vars(old), {k: v for k, v in vars(self.reply).items() if k != "loadout_compare"}
        )
        self.assertIsNone(lc.compare_view_result(self.event, old))
        self.assertIn(old.lines[0], self.view["text"])
        self.assertIn(self.data["weapon"], old.lines[0])
        self.assertIn(self.data["mode"], old.lines[0])
        self.assertIn(self.data["enemy"], old.lines[1])
        self.assertEqual(self.data["b"], self.data["request"]["mods"])
        self.assertNotIn("/Mod/C", self.data["catalog"])
        self.assertEqual(self.view["name"], lc.VIEW_SPEC["name"])
        self.host.context.agent.run_turn.assert_not_awaited()

    async def test_dispatch_footer_replacement_preserves_attachment(self):
        final = replace(self.reply, footer="最终页脚", actions=[])
        result = lc.compare_view_result(self.event, final)
        self.assertEqual(result["data"], self.data)
        self.assertIn("最终页脚", result["text"])
        self.event.sender = "someone-else"
        self.assertIsNone(lc.compare_view_result(self.event, final))

    async def test_explicit_text_and_image_remain_on_original_route(self):
        for modifier in ("-w", "-t"):
            reply = await self.host._h_damage(
                parse("伤害 布莱顿p 膛线 " + modifier), self.event, "pc"
            )
            self.assertIsNone(lc.compare_view_result(self.event, reply))
            self.assertEqual(reply.lines, self.reply.lines)

    async def test_scan_uses_confirmed_physical_slot_and_marks_pending(self):
        weapon = dc.find_weapon_exact("Braton Prime")
        spec, _ = dc.parse_args([], route="scandamage")
        mod = dict(dc.find_mod_exact("膛线"), rank=3, scan_drain=7)
        spec.update(
            confirmed_replay_slots=[(5, mod)],
            scan_capacity=(7, 60),
            loadout_slots=[{"kind": "arcane", "id": "arcane", "state": "unknown"}],
            simulation_panel_uncertain=True,
        )
        self.host._last_scan = {
            (self.event.unified_msg_origin, self.event.sender): (time.time(), weapon, spec)
        }
        reply = await self.host._h_scan_damage(parse("识卡伤害"), self.event, "pc")
        data = lc.compare_view_result(self.event, reply)["data"]
        self.assertEqual(data["request"]["mods"], [{"slot": 5, "path": self.serration, "rank": 3}])
        self.assertTrue(any("待确认" in note for note in data["pending"]))
        self.assertTrue(any("面板" in note for note in data["pending"]))
        self.assertEqual(data["command"], "scandamage")
        self.assertEqual(len(self.sent), 1)
        self.host.cfg["disabled_commands"] = ["scandamage"]
        with self.assertRaisesRegex(ValueError, "已关闭"):
            await self.action(lc.CALCULATE, state=data, slots=self.edited)

    async def test_family_survives_engine_catalog_and_blocks_duplicate(self):
        for row in self.catalog["manualMods"][:2]:
            row["modFamily"] = "rifleDamage"
        self.host.damage_engine.portable_catalog = de.TTLCache(maxsize=2)
        reply = await self.host._h_damage(parse("伤害 布莱顿p 膛线"), self.event, "pc")
        data = lc.compare_view_result(self.event, reply)["data"]
        for path in (self.serration, "/Mod/B"):
            self.assertEqual(data["catalog"][path]["family"], "rifleDamage")
        self.sent.clear()
        slots = [*data["request"]["mods"], {**self.edited[0], "slot": 1}]
        rejected = await self.action(lc.CALCULATE, state=data, slots=slots)
        self.assertIsNone(rejected["comparison"])
        self.assertEqual(self.sent, [])
        replaced = await self.action(lc.CALCULATE, state=rejected, slots=self.edited)
        self.assertIsNotNone(replaced["comparison"])

    async def test_identical_and_one_slot_replacement(self):
        same = await self.action(lc.CALCULATE, slots=self.data["b"])
        self.assertEqual(same["comparison"]["slots"], [])
        self.assertTrue(
            all(m["delta"] == m["relative"] == 0 for m in same["comparison"]["metrics"].values())
        )
        self.sent.clear()
        changed = await self.action(lc.CALCULATE, state=same, slots=self.edited)
        pair = changed["comparison"]
        self.assertEqual(
            pair["metrics"]["windowDps"], {"a": 100, "b": 120, "delta": 20, "relative": 0.2}
        )
        self.assertEqual([m["slot"] for m in pair["slots"]], [0])
        self.assertEqual(pair["slots"][0]["b"]["name"], "替换卡")
        self.assertEqual(
            self.sent, [self.data["request"], {**self.data["request"], "mods": self.edited}]
        )
        self.host.context.agent.run_turn.assert_not_awaited()

    async def test_zero_baseline(self):
        empty = await self.host._h_damage(parse("伤害 布莱顿p"), self.event, "pc")
        state = await self.action(
            lc.CALCULATE, state=lc.compare_view_result(self.event, empty)["data"], slots=self.edited
        )
        self.assertEqual(
            state["comparison"]["metrics"]["windowDps"],
            {"a": 0, "b": 120, "delta": 120, "relative": None},
        )

    async def test_invalid_second_receipt_invalidates_previous_pair(self):
        old = await self.action(lc.CALCULATE, slots=self.edited)

        def fail(_):
            raise de.EngineError("复算失败")

        for corrupt in (
            lambda r: r["benchmarkTimeline"]["context"].update(enemyPath="/Other"),
            lambda r: r["targetDamage"].update(armour=999),
            lambda r: r["selection"].update(fireMode=1),
            lambda r: r["benchmarkTimeline"].update(windowSeconds=42),
            lambda r: r["benchmarkTimeline"].update(totalWindowDamage=1),
            lambda r: r["targetDamage"].pop("perShot"),
            lambda r: r["benchmarkTimeline"].update(windowDps=float("nan")),
            lambda r: r.update(incarnonChoices={"tier2": "2-2"}),
            lambda r: r.update(headshotMix={"chance": 1}),
            lambda r: r.update(loadoutValidation=[]),
            fail,
        ):
            with self.subTest(corruption=corrupt):
                self.sent.clear()
                self.mutate = lambda r: corrupt(r) if len(self.sent) == 2 else None
                state = await self.action(lc.CALCULATE, state=old, slots=self.edited)
                self.assertEqual(len(self.sent), 2)
                self.assertIsNone(state["comparison"])
                self.assertIn("重新计算", state["status"])
                self.assertIsNotNone(old["comparison"])

    async def test_source_disabled_between_replays_stops_b(self):
        self.mutate = lambda _: self.host.cfg.update(disabled_commands=["damage"])
        result = await self.action(lc.CALCULATE, slots=self.edited)
        self.assertEqual(len(self.sent), 1)
        self.assertIsNone(result["comparison"])
        self.assertIn("已关闭", result["error"])

    async def test_first_side_failure_skips_second(self):
        self.mutate = lambda r: r["selection"].update(fireMode=False)
        result = await self.action(lc.CALCULATE, slots=self.edited)
        self.assertEqual(len(self.sent), 1)
        self.assertIsNone(result["comparison"])
        self.assertIn("重新计算", result["status"])

    async def test_switch_with_same_build_label_and_busy_queue(self):
        self.mutate = lambda _: setattr(self, "fingerprint", "a" * 16)
        result = await self.action(lc.CALCULATE, slots=self.edited)
        self.assertIn("引擎身份", result["status"])
        self.assertIsNone(result["comparison"])
        self.assertEqual(len(self.sent), 1)
        self.fingerprint = de.PORTABLE_FINGERPRINT
        self.host.damage_engine.replays = RequestQueue(1, 0)
        async with self.host.damage_engine.replays.slot():
            result = await self.action(lc.CALCULATE, slots=self.edited)
        self.assertIsNone(result["comparison"])
        self.assertEqual(len(self.sent), 1)

    async def test_validate_slot_rank_path_and_forbidden_fields(self):
        row = self.edited[0]
        cases = [
            [{**row, k: v}]
            for k, v in (
                ("rank", -1),
                ("rank", 4),
                ("rank", True),
                ("slot", False),
                ("slot", 8),
                ("path", "/Mod/C"),
                ("path", "/Unknown"),
                ("enemy", "spoofed"),
            )
        ]
        for rows in (*cases, [row, row], [row, {**row, "slot": 1}], [row] * 9):
            with self.subTest(rows=rows):
                state = await self.action(lc.CALCULATE, slots=rows)
                self.assertIsNone(state["comparison"])
        with self.assertRaisesRegex(ValueError, "参数"):
            await self.action(lc.CALCULATE, slots=[], weapon="spoofed")
        self.assertEqual(self.sent, [])

    async def test_scopes_and_revisions_and_disabled_switches(self):
        self.event.sender = "other"
        with self.assertRaisesRegex(ValueError, "不匹配"):
            await self.action(lc.CALCULATE, slots=[])
        self.event.sender = "player"
        self.event.unified_msg_origin += "-other"
        with self.assertRaisesRegex(ValueError, "不匹配"):
            await self.action(lc.CALCULATE, slots=[])
        self.event.unified_msg_origin = Event.unified_msg_origin
        for stale in (0, 2, True):
            with self.assertRaisesRegex(ValueError, "刷新"):
                await self.action(lc.CALCULATE, slots=[], revision=stale)
        with self.assertRaisesRegex(ValueError, "不匹配"):
            await self.action(lc.CALCULATE, slots=[], state={**self.data, "instance": "other"})
        self.host.groups = SimpleNamespace(disabled_commands=lambda _: {"damage"})
        with self.assertRaisesRegex(ValueError, "已关闭"):
            await self.action(lc.CALCULATE, slots=[])
        self.assertEqual(self.sent, [])

    async def test_turn_single_submission_actual_cancel_and_stop(self):
        state = await self.action(lc.CALCULATE, slots=self.edited)
        for cleanup in (False, True):
            started, submit, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
            run = SimpleNamespace(
                result=AsyncMock(side_effect=finished.wait),
                cancel=AsyncMock(side_effect=finished.set),
            )

            async def turn(**kwargs):
                started.set()
                await submit.wait()
                return run

            agent = self.host.context.agent
            agent.run_turn = AsyncMock(side_effect=turn)
            agents = SimpleNamespace(PlainInput=SimpleNamespace)
            with patch.dict(sys.modules, {"astrbot.api.agents": agents}):
                opening = asyncio.create_task(self.action(lc.EXPLAIN, state=state))
                await asyncio.wait_for(started.wait(), 2)
                with self.assertRaisesRegex(ValueError, "繁忙"):
                    await self.action(lc.EXPLAIN, state=state)
                submit.set()
                explained = await asyncio.wait_for(opening, 2)
                self.assertTrue(explained["cancellable"])
                self.assertEqual(explained["comparison"], state["comparison"])
                await self.action(lc.EXPLAIN, state=state)
                kwargs = agent.run_turn.await_args.kwargs
                self.assertEqual(kwargs.keys(), {"umo", "conversation_id", "input_message"})
                self.assertEqual(kwargs["umo"], self.event.unified_msg_origin)
                self.assertEqual(kwargs["conversation_id"], "dialog")
                prompt = kwargs["input_message"][0].text
                summary = json.loads(prompt.split("\n")[-1])
                self.assertEqual(summary["slots"], state["comparison"]["slots"])
                self.assertEqual(summary["metrics"], state["comparison"]["metrics"])
                self.assertNotIn("scope", prompt)
                agent.run_turn.assert_awaited_once()
            if cleanup:
                await lc.close_compare(self.host)
            else:
                self.host.cfg["disabled_commands"] = ["damage"]
                cancelled = await self.action(lc.CANCEL, state=explained)
                self.assertFalse(cancelled["cancellable"])
                self.host.cfg["disabled_commands"] = []
                state = await self.action(lc.CALCULATE, state=cancelled, slots=self.edited)
            run.cancel.assert_awaited_once()

    async def test_explanation_admission_deadlines_keep_pair_and_allow_retry(self):
        state = await self.action(lc.CALCULATE, slots=self.edited)
        ctx = self.host.context
        blocked = asyncio.Event()
        with (
            patch.dict(
                sys.modules, {"astrbot.api.agents": SimpleNamespace(PlainInput=SimpleNamespace)}
            ),
            patch.object(lc, "CONVERSATION_TIMEOUT", 0.03),
            patch.object(lc, "SUBMIT_TIMEOUT", 0.03),
        ):

            async def wait(*args, **kwargs):
                await blocked.wait()

            with patch.object(ctx.conversation_manager, "get_curr_conversation_id", wait):
                first = await asyncio.wait_for(self.action(lc.EXPLAIN, state=state), 1)
            ctx.agent.run_turn.assert_not_awaited()
            ctx.agent.run_turn.side_effect = wait
            second = await asyncio.wait_for(self.action(lc.EXPLAIN, state=first), 1)
            for attempt in (first, second):
                self.assertIn("超时", attempt["status"])
                self.assertEqual(attempt["comparison"], state["comparison"])
                self.assertFalse(attempt["cancellable"] or attempt["explained"])
            ctx.agent.run_turn.side_effect = None
            ctx.agent.run_turn.return_value = SimpleNamespace(
                result=AsyncMock(side_effect=blocked.wait), cancel=AsyncMock()
            )
            again = await self.action(lc.EXPLAIN, state=second)
            self.assertTrue(again["cancellable"])
            self.assertEqual(ctx.agent.run_turn.await_count, 2)
            await self.action(lc.CANCEL, state=again)
            self.assertFalse(lc._actions(self.host).busy)

    async def test_execution_deadline_stops_real_turn_and_ignores_duplicate(self):
        state = await self.action(lc.CALCULATE, slots=self.edited)
        stop, running = asyncio.Event(), asyncio.Event()
        run = SimpleNamespace(
            result=AsyncMock(side_effect=running.wait), cancel=AsyncMock(side_effect=stop.set)
        )
        agent = self.host.context.agent
        agent.run_turn.return_value = run
        with (
            patch.dict(
                sys.modules, {"astrbot.api.agents": SimpleNamespace(PlainInput=SimpleNamespace)}
            ),
            patch.object(lc, "EXPLANATION_TIMEOUT", 0.03),
        ):
            opened = await self.action(lc.EXPLAIN, state=state)
            _, watcher = next(iter(lc._actions(self.host).runs.values()))
            await asyncio.wait_for(stop.wait(), 1)
            await asyncio.wait_for(watcher, 1)
            late = await self.action(lc.CANCEL, state=opened)
            self.assertIn("超时", late["status"])
            self.assertFalse(late["cancellable"])
            self.assertEqual(late["comparison"], state["comparison"])
            retry = await self.action(lc.EXPLAIN, state=state)
            self.assertIn("超时", retry["status"])
            agent.run_turn.assert_awaited_once()
            run.cancel.assert_awaited_once()
            self.assertFalse(lc._actions(self.host).stopping)

    async def test_cancel_timeout_keeps_button_until_a_confirmed_stop(self):
        state = await self.action(lc.CALCULATE, slots=self.edited)
        block = asyncio.Event()
        run = SimpleNamespace(
            result=AsyncMock(side_effect=block.wait), cancel=AsyncMock(side_effect=block.wait)
        )
        self.host.context.agent.run_turn.return_value = run
        with (
            patch.dict(
                sys.modules, {"astrbot.api.agents": SimpleNamespace(PlainInput=SimpleNamespace)}
            ),
            patch.object(lc, "CANCEL_TIMEOUT", 0.03),
        ):
            opened = await self.action(lc.EXPLAIN, state=state)
            retry = await asyncio.wait_for(self.action(lc.CANCEL, state=opened), 1)
            self.assertTrue(retry["cancellable"])
            self.assertIn("未获确认", retry["status"])
            run.cancel.side_effect = block.set
            done = await self.action(lc.CANCEL, state=retry)
            self.assertFalse(done["cancellable"])
            self.assertEqual(run.cancel.await_count, 2)
            self.assertFalse(lc._actions(self.host).runs)

    async def test_cancel_and_shutdown_share_one_request(self):
        state = await self.action(lc.CALCULATE, slots=self.edited)
        entered, done = asyncio.Event(), asyncio.Event()

        async def stop():
            entered.set()
            await done.wait()

        run = SimpleNamespace(
            result=AsyncMock(side_effect=done.wait), cancel=AsyncMock(side_effect=stop)
        )
        self.host.context.agent.run_turn.return_value = run
        with patch.dict(
            sys.modules, {"astrbot.api.agents": SimpleNamespace(PlainInput=SimpleNamespace)}
        ):
            opened = await self.action(lc.EXPLAIN, state=state)
        click = asyncio.create_task(self.action(lc.CANCEL, state=opened))
        await asyncio.wait_for(entered.wait(), 1)
        shutdown = asyncio.create_task(lc.close_compare(self.host))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        done.set()
        await asyncio.wait_for(asyncio.gather(shutdown, click), 1)
        run.cancel.assert_awaited_once()
        actions = lc._actions(self.host)
        self.assertFalse(actions.busy or actions.runs or actions.stopping)

    async def test_model_offline_and_dialog_switch_keep_numbers(self):
        state = await self.action(lc.CALCULATE, slots=self.edited)
        with patch.dict(
            sys.modules, {"astrbot.api.agents": SimpleNamespace(PlainInput=SimpleNamespace)}
        ):
            self.host.context.agent.run_turn.side_effect = RuntimeError()
            offline = await self.action(lc.EXPLAIN, state=state)
            self.assertEqual(offline["comparison"], state["comparison"])
            self.assertIn("无法提交", offline["status"])
            self.host.context.conversation_manager.get_curr_conversation_id.return_value = (
                "other-dialog"
            )
            switched = await self.action(lc.EXPLAIN, state=offline)
            self.assertIn("对话已切换", switched["status"])
            self.host.context.agent.run_turn.assert_awaited_once()


class BridgeTests(unittest.TestCase):
    def test_edit_submit_cancel_and_drop_late_responses(self):
        page = ROOT / "views" / "loadout-compare" / "index.html"
        js = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(process.argv[1], 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {};
    this.textContent = ''; this.disabled = false;
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; this.textContent = ''; }
  add(node) { this.append(node); }
  setAttribute() {}
  querySelectorAll() {
    return this.children.flatMap(n => ['SELECT', 'INPUT'].includes(n.tagName) ? [n] : n.querySelectorAll());
  }
}
const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m => [m[1], new Element('div')]));
const document = {getElementById: id => elements[id], createElement: tag => new Element(tag),
  body:new Element("body"),documentElement:{lang:"zh-CN",style:{}, toggleAttribute(){}},addEventListener(){}};
let onContext, onSnapshot, unload, stops = 0, pending, calls = [];
const a = {slot: 0, path: '/A', rank: 2};
const pair = {metrics: Object.fromEntries(['windowDps','perShot','totalWindowDamage'].map(
  key => [key, {a: 0, b: 10, delta: 10, relative: null}])), warningsB: []};
const snap = (id, revision, changes = {}) => ({id, revision, data: {
  revision, weapon: id, mode: '射击', enemy: '靶', b: [a], catalog: {
    '/A': {name: '甲', family: 'Group', maxRank: 2}, '/B': {name: '乙', family: 'Group', maxRank: 3}},
  request: {mods: [a], level: 100, headshotChance: 0, windowSeconds: 5},
  pending: [], warningsA: [], explained: false, cancellable: false, initial: {windowDps: 0}, comparison: null, status: '', ...changes
}});
const initialView = snap('one', 1);
const sdk = {
  ready: async () => ({view: initialView}),
  onContext: fn => { onContext = fn; return () => stops++; },
  view: {
    subscribe: fn => { onSnapshot = fn; fn(initialView); return () => stops++; },
    action: (name, data) => {
      calls.push([name, JSON.parse(JSON.stringify(data))]);
      return new Promise((resolve,reject) => pending = {resolve,reject});
    }
  }
};
const window = {AstrBotPluginView: sdk, addEventListener: (_, fn) => unload = fn};
const next = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await vm.runInNewContext(script, {window, document, performance, matchMedia:()=>({matches:true}),
    setTimeout,clearTimeout,setInterval,clearInterval, Option: class extends Element {
    constructor(label, value) { super('option'); this.textContent = label; this.value = value; }
  }});
  assert.equal(calls.length, 0);
  assert.equal(elements.rows.children.length, 8);
  assert.equal(elements.explain.disabled, true);
  const [select, rank, other] = elements.rows.querySelectorAll();
  const sibling = box => box.children.find(v => v.value === '/B');
  assert.equal(sibling(select).disabled, false);
  assert.equal(sibling(other).disabled, true);
  other.value = '/B'; other.onchange();
  assert.equal(other.value, '');
  assert.match(elements.status.textContent, /同系列/);
  select.value = ''; select.onchange();
  assert.equal(sibling(other).disabled, false);
  select.value = '/B'; select.onchange(); rank.value = '1'; rank.oninput();
  const original = initialView.data.catalog['/B'];
  delete initialView.data.catalog['/B'];
  elements.calculate.onclick();
  assert.equal(calls.length, 0);
  assert.match(elements.status.textContent, /目录范围/);
  initialView.data.catalog['/B'] = original;
  const old = elements.calculate.onclick();
  const waiting = pending;
  assert.equal(elements.calculate.disabled, true);
  assert.deepEqual(calls[0], [process.argv[2] + ':loadout_compare', {revision: 1, slots: [{slot:0,path:'/B',rank:1}]}]);
  onSnapshot(snap('one', 2, {comparison: pair, status:'fresh'}));
  assert.equal(elements.numbers.children[0].children[4].textContent, '—');
  assert.equal(elements.numbers.children[0].children[3].textContent, '+10');
  waiting.reject(new Error('stale revision')); await old;
  assert.equal(elements.status.textContent, 'fresh');
  onSnapshot(snap('one', 1)); assert.equal(elements.status.textContent, 'fresh');
  assert.equal(elements.explain.disabled, false);
  const explain = elements.explain.onclick();
  assert.deepEqual(calls[1], [process.argv[2] + ':loadout_explain', {revision:2}]);
  await elements.explain.onclick(); assert.equal(calls.length, 2);
  pending.resolve(); await explain;
  onSnapshot(snap('one', 3, {comparison:pair, explained:true, cancellable:true}));
  assert.equal(elements.cancel.disabled, false);
  const cancel = elements.cancel.onclick();
  assert.deepEqual(calls[2], [process.argv[2] + ':loadout_cancel', {revision:3}]);
  onContext({view: snap('two', 1, {status:'current'})});
  onSnapshot(snap('one', 4, {status:'wrong session'}));
  pending.reject(new Error('old error')); await cancel;
  assert.equal(elements.weapon.textContent, 'two · 射击');
  assert.equal(elements.status.textContent, 'current');
  onContext({sessionId:null}); assert.equal(elements.calculate.disabled, true);
  assert.equal(elements.rows.children.length, 0);
  unload(); await next(); assert.equal(stops, 2);
  console.log("bridge completed");
})().catch(error => {console.error(error); process.exitCode = 1;});
"""
        finished = subprocess.run(
            ["node", "-e", js, str(page), lc.CALCULATE.rsplit(":", 1)[0]],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(finished.stdout.strip(), "bridge completed")


if __name__ == "__main__":
    unittest.main()
