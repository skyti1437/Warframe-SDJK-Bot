"""Offline regression checks for the 45.0.2 compatibility delta."""

import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _mod_sync_4502 as update  # noqa: E402
import build_mod_levels as stats  # noqa: E402
import build_mod_rules as rules  # noqa: E402


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode()


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = update.inputs()
        cls.records = json.loads(stats.OUT.read_bytes())

    def test_every_rank_from_source(self):
        count = 0
        for group in ("physical", "weapons"):
            for key, src in self.data[group].items():
                with self.subTest(key=key):
                    found = self.records["mods"][key]
                    self.assertEqual(src["uniqueName"], found["_source_unique_name"])
                    ranks = [
                        update._level(text, src, n, group == "physical")
                        for n, text in enumerate(src["levelStats"])
                    ]
                    self.assertEqual(len(ranks), found["max_rank"] + 1)
                    self.assertEqual(encode(ranks), encode(found["levels"]))
                    self.assertEqual(encode(ranks[-1]), encode(found["effects"]))
                    count += len(ranks)
        self.assertEqual(count, 367)

    def test_range_keeps_explicit_quarter_metre_precision(self):
        span = self.records["mods"]["caustic span"]["levels"]
        self.assertEqual(
            [x["conditional"][0] for x in span],
            ["+0.25 Range", "+0.5 Range", "+0.75 Range", "+1 Range"],
        )
        with self.assertRaises(ValueError):
            update._level(["+1 Range"], {"rangePerRank": 0.25}, 0, False)
        with self.assertRaises(ValueError):
            update._level(["+9% Unknown stat"], {}, 0, False)

    def test_pre_update_shape_discards_modified_ranks(self):
        local = copy.deepcopy(self.records)
        local["mods"]["accelerated blast"]["effects"]["physical"]["puncture"] = 9999
        local["mods"]["caustic span"]["levels"][0]["conditional"] = ["Untrusted"]
        before = update.prepare(local, self.data)
        self.assertEqual(len(before["mods"]), 439)
        self.assertNotIn("caustic span", before["mods"])
        self.assertEqual(before["mods"]["accelerated blast"]["effects"]["physical"], {})
        self.assertEqual(len(before["names"]), 727)
        local["mods"]["accelerated blast"]["_source_unique_name"] = "wrong"
        with self.assertRaises(ValueError):
            update.prepare(local, self.data)

    def test_tampered_source_never_overwrites_tables(self):
        before = [f.read_bytes() for f in (stats.OUT, rules.OUT)]
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "changed.json"
            bad.write_bytes(update.SOURCE.read_bytes() + b" ")
            with patch.object(update, "SOURCE", bad), self.assertRaises(ValueError):
                update.inputs()
        self.assertEqual(before, [f.read_bytes() for f in (stats.OUT, rules.OUT)])
        with self.assertRaises(ValueError):
            update.legacy_digest({"mods": {}})

    def test_family_symmetry(self):
        result = {}
        self.assertEqual(update.add_pairs(result, self.data), 2)
        self.assertEqual(len(result), 4)
        saved = json.loads(rules.OUT.read_bytes())
        for name, rule in result.items():
            (other,) = rule["incompatible_with"]
            self.assertEqual(rule, saved[name])
            self.assertEqual(result[other]["incompatible_with"], [name])
            self.assertEqual(result[other]["family"], rule["family"])
        with self.assertRaises(ValueError):
            update.add_pairs(result, self.data)


def verify_fixed_inputs(path):
    args = [path / k for k in ("de-export-20261025", "pep-513105d", "wiki-modules-20261026/mods")]
    original = json.loads(stats.OUT.read_bytes())
    inputs = update.inputs()
    prior = stats.build_base(*args, update.prepare(original, inputs))
    assert len(prior["mods"]) == 439
    assert hashlib.sha256(encode(prior)).hexdigest() == update.LEGACY_SHA256
    assert encode(stats.build(*args, prior)) == stats.OUT.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        legacy = Path(tmp) / "legacy.json"
        legacy.write_bytes(encode(prior))
        assert encode(rules.generate(*args, legacy)) == rules.OUT.read_bytes()
        for module, fixture, key in (
            (stats, original, "levels"),
            (rules, json.loads(rules.OUT.read_bytes()), "rules"),
        ):
            changed = copy.deepcopy(fixture)
            if key == "levels":
                changed["mods"]["caustic span"]["levels"][0]["conditional"] = ["+0.3 Range"]
            else:
                changed["gunslinger"]["incompatible_with"] = []
            target = Path(tmp) / (key + ".json")
            target.write_bytes(encode(changed))
            cmd = (
                "from pathlib import Path;import sys;"
                "sys.path.insert(0,sys.argv[1]);m=__import__(sys.argv[2]);"
                "m.OUT=Path(sys.argv[3]);sys.argv=['check',*sys.argv[4:]];raise SystemExit(m.main())"
            )
            check = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    cmd,
                    str(ROOT / "scripts"),
                    module.__name__,
                    str(target),
                    "--official",
                    str(args[0]),
                    "--pep",
                    str(args[1]),
                    "--wiki",
                    str(args[2]),
                    "--check",
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert check.returncode == 1 and "不一致" in check.stdout and not check.stderr, check
            assert target.read_bytes() == encode(changed)
    print("[PASS] Replayed pre-update scope and rejected altered levels and compatibility rules")


if __name__ == "__main__":
    if raw := os.environ.get("WF_BUILD_INPUTS"):
        verify_fixed_inputs(Path(raw))
    unittest.main(verbosity=2)
