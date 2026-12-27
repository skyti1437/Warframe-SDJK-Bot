# -*- coding: utf-8 -*-
"""市场一口价过滤、Riven.Market 可选双站、玄骸密语与按等级走势图回归测试。"""

import asyncio
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import (  # noqa: E402
    api_client,
    market_contacts,
    render,
    riven_limits,
    riven_listings,
    riven_rating,
)
from core.commands.market import MarketCommands  # noqa: E402
from core.commands.riven import RivenCommands  # noqa: E402
from core.commands.trend import item_rank, trend_reply  # noqa: E402
from core.parser import parse  # noqa: E402


SAMPLE_RM_HTML = """
<div class="header">Showing Riven 1-2 from 2 total</div>
<div class="riven" data-weapon="Rubico" data-name="Critacan" data-price="350"
     data-polarity="madurai" data-rerolls="4" data-rank="8"
     data-stat1="CritChance" data-stat1val="140.5"
     data-stat2="Multi" data-stat2val="88.2"
     data-stat3="" data-stat3val=""
     data-stat4="Zoom" data-stat4val="42.0">
  <div class="attribute seller">Tenno Alpha<br>(12)</div>
  <div class="attribute online ingame">In Game</div>
</div>
<div class="riven" data-weapon="Rubico" data-name="Satiata" data-price="420"
     data-polarity="naramon" data-rerolls="0" data-rank="0"
     data-stat1="Damage" data-stat1val="165"
     data-stat2="Multi" data-stat2val="90"
     data-stat3="" data-stat3val=""
     data-stat4="" data-stat4val="">
  <div class="attribute seller">TennoBeta#123<br>(5)</div>
  <div class="attribute online offline">Offline</div>
</div>
"""


