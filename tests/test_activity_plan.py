"""Offline behavior of today's optional budget, including permission and reset boundaries."""

from pathlib import Path
import asyncio
import itertools
import random
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_player_tools import _FakeHost, _FakeEvent
from core import activity_plan as plan, checklist
from core.parser import parse
from core.store import GroupStore
from core import i18n, plan_sources
from plan_fixture import bundle


class Timing(unittest.TestCase):
    def test_explicit_grammar_and_chat(self):
        for phrase in (
            "我今天只有40分钟，该刷什么？",
            "今天有 40 分鐘，該做什麼？",
            "今日 40",
            "today 40m relic -en",
            "today plan 40",
        ):
            parsed = parse(phrase)
            self.assertEqual(parsed.command, "today", phrase)
            self.assertEqual(plan.options(parsed.content, False).minutes, 40)
        for phrase in (
            "today is wonderful",
            "I have 40m today",
            "我今天只有40分钟，明天聊",
            "today 67 is a movie",
            "/today 40m",
            "今天吃什么？",
        ):
            self.assertNotEqual(parse(phrase).command, "today", phrase)
        for words in (
            "10m 20m",
            "0",
            "200",
            "-2",
            "10 20",
            "25m gear weekly",
            "我 12",
            "15 mine public",
        ):
            with self.assertRaises(ValueError, msg=words):
                plan.options(words.split(), False)
        for args in ((True,), (5, []), (10, "unknown"), (11, "daily", 1)):
            with self.assertRaises(ValueError):
                plan.Request(*args)

    def test_deadline_and_groups(self):
        first = plan.Activity("1", "a", "a", 7, 18, "", "", 1480)
        second = plan.Activity("2", "a", "b", 8, 16, "", "")
        last = plan.Activity("3", "b", "c", 5, 20, "", "")
        self.assertEqual(
            plan.schedule(plan.Request(20), [first, second, last], 1000), (last, second)
        )
        self.assertEqual(plan.schedule(plan.Request(12), [first, second, last], 850), (first, last))

    def test_small_sets_match_exhaustive_oracle(self):
        rng = random.Random(23)
        for _ in range(40):
            rows = [
                plan.Activity(
                    str(i),
                    str(i % 4),
                    "A",
                    rng.randrange(3, 18),
                    rng.randrange(1, 70),
                    "",
                    "",
                    1000 + rng.randrange(5, 55) * 60,
                )
                for i in range(6)
            ]
            budget = plan.Request(rng.randrange(5, 57))

            def score(p):
                end = 0
                if len({x.group for x in p}) != len(p):
                    return -1
                for item in p:
                    end += item.minutes
                    if end > budget.minutes or 1060 + 60 * end >= item.until:
                        return -1
                return sum(x.points + 18 for x in p)

            picked = plan.schedule(budget, rows, 1000)
            self.assertEqual(
                score(picked),
                max(score(p) for n in range(5) for p in itertools.permutations(rows, n)),
            )


