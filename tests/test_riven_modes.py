# -*- coding: utf-8 -*-
"""紫卡多形态词条（主要/次要/大气/近战等）繁体中文展示与反查回归测试。"""

from contextlib import ExitStack
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import api_client, i18n, matching, riven_modes, riven_rating  # noqa: E402
from core.commands import riven  # noqa: E402


class RivenModeLabels(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(i18n.use_registry(i18n.riven_tc_registry(i18n.registry())))
        stack.enter_context(i18n.use_lang("tc"))

    def test_mode_name_resolves_to_the_same_family_entry_in_commands_and_lookup(self):
        raw = matching.riven_tc_names()
        labels = riven_modes.labels_tc()
        rows = [{"en": name} for name in matching.family_index_snapshot()[0] if " (" in name]
        self.assertGreaterEqual(len(rows), 30)
        self.assertEqual(set(labels), {row["en"] for row in rows})
        self.assertEqual(labels["Grattler (Atmosphere)"], "葛拉特勒（大氣）")
        self.assertEqual(labels["Dark Split-Sword (Dual Swords)"], "暗黑分合劍（雙劍）")
        self.assertEqual(labels["Dark Split-Sword (Heavy Blade)"], "暗黑分合劍（巨刃）")
        lookup = api_client.WarframeClient.__new__(api_client.WarframeClient)
        for row in rows:
            en = row["en"]
            with self.subTest(en=en):
                title = riven_rating.weapon_label(row)
                self.assertEqual(title, labels[en])
                self.assertEqual(riven._riven_query_name(title), en)
                self.assertIs(lookup._resolve_riven_from_table(title, rows), row)
                self.assertEqual(
                    list(riven._riven_filter_tokens([*title.split(), "crit"])), [title, "crit"]
                )
        self.assertNotIn("Gaze (Secondary)", raw)

    def test_rating_keeps_the_two_engine_ids_and_chamber_identity(self):
        for en, tc in (
            ("Gaze", "凝目"),
            ("Catchmoon", "捕月"),
            ("Rattleguts", "響膽"),
            ("Vermisplicer", "接蟲"),
            ("Sporelacer", "攙孢"),
            ("Tombfinger", "墓指"),
        ):
            with self.subTest(en=en):
                choices = riven_rating.match_weapon(tc)
                titles = {riven_rating.weapon_label(row) for row in choices}
                self.assertEqual(titles, {f"{tc}（主要）", f"{tc}（次要）"})
                self.assertEqual(len({row["engine_id"] for row in choices}), 2)
                for row in choices:
                    title = riven_rating.weapon_label(row)
                    self.assertEqual(riven_rating.match_weapon(title), (row,))
                    self.assertEqual(riven_rating.match_weapon(row["label"][1]), (row,))
                    with i18n.use_lang("en"):
                        self.assertEqual(riven_rating.weapon_label(row), row["label"][1])
                    with i18n.use_lang("zh"):
                        self.assertEqual(riven_rating.weapon_label(row), row["label"][0])

    def test_unknown_modes_and_non_weapon_names_are_not_invented(self):
        for term in ("接蟲（雙劍）", "目不轉睛（主要）", "凝目（未知）"):
            self.assertFalse(riven_modes.names_for_query(term))
        self.assertFalse(riven_modes.mode_label_tc("Gaze", ["", "Catchmoon (Primary)"]))
        self.assertFalse(riven_modes.mode_label_tc("Gaze (Unknown)"))
        self.assertEqual(riven_modes.names_for_query("接蟲(次要)"), ("Vermisplicer (Secondary)",))
        self.assertEqual(riven_modes.names_for_query("接蟲"), ("Vermisplicer",))
        self.assertEqual(riven_modes.names_for_query("樞議 重力奇點擬成槍"), ("Synoid Simulor",))


if __name__ == "__main__":
    unittest.main()
