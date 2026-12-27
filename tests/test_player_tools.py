# -*- coding: utf-8 -*-
"""六项玩家工具指令（掉落/MOD检索、远征、清单、今日、缺件、精通）与奥罗金卡片渲染回归测试。"""

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import checklist, drop_results, i18n, render  # noqa: E402
from core.commands.player import PlayerCommands  # noqa: E402
from core.parser import COMMAND_ALIASES, COMMAND_ALIASES_EN, parse  # noqa: E402
from core.store import GroupStore  # noqa: E402


class _FakeEvent:
    def __init__(self, sender="u1001", group="g1", platform="qq"):
        self._sender = sender
        self._group = group
        self._platform = platform
        self.unified_msg_origin = f"{platform}:GroupMessage:{group}"

    def get_sender_id(self):
        return self._sender

    def get_group_id(self):
        return self._group

    def get_platform_id(self):
        return self._platform

    def get_platform_name(self):
        return self._platform


class _FakeHost(PlayerCommands):
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.cfg = {}
        self.groups = None
        self.client = SimpleNamespace(
            worldstate=self._worldstate,
            resolve_wm_item=self._resolve_wm_item,
            wm_orders=self._wm_orders,
        )

    async def _worldstate(self, _platform, endpoint):
        if endpoint == "fissures":
            return [
                {
                    "tier": "Lith",
                    "node": "Hepit (Void)",
                    "expiry": "2099-01-01T00:00:00Z",
                    "missionType": "Capture",
                    "isHard": False,
                    "expired": False,
                }
            ]
        return {}

    async def _resolve_wm_item(self, _name):
        return {"url_name": "volt_prime_systems_blueprint", "en": "Volt Prime Systems"}

    async def _wm_orders(self, _slug, _platform):
        return (
            [
                {
                    "order_type": "sell",
                    "visible": True,
                    "platinum": 28,
                    "quantity": 1,
                    "user": {"ingame_name": "SellerA", "status": "ingame"},
                }
            ],
            {},
        )


