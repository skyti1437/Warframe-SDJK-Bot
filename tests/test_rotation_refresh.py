"""不访问外网。经过实际社区请求、校验、原子写入和四条轮换指令。"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import api_client as api, paths, rotation_refresh as policy  # noqa: E402
from core.commands.progress import ProgressCommands  # noqa: E402
from core.commands.rotations import RotationCommands  # noqa: E402
from core.parser import parse  # noqa: E402

NATA = "娜塔喀萨"
ACRI = "言录使"


def weekly(coin=50, revision=20, previous=False):
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=now.weekday() + (7 if previous else 0))).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return {
        "observed": start.date().isoformat(),
        "expiry": (start + timedelta(days=7)).isoformat(),
        "source": f"wiki《Natahgasa》当期 Wares（https://wiki.warframe.com/w/Natahgasa?oldid={revision}）",
        "items": [
            {
                "name": "荧尘储藏箱",
                "en": "Vosfor Cache",
                "badge_count": 5,
                "costs": [{"name": "通用羊水", "en": "Universal Amniotika", "qty": coin}],
            }
        ],
    }


def shop(cost=100, previous=False):
    doc = weekly(previous=previous)
    doc.pop("source")
    doc["items"] = [{"name": "赤毒", "qty": 10000, "price": cost}]
    return doc


def elements():
    now = datetime.now(timezone.utc)
    rot = json.loads((paths.PKG_DATA / "rotations.json").read_bytes())
    coda = rot["coda"]
    epoch = datetime.fromisoformat(coda["epoch"].replace("Z", "+00:00"))
    index = (
        coda.get("anchor_idx", 0) + (now - epoch) // timedelta(hours=coda.get("period_hours", 96))
    ) % 2
    stamp = now.isoformat()

    def build(items):
        return [dict(en=x["en"], cn=x["cn"], element="Heat", bonus=31.5) for x in items]

    return {
        "published_at": stamp,
        "tenet": {"snapshot": stamp, "items": build(rot["tenet"]["items"])},
        "coda": {
            "snapshot": stamp,
            "batch": coda["batch_label"][index],
            "items": build(coda["batches"][index]),
        },
    }


class Commands(RotationCommands, ProgressCommands):
    async def query(self, text, *, recheck=False):
        parsed = parse(text)
        parsed.recheck_rotation = recheck
        handler = {
            "acrichis": self._h_acrichis,
            "natahgasa": self._h_natahgasa,
            "tenet": self._h_rotation_tenet,
            "coda": self._h_rotation_coda,
        }[parsed.command]
        return await handler(parsed, None, "pc")


class RotationCases(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = paths.run_dir()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(paths.set_run_dir, self.saved)
        paths.set_run_dir(self.root)
        self.nata = self.root / api.NATAHGASA_WEEK_NAME
        self.acri = self.root / api.ACRITHIS_WEEK_NAME
        self.host = Commands()
        self.api = self.host.client = api.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(self.api.close)
        self.api.fetch_wiki_source = AsyncMock(side_effect=AssertionError("普通查询不得请求 Wiki"))
        self.api.wfhelper_valence = False
        self.calls = []
        self.responses = []
        self.enter = asyncio.Event()
        self.gate = asyncio.Event()
        self.gate.set()

        @asynccontextmanager
        async def stream(url, *args, **kw):
            self.calls.append(url)
            self.enter.set()
            await self.gate.wait()
            if not self.responses:
                raise httpx.ConnectTimeout("fixture disconnected")
            value = self.responses.pop(0)
            yield httpx.Response(
                200,
                request=httpx.Request("GET", url),
                stream=httpx.ByteStream(json.dumps(value, ensure_ascii=False).encode()),
            )

        self.api._source_stream = stream

    async def asyncTearDown(self):
        self.api.fetch_wiki_source.assert_not_awaited()

    async def test_first_use_and_corrections(self):
        self.responses = [weekly(), weekly(60, 21)]
        first = await self.host.query(NATA)
        self.assertIn("×50", str(first.lines))
        self.assertEqual(first.rotation_status, "updated")
        local = await self.host.query(NATA)
        self.assertEqual(local.rotation_status, "local")
        self.assertEqual(len(self.calls), 1)
        verified = await self.host.query(NATA, recheck=True)
        self.assertEqual(verified.rotation_status, "updated")
        self.assertIn("×60", str(verified.lines))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual((await self.host.query(NATA, recheck=True)).rotation_status, "cooldown")
        self.assertEqual(len(self.calls), 2)

    async def test_no_downgrade_from_older_or_conflicting_revision(self):
        self.responses = [weekly(), weekly(60, 19), weekly(70, 20), weekly(80, 21)]
        await self.host.query(NATA)
        checked = await self.host.query(NATA, recheck=True)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(checked.rotation_status, "updated")
        self.assertIn("×80", str(checked.lines))
        self.assertEqual(self.api._natahgasa_snapshot()["source"], weekly(80, 21)["source"])

    async def test_newer_revision_cannot_drop_a_product_or_price(self):
        complete = weekly()
        complete["items"].append(
            {"en": "Kuva", "name": "赤毒", "costs": [{"name": "代币", "qty": 100}]}
        )
        complete["items"][0]["costs"].append({"name": "代币", "qty": 200})
        partial = weekly(70, 22)
        partial["items"].append(complete["items"][1])
        self.responses = [complete, weekly(60, 21), partial, complete]
        await self.host.query(NATA)
        before = self.nata.read_bytes()
        checked = await self.host.query(NATA, recheck=True)
        self.assertEqual(checked.rotation_status, "fresh")
        self.assertEqual(self.nata.read_bytes(), before)

    async def test_valid_cache_recheck_and_no_write_when_identical(self):
        self.responses = [weekly(), weekly(), weekly(), weekly()]
        await self.host.query(NATA)
        before = self.nata.stat().st_mtime_ns
        with patch.object(policy, "RECHECK_INTERVAL", 0):
            result = await self.host.query(NATA)
        self.assertEqual(result.rotation_status, "fresh")
        self.assertGreater(len(self.calls), 1)
        self.assertEqual(before, self.nata.stat().st_mtime_ns)

    async def test_expired_then_malformed_then_fresh(self):
        self.responses = [weekly(30, previous=True), weekly(0), weekly(99)]
        result = await self.host.query(NATA)
        self.assertEqual(self.calls, list(api.COMMUNITY_NATAHGASA_URLS))
        self.assertIn("×99", str(result.lines))
        self.assertEqual(json.loads(self.nata.read_bytes())["observed"], weekly()["observed"])

    async def test_expired_acrithis_does_not_mask_fresh_mirror(self):
        self.responses = [shop(45, previous=True), shop(0), shop(70)]
        result = await self.host.query(ACRI)
        self.assertEqual(result.rotation_status, "updated")
        self.assertEqual(self.calls, list(api.COMMUNITY_ACRITHIS_URLS))
        self.assertEqual(json.loads(self.acri.read_bytes())["items"][0]["price"], 70)
        self.assertEqual((await self.host.query(ACRI)).rotation_status, "local")
        self.responses = [shop(75)]
        self.assertEqual((await self.host.query(ACRI, recheck=True)).rotation_status, "updated")
        self.assertEqual(json.loads(self.acri.read_bytes())["items"][0]["price"], 75)

    async def test_disk_compatibility_and_remote_audit_have_distinct_keys(self):
        self.responses = [shop(75)]
        self.assertEqual((await self.host.query(ACRI)).rotation_status, "updated")
        self.assertTrue((self.root / "de/acrichis_week.json").is_file())
        self.assertFalse((self.root / "de/acrithis_week.json").exists())
        self.assertEqual(self.api.community_log["acrithis_week.json"]["result"], "adopted")
        self.assertNotIn("acrichis_week.json", self.api.community_log)
        self.api._forget_rotation_http("acrichis")
        self.assertIsNone(await self.api.cache.get("community:acrithis_week.json"))

    async def test_both_stores_tolerate_corrupt_local_metadata(self):
        for path in (self.acri, self.nata):
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text('{"_en_catalog": "broken", "items": 1}', encoding="utf-8")
        self.responses = [shop(), weekly()]
        for route, path in ((ACRI, self.acri), (NATA, self.nata)):
            self.assertEqual((await self.host.query(route)).rotation_status, "updated")
            self.assertIsInstance(json.loads(path.read_bytes())["_en_catalog"], dict)
        before = datetime(2026, 12, 28, 7, 59, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(self.api.natahgasa_next_reset(before), "2026-12-28T00:00:00+00:00")
        self.assertEqual(
            self.api.natahgasa_next_reset(before + timedelta(minutes=1)),
            "2027-01-04T00:00:00+00:00",
        )

    async def test_combined_valence_and_force(self):
        document = elements()
        self.responses = [document]
        replies = await asyncio.gather(*(self.host.query(c) for c in ["信条", "终幕"] * 10))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(all("31.5%" in str(r.lines) for r in replies), str(replies[0].lines)[:100])
        self.assertEqual((await self.host.query("终幕")).rotation_status, "local")
        self.responses = [document] * 4
        self.assertEqual((await self.host.query("信条", recheck=True)).rotation_status, "fresh")
        self.assertGreater(len(self.calls), 1)

    async def test_one_refresh_survives_a_bad_first_mirror(self):
        from urllib.parse import urlsplit

        # 同时查询两种武器。第一镜像返回不完整的货单，第二镜像提供当前完整快照。
        self.responses = [{"tenet": {}}, elements()]
        with patch.object(self.api, "refresh_valence", wraps=self.api.refresh_valence) as refresh:
            replies = await asyncio.gather(*(self.host.query(c) for c in ["信条", "终幕"] * 10))
            refresh.assert_awaited_once_with(community_only=True, force=False)
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(len({urlsplit(u).hostname for u in self.calls}), 2)
            self.assertTrue(all("31.5%" in str(r.lines) for r in replies))
            for word in ("信条", "终幕"):
                self.assertEqual((await self.host.query(word)).rotation_status, "local")
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(refresh.await_count, 1)

    async def test_no_future_promotion_after_failure(self):
        self.nata.parent.mkdir(parents=True, exist_ok=True)
        prior = json.dumps(weekly(30, previous=True)).encode()
        self.nata.write_bytes(prior)
        self.responses = [weekly(0)] * 3
        reply = await self.host.query(NATA)
        self.assertIn("上期", reply.title)
        self.assertEqual(self.nata.read_bytes(), prior)
        self.assertNotIn(reply.rotation_status, ("fresh", "updated"))
        count = len(self.calls)
        self.assertEqual((await self.host.query(NATA)).rotation_status, "cooldown")
        self.assertEqual(len(self.calls), count)
        self.api._community_generation += 1
        self.responses = [weekly()]
        self.assertEqual((await self.host.query(NATA)).rotation_status, "updated")

    async def test_singleflight_cancel_and_renewal(self):
        self.gate.clear()
        self.responses = [weekly()]
        first = asyncio.create_task(self.host.query(NATA))
        await asyncio.wait_for(self.enter.wait(), 1)
        others = [asyncio.create_task(self.host.query(NATA)) for _ in range(64)]
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        self.gate.set()
        result = await asyncio.gather(*others)
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(all("×50" in str(r.lines) for r in result))
        self.assertFalse(self.api.rotation_refresh.jobs)

    async def test_timeout_does_not_cancel_pending_delivery(self):
        self.gate.clear()
        self.responses = [weekly()]
        with patch.object(policy, "FIRST_WAIT", 0.02):
            pending = await self.host.query(NATA)
        self.assertEqual(pending.rotation_status, "pending")
        self.assertFalse(self.nata.exists())
        self.gate.set()
        again = await self.host.query(NATA)
        self.assertIn("×50", str(again.lines))
        self.assertEqual(len(self.calls), 1)

    async def test_close_and_late_generation(self):
        self.gate.clear()
        self.responses = [weekly()]
        task = asyncio.create_task(self.host.query(NATA))
        await asyncio.wait_for(self.enter.wait(), 1)
        self.api._community_generation += 1
        self.gate.set()
        self.assertEqual((await task).rotation_status, "failed")
        self.assertFalse(self.nata.exists())
        self.enter.clear()
        self.gate.clear()
        waiter = asyncio.create_task(self.host.query(NATA))
        await asyncio.wait_for(self.enter.wait(), 1)
        await self.api.close()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.assertFalse(self.api.rotation_refresh.jobs)
        self.assertFalse(self.nata.exists())

    async def test_source_unavailable_and_manual_recovery(self):
        cold = await self.host.query(NATA)
        self.assertIn("等待本周更新", cold.title)
        self.assertEqual(cold.rotation_status, "failed")
        self.assertFalse(self.nata.exists())
        self.responses = [weekly()]
        manual = await self.host.query(NATA + " 刷新")
        self.assertIn("×50", str(manual.lines))
        count = len(self.calls)
        again = await self.host.query(NATA + " 刷新")
        self.assertEqual(len(self.calls), count)
        self.assertIn("分钟", again.lines[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
