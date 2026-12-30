"""Check the shared business modules with both UI implementations unavailable."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
# Host compatibility paths. Nothing in the business package may import them.
ADAPTERS = frozenset({"core.webpanel", "core.render", "core.loadout_compare", "core.fissure_view"})


def modules():
    return tuple(
        name
        for path in sorted((ROOT / "core").rglob("*.py"))
        if (
            name := ".".join(path.relative_to(ROOT).with_suffix("").parts).removesuffix(".__init__")
        )
        not in ADAPTERS
    )


class Boundary:
    def __init__(self):
        self.rejected = []

    def find_spec(self, fullname, path, target=None):
        prefix = fullname.partition(".")[0]
        if (
            fullname in ADAPTERS
            or prefix.startswith("ui_")
            or prefix in {"main", "presentation", "host"}
        ):
            self.rejected.append(fullname)
            raise ImportError("Presentation is not loaded in core-only mode")
        return None


def probe(first):
    def offline(event, args):
        if event == "socket.connect":
            raise RuntimeError("Network access in isolated core")

    sys.addaudithook(offline)
    guard = Boundary()
    sys.meta_path.insert(0, guard)
    sys.path.insert(0, str(ROOT))
    names = modules()
    assert first in names
    initial = importlib.import_module(first)
    assert Path(initial.__file__).resolve().is_relative_to(ROOT / "core")
    if first in ("core.collection", "core.plan_cards", "core.player_cards"):
        assert "core.commands.player" not in sys.modules
    # Look for cycles even when a particular entry path happens to work.
    if first == "core.collection":
        for name in names:
            item = importlib.import_module(name)
            assert Path(item.__file__).resolve().is_relative_to(ROOT / "core")
        from core import commands
        from core.commands.base import Reply
        from core.commands.player import PlayerCommands

        assert commands.Reply is Reply and commands.PlayerCommands is PlayerCommands
        assert len(commands.__all__) == 13
        for key in commands.__all__:
            assert key in dir(commands) and getattr(commands, key).__name__ == key
        assert not hasattr(commands, "UnknownDomain")
    if guard.rejected:
        raise AssertionError(f"UI dependency from {first}: {guard.rejected}")


def fresh_process(first):
    run = subprocess.run(
        [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--first", first],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=90,
    )
    if run.returncode:
        raise AssertionError(f"Import failed starting with {first}\n{run.stderr[-1800:]}")


class CoreBoundary(unittest.TestCase):
    def test_independent_entry_points(self):
        for name in (
            "core.collection",
            "core.plan_cards",
            "core.player_cards",
            "core.player_tools",
        ):
            with self.subTest(name=name):
                fresh_process(name)
        print(f"[PASS] {len(modules())} business modules, isolated from UI")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--first")
    p.add_argument("--each", action="store_true")
    args = p.parse_args()
    if args.first:
        probe(args.first)
    elif args.each:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(fresh_process, modules()))
        print(f"[PASS] {len(modules())} independent Python processes, one per entry module")
    else:
        unittest.main(argv=[sys.argv[0]])
