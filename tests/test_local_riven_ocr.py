"""本地紫卡纯解析包的合成护栏；无OCR、网络、GT或本机模型依赖。"""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.local_riven_ocr import analyze_raw
from core.local_riven_ocr.annotation_fields import split_tail_annotation
from core.local_riven_ocr.continuation import merge_parenthesized_continuations
from core.local_riven_ocr.layout_candidate import analyze as analyze_layout
from core.local_riven_ocr.name_evidence import _extract, _lookup
from core.local_riven_ocr.prefix_field import propose_prefix_field
from core.local_riven_ocr.weapon_identity import assess, build_catalog


def exact(name):
    return {"甲属性": "a", "乙属性": "b"}.get(name)


def fixture(first="+37.5%甲属性（说明", second="条件x3)"):
    texts = [first, second, "-12%乙属性", "段位8"]
    rows = []
    for i, text in enumerate(texts):
        x0, x1 = (100, 300) if i != 1 else (150, 240)
        y = 100 + 20 * i
        rows.append({"text": text, "quad": [[x0, y], [x1, y], [x1, y + 20], [x0, y + 20]]})
    raw = {"width": 600, "height": 500, "rows": rows}
    analysis = {
        "accepted_region": True,
        "region": [70, 50, 330, 190],
        "lines": texts[:3],
        "line_sources": [{"ids": [i], "text": text} for i, text in enumerate(texts[:3])],
        "title_ids": [],
        "excluded_ids": [3],
        "diagnostics": {"footer_y": 170, "unresolved_ids": []},
    }
    return analysis, raw


class ContinuationTests(unittest.TestCase):
    def reject(self, analysis, raw, reason=None):
        before = copy.deepcopy(analysis)
        new, proposals = merge_parenthesized_continuations(analysis, raw, exact)
        self.assertEqual(new, before)
        self.assertFalse(any(p["status"] == "merged" for p in proposals))
        if reason:
            self.assertEqual(proposals[0]["reason"], reason)

    def test_existing_parenthesis_numeric_annotation_merges_and_raw_is_immutable(self):
        analysis, raw = fixture()
        old_analysis, old_raw = copy.deepcopy(analysis), copy.deepcopy(raw)
        new, proposals = merge_parenthesized_continuations(analysis, raw, exact)
        self.assertEqual(len(new["lines"]), 2)
        self.assertEqual(
            new["line_sources"][0], {"ids": [0, 1], "text": "+37.5%甲属性（说明 条件x3)"}
        )
        self.assertEqual(proposals[0]["status"], "merged")
        self.assertEqual(analysis, old_analysis)
        self.assertEqual(raw, old_raw)

    def test_only_the_matching_name_ambiguity_is_resolved(self):
        analysis, raw = fixture()
        ownership = {
            "source": {"ids": [1], "text": raw["rows"][1]["text"]},
            "previous_ids": [0],
            "next_ids": [2],
            "target": None,
        }
        analysis["diagnostics"]["name_ownership"] = [ownership]
        analysis["diagnostics"]["ambiguities"] = ["ambiguous_name_continuation"]
        result, proposals = merge_parenthesized_continuations(analysis, raw, exact)
        self.assertEqual(proposals[0]["status"], "merged")
        self.assertEqual(result["diagnostics"]["ambiguities"], [])
        self.assertTrue(
            result["diagnostics"]["name_ownership"][0]["resolved_by_parenthesized_continuation"]
        )
        analysis["diagnostics"]["name_ownership"].append(
            {"source": {"ids": [99], "text": "另一个歧义"}, "target": None}
        )
        result, _ = merge_parenthesized_continuations(analysis, raw, exact)
        self.assertEqual(result["diagnostics"]["ambiguities"], ["ambiguous_name_continuation"])

    def test_mixed_brackets_are_not_numeric_values(self):
        analysis, raw = fixture("+37.5%甲属性(说明", "x3）")
        new, proposals = merge_parenthesized_continuations(analysis, raw, exact)
        self.assertEqual(proposals[0]["status"], "merged")
        self.assertEqual(new["line_sources"][0]["ids"], [0, 1])

    def test_icon_prefix_kept_verbatim(self):
        analysis, raw = fixture("θ+37.5%甲属性（说明")
        new, _ = merge_parenthesized_continuations(analysis, raw, exact)
        self.assertTrue(new["lines"][0].startswith("θ+"))

    def test_independent_positive_not_swallowed(self):
        self.reject(*fixture(second="+28%乙属性)"), "independent_signed_attribute")

    def test_independent_negative_not_swallowed(self):
        self.reject(*fixture(second="-28%乙属性)"), "independent_signed_attribute")

    def test_independent_multiplier_not_swallowed(self):
        self.reject(*fixture(second="x3乙属性)"), "independent_multiplier_attribute")

    def test_independent_trailing_multiplier_not_swallowed(self):
        self.reject(*fixture(second="乙属性x3)"), "independent_multiplier_attribute")

    def test_independent_trailing_sign_not_swallowed(self):
        self.reject(*fixture(second="乙属性+28%)"), "independent_signed_attribute")

    def test_closed_first_line_does_not_swallow_x(self):
        self.reject(*fixture(first="+37.5%甲属性（说明）", second="x3乙属性"))

    def test_cross_column_not_swallowed(self):
        analysis, raw = fixture()
        raw["rows"][1]["quad"] = [[400, 120], [490, 120], [490, 140], [400, 140]]
        self.reject(analysis, raw, "no_unique_adjacent_row")

    def test_cross_card_region_not_swallowed(self):
        analysis, raw = fixture()
        analysis["region"][3] = 125
        self.reject(analysis, raw, "outside_accepted_region")

    def test_far_row_not_swallowed(self):
        analysis, raw = fixture()
        raw["rows"][1]["quad"] = [[150, 230], [240, 230], [240, 250], [150, 250]]
        self.reject(analysis, raw, "no_unique_adjacent_row")

    def test_missing_closer_not_swallowed(self):
        self.reject(*fixture(second="条件x3"), "parenthesis_not_closed")

    def test_ambiguous_adjacent_rows_not_swallowed(self):
        analysis, raw = fixture()
        raw["rows"].append(
            {"text": "另一续行)", "quad": [[100, 120], [145, 120], [145, 140], [100, 140]]}
        )
        self.reject(analysis, raw, "ambiguous_adjacent_band")

    def test_title_not_swallowed(self):
        analysis, raw = fixture()
        analysis["title_ids"] = [1]
        self.reject(analysis, raw, "title_or_footer_boundary")

    def test_footer_not_swallowed(self):
        self.reject(*fixture(second="段位8)"), "title_or_footer_boundary")

    def test_missing_primary_sign_not_guessed(self):
        self.reject(*fixture(first="37.5%甲属性（说明"), "missing_or_multiple_primary_signed_value")

    def test_unknown_complete_base_name_not_trimmed(self):
        self.reject(*fixture(first="+37.5%多余甲属性（说明"), "complete_base_name_not_exact")

    def test_payload_after_closer_not_swallowed(self):
        self.reject(*fixture(second="条件x3)乙属性"), "content_after_parenthesis")


NAMES = {
    "合成暴击类": "crit_chance",
    "合成射速类": "fire_rate",
    "合成伤害类": "damage",
    "合成派系类": "damage_vs_synthetic",
}


def candidate(raw, **flags):
    options = dict(
        source_confirmed=True,
        confirmed_stat_row=True,
        needs_recovery=True,
        already_parsed=False,
        exact_stat=NAMES.get,
        absolute_units=("米", "秒"),
        faction_stat_ids=("damage_vs_synthetic",),
    )
    options.update(flags)
    return propose_prefix_field(raw, [2, 5], **options)


