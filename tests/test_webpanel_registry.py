"""面板数据登记和有效数据账本的离线故障测试。"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import webpanel as panel  # noqa: E402
from host.panel import overview as panel_overview  # noqa: E402


class PanelRegistryTests(unittest.TestCase):
    def test_overview_and_about_expose_check_failures(self):
        with (
            patch.object(panel_overview, "freshness", return_value=[]),
            patch.object(panel.data_registry, "evaluate", side_effect=OSError("fixture")),
            patch.object(panel.data_registry, "ledger", side_effect=ValueError("fixture")),
            patch.object(panel.logger, "warning") as warning,
        ):
            overview = panel.WebPanel._overview_disk(Path("/tmp"))
            versions = panel.about_info()["data_versions"]
        self.assertEqual(overview["registry_error"], {"code": "check_failed", "reason": "OSError"})
        self.assertEqual(overview["ledger_error"], {"code": "check_failed", "reason": "ValueError"})
        self.assertEqual(overview["registry"][0]["status"], "invalid")
        self.assertEqual(overview["registry"][0]["diagnostic"], "OSError")
        self.assertTrue(overview["ledger"][0]["tracked"])
        self.assertEqual(overview["ledger"][0]["verdict"], "none")
        self.assertEqual(overview["ledger"][0]["run"]["diagnostic"], "ValueError")
        self.assertEqual(versions["registry_error"], overview["registry_error"])
        self.assertIsNone(versions["registry_total"])
        self.assertEqual(warning.call_count, 3)

    def test_successful_empty_ledger_has_no_check_error(self):
        with (
            patch.object(panel_overview, "freshness", return_value=[]),
            patch.object(panel.data_registry, "evaluate", return_value=[{"status": "ok"}]),
            patch.object(panel.data_registry, "ledger", return_value=[]),
        ):
            overview = panel.WebPanel._overview_disk(Path("/tmp"))
            versions = panel.about_info()["data_versions"]
        self.assertEqual(overview["registry"], [{"status": "ok"}])
        self.assertEqual(overview["ledger"], [])
        self.assertIsNone(overview["registry_error"])
        self.assertIsNone(overview["ledger_error"])
        self.assertIsNone(versions["registry_error"])
        self.assertEqual(versions["registry_total"], 1)


if __name__ == "__main__":
    unittest.main()