class MarketAndListingsTest(unittest.TestCase):
    def test_market_contacts_sanitization_and_whisper(self):
        self.assertEqual(market_contacts.public_name({"ingame_name": "Tenno Alpha"}), "Tenno Alpha")
        self.assertEqual(market_contacts.public_name({"ingame_name": "Tenno#123"}), "Tenno#123")
        self.assertEqual(market_contacts.public_name({"ingame_name": "?"}), "")
        self.assertEqual(market_contacts.public_name({"ingame_name": "bad/name"}), "")
        self.assertEqual(market_contacts.whisper_target("Tenno Alpha"), "'Tenno Alpha'")
        self.assertEqual(market_contacts.whisper_target("TennoBeta"), "TennoBeta")

        buyout_row = {
            "buyout_price": 350,
            "_source": "rm",
            "owner": {"ingame_name": "Tenno Alpha", "status": "ingame"},
        }
        contact = market_contacts.auction_contact(buyout_row, "Rubico Critacan", dual=True)
        self.assertTrue(contact.ingame)
        self.assertEqual(contact.source, "RM")
        self.assertIn("/w 'Tenno Alpha' Hi!", contact.message)
        self.assertIn("(riven.market)", contact.message)

        bid_only = {
            "buyout_price": None,
            "starting_price": 100,
            "owner": {"ingame_name": "Tenno Alpha", "status": "ingame"},
        }
        self.assertEqual(market_contacts.auction_contact(bid_only, "Rubico").message, "")

    def test_parse_riven_market_listings_and_probe(self):
        parsed = riven_listings.parse_listings(SAMPLE_RM_HTML, "Rubico")
        self.assertTrue(parsed.valid)
        self.assertEqual(parsed.state, "ok")
        self.assertEqual(len(parsed.rows), 2)
        first = parsed.rows[0]
        self.assertEqual(first["buyout_price"], 350)
        self.assertEqual(first["owner"]["ingame_name"], "Tenno Alpha")
        self.assertEqual(first["owner"]["status"], "ingame")
        self.assertEqual(first["item"]["name"], "Rubico Critacan")
        neg = [a for a in first["item"]["attributes"] if not a["positive"]]
        self.assertEqual(len(neg), 1)
        self.assertEqual(neg[0]["url_name"], "zoom")

        empty = riven_listings.parse_listings("Showing Riven 0-0 from 0 total", "Rubico")
        self.assertTrue(empty.valid)
        self.assertEqual(empty.rows, ())

        invalid = riven_listings.parse_listings("<html>error</html>", "Rubico")
        self.assertFalse(invalid.valid)
        self.assertEqual(invalid.state, "invalid")

        calls = 0

        @asynccontextmanager
        async def fake_stream(_params):
            nonlocal calls
            calls += 1

            class _Resp:
                status_code = 200
                is_stream_consumed = False
                headers = {"content-type": "text/html; charset=utf-8"}

                async def aiter_raw(self):
                    yield SAMPLE_RM_HTML.encode("utf-8")

            yield _Resp()

        async def _run():
            store = riven_listings.RivenListings(fake_stream)
            off = await store.probe("pc", enabled=False, attempt={"url": "https://riven.market"})
            self.assertFalse(off["ok"])
            self.assertEqual(off["skipped_reason"], "disabled")
            self.assertEqual(calls, 0)

            on = await store.probe("pc", enabled=True, attempt={"url": "https://riven.market"})
            self.assertTrue(on["ok"])
            self.assertEqual(on["params"]["count"], 2)
            self.assertEqual(calls, 1)

            cached = await store.probe("pc", enabled=True, attempt={"url": "https://riven.market"})
            self.assertTrue(cached["ok"])
            self.assertTrue(cached.get("cached"))
            self.assertEqual(calls, 1)

        asyncio.run(_run())

    def test_buyout_only_and_dual_source_wr_and_lich_whispers(self):
        wm_rows = [
            {
                "id": "bid1",
                "buyout_price": None,
                "starting_price": 50,
                "visible": True,
                "closed": False,
                "owner": {"ingame_name": "BidOnly", "status": "ingame", "reputation": 10},
                "item": {"name": "Rubico Bid", "attributes": [], "re_rolls": 0, "mod_rank": 8},
            },
            {
                "id": "wm1",
                "buyout_price": 500,
                "starting_price": 500,
                "visible": True,
                "closed": False,
                "owner": {"ingame_name": "WmSeller", "status": "ingame", "reputation": 20},
                "item": {
                    "name": "Rubico Visican",
                    "attributes": [
                        {"url_name": "critical_chance", "positive": True, "value": 120.0},
                        {"url_name": "multishot", "positive": True, "value": 80.0},
                    ],
                    "re_rolls": 2,
                    "mod_rank": 8,
                },
            },
        ]
        rm_parsed = riven_listings.parse_listings(SAMPLE_RM_HTML, "Rubico")

        class _FakeClient:
            async def resolve_riven_weapon(self, _q):
                return {"url_name": "rubico", "en": "Rubico", "zh": "绝路", "riven_type": "rifle"}

            async def wm_riven_weapons(self):
                return [{"url_name": "rubico", "en": "Rubico", "zh": "绝路", "riven_type": "rifle"}]

            async def wm_riven_weapon_slugs(self):
                return {"rubico"}

            def normalize_riven_stats(self, stats, _rtype):
                return list(stats)

            async def wm_riven_auctions(self, *_a, **_kw):
                return list(wm_rows)

            async def riven_market_listings(self, *_a, **_kw):
                return rm_parsed

            def lich_weapon_info(self, slug):
                return {"en": "Kuva Bramma", "zh": "赤毒 布拉玛", "kind": "kuva", "slug": slug}

            def resolve_lich_weapon(self, _q):
                return "kuva_bramma"

            def lich_unsupported(self, _slug):
                return False

            async def wm_lich_auctions(self, *_a, **_kw):
                return [
                    {
                        "id": "lich_bid",
                        "buyout_price": None,
                        "starting_price": 10,
                        "visible": True,
                        "closed": False,
                        "owner": {"ingame_name": "BidLich", "status": "ingame", "reputation": 1},
                        "item": {"element": "toxin", "damage": 60, "having_ephemera": True},
                    },
                    {
                        "id": "lich_ok",
                        "buyout_price": 180,
                        "starting_price": 180,
                        "visible": True,
                        "closed": False,
                        "owner": {"ingame_name": "LichSeller", "status": "ingame", "reputation": 9},
                        "item": {"element": "toxin", "damage": 55, "having_ephemera": True},
                    },
                ]

            _aliases = {"lich_items": {"赤毒布拉玛": "kuva_bramma"}}

        class _Host(MarketCommands, RivenCommands):
            def __init__(self, dual: bool):
                self.client = _FakeClient()
                self.page_size = 10
                self.cfg = {"riven_market_enabled": dual}

            def _can_send_actions(self, _event):
                return True

        ev = SimpleNamespace(get_platform_name=lambda: "webchat")

        async def _run():
            # 默认关闭 RM：只保留 WM 一口价，过滤纯竞价单
            rep_single = await _Host(False)._h_wr(parse("wr rubico -r"), ev, "pc")
            body_single = "\n".join(rep_single.lines)
            self.assertIn("WmSeller", body_single)
            self.assertNotIn("BidOnly", body_single)
            self.assertNotIn("Tenno Alpha", body_single)
            self.assertEqual(len(rep_single.whisper), 1)
            self.assertIn("WmSeller", rep_single.whisper[0])

            # 开启 RM 双站：RM 350p 游戏在线排在 WM 500p 前面
            rep_dual = await _Host(True)._h_wr(parse("wr rubico -r"), ev, "pc")
            body_dual = "\n".join(rep_dual.lines)
            self.assertIn("Tenno Alpha", body_dual)
            self.assertIn("WmSeller", body_dual)
            self.assertIn("RM", body_dual)
            self.assertIn("riven.market", rep_dual.whisper[0])

            # 玄骸过滤纯竞价单，支持 -r 密语与复制按钮
            rep_xh = await _Host(False)._h_xh(parse("xh 赤毒布拉玛 -r"), ev, "pc")
            body_xh = "\n".join(rep_xh.lines)
            self.assertIn("LichSeller", body_xh)
            self.assertNotIn("BidLich", body_xh)
            self.assertEqual(len(rep_xh.whisper), 1)
            self.assertIn("/w LichSeller Hi!", rep_xh.whisper[0])
            self.assertTrue(any(a.mode == "copy" for a in rep_xh.actions))

        asyncio.run(_run())

    def test_per_rank_trend_and_volume_bars(self):
        self.assertEqual(item_rank("膛线 等级0"), ("膛线", 0))
        self.assertEqual(item_rank("Serration rank=10"), ("Serration", 10))
        self.assertEqual(item_rank("Lith R1"), ("Lith R1", None))

        stats = {
            "h48": [
                {
                    "t": "2026-12-20T00:00:00Z",
                    "median": 10,
                    "avg": 10,
                    "min": 9,
                    "max": 12,
                    "volume": 5,
                    "rank": 0,
                },
                {
                    "t": "2026-12-20T02:00:00Z",
                    "median": 12,
                    "avg": 12,
                    "min": 11,
                    "max": 13,
                    "volume": 0,
                    "rank": 0,
                },
                {
                    "t": "2026-12-20T00:00:00Z",
                    "median": 80,
                    "avg": 80,
                    "min": 75,
                    "max": 85,
                    "volume": 20,
                    "rank": 10,
                },
                {
                    "t": "2026-12-20T01:00:00Z",
                    "median": 85,
                    "avg": 85,
                    "min": 80,
                    "max": 90,
                    "volume": 25,
                    "rank": 10,
                },
            ],
            "d90": [],
        }
        rep_auto = trend_reply("膛线", stats, api_client.WarframeClient.summarize_stats, None, "PC")
        self.assertIn("10 级", rep_auto.title)
        self.assertIn("等级0", "\n".join(rep_auto.lines))

        rep_r0 = trend_reply("膛线", stats, api_client.WarframeClient.summarize_stats, 0, "PC")
        self.assertIn("0 级", rep_r0.title)
        charts = [c for ln in rep_r0.lines if (c := render.parse_chart(ln))]
        self.assertEqual(len(charts), 1)
        # 00:00 -> 01:00(补缺) -> 02:00：共 3 个点，中间缺价为 None，成交量保留 0 vs None
        self.assertEqual(charts[0]["values"], [10.0, None, 12.0])
        self.assertEqual(charts[0]["volumes"], [5, None, 0])
        text_lines = render.chart_text_lines(charts[0])
        self.assertTrue(any("成交量" in ln for ln in text_lines))

        # 确认带成交量柱状图的奥罗金卡片可正常出图且高度增大
        with tempfile.TemporaryDirectory() as td:
            rr = render.ImageRenderer(cache_dir=Path(td))
            if rr.available:
                out = rr.render(rep_r0.title, rep_r0.lines, "PC")
                self.assertTrue(out and Path(out).exists())

    def test_riven_limits_and_sagek_prime_evidence(self):
        self.assertEqual(riven_rating.engine_stat_id("melee_damage", melee=False), "damage")
        self.assertEqual(riven_rating.engine_stat_id("melee_damage", melee=True), "melee_damage")
        self.assertEqual(
            riven_rating.engine_stat_id("damage_vs_grineer", melee=False), "damage_to_grineer"
        )
        ev_pos = riven_rating.physical_evidence("GrnOrokinPistol", positive=True)
        ev_neg = riven_rating.physical_evidence("GrnOrokinPistol", positive=False)
        self.assertTrue(ev_pos.get("impact_damage"))
        self.assertTrue(ev_neg.get("impact_damage"))
        bases = riven_limits.bases()
        self.assertIn("rifle", bases)
        self.assertIn("melee", bases)


if __name__ == "__main__":
    unittest.main()