class AnnotationPrefixTests(unittest.TestCase):
    def test_valid_annotation_complete_exact_category(self):
        for name, sid in (
            ("合成暴击类（重击时 x2）", "crit_chance"),
            ("合成射速类(弓类武器效果加倍)", "fire_rate"),
            ("合成 暴击类（重击时 X2）", "crit_chance"),
        ):
            with self.subTest(name=name):
                result = _lookup(name, NAMES.get, lambda _: self.fail("不能调用fuzzy"))
                self.assertEqual(result[0:2], ("exact", sid))
                self.assertEqual(result[3], "known_category_annotation")

    def test_extract_preserves_full_name_and_original_span(self):
        line = "+37.25% 合成暴击类（重击时 x2）"
        name, span, mode = _extract(line)
        self.assertEqual(name, "合成暴击类（重击时 x2）")
        self.assertEqual(line[slice(*span)], name)
        self.assertEqual(mode, "leading_numeric")

    def test_invalid_annotation_neither_exact_nor_fuzzy(self):
        for name in (
            "合成射速类（重击时x2）",
            "合成暴击类（弓类武器效果加倍）",
            "合成暴击类（未知说明）",
            "合成暴击类（重击时x2",
            "合成暴击类重击时x2）",
            "合成暴击类（（重击时x2））",
            "合成暴击类（重击时x2）（重击时x2）",
            "合成暴击类（重击时x2）尾字",
            "未知类别（重击时x2）",
        ):
            with self.subTest(name=name):
                result = _lookup(name, NAMES.get, lambda _: self.fail("坏括注不得模糊补救"))
                self.assertEqual(result[0], "unknown")
                self.assertIsNone(result[1])

    def test_valid_prefix_recovery_is_only_partial_slice(self):
        for tail in ("+37.25% 合成暴击类（重击时 x2）", "-6.75％ 合成射速类（弓类武器效果加倍）"):
            raw = "未知符号 " + tail
            out = candidate(raw)
            self.assertEqual(out["status"], "partial")
            self.assertTrue(out["requires_confirmation"])
            self.assertEqual(out["raw"], raw)
            self.assertEqual(out["prefix"], "未知符号 ")
            self.assertEqual(out["parse_copy"], tail)
            self.assertEqual(out["offset"], len("未知符号 "))
            self.assertEqual(out["source_ids"], [2, 5])
            self.assertTrue(out["annotation_evidence"]["valid"])

    def test_invalid_prefix_annotations_and_external_anchors_rejected(self):
        for raw in (
            "? +8% 合成暴击类（未知说明）",
            "? +8% 合成暴击类（重击时x2",
            "? +8% 合成暴击类（（重击时x2））",
            "? +8% 合成射速类（重击时x2）",
            "? +8% 合成暴击类（重击时x3）",
            "? +8% 合成暴击类（重击时x2）尾字",
            "? -9% +8% 合成暴击类（重击时x2）",
            "? +8 合成暴击类（重击时x2）",
            "? ±8% 合成暴击类（重击时x2）",
            "? x1.1 合成暴击类（重击时x2）",
        ):
            with self.subTest(raw=raw):
                out = candidate(raw)
                self.assertEqual(out["status"], "unchanged")
                self.assertEqual(out["parse_copy"], raw)
                self.assertFalse(out["requires_confirmation"])

    def test_existing_unannotated_prefix_and_fuzzy_behavior_kept(self):
        for text in ("? +4.125% 合成伤害类", "? -3秒 合成伤害类", "? x1.13 合成派系类"):
            self.assertEqual(candidate(text)["status"], "partial")
        self.assertEqual(candidate("+4% 合成伤害类")["status"], "unchanged")
        self.assertEqual(_lookup("旧模糊名", NAMES.get, lambda _: "damage")[0], "fuzzy")
        self.assertEqual(_lookup("合成伤害类", NAMES.get, lambda _: None)[0], "exact")
        self.assertFalse(split_tail_annotation("合成伤害类")["present"])

    def test_confirmation_and_already_parsed_gates_kept(self):
        raw = "? +37.25% 合成暴击类（重击时x2）"
        for flags in (
            {"source_confirmed": False},
            {"confirmed_stat_row": False},
            {"already_parsed": True},
            {"needs_recovery": False},
        ):
            self.assertEqual(candidate(raw, **flags)["status"], "unchanged")


class FooterCompanionTests(unittest.TestCase):
    @staticmethod
    def raw(companion="123", *, companion_y=160, companion_x=240):
        items = [
            ("欧玛 Test", 100, 70, 300),
            ("+10%甲属性", 100, 105, 300),
            ("-20%乙属性", 100, 130, 300),
            ("段位8", 100, 164, 170),
            (companion, companion_x, companion_y, companion_x + 40),
        ]
        rows = [
            {"text": text, "quad": [[x0, y], [x1, y], [x1, y + 20], [x0, y + 20]]}
            for text, x0, y, x1 in items
        ]
        return {"width": 500, "height": 300, "orientation": 1, "rows": rows}

    def test_same_band_rank_number_is_excluded_with_anchor_provenance(self):
        result = analyze_layout(self.raw(), exact_name=exact)
        self.assertEqual(
            result["diagnostics"]["footer_companion_exclusions"],
            [{"row_id": 4, "rank_anchor_id": 3}],
        )
        self.assertEqual(result["diagnostics"]["unresolved_ids"], [])

    def test_signed_or_unit_text_is_not_silently_excluded(self):
        for text in ("+123", "123米", "123属性"):
            with self.subTest(text=text):
                result = analyze_layout(self.raw(text), exact_name=exact)
                self.assertEqual(result["diagnostics"]["footer_companion_exclusions"], [])

    def test_number_before_last_attribute_or_across_column_is_not_excluded(self):
        for raw in (self.raw(companion_y=120), self.raw(companion_x=400)):
            result = analyze_layout(raw, exact_name=exact)
            self.assertEqual(result["diagnostics"]["footer_companion_exclusions"], [])

    def test_missing_ambiguous_or_nonadjacent_rank_anchor_keeps_number_unresolved(self):
        missing = self.raw()
        missing["rows"][3]["text"] = "备注"
        ambiguous = self.raw()
        ambiguous["rows"].append(copy.deepcopy(ambiguous["rows"][3]))
        ambiguous["rows"][-1]["text"] = "段位9"
        for raw in (missing, ambiguous, self.raw(companion_y=154)):
            with self.subTest(raw=raw):
                result = analyze_layout(raw, exact_name=exact)
                self.assertEqual(result["diagnostics"]["footer_companion_exclusions"], [])
                self.assertIn(4, result["diagnostics"]["unresolved_ids"])


class WeaponIdentityEntriesZhTests(unittest.TestCase):
    @staticmethod
    def catalog(entries, by_name, pairs=None):
        return build_catalog(
            {"entries": entries},
            {"by_name": by_name},
            {"pairs": pairs or [["Unrelated", "无关物品"]]},
        )

    def test_unique_concrete_entry_zh_is_exact_with_source(self):
        catalog = self.catalog(
            {"Specific": {"zh": "合成武器", "url_name": "specific", "riven_type": "rifle"}},
            {"Specific": "family-a"},
        )
        result = assess("合成武器", catalog)
        self.assertTrue(result["identity_usable"])
        self.assertEqual(result["candidates"][0]["en"], "Specific")
        self.assertEqual(result["candidates"][0]["name_origins"], ["entries.zh_local_snapshot"])
        self.assertEqual([row["en"] for row in result["riven_entries"]], ["Specific"])

    def test_shared_zh_keeps_all_candidates_and_partial(self):
        catalog = self.catalog(
            {"One": {"zh": "同名武器"}, "Two": {"zh": "同名武器"}},
            {"One": "family-a", "Two": "family-b"},
        )
        result = assess("同名武器", catalog)
        self.assertTrue(result["exact_exists"])
        self.assertFalse(result["identity_usable"])
        self.assertEqual([row["en"] for row in result["candidates"]], ["One", "Two"])

    def test_existing_bilingual_collision_does_not_casefold_english_id(self):
        catalog = self.catalog(
            {"Mk1-Bo": {"zh": "合成MK1武器"}},
            {"Mk1-Bo": "family-a", "MK1-Bo": "family-a"},
            [["MK1-Bo", "合成MK1武器"]],
        )
        result = assess("合成MK1武器", catalog)
        self.assertTrue(result["identity_usable"])
        self.assertEqual([row["en"] for row in result["candidates"]], ["MK1-Bo", "Mk1-Bo"])
        self.assertEqual(result["candidates"][0]["name_origins"], ["official_bilingual_exact_join"])
        self.assertEqual(result["candidates"][1]["name_origins"], ["entries.zh_local_snapshot"])

    def test_module_name_does_not_select_primary_or_secondary(self):
        catalog = self.catalog(
            {"Barrel (Primary)": {"zh": ""}, "Barrel (Secondary)": {"zh": ""}},
            {
                "Barrel": "family-a",
                "Barrel (Primary)": "family-a",
                "Barrel (Secondary)": "family-a",
            },
            [["Barrel", "合成部件"]],
        )
        result = assess("合成部件", catalog)
        self.assertTrue(result["exact_exists"])
        self.assertTrue(result["identity_usable"])
        self.assertEqual(result["candidates"][0]["identity_scope"], "family_or_module_only")
        self.assertEqual(
            {row["en"] for row in result["riven_entries"]},
            {"Barrel (Primary)", "Barrel (Secondary)"},
        )

    def test_foreign_bilingual_name_and_nonexact_query_do_not_expand_domain(self):
        catalog = self.catalog(
            {"Specific": {"zh": "合成武器"}},
            {"Specific": "family-a"},
            [["Foreign", "域外物品"]],
        )
        for name in ("域外物品", "合成武器额外字", " 合成武器"):
            self.assertFalse(assess(name, catalog)["identity_usable"])

    def test_invalid_local_chinese_name_fails_closed(self):
        with self.assertRaises(ValueError):
            self.catalog({"Specific": {"zh": ["损坏"]}}, {"Specific": "family-a"})