class PlayerRoute(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.host = _FakeHost(Path(self.temp.name))
        self.at = 1798362000
        tm = patch("time.time", return_value=self.at)
        tm.start()
        self.addCleanup(tm.stop)
        self.host.client.today_bundle = AsyncMock(return_value=bundle(self.at))
        self.host.client.natahgasa_week = AsyncMock(
            return_value={
                "items": [{"name": "赤毒", "en": "Kuva"}],
                "next_reset": checklist.deadlines(self.at)["weekly"],
            }
        )
        self.ev = _FakeEvent()

    async def call(self, sender=None, command="今日 40分钟"):
        return await self.host._h_today(parse(command), sender or self.ev, "pc")

    async def test_public_never_uses_personal_state(self):
        result = await self.call()
        self.assertFalse((Path(self.temp.name) / "checklist.sqlite3").exists())
        p = result.payload["plan"]
        self.assertFalse(p["personal"])
        self.assertIn("Hepit", str(p))
        self.assertNotIn("Too short", str(p))
        self.assertEqual(self.host.client.today_bundle.await_count, 1)
        self.assertEqual(p["left"] + sum(r["minutes"] for r in p["items"]), 40)
        self.assertTrue(all(row["start"] >= 0 for row in p["items"]))
        self.assertNotIn("u1001", str(result.payload))
        self.assertEqual((await self.call(command="今日")).title, "今日摘要")

    async def test_state_isolation_and_privacy(self):
        for command in ("缺件 关注 伏特P", "精通 在练 月神Prime", "清单 完成 突击"):
            p = parse(command)
            rep = await self.host._player_tools().handlers[p.command](p, self.ev, "pc")
            self.assertIsNone(rep.raw_text, rep.raw_text)
        a = (await self.call(command="今日 80 我的 缺件")).payload["plan"]
        self.assertTrue(a["personal"])
        self.assertIn("Volt Prime", str(a))
        self.assertIn("若有", str(a))
        self.assertTrue(
            any(
                i["command"].startswith("远征 Volt Prime") and "库存=" in i["command"]
                for i in a["items"]
            )
        )
        self.assertFalse(any(i["command"] == "裂隙" for i in a["items"]))
        for row in a["items"]:
            if row["command"].startswith("远征"):
                request = parse(row["command"])
                linked = await self.host._h_wfplan(request, self.ev, "pc")
                self.assertEqual(linked.card_page().variant, "expedition", linked.lines)
        self.assertIn("Soma Prime", str(a))
        self.assertNotIn("突击", str(a["items"]))
        for ev, cmd in [
            (self.ev, "今日 80 缺件"),
            (_FakeEvent(sender="other"), "今日 80 我的"),
            (_FakeEvent(group="g2"), "今日 80 我的"),
        ]:
            self.assertNotIn("Volt Prime", str((await self.call(ev, cmd)).payload))
        self.host.cfg["disabled_commands"] = [
            "foundry",
            "mastery",
            "fissures",
            "archon",
            "bounty",
            "sortie",
            "natahgasa",
        ]
        # Global bounty queries are protected. Group policy may disable them here.
        self.host.groups = GroupStore(self.host.data_dir / "policy.json")
        await self.host.groups.edit_option(
            self.ev.unified_msg_origin, "disabled", lambda _: ["bounty"]
        )
        self.host.client.natahgasa_week.reset_mock()
        self.host.client.today_bundle.reset_mock()
        b = await self.call(command="今日 80 我的")
        self.assertNotIn("Volt Prime", str(b.payload))
        self.assertNotIn("Soma Prime", str(b.payload))
        self.host.client.natahgasa_week.assert_not_awaited()
        self.host.client.today_bundle.assert_not_awaited()

    async def test_partial_stale_and_failure(self):
        client = self.host.client
        client.natahgasa_week.return_value = {
            "items": [{"name": "旧货"}],
            "next_reset": self.at - 1,
        }
        for value in (
            None,
            {"timestamp": self.at - 600},
            {"timestamp": self.at + 160},
            {"timestamp": "bad"},
            dict(bundle(self.at), _failed=["sortie", "fissures", "syndicateMissions"]),
        ):
            client.today_bundle.return_value = value
            doc = await self.call(command="今日 60 周常")
            self.assertFalse(
                any(word in str(doc.lines) for word in ("Hepit", "旧货", "每日突击", "希图斯"))
            )
        client.today_bundle.side_effect = asyncio.TimeoutError()
        doc = await self.call()
        self.assertIn("实时数据不可用", str(doc.lines))
        self.assertTrue(doc.payload["plan"]["items"])

    async def test_bad_budget_never_fetches(self):
        reply = await self.call(command="今日 500分钟")
        self.assertIn("180", reply.raw_text)
        self.host.client.today_bundle.assert_not_awaited()

    async def test_policy_changes_while_waiting(self):
        async def update(*_):
            self.host.cfg["disabled_commands"] = ["fissures", "sortie"]
            return bundle(self.at)

        self.host.client.today_bundle.side_effect = update
        doc = await self.call()
        self.assertNotIn("Hepit", str(doc.lines))
        self.assertNotIn("突击", str(doc.lines))

    async def test_english(self):
        with i18n.use_lang("en"):
            r = await self.call(command="today 25m relic")
            self.assertIn("25-minute", r.title)
            self.assertTrue(any(v["command"] == "fissures" for v in r.payload["plan"]["items"]))

    async def test_shop_uses_the_same_item_identity_as_weekly_card(self):
        doc = self.host.client.natahgasa_week.return_value
        with (
            patch("core.i18n.uses_tc_pack", return_value=True),
            patch(
                "core.formatting.merchants.official_item_display", return_value="赤毒（繁）"
            ) as resolve,
        ):
            self.assertEqual(await plan_sources._shop(self.host), (doc["next_reset"], "赤毒（繁）"))
            resolve.assert_called_once_with("Kuva", official_en="Kuva")
        with i18n.use_lang("en"):
            self.assertEqual(await plan_sources._shop(self.host), (doc["next_reset"], "Kuva"))

    async def test_ignored_bad_inputs(self):
        b = bundle(self.at)
        b["fissures"][1]["node"] = "<bad>invalid"
        b["fissures"][2]["isHard"] = True
        b["fissures"][3]["expiry"] = False
        x = plan_sources._capture(b, set(), self.at, "zh")
        self.assertEqual([row[2] for row in x["openings"]], ["Too short"])
        self.host.client.today_bundle.return_value = b
        self.assertNotIn("Too short", str((await self.call()).lines))


if __name__ == "__main__":
    unittest.main()
