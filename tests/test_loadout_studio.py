# -*- coding: utf-8 -*-
"""配卡对比升级、元素加成回响与共享伤害引擎协议测试。"""

from __future__ import annotations

import edition
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import (  # noqa: E402
    damage_engine as de,
    engine_scope,
    i18n,
    loadout_compare,
    progenitor_replay,
    studio_formation,
    studio_rivens,
)


class EngineScopeTests(unittest.TestCase):
    def test_verified_model_and_capability_ladder(self):
        rel = {"buildLabel": "45.0.2", "engineFingerprint": engine_scope.RELEASE_FINGERPRINT}
        self.assertEqual(engine_scope.verified_model(rel), engine_scope.RELEASE_FINGERPRINT)
        self.assertFalse(engine_scope.measured(rel))
        self.assertFalse(engine_scope.formation_option(rel))

        latest = {"buildLabel": "45.0.2", "engineFingerprint": engine_scope.CHARGE_AIM_FINGERPRINT}
        self.assertTrue(engine_scope.measured(latest))
        self.assertTrue(engine_scope.tick_option(latest))
        self.assertTrue(engine_scope.radial_option(latest))
        self.assertTrue(engine_scope.wfsim_rules(latest))
        self.assertTrue(engine_scope.formation_option(latest))
        self.assertTrue(engine_scope.contact_option(latest))
        self.assertTrue(engine_scope.mixed_option(latest))
        self.assertTrue(engine_scope.pool_option(latest))
        self.assertTrue(engine_scope.charge_aim_option(latest))

        unknown = {"buildLabel": "99.0.0", "engineFingerprint": engine_scope.CHARGE_AIM_FINGERPRINT}
        self.assertIsNone(engine_scope.verified_model(unknown))

    def test_cast_notice_blocks_release_and_explains_measured(self):
        atlas = "/Lotus/Powersuits/Brawler/AtlasPunchWeapon"
        rel = {"buildLabel": "45.0.2", "engineFingerprint": engine_scope.RELEASE_FINGERPRINT}
        measured = {"buildLabel": "45.0.2", "engineFingerprint": engine_scope.MEASURED_FINGERPRINT}

        blocked = engine_scope.cast_notice(atlas, 0, "zh", rel)
        self.assertIsNotNone(blocked)
        self.assertTrue(blocked["blocked"])

        note_zh = engine_scope.cast_notice(atlas, 0, "zh", measured)
        note_en = engine_scope.cast_notice(atlas, 0, "en", measured)
        self.assertFalse(note_zh["blocked"])
        self.assertIn("350", note_zh["text"])
        self.assertIn("350 Impact", note_en["text"])
        self.assertIsNone(engine_scope.cast_notice(atlas, 1, "zh", measured))

    def test_tick_breakdown_validates_dot_numbers(self):
        receipt = {
            "benchmarkTimeline": {
                "directWindow": 12000.0,
                "dotByType": {
                    "DT_FIRE": 3500.0,
                    "DT_POISON": 0.0,
                    "DT_CINEMATIC": 1800.0,
                    "DT_ELECTRICITY": 400.0,
                    "DT_GAS": 0.0,
                },
            }
        }
        out = engine_scope.tick_breakdown(receipt, radial=True)
        self.assertEqual(out["direct"], 12000.0)
        self.assertEqual(out["heat"], 3500.0)
        self.assertEqual(out["electric"], 400.0)

        with self.assertRaises(ValueError):
            engine_scope.tick_breakdown(
                {"benchmarkTimeline": {"directWindow": -1, "dotByType": {}}}
            )


