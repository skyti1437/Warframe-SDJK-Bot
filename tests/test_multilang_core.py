"""Phase 0B-2 离线回归，覆盖实际外包导入和主指令入口。"""

from __future__ import annotations

import edition
import asyncio
import copy
import logging
import time
import zipfile
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import api_client, de_worldstate, drops, formatters, i18n, parser, render, webpanel  # noqa: E402
from core import arbi, push  # noqa: E402
from core.asset_packs import AssetPackError  # noqa: E402
from core.commands.base import err_card  # noqa: E402
from core.game_terms import language_term, term  # noqa: E402
from core.store import GroupStore, Subscription, SubscriptionStore  # noqa: E402
from core.ui_messages import ui, validate_messages  # noqa: E402
from asset_pack_cases import (
    _phase0b2_archives,
    _phase0b2_assets,
    _phase0b2_difference,
    compare_phase0b2,
    digest,
)  # noqa: E402
from test_asset_packs import BASE, Fixture, chunks, french_locale, pack  # noqa: E402
from test_message_output import Event, body_parts, new_plugin  # noqa: E402

BALLISTICA = "/Lotus/Language/Menu/CraftingComponent_PrimeBallisticaLowerLimb"
LOCALE_PACK = "locale-tc"
BLUEPRINT = "/Lotus/Language/Items/OrokinCatalystBlueprint"
CHALLENGE = "/Lotus/Types/Challenges/Zariman/ZarimanDefeatVoidAngelChallenge"


def translation_fixture(
    version="1.0.0", *, omit=(), profile=None, metadata=None, pack_id=LOCALE_PACK, challenge=None
):
    marker = "FIRST" if version.startswith("1.") else "SECOND"
    locale = {
        "protocol": 1,
        "id": "tc",
        "config_value": "tc",
        "html_lang": "zh-Hant",
        "native_name": "測試語言的很長自稱 Long Native Language Label",
        "aliases": ["traditional"],
        "suffixes": ["tc"],
    }
    locale.update(metadata or {})
    if profile:
        locale["font_profile"] = profile
    members = {
        "locale.json": locale,
        "terms.json": {
            BLUEPRINT: {"text": "EXACT BLUEPRINT"},
            BALLISTICA: {"text": f"{marker} Ballistica"},
            "MT_SURVIVAL": {"name": f"{marker} Survivor"},
            "node:SolNode94": {"name": f"{marker} Station"},
            "node:ClanNode11": {"name": f"{marker} Relay", "system": f"{marker} Orbit"},
            "faction:FC_INFESTATION": {"name": f"{marker} Swarm"},
            "MT_EXTERMINATION": {"name": "Sirocco"},
            CHALLENGE: {"name": challenge or "https://example.test 12:30：Delta"},
        },
        "ui.json": {
            "notice.title": f"{marker} Notice",
            "notice.reason": f"{marker} {{reason}}",
            "fissure.title": f"{{count}} {marker} Altair",
            "fissure.tier": "Atlas",
            "fissure.mission": "Boreal",
            "fissure.node": "Cirrus",
            "fissure.faction": "Dorado",
            "fissure.tags": "Equinox",
            "language.updated": f"{{suffixes}} / {marker} / {{language}}",
            "preview.node": f"{marker} {{mission}} / {{system}} / {{name}} / {{faction}}",
            "fissure.active": "Aquila",
            "fissure.next": "Altair",
            "card.page_suffix": " · Folio {page} of {total}",
            "bounty.title": "Aquila Index",
            "bounty.task_label": "Altair",
            "relic_list.all": "{vaulted} Vela / {droppable} Altair",
            "relic_list.page": "{page}/{pages} · {total} · {title}",
            "relic_list.group": "{count} :: {tier}",
            "market.parts": "Pegasus",
            "market.part": "Vega",
            "market.sell": "Alcor",
            "market.buy": "Mizar",
        },
        "panel.json": {
            "heading": f"{marker} 選擇面板使用的語言",
            "sync_hint": "測試首次設定。在其他地方可更改卡片預設語言。",
            "save_error": "測試首次儲存失敗，請再試一次。",
            "document.title": "SDJKBOT TEST PANEL",
            "group.expand": "▸ TEST OPEN",
            "group.collapse": "▾ TEST CLOSE",
            "data.used_by": "TEST USED ",
            "field.default_language.label": "TEST CARDS",
            "field.default_language.hint": "TEST CARD HELP",
            "word.reload": "TEST RELOAD",
            "word.close": "TEST CLOSE",
            "community.snapshot": "{status} / {label} / TEST SNAPSHOT",
            "community.status.stale": "TEST STALE",
            "subscriptions.summary": "{events} / TEST SUBSCRIPTIONS / {count}",
            "vision.task": "{source} / TEST VISION / {task}",
            "vision.route.riven": "TEST ROUTE",
            "vision.source.unknown": "TEST SOURCE",
        },
    }
    return pack(
        version,
        members={
            name: json.dumps(value, ensure_ascii=False).encode()
            for name, value in members.items()
            if name not in omit
        },
        kind="locale",
        pack_id=pack_id,
    )


class LocaleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sdjk-locales-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fx = Fixture(self.root)
        self.first = translation_fixture()
        self.second = translation_fixture("2.0.0")
        self.broken = translation_fixture("3.0.0", omit=("panel.json",))
        self.fx.add(self.first, self.second, self.broken)
        self.provider = i18n.LocaleProvider(self.fx.manager)
        self.addAsyncCleanup(self.fx.manager.close)

    async def install(self, fixture):
        row, archive, _ = fixture
        return await self.fx.manager.import_local_archive(
            row["pack_id"], chunks(archive), version=row["version"]
        )

    async def test_term_ui_and_generation_are_pinned(self):
        self.assertEqual(tuple((await self.provider.request()).specs), ("zh", "en"))
        await self.install(self.first)
        old = await self.provider.request()
        ready, resume = asyncio.Event(), asyncio.Event()

        async def request():
            with i18n.use_registry(old), i18n.use_lang("tc"):
                self.assertEqual(i18n.current_lang(), "tc")
                self.assertEqual(parser.parse("-tc baro").lang, "tc")
                self.assertEqual(i18n.L([1], [2]), [2])
                self.assertEqual(i18n.L([1]), [1])
                self.assertEqual(i18n.upstream_lang("wm"), "en")
                ready.set()
                await resume.wait()
                self.assertEqual(
                    (await asyncio.to_thread(language_term, BALLISTICA)).text, "FIRST Ballistica"
                )
                self.assertEqual(err_card("something", "retry").lines[0], "FIRST something")
                with i18n.use_lang("en"):
                    self.assertEqual(language_term(BALLISTICA).text, "Ballistica Prime Lower Limb")
                self.assertEqual(i18n.current_lang(), "tc")

        task = asyncio.create_task(request())
        await ready.wait()
        await self.install(self.second)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            result = language_term(BALLISTICA)
            self.assertEqual(
                (result.text, result.pack_id, result.version),
                ("SECOND Ballistica", LOCALE_PACK, "2.0.0"),
            )
            self.assertEqual(term("node:SolNode94", "system").resolved_locale, "en")
            self.assertEqual(ui("notice.fix", fix="retry"), "※ ⚠ How to fix: retry")
            self.assertIn("notice.fix", i18n.locale_view().missing_ui)
        resume.set()
        await task
        self.assertEqual(i18n.current_lang(), "zh")
        await self.fx.manager.rollback_pack(LOCALE_PACK)
        restored = await self.provider.request()
        self.assertEqual(restored.views["tc"].version, "1.0.0")
        with self.assertRaisesRegex(AssetPackError, "^invalid_locale$"):
            await self.install(self.broken)
        self.assertIs(await self.provider.request(), restored)
        self.assertFalse((self.fx.runtime / "assets" / LOCALE_PACK / "3.0.0").exists())
        (self.fx.package / BASE).write_bytes(b"changed")
        self.assertNotIn("tc", (await self.provider.request()).specs)
        await self.fx.manager.close()
        self.assertNotIn("tc", (await self.provider.request()).specs)
        self.assertEqual(language_term(BALLISTICA, "zh").text, "布里斯提卡 Prime 下弓臂")
        self.assertEqual(
            language_term("/Lotus/Language/Test/CraftingComponent_PrimeBallisticaLowerLimb").source,
            "missing",
        )

    async def test_host_dispatch_and_isolation(self):
        await self.install(self.first)
        hosts = (new_plugin(), new_plugin())
        event = Event(platform="fixture", text="fissures -tc -w")
        for index, host in enumerate(hosts):
            host.cfg["default_language"] = "en"
            host.groups = GroupStore(self.root / f"group-{index}.json")
            host._routes = {"fissures": host._h_fissures}
            host.page_size = 12
            host.client = type("Client", (), {})()
            host.client.fissures = AsyncMock(
                return_value=[
                    {
                        "tier": "Lith",
                        "nodeKey": "SolNode94",
                        "node": "Station",
                        "missionKey": "survival",
                        "missionType": "Survival",
                        "missionCode": "MT_SURVIVAL",
                        "expiry": "2099-01-01T00:00:00Z",
                    }
                ]
            )
        hosts[0].locales = self.provider
        texts = []
        for host in hosts:
            stream = host.on_message(Event(platform=event.platform, text=event.message_str))
            first = await anext(stream)
            self.assertEqual(i18n.current_lang(), "zh")
            self.assertNotIn("tc", i18n.registry().specs)
            texts.append(body_parts([first])[0])
            await stream.aclose()
            self.assertEqual(i18n.current_lang(), "zh")
        self.assertIn("1 FIRST Altair", texts[0])
        self.assertIn("Atlas", texts[0])
        self.assertIn("FIRST Survivor", texts[0])
        self.assertEqual(i18n.TC_INSTALL_GUIDE, texts[1])
        self.assertNotIn("FIRST", texts[1])

    async def test_font_profile_and_sample_use_real_pack(self):
        from fontTools.ttLib import TTFont

        profile_id = "fonts-fixture"
        font_dir = Path(__file__).resolve().parents[1] / "core/data/fonts"
        regular = font_dir / "NotoSansCJKsc-Subset-Regular.otf"
        bold = BytesIO()
        with TTFont(regular, recalcTimestamp=False) as face:
            for name in face["name"].names:
                if name.nameID in (2, 4, 6, 17):
                    name.string = (
                        name.toUnicode().replace("Regular", "Bold").encode(name.getEncoding())
                    )
            cff = face["CFF "].cff
            cff.fontNames = [name.replace("Regular", "Bold") for name in cff.fontNames]
            cff.topDictIndex[0].Weight = "Bold"
            face["OS/2"].usWeightClass = 700
            face.save(bold)
        profile = pack(
            "1.2.3",
            kind="font",
            pack_id=profile_id,
            members={
                "font-profile.txt": b'{"family":"Noto Sans CJK SC","regular":"fixture-regular.otf","bold":"fixture-bold.otf"}',
                "fixture-regular.otf": regular.read_bytes(),
                "fixture-bold.otf": bold.getvalue(),
                "OFL.txt": (font_dir / "OFL.txt").read_bytes(),
            },
        )
        locale = translation_fixture(profile=profile_id)
        self.fx.add(locale, profile)

        async def font_body():
            yield profile[1]

        await self.fx.manager.import_local_archive(profile_id, font_body())
        await self.install(locale)
        renderer = render.ImageRenderer(self.root / "cards", asset_packs=self.fx.manager)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            self.assertEqual(renderer.asset_font_pack(), profile_id)
            title, lines, footer = webpanel._panel_sample()
            self.assertIn(
                "FIRST FIRST Survivor / FIRST Orbit / FIRST Relay / FIRST Swarm", lines[1]
            )
            path, pending = await asyncio.to_thread(
                renderer.render_with_asset_fonts, title, lines, footer
            )
            self.assertFalse(pending)
            self.assertTrue(Path(path).is_file())
            self.assertEqual(renderer.fonts.slot_info("regular")["version"], "1.2.3")
            self.assertEqual(renderer.fonts.slot_info("bold")["weight"], 700)

    async def test_parsed_world_state_cache_is_versioned(self):
        await self.install(self.first)
        old = await self.provider.request()
        raw = {}
        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        with patch.object(
            de_worldstate,
            "parse_worldstate",
            side_effect=lambda data: {"value": language_term(BALLISTICA).text},
        ) as parse:
            with i18n.use_registry(old), i18n.use_lang("tc"):
                x = await client._parsed_ws_bundle(raw, "raw", fallback=None)
                self.assertIs(x, await client._parsed_ws_bundle(raw, "raw", fallback=None))
            await self.install(self.second)
            with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
                self.assertEqual(
                    (await client._parsed_ws_bundle(raw, "raw", fallback=None))["value"],
                    "SECOND Ballistica",
                )
            self.assertEqual(x["value"], "FIRST Ballistica")
            self.assertEqual(parse.call_count, 2)
            self.assertEqual(len(client._ws_parsed), 1)

    async def test_real_images_cross_instances_and_market_parts(self):
        from test_card_locale_audit import AuditRenderer
        from test_message_output import plugin

        await self.install(self.first)
        entered, release = asyncio.Event(), asyncio.Event()
        tc, en = new_plugin(), new_plugin()
        for host, name in ((tc, "tc"), (en, "en")):
            host.cfg["default_language"] = "en"
            host.groups = GroupStore(self.root / f"cards-{name}.json")
            host.page_size = 12
            host.renderer = AuditRenderer(self.root / name, True)
            del host._render_card
            host._routes = {"relic": host._h_relic, "wm": host._h_wm}
            host.client = SimpleNamespace(
                prime_vault=AsyncMock(return_value={"items": []}),
                ducats_price_map=AsyncMock(return_value={}),
            )
        tc.locales = self.provider
        seen = []

        async def prices():
            seen.append(i18n.current_lang())
            entered.set()
            await release.wait()
            seen.append(await asyncio.to_thread(i18n.current_lang))
            seen.append(language_term(BALLISTICA).text)
            return {}

        tc.client.ducats_price_map = prices

        def run(host, command):
            async def dispatch():
                event = Event(platform="fixture", text=command)
                result = [part async for part in host.on_message(event)]
                self.assertTrue(event.stopped)
                self.assertTrue(all(Path(path).is_file() for path in body_parts(result)))
                self.assertEqual(i18n.current_lang(), "zh")
                return host.renderer.pages[-1]

            return asyncio.create_task(dispatch())

        pending = run(tc, "relic Meso A1 -tc -t")
        try:
            await asyncio.wait_for(entered.wait(), 3)
            await self.install(self.second)
            native = await run(en, "relic Meso A1 -en -t")
        finally:
            release.set()
            localized = await pending
        self.assertEqual(seen, ["tc", "tc", "FIRST Ballistica"])
        self.assertIn("FIRST Ballistica", [row["value"] for row in localized["texts"]])
        self.assertIn("Ballistica Prime Lower Limb", [row["value"] for row in native["texts"]])

        listing = await run(tc, "relic list -2 -tc -t")
        self.assertIn("Vela", listing["title"])
        self.assertTrue(listing["title"].startswith("2/"), listing["title"])
        self.assertTrue(listing["semantic"]["grids"])
        first_grid = next(iter(listing["semantic"]["grids"].values()))
        self.assertIn(first_grid[0], [row["value"] for row in listing["texts"]])

        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        tc.client = client
        item = {
            "id": "set",
            "slug": "mesa_prime_set",
            "tags": ["set"],
            "i18n": {"en": {"name": "Mesa Prime Set"}},
        }
        component = {
            "id": "part",
            "slug": "mesa_prime_chassis",
            "i18n": {"en": {"name": "Mesa Prime Chassis"}, "zh-hant": {"name": "Alhena Unit"}},
        }
        pack_tc = translation_fixture("14.0.0", metadata={"wm": "zh-hant"})
        self.fx.add(pack_tc)
        await self.install(pack_tc)

        async def wm_api(path, **_kwargs):
            if path == "/items":
                return [item, component]
            if path == "/items/mesa_prime_set":
                return {**item, "setRoot": True, "setParts": ["set", "part"]}
            return [
                {
                    "type": "sell",
                    "platinum": 17,
                    "user": {"status": "online", "ingameName": "Fixture"},
                }
            ]

        client._wm_v2 = wm_api
        self.assertIs(type(tc), plugin.WarframeSDJK)
        market = await run(tc, "wm Mesa Prime Set -tc -t")
        self.assertIn(["product", "value", "value"], [list(r) for r in market["semantic"]["roles"]])
        drawn = [row["value"] for row in market["texts"]]
        self.assertTrue(
            {"Pegasus", "Vega", "Alcor", "Mizar", "Alhena Unit", "17p"} <= set(drawn), drawn
        )

    async def test_semantic_bounty_with_unknown_labels(self):
        from test_card_locale_audit import AuditRenderer

        await self.install(self.first)
        renderer = AuditRenderer(self.root / "bounty", True)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            semantic = render.CardPage("bounty", "bounty", "SYNDICATE BOUNTIES")
            title, lines = formatters.fmt_bounties(
                [],
                cycle={
                    "expiry": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                    "bounties": {
                        "ZarimanSyndicate": [{"node": "SolNode231", "challenge": CHALLENGE}]
                    },
                },
                semantic=semantic,
            )
            self.assertEqual(title, "Aquila Index")
            self.assertTrue(semantic.sections and semantic.section_timers and semantic.task_lines)
            self.assertTrue(renderer.render(title, lines, semantic=semantic))
            calls = renderer.pages[-1]["texts"]
            calls = {call["value"]: call for call in calls}
            label, mission, challenge = [
                calls[val] for val in ("Altair: ", "Sirocco", "https://example.test 12:30：Delta")
            ]
            self.assertLess(label["xy"][0], mission["xy"][0])
            self.assertLess(mission["xy"][0], challenge["xy"][0])
            self.assertEqual(mission["color"], render.MISSION_TYPE_COLOR)
            self.assertEqual(challenge["color"], render.CHALLENGE_COLOR)
            self.assertTrue(any(t in calls for t in semantic.section_timers.values()))
            self.assertIn(
                "https://example.test", render.card_markdown(title, lines, semantic=semantic)
            )
            self.assertIn("12:30", render.text_card(title, lines, semantic=semantic))

    async def test_long_bounty_task_wraps_without_clipping(self):
        from test_card_locale_audit import AuditRenderer
        from PIL import Image

        challenge = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 6 + "ABCDEFGHIJKL"
        fixture = translation_fixture("16.0.0", challenge=challenge)
        self.fx.add(fixture)
        await self.install(fixture)
        renderer = AuditRenderer(self.root / "long-bounty", True)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            page = render.CardPage("bounty", "bounty", "SYNDICATE BOUNTIES")
            title, lines = formatters.fmt_bounties(
                [],
                cycle={
                    "expiry": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                    "bounties": {
                        "ZarimanSyndicate": [{"node": "SolNode231", "challenge": CHALLENGE}]
                    },
                },
                semantic=page,
            )
            path = renderer.render(title, lines, semantic=page)
        with Image.open(path) as image:
            width, height = image.size
        calls = [
            row for row in renderer.pages[-1]["texts"] if row["color"] == render.CHALLENGE_COLOR
        ]
        self.assertEqual("".join(row["value"] for row in calls), challenge)
        for row in calls:
            x0, y0, x1, y1 = row["bbox"]
            self.assertTrue(20 < x0 < x1 < width - 20 and 20 < y0 < y1 < height - 20, row)
        self.assertGreater(len(calls), 1)
        for first, second in zip(calls, calls[1:]):
            self.assertLessEqual(first["bbox"][3], second["bbox"][1])

    async def test_empty_and_paginated_reward_details(self):
        from test_card_locale_audit import AuditRenderer

        host = new_plugin()
        host.page_size = 2
        host.client = SimpleNamespace(ducats_price_map=AsyncMock(return_value={}))
        renderer = AuditRenderer(self.root / "reward-pages", True)
        slots = {"常见": [], "罕见": [], "稀有": []}
        with (
            patch.object(host, "_relic_db", return_value=({"古纪 Lith A1": slots}, {})),
            patch.object(drops, "droppable_keys", return_value={"lith a1"}),
            patch.object(drops, "relic_source_lines", return_value=[]),
            i18n.use_lang("en"),
        ):
            args = (parser.parse("relic Lith A1"), Event(platform="fixture"), "pc")
            empty = await host._h_relic(*args)
            self.assertIn("currently droppable", " ".join(empty.lines))
            self.assertIn("No reward data", " ".join(empty.lines))
            self.assertTrue(
                renderer.render(empty.title, empty.lines, semantic=empty.semantic.pages[0])
            )
            slots["常见"] = ["布里斯提卡 Prime 下弓臂", "席瓦 & 神盾 Prime 刀刃", "Ash Prime 蓝图"]
            reply = await host._h_relic(*args)
        self.assertEqual(len(reply.pages), 2)
        drawn = []
        for (title, lines), page in zip(reply.pages, reply.semantic.pages, strict=True):
            self.assertIn("currently droppable", " ".join(lines))
            self.assertTrue(renderer.render(title, lines, semantic=page))
            self.assertIn("Three Reward Slots", render.text_card(title, lines, semantic=page))
            self.assertIn("Three Reward Slots", render.card_markdown(title, lines, semantic=page))
            drawn.append([call["value"] for call in renderer.pages[-1]["texts"]])
        self.assertIn("Silva & Aegis Prime Blade", drawn[0])
        self.assertNotIn("Silva & Aegis Prime Blade", drawn[1])
        self.assertIn("Ash Prime Blueprint", drawn[1])

    async def test_relic_single_page_image_failure_localizes_title(self):
        await self.install(self.first)
        host = new_plugin()
        host.page_size = 2
        host.client = SimpleNamespace(ducats_price_map=AsyncMock(return_value={}))
        slots = {"常见": ["布里斯提卡 Prime 下弓臂", "席瓦 & 神盾 Prime 刀刃", "Ash Prime 蓝图"]}
        registry = await self.provider.request()
        for locale, suffix in (
            ("zh", "（第2/2页）"),
            ("en", " (Page 2/2)"),
            ("tc", " · Folio 2 of 2"),
        ):
            with (
                self.subTest(locale=locale),
                i18n.use_registry(registry),
                i18n.use_lang(locale),
                patch.object(host, "_relic_db", return_value=({"古纪 Lith A1": slots}, {})),
                patch.object(drops, "droppable_keys", return_value={"lith a1"}),
                patch.object(drops, "relic_source_lines", return_value=[]),
                patch.object(host, "_render_card", new=AsyncMock(side_effect=["first.png", None])),
            ):
                parsed = parser.parse("relic Lith A1")
                event = Event(platform="fixture")
                reply = await host._h_relic(parsed, event, "pc")
                replies = [part async for part in host._build_content_results(event, reply, parsed)]
                self.assertEqual(len(replies), 1)
                first, second = body_parts(replies)
                self.assertEqual(first, "first.png")
                title = second.splitlines()[0]
                brackets = "【】" if locale == "zh" else "[]"
                self.assertEqual(title, brackets[0] + reply.pages[1][0] + suffix + brackets[1])

    async def test_fissure_draws_and_measures_pack_summary_separators(self):
        from test_card_locale_audit import AuditRenderer
        from PIL import Image

        await self.install(self.first)
        renderer = AuditRenderer(self.root / "fissure-separators", True)
        expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with (
            i18n.use_registry(await self.provider.request()),
            i18n.use_lang("tc"),
            patch.object(render, "_tlen", wraps=render._tlen) as measure,
        ):
            page = render.CardPage("fissures", "fissure", "VOID FISSURES")
            title, lines = formatters.fmt_fissures(
                [{"tier": "Lith", "node": "Fixture", "missionType": "Survival", "expiry": expiry}],
                semantic=page,
            )
            self.assertEqual(
                {label: sep for label, sep, _ in page.key_values.values()},
                {"Aquila": ": ", "Altair": ": "},
            )
            page.kv(lines, "Vela", "2", " · ")
            path = renderer.render(title, lines, semantic=page)
        with Image.open(path) as image:
            width, height = image.size
        measured = {call.args[2] for call in measure.call_args_list}
        draws = {row["value"]: row["bbox"] for row in renderer.pages[-1]["texts"]}
        for label, sep, _ in page.key_values.values():
            label_text = label + sep
            self.assertIn(label_text, draws)
            self.assertIn(label_text, measured)
            self.assertNotIn(label + "：", measured)
            x0, y0, x1, y1 = draws[label_text]
            self.assertTrue(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height)

    async def test_subscription_and_wr_from_message_with_legacy_disk(self):
        host = edition.enable_fixture_push(new_plugin())
        host.cfg["default_language"] = "en"
        host.groups = GroupStore(self.root / "rules-groups.json")
        host._routes = {"dun": host._h_dun, "wr": host._h_wr}
        host.page_size = 12
        host.push = None
        msg = Event(platform="fixture")
        umo = msg.unified_msg_origin
        await host.groups.set_switch(umo, "push", True)
        path = self.root / "rules.json"
        original = Subscription(
            umo, "pc", "裂隙", rule="九重天 生存", sid="old", created_by="fixture-user"
        ).to_dict()
        path.write_text(json.dumps([original], ensure_ascii=False))
        host.subs = SubscriptionStore(path)

        async def send(command):
            event = Event(platform="fixture", text=command + " -en -w")
            replies = [part async for part in host.on_message(event)]
            return " ".join(body_parts(replies))

        self.assertIn("Unrecognized riven filter", await send("wr Rubico neg nonsense"))
        warning = await send("subscribe arbitration nonsense")
        self.assertIn("No arbitration filters recognized", warning)
        self.assertEqual([sub.sid for sub in host.subs.all()], ["old"])
        for alias in ("empyrean", "storm", "九重天"):
            self.assertIn("Choose a subscription", await send("subscribe cancel fissures " + alias))
            self.assertEqual([sub.sid for sub in host.subs.all()], ["old"])
        with self.subTest("implicit steel fissure"):
            await send("subscribe steel t5 exterminate")
            steel = host.subs.all()[-1]
            self.assertEqual(steel.event_id, "fissures")
            self.assertEqual(
                push.decoded_rule(steel)["branches"],
                [{"hard": True, "tiers": ["Requiem"], "missions": ["exterminate"]}],
            )
            await send("subscribe cancel steel t5 exterminate")
            self.assertEqual([sub.sid for sub in host.subs.all()], ["old"])
        for command in ("subscribe steel", "蹲 钢精"):
            await send(command)
            self.assertEqual(host.subs.all()[-1].event_id, "steel")
            await send("subscribe cancel steel")
        await send("subscribe bounties zariman mobile defense")
        host.subs = SubscriptionStore(path)
        old, new = host.subs.all()
        self.assertEqual(old.sid, "old")
        self.assertEqual(push.decoded_rule(new)["tasks"], ["MobDef"])
        self.assertIn("移动防御", new.rule)
        self.assertIn("cancelled 1", await send("subscribe cancel fissures empyrean survival"))
        self.assertEqual([sub.sid for sub in SubscriptionStore(path).all()], [new.sid])

    async def test_tick_and_reload_preserve_subscription_state(self):
        from core.messaging import literal_progress

        await self.install(self.first)
        pointer = self.fx.manager._pack_dir(LOCALE_PACK) / "active.json"
        expiry = int(time.time()) + 3600
        for old_kind, disk_kind in (("赏金", "bounties"), ("bounties", "赏金")):
            with self.subTest(old_kind=old_kind, disk_kind=disk_kind):
                path = self.root / f"{disk_kind}-subscriptions.json"
                state = self.root / f"{disk_kind}-push.json"
                subscription = Subscription(
                    "fixture",
                    "pc",
                    "赏金",
                    sid="kept",
                    lang="tc",
                    hits_left=3,
                    notified={"seen": 2},
                    created_at=1,
                )
                path.write_text(json.dumps([subscription.to_dict()], ensure_ascii=False))
                store = SubscriptionStore(path)
                cycle = {
                    "expiry": expiry,
                    "bounties": {
                        "ZarimanSyndicate": [{"node": "SolNode231", "challenge": CHALLENGE}]
                    },
                }
                client = SimpleNamespace(bounty_cycle=AsyncMock(side_effect=lambda: cycle.copy()))
                calls = []
                initial_locale = await self.provider.request()
                self.assertIn("tc", initial_locale.specs)

                async def send(umo, body, *, at):
                    calls.append(body)
                    if len(calls) == 1:
                        cursor = literal_progress.get()
                        cursor.chunks = [body[:8], body[8:]]
                        await cursor.confirm(1)
                        return False
                    return True

                daemon = push.PushDaemon(
                    client,
                    store,
                    send,
                    logging.getLogger(__name__),
                    locales=self.provider,
                    state_path=state,
                )
                await daemon.tick()
                self.assertEqual(daemon._last, {"pc|tc": {"bounty_exp": str(expiry)}})
                self.assertEqual(calls, [])
                pointer.unlink()
                self.assertNotIn("tc", (await self.provider.request()).specs)
                cycle["expiry"] += 60
                await daemon.tick()
                self.assertEqual(daemon._last, {"pc|tc": {"bounty_exp": str(expiry + 60)}})
                (old,) = daemon._pending
                self.assertEqual(old["confirmed"], 1)
                old["kind"] = old_kind
                checkpoint = json.loads(state.read_bytes())
                checkpoint["pending"][0].update(kind=disk_kind, confirmed=0)
                state.write_text(json.dumps(checkpoint, ensure_ascii=False))
                await self.install(self.first)
                self.assertIn("tc", (await self.provider.request()).specs)
                store = SubscriptionStore(path)
                replacement = push.PushDaemon(
                    client,
                    store,
                    send,
                    logging.getLogger(__name__),
                    locales=self.provider,
                    state_path=state,
                )
                (kept,) = replacement._pending
                self.assertEqual(kept["confirmed"], 1)
                self.assertEqual(kept["parts"], old["parts"])
                self.assertEqual(kept["expires"], expiry + 60)
                await replacement.tick()
                await replacement.tick()
                self.assertEqual(calls, [old["text"], old["chunks"][1]])
                self.assertEqual(replacement._pending, [])
                self.assertEqual(replacement._last, {"pc|tc": {"bounty_exp": str(expiry + 60)}})
                db = SubscriptionStore(path).all()[0].to_dict()
                self.assertEqual(db["lang"], "tc")
                self.assertEqual(db["sid"], "kept")
                self.assertEqual(db["hits_left"], 2)
                self.assertEqual(set(db["notified"]), {"seen", old["key"]})

    async def test_historical_language_key_uses_text_field(self):
        await self.install(self.first)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            self.assertEqual(de_worldstate.item_name("/Lotus/Language/Items/FusionBundle"), "Endo")

    async def test_blueprint_exact_and_unknown_namespaces(self):
        await self.install(self.first)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            self.assertEqual(de_worldstate.item_name_opt_ex(BLUEPRINT), ("EXACT BLUEPRINT", False))
            for name in ("OrokinCatalystBlueprint", "MummyQuestKeyBlueprint"):
                self.assertEqual(
                    de_worldstate.item_name_opt_ex(f"/Lotus/Other/{name}"), (None, False)
                )

    async def test_invalid_fallback_isolates_only_bad_external_pack(self):
        fallback_id = "locale-fallback"
        fallback = translation_fixture(
            pack_id=fallback_id,
            metadata={
                "id": "fallback",
                "config_value": "fallback",
                "html_lang": "es",
                "aliases": [],
                "suffixes": ["fallback"],
            },
        )
        bad_id = "locale-bad"
        metadata = {
            "id": "bad",
            "config_value": "bad",
            "html_lang": "fr",
            "aliases": [],
            "suffixes": ["bad"],
            "ui_fallback": "fallback",
        }
        dependent = translation_fixture(pack_id=bad_id, metadata=metadata)
        bad = translation_fixture(
            "2.0.0", pack_id=bad_id, metadata={**metadata, "ui_fallback": "missing"}
        )
        self.fx.add(self.first, fallback, dependent, bad)
        for fixture in (self.first, fallback, dependent):
            await self.install(fixture)
        active = await self.provider.request()
        self.assertEqual(set(active.specs), {"zh", "en", "tc", "fallback", "bad"})
        with self.assertRaisesRegex(AssetPackError, "^locale_conflict$"):
            await self.install(bad)
        self.assertIs(await self.provider.request(), active)
        self.assertFalse((self.fx.runtime / "assets" / bad_id / "2.0.0").exists())

        # 已安装的旧协议语言包也可能在依赖的回退语言离线后失效。
        (self.fx.runtime / "assets" / fallback_id / "active.json").unlink()
        with patch.object(i18n, "logger", logging.getLogger("test.locale")):
            with self.assertLogs("test.locale", level="WARNING") as log:
                registry = await self.provider.request()
                self.assertEqual(set(registry.specs), {"zh", "en", "tc"})
        self.assertIs(registry.views["tc"], active.views["tc"])
        self.assertIn(bad_id, " ".join(log.output))

    async def test_invalid_locale_isolated_from_builtin_messages(self):
        healthy = french_locale()
        malformed = french_locale("2.0.0", broken="ui")
        self.fx.add(healthy, malformed)
        await self.install(healthy)
        active = await self.provider.request()
        self.assertEqual(active.views["fr"].protocol, 3)
        with self.assertRaisesRegex(AssetPackError, "^invalid_locale$"):
            await self.install(malformed)
        self.assertIs(await self.provider.request(), active)
        pack_dir = self.fx.runtime / "assets" / healthy[0]["pack_id"]
        self.assertFalse((pack_dir / "2.0.0").exists())

        member = pack_dir / "1.0.0" / "ui.json"
        original = member.read_bytes()
        member.write_bytes(
            original.replace(b"{brand} Liste des commandes", b"{wrong} Liste des commandes")
        )
        self.assertNotIn("fr", (await self.provider.request()).specs)
        self.assertEqual(self.fx.manager.snapshot_state("locale-fr"), "version_conflict")
        with i18n.use_registry(active), i18n.use_lang("fr"):
            self.assertEqual(ui("help.title", brand="SDJK"), "SDJK Liste des commandes")

        host = new_plugin()
        host.locales = self.provider
        host.cfg["default_language"] = "francais"
        host.groups = GroupStore(self.root / "invalid-preference.json")
        host._routes = {"fissures": host._h_fissures}
        host.client = type("Client", (), {"fissures": AsyncMock(return_value=[])})()
        host.page_size = 12

        async def send(locale):
            return body_parts(
                [
                    row
                    async for row in host.on_message(
                        Event(platform="fixture", text=f"fissures -{locale} -w")
                    )
                ]
            )[0]

        self.assertIn("虚空裂隙", await send("zh"))
        self.assertIn("Void Fissures", await send("en"))
        self.assertEqual(host.cfg["default_language"], "francais")
        member.write_bytes(original)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("fr"):
            self.assertEqual(ui("help.title", brand="SDJK"), "SDJK Liste des commandes")

    async def test_english_ui_fallback_and_active_wm_name(self):
        from core.commands.market import _disp_name

        fixture = translation_fixture("5.0.0", metadata={"ui_fallback": "zh", "wm": "zh-hant"})
        self.fx.add(fixture)
        await self.install(fixture)
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            with self.subTest("审校英文回落"):
                self.assertEqual(ui("notice.fix", fix="retry"), "※ ⚠ How to fix: retry")
                self.assertIn("notice.fix", i18n.locale_view().missing_ui)
        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        client._wm_v2 = AsyncMock(
            return_value=[
                {
                    "id": "1",
                    "slug": "fixture",
                    "i18n": {
                        "zh-hans": {"name": "简"},
                        "en": {"name": "English"},
                        "zh-hant": {"name": "測試名稱"},
                    },
                }
            ]
        )
        with i18n.use_registry(await self.provider.request()), i18n.use_lang("tc"):
            table = await client.wm_items()
            self.assertEqual(_disp_name(table[0]), "測試名稱")
            with self.assertRaises(TypeError):
                table[0]["names"]["en"] = "corrupted"
            self.assertEqual((await client.wm_items())[0]["names"]["en"], "English")

    async def test_world_state_cache_evicts_removed_locale(self):
        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        raw = {}
        for i in range(4):
            code = f"tca{i}"
            fixture = translation_fixture(
                f"{i + 8}.0.0",
                metadata={
                    "id": code,
                    "config_value": code,
                    "suffixes": [code],
                },
            )
            self.fx.add(fixture)
            await self.install(fixture)
            with i18n.use_registry(await self.provider.request()), i18n.use_lang(code):
                await client._parsed_ws_bundle(raw, "same-source", fallback=None)
                self.assertEqual({key[1] for key in client._ws_parsed}, {code})

    async def test_old_world_state_request_cannot_replace_active_locale_cache(self):
        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        await self.install(self.first)
        previous = await self.provider.request()
        ready, resume = asyncio.Event(), asyncio.Event()

        async def old_request():
            with i18n.use_registry(previous), i18n.use_lang("tc"):
                ready.set()
                await resume.wait()
                return await client._parsed_ws_bundle({}, "test", fallback=None)

        pending = asyncio.create_task(old_request())
        await ready.wait()
        new = translation_fixture(
            "17.0.0", metadata={"id": "tcb", "config_value": "tcb", "suffixes": ["tcb"]}
        )
        self.fx.add(new)
        try:
            await self.install(new)
            raw = {}
            with i18n.use_registry(await self.provider.request()), i18n.use_lang("tcb"):
                current = await client._parsed_ws_bundle(raw, "test", fallback=None)
        finally:
            resume.set()
            await pending
        self.assertEqual({key[1] for key in client._ws_parsed}, {"tcb"})
        self.assertIs(client._ws_parsed[("test", "tcb", None)][1], current)

    async def test_wm_ampersand_slug_prices_bilingual(self):
        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        name = "席瓦 & 神盾 Prime 刀刃"
        identity = drops.legacy_reward_id(name)
        item = {
            "id": "blade",
            "slug": "silva_and_aegis_prime_blade",
            "i18n": {"en": {"name": "Silva & Aegis Prime Blade"}, "zh-hans": {"name": name}},
        }
        client._fetch_json = AsyncMock(
            return_value={
                "payload": {"previous_hour": [{"item": "blade", "ducats": 45, "wa_price": 8}]}
            }
        )
        for ref, expected in (("", 8), ("/Lotus/Other/OtherBlade", None)):
            client.cache.drop_prefix("wmv1:ducats_price_map|")
            client._wm_v2 = AsyncMock(return_value=[{**item, "gameRef": ref}])
            for locale in ("zh", "en"):
                with self.subTest(ref=ref, locale=locale), i18n.use_lang(locale):
                    prices = await client.ducats_price_map()
                    page = render.CardPage("relic", "relic_rewards", "VOID RELICS")
                    _, lines = formatters.fmt_relic_rewards(
                        "Lith A1",
                        [
                            {
                                "name": formatters.relic_reward_name(name),
                                "rarity": "常见",
                                "identity": identity,
                            }
                        ],
                        prices,
                        semantic=page,
                    )
                    self.assertEqual(page.records[0]["platinum"], expected)
                    self.assertEqual(any("8p" in line for line in lines), expected == 8)

    async def test_quotes_join_wm_items_before_rendering(self):
        client = api_client.WarframeClient(flare_enabled=False)
        self.addAsyncCleanup(client.close)
        identity = drops.legacy_reward_id("布里斯提卡 Prime 下弓臂")
        slug = "ballistica_prime_lower_limb"
        for scenario, items, expected in (
            ("slug", [{"id": "real", "slug": slug}], 8),
            (
                "conflicting path",
                [
                    {
                        "id": "real",
                        "slug": slug,
                        "gameRef": "/Lotus/Other/X",
                        "i18n": {"en": {"name": "Ballistica Prime Lower Limb"}},
                    }
                ],
                None,
            ),
            (
                "same name",
                [
                    {
                        "id": "real",
                        "slug": "other",
                        "gameRef": "/Lotus/Other/X",
                        "i18n": {"en": {"name": "Ballistica Prime Lower Limb"}},
                    },
                    {"id": "true", "slug": slug, "gameRef": identity["asset"]},
                ],
                None,
            ),
            ("zero", [{"id": "real", "slug": slug, "gameRef": identity["asset"]}], 0),
        ):
            for locale in ("zh", "en"):
                with self.subTest(scenario=scenario, locale=locale), i18n.use_lang(locale):
                    client.cache.drop_prefix("wmv1:ducats_price_map|")
                    client._wm_v2 = AsyncMock(return_value=items)
                    client._fetch_json = AsyncMock(
                        return_value={
                            "payload": {
                                "previous_hour": [
                                    {
                                        "item": "real",
                                        "ducats": 45,
                                        "wa_price": expected if expected is not None else 99,
                                    }
                                ]
                            }
                        }
                    )
                    prices = await client.ducats_price_map()
                    page = render.CardPage("relic", "relic_rewards", "VOID RELICS")
                    formatters.fmt_relic_rewards(
                        "Lith A1",
                        [
                            {
                                "name": formatters.relic_reward_name("布里斯提卡 Prime 下弓臂"),
                                "rarity": "常见",
                                "identity": identity,
                            }
                        ],
                        prices,
                        semantic=page,
                    )
                    self.assertEqual(page.records[0]["platinum"], expected)

    async def test_saved_subscription_keeps_unavailable_preference(self):
        path = self.root / "subscriptions.json"
        original = dict(
            sid="fixture-sub",
            umo="fixture",
            platform="pc",
            event="裂隙",
            rule="钢铁 t2 生存",
            lang="tc",
            created_at=1,
            notified={"seen": 2},
        )
        path.write_text(json.dumps([original], ensure_ascii=False))
        before = path.read_bytes()
        store = SubscriptionStore(path)
        (sub,) = store.all()
        self.assertEqual(sub.preferred_lang(), "zh")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(sub.to_dict()["lang"], "tc")
        await self.install(self.first)
        with i18n.use_registry(await self.provider.request()):
            self.assertEqual(sub.preferred_lang(), "tc")
        self.assertEqual(push.PushDaemon._baseline_key(sub), "pc|tc")
        self.assertEqual(sub.to_dict()["notified"], original["notified"])


