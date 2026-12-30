"""从 Unicode 17.0 一级通用规范汉字和随包语料重建 SC Regular。"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import unicodedata
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "core/data"
FONT_DIR = DATA / "fonts"
FULL = FONT_DIR / "NotoSansCJK-Regular.ttc"
OUT = FONT_DIR / "NotoSansCJKsc-Subset-Regular.otf"
CHARSET = ROOT / "scripts/font_subset_charset.txt"
TIER1 = ROOT / "scripts/font_tier1_3500.txt"
SC_FACE_INDEX = 2
TIER1_SHA256 = "8bfcb038c8dea769d7400c947465df735060c1b4a0a09cb6fe05a4cdeffb8c43"
WIKI_SOURCE = ROOT / "kb_src/asset-packs/wiki-intro"
BUSINESS_DATA = (
    "de/name_zh.json",
    "de/name_en.json",
    "de/languages_zh.json",
    "de/languages_en.json",
    "aliases.json",
    "weapons_stats.json",
    "mods_stats.json",
    "arcanes_stats.json",
    "relic_index.json",
    "drops.json",
    "wiki_effect_zh.json",
    "portable_display_names.json",
)
EXTRA_SYMBOLS = (
    "★☆⚠※▣◈◆◇●○▲▶▼←↑→↓↔⇄⇒≈≠≤≥∈∋∪∩√−×÷°¹′″～～·—–…‥“”‘’「」『』"
    "（）【】《》〈〉〔〕、。，；：？！⏳①②③④⑤⑥⑦⑧⑨⑩"
)


def tier1_chars() -> str:
    # Unicode 17.0.0 Unihan/kTGH.txt，按 2013:1 至 2013:3500 的标准序号，
    # 取对应 U+ 码点，拼为无 BOM 的 UTF-8 单行并追加一个 LF。
    # https://www.unicode.org/reports/tr38/tr38-39.html#kTGH
    # https://github.com/unicode-org/unicodetools/blob/main/unicodetools/data/ucd/17.0.0/Unihan/kTGH.txt
    raw = TIER1.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TIER1_SHA256:
        raise ValueError("一级字表摘要不一致")
    chars = raw.decode("utf-8").removesuffix("\n")
    if len(chars) != 3500 or len(set(chars)) != 3500 or len(chars.splitlines()) != 1:
        raise ValueError("一级字表应含 3,500 个唯一汉字")
    return chars


def _json_chars(obj):
    if isinstance(obj, str):
        yield from obj
    elif isinstance(obj, list):
        for value in obj:
            yield from _json_chars(value)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield from key
            yield from _json_chars(value)


_NON_SC_LITERALS = {
    "core/activity_plan.py": {"_PLAN_WORDS", "_SENTENCE"},  # 匹配输入，不用于出图
    "core/tau_terms.py": {"_MEASURED_HINTS", "_MEASURED_MODS"},  # 网页装备说明，使用浏览器字体
    "core/command_catalog.py": {"SEARCH_TERMS"},  # 仅用于输入匹配，无卡面字形需求
    "core/damage_calc.py": {"_TAU_TC"},
    "core/commands/daily.py": {"_BARO_PREDICT_TC"},
    "core/commands/market.py": {"_TC_DUCAT_TIERS"},
    "core/commands/riven.py": {"_TC_NEGATIVE_MARK"},
    "core/commands/wiki_misc.py": {"_PLAY_TC"},
    "core/worldstate/language.py": {"_EVENT_TEXT_TC"},
    "core/worldstate/nodes.py": {"_TC_NODE_NAME_UNAVAILABLE"},
    "core/formatting/cycles.py": {"_TC_DUVIRI_MOODS"},
    "core/formatting/relics.py": {"_TC_RELIC_SUFFIX", "_TC_RELIC_TIERS"},
    "core/display_values.py": {"_TC_RELIC_ETERNA"},
    "core/loadout_ocr.py": {"_PANEL_FIELDS_EN_TC"},
    "core/matching.py": {"_TC_VARIANT_TOKENS"},
    "core/parser.py": {
        "_TC_CALENDAR_WORD",
        "RIVEN_STAT_TC",
        "_TC_STAT_INPUT_ALIASES",
        "_TC_ELEMENT_NAMES",
        "_TC_ELEMENT_DAMAGE_SUFFIX",
    },
    "core/riven_analysis.py": {
        "_FOOTER_LABEL",
        "FOOTER_LABEL",
        "MASTERY_LABEL",
        "_FOOTER_UI",
        "_OUTSIDE_CARD_LABELS",
        "_EMBEDDED_STAT_ROWS",
        "RIVEN_CATEGORY_LABELS",
        "_STAT_CATEGORY_ANNOTATIONS",
    },
    "core/riven_ocr_reader.py": {"_PROPERTIES"},
}


def _builtin_tc_templates(tree):
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "_BUILTIN_MESSAGES"
                for target in node.targets
            )
            and isinstance(node.value, ast.Dict)
        ):
            return {
                id(triple.elts[2])
                for triple in node.value.values
                if isinstance(triple, ast.Tuple) and len(triple.elts) == 3
            }
    return set()


def _player_tc_templates(tree):
    """player_cards.localized(lang) 的第三项由繁中字体包绘制。"""
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(
            isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "t" for t in n.targets)
            and isinstance(n.value, ast.Call)
            and isinstance(n.value.func, ast.Name)
            and n.value.func.id == "localized"
            for n in fn.body
        ):
            continue
        for call in ast.walk(fn):
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "t"
                and len(call.args) == 3
                and all(isinstance(arg, (ast.Constant, ast.JoinedStr)) for arg in call.args)
            ):
                arg = call.args[2]
                if isinstance(arg, ast.Constant):
                    yield id(arg)
                else:
                    yield from (
                        id(value) for value in arg.values if isinstance(value, ast.Constant)
                    )


def collect_chars() -> set[str]:
    chars = set(tier1_chars() + EXTRA_SYMBOLS)
    for start, stop in ((0x20, 0x7F), (0x3000, 0x3040), (0xFF00, 0xFFF0)):
        chars.update(map(chr, range(start, stop)))
    # 将共享排版和当前安装的渲染器一起纳入语料，避免移动函数后丢字。
    profile = json.loads((ROOT / "profile.json").read_bytes())
    rendering = {
        ROOT
        / ("presentation/render.py" if profile["shell"] == "ui_modern" else "ui_orokin/render.py"),
        ROOT / "presentation/layout_rules.py",
        ROOT / "presentation/renderer_base.py",
    }
    for file in (
        ROOT / "main.py",
        *(ROOT / "core").rglob("*.py"),
        *rendering,
        ROOT / "host/webpanel.py",
        *(ROOT / "host/panel").rglob("*.py"),
        *(ROOT / "host/tasks").rglob("*.py"),
        ROOT / "host/panel_status.py",
        ROOT / "host/fissure_view.py",
        ROOT / "host/loadout_compare.py",
    ):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        non_sc = _NON_SC_LITERALS.get(file.relative_to(ROOT).as_posix(), ())
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
        }
        # 繁中界面用独立字体包，输入词条也不进入简中卡面。
        tc_only = {
            id(value)
            for node in tree.body
            if isinstance(node, (ast.Assign, ast.AnnAssign))
            and any(
                isinstance(target, ast.Name)
                and (
                    target.id in non_sc
                    or (file == ROOT / "core/i18n.py" and target.id.startswith("TC_"))
                    or (file == ROOT / "core/parser.py" and target.id == "_TC_STAT_INPUT_ALIASES")
                    or (file == ROOT / "core/drops.py" and target.id.startswith("_TC_SOURCE_"))
                    or (
                        (file in rendering or file == ROOT / "core/card_document.py")
                        and (target.id.startswith("_TC_") or target.id.endswith("_TC"))
                    )
                )
                for target in (node.targets if isinstance(node, ast.Assign) else (node.target,))
            )
            for value in ast.walk(node.value)
        }
        if file == ROOT / "core/ui_messages.py":
            tc_only.update(_builtin_tc_templates(tree))
        if file.relative_to(ROOT).as_posix() in {
            "core/plan_cards.py",
            "core/plan_sources.py",
            "core/player_tools.py",
        }:
            tc_only.update(_player_tc_templates(tree))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) not in docstrings and id(node) not in tc_only:
                    chars.update(node.value)
    for file in (
        *(DATA / name for name in BUSINESS_DATA),
        WIKI_SOURCE / "wiki_intro.json",
        WIKI_SOURCE / "wiki_intro_en.json",
    ):
        chars.update(_json_chars(json.loads(file.read_bytes())))
    return {ch for ch in chars if unicodedata.category(ch)[0] != "C"}


def open_sc_face(path: Path, weight: int) -> TTFont:
    font = TTFont(path, fontNumber=SC_FACE_INDEX, recalcBBoxes=False, recalcTimestamp=False)
    if (
        font["name"].getBestFamilyName() != "Noto Sans CJK SC"
        or font["OS/2"].usWeightClass != weight
    ):
        font.close()
        raise ValueError(f"源字体第 {SC_FACE_INDEX} 面不是预期的 SC 字重 {weight}：{path}")
    return font


def build(source: Path, chars: set[str]) -> tuple[bytes, bytes]:
    with open_sc_face(source, 400) as font:
        cmap = font.getBestCmap()
        if any(ord(ch) not in cmap for ch in tier1_chars()):
            raise ValueError("SC 源字体未覆盖全部一级字")
        points = sorted(ord(ch) for ch in chars if ord(ch) in cmap)
        options = subset.Options(
            layout_features=["*"],
            name_IDs=["*"],
            name_legacy=True,
            name_languages=["*"],
            notdef_outline=True,
            recommended_glyphs=True,
            hinting=False,
            recalc_timestamp=False,
        )
        sub = subset.Subsetter(options)
        sub.populate(unicodes=points)
        sub.subset(font)
        output = io.BytesIO()
        font.save(output, reorderTables=True)
    return output.getvalue(), "".join(map(chr, points)).encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-font", type=Path, default=FULL)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--frozen-charset", action="store_true")
    args = parser.parse_args()
    frozen = args.frozen_charset or not WIKI_SOURCE.is_dir()
    chars = set(CHARSET.read_text(encoding="utf-8")) if frozen else collect_chars()
    font, charset = build(args.source_font, chars)
    for path, data in ((OUT, font), (CHARSET, charset)):
        if args.check:
            if path.read_bytes() != data:
                raise SystemExit(f"重建字节不一致：{path}")
        else:
            path.write_bytes(data)
    print(f"一级字 3,500 全覆盖，字符集 {len(charset.decode())} 字，SC Regular {len(font):,} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