class PackageEntryTests(unittest.TestCase):
    @staticmethod
    def raw(lines):
        rows = []
        for index, text in enumerate(["欧玛 Synth-", "suffix", *lines, "段位8"]):
            y = 20 + index * 26
            rows.append(
                {
                    "quad": [[100, y], [340, y], [340, y + 20], [100, y + 20]],
                    "text": text,
                    "score": 0.99,
                }
            )
        return {"width": 500, "height": 400, "orientation": 1, "rows": rows}

    def test_public_entry_preserves_raw_and_core_fields_without_lock_detection(self):
        raw = self.raw(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
        old = copy.deepcopy(raw)
        with patch("socket.socket", side_effect=AssertionError("不得联网")):
            result = analyze_raw(raw)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(raw, old)
        self.assertEqual(result["raw"], old)
        self.assertEqual(result["structured"]["weapon"], "欧玛")
        self.assertEqual(len(result["trace"]["parser_positive"]), 2)
        self.assertEqual(len(result["trace"]["parser_negative"]), 1)
        self.assertEqual(result["raw_icons"], [])
        self.assertEqual(result["icons"], [])
        self.assertEqual(result["associations"], [])
        self.assertEqual(result["trace"]["lock_detection"], "not_requested_weapon_and_stats_only")
        self.assertEqual(result["reasons"], result["recognition_reasons"])
        self.assertEqual(result["OCR_calls"], 0)

    def test_annotation_continuation_keeps_partial_and_provenance(self):
        raw = self.raw(["θ+181.8%暴击几率(重", "击时x2)", "+97%近战伤害", "-43%重击效率"])
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "partial")
        self.assertEqual(result["trace"]["parenthesized_continuations"][0]["status"], "merged")
        prefix = result["trace"]["prefix_recovery"][0]
        self.assertEqual(prefix["status"], "partial")
        self.assertTrue(prefix["requires_confirmation"])
        self.assertEqual(prefix["prefix"], "θ")
        self.assertEqual(prefix["source_ids"], [2, 3])
        self.assertEqual(result["trace"]["parser_positive"][0], ("crit_chance", 181.8))
        self.assertEqual(result["raw"], raw)

    def test_complete_known_annotation_continuation_can_be_accepted(self):
        raw = self.raw(["+72%射速（弓类武器", "效果加倍）", "+95%多重射击", "-29%装填速度"])
        raw["rows"][0]["text"] = "鳄神 Test"
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["candidate"]["diagnostics"]["ambiguities"], [])
        self.assertEqual(result["candidate"]["line_sources"][0]["ids"], [2, 3])

    def test_unknown_annotation_continuation_stays_partial(self):
        raw = self.raw(["+72%射速（未知说明", "效果加倍)", "+95%多重射击", "-29%装填速度"])
        raw["rows"][0]["text"] = "鳄神 Test"
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "partial")

    def test_unclosed_annotation_continuation_stays_partial(self):
        raw = self.raw(["+72%射速（弓类武器", "效果加倍", "+95%多重射击", "-29%装填速度"])
        raw["rows"][0]["text"] = "鳄神 Test"
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "partial")
        self.assertEqual(
            result["trace"]["parenthesized_continuations"][0]["reason"],
            "parenthesis_not_closed",
        )

    def test_exact_critical_categories_do_not_cross_stat_identity(self):
        for name, sid in (
            ("暴击几率", "crit_chance"),
            ("暴击伤害", "crit_damage"),
            ("滑行暴击几率", "slide_crit"),
        ):
            with self.subTest(name=name):
                raw = self.raw([f"+88%{name}", "+66%攻击速度", "-27%重击效率"])
                result = analyze_raw(raw)
                self.assertEqual(result["recognition_state"], "accepted")
                self.assertEqual(result["trace"]["parser_positive"][0], (sid, 88.0))
                self.assertEqual(result["raw"], raw)

    def test_unique_typo_and_missing_character_recovery_has_unique_name_evidence(self):
        for name, sid in (
            ("暴击伤售", "crit_damage"),
            ("脆发几率", "status_chance"),
            ("滑行暴击几", "slide_crit"),
        ):
            with self.subTest(name=name):
                raw = self.raw([f"+88%{name}", "+66%攻击速度", "-27%重击效率"])
                result = analyze_raw(raw)
                self.assertEqual(result["recognition_state"], "accepted")
                self.assertEqual(result["trace"]["parser_positive"][0], (sid, 88.0))
                self.assertEqual(result["trace"]["name_evidence"][0]["status"], "normalized")
                self.assertEqual(
                    result["trace"]["name_evidence"][0]["name_match"]["method"], "one_edit"
                )
                self.assertEqual(result["structured"]["lines"][0], f"+88%{name}")
                self.assertEqual(result["raw"], raw)

    def test_cross_stat_equal_distance_is_not_resolved_by_short_critical_alias(self):
        raw = self.raw(["+88%暴击伤率", "+66%攻击速度", "-27%重击效率"])
        result = analyze_raw(raw)
        self.assertNotEqual(result["recognition_state"], "accepted")
        self.assertFalse(any(value == 88.0 for _, value in result["trace"]["parser_positive"]))
        self.assertIsNone(result["trace"]["name_evidence"][0]["stat_id"])
        self.assertEqual(result["raw"], raw)

    def test_long_prefix_suffix_keeps_unique_full_category_and_confirmation(self):
        raw = self.raw(["+88%前置暴击伤害后置", "+66%攻击速度", "-27%重击效率"])
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "partial")
        self.assertEqual(result["trace"]["parser_positive"][0], ("crit_damage", 88.0))
        self.assertEqual(result["structured"]["lines"][0], "+88%前置暴击伤害后置")
        self.assertEqual(result["raw"], raw)
        ambiguous = self.raw(["+88%暴击几率暴击伤害", "+66%攻击速度", "-27%重击效率"])
        other = analyze_raw(ambiguous)
        self.assertNotEqual(other["recognition_state"], "accepted")
        self.assertFalse(any(value == 88.0 for _, value in other["trace"]["parser_positive"]))

    def test_unknown_unclosed_and_mismatched_annotations_cannot_be_accepted(self):
        for name in (
            "暴击几率（未知说明）",
            "暴击几率（重击时x2",
            "暴击几率重击时x2）",
            "暴击几率（（重击时x2））",
            "暴击伤害（重击时x2）",
            "射速（重击时x2）",
        ):
            with self.subTest(name=name):
                raw = self.raw([f"+88%{name}", "+66%攻击速度", "-27%重击效率"])
                result = analyze_raw(raw)
                self.assertNotEqual(result["recognition_state"], "accepted")
                self.assertEqual(result["raw"], raw)
                self.assertFalse(
                    any(value == 88.0 for _, value in result["trace"]["parser_positive"])
                )

    def test_mixed_width_known_annotation_continuation_can_be_accepted(self):
        raw = self.raw(["+72%射速（弓类武器", "效果加倍)", "+95%多重射击", "-29%装填速度"])
        raw["rows"][0]["text"] = "鳄神 Test"
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["raw"], raw)

    def test_faction_x_and_multiplication_sign_remain_independent_values(self):
        for symbol, multiplier, side, value in (
            ("x", "1.48", "parser_positive", 48.0),
            ("×", "1.48", "parser_positive", 48.0),
            ("x", "0.61", "parser_negative", 39.0),
            ("×", "0.61", "parser_negative", 39.0),
        ):
            with self.subTest(symbol=symbol, multiplier=multiplier):
                line = f"{symbol}{multiplier}对Corpus的伤害"
                raw = self.raw([line, "+66%攻击速度", "+44%暴击几率"])
                result = analyze_raw(raw)
                self.assertIn(("damage_vs_corpus", value), result["trace"][side])
                self.assertEqual(result["raw"], raw)
                self.assertEqual(result["structured"]["lines"][0], line)
                self.assertTrue(
                    all(
                        row["parse_copy"] == row["raw"]
                        for row in result["trace"]["prefix_recovery"]
                    )
                )

    def test_unproven_icon_prefix_and_adjacent_numbers_never_gain_exact_acceptance(self):
        for line in (
            "×+88%穿刺伤害",
            "×+88穿刺伤害",
            "××+88%穿刺伤害",
            "x+88%穿刺伤害",
            "×+88%穿刺伤害x1.48",
            "x1.48+88%穿刺伤害",
            "×+88米穿刺伤害",
            "×+8.8.8%穿刺伤害",
        ):
            with self.subTest(line=line):
                raw = self.raw([line, "+66%攻击速度", "-27%重击效率"])
                result = analyze_raw(raw)
                self.assertNotEqual(result["recognition_state"], "accepted")
                self.assertEqual(result["raw"], raw)
                self.assertEqual(result["structured"]["lines"][0], line)
                self.assertTrue(
                    all(
                        row["parse_copy"] == row["raw"]
                        for row in result["trace"]["prefix_recovery"]
                    )
                )

    def test_translation_and_uniform_scale_preserve_semantics_and_source_geometry(self):
        original = self.raw(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
        baseline = analyze_raw(original)
        for scale, dx, dy in ((1.0, 47, 61), (0.7, 0, 0), (1.8, 29, 17)):
            with self.subTest(scale=scale, dx=dx, dy=dy):
                raw = copy.deepcopy(original)
                raw["width"] = int(original["width"] * scale + dx)
                raw["height"] = int(original["height"] * scale + dy)
                for row in raw["rows"]:
                    row["quad"] = [[x * scale + dx, y * scale + dy] for x, y in row["quad"]]
                result = analyze_raw(raw)
                self.assertEqual(result["recognition_state"], baseline["recognition_state"])
                self.assertEqual(result["structured"], baseline["structured"])
                for before, after in zip(
                    baseline["line_geometry"], result["line_geometry"], strict=True
                ):
                    self.assertEqual(after["ids"], before["ids"])
                    self.assertEqual(
                        after["box"],
                        [
                            before["box"][0] * scale + dx,
                            before["box"][1] * scale + dy,
                            before["box"][2] * scale + dx,
                            before["box"][3] * scale + dy,
                        ],
                    )
                self.assertEqual(result["raw"], raw)

    def test_non_target_column_does_not_supply_target_attributes(self):
        raw = self.raw(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
        baseline = analyze_raw(raw)
        for index, text in enumerate(("其他武器", "+13%暴击伤害", "+15%攻击速度")):
            y = 260 + index * 26
            raw["rows"].append(
                {
                    "text": text,
                    "score": 0.99,
                    "quad": [[390, y], [490, y], [490, y + 20], [390, y + 20]],
                }
            )
        result = analyze_raw(raw)
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["structured"], baseline["structured"])
        self.assertEqual(result["raw"], raw)

    def test_peripheral_small_text_never_creates_wrong_acceptance(self):
        # 允许布局保守拒绝；不把当前行高中位数敏感性固化为正确行为。
        for count in (1, 15, 30):
            with self.subTest(count=count):
                raw = self.raw(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
                baseline = analyze_raw(raw)
                for index in range(count):
                    y = 210 + index * 4
                    raw["rows"].append(
                        {
                            "text": "外围说明",
                            "score": 0.99,
                            "quad": [[420, y], [490, y], [490, y + 2], [420, y + 2]],
                        }
                    )
                result = analyze_raw(raw)
                if result["recognition_state"] == "accepted":
                    self.assertEqual(result["structured"], baseline["structured"])
                self.assertTrue(
                    set(result["trace"]["parser_positive"])
                    <= set(baseline["trace"]["parser_positive"])
                )
                self.assertTrue(
                    set(result["trace"]["parser_negative"])
                    <= set(baseline["trace"]["parser_negative"])
                )
                self.assertEqual(result["raw"], raw)

    def test_empty_raw_is_rejected(self):
        result = analyze_raw({"width": 1, "height": 1, "orientation": 1, "rows": []})
        self.assertEqual(result["recognition_state"], "rejected")
        self.assertEqual(result["structured"]["positive"], [])

    def test_raw_schema_rejects_answer_fields(self):
        raw = self.raw(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
        raw["answer"] = {"weapon": "答案不可进解析"}
        with self.assertRaises(ValueError):
            analyze_raw(raw)

    def test_no_ocr_runtime_or_isolation_dependency(self):
        self.assertNotIn("rapidocr", sys.modules)
        self.assertNotIn("onnxruntime", sys.modules)
        package = Path(__file__).resolve().parents[1] / "core" / "local_riven_ocr"
        for path in package.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("/Users/", text)
            self.assertNotIn("from isolation", text)
            self.assertNotIn("sys.path", text)
            self.assertNotIn("subprocess", text)


class AcceptanceEvidenceTests(unittest.TestCase):
    def test_detached_category_fragment_needs_matching_local_reread(self):
        from core.local_riven_ocr.replay_logic import confirm_local_reads

        first = self.result(["+88%暴击几率 击", "时x2)", "+66%攻击速度", "-27%重击效率"])
        self.assertEqual(first["recognition_state"], "partial")
        fragment = first["trace"]["category_fragments"][0]
        self.assertFalse(fragment["missing_text_restored"])
        self.assertEqual(fragment["source_ids"], [2, 3])
        self.assertEqual(first["raw"]["rows"][3]["text"], "时x2)")
        second = self.result(["+88%暴击几率（重击时x2）", "+66%攻击速度", "-27%重击效率"])
        result = confirm_local_reads(first, second)
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["structured"]["lines"][0], "+88%暴击几率")

    def test_category_fragment_cannot_swallow_new_stat_wrong_multiplier_or_unknown_annotation(self):
        from core.local_riven_ocr.replay_logic import confirm_local_reads

        for first, second in (
            ("+88%暴击几率 击", "时x3)"),
            ("+88%暴击几率", "时x2)"),
            ("+88%射速 击", "时x2)"),
            ("+88%暴击几率 击", "+5%时x2)"),
            ("+88%暴击几率（未知说明", "时x2)"),
            ("+88%暴击几率 击", "时x2)另外属性"),
        ):
            with self.subTest(first=first, second=second):
                result = self.result([first, second, "+66%攻击速度", "-27%重击效率"])
                self.assertEqual(result["trace"]["category_fragments"], [])
                self.assertNotEqual(
                    confirm_local_reads(result, copy.deepcopy(result))["recognition_state"],
                    "accepted",
                )

    def test_fragment_requires_adjacent_same_column_sources(self):
        from core.local_riven_ocr.continuation import recover_category_fragments
        from core.local_riven_ocr.base_worker import stat_name_exact

        raw = PackageEntryTests.raw(["+88%暴击几率 击", "时x2)", "+66%攻击速度", "-27%重击效率"])
        layout = analyze_layout(raw, exact_name=stat_name_exact())
        for dx, dy in ((400, 0), (0, 100)):
            altered = copy.deepcopy(raw)
            altered["rows"][3]["quad"] = [[x + dx, y + dy] for x, y in altered["rows"][3]["quad"]]
            _, proposals = recover_category_fragments(layout, altered, stat_name_exact())
            self.assertEqual(proposals, [])

    def result(self, lines=None):
        return analyze_raw(
            PackageEntryTests.raw(
                lines
                or [
                    "0+88%暴击伤害",
                    "+66%攻击速度",
                    "-27%重击效率",
                ]
            )
        )

    def test_matching_second_observation_confirms_prefix_without_changing_raw(self):
        from core.local_riven_ocr.replay_logic import confirm_local_reads

        first = self.result()
        second = self.result(["6+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
        original = copy.deepcopy(first)
        self.assertEqual(first["recognition_state"], "partial")
        result = confirm_local_reads(first, second)
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(first, original)
        self.assertEqual(result["raw"], first["raw"])
        self.assertEqual(result["local_verification"]["raw"], second["raw"])

    def test_conflicting_missing_or_unparsed_fields_cannot_confirm_prefix(self):
        from core.local_riven_ocr.replay_logic import confirm_local_reads

        first = self.result()
        for lines in (
            ["+89%暴击伤害", "+66%攻击速度", "-27%重击效率"],
            ["+88%暴击伤害", "+66%攻击速度", "+27%重击效率"],
            ["+88%暴击伤害", "+66%攻击速度"],
            ["+88%暴击伤害", "+66%攻击速度", "-27%重击效率", "+9%未知属性"],
        ):
            with self.subTest(lines=lines):
                second = self.result(lines)
                self.assertEqual(confirm_local_reads(first, second)["recognition_state"], "partial")

    def test_unique_name_edit_has_provenance_but_contained_or_ambiguous_name_does_not_pass(self):
        for name, accepted in (
            ("暴击伤售", True),
            ("超级暴击伤害加成", False),
            ("未知属性", False),
        ):
            result = self.result([f"+88%{name}", "+66%攻击速度", "-27%重击效率"])
            with self.subTest(name=name):
                self.assertEqual(result["recognition_state"] == "accepted", accepted)
                if accepted:
                    evidence = result["trace"]["name_evidence"][0]
                    self.assertEqual(evidence["normalization"], "unique_one_edit")
                    self.assertEqual(evidence["name_match"]["raw_name"], name)
                    self.assertEqual(result["raw"]["rows"][2]["text"], f"+88%{name}")

    def test_prefix_does_not_hide_duplicate_slots_or_ambiguous_annotation(self):
        from core.local_riven_ocr.replay_logic import confirm_local_reads

        for lines in (
            ["0+88%暴击伤害", "+66%攻击速度", "+27%攻击速度"],
            ["0+88%暴击几率（未知说明）", "+66%攻击速度", "-27%重击效率"],
            ["0±88%暴击伤害", "+66%攻击速度", "-27%重击效率"],
        ):
            with self.subTest(lines=lines):
                first = self.result(lines)
                self.assertNotEqual(
                    confirm_local_reads(first, copy.deepcopy(first))["recognition_state"],
                    "accepted",
                )

    def test_resolved_name_only_clears_identity_error(self):
        from core.local_riven_ocr.name_application import apply_name_normalization
        from core import matching, riven_analysis

        catalog = WeaponIdentityEntriesZhTests.catalog(
            {"Synthetic": {"zh": "合成武器", "riven_type": "melee"}},
            {"Synthetic": "family-a"},
        )
        for remaining in ([], ["未解决的 OCR 行：[9]"]):
            result = self.result(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
            result["recognition_state"] = "partial"
            result["recognition_reasons"] = ["OCR 原文武器身份未确认：原字未命中", *remaining]
            normalized = {
                "weapon_canonical": "合成武器",
                "weapon_id": "Synthetic",
                "match_method": "unique_numeric_nearmiss_1",
            }
            with patch(
                "core.local_riven_ocr.name_application.normalize_weapon_name",
                return_value=normalized,
            ):
                result = apply_name_normalization(
                    result, catalog, ra=riven_analysis, matching=matching
                )
            self.assertEqual(result["recognition_reasons"], remaining)
            self.assertEqual(result["recognition_state"], "partial" if remaining else "accepted")

    def test_category_is_transcription_identity_not_a_concrete_weapon(self):
        from core import riven_analysis

        for label in riven_analysis.RIVEN_CATEGORY_LABELS:
            raw = PackageEntryTests.raw(["+88%暴击伤害", "+66%攻击速度", "-27%重击效率"])
            raw["rows"][0]["text"] = label + " Synth"
            result = analyze_raw(raw)
            self.assertEqual(result["recognition_state"], "accepted", label)
            self.assertEqual(result["trace"]["weapon_scope"], "category")
            self.assertFalse(result["trace"]["weapon_identity"]["identity_usable"])


class IdentityAndFooterAcceptanceTests(unittest.TestCase):
    def test_family_identity_is_sufficient_without_concrete_mode(self):
        catalog = build_catalog(
            {"entries": {"Barrel (Primary)": {"zh": ""}, "Barrel (Secondary)": {"zh": ""}}},
            {
                "by_name": {
                    "Barrel": "family-a",
                    "Barrel (Primary)": "family-a",
                    "Barrel (Secondary)": "family-a",
                }
            },
            {"pairs": [["Unrelated", "无关物品"]]},
            {"names": {"barrel": "合成腔体", "unrelated": "域外武器"}},
        )
        result = assess("合成腔体", catalog)
        self.assertTrue(result["identity_usable"])
        self.assertEqual(result["family_keys"], ["family-a"])
        self.assertNotIn("concrete_entry_resolved", result)
        self.assertFalse(assess("域外武器", catalog)["identity_usable"])

    def test_cross_family_collision_is_still_ambiguous(self):
        catalog = WeaponIdentityEntriesZhTests.catalog(
            {"One": {"zh": "同名武器"}, "Two": {"zh": "同名武器"}},
            {"One": "family-a", "Two": "family-b"},
        )
        self.assertFalse(assess("同名武器", catalog)["identity_usable"])

    def test_footer_alphanumeric_is_excluded_only_on_rank_band(self):
        result = analyze_layout(FooterCompanionTests.raw("A7B"), exact_name=exact)
        self.assertEqual(
            result["diagnostics"]["footer_companion_exclusions"],
            [{"row_id": 4, "rank_anchor_id": 3}],
        )
        for text in ("+7", "7m", "7ms", "7米", "7属性"):
            result = analyze_layout(FooterCompanionTests.raw(text), exact_name=exact)
            self.assertEqual(result["diagnostics"]["footer_companion_exclusions"], [], text)
        result = analyze_layout(FooterCompanionTests.raw("A7B", companion_y=120), exact_name=exact)
        self.assertEqual(result["diagnostics"]["footer_companion_exclusions"], [])


class FamilyNameAcceptanceTests(unittest.TestCase):
    @staticmethod
    def catalog(*, direct=False, official=False):
        entries = {
            "Chamber (Primary)": {"zh": "", "riven_type": "kitgun", "group": "primary"},
            "Chamber (Secondary)": {"zh": "", "riven_type": "kitgun", "group": "secondary"},
        }
        families = {en: "family-a" for en in ["Chamber", *entries]}
        names = list(entries) if direct else ["Chamber"]
        return build_catalog(
            {"entries": entries},
            {"by_name": families},
            {
                "pairs": [["Foreign", "域外物品"]]
                if official
                else [[en, "合成腔体"] for en in names]
            },
            {"names": {en.casefold(): "合成腔体" for en in names}} if official else None,
        )

    @staticmethod
    def read(catalog, name="合咸腔体", lines=None):
        raw = PackageEntryTests.raw(
            lines if lines is not None else ["+133.7%暴击伤害", "+177.8%多重射击", "-29.7%装填速度"]
        )
        raw["rows"][0]["text"] = name + " Synth-"
        with patch("core.local_riven_ocr.weapon_identity.load_catalog", return_value=catalog):
            result = analyze_raw(raw)
        assert result["raw"] == raw
        return result

    def test_exact_family_does_not_require_weapon_mode(self):
        result = self.read(self.catalog(), "合成腔体")
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertTrue(result["trace"]["weapon_identity"]["identity_usable"])

    def test_one_edit_family_name_reaches_same_acceptance_as_exact(self):
        result = self.read(self.catalog())
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["structured"]["weapon"], "合成腔体")
        self.assertEqual(result["structured"]["weapon_raw"], "合咸腔体")
        self.assertIsNone(result["structured"]["weapon_id"])
        self.assertEqual(result["trace"]["weapon_identity"]["family_keys"], ["family-a"])

    def test_same_family_entries_are_one_candidate_without_selecting_a_mode(self):
        result = self.read(self.catalog(direct=True))
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["structured"]["weapon"], "合成腔体")
        self.assertIsNone(result["structured"]["weapon_id"])
        self.assertEqual(len(result["trace"]["weapon_name_normalization"]["candidates"]), 1)

    def test_official_aliases_share_the_same_domain_and_correction_rules(self):
        result = self.read(self.catalog(official=True))
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["structured"]["weapon"], "合成腔体")
        self.assertFalse(assess("域外物品", self.catalog(official=True))["identity_usable"])

    def test_cross_family_feasible_or_unknown_candidate_keeps_original(self):
        for riven_type in ("kitgun", ""):
            catalog = self.catalog()
            other = {
                "en": "Other",
                "family_key": "family-b",
                "identity_scope": "riven_entry",
                "riven_type": riven_type,
                "group": "",
                "url_name": "other",
            }
            catalog["records"]["Other"] = other
            catalog["index"]["Other"] = {"Other": ["entries.en"]}
            catalog["index"]["合盛腔体"] = {"Other": ["official_bilingual_exact_join"]}
            result = self.read(catalog)
            self.assertEqual(result["recognition_state"], "partial")
            self.assertEqual(result["structured"]["weapon"], "合咸腔体")

    def test_two_near_spellings_in_one_family_still_need_name_confirmation(self):
        catalog = self.catalog()
        catalog["index"]["合盛腔体"] = {"Chamber": ["official_bilingual_exact_join"]}
        result = self.read(catalog)
        self.assertEqual(result["recognition_state"], "partial")
        self.assertEqual(result["structured"]["weapon"], "合咸腔体")

    def test_impossible_numbers_do_not_prove_a_name(self):
        result = self.read(
            self.catalog(), lines=["+1337%暴击伤害", "+1778%多重射击", "-297%装填速度"]
        )
        self.assertEqual(result["recognition_state"], "partial")
        self.assertEqual(result["structured"]["weapon"], "合咸腔体")

    def test_incomplete_stat_evidence_does_not_prove_a_name(self):
        result = self.read(
            self.catalog(), lines=["+133.7%暴击伤害", "+177.8%未知词条", "-29.7%装填速度"]
        )
        self.assertEqual(result["recognition_state"], "partial")
        self.assertEqual(result["structured"]["weapon"], "合咸腔体")

    def test_family_without_riven_entries_is_unconfirmed(self):
        catalog = self.catalog()
        for en in ("Chamber (Primary)", "Chamber (Secondary)"):
            catalog["records"][en]["identity_scope"] = "family_or_module_only"
        self.assertFalse(assess("合成腔体", catalog)["identity_usable"])
        self.assertEqual(self.read(catalog)["recognition_state"], "partial")

    def test_data_driven_stat_multiplier_is_used_without_name_or_mode_rules(self):
        with patch(
            "core.riven_analysis.weapon_stat_multipliers",
            return_value={"crit_damage": 2.0, "multishot": 2.0},
        ):
            result = self.read(
                self.catalog(), lines=["+267.4%暴击伤害", "+355.6%多重射击", "-29.7%装填速度"]
            )
        self.assertEqual(result["recognition_state"], "accepted")
        self.assertEqual(result["structured"]["weapon"], "合成腔体")


def en_raw(items, width=600, height=900):
    """按卡面几何摆英文 OCR 行：(文字, 左, 上, 右)，行高固定 40。"""
    rows = []
    for text, x0, y, x1 in items:
        rows.append({"text": text, "quad": [[x0, y], [x1, y], [x1, y + 40], [x0, y + 40]]})
    return {"width": width, "height": height, "orientation": 1, "rows": rows}


def en_card(title_rows, stat_rows, footer=("MR 9", "125"), top=400):
    """居中卡面：标题若干行、词条若干行、页脚一带（MR 在左、循环次数在右）。"""
    items, y = [("18", 460, 80, 520)], top
    for text in title_rows:
        items.append((text, 300 - 12 * len(text), y, 300 + 12 * len(text)))
        y += 45
    for text in stat_rows:
        if isinstance(text, tuple):  # 同一带被图标切成几段：[(文字, 左, 右), ...]
            items.extend((part, x0, y, x1) for part, x0, x1 in text)
        else:
            items.append((text, 300 - 11 * len(text), y, 300 + 11 * len(text)))
        y += 45
    if footer:
        items.append((footer[0], 130, y + 20, 230))
        if footer[1]:
            items.append((footer[1], 400, y + 20, 470))
    return en_raw(items)


class EnglishLayoutTests(unittest.TestCase):
    """英文卡面走独立版面层；输出与中文路径同样的内部词条 ID。"""

    def read(self, raw):
        from core.local_riven_ocr import english_layout

        self.assertTrue(english_layout.is_english_card(raw))
        return analyze_raw(raw)

    @staticmethod
    def pairs(result):
        trace = result["trace"]
        return trace["parser_positive"], trace["parser_negative"]

    def test_plain_card_accepted_with_weapon_footer_excluded(self):
        raw = en_card(
            ["Strun Acri-saticron"],
            [
                "+106.4% Critical Chance",
                "+116% Critical Damage",
                "+147.3% Multishot",
                "-121.1%Impact",
            ],
        )
        result = self.read(raw)
        self.assertEqual(result["structured"]["weapon"], "Strun")
        self.assertEqual(result["trace"]["layout_language"], "en")
        self.assertEqual(len(result["structured"]["lines"]), 4)
        pos, neg = self.pairs(result)
        self.assertEqual(
            pos, [("crit_chance", 106.4), ("crit_damage", 116.0), ("multishot", 147.3)]
        )
        self.assertEqual(neg, [("impact_damage", 121.1)])
        self.assertEqual(result["recognition_state"], "accepted", result["recognition_reasons"])

    def test_wrapped_title_annotation_and_old_faction_percent(self):
        raw = en_card(
            ["Dokrahm Vexi-", "hexacron"],
            [
                "+65.3% Status Chance",
                "+115.7% Critical Chance",
                "(x2 for Heavy Attacks)",
                "+66%Electricity",
                "-24.5% Damage to",
                "Corpus",
            ],
            footer=("MR 10", "014"),
        )
        result = self.read(raw)
        self.assertEqual(result["structured"]["weapon"], "Dokrahm")
        self.assertEqual(
            result["structured"]["lines"][1], "+115.7% Critical Chance (x2 for Heavy Attacks)"
        )
        pos, neg = self.pairs(result)
        self.assertIn(("crit_chance", 115.7), pos)
        # 旧写法带 % 的派系词条按原值读，不当成漏写 x 的乘数
        self.assertEqual(neg, [("damage_vs_corpus", 24.5)])
        self.assertEqual(result["recognition_state"], "accepted", result["recognition_reasons"])

    def test_multiword_weapon_and_lock_noise_is_derived_copy(self):
        raw = en_card(
            ["Dual Toxocyst Acri-", "enicron"],
            [
                "+122.7% Critical Damage",
                "0 +273.4% Weak Point",
                "Damage",
                "+180.4% Critical Chance",
                "-126.3% Puncture",
            ],
            footer=("MR 9", "0215"),
        )
        result = self.read(raw)
        self.assertEqual(result["structured"]["weapon"], "Dual Toxocyst")
        self.assertEqual(result["structured"]["lines"][1], "+273.4% Weak Point Damage")
        source = result["trace"]["line_sources"][1]
        self.assertEqual(source["raw_text"], "0 +273.4% Weak Point Damage")
        self.assertEqual(source["text_kind"], "derived_parse_copy_not_OCR_raw")
        pos, _ = self.pairs(result)
        self.assertIn(("weakpoint_damage", 273.4), pos)
        # 去掉杂字的解析副本须卡区复读一致才放行
        self.assertEqual(result["recognition_state"], "partial")

    def test_icon_split_band_and_multiplier(self):
        raw = en_card(
            ["Arca Plasmor", "Radi-cronior"],
            [
                (("0+92.7%", 136, 306), ("C", 303, 356), ("Corrosive", 346, 520)),
                "+107.9% Radiation",
                "x0.59 Damage to Grineer",
            ],
            footer=("MR 11", None),
        )
        result = self.read(raw)
        self.assertEqual(result["structured"]["weapon"], "Arca Plasmor")
        self.assertEqual(result["structured"]["lines"][0], "+92.7% Corrosive")
        pos, neg = self.pairs(result)
        self.assertEqual(pos[0], ("corrosive_damage", 92.7))
        self.assertEqual(neg, [("damage_vs_grineer", 41.0)])

    def test_splice_preview_is_partial_and_gain_column_ignored(self):
        raw = en_card(
            ["Exergis ???"],
            ["+73%Electricity", "+36% Ammo Efficiency", "???"],
            footer=("MR 16", None),
        )
        # 拼接界面下方的 GAIN 栏是另一列数值，不能并进卡区
        raw["rows"] += en_raw(
            [
                ("GAIN", 160, 760, 240),
                ("+36% Ammo Efficiency", 60, 805, 400),
                ("+1 Random Trait", 100, 850, 360),
            ]
        )["rows"]
        result = self.read(raw)
        self.assertEqual(result["structured"]["weapon"], "Exergis")
        self.assertEqual(result["structured"]["lines"][-1], "???")
        self.assertEqual(len(result["structured"]["lines"]), 3)
        self.assertEqual(result["recognition_state"], "partial")
        self.assertTrue(any("拼接预览" in r for r in result["recognition_reasons"]))

    def test_language_routing(self):
        from core.local_riven_ocr import english_layout

        en = en_card(["Hate Visi-acricron"], ["+141.9% Melee Damage", "+72.6% Critical Damage"])
        en["rows"].append({"text": "本", "quad": [[420, 170], [440, 170], [440, 190], [420, 190]]})
        self.assertTrue(english_layout.is_english_card(en), "图标杂字里零星的汉字不改变分流")
        zh = en_raw(
            [
                ("绝路 Acri-ata", 150, 300, 450),
                ("+120.5%暴击率", 150, 345, 450),
                ("+88%多重射击", 150, 390, 450),
                ("段位 9", 130, 440, 230),
            ]
        )
        self.assertFalse(english_layout.is_english_card(zh))
        self.assertFalse(english_layout.is_english_card(en_raw([("hello", 0, 0, 100)])))

    def test_split_value_bands_establish_language_and_keep_raw_sources(self):
        raw = en_card(
            ["Strun Acri-saticron"],
            [
                (("+106.4%", 120, 220), ("Critical", 240, 330), ("Chance", 341, 440)),
                (("+116%", 130, 222), ("Critical Damage", 242, 460)),
            ],
        )
        raw["rows"] += en_raw([("外部界面文字", 20, 60, 220), ("另一段中文", 20, 105, 120)])["rows"]
        result = self.read(raw)
        self.assertEqual(result["recognition_state"], "accepted", result["reasons"])
        self.assertEqual(result["structured"]["weapon"], "Strun")
        self.assertEqual(result["raw"], raw)
        self.assertEqual(
            [source["ids"] for source in result["trace"]["line_sources"]], [[2, 3, 4], [5, 6]]
        )

    def test_exact_full_weapon_title_and_invalid_tail(self):
        stats = ["+106.4% Critical Chance", "+116% Critical Damage"]
        for title in (["Strun Prime"], ["Strun", "Prime"]):
            with self.subTest(title=title):
                result = self.read(en_card(title, stats))
                self.assertEqual(result["recognition_state"], "accepted", result["reasons"])
                self.assertEqual(result["structured"]["weapon"], "Strun Prime")
        for tail in (".", "+12", "Garbage", "???"):
            with self.subTest(tail=tail):
                result = self.read(en_card([f"Strun {tail}"], stats))
                self.assertEqual(result["recognition_state"], "partial")
                self.assertFalse(result["crop_confirmation_allowed"])

    def test_icon_cleanup_keeps_adjacent_numbers_unresolved(self):
        valid = ["0 +106.4% C:Impact", "+116% Critical Damage"]
        candidate = self.read(en_card(["Strun Acri-saticron"], valid))
        self.assertEqual(candidate["recognition_state"], "partial")
        self.assertTrue(candidate["crop_confirmation_allowed"])
        self.assertEqual(candidate["structured"]["lines"][0], "+106.4% Impact")
        source = candidate["trace"]["line_sources"][0]
        self.assertEqual(source["raw_text"], valid[0])
        self.assertEqual(source["removed_icon_text"], {"prefix": "0", "icon_text": "C:"})
        for suspicious in ("0 +106.4% 09 Impact", "+106.4% -5% Impact", "+106.4% 0.95 Impact"):
            with self.subTest(suspicious=suspicious):
                result = self.read(en_card(["Strun Acri-saticron"], [suspicious, valid[1]]))
                self.assertNotEqual(result["recognition_state"], "accepted")
                self.assertFalse(result["crop_confirmation_allowed"])
                self.assertEqual(result["structured"]["lines"][0], suspicious)


class CardLayoutAmbiguityTests(unittest.TestCase):
    ENGLISH = ("Strun Acri-saticron", "+106.4% Critical Chance", "+116% Critical Damage", "MR 9")
    CHINESE = ("欧玛 Acri-saticron", "+88%暴击伤害", "+66%攻击速度", "段位8")
    TRADITIONAL = ("弧電離子槍 Radi-cronior", "+89% 腐蝕傷害", "+105% 暴擊機率", "精通段位13")

    def test_independent_cards_keep_both_candidates_when_one_footer_is_cropped(self):
        other_english = ("Boar Visi-crita", "+147.3% Multishot", "+60% Puncture", "MR 11")
        for left, right in (
            (self.ENGLISH, other_english),
            (self.CHINESE, self.TRADITIONAL),
            (self.CHINESE, other_english),
            (self.ENGLISH, self.TRADITIONAL),
        ):
            for left_has_footer in (False, True):
                with self.subTest(left=left[0], right=right[0], left_has_footer=left_has_footer):
                    items = []
                    for card, x, has_footer in (
                        (left, 20, left_has_footer),
                        (right, 380, True),
                    ):
                        items.extend(
                            (text, x, 100 + 45 * i, x + 310)
                            for i, text in enumerate(card if has_footer else card[:-1])
                        )
                    raw = en_raw(list(reversed(items)), width=750)
                    result = analyze_raw(raw)
                    self.assertEqual(result["recognition_state"], "rejected")
                    self.assertIn("ambiguous_regions", result["candidate"]["reason"])
                    self.assertEqual(result["structured"]["lines"], [])
                    self.assertEqual(result["raw"], raw)

    def test_adjacent_independent_titles_do_not_claim_one_set_of_stats(self):
        for card, extra_title in (
            (self.ENGLISH, "Boar Visi-crita"),
            (self.CHINESE, "弧電離子槍 Radi-cronior"),
        ):
            with self.subTest(card=card[0]):
                items = [extra_title, *card]
                raw = en_raw([(text, 100, 35 + 45 * i, 490) for i, text in enumerate(items)])
                result = analyze_raw(raw)
                self.assertEqual(result["recognition_state"], "rejected")
                self.assertIn(
                    "multiple_independent_titles", result["candidate"]["diagnostics"]["ambiguities"]
                )
                self.assertIsNone(result["structured"]["weapon"])

    def test_lateral_title_and_one_stat_can_prove_a_cropped_second_card(self):
        for card, other in (
            (self.ENGLISH, self.CHINESE),
            (self.CHINESE, self.ENGLISH),
            (self.TRADITIONAL, self.CHINESE),
        ):
            with self.subTest(first=card[0], second=other[0]):
                items = [(text, 20, 100 + 45 * i, 330) for i, text in enumerate(card)]
                title = (other[0], 390, 100, 710)
                stat = (other[1], 400, 145, 710)
                raw = en_raw([*items, title, stat], width=750)
                result = analyze_raw(raw)
                self.assertEqual(result["recognition_state"], "rejected")
                self.assertIn("ambiguous_regions", result["candidate"]["reason"])
                for single in (title, stat):
                    raw = en_raw([*items, single], width=750)
                    result = analyze_raw(raw)
                    self.assertEqual(result["recognition_state"], "accepted", result["reasons"])

    def test_footer_boundary_preserves_a_close_signed_line_or_flags_it(self):
        for card, last in ((self.ENGLISH, "-121.1% Impact"), (self.CHINESE, "-27%重击效率")):
            for footer_y in (208, 171):
                with self.subTest(card=card[0], footer_y=footer_y):
                    raw = en_raw(
                        [
                            (card[0], 110, 50, 480),
                            (card[1], 130, 100, 470),
                            (card[2], 130, 145, 470),
                            (last, 130, 190, 470),
                            (card[3], 120, footer_y, 220),
                        ]
                    )
                    result = analyze_raw(raw)
                    self.assertEqual(result["raw"], raw)
                    if footer_y == 208:
                        self.assertEqual(result["recognition_state"], "accepted", result["reasons"])
                        self.assertEqual(result["structured"]["lines"][-1], last)
                        self.assertEqual(result["trace"]["line_sources"][-1]["ids"], [3])
                    else:
                        self.assertEqual(result["recognition_state"], "partial")
                        self.assertIn(3, result["candidate"]["diagnostics"]["unresolved_ids"])

    def test_upgrade_preview_in_capacity_or_split_boxes_keeps_no_semantic_values(self):
        previews = (
            [("容量 8 → 12", 190, 4, 420)],
            [("12", 360, 4, 390), ("8", 275, 4, 295), ("→", 310, 4, 340)],
            [("12", 290, 78, 320), ("8", 290, 4, 320), ("→", 290, 44, 320)],
        )
        for card in (self.ENGLISH, self.CHINESE, self.TRADITIONAL):
            for preview in previews:
                with self.subTest(card=card[0], preview=preview):
                    raw = en_raw(
                        [(text, 120, 150 + 45 * i, 470) for i, text in enumerate(card)] + preview
                    )
                    result = analyze_raw(raw)
                    self.assertEqual(result["recognition_state"], "partial")
                    self.assertEqual(result["trace"]["parser_positive"], [])
                    self.assertEqual(result["trace"]["parser_negative"], [])
                    self.assertFalse(result["crop_confirmation_allowed"])
                    self.assertEqual(
                        result["candidate"]["diagnostics"]["upgrade_preview_ids"],
                        list(range(len(card), len(card) + len(preview))),
                    )
                    self.assertEqual(result["raw"], raw)


# 实测记录提供了武器名、例句和页脚读数。框坐标及其余数值用构造数据覆盖读卡路径。
TC_CARD_CASES = (
    (
        "Zarr",
        ("沙皇 Crita",),
        ("+103% 多重射擊", "+106% 狀態持續時間", "x0.72 對 Grineer 傷害"),
        ("multishot", "status_duration"),
        ("damage_vs_grineer",),
        "6G",
    ),
    (
        "Tonkor",
        ("征服榴炮 Crita",),
        ("+150% 傷害", "+80% 暴擊傷害"),
        ("melee_damage", "crit_damage"),
        (),
        "014",
    ),
    (
        "Kuva Bramma",
        ("赤毒 布拉瑪", "Parcitis"),
        ("+55% 彈藥效率", "+89% 腐蝕傷害", "+63% 射速（弓類武器效果加倍）"),
        ("ammo_efficiency", "corrosive_damage", "fire_rate"),
        (),
        "09 G",
    ),
    (
        "Sporelacer",
        ("攙孢 Crita",),
        ("+84% 暴擊傷害", "+98% 多重射擊"),
        ("crit_damage", "multishot"),
        (),
        "930",
    ),
    (
        "Proboscis Cernos",
        ("攀吻西諾斯 Crita",),
        ("+95% 火焰傷害", "+93% 狀態觸發機率"),
        ("heat_damage", "status_chance"),
        (),
        "108",
    ),
    (
        "Grattler",
        ("葛拉特勒 Crita",),
        ("+79% 冰凍傷害", "+44% 彈匣容量"),
        ("cold_damage", "magazine_capacity"),
        (),
        "050",
    ),
    (
        "Coda Bassocyst",
        ("勾瘩 孢索肢囊 Sati-", "caritis"),
        ("+80% 收起武器時彈匣每秒", "自動裝填", "+80% 裝填速度"),
        ("reload_holstered", "reload_speed"),
        (),
        "562",
    ),
    (
        "Arca Plasmor",
        ("弧電離子槍 Crita",),
        ("+100% 暴擊機率", "+88% 投射物速度"),
        ("crit_chance", "projectile_speed"),
        (),
        "6G",
    ),
    (
        "Ferrox",
        ("鐵晶磁軌炮 Crita",),
        ("+87% 多重射擊", "+107% 暴擊機率", "x0.72 對", "Grineer 傷害"),
        ("multishot", "crit_chance"),
        ("damage_vs_grineer",),
        "014",
    ),
    (
        "Sporothrix",
        ("毒孢步槍 Crita",),
        ("+106%米爆炸傷害", "+110% 穿刺傷害"),
        ("blast_damage", "puncture_damage"),
        (),
        "09 G",
    ),
    (
        "Synapse",
        ("突觸生化槍 Crita",),
        ("+95% 狀態持續時間", "+88% 毒素傷害"),
        ("status_duration", "toxin_damage"),
        (),
        "930",
    ),
    (
        "Torid",
        ("托里德 Crita",),
        ("+105.2% 暴擊傷害", "+98.3% 多重射擊", "+101.2% 狀態持續時間", "+84.6% 武器後座力"),
        ("crit_damage", "multishot", "status_duration"),
        ("recoil",),
        "108",
    ),
    (
        "Larkspur",
        ("翠雀 Crita",),
        ("+105% 電擊傷害", "+75% 彈藥最大值"),
        ("electric_damage", "ammo_max"),
        (),
        "050",
    ),
    (
        "Acceltra",
        ("迅發電漿炮 Crita",),
        ("+89% 腐蝕傷害", "+105% 暴擊機率"),
        ("corrosive_damage", "crit_chance"),
        (),
        "562",
    ),
    (
        "Magistar",
        ("執法者 Crita",),
        ("+2.4 公尺 近戰攻擊範圍", "+26 起始連擊數", "+7.3 秒 連擊持續時間"),
        ("range", "initial_combo", "combo_duration"),
        (),
        "6G",
    ),
    (
        "Felarx",
        ("斐獵 Crita",),
        ("+55% 彈藥效率", "+95% 腐蝕傷害", "x0.72 對 Infested 傷害"),
        ("ammo_efficiency", "corrosive_damage"),
        ("damage_vs_infested",),
        "014",
    ),
    (
        "Dual Ichor",
        ("惡膿雙斧 Crita",),
        (
            "+180% 暴擊機率（重擊×2)",
            "滑行攻擊 +125% 暴擊機率",
            "+151% 近戰傷害",
            "+105% 機率獲得連擊數",
        ),
        ("crit_chance", "slide_crit", "melee_damage"),
        ("combo_gain_chance",),
        "09 G",
    ),
)


def tc_raw(title, stats, companion="6G", *, footer="精通段位13"):
    rows = []

    def add(text, y, left=100, right=340):
        rows.append(
            {"text": text, "quad": [[left, y], [right, y], [right, y + 20], [left, y + 20]]}
        )

    for index, text in enumerate((*title, *stats)):
        add(text, 20 + index * 26)
    y = 20 + (len(title) + len(stats)) * 26
    add(footer, y, 130, 230)
    add(companion, y - 3, 240, 300)
    add("內融 5000", y + 26)
    add("循環次數 8", y + 52)
    add("極性", y + 78)
    add("確認", y + 104)
    return {"width": 500, "height": 500, "orientation": 1, "rows": rows}


class TraditionalCardTests(unittest.TestCase):
    def test_all_traditional_cards_choose_chinese_layout_and_canonical_fields(self):
        from core.local_riven_ocr import english_layout

        for weapon_id, title, stats, pos, neg, companion in TC_CARD_CASES:
            with self.subTest(weapon_id=weapon_id):
                raw = tc_raw(title, stats, companion)
                self.assertFalse(english_layout.is_english_card(raw))
                result = analyze_raw(raw)
                self.assertEqual(result["raw"], raw)
                self.assertEqual(result["recognition_state"], "accepted", result["reasons"])
                self.assertEqual(result["structured"]["weapon_id"], weapon_id)
                self.assertEqual(tuple(sid for sid, _ in result["trace"]["parser_positive"]), pos)
                self.assertEqual(tuple(sid for sid, _ in result["trace"]["parser_negative"]), neg)
                self.assertTrue(result["candidate"]["diagnostics"]["footer_companion_exclusions"])

    def test_traditional_normalization_refuses_cross_family_collision(self):
        catalog = build_catalog(
            {"entries": {"One": {}, "Two": {}}},
            {"by_name": {"One": "family-a", "Two": "family-b"}},
            {"pairs": [["One", "武器"]]},
            traditional={"names": {"One": "同名 武器", "Two": "同名武器", "Other": "表外"}},
        )
        for name in ("同名 武器", "同名武器", "同名・武器"):
            with self.subTest(name=name):
                self.assertFalse(assess(name, catalog)["identity_usable"])
        self.assertFalse(assess("表外", catalog)["exact_exists"])

    def test_title_projection_keeps_unconfirmed_variants_and_intermediate_words(self):
        from core import matching

        stats = ["+106.4%暴击几率", "+116%暴击伤害"]
        for title, weapon in (
            (["海克 Prime"], "海克 Prime"),
            (["海克", "Vandal"], "海克 Vandal"),
            (["欧玛Prime"], "欧玛Prime"),
            (["欧玛Kuva"], "欧玛Kuva"),
            (["海克 P"], "海克 P"),
            (["伯斯顿 Prlme Acri-cron"], "伯斯顿 Prlme"),
            (["伯斯顿 Vandal", "Acri-", "cron"], "伯斯顿 Vandal"),
        ):
            with self.subTest(title=title):
                result = analyze_raw(tc_raw(title, stats))
                self.assertEqual(result["recognition_state"], "partial")
                self.assertEqual(result["structured"]["weapon_raw"], weapon)
                self.assertFalse(result["crop_confirmation_allowed"])
        for variant in ("Prime", "Vandal", "P"):
            with self.subTest(variant=variant):
                self.assertEqual(
                    matching.riven_card_name(f"海克 {variant}", {"海克"}.__contains__), ""
                )
        result = analyze_raw(tc_raw(["伯斯顿 Prime Acri-cron"], stats))
        self.assertEqual(result["recognition_state"], "accepted", result["reasons"])
        self.assertEqual(result["structured"]["weapon_id"], "Burston Prime")


if __name__ == "__main__":
    unittest.main(verbosity=2)
