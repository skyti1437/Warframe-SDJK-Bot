"""离线核对完整模拟和固定回放的成功回执。"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import damage_calc as dc  # noqa: E402
from core import damage_engine as de  # noqa: E402


class LegacySimulationTests(unittest.IsolatedAsyncioTestCase):
    async def test_bad_numeric_receipts(self):
        for field in ("dps", "kills"):
            for bad in (float("nan"), float("inf"), float("-inf"), -1, "garbage", True, None):
                with self.subTest(field=field, bad=bad):
                    result = {"ok": True, "dps": 100.0, "kills": 2, field: bad}
                    with patch.object(de, "_request", AsyncMock(return_value=result)):
                        with self.assertRaises(de.EngineError) as error:
                            await de._run_simulation({}, {})
                    self.assertEqual(error.exception.detail_code, f"invalid_simulation_{field}")

    async def test_rating_kill_counts(self):
        base = {"ok": True, "score": 0, "score_runs": [0, 0.5], "duration": 30}
        with patch.object(de, "_request", AsyncMock(return_value=base)):
            self.assertEqual(await de._run_simulation({}, {}), base)
        for field in ("score", "score_runs", "duration"):
            for bad in (float("nan"), float("inf"), -1, "?"):
                with self.subTest(field=field, bad=bad):
                    result = {**base, field: [0, bad] if field == "score_runs" else bad}
                    with patch.object(de, "_request", AsyncMock(return_value=result)):
                        with self.assertRaises(de.EngineError) as error:
                            await de._run_simulation({}, {})
                    self.assertEqual(error.exception.detail_code, f"invalid_simulation_{field}")

    async def test_command_rejects_bad_receipt_and_accepts_zero(self):
        weapon, _ = dc.find_weapon("Soma")
        spec, _ = dc.parse_args([])
        host = SimpleNamespace(cfg={"damage_engine_mode": "simulation"})
        for dps, valid in ((float("nan"), False), (0, True)):
            with self.subTest(dps=dps):
                result = {"ok": True, "dps": dps, "kills": 0}
                with patch.object(de, "_request", AsyncMock(return_value=result)):
                    lines, ok = await de.simulation_lines(host, weapon, spec, {})
                self.assertEqual(ok, valid)
                self.assertTrue(lines)


class FixedReplayTests(unittest.TestCase):
    def test_spread_setting_must_match(self):
        request = {
            "weapon": "/Weapon",
            "mods": [],
            "enemy": "/Enemy",
            "level": 100,
            "steelPath": False,
            "fireMode": 0,
            "windowSeconds": 30,
            "headshotChance": 0,
        }
        receipt = {
            "buildLabel": de.PORTABLE_DATA,
            "damageModel": "target",
            "selection": {"weapon": {"path": request["weapon"]}, "fireMode": 0},
            "loadoutValidation": {"assignments": []},
            "benchmarkTimeline": {
                "windowSeconds": 30,
                "windowDps": 0,
                "context": {"enemyPath": request["enemy"], "level": 100, "steelPath": False},
            },
        }
        for asked, returned, valid in (
            (True, True, True),
            (True, False, False),
            (True, None, False),
            (False, True, False),
            (False, False, True),
            (False, None, True),
            (None, True, False),
            (None, None, True),
            (False, 0, False),
        ):
            with self.subTest(asked=asked, returned=returned):
                request["scenario"] = {} if asked is None else {"modelSpread": asked}
                receipt["selection"]["scenario"] = (
                    {} if returned is None else {"modelSpread": returned}
                )
                if valid:
                    de.validate_fixed_replay(receipt, request)
                else:
                    with self.assertRaisesRegex(de.EngineError, "散布"):
                        de.validate_fixed_replay(receipt, request)
        request["scenario"] = {"modelSpread": False}
        receipt["selection"]["scenario"] = {"modelSpread": False}
        receipt["scenario"] = {"modelSpread": True}
        with self.assertRaisesRegex(de.EngineError, "散布"):
            de.validate_fixed_replay(receipt, request)


if __name__ == "__main__":
    unittest.main()