class PlayerToolsTests(unittest.TestCase):
    def test_parser_registers_all_six_commands(self):
        for cmd in ("drops", "wfplan", "checklist", "today", "foundry", "mastery"):
            self.assertIn(cmd, COMMAND_ALIASES)
            self.assertIn(cmd, COMMAND_ALIASES_EN)
        self.assertEqual(parse("掉落 重锤射击").command, "drops")
        self.assertEqual(parse("mod 技能强度").command, "drops")
        for text, query in (("MOD膛线", "膛线"), ("mods重锤射击", "重锤射击")):
            result = parse(text)
            self.assertEqual((result.command, result.content), ("drops", [query]))
        self.assertEqual(parse("MOD排行").command, "rank")
        for text in ("I need a mod for Ignis", "Today I went fishing"):
            self.assertIsNone(parse(text).command)
        self.assertEqual(parse("远征 伏特P 4人").command, "wfplan")
        self.assertEqual(parse("wfplan Volt Prime 4p").command, "wfplan")
        self.assertEqual(parse("清单 完成 突击").command, "checklist")
        self.assertEqual(parse("今日").command, "today")
        self.assertEqual(parse("缺件 伏特P").command, "foundry")
        self.assertEqual(parse("精通 伏特P").command, "mastery")

    def test_drops_and_mod_search_over_45_0_4_table(self):
        doc = drop_results.project("Hammer Shot", "auto", "zh")
        self.assertEqual(doc["outcome"], "matches")
        self.assertTrue(doc["rows"])

        mod_doc = drop_results.project("技能强度", "mod", "zh")
        self.assertIn(mod_doc["outcome"], ("choices", "matches"))
        self.assertTrue(mod_doc["rows"])

    def test_six_commands_end_to_end_and_orokin_card_render(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            host = _FakeHost(root)
            ev1 = _FakeEvent("player1", "grpA")
            ev2 = _FakeEvent("player2", "grpA")
            rr = render.ImageRenderer(cache_dir=root / "cards")

            async def _run():
                # 1. 掉落 & MOD 检索
                rep_drop = await host._h_drops(parse("掉落 重锤射击"), ev1, "pc")
                self.assertTrue(rep_drop.title and rep_drop.lines)
                self.assertIn("重锤射击", "\n".join(rep_drop.lines))

                rep_mod = await host._h_drops(parse("mod 技能强度"), ev1, "pc")
                self.assertTrue(rep_mod.title and rep_mod.lines)

                # 2. 远征规划（含实时裂隙与查价扩展 + 奥罗金卡片渲染）
                rep_wf = await host._h_wfplan(parse("远征 伏特P 4人 4轮 300光体"), ev1, "pc")
                self.assertIn("远征规划", rep_wf.title)
                self.assertIn("未命中续刷路线", "\n".join(rep_wf.lines))

                rep_wf_help = await host._h_wfplan(parse("远征"), ev1, "pc")
                self.assertIn("用法", rep_wf_help.title)

                # 3. 清单（含娜塔喀萨周商店，按玩家隔离）
                self.assertIn("natahgasa", checklist.BY_KEY)
                rep_cl1 = await host._h_checklist(parse("清单 完成 突击"), ev1, "pc")
                self.assertIn("已完成", "\n".join(rep_cl1.lines))
                rep_cl2 = await host._h_checklist(parse("清单"), ev2, "pc")
                self.assertNotIn("已完成", "\n".join(rep_cl2.lines))

                # 4. 今日
                rep_today = await host._h_today(parse("今日"), ev1, "pc")
                self.assertEqual(rep_today.title, "今日摘要")
                self.assertTrue(rep_today.lines)

                # 5. 缺件（记录部件库存 + 隔离）
                rep_f1 = await host._h_foundry(parse("缺件 伏特P"), ev1, "pc")
                self.assertTrue(rep_f1.title and rep_f1.lines)

                # 6. 精通（标记练满）
                rep_m1 = await host._h_mastery(parse("精通 练满 Volt Prime"), ev1, "pc")
                self.assertTrue(rep_m1.title and rep_m1.lines)
                self.assertIn("已练满", "\n".join(rep_m1.lines))

                # 验证全部 6 类新卡片都能经原版奥罗金渲染器正常出图
                if rr.available:
                    for rep in (rep_drop, rep_mod, rep_wf, rep_cl1, rep_today, rep_f1, rep_m1):
                        png = rr.render(
                            rep.title, rep.lines, rep.footer or "国际服", semantic=rep.card_page()
                        )
                        self.assertTrue(png and Path(png).exists(), rep.title)

            asyncio.run(_run())

    def test_live_fissure_time_and_group_settings(self):
        with tempfile.TemporaryDirectory() as td:
            host = _FakeHost(Path(td))
            host.groups = GroupStore(Path(td) / "groups.json")
            event = _FakeEvent()

            async def run():
                received = False

                class Clock(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return datetime(2026, 12, 26, 12, 0, int(received), tzinfo=timezone.utc)

                async def worldstate(*args):
                    nonlocal received
                    received = True
                    return [
                        {"tier": "Lith", "node": "Invalid", "expiry": expiry}
                        for expiry in (None, "", "bad", "2026-12-26T12:00:01Z")
                    ] + await host._worldstate(*args)

                for disabled in ([], ["wm"], ["fissures"], ["wm", "fissures"]):
                    received = False
                    host.client.worldstate = AsyncMock(side_effect=worldstate)
                    host.client.wm_orders = AsyncMock(side_effect=host._wm_orders)
                    with (
                        patch.object(host.groups, "get", return_value={"disabled": disabled}),
                        patch("core.commands.player.datetime", Clock),
                    ):
                        reply = await host._h_wfplan(parse("远征 伏特P 裂隙 查价"), event, "pc")
                    lines = "\n".join(reply.lines)
                    self.assertNotIn("Invalid", lines)
                    self.assertEqual("Hepit (Void)" in lines, "fissures" not in disabled)
                    self.assertEqual("参考卖价" in lines, "wm" not in disabled)
                    self.assertEqual(
                        host.client.worldstate.await_count, int("fissures" not in disabled)
                    )
                    self.assertEqual(host.client.wm_orders.await_count, int("wm" not in disabled))

            asyncio.run(run())

    def test_english_wfplan_and_drops(self):
        with tempfile.TemporaryDirectory() as td:
            host = _FakeHost(Path(td))
            ev = _FakeEvent("player_en", "grpEn")

            async def _run():
                with i18n.use_lang("en"):
                    rep = await host._h_wfplan(parse("wfplan Volt Prime 4p 2r 200t"), ev, "pc")
                    self.assertIn("Expedition Plan", rep.title)
                    self.assertIn("If-Missed Route", "\n".join(rep.lines))

                # 回归：裂隙与查价扩展不再因 tier 键或中英混拼报错，且过滤已过期裂隙
                rep_live = await host._h_wfplan(parse("远征 伏特P 裂隙 查价"), ev, "pc")
                joined = "\n".join(rep_live.lines)
                self.assertIn("Hepit (Void)", joined)
                self.assertIn("参考卖价", joined)

            asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
