"""声明式界面包的输入、真实排版、安装事务和宿主边界。全部离线。"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO
import gc
import json
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings
import zipfile

from PIL import Image, ImageFont, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import card_fonts
from core.card_document import DisplayRows, CardPage
from core.formatting import market, merchants, cycles
from core.commands.base import Reply
from host import interface_packs, pack_painter
from host.contracts import RenderRequest
from host.skins import SkinLibrary, SkinPort
from host.views import select
from presentation.interfaces import archive, catalog, model, paint, samples, schema, templates


def starter(*cards, name="orbit", views=(), console=False):
    doc = templates.starter(name)
    doc["manifest.json"].update(cards=list(cards), views=list(views), console=console)
    return {k: doc[k] for k in schema.manifest(doc["manifest.json"])}


def image_doc(size=(72, 48), *, frames=1):
    doc = starter("fissures")
    doc["manifest.json"]["assets"] = {"mark": "自绘 · CC0"}
    doc["cards/fissures.json"]["layout"]["children"][0]["image"] = "mark"
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Owner", "not-part-of-the-image")
    buffer = BytesIO()
    with Image.new("RGBA", size, (80, 22, 16, 190)) as first:
        args = {"pnginfo": metadata}
        if frames > 1:
            args.update(save_all=True, append_images=[Image.new("RGBA", size, "red")])
        first.save(buffer, "PNG", **args)
    doc["assets/mark.png"] = archive.encoded(buffer.getvalue())
    return doc


def custom():
    doc = starter("fissures")
    layout = doc["cards/fissures.json"]["layout"]
    layout["children"] = [
        {"type": "heading", "decoration": "split", "align": "end"},
        {"type": "rule"},
        {
            "type": "group",
            "by": "mission",
            "mode": "tiles",
            "columns": 2,
            "row": {
                "type": "panel",
                "children": [
                    {
                        "type": "grid",
                        "columns": 2,
                        "gap": 7,
                        "children": [
                            {"type": "emblem", "field": "era"},
                            {"type": "badge", "field": "tags", "if_present": True},
                            {"type": "text", "field": "planet"},
                            {"type": "text", "field": "node", "align": "end"},
                        ],
                    },
                    {"type": "rule"},
                    {"type": "text", "field": "faction", "label": True, "style": "title"},
                    {"type": "countdown", "field": "remaining", "tone": "accent"},
                ],
            },
        },
        {"type": "stats", "fields": ["hard"]},
    ]
    return doc


class FontSizes(unittest.TestCase):
    """多语言界面反复换字号时，共享与降级都必须保持字形和代际隔离。"""

    def setUp(self):
        self.path = card_fonts._Fonts.PACKED[0]
        self.raw = self.path.read_bytes()
        self.cache = card_fonts._FontSizeCache()

    def load(self, n):
        return self.cache.load(("regular", n), self, None, self.raw, 0, n)

    def test_same_glyphs_and_lifetime(self):
        first = self.load(17)
        self.assertIs(self.load(17), first)
        self.assertIs(first._wf_fonts(), self)
        for size in (17, 23, 39):
            actual = self.load(size)
            expected = ImageFont.truetype(BytesIO(self.raw), size * card_fonts.SS)
            self.assertEqual(actual.font_bytes, self.raw)
            self.assertEqual(actual.getname(), expected.getname())
            self.assertEqual(bytes(actual.getmask("裂隙 A1")), bytes(expected.getmask("裂隙 A1")))
        if self.cache._share:
            self.assertEqual(len(self.cache._faces), 1)
            face = self.cache._faces[self.raw]
            descriptor = face.path
            with self.assertRaises(OSError):
                with open(descriptor, "r+b", buffering=0) as sealed:
                    sealed.write(b"x")
            previous = face.close
            del face
            self.cache = card_fonts._FontSizeCache()
            gc.collect()
            self.assertFalse(previous.alive)
            self.assertTrue(first.getmask("裂隙").getbbox())
            self.assertTrue(first.font_variant(size=42).getmask("裂隙").getbbox())

    def test_no_proc_or_no_sealing(self):
        self.cache._share = True
        with patch.object(card_fonts, "_ReadOnlyFace", side_effect=OSError) as attempt:
            direct = self.cache.load("file", self, str(self.path), None, 0, 18)
            self.assertEqual(direct.path, str(self.path))
            attempt.assert_not_called()
            self.assertEqual(self.load(18).getname(), direct.getname())
            self.assertTrue(self.load(24).getmask("裂隙").getbbox())
            attempt.assert_called_once()
        self.assertFalse(self.cache._faces)

    def test_open_failure_releases_snapshot(self):
        self.cache._share = True
        with patch.object(card_fonts, "_ReadOnlyFace") as make:
            make.return_value.open.side_effect = PermissionError
            self.assertTrue(self.load(18).getmask("A").getbbox())
            self.assertTrue(self.load(24).getmask("B").getbbox())
            make.assert_called_once()
            self.assertFalse(self.cache._faces)


class Schema(unittest.TestCase):
    def test_independent_and_deterministic(self):
        for name in ("orbit", "index"):
            doc = templates.starter(name)
            pack = archive.compile_document(doc)
            self.assertEqual(archive.unpack(pack.raw).document(), doc)
            self.assertEqual(archive.compile_document(dict(reversed(doc.items()))).raw, pack.raw)
            self.assertEqual(archive.unpack(pack.raw).digest, pack.digest)
            pack.info()["cards"].clear()
            pack.document()["themes/main.json"].clear()
            self.assertTrue(pack.theme)
            self.assertTrue(pack.manifest["cards"])
        for draft in [
            starter("wm"),
            starter(views=["collection"]),
            starter(console=True),
            custom(),
        ]:
            self.assertEqual(archive.unpack(archive.compile_document(draft).raw).document(), draft)

    def test_invalid_fields_and_capabilities(self):
        for key, value in [
            ("id", "prism"),
            ("id", "CON"),
            ("id", "aux"),
            ("name", "A\u202eB"),
            ("version", "1"),
            ("skin_api", True),
            ("license", "https://bad.invalid"),
            ("requires", "3.0"),
            ("views", ["other"]),
            ("cards", ["wm", "wm"]),
            ("author", "<x>"),
            ("actions", {}),
            ("console", 1),
            ("cards", [[]]),
        ]:
            bad = templates.starter()
            bad["manifest.json"][key] = value
            with self.subTest(key=key), self.assertRaises(schema.Invalid):
                archive.compile_document(bad)
        for mutate in [
            lambda d: d.update({"other.json": {}}),
            lambda d: d.pop("views/fissure-watch.json"),
            lambda d: d["console/overview.json"].update(home=[]),
            lambda d: d["console/overview.json"].update(navigation=["settings"] * 5),
            lambda d: d["console/overview.json"].update(shortcuts=["not-an-action"]),
            lambda d: d["console/overview.json"].update(details=["reg"]),
            lambda d: d["views/fissure-watch.json"].update(order=["results", "watch"]),
            lambda d: d["views/fissure-watch.json"].update(callback="run"),
            lambda d: d["views/player-tools.json"].update(group_by="planet"),
            lambda d: d["views/fissure-watch.json"].update(group_by={}),
            lambda d: d["themes/main.json"]["light"].update(ink="#FFFFFF"),
            lambda d: d["themes/main.json"]["dark"].update(surface="#FFFFFF"),
            lambda d: d["themes/main.json"].update(motion="infinite"),
            lambda d: d["cards/wm.json"].update(page_size=23),
            lambda d: d["cards/wm.json"].update(route="help"),
            lambda d: d["cards/default.json"].update(css="none"),
            lambda d: d["cards/fissures.json"].update(page_size=300),
            lambda d: d["cards/fissures.json"].update(page_size=True),
            lambda d: d["cards/fissures.json"]["layout"]["children"].pop(0),
            lambda d: d["cards/fissures.json"]["layout"]["children"][0].update(image="no"),
            lambda d: d["cards/fissures.json"]["layout"]["children"][-1].update(by="era"),
            lambda d: d["cards/wm.json"]["layout"]["children"][-1].update(mode="table"),
            lambda d: d["cards/help.json"]["layout"]["children"][-1].update(mode="orbit"),
        ]:
            d = templates.starter()
            mutate(d)
            with self.assertRaises(schema.Invalid):
                archive.compile_document(d)
        for change in [
            {"field": "faction"},
            {"field": "unknown"},
            {"type": "script"},
            {"type": "countdown"},
            {"weight": 0},
            {"tone": "base"},
            {"if_present": 1},
        ]:
            d = custom()
            d["cards/fissures.json"]["layout"]["children"][2]["row"]["children"][0]["children"][
                0
            ].update(change)
            with self.subTest(change=change), self.assertRaises(schema.Invalid):
                archive.compile_document(d)
        doc = custom()
        root = doc["cards/fissures.json"]["layout"]["children"][2]
        for _ in range(6):
            root["row"] = {"type": "stack", "children": [root["row"]]}
        with self.assertRaisesRegex(schema.Invalid, "complex"):
            archive.compile_document(doc)
        bad = custom()
        bad["cards/fissures.json"]["layout"]["children"][2]["row"]["children"].pop()
        with self.assertRaisesRegex(schema.Invalid, "remaining"):
            archive.compile_document(bad)

    def test_normalize_raster(self):
        pack = archive.compile_document(image_doc())
        self.assertNotIn(b"not-part-of-the-image", pack.raw)
        self.assertEqual(archive.unpack(pack.raw).raw, pack.raw)
        with Image.open(BytesIO(pack.images["mark"])) as i:
            self.assertEqual(i.getpixel((1, 1)), (80, 22, 16, 190))
        for d in [
            image_doc((1025, 2)),
            image_doc(frames=2),
            {**image_doc(), "assets/mark.png": archive.encoded(b"not an image")},
            {**image_doc(), "assets/mark.png": "bad@"},
        ]:
            with self.assertRaises(schema.Invalid):
                archive.compile_document(d)
        unused = image_doc()
        del unused["cards/fissures.json"]["layout"]["children"][0]["image"]
        with self.assertRaisesRegex(schema.Invalid, "unused"):
            archive.compile_document(unused)

    def test_zip_envelope_and_untrusted_names(self):
        doc = starter("wm")
        pack = archive.compile_document(doc)
        files = {k: archive.serialize(v) for k, v in doc.items()}
        for extra in [
            "../entry",
            "/entry",
            "C:/entry",
            "cards\\wm.json",
            "assets/x.svg",
            "cards/WM.json",
            "__init__.py",
            "assets/unlisted.png",
            "views/not-allowed.json",
        ]:
            with self.subTest(extra=extra), self.assertRaises(schema.Invalid):
                archive.unpack(archive._zip({**files, extra: b"{}"}))
        for data in [
            b"bad",
            pack.raw[:-1],
            pack.raw + b"data",
            b"prefix" + pack.raw,
            b"x" * (archive.MAX_ZIP + 1),
            archive._zip({**files, "manifest.json": b'{"id":1,"id":2}'}),
            archive._zip({**files, "invalid.json": b'{"x":NaN}'}),
            archive._zip({**files, "themes/main.json": b"x" * 40000}),
            archive._zip({**files, "cards/wm.json": b"\xff"}),
            archive._zip({**files, "themes/main.json": b"[" * 2000 + b"]" * 2000}),
        ]:
            with self.assertRaises(schema.Invalid):
                archive.unpack(data)
        for mode in ["link", "header", "extra", "note", "repeat", "ratio", "utf"]:
            buffer = BytesIO()
            with zipfile.ZipFile(buffer, "w") as z, warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                for k, v in files.items():
                    info = zipfile.ZipInfo(k)
                    if mode == "link":
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    if mode == "note":
                        info.comment = b"meta"
                    if mode == "extra":
                        info.extra = b"\x01\x00\x00\x00"
                    if mode == "ratio":
                        v = b" " * 30000 + v
                        info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, v)
                if mode == "repeat":
                    z.writestr("manifest.json", files["manifest.json"])
            if mode == "ratio":
                with zipfile.ZipFile(buffer) as entries:
                    self.assertTrue(
                        any(i.file_size > 100 * i.compress_size for i in entries.infolist())
                    )
            data = bytearray(buffer.getvalue())
            if mode == "header":
                data[6] = 1
            if mode == "utf":
                data[30] = 255
            with self.subTest(mode=mode), self.assertRaises(schema.Invalid):
                archive.unpack(bytes(data))

    def test_bounded_host_envelope(self):
        normal = {"op": "export", "revision": 2**46 - 1, "document": starter("help")}
        self.assertEqual(archive.parse_request(archive.serialize(normal)), normal)
        for raw in (
            b'{"op":"reset","op":"remove"}',
            b'{"revision":1.5}',
            b"[]",
            b" " * 2500000 + b"{}",
        ):
            with self.assertRaises(schema.Invalid):
                archive.parse_request(raw)

    def test_raw_source_edits_reject_duplicate_and_oversized_json(self):
        source = starter("wm")
        name = "cards/wm.json"
        valid = json.dumps(source[name])
        self.assertEqual(archive.replace_source(source, name, valid).document(), source)
        duplicate = valid.replace('{"route":', '{"route":"bad","route":', 1)
        self.assertNotEqual(valid, duplicate)
        with self.assertRaisesRegex(schema.Invalid, "duplicate"):
            archive.replace_source(source, name, duplicate)
        with self.assertRaisesRegex(schema.Invalid, "path"):
            archive.replace_source(source, "cards/help.json", valid)
        with self.assertRaisesRegex(schema.Invalid, "json"):
            archive.replace_source(source, name, "{")
        nested = []
        for _ in range(64):
            nested = [nested]
        with self.assertRaisesRegex(schema.Invalid, "complex"):
            archive.compile_document({**source, name: {"layout": nested}})
        with self.assertRaisesRegex(schema.Invalid, "complex"):
            archive.compile_document({**source, name: {"row": [False] * 5000}})

    def test_cannot_follow_links_in_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, value in starter("default").items():
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(archive.serialize(value))
            self.assertEqual(archive.read_folder(root).manifest["cards"], ["default"])
            (root / "assets").symlink_to(root, target_is_directory=True)
            with self.assertRaises(schema.Invalid):
                archive.read_folder(root)

    def test_trade_numbers_follow_whispers_and_native_pages(self):
        orders = [
            dict(
                user=dict(ingame_name=name, status=state, reputation=rank, id="internal"),
                order_type=side,
                platinum=price,
                quantity=quantity,
                mod_rank=rank,
            )
            for name, state, rank, price, quantity, side in [
                ("First", "ingame", 5, 17, 2, "sell"),
                ("Second", "ingame", 0, 21, 1, "sell"),
                ("Third", "offline", 5, 7, 4, "sell"),
                ("Trade", "online", 1, 8, 2, "buy"),
            ]
        ]
        for page, buy, sellers, prices in [
            (1, False, ["First", "Second"], ["17p", "21p"]),
            (2, False, ["Third"], ["7p"]),
            (1, True, ["Trade"], ["8p"]),
        ]:
            semantic = CardPage("wm", "market", "ORDERS")
            args = dict(buy=buy, page=page, page_size=2)
            plain = market.fmt_wm_orders("Serration", orders, **args)
            result = market.fmt_wm_orders("Serration", orders, **args, semantic=semantic)
            self.assertEqual(result, plain)
            rows = model.rows_for("wm", result[1].display_rows.items)
            self.assertEqual([r["seller"] for r in rows], sellers)
            self.assertEqual([r["price"] for r in rows], prices)
            for pos, (row, contact) in enumerate(
                zip(rows, semantic.listings.values(), strict=True), 1
            ):
                self.assertEqual(row["number"], str(pos))
                self.assertIn(row["seller"], contact.message)
                self.assertNotIn("internal", str(row))
                self.assertNotIn("/w ", str(row))
            if page == 1 and not buy:
                self.assertEqual([r["quantity"] for r in rows], ["×2", "×1"])
                self.assertNotEqual(rows[0]["details"], rows[1]["details"])

    def test_schedule_and_shop_hints(self):
        _, lines = cycles.fmt_timers([("仲裁", None)], failures=["仲裁"])
        timers = lines.display_rows
        self.assertEqual(timers.items[0]["state"], "failed")
        self.assertTrue(timers.items[0]["remaining"] and timers.notes)
        item = {
            "en": "Vosfor Cache",
            "name": "荧尘储藏箱",
            "badge_count": 5,
            "costs": [{"name": "通用羊水", "en": "Universal Amniotika", "qty": 250}],
        }
        sample = {"items": [item], "observed": "2026-12-21"}
        title, lines = merchants.fmt_natahgasa_week(sample, stale=True)
        doc = lines.display_rows
        self.assertEqual((title, lines), merchants.fmt_natahgasa_week(sample, stale=True))
        self.assertEqual(doc.items[0]["packs"], 5)
        self.assertFalse(doc.items[0]["limit"])
        self.assertTrue(doc.items[0]["stale"])
        self.assertIn("250", doc.items[0]["costs"])
        self.assertEqual(doc.intro, lines[:2])
        self.assertIn(lines[-1], doc.notes)

    def test_data_fields_and_order(self):
        market = samples.sample("wm")
        valid = {**market.rows[0], "private_data": "ignored"}
        self.assertNotIn("private_data", model.rows_for("wm", [valid])[0])
        self.assertEqual(market.pages({"page_size": 1}), (market,))
        for data in [{**valid, "price": ""}, {**valid, "seller": None}, {**valid, "number": ""}]:
            with self.assertRaises(schema.Invalid):
                model.rows_for("wm", [data])
        with self.assertRaises(schema.Invalid):
            model.rows_for("natahgasa", [{"offer": "a", "costs": "", "limit": ""}])
        with self.assertRaises(schema.Invalid):
            model.rows_for("fissures", [{}] * 257)
        case = samples.sample("fissures", "zh", "90")
        for size in [12, 15, 30, 60, 90]:
            pages = case.pages({"page_size": size})
            self.assertEqual([row for page in pages for row in page.rows], list(case.rows))
            if len(pages) > 1:
                self.assertEqual(pages[-1].page, (len(pages), len(pages)))
        with self.assertRaises(schema.Invalid):
            replace(case, rows=case.rows * 2).pages({"page_size": 12})


class ExpandedCards(unittest.TestCase):
    def test_card_library_is_complete_unique_and_compatible(self):
        from presentation.interfaces import card_catalog

        keys = [key for rows in catalog.COLLECTIONS.values() for key in rows]
        self.assertEqual((len(keys), len(set(keys))), (46, 46))
        self.assertEqual(set(keys), set(card_catalog.CARDS))
        self.assertTrue(set(catalog.BASE_CARDS).isdisjoint(keys))
        self.assertEqual(set(catalog.FIELDS), set(catalog.BASE_CARDS) | set(keys))
        for choices in ("orbit", "index"):
            for group, names in catalog.COLLECTIONS.items():
                with self.subTest(template=choices, group=group):
                    doc = templates.starter(choices, cards=names)
                    compiled = archive.compile_document(doc)
                    self.assertEqual(len(compiled.docs), 2 + len(names))
                    self.assertFalse(compiled.manifest["views"] or compiled.manifest["console"])
                    self.assertEqual(archive.unpack(compiled.raw).document(), doc)
                    for route in names:
                        for lang in catalog.LANGS:
                            sample = samples.sample(route, lang)
                            self.assertTrue(sample.rows)
                            self.assertTrue(
                                all(set(r) == set(catalog.FIELDS[route]) for r in sample.rows)
                            )
                            self.assertNotEqual(
                                sample.rows, samples.sample(route, lang, "long").rows
                            )
                            self.assertNotEqual(
                                sample.rows, samples.sample(route, lang, "missing").rows
                            )
                            self.assertTrue(catalog.label(route, lang))
                            self.assertTrue(
                                all(catalog.label(col, lang) for col in catalog.FIELDS[route])
                            )
        for key, bad in (("wm", "late"), ("coda", "30"), ("fissures", "late"), ("help", "90")):
            with self.assertRaises(schema.Invalid):
                samples.sample(key, "zh", bad)

    def test_partial_projects_and_fixed_pages(self):
        for key in sorted(catalog.FIXED_PAGES):
            doc = templates.starter(cards=[key])
            doc["cards/" + key + ".json"]["page_size"] = 12
            with self.subTest(card=key), self.assertRaises(schema.Invalid):
                archive.compile_document(doc)
            if key != "default":
                sheet = samples.sample(key)
                large = replace(sheet, rows=sheet.rows * 12)
                self.assertEqual(large.pages({"page_size": 12}), (large,))
        sheet = samples.sample("fissures", "en", "90")
        self.assertEqual(len(sheet.pages({"page_size": 30})), 3)
        self.assertEqual(len(replace(sheet, page=(2, 4)).pages({"page_size": 30})), 1)
        for key in ("wr", "rm", "xh", "wm"):
            doc = templates.starter(cards=[key])
            row = doc["cards/" + key + ".json"]["layout"]["children"][-1]
            row.update(type="group", by="seller")
            with self.assertRaises(schema.Invalid):
                archive.compile_document(doc)

    def test_table_variants_refuse_unrecognized_shapes(self):
        from host.interface_rows import display_for
        from core.card_document import CardSemantics

        lines = ["before"]
        page = CardPage("relic", "relic_rewards", "loot")
        table = page.table(
            lines, ("chip", "reward", "ducats", "value", "value"), ("tier", "item", "D", "p", "D/p")
        )
        table.append(lines, ("Rare", "⟦b⟧Example⟦/b⟧", "100", "8p", "12.5"))
        lines.append("after")
        page.search_terms[2] = "private-alias"
        page.records.append({"internal": "sensitive"})
        reply = Reply("Relic", lines, semantic=CardSemantics((page,)))
        view = display_for(reply, "relic")
        self.assertEqual(view.items[0]["reward"], "Example")
        self.assertEqual(view.items[0]["chance"], "")
        self.assertEqual((view.intro, view.notes), (["before"], ["after"]))
        self.assertNotIn("private-alias", repr(view))
        self.assertNotIn("sensitive", repr(view))
        self.assertIsNone(display_for(reply, "drops"))
        page.variant = "other"
        self.assertIsNone(display_for(reply, "relic"))
        page.variant = "relic_rewards"
        table.members[1] = (3, table.members[1][1], False)
        self.assertIsNone(display_for(reply, "relic"))
        table.members[1] = (2, ("not all cells",), False)
        self.assertIsNone(display_for(reply, "relic"))

    def test_auction_columns_keep_order_and_exclude_contacts(self):
        from core.formatting import auctions, lich
        from core.card_document import CardSemantics
        from host.interface_rows import display_for

        inputs = [
            dict(
                id="fixture-" + str(i),
                visible=True,
                closed=False,
                starting_price=i,
                buyout_price=i,
                owner=dict(
                    ingame_name=f"Trader{i}", status="ingame", reputation=i, id="not-for-display"
                ),
                item=dict(
                    name="Example",
                    element="heat",
                    damage=30 + i,
                    mod_rank=8,
                    re_rolls=1,
                    having_ephemera=i == 1,
                    attributes=[],
                ),
            )
            for i in (1, 2)
        ]
        for route in ("wr", "xh"):
            page = CardPage(route, "auctions", "Market")
            if route == "wr":
                _, lines, _ = auctions.fmt_wr_auctions("Example", inputs, semantic=page)
            else:
                lines = lich.fmt_lich_table(inputs, semantic=page)
            reply = Reply("Orders", lines, whisper=["do not copy"], semantic=CardSemantics((page,)))
            rows = display_for(reply, route)
            self.assertEqual([x["seller"] for x in rows.items], ["Trader1", "Trader2"])
            self.assertEqual([x["price"] for x in rows.items], ["1p", "2p"])
            self.assertEqual(len(page.listings), 2)
            for text in ("do not copy", "not-for-display", "fixture-1"):
                self.assertNotIn(text, repr(rows))
            self.assertEqual(set(rows.items[0]), set(catalog.FIELDS[route]))

    def test_long_headings_and_units_remain_readable(self):
        from host.interface_rows import legend
        from core.ui_messages import ui

        for value, before in (
            ("武器（第1/1页）", 8),
            ("合计 52.1%", 6),
            ("第一行，第二行", 3),
            ("First word", 8),
        ):
            split = paint._break_at(value, before)
            self.assertGreater(split, 0)
            self.assertLessEqual(split, before)
            self.assertNotIn(value[split], "，）%")
            self.assertNotIn(value[split - 1], "（")
        msg = ui("riven.stats_legend")
        self.assertNotIn("红色", legend([msg], "zh")[0])
        self.assertTrue(legend([msg + "；补充说明"], "zh")[0].endswith("；补充说明"))


class Installed(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        renderer = select().renderer(self.root / "cards")
        self.host = SimpleNamespace(cfg={}, renderer=renderer, data_dir=self.root)
        self.library = renderer.skin_library = SkinLibrary(self.host)
        self.addAsyncCleanup(self.library.manager.close)
        self.port = SkinPort(renderer)
        self.addCleanup(self.port.close)
        self.store = self.library.interfaces

    def run_op(self, op, **kw):
        return self.store.request({"op": op, "revision": self.store.status()["revision"], **kw})

    def install(self, doc, targets=None):
        review = self.run_op("review", document=doc)
        info = review["info"]
        status = self.run_op("install", token=review["token"], digest=info["digest"])
        self.assertNotIn(info["id"], status["targets"].values())
        if targets:
            self.run_op("apply", id=info["id"], targets=targets)
        return info["id"]

    async def test_card_catalog_checks_selection_and_preserves_library(self):
        info = self.store.status()
        self.assertEqual(info["maxFiles"], 28)
        self.assertEqual(len(info["fields"]), 52)
        for names in ([], ["wr", "wr"], [1], ["__proto__"], list(info["fields"])[:27]):
            with self.subTest(value=names), self.assertRaises(schema.Invalid):
                self.run_op("cards", template="orbit", cards=names)
        with self.assertRaises(schema.Invalid):
            self.run_op("cards", template="unknown", cards=["coda"])
        doc = self.run_op("cards", template="index", cards=["tenet", "coda"])["document"]
        self.assertEqual(
            set(doc), {"themes/main.json", "manifest.json", "cards/tenet.json", "cards/coda.json"}
        )
        self.assertFalse(self.store.status()["targets"] or self.store.status()["installed"])
        key = self.install(doc, ["card:coda"])
        current = self.store.status()["targets"]
        self.assertEqual(current, {"card:coda": key})
        with self.assertRaises(schema.Invalid):
            self.run_op("apply", id=key, targets=["card:wm"])
        self.assertEqual(self.store.status()["targets"], current)
        self.assertIn("tenet", self.run_op("read", id=key)["document"]["manifest.json"]["cards"])

    async def test_approval_is_bound_and_stale_actions_fail(self):
        doc = starter("wm")
        initial = self.store.status()["revision"]
        with self.assertRaises(schema.Invalid):
            self.run_op("install", token="invalid", digest="bad")
        reviewed = self.run_op("review", document=doc)
        auth = {"token": reviewed["token"], "digest": reviewed["info"]["digest"]}
        with self.assertRaisesRegex(schema.Invalid, "expired"):
            self.run_op("install", **{**auth, "digest": "invalid"})
        with (
            patch.object(interface_packs.time, "monotonic", return_value=1e11),
            self.assertRaisesRegex(schema.Invalid, "expired"),
        ):
            self.run_op("install", **auth)
        self.run_op("install", **auth)
        with self.assertRaisesRegex(schema.Invalid, "expired"):
            self.run_op("install", **auth)
        with self.assertRaisesRegex(schema.Invalid, "stale"):
            self.store.request(dict(op="reset", revision=initial))
        with self.assertRaises(schema.Invalid):
            self.run_op("apply", id=doc["manifest.json"]["id"], targets=["console"])
        with self.assertRaises(schema.Invalid):
            self.run_op("reset", extra=True)
        self.assertFalse(self.store.status()["targets"])

    async def test_replacement_and_undo_survive_reloading(self):
        active = self.library.active()
        doc = starter("wm", "timers", console=True)
        key = self.install(doc, ["card:timers", "card:wm", "console"])
        other = self.install(starter("wm", name="index"), ["card:wm"])
        original = self.store.status()["targets"]
        self.assertEqual(original, {"card:wm": other, "card:timers": key, "console": key})
        self.store.status()["console"]["theme"].clear()
        self.assertTrue(self.store.overview()["theme"])
        self.run_op("read", id=key)["document"]["manifest.json"]["name"] = "not saved"
        self.assertNotEqual(
            self.run_op("read", id=key)["document"]["manifest.json"]["name"], "not saved"
        )
        doc["manifest.json"]["version"] = "1.1.0"
        self.install(doc)
        self.assertEqual(self.store.status()["targets"], {"card:wm": other})
        self.store = interface_packs.Library(self.host, self.library.downloads)
        status = self.run_op("undo")
        self.assertEqual(status["targets"], original)
        self.assertTrue(self.store.overview())
        self.assertEqual(
            self.run_op("read", id=key)["document"]["manifest.json"]["version"], "1.0.0"
        )
        self.run_op("remove", id=key)
        self.assertFalse(self.store.status()["undo"])
        self.assertIsNone(self.store.overview())
        self.assertEqual(self.store.status()["targets"], {"card:wm": other})
        self.assertEqual(self.library.active(), active)
        self.assertFalse(self.library.path.exists())
        self.store.close()
        self.assertFalse(self.store.status()["installed"])
        with self.assertRaisesRegex(schema.Invalid, "closed"):
            self.run_op("reset")

    async def test_invalid_state_requires_recovery(self):
        doc = starter("wm")
        self.install(doc, ["card:wm"])
        data = json.loads(self.store.path.read_bytes())
        data["current"]["targets"]["console"] = doc["manifest.json"]["id"]
        before = json.dumps(data).encode()
        self.store.path.write_bytes(before)
        self.store = interface_packs.Library(self.host, self.library.downloads)
        self.assertTrue(self.store.status()["corrupt"])
        self.assertFalse(self.store.status()["installed"])
        with self.assertRaisesRegex(schema.Invalid, "corrupt"):
            self.run_op("reset")
        with (
            patch.object(interface_packs.paths, "atomic_write_text", side_effect=OSError()),
            self.assertRaises(OSError),
        ):
            self.run_op("recover")
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertFalse(self.run_op("recover")["corrupt"])
        self.assertEqual(next(self.root.glob("invalid-layout-*.json")).read_bytes(), before)

    async def test_special_and_default_paths(self):
        data = samples.sample("fissures", "zh", "90")
        parsed = SimpleNamespace(command="fissures")
        reply = Reply(
            "虚空裂隙",
            ["原始文字"],
            whisper=["private"],
            display_rows=DisplayRows("fissures", list(data.rows)),
        )
        self.assertEqual(self.store.plan(reply, parsed), (reply, ()))
        self.install(starter("fissures", "default"), ["card:fissures"])
        body, bound = self.store.plan(reply, parsed)
        self.assertEqual(len(bound), 3)
        self.assertEqual(len(body.pages), 3)
        self.assertIsNot(body, reply)
        self.assertFalse(reply.pages)
        self.assertEqual(sum(len(b.sheet.rows) for b in bound), 90)
        self.assertFalse(any("private" in str(b.sheet) for b in bound))
        for skipped in (replace(reply, raw_text="direct"), replace(reply, text_only=True)):
            self.assertEqual(self.store.plan(skipped, parsed), (skipped, ()))
        unknown = SimpleNamespace(command="sortie")
        self.assertEqual(self.store.plan(reply, unknown), (reply, ()))
        request = RenderRequest("标题", ("普通行",), "", interface=bound[0])
        with patch.object(pack_painter, "render", side_effect=OSError("test")):
            result = self.port.render(request)
            self.assertTrue(result.path)
            self.assertEqual(self.store.status()["fallback"], {"fissures": "render"})
        self.run_op("reset")
        self.assertEqual(self.store.plan(reply, parsed), (reply, ()))
        self.assertFalse(self.store.status()["fallback"])

    async def test_views_keep_host_boundaries(self):
        name = "fissure-watch"
        self.install(starter(views=[name]), ["view:" + name])
        view = {"name": name, "data": {"sdjk_layout": {"forged": True}, "can_subscribe": False}}
        self.store.decorate(view)
        descriptor = view["data"]["sdjk_layout"]
        self.assertNotIn("forged", descriptor)
        self.assertFalse(view["data"]["can_subscribe"])
        descriptor["theme"].clear()
        self.assertTrue(self.store.view(name)["theme"])
        self.assertIsNone(self.store.view("not-registered"))
        big = {"name": name, "data": {"x": "a" * (1024 * 1024 - 36)}}
        self.store.decorate(big)
        self.assertNotIn("sdjk_layout", big["data"])
        self.run_op("reset")
        self.store.decorate(view)
        self.assertNotIn("sdjk_layout", view["data"])

    async def test_preview_font_does_not_enable_chat_rendering(self):
        renderer = self.host.renderer
        with patch.object(renderer, "tc_fonts", return_value=None):
            fonts, limited = pack_painter._fonts(renderer, "tc")
            self.assertTrue(limited)
            self.assertEqual(fonts.path.name, samples.PREVIEW_TC)
            self.assertIsNone(renderer.tc_fonts())
            self.assertIsNot(fonts, renderer.fonts)
            self.assertIs(pack_painter._fonts(renderer, "zh")[0], renderer.fonts)
            sheet = samples.sample("fissures", "tc", "long")
            pack = archive.compile_document(starter("fissures"))
            with paint.render(pack, fonts, sheet) as image:
                self.assertGreater(image.width, 0)
            self.assertNotIn(b".otf", pack.raw)

    async def test_synthetic_preview_and_download(self):
        doc = image_doc()
        p = self.run_op("preview", document=doc, sample="fissures", locale="zh", case="90", page=2)
        self.assertEqual((p["page"], p["pages"]), (2, 3))
        self.assertTrue(p["image"].startswith("data:image/png;base64,"))
        self.assertFalse(self.store.path.exists())
        self.assertTrue(
            self.run_op(
                "preview", document=doc, sample="fissures", locale="en", case="empty", page=1
            )["native"]
        )
        with self.assertRaises(schema.Invalid):
            self.run_op("preview", document=doc, sample="fissures", locale="zh", case="90", page=4)
        data = self.run_op("export", document=doc)
        raw = self.library.downloads.take(data["ticket"])[-1]
        self.assertEqual(archive.unpack(raw).digest, data["info"]["digest"])
        self.assertNotIn(b"not-part-of-the-image", raw)
        self.assertIsNone(self.library.downloads.take(data["ticket"]))
        self.assertFalse(self.store.path.exists())

    async def test_review_measures_without_rasterizing(self):
        pack = archive.compile_document(image_doc())
        renderer = self.host.renderer
        with patch.object(
            paint.Image, "new", side_effect=AssertionError("review allocated a canvas")
        ):
            rows = pack_painter.check_pack(renderer, pack)
        self.assertEqual([item["locale"] for item in rows], list(catalog.LANGS))
        for item in rows:
            fonts, limited = pack_painter._fonts(renderer, item["locale"])
            sheet = samples.sample("fissures", item["locale"])
            img, wraps = pack_painter._image(pack, sheet, fonts)
            with img:
                self.assertEqual(
                    (img.height, wraps, limited), (item["height"], item["wraps"], item["limited"])
                )
        with patch.object(paint, "MAX_HEIGHT", 20):
            with self.assertRaisesRegex(schema.Invalid, "height"):
                pack_painter.check_pack(renderer, pack)
        with patch.object(pack_painter, "time", SimpleNamespace(monotonic=lambda: -12)):
            with self.assertRaisesRegex(schema.Invalid, "budget"):
                pack_painter.check_pack(renderer, pack)

    async def test_custom_grid_and_layout_limits(self):
        p = archive.compile_document(custom())
        fonts = self.host.renderer.fonts
        for lang in catalog.LANGS:
            s = samples.sample("fissures", lang, "long")
            with paint.render(p, fonts, s) as im:
                self.assertEqual(im.width, paint.WIDTH)
                self.assertLessEqual(im.height, paint.MAX_HEIGHT)
            with self.assertRaisesRegex(schema.Invalid, "budget"):
                paint.render(p, fonts, s, until=0.001)
        with self.assertRaisesRegex(schema.Invalid, "missing_font"):
            pack_painter._image(p, s, None)
        with self.assertRaisesRegex(schema.Invalid, "narrow"):
            paint.Painter(p, fonts, s).text("test", 8)


if __name__ == "__main__":
    unittest.main()