class ProgenitorReplayTests(unittest.TestCase):
    def test_bonus_words_normalizes_explicit_progenitor_inputs(self):
        self.assertEqual(
            progenitor_replay.bonus_words(["赤毒布拉玛", "赤毒火焰60%", "膛线"]),
            ["赤毒布拉玛", "回响火60", "膛线"],
        )
        self.assertEqual(
            progenitor_replay.bonus_words(["信条弧电离子枪", "加成", "磁力", "55%"]),
            ["信条弧电离子枪", "回响磁力55"],
        )
        self.assertEqual(
            progenitor_replay.bonus_words(["终幕武器", "终幕毒素48"]),
            ["终幕武器", "回响毒48"],
        )

    def test_uses_bonus_and_verify_bonus(self):
        self.assertTrue(progenitor_replay.uses_bonus({"name": "Kuva Bramma"}, {}))
        self.assertTrue(progenitor_replay.uses_bonus({"name": "Tenet Arca Plasmor"}, {}))
        self.assertTrue(progenitor_replay.uses_bonus({"name": "Coda Torxica"}, {}))
        self.assertFalse(progenitor_replay.uses_bonus({"name": "Braton Prime"}, {}))
        self.assertTrue(
            progenitor_replay.uses_bonus({"name": "Braton Prime"}, {"lich_bonus": {"pct": 60}})
        )

        req = {"innateElement": "DT_FIRE", "innateElementValue": 0.6}
        progenitor_replay.verify_bonus(
            {"innateElement": {"damageType": "DT_FIRE", "value": 0.6}}, req
        )
        with self.assertRaises(de.EngineError):
            progenitor_replay.verify_bonus(
                {"innateElement": {"damageType": "DT_POISON", "value": 0.6}}, req
            )

    def test_bonus_line_multilingual(self):
        req = {"innateElement": "DT_FIRE", "innateElementValue": 0.6}
        with i18n.use_lang("zh"):
            line_zh = progenitor_replay.bonus_line(req, {"element": "heat", "pct": 60})
            self.assertIn("火焰 +60%", line_zh)
        with i18n.use_lang("en"):
            line_en = progenitor_replay.bonus_line(req, {"pct": 60})
            self.assertIn("Heat +60%", line_en)
            self.assertIn("default element", line_en)


class LoadoutCompareAndStudioTests(unittest.TestCase):
    def test_view_spec_keeps_main_plugin_action_prefix(self):
        self.assertEqual(loadout_compare.VIEW_SPEC["name"], "loadout-compare")
        for action in loadout_compare.VIEW_SPEC["actions"]:
            self.assertTrue(action.startswith(f"{edition.PLUGIN_ID}:loadout_"))

    def test_slots_rejects_same_mod_family_across_slots(self):
        catalog = {
            "/Mods/Serration": {"name": "膛线", "maxRank": 10, "family": "Serration"},
            "/Mods/AmalgamSerration": {"name": "融合膛线", "maxRank": 10, "family": "Serration"},
            "/Mods/SplitChamber": {"name": "分裂膛室", "maxRank": 5},
        }
        valid = loadout_compare._slots(
            [
                {"slot": 0, "path": "/Mods/Serration", "rank": 10},
                {"slot": 1, "path": "/Mods/SplitChamber", "rank": 5},
            ],
            catalog,
        )
        self.assertEqual(len(valid), 2)
        with self.assertRaises(ValueError):
            loadout_compare._slots(
                [
                    {"slot": 0, "path": "/Mods/Serration", "rank": 10},
                    {"slot": 1, "path": "/Mods/AmalgamSerration", "rank": 10},
                ],
                catalog,
            )

    def test_weapon_panel_projects_motovore_wheel_and_rejects_bad_sum(self):
        engine = {"buildLabel": "45.0.2", "engineFingerprint": engine_scope.MIXED_FINGERPRINT}
        receipt = {
            "selection": {"weapon": {"path": engine_scope.MOTOVORE}},
            "moddedStats": {
                "totalDamage": 300.0,
                "perProjectileDamage": 300.0,
                "critChance": 0.35,
                "critMultiplier": 2.4,
                "statusChance": 0.25,
                "fireRate": 1.1,
                "multishot": 1.0,
                "physicalWheel": "DT_IMPACT",
                "damageTypes": {"DT_IMPACT": 200.0, "DT_SLASH": 100.0},
            },
        }
        panel = loadout_compare._weapon_panel(receipt, engine)
        self.assertIsNotNone(panel)
        self.assertEqual(panel["physicalWheel"], "DT_IMPACT")

        bad = json.loads(json.dumps(receipt))
        bad["moddedStats"]["damageTypes"]["DT_SLASH"] = 50.0
        self.assertIsNone(loadout_compare._weapon_panel(bad, engine))

    def test_studio_rivens_labels_and_data_tables(self):
        with i18n.use_lang("zh"):
            labels = studio_rivens.labels()
            self.assertIsInstance(labels, dict)
            self.assertGreater(len(labels), 10)
        effects = json.loads((ROOT / "core/studio_effects.json").read_text(encoding="utf-8"))
        names = json.loads((ROOT / "core/studio_names.json").read_text(encoding="utf-8"))
        self.assertTrue(effects)
        self.assertTrue(names)
        self.assertIsNotNone(studio_formation)


if __name__ == "__main__":
    unittest.main()
