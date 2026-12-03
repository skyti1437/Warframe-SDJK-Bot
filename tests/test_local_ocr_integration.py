"""本地紫卡 OCR 的指令/面板/卸载集成；离线、无真实推理或下载。"""

from __future__ import annotations

import ast
import asyncio
import base64
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import i18n, local_ocr as ocr, matching, search  # noqa: E402
from core import riven_ocr_reader as reader  # noqa: E402
from core.api_client import WarframeClient  # noqa: E402
from core.commands.base import Reply  # noqa: E402
from core.commands.riven import RivenCommands  # noqa: E402
from core.commands.vision import VisionCommands  # noqa: E402
from core.local_ocr_install import LocalOCRInstaller  # noqa: E402
from core.local_riven_ocr import analyze_raw  # noqa: E402
from core.local_riven_ocr.replay_logic import confirm_local_reads  # noqa: E402
from core.local_riven_ocr.weapon_identity import build_catalog  # noqa: E402
from core.parser import parse  # noqa: E402
from core.webpanel import WebPanel  # noqa: E402
from test_local_ocr_install import DARWIN_TAGS, linux_tags, simulated_host  # noqa: E402
from test_local_riven_ocr import en_card, tc_raw  # noqa: E402

IMAGE = "data:image/png;base64," + base64.b64encode(b"synthetic-image-boundary").decode()


