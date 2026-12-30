"""取数层不依赖卡片。保留原调用表，所有来源共享同一会话。"""

from __future__ import annotations

import ast
from graphlib import TopologicalSorter
import inspect
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import api_client as api  # noqa: E402
from core.sources import endpoints, network, errors  # noqa: E402
from core import source_network  # noqa: E402
from urllib.parse import urlsplit  # noqa: E402


def module_dependencies(package, forbidden):
    sources = ROOT / package
    units = {p.stem: p for p in sources.glob("*.py") if p.stem != "__init__"}
    graph = {k: set() for k in units}
    for name, path in units.items():
        tree = ast.parse(path.read_bytes(), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            # 也检查函数内导入，不能用延迟导入绕过边界。
            names = {part for alias in node.names for part in alias.name.split(".")}
            if isinstance(node, ast.ImportFrom):
                names.update((node.module or "").split("."))
                if node.level == 1:
                    graph[name].update({node.module} if node.module else names & units.keys())
            invalid = names & forbidden
            if invalid or "*" in names:
                raise AssertionError((path.name, node.lineno, ast.unparse(node)))
    return graph


class SourceBoundaries(unittest.TestCase):
    def test_source_graph(self):
        presentation = {"main", "host", "presentation", "ui_modern", "ui_orokin"}
        fetch = {"api_client", "sources"}
        output = {"formatters", "formatting"}
        cases = {
            "core/sources": (
                {"http", "worldstate", "warframestat", "wiki", "market", "community"},
                {"api_client"} | output,
            ),
            "core/worldstate": (
                {"tables", "tiers", "nodes", "bundle", "community"},
                {"de_worldstate"} | output | fetch,
            ),
            "core/notifications": (
                {"batch", "dispatch", "missions", "cycles", "bounties", "rules"},
                {"push", "commands", "api_client"},
            ),
            "core/formatting": (
                {"relics", "cycles", "bounties", "fissures", "market"},
                {"formatters", "api_client"},
            ),
        }
        for package, (required, forbidden) in cases.items():
            with self.subTest(package=package):
                graph = module_dependencies(package, presentation | forbidden)
                self.assertLessEqual(required, graph.keys())
                self.assertEqual(set(TopologicalSorter(graph).static_order()), set(graph))

    def test_message_catalogs_are_unique_and_included(self):
        from core import messages, ui_messages

        found = {}
        for path in sorted((ROOT / "core/messages").glob("*.py")):
            if path.stem == "__init__":
                continue
            tree = ast.parse(path.read_bytes())
            build = next(
                n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "messages"
            )
            data = build.body[-1].value
            self.assertIsInstance(data, ast.Dict, path)
            entries = ast.literal_eval(data)
            self.assertEqual(len(entries), len(data.keys), path)
            self.assertFalse(found.keys() & entries.keys(), path)
            found.update(entries)
        self.assertEqual(found, ui_messages._MESSAGES)
        self.assertFalse(found.keys() & ui_messages._BUILTIN_MESSAGES.keys())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            messages._merge((lambda: {"key": ("A", "B")}, lambda: {"key": ("C", "D")}))

    def test_panel_features_cannot_override_other_handlers(self):
        from host.webpanel import WebPanel

        graph = module_dependencies("host/panel", {"webpanel", "main"})
        self.assertTrue({"sources", "subscriptions", "theme", "fonts", "runtime"} <= graph.keys())
        self.assertEqual(set(TopologicalSorter(graph).static_order()), set(graph))
        owners = {}
        for cls in WebPanel.__mro__[:-1]:
            for key, value in vars(cls).items():
                if key.startswith("__") or not (
                    callable(value) or isinstance(value, (classmethod, staticmethod, property))
                ):
                    continue
                self.assertNotIn(key, owners, (key, owners.get(key), cls.__name__))
                owners[key] = cls.__name__
        panel = WebPanel(None, "fixture")
        routes = panel.routes()
        self.assertEqual(len(routes), len({path for path, *_ in routes}))
        for route, handler, verbs, _ in routes:
            self.assertEqual(route, "/fixture/" + handler.__name__)
            self.assertTrue(inspect.iscoroutinefunction(handler), route)
            self.assertIn(verbs, (["GET"], ["POST"]))

    def test_rotation_checks_use_one_instant(self):
        from unittest.mock import Mock

        client = object.__new__(api.WarframeClient)
        section = {"epoch": "2026-01-01T00:00:00Z"}
        client._load_json_file = Mock(return_value={"tenet": section})
        client.valence_data_complete = Mock(return_value=True)
        client.valence_is_stale = Mock(return_value=False)
        client.valence_values_stale = Mock(return_value=False)
        self.assertTrue(client._rotation_fresh("tenet"))
        stamp = client.valence_data_complete.call_args.args[1]
        self.assertIsNotNone(stamp.tzinfo)
        self.assertIs(stamp, client.valence_is_stale.call_args.args[1])
        self.assertIs(stamp, client.valence_values_stale.call_args.args[1])

    def test_legacy_weapon_rows_do_not_loosen_source_rules(self):
        from core.rotation_snapshots import valid_stat, weapon_valence

        self.assertEqual(
            weapon_valence({"element": "magnetic", "bonus": "28.7"}), ("magnetic", 28.7)
        )
        self.assertFalse(valid_stat("magnetic", "28.7"))
        for value in ("NaN", "inf", True, -30, 24.99, 60.01):
            self.assertIsNone(weapon_valence({"element": "Heat", "bonus": value}))
        self.assertIsNone(weapon_valence({"element": "unknown", "bonus": 50}))

    def test_reentrant_snapshots_keep_their_own_failures(self):
        from core.worldstate import bundle

        now = 1800000000000
        inner = []
        parse_alerts = bundle._parse_alerts

        def alerts(raw, *args):
            if raw.get("inner"):
                raise ValueError("inner alert failure")
            inner.append(bundle.parse_worldstate({"inner": True}, now))
            return parse_alerts(raw, *args)

        def fissures(raw):
            if not raw.get("inner"):
                raise ValueError("outer fissure failure")
            return []

        with (
            patch.object(bundle, "_parse_alerts", side_effect=alerts),
            patch.object(bundle, "_parse_fissures", side_effect=fissures),
            patch.object(bundle.logger, "warning") as warning,
        ):
            outer = bundle.parse_worldstate({}, now)
        self.assertEqual(outer["_failed"], ["fissures"])
        self.assertEqual(inner[0]["_failed"], ["alerts"])
        self.assertEqual(outer["fissures"], [])
        self.assertEqual(inner[0]["alerts"], [])
        self.assertEqual(warning.call_count, 2)
        self.assertEqual(bundle.parse_worldstate({}, now)["_failed"], [])

    def test_cycle_failure_only_invalidates_its_dependents(self):
        from core.worldstate import bundle

        with (
            patch.object(bundle, "cetus_cycle", side_effect=ValueError("fixture")),
            patch.object(bundle.logger, "warning"),
        ):
            snapshot = bundle.parse_worldstate({}, 1800000000000)
        self.assertEqual(snapshot["_failed"], ["cambionCycle", "cetusCycle", "earthCycle"])
        self.assertTrue(snapshot["vallisCycle"]["expiry"])

    def test_no_silent_method_shadowing(self):
        owners = {}
        for cls in api.WarframeClient.__mro__[:-1]:
            if cls is not api.WarframeClient:
                self.assertNotIn("__init__", vars(cls))
                self.assertNotIn("__getattr__", vars(cls))
            for name, value in vars(cls).items():
                if not name.startswith("__") and (
                    callable(value) or isinstance(value, (classmethod, staticmethod, property))
                ):
                    self.assertNotIn(name, owners, (name, owners.get(name), cls.__name__))
                    owners[name] = cls.__name__
        for name in (
            "worldstate",
            "wm_items",
            "wm_riven_auctions",
            "fetch_wiki_source",
            "refresh_valence",
            "refresh_natahgasa_week",
            "refresh_acrichis_week",
            "de_weekly_rivens",
            "probe_data_source",
        ):
            self.assertIn(name, owners)
            self.assertTrue(inspect.iscoroutinefunction(getattr(api.WarframeClient, name)))

    def test_reexports_keep_their_original_identity(self):
        from core import card_document, formatters, parser, push
        from core import market_contacts, riven_listings, rotation_refresh, rotation_snapshots

        self.assertIs(api.ROTATION_FILES, rotation_refresh.FILES)
        self.assertIs(api.LIST_URL, riven_listings.LIST_URL)
        self.assertIs(api.Listings, riven_listings.Listings)
        self.assertIs(formatters.CardPage, card_document.CardPage)
        self.assertIs(formatters.ListingContact, market_contacts.ListingContact)
        self.assertIs(push.TIER_CN, parser.TIER_CN)
        self.assertIs(formatters.TIER_CN, parser.TIER_CN)
        self.assertIs(push.ORACLE_REGIONS, formatters.ORACLE_REGIONS)
        for name in (
            "community_acrithis_ok",
            "community_natahgasa_ok",
            "community_valence_newer",
            "parse_community_valence",
            "parse_wfhelper_valence",
            "natahgasa_items_ok",
        ):
            self.assertIs(getattr(api, name), getattr(rotation_snapshots, name))

    def test_mirrors_match_public_download_policy(self):
        self.assertIs(api.WarframeAPIError, errors.WarframeAPIError)
        self.assertIs(api.PublicURLRejected, network.PublicURLRejected)
        self.assertIs(api.public_url_transport, network.public_url_transport)
        self.assertIs(api.font_url_transport, network.public_url_transport)
        expected = {urlsplit(api.COMMUNITY_VALENCE_API_URL)}
        for name, _label in api.COMMUNITY_FILES:
            expected.update(map(urlsplit, api.community_static_urls(name)))
        self.assertEqual(
            source_network._bundled_snapshot_targets(),
            {(url.hostname, url.path) for url in expected},
        )
        self.assertEqual(
            api.COMMUNITY_ACRITHIS_URLS, endpoints.community_static_urls("acrithis_week.json")
        )
        self.assertEqual(
            api.COMMUNITY_NATAHGASA_URLS, endpoints.community_static_urls("natahgasa_week.json")
        )


class NotificationBatches(unittest.IsolatedAsyncioTestCase):
    def test_all_subscribable_events_have_one_handler_and_baseline(self):
        from core import push
        from core.notifications.dispatch import HANDLERS

        names = [name for group, _ in HANDLERS for name in group]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {k for k, (_, enabled) in push.PUSH_EVENTS.items() if enabled})
        self.assertEqual(set(names), set(push.BASELINE_KEYS))
        keys = [key for group in push.BASELINE_KEYS.values() for key in group]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(inspect.iscoroutinefunction(fn) for _, fn in HANDLERS))

    async def test_aborted_batch_has_no_side_effects_and_can_be_retried(self):
        import asyncio
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock
        from core import push

        sender = AsyncMock()
        daemon = push.PushDaemon(None, None, sender, Mock())
        subs = [
            SimpleNamespace(event_id=push.event_code(name), platform="pc")
            for name in ("裂隙", "夜灵")
        ]
        last = daemon._last["pc"] = {"fissure_ids": ["old"], "cetus_state": "day"}
        fault = TimeoutError("fixture")

        async def fissures(owner, batch):
            if "new" in batch.baseline["fissure_ids"]:
                return
            batch.baseline["fissure_ids"].append("new")
            batch.matches["new"] = {"one"}
            batch.metadata[("裂隙", "new")] = {"expires": 300}
            batch.texts["new"] = lambda sids: "new"
            batch.events.append(("裂隙", "new", "new"))
            if fault is not None:
                raise fault

        async def cetus(owner, batch):
            if batch.baseline["cetus_state"] != "night":
                batch.baseline["cetus_state"] = "night"
                batch.events.append(("夜灵", "cycle", "night"))

        with patch.object(push, "HANDLERS", ((("裂隙",), fissures), (("夜灵",), cetus))):
            self.assertEqual(await daemon._snapshot_diff("pc", subs), [("夜灵", "cycle", "night")])
            self.assertEqual((daemon._tick_ok, daemon._tick_fail), (1, 1))
            self.assertEqual(last, {"fissure_ids": ["old"], "cetus_state": "night"})
            self.assertEqual((daemon._matched, daemon._text_for, daemon._event_meta), ({}, {}, {}))
            fault = asyncio.CancelledError()
            with self.assertRaises(asyncio.CancelledError):
                await daemon._snapshot_diff("pc", subs)
            self.assertEqual(last["fissure_ids"], ["old"])
            fault = None
            self.assertEqual(await daemon._snapshot_diff("pc", subs), [("裂隙", "new", "new")])
            self.assertEqual(last["fissure_ids"], ["old", "new"])
            self.assertEqual(daemon._matched, {"new": {"one"}})
            self.assertEqual(daemon._event_meta[("裂隙", "new")], {"expires": 300})
            self.assertEqual(daemon._text_for["new"]({"one"}), "new")
            self.assertEqual(await daemon._snapshot_diff("pc", subs), [])
        sender.assert_not_awaited()


if __name__ == "__main__":
    unittest.main(verbosity=2)
