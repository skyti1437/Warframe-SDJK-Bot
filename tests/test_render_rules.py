"""互相独立的源码包都要执行这些测试，逐项检查当前默认布局及共享绘制入口。"""

from __future__ import annotations

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from edition import MODERN, PROFILE, ROOT, read_profile

sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

from core import i18n, render  # noqa: E402
from core.profile import PROFILE as installation  # noqa: E402
from core.ui_messages import ui  # noqa: E402
from presentation import layout_rules as rules, png  # noqa: E402
from presentation.renderer_base import RendererBase  # noqa: E402


class SharedDrawing(unittest.TestCase):
    def test_render_logs_keep_metrics_without_user_text_or_exception_details(self):
        renderer = object.__new__(render.ImageRenderer)
        private = "sample-private-card"
        for elapsed, error in ((0.03, None), (1.3, None), (0.1, ValueError(private))):
            with (
                self.subTest(elapsed=elapsed),
                patch.object(render.ImageRenderer, "available", True),
                patch.object(renderer, "_render", return_value="image", side_effect=error) as draw,
                patch.object(render, "_LOGGER") as log,
                patch("time.perf_counter", side_effect=[0, elapsed]),
            ):
                result = renderer.render(private, [private], "footer")
                draw.assert_called_once_with(private, [private], "footer")
                self.assertEqual(result, None if error else "image")
                self.assertNotIn(private, repr(log.mock_calls))
                log.exception.assert_not_called()
                if error:
                    self.assertIn("ValueError", repr(log.mock_calls))
                else:
                    method = log.warning if elapsed > 1.2 else log.info
                    self.assertEqual(method.call_args.args[1:], (elapsed * 1000, 1))

    def test_only_legacy_installations_can_lack_a_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            meta = root / "metadata.yaml"
            header = "name: sample\ndisplay_name: Sample\nversion: "
            meta.write_text(header + "v1.6.0", encoding="utf-8")
            self.assertRaises(FileNotFoundError, read_profile, root)
            meta.write_text(header + "v1.5.0", encoding="utf-8")
            self.assertEqual(read_profile(root)["brand"], "Sample")
            (root / "core").mkdir()
            (root / "core/profile.py").touch()
            self.assertRaises(FileNotFoundError, read_profile, root)

    def test_current_shell_owns_one_palette(self):
        entry = importlib.import_module(installation.shell + ".render")
        self.assertIs(render, entry)
        self.assertIs(render.ImageRenderer._drawing, entry)
        self.assertIs(render._rules.style, entry)
        self.assertIs(render.ImageRenderer._wrap_cached, RendererBase._wrap_cached)
        self.assertIs(render._save_flat_png, png.save)
        self.assertIs(render._classify_rows, rules._classify_rows)
        self.assertIs(render._mix, rules._mix)
        for name in (
            "ELEMENT_WORDS",
            "FACTION_WORDS",
            "MISSION_TYPE_WORDS_EN",
            "_MISSION_TYPE_WORDS_TC",
            "ELEMENT_WORDS_EN",
            "FACTION_WORDS_EN",
            "_ELEMENT_WORDS_TC",
            "_FACTION_WORDS_TC",
        ):
            self.assertIs(getattr(render, name), getattr(rules, name))
        self.assertIs(render.timer_column, rules.timer_column)

    def test_late_palette_binding(self):
        first, second = ModuleType("first"), ModuleType("second")
        first._MARK_CHIPS = {"Quick": (2, 3, 4)}
        second._MARK_CHIPS = {"Quick": (1, 2, 3)}
        a, b = rules.LayoutRules(first), rules.LayoutRules(second)
        with i18n.use_lang("zh"):
            self.assertEqual(a._mark_chip_colors()["Quick"], (2, 3, 4))
            first._MARK_CHIPS = {"Quick": (91, 92, 93)}
            self.assertEqual(a._mark_chip_colors()["Quick"], (91, 92, 93))
            self.assertEqual(b._mark_chip_colors()["Quick"], (1, 2, 3))

    def test_countdown_column_retains_every_duration(self):
        for locale, duration in (("zh", "6分钟"), ("en", "6m")):
            with self.subTest(locale=locale), i18n.use_lang(locale):
                value = ui("time.remaining", duration=duration)
                rows = [(1, ["A"], value, False)]
                self.assertEqual(rules.timer_column(rows), rows)
                with_header = [(0, ["Node"], "Expires", True), *rows]
                expected = [(0, ["Node"], "Expires", True), (1, ["A"], duration, False)]
                self.assertEqual(rules.timer_column(with_header), expected)
                self.assertEqual(with_header[1][2], value)
                self.assertEqual(rules.timer_column(expected), expected)

    def test_axis_handles_gaps_negative_and_constant_data(self):
        self.assertEqual(rules.chart_bounds([None, None]), (0.0, 1.0))
        for data in ([-1, -1], [-20, None, -19], [-3, 3], [0, 0], [1, None, 1], [3, 8]):
            with self.subTest(values=data):
                low, high = rules.chart_bounds(data)
                self.assertLess(low, high)
                known = [v for v in data if v is not None]
                self.assertLessEqual(low, min(known))
                self.assertGreaterEqual(high, max(known))
                if min(known) >= 0:
                    self.assertGreaterEqual(low, 0)

    def test_png_preserves_alpha_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "card.png"
            with Image.new("RGBA", (3, 5), (1, 2, 3, 71)) as picture:
                png.save(picture, target, custom_background=True)
                self.assertRaises(FileExistsError, png.save, picture, target)
                with Image.open(target) as actual:
                    self.assertEqual(actual.mode, picture.mode)
                    self.assertEqual(actual.tobytes(), picture.tobytes())
                failed = target.with_name("failure.png")
                with patch.object(picture, "save", side_effect=OSError("fixture")):
                    self.assertRaises(OSError, png.save, picture, failed)
                self.assertFalse(failed.exists())

    def test_localized_identity_and_real_default_layout(self):
        self.assertEqual(installation.display_brand("zh"), PROFILE["brand"])
        self.assertTrue(installation.display_brand("en").isascii())
        self.assertEqual(installation.display_brand("missing"), PROFILE["brand"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            renderer = render.ImageRenderer(path)
            saved = render.theme_state()
            try:
                for layout in ("void", "classic", "atlas", "prism") if MODERN else ("orokin",):
                    with self.subTest(layout=layout):
                        if MODERN:
                            renderer.lab_card_layout = layout
                        else:
                            self.assertEqual(layout, installation.default_skin)
                        result = renderer.render("虚空裂隙", ["◆ 古纪", "· 生存　金星　剩余 6分钟"])
                        self.assertTrue(result)
                        if MODERN:
                            self.assertEqual(render.theme_state()["layout"], layout)
                        with Image.open(result) as picture:
                            picture.load()
                            self.assertEqual(picture.format, "PNG")
                            self.assertGreater(picture.height, 90)
                            self.assertGreater(picture.width, 300)
                            self.assertGreater(len(picture.getcolors(1 << 22)), 20)
            finally:
                render.apply_theme(**saved)


if __name__ == "__main__":
    unittest.main()