class Contracts(unittest.TestCase):
    def test_registry_and_template_validation(self):
        zh, en = i18n.BUILTIN_REGISTRY.specs.values()
        for partner in (
            replace(en, config_value="cn"),
            replace(en, suffixes=("zh",)),
            replace(en, ui_fallback="zh"),
        ):
            with self.assertRaises(ValueError):
                i18n.LocaleRegistry((zh, partner))
        for template in ("{fix.attr}", "{fix!r}", "{fix:>1}", "{other}"):
            with self.assertRaises(ValueError):
                validate_messages({"notice.fix": template})
        with self.assertRaises(KeyError):
            ui("unknown")
        with self.assertRaises(ValueError):
            ui("notice.fix")
        with self.assertRaises(ValueError):
            ui("notice.fix", fix="retry", extra=True)

    def test_cross_language_and_identity(self):
        self.assertEqual(
            parser.parse_fissure_filter("steel path meso mobile defense").groups,
            parser.parse_fissure_filter("钢铁前纪移动防御").groups,
        )
        self.assertTrue(
            parser.parse_fissure_filter("水星").match(
                {"nodeKey": "SolNode94", "node": "Apollodorus (Mercury)"}
            )
        )
        query = parser.parse_wr(["Rubico", "Prime", "offline", "no", "neg", "3", "rolls", "2+1"])
        self.assertEqual(
            (
                query.weapon,
                query.status,
                query.forbid_negative,
                query.max_rerolls,
                query.negative_count,
            ),
            ("Rubico Prime", "offline", True, 3, 1),
        )
        self.assertEqual(parser.parse_wr(["Rubico", "-critical-damage"]).negatives, ["crit_damage"])
        wm = parser.parse_wm(["Ballistica", "Prime", "lower", "limb"])
        self.assertEqual(
            (wm.part, wm.part_id, wm.part_en_raw), ("下弓臂", "lower_limb", "lower limb")
        )
        self.assertEqual(
            drops.legacy_reward_id("布里斯提卡 Prime 下弓臂")["language_key"], BALLISTICA
        )
        self.assertEqual(drops.legacy_reward_id("2X Forma 蓝图")["quantity"], 2)

    def test_subscription_canonical_tasks_and_partial_cancel(self):
        with self.subTest("完整任务短语"):
            self.assertEqual(push.parse_bounty_rule("mobile defense")["tasks"], ["MobDef"])
        old = Subscription(umo="fixture", platform="pc", event="裂隙", rule="九重天 生存")
        _, _, exact, fuzzy, _ = push.build_cancel_selector("fixture", ["fissures", "empyrean"])
        self.assertFalse(exact(old))
        with self.subTest("等价部分取消"):
            self.assertTrue(fuzzy(old))
        self.assertFalse(arbi.match_rule("totally-unknown", {"mission": "Survival"}))

    def test_unknown_wr_negative_keeps_weapon_identity(self):
        query = parser.parse_wr(["Rubico", "neg", "nonsense"])
        self.assertEqual((query.weapon, query.unrecognized_stats), ("Rubico", ["nonsense"]))
        query = parser.parse_wr(["Rubico", "Prime", "with", "neg"])
        self.assertEqual((query.weapon, query.require_negative), ("Rubico Prime", True))

    def test_community_bounty_full_path_wins(self):
        variants = [
            path
            for path in de_worldstate._job_meta()
            if "/eidolon/jobs/" in path and path.endswith("/attritionbountyext")
        ]
        narmer = next(path for path in variants if "/narmer/" in path)
        with i18n.use_lang("en"):
            for table in (None, "CetusBountyRewards"):
                with self.subTest(table=table):
                    job = dict(id="AttritionBountyExt123", jobTypePath=narmer, rewardTable=table)
                    out = de_worldstate.adapt_community_syndicate_missions(
                        [{"syndicateKey": "CetusSyndicate", "jobs": [job]}]
                    )[0]["jobs"][0]
                    self.assertEqual(out["jobTypePath"], narmer)
                    self.assertEqual(out["_jobName"], "FOR THE UNUM (NARMER)")
            out = de_worldstate.adapt_community_syndicate_missions(
                [{"syndicateKey": "CetusSyndicate", "jobs": [{"id": "AttritionBountyExt123"}]}]
            )[0]["jobs"][0]
            self.assertFalse(out.get("jobTypePath"))

    def test_unknown_reward_name_never_invents_blueprint(self):
        with i18n.use_lang("en"):
            self.assertEqual(formatters._bounty_reward_name("Test机体蓝图"), "Test机体蓝图")
            self.assertEqual(formatters.relic_reward_name("Test机体蓝图"), ui("term.missing"))
        with i18n.use_lang("zh"):
            self.assertEqual(formatters.relic_reward_name("Test机体蓝图"), "Test机体蓝图")

    def test_semantic_renderer_and_prices(self):
        first = {"asset": "/lotus/fixture/one"}
        second = {"asset": "/lotus/fixture/two"}
        prices = api_client.RewardPrices({}, {first["asset"]: {"ducats": 100, "plat": 0, "dpp": 0}})
        page = render.CardPage("relic", "relic_rewards", "VOID RELICS")
        title, lines = formatters.fmt_relic_rewards(
            "Lith A1",
            [
                {"name": "Same display", "rarity": "常见", "identity": first},
                {"name": "Same display", "rarity": "常见", "identity": second},
            ],
            prices,
            semantic=page,
        )
        self.assertEqual([row["platinum"] for row in page.records], [0, None])
        self.assertIn("0p", lines[2])
        self.assertIn("⟦g⟧Same display⟦/g⟧", lines[2])
        table = page.tables[0]
        i, _, _ = table.members[0]
        headers = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon")
        table.members[0] = (i, headers, True)
        lines[i] = "　" + "　".join(headers)
        page.kv(lines, "Eureka", "https://example.test at 12:30：ready", ": ")
        _, tables = render._card_table_blocks(lines, limited=True, semantic=page)
        self.assertEqual(tables[0][0], ("chip", "reward", "ducats", "value", "value"))
        self.assertIn(
            "**Eureka**: https://example.test at 12:30：ready",
            render.card_markdown(title, lines, semantic=page),
        )
        self.assertIn("https://example.test", render.text_card(title, lines, semantic=page))
        with tempfile.TemporaryDirectory(prefix="sdjk-semantic-render-") as tmp:
            renderer = render.ImageRenderer(Path(tmp))
            self.assertTrue(renderer.render("Unrelated heading", lines, semantic=page))

    def test_relic_order_visible_in_image_text_and_markdown(self):
        from test_card_locale_audit import AuditRenderer

        with tempfile.TemporaryDirectory() as tmp, i18n.use_lang("en"):
            renderer = AuditRenderer(Path(tmp), True)
            rows = [{"name": name, "rarity": "常见"} for name in ("Vega", "Mizar")]
            empty = render.CardPage("relic", "relic_rewards", "VOID RELICS")
            title, lines = formatters.fmt_relic_rewards("Lith A1", [], semantic=empty)
            self.assertEqual(lines, ["No reward data found for this relic"])
            self.assertFalse(empty.sections or empty.tables)
            self.assertTrue(renderer.render(title, lines, semantic=empty))
            for status in ("", "Seen in rotation"):
                page = render.CardPage("relic", "relic_rewards", "VOID RELICS")
                title, lines = formatters.fmt_relic_rewards(
                    "Lith A1", rows, status=status, semantic=page
                )
                self.assertTrue(renderer.render(title, lines, semantic=page))
                for output in (
                    " ".join(call["value"] for call in renderer.pages[-1]["texts"]),
                    render.text_card(title, lines, semantic=page),
                    render.card_markdown(title, lines, semantic=page),
                ):
                    values = ["Three Reward Slots", "Vega", "Mizar"]
                    if status:
                        values.insert(0, status)
                    self.assertEqual([output.count(value) for value in values], [1] * len(values))
                    self.assertEqual(
                        [output.index(value) for value in values], sorted(map(output.index, values))
                    )

    def test_audit_rejects_repeated_swapped_and_rethemed_paint(self):
        trace = {
            "texts": [
                {"value": text, "xy": [0, i]}
                for i, text in enumerate(["VOID RELICS", "Three Reward Slots", "Vega", "Mizar"])
            ],
            "tables": [],
        }
        base = {
            "images": ["fixture.png"],
            "pages": [trace],
            "text": [],
            "markdown": [],
            "buttons": [],
        }
        for action, expected in (
            ("missing and duplicate", "drawn_0"),
            ("duplicate", "drawn_0"),
            ("swapped", "drawn_0"),
            ("theme", "theme_0"),
        ):
            current = copy.deepcopy(base)
            texts = current["pages"][0]["texts"]
            if action == "missing and duplicate":
                texts[1] = texts[2]
            elif action == "duplicate":
                texts.append(texts[-1])
            elif action == "swapped":
                texts[2], texts[3] = texts[3], texts[2]
            else:
                texts[0]["value"] = "PART SOURCES"
            with self.subTest(action=action):
                self.assertIn(expected, _phase0b2_difference(base, current))

        font = {"origin": "subset", "weight": 400, "file": "NotoSansCJKsc-Subset-Regular.otf"}
        trace["fonts"] = {"regular": font, "bold": font}
        with tempfile.TemporaryDirectory() as tmp:
            _phase0b2_assets({"cases": [base]}, Path(tmp), "A")
            with self.assertRaises(AssertionError):
                _phase0b2_assets({"cases": [base]}, Path(tmp), "B")

    def test_audit_rejects_changed_png_with_identical_paint_records(self):
        from PIL import Image

        name = "relic/en/main-01.png"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base, candidate = root / "base", root / "candidate"
            for directory, color in ((base, "white"), (candidate, "black")):
                target = directory / name
                target.parent.mkdir(parents=True)
                Image.new("RGB", (32, 32), color).save(target)
            rows = [
                {
                    "route": route,
                    "lang": locale,
                    "case": "main",
                    "images": [],
                    "pages": [],
                    "text": [],
                    "markdown": [],
                    "buttons": [],
                }
                for route in parser.COMMAND_ALIASES
                for locale in ("zh", "en")
            ]
            relic = next(r for r in rows if (r["route"], r["lang"]) == ("relic", "en"))
            trace = {
                "file": name,
                "texts": [],
                "tables": [
                    {"cells": ["A", "B", "C", "D"], "header": True, "timer": "", "columns": []}
                ],
            }
            relic.update(images=[name], pages=[trace])
            wiki = next(r for r in rows if (r["route"], r["lang"]) == ("wiki", "en"))
            wiki["lines"] = []
            report = {
                "cases": rows,
                "summary": {
                    "baseline": {"zh": 59, "en": 59},
                    "failures": 0,
                    "skips": 0,
                    "visible_missing": 0,
                },
            }
            (base / "report.json").write_text(json.dumps(report))
            args = SimpleNamespace(
                base_a=base,
                candidate_a=candidate,
                base_b=base,
                candidate_b=candidate,
                out=root / "differences.json",
            )

            def compare(expected):
                (candidate / "report.json").write_text(json.dumps(report))
                with (
                    patch("asset_pack_cases._phase0b2_assets"),
                    self.assertRaisesRegex(AssertionError, "integrity differences"),
                ):
                    compare_phase0b2(args)
                fields = json.loads(args.out.read_bytes())["differences"][0]["fields"]
                self.assertIn(expected, fields)

            trace["png_sha256"] = digest((base / name).read_bytes())
            relic["images"][0] = trace["file"] = str(candidate / name)
            compare("png_integrity")
            relic["images"][0] = trace["file"] = name
            compare("png_integrity")
            trace["png_sha256"] = digest((candidate / name).read_bytes())
            compare("pixels_0")

    def test_archive_rejects_same_file_wrong_prefix_and_equal_swaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            required = (
                "main.py",
                "metadata.yaml",
                "_conf_schema.json",
                "requirements.txt",
                "README.md",
                "CHANGELOG.md",
                "core/__init__.py",
                "pages/sdjk/index.html",
                "views/sdjk/index.html",
                "views/fissure-watch/index.html",
                "views/loadout-compare/index.html",
            )
            expected = {name: b"fixture" for name in required}
            expected.update(
                {f"core/data/fixture-{i}.json": b"item" for i in range(170 - len(required))}
            )
            extra = "tests/not-runtime.py"
            projection = {**expected, extra: b"excluded"}
            commit_a, commit_b = "a" * 40, "b" * 40
            a, b = root / "a.zip", root / "b.zip"

            def archive(path, commit, files, prefix=None):
                timestamp = (2000, 1, 1, 0, 0, 0) if commit == commit_a else (2026, 11, 26, 0, 0, 0)
                with zipfile.ZipFile(path, "w") as out:
                    out.comment = commit.encode()
                    for name, value in files.items():
                        member = zipfile.ZipInfo(
                            f"{prefix or ('Warframe-SDJK-Bot-' + commit)}/{name}", timestamp
                        )
                        out.writestr(member, value)

            archive(a, commit_a, expected)
            archive(b, commit_b, expected)
            private_sha256 = digest(a.read_bytes())

            def verify(private=a, public=b):
                return _phase0b2_archives(
                    private, public, projection, commit_a, commit_b, private_sha256=private_sha256
                )

            verify()
            forged = root / "forged.zip"
            forged.write_bytes(b.read_bytes() + b"x")
            with self.subTest("公开归档追加一字节"), self.assertRaises(AssertionError):
                verify(private=forged)
            patched = BytesIO()
            with zipfile.ZipFile(b) as public, zipfile.ZipFile(patched, "w") as out:
                out.comment = commit_a.encode()
                for member in public.infolist():
                    clone = copy.copy(member)
                    clone.filename = member.filename.replace(commit_b, commit_a, 1)
                    out.writestr(clone, public.read(member))
            forged.write_bytes(patched.getvalue())
            with (
                self.subTest("公开归档换私有注释和前缀"),
                self.assertRaisesRegex(AssertionError, "私有归档整包 SHA-256 不一致"),
            ):
                verify(private=forged)
            with self.assertRaisesRegex(AssertionError, "两份独立"):
                verify(public=a)
            archive(b, commit_b, expected, prefix="wrong")
            with self.assertRaises(AssertionError):
                verify()
            swapped = expected.copy()
            swapped.pop("core/data/fixture-0.json")
            swapped[extra] = projection[extra]
            archive(a, commit_a, swapped)
            archive(b, commit_b, swapped)
            with self.assertRaisesRegex(AssertionError, "fixture-0"):
                verify()

    def test_wr_unknown_chinese_and_english_negatives(self):
        for text, unknown in (
            ("负 nonsense", "nonsense"),
            ("负乱词", "负乱词"),
            ("neg nonsense", "nonsense"),
        ):
            with self.subTest(text=text):
                query = parser.parse_wr(parser.parse("wr Rubico " + text).content)
                self.assertEqual(query.weapon, "Rubico")
                self.assertEqual(query.unrecognized_stats, [unknown])

    def test_arbitration_legacy_mobile_defense_round_trip(self):
        rule = push.canonical_rule("arbitration", "mobile defense")
        disk = push.compatible_rule("arbitration", rule, "mobile defense")
        self.assertEqual(disk, "mobile_defense")
        self.assertEqual(push.canonical_rule("arbitration", disk), rule)
        self.assertEqual(arbi.parse_rule(disk), arbi.parse_rule("mobile defense"))

    def test_semantic_fissure_timer_and_type(self):
        expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        page = render.CardPage("fissures", "fissure", "VOID FISSURES")
        _, lines = formatters.fmt_fissures(
            [
                {
                    "tier": "Lith",
                    "node": "Fixture",
                    "missionType": "Survival",
                    "missionKey": "survival",
                    "expiry": expiry,
                }
            ],
            semantic=page,
        )
        _, tables = render._card_table_blocks(lines, limited=True, semantic=page)
        self.assertEqual(tables[0][0][-1], "timer")
        self.assertEqual(tables[0][0][1], "mission")
        self.assertTrue(tables[0][2][-1][2])


if __name__ == "__main__":
    unittest.main()
