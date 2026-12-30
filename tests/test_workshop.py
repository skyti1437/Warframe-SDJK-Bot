"""Run on a source checkout or a clean install of either UI. No server needed."""

import asyncio
import base64
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from host import recipes
from host.contracts import RenderRequest
from host.skins import SkinLibrary
from host.views import select
from presentation import workshop
from presentation.lab_cards import sample


def encoded(data):
    return base64.b64encode(data).decode()


def sample_request(kind):
    title, lines, footer = sample(kind)
    return RenderRequest(title, tuple(lines), footer, getattr(lines, "semantic", None))


class Choices(unittest.TestCase):
    def test_no_guesswork(self):
        style = workshop.Style.parse({"order": ["weekly", "world", "daily", "other"]})
        timer = sample_request("timers")
        ordered = workshop.arrange(timer, style)
        self.assertTrue(ordered.lines[0].startswith("◆ 每周"))
        self.assertCountEqual(timer.lines, ordered.lines)
        self.assertEqual(ordered.lines[-1], timer.lines[-1])
        for request in (
            replace(timer, lines=("◆ ?", *timer.lines)),
            sample_request("fissures"),
            sample_request("wm"),
        ):
            self.assertIs(workshop.arrange(request, style), request)

    def test_bad_documents(self):
        for obj in (
            {"path": "home"},
            {"density": 0},
            {"badge": 1},
            {"extension": []},
            {"order": ["world"] * 4},
            {"order": [[]] * 4},
            {"signature": "a\nb"},
            {"signature": "\u202ev"},
            {"signature": "X" * 17},
            {"colors": {"panel": "#FFFFFFGG"}},
            {"colors": {"url": "#000000"}},
        ):
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                workshop.Style.parse(obj)

    def test_short_lived_downloads(self):
        d = recipes.Downloads()
        with patch.object(recipes.time, "monotonic", return_value=0):
            keys = [d.put(bytes([i]), "a.json", "json") for i in range(6)]
        with patch.object(recipes.time, "monotonic", return_value=89):
            self.assertIsNone(d.take(keys[1]))
            self.assertEqual(d.take(keys[2])[-1], b"\x02")
            self.assertIsNone(d.take(keys[2]))
        with patch.object(recipes.time, "monotonic", return_value=90):
            self.assertIsNone(d.take(keys[3]))
        d.clear()
        self.assertIsNone(d.take(keys[4]))

    def test_exception_restores_preferences(self):
        with self.assertRaises(RuntimeError), workshop.using(workshop.Style(signature="tmp")):
            self.assertEqual(workshop.current().signature, "tmp")
            raise RuntimeError
        self.assertEqual(workshop.current(), workshop.DEFAULT)


class Library(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        path = Path(t.name)
        self.host = SimpleNamespace(
            renderer=select().renderer(path / "cards"), cfg={}, data_dir=path
        )
        self.lib = SkinLibrary(self.host)
        self.addAsyncCleanup(self.lib.manager.close)
        self.key = self.lib.active()
        self.style = {
            "signature": "南门 · A",
            "badge": False,
            "density": "compact",
            "extension": "contour",
            "colors": {"accent": "#acbcde"},
        }
        self.host.renderer.skin_library = self.lib
        self.addCleanup(self.host.renderer.release_cached_data)

    async def change(self, op, **fields):
        return await self.lib.apply(
            {"id": self.key, "op": op, "revision": self.lib.revision, **fields}
        )

    async def test_render_does_not_write(self):
        before = self.lib.status()
        first = self.lib.preview(self.key, "timers")
        custom = self.lib.preview(self.key, "timers", style=self.style)
        self.assertNotEqual(custom, first)
        self.assertEqual(self.lib.preview(self.key, "timers"), first)
        self.assertEqual(before, self.lib.status())
        self.assertFalse(self.lib.path.exists())
        with self.assertRaises(ValueError):
            await self.change("select", style={"colors": {"extra": "#001234"}})
        self.assertFalse(self.lib.path.exists())
        self.assertFalse(list(self.host.data_dir.rglob("*.png")))

    async def test_transaction_and_concurrency(self):
        data = {"id": self.key, "op": "select", "style": self.style, "revision": self.lib.revision}
        result = await asyncio.gather(
            *(self.lib.apply(data) for _ in range(7)), return_exceptions=True
        )
        self.assertEqual(sum(isinstance(r, ValueError) for r in result), 6)
        self.assertEqual(self.lib.revision, data["revision"] + 1)
        fresh = SkinLibrary(self.host)
        self.addAsyncCleanup(fresh.manager.close)
        self.assertEqual(fresh.draft(self.key), workshop.Style.parse(self.style))
        before = self.lib.path.read_bytes()
        rev = self.lib.revision
        with (
            patch("host.skins.paths.atomic_write_text", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            await self.change("select", style={})
        self.assertEqual(self.lib.path.read_bytes(), before)
        self.assertEqual(self.lib.revision, rev)
        if self.lib.native:

            class BrokenConfig(dict):
                def save_config(self):
                    raise OSError

            self.host._config = BrokenConfig()
            with self.assertRaises(ValueError):
                await self.change("select", style={})
            self.assertEqual(self.lib.path.read_bytes(), before)
            self.assertEqual(self.lib.revision, rev)
            self.assertEqual(self.host._config, {})

    async def test_portable(self):
        for fmt in ("zip", "json"):
            for sig in (False, True):
                data = await self.change("share", format=fmt, signed=sig, style=self.style)
                ticket = data["ticket"]
                name, media, payload = self.lib.downloads.take(ticket)
                self.assertIsNone(self.lib.downloads.take(ticket))
                self.assertTrue(name.endswith("." + fmt))
                self.assertEqual(media, recipes.TYPES[fmt])
                self.assertEqual(self.style["signature"].encode() in payload, sig)
                answer = await self.change("recipe", data=encoded(payload))
                expected = json.loads(data["recipe"])["style"]
                self.assertEqual(answer["draft"], {"id": self.key, "style": expected})
                self.assertFalse(self.lib.path.exists())
                self.assertEqual(self.lib.draft(self.key), workshop.DEFAULT)
                self.assertEqual(expected["signature"], self.style["signature"] if sig else "")

    async def test_no_unsafe_archives(self):
        raw = recipes.document(self.key, workshop.DEFAULT)
        pack = recipes._stored({"style.json": raw})
        for data in (
            b"{}",
            b"\xef\xbb\xbf[",
            b"[" * 1600 + b"]" * 1600,
            raw.replace(b'"style":', b'"style":{}, "style":'),
            raw.replace(b'"style":', b'"unrecognized":'),
            pack + b"\0",
            pack[:64] + b"!",
            b"PK\0\0",
            b"0" * 4097,
            recipes._stored({"style.json": raw, "base.zip": b"X"}),
            recipes._stored({"style.json": raw, "../hello": b"X"}),
        ):
            with self.assertRaises(ValueError):
                await self.change("recipe", data=encoded(data))
        self.assertFalse(self.lib.path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