class Commands(VisionCommands, RivenCommands):
    """真实mixin组合，仅替换I/O边界；渠道调用为可断言的AsyncMock。"""

    def __init__(self, manager):
        self.cfg = {}
        self.local_ocr = manager
        self._ocr_busy = set()
        self._ocr_last = {"sender": 123}
        self.client = SimpleNamespace()
        self._vision_race_json = AsyncMock(side_effect=self.cloud_result)
        self._normalize_llm_stats = Mock(side_effect=AssertionError("待确认结果不得估价"))

    @staticmethod
    async def cloud_result(*_args, task, **_kwargs):
        if task == "riven_json":
            return {"weapon": "合成武器", "positive": [["暴击", 17.25]]}
        return {"lines": ["+17.25% 暴击几率"]}

    def _riven_vision_providers(self):
        return [SimpleNamespace(id="synthetic-cloud-boundary")]

    def _cfg_str(self, _key):
        return ""

    def _event_has_image(self, _event):
        return True

    def _vision_gate(self, _event, _label, *, task="scan"):
        return None, "sender"

    async def _image_data_urls(self, _event):
        return [IMAGE]


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = ocr.LocalRivenOCR(self.root / "data", ROOT)
        self.installer = LocalOCRInstaller(self.root / "data", ROOT)
        self.addAsyncCleanup(self.manager.close)
        self.addAsyncCleanup(self.installer.close)
        self.commands = Commands(self.manager)
        self.plugin = SimpleNamespace(local_ocr=self.manager, local_ocr_installer=self.installer)
        self.panel = WebPanel(self.plugin, "synthetic_ocr_plugin")
        self.panel._body = AsyncMock(return_value={})
        self.addCleanup(self.panel.close)
        self.spawn = patch(
            "asyncio.create_subprocess_exec", side_effect=AssertionError("禁止真实子进程/OCR")
        )
        self.spawn.start()
        self.addCleanup(self.spawn.stop)
        self.payload = {
            "engine": "rapidocr",
            "python": sys.executable,
            "model_dir": str(self.root / "models"),
            "revision": 0,
        }

    def seed_enabled(self, checked=True):
        data = {**self.manager._default(), **self.payload, "enabled": True, "check_ok": checked}
        self.manager.path.parent.mkdir(parents=True)
        self.manager.path.write_text(json.dumps(data), encoding="utf-8")

    async def post(self, method, body):
        self.panel._body.return_value = body
        return await getattr(self.panel, method)()

    async def test_disabled_preserves_both_legacy_cloud_reads(self):
        result = await self.commands._extract_riven_from_image(IMAGE)
        self.assertNotIn("_local_ocr", result)
        self.assertEqual(result["weapon"], "合成武器")
        self.assertEqual(result["lines"], ["+17.25% 暴击几率"])
        calls = self.commands._vision_race_json.await_args_list
        self.assertCountEqual(
            [call.kwargs["task"] for call in calls], ["riven_json", "riven_lines"]
        )
        self.assertFalse(self.manager.path.parent.exists())

    async def test_enabled_unchecked_and_invalid_image_never_use_cloud(self):
        self.seed_enabled(checked=None)
        result = await self.commands._extract_riven_from_image(IMAGE)
        self.assertEqual(result["_local_ocr"]["state"], "unchecked")
        result = await self.commands._extract_riven_from_image(
            "https://not-fetched.invalid/image.png"
        )
        self.assertEqual(result["_local_ocr"]["state"], "invalid_image")
        self.commands._vision_race_json.assert_not_awaited()

    async def test_corrupt_configuration_is_preserved_and_never_uses_cloud(self):
        self.manager.path.parent.mkdir(parents=True)
        self.manager.path.write_text("{broken", encoding="utf-8")
        result = await self.commands._extract_riven_from_image(IMAGE)
        self.assertEqual(result["_local_ocr"]["state"], "invalid_config")
        self.commands._vision_race_json.assert_not_awaited()
        self.assertEqual(self.manager.path.read_text(), "{broken")

    async def test_enabled_local_error_does_not_fall_back_to_cloud(self):
        self.seed_enabled()
        with patch.object(
            ocr, "resource_snapshot", return_value={"ok": False, "message": "合成资源不足"}
        ):
            result = await self.commands._extract_riven_from_image(IMAGE)
        self.assertEqual(result["_local_ocr"]["state"], "resources")
        self.commands._vision_race_json.assert_not_awaited()

    async def test_partial_riven_handler_returns_review_before_analysis_or_price(self):
        self.seed_enabled()
        observation = {
            "ok": True,
            "state": "partial",
            "recognition_state": "partial",
            "structured": {"weapon": "合成武器", "lines": ["+17.25% 暴击几率"]},
            "recognition_reasons": ["未知前缀待确认"],
        }
        with patch.object(
            self.manager, "recognize", new=AsyncMock(return_value=observation)
        ) as recognize:
            reply = await self.commands._h_riven_analysis(
                SimpleNamespace(content=[]),
                SimpleNamespace(unified_msg_origin="synthetic-origin"),
                "qq",
            )
        self.assertIn("尚未用于估价", reply.raw_text)
        self.assertIn("+17.25% 暴击几率", reply.raw_text)
        self.assertNotIn("未知前缀待确认", reply.raw_text)
        self.assertEqual(self.commands._ocr_busy, set())
        self.assertNotIn("sender", self.commands._ocr_last)
        recognize.assert_awaited_once_with(b"synthetic-image-boundary")
        self.commands._normalize_llm_stats.assert_not_called()
        self.commands._vision_race_json.assert_not_awaited()

    async def test_repeated_conflicting_fields_stay_pending_at_command_entry(self):
        self.seed_enabled()
        for line in (
            "9%+88%暴击伤害",
            "MR13+88%暴击伤害",
            "未知文字+88%暴击伤害",
            "+88秒暴击伤害",
            "暴击伤害+88米",
            "+88%%暴击伤害",
            "+88%米暴击伤害",
            "+88%暴击伤害3",
            "+88%暴击伤害-",
            "×59%多重射击",
        ):
            with self.subTest(line=line):
                raw = tc_raw(("欧玛 Synth",), (line, "+66%攻击速度", "-27%重击效率"))
                first, second = analyze_raw(raw), analyze_raw(raw)
                observed = confirm_local_reads(first, second)
                self.assertNotEqual(observed["recognition_state"], "accepted")
                self.assertEqual(observed["raw"], raw)
                with patch.object(self.manager, "recognize", new=AsyncMock(return_value=observed)):
                    reply = await self.commands._read_riven_image(None, None, "qq", False, 0)
                self.assertIsInstance(reply, Reply)
        self.commands._normalize_llm_stats.assert_not_called()
        self.commands._vision_race_json.assert_not_awaited()

    def test_crop_confirmation_requires_same_row_order_including_interleaved_polarity(self):
        title = ("欧玛 Synth",)
        first = analyze_raw(tc_raw(title, ("0+88%暴击伤害", "+66%攻击速度", "-27%重击效率")))
        same = analyze_raw(tc_raw(title, ("6+88%暴击伤害", "+66%攻击速度", "-27%重击效率")))
        moved = analyze_raw(tc_raw(title, ("6+88%暴击伤害", "-27%重击效率", "+66%攻击速度")))
        self.assertEqual(confirm_local_reads(first, same)["recognition_state"], "accepted")
        conflict = confirm_local_reads(first, moved)
        self.assertEqual(conflict["recognition_state"], "partial")
        self.assertFalse(conflict["local_verification"]["fields_agree"])

    async def test_splice_title_alone_still_blocks_matching_crop_at_command_entry(self):
        self.seed_enabled()
        raw = en_card(["Strun ???"], ["+100% Critical Damage", "+120% Multishot"])
        observed = confirm_local_reads(analyze_raw(raw), analyze_raw(raw))
        self.assertEqual(observed["recognition_state"], "partial")
        with patch.object(self.manager, "recognize", new=AsyncMock(return_value=observed)):
            reply = await self.commands._read_riven_image(None, None, "qq", False, 0)
        self.assertIn("尚未用于估价", reply.raw_text)
        self.commands._vision_race_json.assert_not_awaited()

    def test_damaged_geometry_cannot_silently_remove_a_trait(self):
        for quad in (
            [],
            [[0, 0], [1, 1]],
            [[0, 0]] * 4,
            [[float("nan"), 0]] * 4,
            [[1, 1], [20, 20], [20, 20], [1, 1]],
            [[1, 1], [20, 1], [1, 20], [20, 20]],
            [[700, 20], [760, 20], [760, 40], [700, 40]],
        ):
            raw = tc_raw(("欧玛 Synth",), ("+88%暴击伤害", "+66%攻击速度", "-27%重击效率"))
            raw["rows"][3]["quad"] = quad
            with self.subTest(quad=quad), self.assertRaises(ValueError):
                analyze_raw(raw)

    def test_weapon_correction_checks_traditional_candidates_and_preserves_digits(self):
        catalog = build_catalog(
            {"entries": {en: {"riven_type": "rifle"} for en in ("First", "Second")}},
            {"by_name": {"First": "first", "Second": "second"}},
            {"pairs": [["First", "合成步枪"]]},
            traditional={"names": {"Second": "合盛步枪"}},
        )
        stats = ("+178.2%暴击伤害", "+133.7%多重射击", "-29.7%装填速度")
        with patch("core.local_riven_ocr.weapon_identity.load_catalog", return_value=catalog):
            for name in ("合咸步枪", "合3步枪"):
                observed = analyze_raw(tc_raw((name + " Synth",), stats))
                self.assertEqual(observed["recognition_state"], "partial")
                self.assertFalse(observed["name_normalized"])
                self.assertEqual(observed["structured"]["weapon"], name)
                candidates = observed["trace"]["weapon_name_normalization"]["candidates"]
                if name == "合咸步枪":
                    self.assertEqual(len(candidates), 2)
                    self.assertTrue(all(item["numeric"]["feasible"] for item in candidates))
                else:
                    self.assertEqual(candidates, [])
            for title, identity in (("合成步枪", "First"), ("合盛步枪", "Second")):
                observed = analyze_raw(tc_raw((title + " Synth",), stats))
                self.assertEqual(observed["recognition_state"], "accepted")
                self.assertEqual(observed["structured"]["weapon_id"], identity)

    def test_lowercase_multiword_english_weapon_retains_canonical_id(self):
        raw = en_card(["dual toxocyst", "Acri-cron"], ["+100% Critical Damage", "+120% Multishot"])
        observed = analyze_raw(raw)
        self.assertEqual(observed["recognition_state"], "accepted")
        self.assertEqual(observed["structured"]["weapon_id"], "Dual Toxocyst")

    async def test_traditional_card_transports_canonical_ids_and_renders_without_locale_pack(self):
        self.seed_enabled()
        del self.commands._normalize_llm_stats
        entries = json.loads((ROOT / "core/data/dispositions_rivenmirror.json").read_text())[
            "entries"
        ]
        client = WarframeClient.__new__(WarframeClient)
        client.wm_riven_weapons = AsyncMock(
            return_value=[{"en": en, **row} for en, row in entries.items()]
        )
        self.commands.client = client
        self.commands._riven_analysis_price = AsyncMock(return_value=None)
        title = ("赤毒 布拉瑪", "Parcitis")
        stats = ("+178.2% 暴擊傷害", "+133.7% 多重射擊", "+53.5% 武器後座力")
        raw_card = analyze_raw(tc_raw(title, stats, "09 G"))
        cloud = reader.decode_text("\n".join((*title, *stats, "精通段位13 09 G")))
        blank = self.commands._riven_text_input(parse("紫卡分析"))
        matrix = (
            ("zh", i18n.BUILTIN_REGISTRY, "布拉玛", "暴伤"),
            ("en", i18n.BUILTIN_REGISTRY, "Kuva Bramma", "Critical Damage"),
            ("tc", i18n.riven_tc_registry(i18n.BUILTIN_REGISTRY), "赤毒 布拉瑪", "暴擊傷害"),
        )
        for language, registry, weapon_label, stat_label in matrix:
            with (
                self.subTest(language=language),
                i18n.use_registry(registry),
                i18n.use_lang(language),
            ):
                typed = parse("紫卡分析 赤毒・布拉瑪 " + " ".join(stats))
                self.assertEqual(self.commands._riven_text_input(typed).weapon, "Kuva Bramma")
                typed_reply = await self.commands._h_riven_analysis(typed, None, "pc")
                cloud_data = copy.deepcopy(cloud.data)
                with patch.object(self.manager, "recognize", new=AsyncMock(return_value=raw_card)):
                    local_data = await self.commands._extract_riven_from_image(IMAGE)
                self.assertEqual(local_data["weapon_id"], "Kuva Bramma")
                self.assertEqual(local_data["positive"][0], ["crit_damage", 178.2])
                self.assertEqual(local_data["negative"], [["recoil", 53.5]])
                for image_data in (local_data, cloud_data):
                    fields = await self.commands._finish_riven_analysis(
                        blank, image_data, "pc", False, 0, check_only=True
                    )
                    self.assertEqual(
                        fields,
                        reader.Fields(
                            [("crit_damage", 178.2), ("multishot", 133.7)],
                            [("recoil", 53.5)],
                            0,
                            "Kuva Bramma",
                        ),
                    )
                    reply = await self.commands._finish_riven_analysis(
                        blank, image_data, "pc", False, 0
                    )
                    self.assertIn(weapon_label, "\n".join(reply.lines))
                    self.assertIn(stat_label, "\n".join(reply.lines))
                self.assertIn(weapon_label, "\n".join(typed_reply.lines))
                self.assertIn(stat_label, "\n".join(typed_reply.lines))
        self.assertNotIn("tc", i18n.BUILTIN_REGISTRY.views)

    async def test_official_variants_resolve_independently_of_output_locale(self):
        entries = json.loads((ROOT / "core/data/dispositions_rivenmirror.json").read_text())[
            "entries"
        ]
        client = WarframeClient.__new__(WarframeClient)
        client.wm_riven_weapons = AsyncMock(
            return_value=[{"en": en, **row} for en, row in entries.items()]
        )
        for name, canonical in (
            ("赤毒布拉瑪", "Kuva Bramma"),
            ("勾瘩・孢索肢囊", "Coda Bassocyst"),
            ("信條弧電離子槍", "Tenet Arca Plasmor"),
            ("教條 弧電離子槍", "Tenet Arca Plasmor"),
            ("亡魂 伊格尼斯", "Ignis Wraith"),
            ("破壞者布萊頓", "Braton Vandal"),
            ("稜鏡 空刃", "Prisma Skana"),
        ):
            with self.subTest(name=name):
                self.assertEqual((await client.resolve_riven_weapon(name))["en"], canonical)
                self.assertEqual(search.best(name)["en"], canonical)

    def _riven_table(self):
        entries = json.loads((ROOT / "core/data/dispositions_rivenmirror.json").read_text())[
            "entries"
        ]
        client = WarframeClient.__new__(WarframeClient)
        rows = [{"en": en, **row} for en, row in entries.items()]
        client.wm_riven_weapons = AsyncMock(return_value=rows)
        client.alias_lookup = Mock(return_value=None)
        self.commands.client = client
        self.commands._riven_analysis_price = AsyncMock(return_value=None)
        return entries

    async def _riven_labels(self, query):
        analysis = await self.commands._h_riven_analysis(
            parse(f"紫卡分析 {query} G伤53.5 触时118.8"), None, "pc"
        )
        ranges = await self.commands._h_riven_ranges(parse(f"词条范围 {query}"), None, "pc")
        splice = await self.commands._h_riven_splice(parse(f"紫卡融合 {query}"), None, "pc")
        disp = await self.commands._h_disposition(parse(f"紫卡倾向 {query}"), None, "pc")
        return analysis.lines[0], ranges.title, splice.lines[0], disp.lines[0]

    async def test_official_names_through_four_riven_commands(self):
        entries = self._riven_table()
        names = matching.riven_tc_names()
        self.assertEqual(len(names), 632)
        cases = [
            *names.items(),
            ("Ack & Brunt", "认知 & 冲击"),
            ("Tenet Flux Rifle", "Tenet Flux Rifle"),
            ("Deth Machine Rifle", "Deth Machine Rifle"),
            ("Prime Laser Rifle", "Prime Laser Rifle"),
            ("Tombfinger (Secondary)", "Tombfinger (Secondary)"),
            ("Kuva Bramma", "赤毒布拉瑪"),
            ("Tenet Arca Plasmor", "信條弧電離子槍"),
            ("Coda Bassocyst", "勾瘩・孢索肢囊"),
        ]
        with i18n.use_lang("en"):
            for canonical, query in cases:
                with self.subTest(query=query):
                    analysis, ranges, splice, disp = await self._riven_labels(query)
                    name = analysis.removeprefix("◆ Weapon: ").partition("｜")[0]
                    if canonical in entries:
                        self.assertEqual(name, canonical)
                    else:
                        self.assertIn(
                            name, [key for key in entries if key.startswith(canonical + " (")]
                        )
                    self.assertTrue(ranges.startswith(name + " Riven Stat Ranges"), ranges)
                    self.assertTrue(splice.startswith("◆ Applies to: " + name + " ("), splice)
                    self.assertTrue(disp.startswith("◆ " + name + ": Disposition"), disp)
                    if canonical in {
                        "Catchmoon",
                        "Gaze",
                        "Rattleguts",
                        "Sporelacer",
                        "Tombfinger",
                        "Vermisplicer",
                    }:
                        self.assertTrue(splice.endswith("(Pistol)"))
                        self.assertTrue(disp.endswith("Kitgun"), disp)
        with i18n.use_registry(i18n.riven_tc_registry(i18n.BUILTIN_REGISTRY)), i18n.use_lang("tc"):
            for canonical, tc in names.items():
                with self.subTest(canonical=canonical):
                    analysis, ranges, splice, disp = await self._riven_labels(tc)
                    name = analysis.removeprefix("◆ 武器：").partition("｜")[0]
                    if canonical not in entries and name.startswith(tc + "（"):
                        self.assertTrue(name.endswith("）"))
                    else:
                        self.assertEqual(name, tc)
                    self.assertTrue(ranges.startswith(name + " 裂罅詞條範圍"), ranges)
                    self.assertTrue(splice.startswith("◆ 適用：" + name + "（"), splice)
                    self.assertTrue(disp.startswith("◆ " + name + "：傾向"), disp)

    async def test_missing_pool_and_ambiguous_name(self):
        self._riven_table()
        with patch("core.riven_pools.class_pool", return_value={}):
            ranges = await self.commands._h_riven_ranges(parse("词条范围 Braton"), None, "pc")
            self.assertIn("缺少词条池数据", ranges.lines)
            analysis = await self.commands._h_riven_analysis(
                parse("紫卡分析 Braton G伤53.5 触时118.8"), None, "pc"
            )
            self.assertEqual(analysis.riven_splice["reasons"], ["pool_unavailable"])
        with patch.object(matching, "riven_tc_ids", return_value=("one", "two")):
            ambiguous = await self.commands._h_riven_analysis(
                parse("紫卡分析 同名武器 G伤53.5 触时118.8"), None, "pc"
            )
            self.assertIsNone(ambiguous.riven_splice)
            self.assertTrue(any("武器" in line for line in ambiguous.lines))

    async def test_inferred_slot_and_numeric_boundaries(self):
        self._riven_table()
        card = await self.commands._h_riven_analysis(
            parse("紫卡分析 Braton 暴率168.7 暴伤135 多重101.2"), None, "pc"
        )
        self.assertIn("3正1负", "\n".join(card.lines))
        self.assertEqual(sum("▲" in line for line in card.lines), 3)
        self.assertFalse(any("▼" in line for line in card.lines))
        self.assertEqual(card.riven_splice["status"], "incomplete")
        for tok in ("暴率" + "9" * 400, "d" + "9" * 400 + " 暴率178.2"):
            msg = parse(f"紫卡分析 Braton {tok} 多重106.9")
            reply = await self.commands._h_riven_analysis(msg, None, "pc")
            self.assertIn("数值不合法", reply.lines[0])
        self.commands._riven_analysis_price.assert_not_awaited()

        targets = []
        typed = self.commands._riven_text_input(
            parse("紫卡分析 Vesper 77 Critical Damage 120 Multishot 100 vs Grineer 180级"),
            target_args=targets,
        )
        self.assertEqual(
            (typed.weapon, typed.positive),
            ("Vesper 77", [("crit_damage", 120), ("multishot", 100)]),
        )
        self.assertEqual(targets, ["vs", "Grineer", "180级"])

    async def test_dispatch_tc_analysis_without_installed_pack(self):
        from test_card_locale_audit import AuditHost, AuditRenderer, prepare_player_host
        from test_message_output import Event, Plain

        host = AuditHost(self.root, AuditRenderer(self.root / "dispatch-cards", False))
        self.addAsyncCleanup(host.asset_packs.close)
        self.addAsyncCleanup(host.client._http.aclose)
        prepare_player_host(host)
        self.assertNotIn("tc", (await host.locales.request()).views)
        host._riven_analysis_price = AsyncMock(return_value=None)
        event = Event(
            platform="fixture", text="紫卡分析 絕路 Prime 暴擊傷害180 多重射擊134 -變焦36 -tc -w"
        )
        results = [result async for result in host.on_message(event)]
        text = "\n".join(
            segment.text
            for result in results
            for segment in result.chain
            if isinstance(segment, Plain)
        )
        self.assertTrue(event.stopped)
        self.assertIn("裂罅分析", text)
        self.assertIn("絕路 Prime", text)
        self.assertIn("暴擊傷害", text)
        self.assertNotIn("tc", (await host.locales.request()).views)

    async def test_fallback_accepts_local_result_after_business_validation(self):
        self.seed_enabled()
        self.commands.cfg.update(riven_local_cloud_fallback=True, riven_single_ocr=True)
        observation = {"state": "accepted", "structured": {"weapon": "合成武器"}}
        fields = reader.Fields([("crit_chance", 17.25)], [], 0)
        with (
            patch.object(self.manager, "recognize", new=AsyncMock(return_value=observation)),
            patch.object(
                self.commands, "_finish_riven_analysis", new=AsyncMock(return_value=fields)
            ) as validate,
            patch.object(reader, "read", new=AsyncMock()) as single,
        ):
            data = await self.commands._read_riven_image(None, None, "qq", False, 0)
        self.assertIs(data["_local_ocr"], observation)
        validate.assert_awaited_once_with(
            None, data, "qq", False, 0, check_only=True, for_search=False
        )
        single.assert_not_awaited()
        self.commands._vision_race_json.assert_not_awaited()

    async def test_fallback_routes_rejected_local_result_to_saved_cloud_mode(self):
        self.seed_enabled()
        self.commands.cfg.update(riven_local_cloud_fallback=True, vision_provider_id_riven="cloud")
        for state in ("partial", "local_error", "invalid_image", "accepted"):
            for single_ocr in (True, False):
                with self.subTest(state=state, single_ocr=single_ocr):
                    self.commands.cfg["riven_single_ocr"] = single_ocr
                    self.commands._vision_race_json.reset_mock()
                    observation = {"state": state, "structured": {"weapon": "本地结果"}}

                    async def cloud(*_args):
                        recognize.assert_awaited_once()
                        self.assertEqual(validate.await_count, int(state == "accepted"))
                        return {"weapon": "云端结果", "_recognition": {"views": 1}}, ""

                    with (
                        patch.object(
                            self.manager, "recognize", new=AsyncMock(return_value=observation)
                        ) as recognize,
                        patch.object(
                            self.commands,
                            "_finish_riven_analysis",
                            new=AsyncMock(return_value=Reply()),
                        ) as validate,
                        patch.object(
                            self.commands, "_try_get_provider", return_value=self.commands
                        ) as provider,
                        patch.object(reader, "read", new=AsyncMock(side_effect=cloud)) as single,
                        patch.object(
                            self.commands,
                            "_extract_riven_from_image",
                            wraps=self.commands._extract_riven_from_image,
                        ) as extract,
                    ):
                        data = await self.commands._read_riven_image(None, None, "qq", False, 0)
                    recognize.assert_awaited_once_with(b"synthetic-image-boundary")
                    self.assertEqual(validate.await_count, int(state == "accepted"))
                    self.assertNotIn("_local_ocr", data)
                    self.assertIs(data["_recognition"]["local_fallback"], True)
                    self.assertEqual(data["_recognition"]["local_rejected_state"], state)
                    self.assertEqual(extract.await_args_list[0].kwargs, {"read_properties": False})
                    if single_ocr:
                        self.assertEqual(extract.await_count, 1)
                        provider.assert_called_once_with("cloud")
                        self.assertEqual(single.await_args.args[:2], (self.commands, IMAGE))
                        self.assertEqual(
                            single.await_args.args[3], self.commands._RIVEN_LINE_PROMPT
                        )
                        self.assertEqual(data["_recognition"]["views"], 1)
                        self.commands._vision_race_json.assert_not_awaited()
                    else:
                        single.assert_not_awaited()
                        self.assertEqual(extract.await_count, 2)
                        self.assertEqual(
                            extract.await_args.kwargs,
                            {"read_properties": False, "skip_local": True},
                        )
                        self.assertCountEqual(
                            [
                                call.kwargs["task"]
                                for call in self.commands._vision_race_json.await_args_list
                            ],
                            ["riven_json", "riven_lines"],
                        )

    async def test_single_cloud_fallback_adds_search_pips_and_refunds_failure(self):
        self.seed_enabled()
        self.commands.cfg.update(riven_local_cloud_fallback=True, riven_single_ocr=True)
        with (
            patch.object(
                self.manager, "recognize", new=AsyncMock(return_value={"state": "partial"})
            ),
            patch.object(
                reader,
                "read",
                new=AsyncMock(side_effect=[({"weapon": "合成武器"}, ""), (None, "unconfirmed")]),
            ),
            patch.object(
                self.commands, "_detect_single_card_pips", new=AsyncMock(return_value=5)
            ) as pips,
        ):
            data = await self.commands._read_riven_image(
                None, None, "qq", False, 0, for_search=True
            )
            reply = await self.commands._read_riven_image(
                None, None, "qq", False, 0, for_search=True
            )
        self.assertEqual(data["_single_card_pips"], 5)
        pips.assert_awaited_once_with(IMAGE)
        self.assertEqual(reply.raw_text, reader.reason_message("unconfirmed"))
        self.assertNotIn("sender", self.commands._ocr_last)
        self.commands._vision_race_json.assert_not_awaited()

    async def test_preview_and_pure_local_and_corruption_never_fall_back(self):
        self.seed_enabled()
        self.commands.cfg.update(riven_local_cloud_fallback=True, riven_single_ocr=True)
        preview = {"state": "partial", "structured": {"lines": ["+15% → +25% 暴击几率"]}}
        with (
            patch.object(reader, "read", new=AsyncMock()) as single,
            patch.object(
                self.manager, "recognize", new=AsyncMock(return_value=preview)
            ) as recognize,
            patch.object(self.commands, "_finish_riven_analysis", new=AsyncMock()) as validate,
        ):
            reply = await self.commands._read_riven_image(None, None, "qq", False, 0)
            self.assertEqual(reply.raw_text, reader.reason_message("upgrade_preview"))
            self.assertNotIn("sender", self.commands._ocr_last)
            self.commands.cfg["riven_local_cloud_fallback"] = False
            recognize.return_value = {"state": "local_error"}
            self.assertIsInstance(
                await self.commands._read_riven_image(None, None, "qq", False, 0), Reply
            )
            self.commands.cfg["riven_local_cloud_fallback"] = True
            self.manager.path.write_text("{broken", encoding="utf-8")
            recognize.return_value = {"state": "invalid_config"}
            self.assertIsInstance(
                await self.commands._read_riven_image(None, None, "qq", False, 0), Reply
            )
            self.assertEqual(self.manager.path.read_text(), "{broken")
        validate.assert_not_awaited()
        single.assert_not_awaited()
        self.commands._vision_race_json.assert_not_awaited()

    async def test_status_is_complete_default_off_and_has_no_startup_side_effect(self):
        status = await self.panel.riven_ocr_status()
        self.assertTrue(status["ok"])
        self.assertTrue(status["implemented"])
        self.assertFalse(status["enabled"])
        self.assertEqual(status["engine"], "")
        self.assertIsNone(status["check_ok"])
        self.assertEqual(status["revision"], 0)
        self.assertEqual(status["engines"][0]["id"], "rapidocr")
        self.assertFalse(self.manager.path.parent.exists())
        self.assertFalse((self.root / "data/riven-ocr").exists())

    async def test_save_check_enable_cas_and_save_disables_again(self):
        saved = await self.post("riven_ocr_save", self.payload)
        self.assertTrue(saved["ok"])
        self.assertFalse(saved["enabled"])
        self.assertIsNone(saved["check_ok"])
        self.assertGreater(saved["revision"], 0)
        stale = await self.post("riven_ocr_save", self.payload)
        self.assertFalse(stale["ok"])
        self.assertEqual(stale["code"], "revision_conflict")
        not_ready = await self.post(
            "riven_ocr_enable", {"enabled": True, "revision": saved["revision"]}
        )
        self.assertFalse(not_ready["ok"])
        with patch.object(
            self.manager,
            "_check_settings",
            new=AsyncMock(return_value={"ok": True, "message": "合成检查通过"}),
        ):
            checked = await self.post("riven_ocr_check", self.payload)
        self.assertTrue(checked["ok"])
        self.assertTrue(checked["check_ok"])
        self.assertEqual(checked["findings"], ["合成检查通过"])
        status = await self.panel.riven_ocr_status()
        self.assertTrue(status["check_ok"])
        self.assertFalse(status["enabled"])
        enabled = await self.post(
            "riven_ocr_enable", {"enabled": True, "revision": status["revision"]}
        )
        self.assertTrue(enabled["enabled"])
        saved_again = await self.post(
            "riven_ocr_save", {**self.payload, "revision": enabled["revision"]}
        )
        self.assertFalse(saved_again["enabled"])
        self.assertIsNone(saved_again["check_ok"])

    async def test_check_failure_is_completed_request_with_false_check_and_no_enable(self):
        await self.post("riven_ocr_save", self.payload)
        with patch.object(
            self.manager,
            "_check_settings",
            new=AsyncMock(return_value={"ok": False, "message": "合成版本不符"}),
        ):
            checked = await self.post("riven_ocr_check", self.payload)
        self.assertTrue(checked["ok"])
        self.assertFalse(checked["check_ok"])
        self.assertEqual(checked["findings"], ["合成版本不符"])
        self.assertFalse((await self.panel.riven_ocr_status())["enabled"])

    async def test_try_requires_literal_confirmation_and_valid_data_url(self):
        with patch.object(
            self.manager, "recognize", new=AsyncMock(return_value={"ok": True, "state": "partial"})
        ) as recognize:
            for confirmed in (None, False, "true", 1):
                result = await self.post(
                    "riven_ocr_try", {"confirmed": confirmed, "image_data_url": IMAGE}
                )
                self.assertEqual(result["code"], "confirmation_required")
            invalid = await self.post(
                "riven_ocr_try",
                {
                    "confirmed": True,
                    "revision": 0,
                    "image_data_url": "https://not-fetched.invalid/card",
                },
            )
            self.assertEqual(invalid["code"], "invalid_image")
            recognize.assert_not_awaited()
            result = await self.post(
                "riven_ocr_try", {"confirmed": True, "revision": 0, "image_data_url": IMAGE}
            )
            self.assertEqual(result["state"], "partial")
            recognize.assert_awaited_once_with(b"synthetic-image-boundary", expected_revision=0)

    async def test_try_requires_safe_integer_revision_before_decoding_or_recognition(self):
        with (
            patch.object(self.manager, "recognize", new=AsyncMock()) as recognize,
            patch.object(ocr, "decode_image_data_url") as decode,
        ):
            for revision in (None, False, True, -1, 1.0, "0", 2**53):
                result = await self.post(
                    "riven_ocr_try",
                    {"confirmed": True, "revision": revision, "image_data_url": IMAGE},
                )
                self.assertEqual(result["code"], "invalid_revision")
                self.assertNotIn("configuration_revision", result)
            result = await self.post("riven_ocr_try", {"confirmed": True, "image_data_url": IMAGE})
            self.assertEqual(result["code"], "invalid_revision")
            decode.assert_not_called()
            recognize.assert_not_awaited()

    async def test_try_stale_window_cannot_start_recognition_under_new_configuration(self):
        self.seed_enabled()
        stale = self.manager.status()["revision"]
        await self.manager.enable(False, stale)
        await self.manager.enable(True, self.manager.status()["revision"])
        with patch.object(ocr, "resource_snapshot") as resources:
            result = await self.post(
                "riven_ocr_try", {"confirmed": True, "revision": stale, "image_data_url": IMAGE}
            )
            resources.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertEqual(result["state"], "revision_conflict")
        self.assertEqual(result["configuration_revision"], self.manager.status()["revision"])

    async def test_try_reports_manager_configuration_revision_without_relabeling(self):
        self.seed_enabled()
        revision = self.manager.status()["revision"]
        with patch.object(
            ocr, "resource_snapshot", return_value={"ok": False, "message": "合成资源不足"}
        ):
            result = await self.post(
                "riven_ocr_try", {"confirmed": True, "revision": revision, "image_data_url": IMAGE}
            )
        self.assertEqual(result["state"], "resources")
        self.assertEqual(result["configuration_revision"], revision)

    async def test_install_has_zero_work_until_explicit_confirmation_and_does_not_enable(self):
        before = await self.panel.riven_ocr_status()
        with patch.object(self.installer, "_run", new=AsyncMock()) as install_run:
            for confirmed in (None, False, "true", 1):
                rejected = await self.post("riven_ocr_install", {"confirmed": confirmed})
                self.assertFalse(rejected["accepted"])
                self.assertEqual(rejected["reason"], "confirmation_required")
            idle = await self.panel.riven_ocr_install_status()
            self.assertFalse(idle["running"])
            install_run.assert_not_awaited()
            self.assertFalse(self.installer.root.exists())
            with patch.object(self.installer, "_manifest", return_value=({}, [], "synthetic-sha")):
                accepted = await self.post(
                    "riven_ocr_install", {"confirmed": True, "job_id": idle["job_id"]}
                )
            self.assertTrue(accepted["accepted"])
            await self.installer._task
            install_run.assert_awaited_once_with({}, [], "synthetic-sha", self.manager, 0, False)
        after = await self.panel.riven_ocr_status()
        self.assertEqual(before, after)
        self.assertFalse(self.manager.path.parent.exists())

    async def test_install_requires_current_job_id_before_any_install_work(self):
        before = await self.panel.riven_ocr_status()
        idle = await self.panel.riven_ocr_install_status()
        self.assertEqual(idle, await self.panel.riven_ocr_install_status())
        with (
            patch("core.local_ocr_install._supported_platform") as supported,
            patch.object(self.installer, "_manifest") as manifest,
            patch.object(self.installer, "_run", new=AsyncMock()) as run,
        ):
            for job_id in (None, "", False, True, 1, [], {}, "old-window"):
                result = await self.post("riven_ocr_install", {"confirmed": True, "job_id": job_id})
                self.assertFalse(result["accepted"])
                self.assertEqual(result["reason"], "job_conflict")
                self.assertEqual(result["job_id"], idle["job_id"])
            missing = await self.post("riven_ocr_install", {"confirmed": True})
            self.assertEqual(missing["reason"], "job_conflict")
            supported.assert_not_called()
            manifest.assert_not_called()
            run.assert_not_awaited()
        self.assertIsNone(self.installer._task)
        self.assertFalse(self.installer.root.exists())
        self.assertEqual(before, await self.panel.riven_ocr_status())

    async def test_panel_deploys_arm_wheels_and_checks_resources_before_reporting_ready(self):
        python = Path(self.installer.settings()["python"])
        python.parent.mkdir(parents=True)
        python.touch(mode=0o700)
        self.installer.models.mkdir()
        metadata = json.dumps({"python": [3, 12, 0], "versions": ocr.DEPENDENCIES}).encode()
        for system, machine, tags in (
            ("Linux", "aarch64", linux_tags("aarch64")),
            ("Darwin", "arm64", DARWIN_TAGS),
        ):
            with (
                self.subTest(system=system),
                simulated_host(system, machine, tags),
                patch.object(self.installer, "_asset", new_callable=AsyncMock) as asset,
                patch.object(self.installer, "_runtime", new_callable=AsyncMock) as runtime,
                patch(
                    "asyncio.create_subprocess_exec",
                    new_callable=AsyncMock,
                    return_value=Mock(returncode=0),
                ),
                patch.object(self.manager, "_collect", return_value=(metadata, b"")),
                patch.object(self.manager, "_finish_process", new_callable=AsyncMock),
                patch.object(ocr, "checked_models") as models,
                patch.object(ocr, "resource_snapshot", return_value={"ok": True}) as resources,
            ):
                idle = await self.panel.riven_ocr_install_status()
                self.assertTrue(idle["supported"])
                result = await self.post(
                    "riven_ocr_install", {"confirmed": True, "job_id": idle["job_id"]}
                )
                self.assertTrue(result["accepted"])
                await self.installer._task
                self.assertEqual(
                    self.installer.status()["state"], "succeeded", self.installer.status()
                )
                manifest = runtime.await_args.args[0]
                self.assertEqual(
                    manifest["platform"], {"system": system, "machine": machine, "python": "3.12"}
                )
                entries = [
                    (call.args[1], call.args[2]["filename"]) for call in asset.await_args_list
                ]
                self.assertEqual(
                    entries,
                    [
                        (kind, e["filename"])
                        for kind in ("dependencies", "models")
                        for e in manifest[kind]
                    ],
                )
                self.assertEqual(len(entries), 28)
                models.assert_called_once_with(self.installer.models)
                resources.assert_called_once_with()
                self.assertTrue(self.manager.status()["check_ok"])
                self.assertFalse(self.manager.status()["enabled"])

    @patch("core.local_ocr_install._platform_key", return_value="linux-x86_64")
    async def test_install_stale_window_cannot_restart_after_other_window_finishes(self, _platform):
        seen = (await self.panel.riven_ocr_install_status())["job_id"]
        manifest, digest = self.installer._platform_manifest()

        async def runtime(*args, **kwargs):
            python = Path(self.installer.settings()["python"])
            python.parent.mkdir(parents=True, exist_ok=True)
            python.touch(mode=0o700)
            self.installer._marker(digest, "succeeded")
            self.installer.models.mkdir(exist_ok=True)
            for name in ocr.MODEL_HASHES:
                (self.installer.models / name).touch()

        with (
            patch.object(self.installer, "_supported", return_value=True),
            patch.object(self.installer, "_manifest", return_value=(manifest, [], digest)),
            patch.dict(
                ocr.MODEL_HASHES,
                {name: hashlib.sha256(b"").hexdigest() for name in ocr.MODEL_HASHES},
            ),
            patch.object(self.installer, "_runtime", side_effect=runtime) as prepare,
            patch.object(
                self.manager, "_check_settings", new=AsyncMock(return_value={"ok": True})
            ) as probe,
        ):
            first = await self.post("riven_ocr_install", {"confirmed": True, "job_id": seen})
            self.assertTrue(first["accepted"])
            await self.installer._task
            done = await self.panel.riven_ocr_install_status()
            self.assertEqual(done["state"], "succeeded")
            self.assertTrue(done["installed_ready"])
            with patch.object(self.installer, "_supported", return_value=False):
                existing = await self.panel.riven_ocr_install_status()
                self.assertFalse(existing["supported"])
                self.assertTrue(existing["installed_ready"])
            saved = await self.panel.riven_ocr_status()
            self.assertTrue(saved["installed_ready"] and saved["check_ok"])
            self.assertFalse(saved["enabled"])
            self.assertEqual(
                {k: saved[k] for k in self.installer.settings()}, self.installer.settings()
            )
            stale = await self.post("riven_ocr_install", {"confirmed": True, "job_id": seen})
            self.assertEqual(stale["reason"], "job_conflict")
            body = {"confirmed": True, "job_id": done["job_id"], "revision": saved["revision"]}
            for force in (None, False, 1, "true"):
                again = await self.post("riven_ocr_install", {**body, "force": force})
                self.assertEqual(again["reason"], "already_installed")
                self.assertTrue(again["installed_ready"])
            self.assertEqual(prepare.await_count, 1)
            self.assertEqual(probe.await_count, 1)
            self.plugin.cfg = {"vision_provider_id_riven": "cloud-riven", "riven_single_ocr": True}
            enabled = await self.post(
                "riven_ocr_enable", {"enabled": True, "revision": saved["revision"]}
            )
            self.assertTrue(enabled["enabled"])
            still_ready = await self.post(
                "riven_ocr_install", {**body, "revision": enabled["revision"]}
            )
            self.assertTrue(still_ready["installed_ready"])
            self.assertTrue(self.manager.status()["enabled"])
            saved = await self.post(
                "riven_ocr_enable", {"enabled": False, "revision": enabled["revision"]}
            )
            self.assertEqual(
                self.plugin.cfg,
                {"vision_provider_id_riven": "cloud-riven", "riven_single_ocr": True},
            )
            body["revision"] = saved["revision"]
            model = self.installer.models / next(iter(ocr.MODEL_HASHES))
            model.write_bytes(b"damaged")
            self.assertFalse((await self.panel.riven_ocr_status())["installed_ready"])
            rejected = await self.post(
                "riven_ocr_enable", {"enabled": True, "revision": saved["revision"]}
            )
            self.assertFalse(rejected["ok"])
            self.assertFalse(self.manager.status()["enabled"])
            probe.return_value = {"ok": False, "message": "检查失败"}
            repair = await self.post("riven_ocr_install", {**body, "force": True})
            self.assertTrue(repair["accepted"])
            await self.installer._task
            self.assertEqual((await self.panel.riven_ocr_install_status())["state"], "failed")
            saved = await self.panel.riven_ocr_status()
            self.assertFalse(saved["check_ok"] or saved["installed_ready"] or saved["enabled"])
        self.commands._vision_race_json.assert_not_awaited()
        self.commands._normalize_llm_stats.assert_not_called()

    async def test_deployment_preserves_intervening_manual_save(self):
        job_id = (await self.panel.riven_ocr_install_status())["job_id"]
        release = asyncio.Event()

        async def paused_runtime(*args, **kwargs):
            await release.wait()

        with (
            patch.object(self.installer, "_manifest", return_value=({}, [], "digest")),
            patch.object(self.installer, "_runtime", side_effect=paused_runtime),
            patch.object(self.manager, "_check_settings", new=AsyncMock(return_value={"ok": True})),
        ):
            self.assertTrue(
                (
                    await self.post(
                        "riven_ocr_install", {"confirmed": True, "job_id": job_id, "revision": 0}
                    )
                )["accepted"]
            )
            saved = await self.post("riven_ocr_save", {**self.payload, "check": True})
            self.assertTrue(saved["check_ok"] and saved["check_persisted"])
            release.set()
            await self.installer._task
        self.assertEqual(self.installer.status()["code"], "ocr.install.revision_conflict")
        final = self.manager.status()
        self.assertEqual(final["revision"], saved["revision"])
        self.assertEqual(final["model_dir"], self.payload["model_dir"])
        self.assertFalse(final["enabled"])

    async def test_registered_ocr_routes_and_closed_panel_reject_all_actions(self):
        names = ("status", "check", "save", "enable", "try", "install", "install_status")
        routes = {
            path.rsplit("/", 1)[-1]: methods
            for path, _method, methods, _label in self.panel.routes()
        }
        for name in names:
            self.assertEqual(
                routes["riven_ocr_" + name],
                ["GET" if name in ("status", "install_status") else "POST"],
            )
        self.panel.close()
        with (
            patch.object(self.manager, "status", side_effect=AssertionError("停用后不读服务")),
            patch.object(self.installer, "status", side_effect=AssertionError("停用后不读安装器")),
        ):
            for name in names:
                self.panel._body.reset_mock()
                result = await getattr(self.panel, "riven_ocr_" + name)()
                self.assertFalse(result["ok"])
                self.assertFalse(result["implemented"])
                self.assertEqual(result["code"], "unavailable")
                self.panel._body.assert_not_awaited()

    async def test_real_main_terminate_method_closes_ocr_and_installer_once(self):
        # 与已有卸载回归同法提取真实方法，免去伪造整套AstrBot运行时。
        source = ROOT / "main.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        method = next(
            node
            for cls in tree.body
            if isinstance(cls, ast.ClassDef)
            for node in cls.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "terminate"
        )
        cls = ast.ClassDef(name="Host", bases=[], keywords=[], body=[method], decorator_list=[])
        module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
        scope = {"asyncio": asyncio, "logger": Mock()}
        exec(compile(module, str(source), "exec"), scope)
        host = scope["Host"]()
        host.client = SimpleNamespace(begin_close=Mock(), close=AsyncMock())
        host.push = SimpleNamespace(stop=AsyncMock())
        host.local_ocr = self.manager
        host.local_ocr_installer = self.installer
        host._panel = self.panel
        with (
            patch.object(
                self.manager, "close", new=AsyncMock(wraps=self.manager.close)
            ) as stop_ocr,
            patch.object(
                self.installer, "close", new=AsyncMock(wraps=self.installer.close)
            ) as stop_install,
        ):
            await asyncio.gather(host.terminate(), host.terminate())
            stop_ocr.assert_awaited_once()
            stop_install.assert_awaited_once()
        self.assertTrue(self.manager._closed)
        self.assertTrue(self.installer._closed)
        self.assertTrue(self.panel.closed)
        host.client.close.assert_awaited_once()
        host.push.stop.assert_awaited_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
