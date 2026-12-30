"""Source lineage, stale data and failover regression tests. No network required."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import api_client as api, rotation_snapshots as checks, source_status as status, webpanel

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
STAMP = int(NOW.timestamp())
CURRENT = "2026-12-28T00:00:00Z"


def entry(name="Example", bonus=37.4):
    return {"en": name, "element": "Cold", "bonus": bonus}


def catalog():
    return {
        "tenet": {"items": [entry("T")]},
        "coda": {
            "epoch": NOW.isoformat(),
            "period_hours": 96,
            "anchor_idx": 0,
            "batch_label": ["A", "B"],
            "batches": [[entry("X")], [entry("Y")]],
        },
    }


def report(payload):
    return checks.parse_community_valence(
        {
            "published_at": NOW.isoformat(),
            "tenet": {"items": payload},
            "coda": {"batch": "A", "items": [entry("X")]},
        }
    )


class Validation(unittest.TestCase):
    def test_ranges_duplicates_and_unsafe_values(self):
        for v in (
            0.6,
            True,
            24.9999,
            60.0001,
            float("nan"),
            float("inf"),
            -25,
            10**2000,
            None,
            "44",
        ):
            with self.assertRaises(ValueError):
                report([entry(bonus=v)])
        for v in (25, 26.1365, 60):
            self.assertEqual(report([entry(bonus=v)])["tenet"]["Example"][1], v)
        for items in ([entry("T"), entry("t")], [entry() | {"element": "invalid"}], [entry(" X")]):
            with self.assertRaises(ValueError):
                report(items)
        with self.assertRaises(ValueError):
            checks.parse_wfhelper_valence(
                {
                    "ok": True,
                    **{
                        k: {"batch": "A", "items": [{**entry(), "name": "Name"}]}
                        for k in ("tenet", "coda", "codaNext")
                    },
                }
            )

    def test_matching_identity_and_half_open_rotation(self):
        current = report([entry("T")])
        checks.verify_lineup(current, catalog(), NOW)
        checks.verify_lineup(current, catalog(), NOW + timedelta(hours=96, microseconds=-1))
        for value in (report([entry("U")]), current | {"coda_batch": "B"}, current | {"coda": {}}):
            with self.assertRaises(ValueError):
                checks.verify_lineup(value, catalog(), NOW)
        with self.assertRaises(ValueError):
            checks.verify_lineup(current, catalog(), NOW + timedelta(hours=96))
        checks.verify_lineup(
            current | {"coda_batch": "B", "coda": {"Y": ("Heat", 36.0)}},
            catalog(),
            NOW + timedelta(hours=96),
        )

    def test_z_and_offsets(self):
        self.assertFalse(checks.community_valence_newer(CURRENT, "2026-12-28T08:00:00+08:00"))
        self.assertTrue(checks.community_valence_newer(CURRENT, NOW.isoformat()))
        self.assertFalse(checks.community_valence_newer("2026-12-28T00:00:00", ""))
        self.assertTrue(checks.community_valence_newer(CURRENT, "never"))
        section = {"epoch": CURRENT, "period_hours": 96, "valence_snapshot": CURRENT}
        self.assertFalse(api.WarframeClient.valence_is_stale(section, NOW + timedelta(hours=12)))
        self.assertTrue(api.WarframeClient.valence_is_stale(section, NOW + timedelta(hours=108)))

    def test_weekly_timezone_and_rollover(self):
        row = {"name": "Kuva", "costs": [{"name": "Token", "qty": 1}]}
        week = {"expiry": CURRENT, "observed": "December, 21st", "items": [row]}
        for hours in (-12, 0, 8, 14):
            local = NOW.astimezone(timezone(timedelta(hours=hours)))
            self.assertTrue(checks.community_natahgasa_ok(week, local)[0])
            self.assertFalse(checks.community_natahgasa_ok(week, local + timedelta(hours=12))[0])
        self.assertFalse(
            checks.community_natahgasa_ok(week | {"expiry": "2027-01-18T00:00:00Z"}, NOW)[0]
        )
        self.assertFalse(
            checks.natahgasa_items_ok([row | {"weekly_limit": 1, "personal_remaining": 2}])[0]
        )
        self.assertTrue(
            checks.community_natahgasa_ok(
                week | {"observed": "December 28th", "expiry": "2027-01-04T00:00:00Z"},
                datetime(2027, 1, 1, tzinfo=timezone.utc),
            )[0]
        )
        for name in ("Kuva\nspoof", "⟦g⟧Kuva", "\u202eSpoof", [], None):
            self.assertFalse(checks.natahgasa_items_ok([row | {"name": name}])[0])

    def test_overview_and_card_agree_even_with_future_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            f = folder / api.ACRITHIS_WEEK_NAME
            f.parent.mkdir(exist_ok=True, parents=True)
            for observed, items in (
                ("2026-12-14", [{"name": "Kuva", "price": 1}]),
                ("2026-12-21", []),
                ("2026-12-21", [{"name": "Kuva", "price": 1}]),
            ):
                body = {
                    "expiry": CURRENT,
                    "observed": observed,
                    "items": items,
                    "channel": "bot-data",
                    "source": "wiki",
                }
                f.write_text(json.dumps(body))
                rows = webpanel.freshness(NOW, run_dir=folder)
                row = next(x for x in rows if x["label_key"] == "freshness.item.acrithis")
                self.assertEqual(row["status"] == "ok", checks.community_acrithis_ok(body, NOW)[0])
                self.assertEqual(
                    row["provenance"], {"origin": "wiki", "via": "bot-data", "key": "acrithis"}
                )

    def test_direct_wiki_and_invalid_records_remain_visible(self):
        for enabled in (False, True):
            info = status.summary(SimpleNamespace(flare_enabled=enabled))
            self.assertTrue(info["wiki"])
            self.assertIs(info["wiki_proxy"], enabled)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "rotations.json"
            source.write_text(
                json.dumps({"coda": [], "tenet": {"epoch": ["sensitive-raw-field"]}}),
                encoding="utf-8",
            )
            rows = webpanel.freshness(NOW, run_dir=folder)
            self.assertEqual({r["provenance"]["key"] for r in rows}, status.ORIGINS.keys())
            suspects = [r for r in rows if r["provenance"]["key"] in ("tenet", "coda")]
            self.assertEqual(len(suspects), 2)
            for row in suspects:
                self.assertEqual(row["status"], "warn")
                self.assertEqual(row["provenance"]["origin"], "wiki")
                self.assertEqual(row["provenance"]["via"], "unknown")
                self.assertNotIn("sensitive-raw-field", json.dumps(row))

    def test_world_time_boundaries_and_redaction(self):
        with patch("time.time", return_value=STAMP):
            for seconds, valid in (
                (-601, False),
                (-600, False),
                (-599, True),
                (120, True),
                (121, False),
            ):
                bundle = {
                    "timestamp": STAMP + seconds,
                    "fissures": [],
                    "sortie": {},
                    "nightwave": {},
                    "voidTrader": {},
                    "constructionProgress": {},
                    "_source": "do-not-echo",
                }
                receipt = status.WorldReceipt.read(bundle, "community", fallback=True, reused=True)
                self.assertEqual(valid, receipt.summary(STAMP)["status"] == "ok")
                self.assertNotIn("do-not-echo", json.dumps(receipt.summary(STAMP)))
                for validator, value in (
                    (api.WarframeClient._validate_de_ws, {"Time": STAMP + seconds, "Events": []}),
                    (api.WarframeClient._validate_community_ws, bundle),
                ):
                    if valid:
                        validator(value)
                    else:
                        with self.assertRaises(api.WarframeAPIError):
                            validator(value)
        self.assertEqual(status.summary(SimpleNamespace())["last"]["status"], "unknown")


class Failover(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = api.WarframeClient(wfhelper_valence=True)
        self.addAsyncCleanup(self.client.close)

    async def test_bad_primary_does_not_block_a_valid_second_source(self):
        helper = {"tenet": {"T": ("Cold", 32)}, "coda": {"A": {"X": ("Cold", 33)}, "B": {}}}
        self.client._wfhelper_valence_parsed = AsyncMock(return_value=helper)
        self.client._community_valence_parsed = AsyncMock(return_value=report([entry("T")]))
        used, parsed = await self.client._valence_fallback(catalog())
        self.assertEqual(used, "community")
        self.assertEqual(parsed["coda"], {"X": ("Cold", 37.4)})
        helper["coda"]["B"]["Y"] = ("Heat", 36)
        used, parsed = await self.client._valence_fallback(catalog())
        self.assertEqual(used, "wfhelper")
        self.assertEqual(self.client._community_valence_parsed.await_count, 1)

    async def test_private_urls_never_enter_receipts(self):
        self.client._de_worldstate_urls = lambda: [
            "https://private.invalid/test",
            api.DEFAULT_DE_WORLDSTATE,
        ]
        self.client._de_bundle = AsyncMock(
            side_effect=[
                api._DEWorldstateRejected("local-fixture"),
                {"timestamp": STAMP, "_failed": ["fissures"]},
            ]
        )
        await self.client.today_bundle("pc")
        evidence = status.summary(self.client, STAMP)
        self.assertNotIn("private.invalid", json.dumps(evidence))
        self.assertTrue(evidence["last"]["fallback"])
        self.assertEqual(evidence["last"]["sections_failed"], 1)
        self.assertEqual(evidence["last"]["status"], "partial")
        self.assertEqual(status.summary(self.client, STAMP + 600)["last"]["status"], "stale")
        self.assertEqual(self.client._de_bundle.await_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
