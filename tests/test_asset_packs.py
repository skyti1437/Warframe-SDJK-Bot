"""资产包离线回归，可直接执行。所有清单、归档及运行数据在临时目录生成。"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import socket
import stat
import sys
import tempfile
import threading
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpcore
import httpx
from httpcore._trace import Trace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import asset_packs as A  # noqa: E402

PACK = "wiki-intro"
BASE = "aliases.json"
BASE_BYTES = b'{"bundled":true}'
MIRROR = "https://mirror.test/assets"
CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/payload?sig=secret"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(entries):
    buffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, data in entries:
                z.writestr(name, data)
    return buffer.getvalue()


def pack(version, *, members=None, contents=None, kind="wiki", **overrides):
    if members is None:
        members = {
            "tables/first.json": json.dumps({"first": version}).encode(),
            "tables/second.json": json.dumps({"second": version}).encode(),
        }
    data = archive(members.items() if contents is None else contents)
    row = {
        "pack_id": PACK,
        "kind": kind,
        "version": version,
        "min_plugin_version": "1.0.0",
        "schema": 1,
        "base_fingerprints": {} if kind == "font" else {BASE: sha(BASE_BYTES)},
        "download_urls": [f"{A.OFFICIAL_BASE}/v{version}/wiki.zip"],
        "archive_sha256": sha(data),
        "archive_max_bytes": len(data),
        "extracted_max_bytes": max(1, sum(map(len, members.values()))),
        "files": [{"path": name, "sha256": sha(value)} for name, value in members.items()],
        **overrides,
    }
    return row, data, members


def french_locale(version="1.0.0", *, font=None, alias="traduire", broken=None, admin_words=()):
    from core.parser import COMMAND_ALIASES
    from core.ui_messages import _FIELDS, _MESSAGES

    metadata = {
        "protocol": 3,
        "id": "fr",
        "config_value": "francais",
        "native_name": "Français",
        "html_lang": "fr-FR",
        "aliases": ["français"],
        "suffixes": ["fra"],
        "upstream_lang": {"wm": "fr", "community": "en"},
        "formatting": {
            "layout": "standard",
            "currency": "grouped",
            "countdown": "compact",
            "line_break": "character",
        },
    }
    if font:
        metadata["font"] = {"pack_id": font, "fallback": "text"}
    panel = {
        "heading": "Choisir la langue",
        "sync_hint": "La langue des cartes est réglable séparément.",
        "save_error": "Impossible d’enregistrer la langue.",
        "assets.download_hint": "Langue à installer · {size}",
        "document.title": "Panneau SDJK",
    }
    ui = {
        key: en
        for key, (_, en) in _MESSAGES.items()
        if key not in {"help.tc_note", "font.tc_missing", "font.tc_invalid", "font.tc_coverage"}
    }
    ui.update(
        {
            "term.missing": "Nom indisponible",
            "help.title": "{brand} Liste des commandes",
            "help.group.general": "Général",
            "preview.arbitration": "Arbitrage",
            "preview.time": "Durée : {time}",
            "reward.credits": "{amount} crédits",
            "admin.word.language": "langue",
            "admin.word.reset": "réinitialiser",
            "font.pack_missing": "Police indisponible. Affichage du texte en français.",
        }
    )
    ui.update(("admin.word." + word, value) for word, value in admin_words)
    assert all(key in _FIELDS for key in ui)
    aliases = {"help": "aide", "translate": alias}
    routes = {
        key: {
            "group": "general",
            "label": aliases.get(key, "locale" + key),
            "summary": "Commandes locales",
            "aliases": [word],
            "examples": [word],
            "presets": [],
            "filters": [],
        }
        for key in COMMAND_ALIASES
        for word in (aliases.get(key, "locale" + key),)
    }
    terms = {
        "bindings": {
            "MT_SURVIVAL": {"name": "/Test/Survival"},
            "asset:/lotus/types/s5/item": {"name": "/Test/Item"},
            "asset:/lotus/types/s5/fallback": {"name": "/Test/English"},
        },
        "values": {
            "/Test/Survival": ["Survie", "fr_fixture", "Survival", "en_fixture"],
            "/Test/Item": ["Fusil dessai", "fr_fixture", "Test Rifle", "en_fixture"],
            "/Test/English": ["", "fr_fixture", "English fallback", "en_fixture"],
        },
        "sources": {"fr_fixture": "Fixture française", "en_fixture": "Fixture English"},
        "base_names": {},
        "item_aliases": {"fusil local": "Test Rifle"},
    }
    documents = {
        "locale": metadata,
        "panel": panel,
        "ui": ui,
        "commands": {"schema": 1, "routes": routes},
        "terms": terms,
    }
    if broken == "ui":
        ui["help.title"] = "Liste des commandes"
    elif broken == "panel":
        panel["assets.download_hint"] = "Langue à installer · {wrong}"
    elif broken == "reserved":
        routes["translate"]["aliases"] = ["provider"]
    members = {name + ".json": json.dumps(doc).encode() for name, doc in documents.items()}
    display = {
        key: metadata[key]
        for key in ("id", "config_value", "native_name", "html_lang", "aliases", "suffixes")
    }
    return pack(
        version,
        members=members,
        kind="locale",
        pack_id="locale-fr",
        download_urls=[f"{A.OFFICIAL_BASE}/fr-{version}/locale-fr-{version}.zip"],
        panel_locale={
            **display,
            "font_pack_id": font,
            "download_hint": "Langue à installer · {size}",
        },
        locale_protocol=3,
    )


async def chunks(data):
    for offset in range(0, len(data), 47):
        yield data[offset : offset + 47]


class Stream(httpx.AsyncByteStream):
    def __init__(self, data, *, body=chunks):
        self.data = data
        self.body = body

    async def __aiter__(self):
        async for chunk in self.body(self.data):
            yield chunk


def reply(data, *, body=chunks, headers=None):
    return httpx.Response(200, headers=headers, stream=Stream(data, body=body))


class Fixture:
    def __init__(self, root):
        self.root = root
        self.package = root / "source"
        self.package.mkdir()
        self.runtime = root / "run"
        self.runtime.mkdir()
        (self.package / BASE).write_bytes(BASE_BYTES)
        self.folder = self.runtime / "assets" / PACK
        self.settings = {}
        self.calls = []
        self.transports = []
        self.time = 100.0
        self.responses = {}
        self.publish()
        self.manager = self.make_manager()

    def publish(self, *rows):
        (self.package / A.MANIFEST).write_text(
            json.dumps({"schema": 1, "packs": rows}), encoding="utf-8"
        )

    def transport(self, private):
        self.transports.append(private)

        async def request(req):
            self.calls.append(str(req.url))
            assert req.headers["Accept-Encoding"] == "identity"
            response = self.responses[str(req.url)]
            if callable(response):
                return await response(req, private)
            if isinstance(response, Exception):
                raise response
            if isinstance(response, bytes):
                return reply(response)
            return response

        return httpx.MockTransport(request)

    def make_manager(self, **options):
        kwargs = {
            "transport": self.transport,
            "plugin_version": "1.3.6",
            "clock": lambda: self.time,
            **options,
        }
        return A.AssetPackManager(
            self.runtime, package_data=self.package, settings=lambda: self.settings, **kwargs
        )

    async def put(self, data, **kwargs):
        return await self.manager.import_local_archive(PACK, chunks(data), **kwargs)

    def add(self, *packs):
        self.publish(*(row for row, _, _ in packs))
        self.responses.update({row["download_urls"][0]: data for row, data, _ in packs})


class AssetPackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="sdjk-asset-test-")
        self.addCleanup(self.temp.cleanup)
        self.f = Fixture(Path(self.temp.name))
        self.addAsyncCleanup(self.f.manager.close)
        self.one = pack("1.0.0")
        self.two = pack("2.0.0")
        self.three = pack("3.0.0")

    async def test_protocol3_validates_before_publishing_and_retries_after_cooldown(self):
        from core.i18n import LocaleProvider

        f = self.f
        valid = french_locale()
        mutations = [
            french_locale(f"0.1.{i}", broken=broken)
            for i, broken in enumerate(("ui", "panel", "reserved"))
        ]
        f.add(valid, *mutations)
        provider = LocaleProvider(f.manager)
        original = await provider.request()
        self.assertEqual(original.pending_suffixes["fra"], "fr")
        for row, raw, _ in mutations:
            with self.subTest(version=row["version"]):
                for validate_only in (True, False):
                    with self.assertRaisesRegex(A.AssetPackError, "invalid_locale"):
                        await f.manager.import_local_archive(
                            "locale-fr",
                            chunks(raw),
                            version=row["version"],
                            validate_only=validate_only,
                        )
                self.assertIs(await provider.request(), original)
                self.assertEqual(list((f.runtime / "assets/locale-fr").iterdir()), [])

        url = valid[0]["download_urls"][0]
        f.responses[url] = httpx.Response(503)
        failed = await f.manager.install_pack("locale-fr")
        self.assertEqual((failed["state"], failed["error"]), ("failed", "http_error"))
        calls = list(f.calls)
        retry = await f.manager.install_pack("locale-fr", retry=True)
        self.assertEqual((retry["state"], retry["retry_after"]), ("cooldown", 60))
        self.assertEqual(f.calls, calls)
        f.time += 60
        f.responses[url] = valid[1]
        self.assertEqual(
            (await f.manager.install_pack("locale-fr", retry=True))["state"], "installed"
        )
        self.assertEqual((await provider.request()).views["fr"].protocol, 3)
        folder = f.runtime / "assets/locale-fr"
        unmanaged = folder / "keep.txt"
        unmanaged.write_text("local", encoding="utf-8")
        with self.assertRaisesRegex(A.AssetPackError, "unmanaged_entries"):
            await f.manager.uninstall_pack("locale-fr")
        self.assertEqual(unmanaged.read_text(encoding="utf-8"), "local")
        self.assertIn("fr", (await provider.request()).views)
        unmanaged.unlink()
        await f.manager.uninstall_pack("locale-fr")
        self.assertFalse(folder.exists())
        self.assertNotIn("fr", (await provider.request()).views)

    async def test_protocol3_rejects_builtin_admin_words(self):
        from core.i18n import ADMIN_ALIAS_OPERATION_WORDS, ADMIN_COMMAND_WORDS, ADMIN_RESET_WORDS

        words = {
            *ADMIN_COMMAND_WORDS,
            *ADMIN_ALIAS_OPERATION_WORDS,
            *ADMIN_RESET_WORDS,
            "on",
            "off",
            "reload",
            "ＯＮ",
        }
        packs = [
            french_locale(f"0.2.{i}", admin_words=(("platform", word),))
            for i, word in enumerate(sorted(words))
        ]
        same_operation = french_locale("0.3.0", admin_words=(("enable", "on"),))
        f = self.f
        f.add(*packs, same_operation)
        for row, raw, _ in (*packs, same_operation):
            with self.subTest(admin_word=row["version"]):
                for validate_only in (True, False):
                    with self.assertRaisesRegex(A.AssetPackError, "^locale_conflict$"):
                        await f.manager.import_local_archive(
                            "locale-fr",
                            chunks(raw),
                            version=row["version"],
                            validate_only=validate_only,
                        )
        self.assertEqual(list((f.runtime / "assets/locale-fr").iterdir()), [])

    def saved_pointer(self):
        return (self.f.folder / "active.json").read_bytes()

    def snapshot(self, version, members):
        with self.f.manager.open_pack_snapshot(PACK) as snap:
            self.assertEqual(snap.version, version)
            self.assertEqual({name: snap.read_bytes(name) for name in snap.members}, members)

    async def test_archive_io_runs_off_event_loop(self):
        f = self.f
        f.add(self.one, self.two, self.three)
        loop_thread = threading.get_ident()
        on_loop = set()
        observed = set()

        def track(function, operation):
            def call(*args, **kwargs):
                observed.add(operation)
                if threading.get_ident() == loop_thread:
                    on_loop.add(operation)
                return function(*args, **kwargs)

            return call

        create = A._create_file

        def open_file(folder, name, *args, **kwargs):
            file = create(folder, name, *args, **kwargs)
            if name == "archive.part":
                file.write = track(file.write, "write")
            return file

        with (
            patch.object(A, "_create_file", side_effect=open_file),
            patch.object(A, "_hash", side_effect=track(A._hash, "hash")),
            patch.object(A.os, "fsync", side_effect=track(A.os.fsync, "fsync")),
        ):
            for row, data, _ in (self.one, self.two, self.three):
                result = await f.put(data, version=row["version"])
                self.assertEqual(result["active_version"], row["version"])
            self.assertEqual((await f.manager.rollback_pack(PACK))["active_version"], "2.0.0")
            self.assertEqual(await f.manager.uninstall_pack(PACK), {"active_version": None})
        self.assertEqual(observed, {"write", "hash", "fsync"})
        self.assertEqual(on_loop, set())

    async def test_close_waits_for_manual_file_verification(self):
        f = self.f
        f.add(self.one, self.two)
        await f.put(self.one[1], version="1.0.0")
        await f.put(self.two[1])
        before = self.saved_pointer()
        for action in ("rollback_pack", "uninstall_pack"):
            manager = f.make_manager()
            entered, release = asyncio.Event(), threading.Event()
            loop = asyncio.get_running_loop()
            installed = manager._installed

            def verify(*args, **kwargs):
                loop.call_soon_threadsafe(entered.set)
                assert release.wait(3)
                return installed(*args, **kwargs)

            with (
                self.subTest(action=action),
                patch.object(manager, "_installed", side_effect=verify),
            ):
                operation = asyncio.create_task(getattr(manager, action)(PACK))
                try:
                    await asyncio.wait_for(entered.wait(), 2)
                    manager.begin_close()
                    closing = asyncio.create_task(manager.close())
                    await asyncio.sleep(0)
                    self.assertFalse(closing.done())
                finally:
                    release.set()
                    (result,) = await asyncio.gather(operation, return_exceptions=True)
                    await manager.close()
                await closing
                self.assertIsInstance(result, A.AssetPackError)
                self.assertEqual(result.code, "closed")
                self.assertEqual(self.saved_pointer(), before)

    async def test_network_and_local_use_same_validator_and_receipt(self):
        f = self.f
        row, data, members = self.one
        f.add(self.one)
        pointer = f.folder / "active.json"
        original = A._extract

        def observe(*args):
            self.assertFalse(pointer.exists())
            return original(*args)

        with patch.object(A, "_extract", side_effect=observe) as validator:
            checked = await f.put(data, validate_only=True)
            self.assertFalse(pointer.exists())
            self.assertEqual(list(f.folder.iterdir()), [])
            self.assertEqual(checked["archive_sha256"], sha(data))
            self.assertEqual(checked["members"], len(members))
            result = await f.manager.install_pack(PACK)
            self.assertEqual(validator.call_count, 2)
        self.assertEqual(result["source"], "official")
        receipt = json.loads((f.folder / "1.0.0" / A.RECEIPT).read_bytes())
        self.assertEqual(receipt["archive_sha256"], sha(data))
        self.assertEqual(receipt["archive_bytes"], len(data))
        self.assertEqual(receipt["extracted_bytes"], sum(map(len, members.values())))
        self.assertEqual(
            {name: sha((f.folder / row["version"] / name).read_bytes()) for name in members},
            {entry["path"]: entry["sha256"] for entry in row["files"]},
        )
        self.snapshot("1.0.0", members)
        self.assertEqual((await f.manager.install_pack(PACK))["state"], "installed")
        self.assertEqual(len(f.calls), 1)
        with self.assertRaisesRegex(A.AssetPackError, "archive_sha_mismatch"):
            await f.put(b"bad")
        self.assertEqual(f.manager.status()["packs"][0]["installed_versions"], ["1.0.0"])

    async def test_install_failures_preserve_pointer_and_snapshot(self):
        f = self.f
        f.add(self.one, self.two)
        await f.put(self.one[1], version="1.0.0")
        pointer = self.saved_pointer()
        url = self.two[0]["download_urls"][0]

        async def interrupted(req, private):
            async def broken(data):
                yield data[:80]
                raise httpx.ReadError("secret URL", request=req)

            return reply(self.two[1], body=broken)

        f.responses[url] = interrupted
        self.assertEqual((await f.manager.install_pack(PACK))["error"], "network_error")
        self.assertEqual(self.saved_pointer(), pointer)
        self.snapshot("1.0.0", self.one[2])
        self.assertEqual({p.name for p in f.folder.iterdir()}, {"active.json", "1.0.0"})
        with (
            patch.object(A, "_extract", side_effect=OSError("interrupted extraction")),
            self.assertRaisesRegex(A.AssetPackError, "storage_error"),
        ):
            await f.put(self.two[1])
        self.assertEqual(self.saved_pointer(), pointer)
        self.snapshot("1.0.0", self.one[2])
        self.assertFalse((f.folder / "2.0.0").exists())
        original = A.os.replace

        def fail_pointer(src, dst, **kwargs):
            if dst == "active.json":
                raise OSError("pointer replace interrupted")
            return original(src, dst, **kwargs)

        with (
            patch.object(A.os, "replace", side_effect=fail_pointer),
            self.assertRaisesRegex(A.AssetPackError, "storage_error"),
        ):
            await f.put(self.two[1])
        self.assertEqual(self.saved_pointer(), pointer)
        self.snapshot("1.0.0", self.one[2])
        self.assertFalse(any(p.name.startswith(".") for p in f.folder.iterdir()))
        self.assertEqual((await f.put(self.two[1]))["active_version"], "2.0.0")

    async def test_compatibility_is_rechecked_on_commit_snapshot_and_rollback(self):
        f = self.f
        f.add(self.one, self.two)
        (f.runtime / BASE).write_text('{"outdated":true}', encoding="utf-8")
        self.assertEqual((await f.put(self.one[1], version="1.0.0"))["active_version"], "1.0.0")
        package_table = f.package / BASE
        package_table.unlink()
        (f.runtime / BASE).write_bytes(BASE_BYTES)
        with self.assertRaisesRegex(A.AssetPackError, "base_unavailable"):
            await f.put(self.two[1])
        package_table.write_bytes(b"{}")
        with self.assertRaisesRegex(A.AssetPackError, "base_mismatch"):
            await f.manager.install_pack(PACK)
        package_table.write_bytes(BASE_BYTES)
        low = f.make_manager(plugin_version="0.9.9")
        with self.assertRaisesRegex(A.AssetPackError, "plugin_incompatible"):
            await low.install_pack(PACK)
        self.assertEqual(f.calls, [])
        original = A._extract

        def upgrade(*args):
            size = original(*args)
            package_table.write_bytes(b'{"new":true}')
            return size

        with patch.object(A, "_extract", side_effect=upgrade):
            with self.assertRaisesRegex(A.AssetPackError, "base_mismatch"):
                await f.put(self.two[1])
        package_table.write_bytes(BASE_BYTES)
        await f.put(self.two[1])
        pointer = self.saved_pointer()
        package_table.write_bytes(b'{"new":true}')
        with (
            self.assertRaisesRegex(A.AssetPackError, "base_mismatch"),
            f.manager.open_pack_snapshot(PACK),
        ):
            pass
        with self.assertRaisesRegex(A.AssetPackError, "base_mismatch"):
            await f.manager.rollback_pack(PACK)
        self.assertFalse(f.manager.status()["packs"][0]["can_rollback"])
        self.assertEqual(self.saved_pointer(), pointer)

    async def test_manifest_rejects_untrusted_and_wrong_schema(self):
        f = self.f
        row, data, _ = self.one
        for change in (
            {"schema": 2},
            {"schema": True},
            {"version": "01.0.0"},
            {"kind": []},
            {"archive_max_bytes": True},
            {"extracted_max_bytes": A.MAX_EXTRACTED + 1},
            {"base_fingerprints": {}},
            {"base_fingerprints": {"rotations.json": sha(BASE_BYTES)}},
            {"download_urls": [MIRROR + "/v1.0.0/wiki.zip"]},
            {"download_urls": [row["download_urls"][0], MIRROR + "/v2.0.0/wiki.zip"]},
        ):
            with self.subTest(change=change):
                f.publish({**row, **change})
                with self.assertRaisesRegex(A.AssetPackError, "invalid_manifest"):
                    await f.put(data)
        f.publish(row, row)
        self.assertEqual(f.manager.status()["manifest_status"], "invalid_manifest")
        f.publish(row, {**row, "version": "2.0.0", "kind": "locale"})
        self.assertEqual(f.manager.status()["manifest_status"], "invalid_manifest")
        (f.package / A.MANIFEST).write_text('{"schema":1,"schema":1,"packs":[]}', encoding="utf-8")
        self.assertEqual(f.manager.status()["manifest_status"], "invalid_manifest")
        f.publish()
        (f.runtime / A.MANIFEST).write_text(
            json.dumps({"schema": 1, "packs": [row]}), encoding="utf-8"
        )
        with self.assertRaisesRegex(A.AssetPackError, "unknown_pack"):
            await f.put(data)
        self.assertEqual(f.manager.status()["packs"], [])
        self.assertFalse(f.folder.exists())

    async def test_archive_members_and_content(self):
        f = self.f
        row, data, members = self.one
        entries = list(members.items())
        first, payload = entries[0]
        link = zipfile.ZipInfo(first)
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        device = zipfile.ZipInfo(first)
        device.external_attr = (stat.S_IFCHR | 0o644) << 16
        executable = zipfile.ZipInfo(first)
        executable.external_attr = (stat.S_IFREG | 0o755) << 16
        encrypted = bytearray(data)
        # 中央目录位 0 标记加密，确保在解压前拒绝。
        signature = encrypted.index(b"PK\x01\x02")
        encrypted[signature + 8] |= 1
        listed = [
            ("重复", entries + entries[:1], "member_collision"),
            ("大小写", entries + [(first.upper(), payload)], "member_collision"),
            ("Unicode", entries + [("é.txt", b"a"), ("e\u0301.txt", b"b")], "member_collision"),
            ("路径分支碰撞", entries + [("Tables/third.json", b"{}")], "member_collision"),
            ("缺失", entries[1:], "unexpected_member"),
            ("多出", entries + [("other.json", b"{}")], "unexpected_member"),
            ("未知目录", entries + [("other/", b"")], "unexpected_member"),
            ("符号链接", [(link, payload), *entries[1:]], "unsafe_member"),
            ("设备", [(device, payload), *entries[1:]], "unsafe_member"),
            ("可执行", [(executable, payload), *entries[1:]], "unsafe_member"),
            *[
                (name, entries + [(name, b"{}")], "unsafe_member")
                for name in (
                    "/root.json",
                    "../up.json",
                    "a/../up.json",
                    "a/./here.json",
                    "D:/path.json",
                    "a\\back.json",
                    "code.py",
                    "library.so",
                )
            ],
        ]
        for label, items, error in listed:
            with self.subTest(label=label):
                f.add(pack("1.0.0", contents=items, extracted_max_bytes=1024))
                with self.assertRaisesRegex(A.AssetPackError, error):
                    await f.put(f.responses[row["download_urls"][0]])
                self.assertEqual(list(f.folder.iterdir()), [])
        font_members = {"font.otf": b"#!/bin/sh"}
        for label, broken, error in (
            (
                "归档 SHA",
                ({**row, "archive_sha256": "0" * 64}, data, members),
                "archive_sha_mismatch",
            ),
            (
                "成员 SHA",
                pack("1.0.0", contents=[(first, b"{}"), *entries[1:]]),
                "member_sha_mismatch",
            ),
            ("展开超限", ({**row, "extracted_max_bytes": 1}, data, members), "extracted_too_large"),
            (
                "加密",
                ({**row, "archive_sha256": sha(encrypted)}, bytes(encrypted), members),
                "unsafe_member",
            ),
            (
                "伪装字体",
                pack("1.0.0", kind="font", members=font_members),
                "invalid_member_content",
            ),
            ("伪装 JSON", pack("1.0.0", members={"fake.json": b"\xff"}), "invalid_member_content"),
            (
                "JSON 语法",
                pack("1.0.0", members={"fake.json": b"{broken"}),
                "invalid_member_content",
            ),
        ):
            with self.subTest(label=label):
                f.add(broken)
                with self.assertRaisesRegex(A.AssetPackError, error):
                    await f.put(broken[1])
                self.assertEqual(list(f.folder.iterdir()), [])
        f.add(pack("1.0.0", contents=[("tables/", b""), *entries]))
        self.assertEqual((await f.manager.install_pack(PACK))["state"], "installed")

    async def test_network_sizes_and_error_parity(self):
        f = self.f
        row, data, members = self.one
        url = row["download_urls"][0]
        f.add(self.one)
        f.responses[url] = reply(data, headers={"Content-Length": str(len(data) + 1)})
        self.assertEqual((await f.manager.install_pack(PACK))["error"], "archive_too_large")
        f.time += 61
        f.responses[url] = data + b"!"
        self.assertEqual((await f.manager.install_pack(PACK))["error"], "archive_too_large")
        f.time += 121
        broken = pack("1.0.0", members=members, contents=[("bad.py", b"import os")])
        f.add(broken)
        self.assertEqual((await f.manager.install_pack(PACK))["error"], "unsafe_member")
        with self.assertRaisesRegex(A.AssetPackError, "unsafe_member"):
            await f.put(broken[1])
        self.assertEqual(list(f.folder.iterdir()), [])

    async def test_job_deduplication_waiter_cancel_and_version_cooldown(self):
        f = self.f
        f.add(self.one, self.two)
        reached, release = asyncio.Event(), asyncio.Event()
        url = self.two[0]["download_urls"][0]

        async def block(req, private):
            reached.set()
            await release.wait()
            raise httpx.ConnectError("secret", request=req)

        f.responses[url] = block
        waiter = asyncio.create_task(f.manager.install_pack(PACK))
        await reached.wait()
        first = await f.manager.install_pack(PACK, wait=False)
        second = asyncio.create_task(f.manager.install_pack(PACK, retry=True))
        await asyncio.sleep(0)
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        release.set()
        failed = await second
        self.assertEqual(failed["job_id"], first["job_id"])
        self.assertEqual(f.calls, [url])
        cooldown = await f.manager.install_pack(PACK, retry=True)
        self.assertEqual((cooldown["state"], cooldown["retry_after"]), ("cooldown", 60))
        self.assertEqual(
            (await f.manager.install_pack(PACK, version="1.0.0"))["state"], "installed"
        )
        f.time += 60
        self.assertEqual((await f.manager.install_pack(PACK, retry=True))["state"], "failed")
        self.assertEqual(f.manager.status()["packs"][0]["retry_after"], 120)
        self.assertEqual((await f.put(self.two[1]))["active_version"], "2.0.0")
        self.assertEqual(f.manager.status()["packs"][0]["retry_after"], 0)

    async def test_close_cancels_stream_and_blocks_late_worker_activation(self):
        f = self.f
        f.add(self.one, self.two)
        await f.put(self.one[1], version="1.0.0")
        old = self.saved_pointer()
        reached, stopped = asyncio.Event(), asyncio.Event()

        async def blocking(data):
            reached.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
            yield data

        f.responses[self.two[0]["download_urls"][0]] = reply(self.two[1], body=blocking)
        network = asyncio.create_task(f.manager.install_pack(PACK))
        await reached.wait()
        f.manager.begin_close()
        await f.manager.close()
        self.assertTrue(stopped.is_set())
        self.assertEqual((await network)["error"], "closed")
        self.assertEqual(self.saved_pointer(), old)
        self.assertFalse((f.folder / "2.0.0").exists())

        manager = f.make_manager()
        ready, let_exit = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()
        original = A._extract
        staging = []

        def extracting(*args):
            staging.append(next(f.folder.glob(".install-*/payload")))
            loop.call_soon_threadsafe(ready.set)
            let_exit.wait(5)
            self.assertTrue(os.path.samestat(os.fstat(args[1]), staging[0].stat()))
            return original(*args)

        with patch.object(A, "_extract", side_effect=extracting):
            uploading = asyncio.create_task(manager.import_local_archive(PACK, chunks(self.two[1])))
            try:
                await asyncio.wait_for(ready.wait(), 5)
                manager.begin_close()
                close = asyncio.create_task(manager.close())
                await asyncio.sleep(0)
                self.assertFalse(close.done())
                self.assertTrue(staging[0].is_dir())
            finally:
                let_exit.set()
            with self.assertRaises(asyncio.CancelledError):
                await uploading
            await close
        self.assertFalse(staging[0].exists())
        self.assertFalse((f.folder / "2.0.0").exists())
        self.assertEqual(self.saved_pointer(), old)

    async def test_terminate_drains_panel_request_and_asset_install(self):
        from types import SimpleNamespace
        from test_message_output import plugin
        from core.api_client import WarframeAPIError, WarframeClient
        from core.webpanel import WebPanel

        f = self.f
        f.add(self.one)
        owner = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        owner.cfg = {}
        owner.push = SimpleNamespace(stop=AsyncMock())
        owner.asset_packs = f.manager
        owner.client = WarframeClient()
        self.addAsyncCleanup(owner.client.close)
        panel = owner._panel = WebPanel(owner, "test")
        panel._body = AsyncMock(return_value={"target": "market"})
        installing, probing, draining, release = (asyncio.Event() for _ in range(4))

        async def asset_stream(data):
            installing.set()
            await asyncio.Event().wait()
            yield data

        async def probe_response(request):
            probing.set()
            try:
                await asyncio.Event().wait()
            finally:
                draining.set()
                await release.wait()

        await owner.client.http.aclose()
        owner.client._http = httpx.AsyncClient(transport=httpx.MockTransport(probe_response))
        f.responses[self.one[0]["download_urls"][0]] = reply(self.one[1], body=asset_stream)
        install = asyncio.create_task(f.manager.install_pack(PACK))
        probe = asyncio.create_task(panel.conntest())
        try:
            await asyncio.wait_for(asyncio.gather(installing.wait(), probing.wait()), 2)
            shutdown = asyncio.create_task(owner.terminate())
            await asyncio.wait_for(draining.wait(), 2)
            self.assertFalse(shutdown.done())
            self.assertEqual((await install)["error"], "closed")
            self.assertFalse((f.folder / "active.json").exists())
            with self.assertRaises(WarframeAPIError):
                await owner.client.wm_items()
        finally:
            release.set()
            await owner.terminate()
            await asyncio.gather(install, probe, return_exceptions=True)
        await shutdown
        self.assertEqual(probe.result()["code"], "panel.closed")
        self.assertFalse(panel._data_test_cache)
        self.assertTrue(owner.client.http.is_closed)

    async def test_snapshot_generations_cleanup_rollback_and_user_files(self):
        f = self.f
        f.add(self.one, self.two, self.three)
        for name in (
            "fonts/custom.otf",
            "configuration.json",
            "groups.json",
            "subscriptions.json",
            "rotations.json",
        ):
            file = f.runtime / name
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(name.encode())
        unknown = f.folder / "unmanaged" / "keep"
        unknown.parent.mkdir(parents=True)
        unknown.write_bytes(b"owner data")
        before = {p: p.read_bytes() for p in f.runtime.rglob("*") if p.is_file()}
        await f.put(self.one[1], version="1.0.0")
        with f.manager.open_pack_snapshot(PACK) as a:
            first, second = a.members
            self.assertEqual(a.read_bytes(first), self.one[2][first])
            await f.put(self.two[1], version="2.0.0")
            await f.put(self.three[1])
            self.assertFalse((f.folder / "1.0.0").exists())
            self.snapshot("3.0.0", self.three[2])
            self.assertEqual(a.read_bytes(second), self.one[2][second])
            self.assertEqual(a.version, "1.0.0")
        self.assertEqual(await f.manager.rollback_pack(PACK), {"active_version": "2.0.0"})
        self.snapshot("2.0.0", self.two[2])
        f.manager.schedule_auto_downloads()
        self.assertEqual(f.calls, [])
        row = f.manager.status()["packs"][0]
        self.assertTrue(row["can_rollback"])
        self.assertIn("unmanaged", row["unknown_entries"])
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        (f.folder / "3.0.0" / first).write_bytes(self.two[2][first])
        with self.assertRaisesRegex(A.AssetPackError, "version_conflict"):
            await f.manager.rollback_pack(PACK)
        (f.folder / "2.0.0" / second).unlink()
        with (
            self.assertRaisesRegex(A.AssetPackError, "version_conflict"),
            f.manager.open_pack_snapshot(PACK),
        ):
            pass
        (f.folder / "active.json").write_text('{"current":"../outside","previous":null}')
        with (
            self.assertRaisesRegex(A.AssetPackError, "invalid_pointer"),
            f.manager.open_pack_snapshot(PACK),
        ):
            pass

    async def test_uploads_are_serialized_but_independently_validated(self):
        f = self.f
        f.add(self.one)
        reached, release = asyncio.Event(), asyncio.Event()

        async def blocked():
            reached.set()
            await release.wait()
            yield self.one[1]

        good = asyncio.create_task(f.manager.import_local_archive(PACK, blocked()))
        await reached.wait()
        bad = asyncio.create_task(f.put(b"wrong"))
        await asyncio.sleep(0)
        self.assertFalse(bad.done())
        with self.assertRaisesRegex(A.AssetPackError, "operation_conflict"):
            await f.manager.rollback_pack(PACK)
        release.set()
        self.assertEqual((await good)["source"], "local")
        with self.assertRaisesRegex(A.AssetPackError, "archive_sha_mismatch"):
            await bad

    async def test_empty_manifest_without_nofollow_and_write_capability(self):
        f = self.f
        with patch.object(os, "O_NOFOLLOW", create=True):
            del os.O_NOFOLLOW
            f.manager.schedule_auto_downloads()
            self.assertEqual(f.manager.status()["manifest_status"], "ok")
            self.assertEqual(f.manager.status()["packs"], [])
            manifest = f.package / A.MANIFEST
            moved = manifest.with_suffix(".keep")
            manifest.rename(moved)
            manifest.symlink_to(moved)
            self.assertEqual(f.manager.status()["manifest_status"], "unsafe_storage")
            manifest.unlink()
            moved.rename(manifest)
            f.add(self.one)
            with self.assertRaisesRegex(A.AssetPackError, "storage_unavailable"):
                await f.put(self.one[1])
        self.assertFalse(f.folder.exists())

    async def test_commit_rejects_replaced_pack_directory(self):
        f = self.f
        f.add(self.one)
        original = f.manager._check_target
        held = f.folder.with_name("held")

        def swap_after_extract(desc):
            original(desc)
            if held.exists() or not f.folder.exists():
                return
            f.folder.rename(held)
            f.folder.mkdir()
            for work in held.glob(".install-*"):
                work.rename(f.folder / work.name)

        with (
            patch.object(f.manager, "_check_target", side_effect=swap_after_extract),
            self.assertRaisesRegex(A.AssetPackError, "operation_conflict"),
        ):
            await f.put(self.one[1])
        self.assertFalse((f.folder / "active.json").exists())
        self.assertFalse((f.folder / "1.0.0").exists())

    async def test_cleanup_reports_file_present_before_validation(self):
        f = self.f
        f.add(self.one, self.two, self.three)
        await f.put(self.one[1], version="1.0.0")
        await f.put(self.two[1], version="2.0.0")
        old_version = f.folder / "1.0.0"
        user_file = old_version / "tables/keep.txt"
        user_file.write_bytes(b"user data\x00")
        before = {path: path.read_bytes() for path in old_version.rglob("*") if path.is_file()}

        self.assertEqual((await f.put(self.three[1]))["active_version"], "3.0.0")
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        row = f.manager.status()["packs"][0]
        self.assertEqual(row.get("cleanup_error"), "unmanaged_entries")
        self.assertIn("1.0.0", row["unknown_entries"])

    async def test_cleanup_preserves_file_created_after_validation(self):
        f = self.f
        f.add(self.one, self.two, self.three)
        await f.put(self.one[1], version="1.0.0")
        await f.put(self.two[1], version="2.0.0")
        user_file = f.folder / "1.0.0/tables/keep.txt"
        original = f.manager._installed

        def add_user_file(folder, desc, **kwargs):
            receipt = original(folder, desc, **kwargs)
            if desc.version == "1.0.0":
                user_file.write_bytes(b"user data")
            return receipt

        with patch.object(f.manager, "_installed", side_effect=add_user_file):
            await f.put(self.three[1])
        row = f.manager.status()["packs"][0]
        self.assertTrue(user_file.is_file(), "清理删除了校验后新增的用户文件")
        self.assertEqual(user_file.read_bytes(), b"user data")
        self.assertEqual(row["cleanup_error"], "unmanaged_entries")
        self.assertIn("1.0.0", row["unknown_entries"])

    async def test_cleanup_preserves_member_replaced_before_unlink(self):
        f = self.f
        f.add(self.one, self.two, self.three)
        await f.put(self.one[1], version="1.0.0")
        await f.put(self.two[1], version="2.0.0")
        member = f.folder / "1.0.0/tables/first.json"
        original = A._unlink
        replaced = False

        def replace_before_unlink(folder, name):
            nonlocal replaced
            if name == member.name and not replaced:
                replaced = True
                if member.exists():
                    member.rename(f.root / "original.json")
                member.write_bytes(b"user replacement\x00")
            original(folder, name)

        with patch.object(A, "_unlink", side_effect=replace_before_unlink):
            self.assertEqual((await f.put(self.three[1]))["active_version"], "3.0.0")
        self.assertTrue(replaced)
        self.assertTrue(member.is_file())
        self.assertEqual(member.read_bytes(), b"user replacement\x00")
        self.assertEqual(f.manager.status()["packs"][0].get("cleanup_error"), "unmanaged_entries")

    async def test_queued_automatic_install_respects_completed_rollback(self):
        f = self.f
        f.add(self.two)
        await f.put(self.two[1])
        f.add(self.two, self.three)
        ready, release = asyncio.Event(), asyncio.Event()
        original = f.manager._network_job

        async def queued(*args, **kwargs):
            ready.set()
            await release.wait()
            return await original(*args, **kwargs)

        with patch.object(f.manager, "_network_job", side_effect=queued):
            f.manager.schedule_auto_downloads()
            await asyncio.wait_for(ready.wait(), 5)
            pending = f.manager._tasks()
            try:
                await f.put(self.three[1])
                self.assertEqual(await f.manager.rollback_pack(PACK), {"active_version": "2.0.0"})
            finally:
                release.set()
                await asyncio.gather(*pending)
        self.snapshot("2.0.0", self.two[2])
        self.assertEqual(f.calls, [])

    async def test_manual_install_joining_queued_automatic_job_conflicts_with_rollback(self):
        f = self.f
        f.add(self.two)
        await f.put(self.two[1])
        f.add(self.two, self.three)
        ready, release = asyncio.Event(), asyncio.Event()
        original = f.manager._network_job

        async def queued(*args, **kwargs):
            ready.set()
            await release.wait()
            return await original(*args, **kwargs)

        with patch.object(f.manager, "_network_job", side_effect=queued):
            f.manager.schedule_auto_downloads()
            await asyncio.wait_for(ready.wait(), 5)
            (pending,) = f.manager._tasks()
            automatic_id = f.manager.status()["packs"][0]["job_id"]
            try:
                accepted = await f.manager.install_pack(PACK, wait=False)
                await f.put(self.three[1])
                try:
                    rollback = await f.manager.rollback_pack(PACK)
                except A.AssetPackError as exc:
                    rollback = {"error": exc.code}
            finally:
                release.set()
                result = await pending
        pointer = json.loads(self.saved_pointer())
        self.assertEqual(
            (
                accepted,
                rollback,
                (result["job_id"], result["state"], result["active_version"]),
                pointer,
            ),
            (
                {"job_id": automatic_id, "state": "running"},
                {"error": "operation_conflict"},
                (automatic_id, "installed", "3.0.0"),
                {"current": "3.0.0", "previous": "2.0.0"},
            ),
        )
        self.assertFalse(f.manager._tasks())
        self.assertEqual(f.calls, [])

    async def test_rollback_conflicts_with_other_pending_targets(self):
        f = self.f
        f.add(self.one, self.two, self.three)
        await f.put(self.one[1], version="1.0.0")
        await f.put(self.two[1], version="2.0.0")
        awaiting, release = asyncio.Event(), asyncio.Event()

        async def blocked(_request, _private):
            awaiting.set()
            await release.wait()
            return reply(self.three[1])

        f.responses[self.three[0]["download_urls"][0]] = blocked
        try:
            await f.manager.install_pack(PACK, wait=False, automatic=True)
            with self.assertRaisesRegex(A.AssetPackError, "operation_conflict"):
                await f.manager.rollback_pack(PACK)
            await asyncio.wait_for(awaiting.wait(), 5)
            with self.assertRaisesRegex(A.AssetPackError, "operation_conflict"):
                await f.manager.rollback_pack(PACK)
        finally:
            release.set()
            await asyncio.gather(*f.manager._tasks())
        self.assertEqual(await f.manager.rollback_pack(PACK), {"active_version": "2.0.0"})

    async def test_consumer_snapshot_caches_identity_and_rejects_stale_publication(self):
        import threading

        f = self.f
        f.add(self.one, self.two)
        await f.put(self.one[1], version="1.0.0")
        calls = []

        def decode(snapshot):
            calls.append(snapshot.version)
            return tuple(snapshot.read_bytes(key) for key in snapshot.members)

        first = f.manager.snapshot_value(PACK, decode)
        self.assertIs(f.manager.snapshot_value(PACK, decode), first)
        self.assertEqual(calls, ["1.0.0"])
        await f.put(self.two[1], version="2.0.0", validate_only=True)
        self.assertIs(f.manager.snapshot_value(PACK, decode), first)
        await f.put(self.two[1])

        entered, release = threading.Event(), threading.Event()

        def slow(snapshot):
            entered.set()
            self.assertTrue(release.wait(4))
            return decode(snapshot)

        pending = asyncio.create_task(asyncio.to_thread(f.manager.snapshot_value, PACK, slow))
        self.assertTrue(await asyncio.to_thread(entered.wait, 4))
        try:
            await f.manager.rollback_pack(PACK)
        finally:
            release.set()
        self.assertEqual(await pending, tuple(self.two[2].values()))
        self.assertEqual(f.manager.snapshot_value(PACK, decode), first)
        member = f.folder / "1.0.0" / next(iter(self.one[2]))
        original = member.read_bytes()
        member.unlink()
        self.assertIsNone(f.manager.snapshot_value(PACK, decode))
        member.write_bytes(b" " * len(original))
        self.assertIsNone(f.manager.snapshot_value(PACK, decode))
        member.write_bytes(original)
        self.assertEqual(f.manager.snapshot_value(PACK, decode), first)
        base = f.package / BASE
        base.write_bytes(b"mismatch")
        self.assertIsNone(f.manager.snapshot_value(PACK, decode))
        self.assertEqual(f.manager.snapshot_state(PACK), "base_mismatch")
        base.write_bytes(BASE_BYTES)
        self.assertEqual(f.manager.snapshot_value(PACK, decode), first)
        f.manager.begin_close()
        self.assertIsNone(f.manager.snapshot_value(PACK, decode))

    async def test_snapshot_rejects_same_length_tampering(self):
        f = self.f
        f.add(self.one)
        await f.put(self.one[1])
        name, original = next(iter(self.one[2].items()))
        changed = self.two[2][name]
        self.assertEqual(len(original), len(changed))
        (f.folder / "1.0.0" / name).write_bytes(changed)
        with self.assertRaisesRegex(A.AssetPackError, "version_conflict"):
            with f.manager.open_pack_snapshot(PACK):
                self.fail("快照交付了摘要不符的成员")

    async def test_cdn_signature_is_absent_from_logs_state_and_error(self):
        f = self.f
        f.add(self.one)
        canary = "sig=REVIEW_CANARY"
        signed = CDN.partition("?")[0] + "?" + canary
        origin = self.one[0]["download_urls"][0]
        f.responses[origin] = httpx.Response(302, headers={"Location": signed})
        f.responses[signed] = httpx.Response(403)
        with self.assertLogs(logging.getLogger("httpx"), level="INFO") as records:
            result = await f.manager.install_pack(PACK)
        self.assertEqual(f.calls, [origin, signed])
        self.assertEqual(result["error"], "http_error")
        self.assertNotIn(canary, repr(f.manager.status()))
        self.assertNotIn(canary, repr(result))
        self.assertNotIn(canary, "\n".join(records.output))

    async def test_socks_started_trace_does_not_expose_proxy_auth(self):
        user, secret = b"SOCKS_USER_CANARY", b"SOCKS_SECRET_CANARY"
        logger = logging.getLogger("httpcore.socks")

        async def request(req):
            wire = httpcore.Request("GET", str(req.url), extensions=req.extensions)
            kwargs = {"host": "github.com", "port": 443, "auth": (user, secret)}
            async with Trace("setup_socks5_connection", logger, wire, kwargs) as trace:
                self.assertEqual(kwargs["auth"], (user, secret))
                trace.return_value = (user, secret)
            return httpx.Response(200)

        async with httpx.AsyncClient(
            transport=A._asset_download_transport(httpx.MockTransport(request))
        ) as client:
            with self.assertLogs(logger, level="DEBUG") as records:
                await client.get("https://github.com", extensions={"asset_query": b""})
        log = "\n".join(records.output)
        self.assertIn("setup_socks5_connection.started", log)
        self.assertNotIn(user.decode(), log)
        self.assertNotIn(secret.decode(), log)

    async def test_cdn_redirect_headers_are_absent_from_httpcore_debug_log(self):
        from core import api_client

        f = self.f
        f.add(self.one)
        canary = "sig=REVIEW_CANARY"
        signed = (CDN.partition("?")[0] + "?" + canary).encode()
        requests = []
        responses = iter(
            (
                b"HTTP/1.1 302 Found\r\nLocation: " + signed + b"\r\nContent-Length: 0\r\n\r\n",
                b"HTTP/1.1 403 " + canary.encode() + b"\r\nContent-Length: 0\r\n\r\n",
            )
        )

        class Wire(httpcore.AsyncNetworkStream):
            async def write(self, buffer, timeout=None):
                requests.append(buffer)

            async def read(self, max_bytes, timeout=None):
                return next(responses, b"")

            async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
                return self

            async def aclose(self):
                pass

            def get_extra_info(self, info):
                return None

        class Backend(httpcore.AsyncNetworkBackend):
            async def connect_tcp(self, host, port, **kwargs):
                return Wire()

        manager = f.make_manager(
            transport=lambda _: api_client.font_url_transport(proxy="", network_backend=Backend())
        )
        with (
            patch.object(
                api_client, "resolve_public_url", new=AsyncMock(return_value=("", ("8.8.8.8",)))
            ),
            self.assertLogs("httpcore", level="DEBUG") as core_records,
            self.assertLogs("httpx", level="DEBUG") as client_records,
        ):
            result = await manager.install_pack(PACK)
        self.assertIn(canary.encode(), b"".join(requests))
        self.assertEqual(result["error"], "http_error")
        self.assertNotIn(canary, repr(manager.status()))
        self.assertNotIn(canary, repr(result))
        self.assertNotIn(canary, "\n".join(core_records.output + client_records.output))

    async def test_empty_and_disabled_auto_are_zero_dns_and_http(self):
        from asset_pack_cases import PRODUCTION_PACK_RELEASES

        f = self.f
        production = A.AssetPackManager(f.runtime, transport=f.transport)
        self.assertEqual(
            {row["pack_id"] for row in production.status()["packs"]},
            {"fonts-sc-enhanced", "wiki-intro", "locale-tc", "fonts-tc"},
        )
        for pack, (release, filename) in PRODUCTION_PACK_RELEASES.items():
            with self.subTest(pack=pack):
                self.assertEqual(
                    production._descriptor(pack).download_urls,
                    (f"{A.OFFICIAL_BASE}/{release}/{filename}",),
                )
        for pack, size, checksum in (
            (
                "fonts-sc-enhanced",
                33444683,
                "92cd9c96358961ed87d0e0603dff3e67c7b212ea72f4845baa72236ba18561dd",
            ),
            (
                "wiki-intro",
                5575250,
                "0d9ca987397f0e7c2850c6cfe43fc30a52978456e9fb6e872d8d498328edce1d",
            ),
            (
                "fonts-tc",
                33442019,
                "bb7a7dec36d09c7d7877db6b976a8278fcb5378bebbd609dbe817860167f5bdb",
            ),
        ):
            with self.subTest(pack=pack):
                descriptor = production._descriptor(pack)
                self.assertEqual(
                    (descriptor.archive_max_bytes, descriptor.archive_sha256), (size, checksum)
                )
        empty = f.make_manager(transport=f.transport)
        loop = asyncio.get_running_loop()
        with patch.object(loop, "getaddrinfo", new_callable=AsyncMock) as dns:
            empty.schedule_auto_downloads()
            self.assertEqual(empty.status()["packs"], [])
            self.assertFalse(f.folder.exists())
            f.add(self.one)
            f.settings["asset_auto_download"] = False
            f.manager.schedule_auto_downloads()
            self.assertEqual(
                await f.manager.install_pack(PACK, automatic=True), {"state": "disabled"}
            )
            self.assertFalse(f.folder.exists())
            dns.assert_not_awaited()
            self.assertEqual(f.transports, [])
            self.assertEqual(f.calls, [])
        self.assertEqual((await f.manager.install_pack(PACK))["source"], "official")
        self.assertEqual((await f.put(self.one[1], validate_only=True))["source"], "local")

    async def test_auto_disabled_after_enqueue(self):
        f = self.f
        f.add(self.one)
        f.settings["asset_auto_download"] = True
        f.manager.schedule_auto_downloads((PACK,))
        (task,) = f.manager._tasks()
        f.settings["asset_auto_download"] = False
        result = await task
        self.assertEqual((result["state"], f.transports, f.calls), ("disabled", [], []))
        self.assertFalse(f.folder.joinpath("active.json").exists())
        result = await f.manager.install_pack(PACK)
        self.assertEqual(result["active_version"], "1.0.0")
        self.assertEqual((len(f.transports), len(f.calls)), (1, 1))

    async def test_manual_install_promotes_queued_download_with_auto_disabled(self):
        f = self.f
        f.add(self.one)
        f.manager.schedule_auto_downloads((PACK,))
        (task,) = f.manager._tasks()
        f.settings["asset_auto_download"] = False
        accepted = await f.manager.install_pack(PACK, wait=False)
        result = await task
        self.assertEqual(result["job_id"], accepted["job_id"])
        self.assertEqual(result["active_version"], "1.0.0")
        self.assertEqual((len(f.transports), len(f.calls)), (1, 1))

    async def test_auto_disabled_before_mirror_skips_new_transport(self):
        f = self.f
        f.add(self.one)
        official = self.one[0]["download_urls"][0]
        f.settings["asset_mirror_base_url"] = MIRROR

        async def unavailable(_req, _private):
            f.settings["asset_auto_download"] = False
            return httpx.Response(404)

        f.responses[official] = unavailable
        f.manager.schedule_auto_downloads((PACK,))
        (task,) = f.manager._tasks()
        self.assertEqual((await task)["state"], "disabled")
        self.assertEqual((len(f.transports), f.calls), (1, [official]))
        self.assertFalse(f.manager._failures)

    async def test_auto_disabled_before_redirect_skips_cdn_get(self):
        f = self.f
        f.add(self.one, self.two)
        for promoted, (row, data, _) in ((False, self.one), (True, self.two)):
            with self.subTest(promoted=promoted):
                version = row["version"]
                official = row["download_urls"][0]
                reached, release = asyncio.Event(), asyncio.Event()

                async def redirect(_req, _private):
                    reached.set()
                    await release.wait()
                    return httpx.Response(302, headers={"Location": CDN})

                f.calls.clear()
                f.settings["asset_auto_download"] = True
                f.responses[official] = redirect
                f.responses[CDN] = data
                accepted = await f.manager.install_pack(
                    PACK, version=version, automatic=True, wait=False
                )
                (task,) = f.manager._tasks()
                try:
                    await asyncio.wait_for(reached.wait(), 5)
                    f.settings["asset_auto_download"] = False
                    if promoted:
                        manual = await f.manager.install_pack(PACK, version=version, wait=False)
                        self.assertEqual(manual, accepted)
                finally:
                    release.set()
                result = await task
                self.assertFalse(f.manager._failures)
                if promoted:
                    self.assertEqual(f.calls, [official, CDN])
                    self.assertEqual(result["active_version"], version)
                else:
                    self.assertEqual(f.calls, [official])
                    self.assertEqual(result["state"], "disabled")

    async def test_manual_cooldown_does_not_read_five_base_tables_on_loop(self):
        f = self.f
        manager = A.AssetPackManager(f.runtime, clock=lambda: f.time, transport=f.transport)
        self.addAsyncCleanup(manager.close)
        desc = manager._descriptor(PACK)
        manager._failures[desc.target] = (1, f.time + 60, "http_error")
        loop_thread = threading.get_ident()
        reads = {manager.package_data / name: 0 for name in desc.base_fingerprints}
        self.assertEqual(len(reads), 5)
        original = A._hash

        def count(stream):
            digest = original(stream)
            if threading.get_ident() == loop_thread:
                path = Path(stream.name)
                if path in reads:
                    reads[path] += stream.tell()
            return digest

        with patch.object(A, "_hash", count):
            state = await manager.install_pack(PACK, wait=False)
        self.assertEqual(state, {"state": "cooldown", "error": "http_error", "retry_after": 60})
        self.assertEqual(sum(reads.values()), 0, str(reads))
        self.assertFalse(manager._jobs)

    async def test_auto_cooldown_does_not_read_base_on_loop(self):
        f = self.f
        f.add(self.one)
        desc = f.manager._descriptor(PACK)
        f.manager._failures[desc.target] = (1, f.time + 60, "http_error")
        loop_thread = threading.get_ident()
        reads = []
        original = A._hash

        def count(stream):
            digest = original(stream)
            if threading.get_ident() == loop_thread:
                reads.append(stream.tell())
            return digest

        with patch.object(A, "_hash", count):
            f.manager.schedule_auto_downloads((PACK,))
            await asyncio.sleep(0)
        self.assertFalse(f.manager._jobs)
        self.assertEqual(sum(reads), 0)

        f.time += 61
        reads.clear()
        with patch.object(A, "_hash", count):
            f.manager.schedule_auto_downloads((PACK,))
            (task,) = f.manager._tasks()
            result = await task
        self.assertEqual(result["active_version"], "1.0.0")
        # 提交包成员仍会在循环线程校验。基表指纹不能回到循环线程。
        self.assertNotIn(len(BASE_BYTES), reads)

    async def test_redirects_fallback_and_private_opt_in(self):
        f = self.f
        row, data, _ = self.one
        origin = row["download_urls"][0]
        f.add(self.one)
        f.responses[origin] = httpx.Response(302, headers={"Location": CDN})
        f.responses[CDN] = data
        self.assertEqual((await f.manager.install_pack(PACK))["source"], "official")
        self.assertEqual(f.calls, [origin, CDN])
        self.assertEqual(f.transports, [False])
        self.assertNotIn("secret", repr(f.manager.status()))

        target = self.two[0]["download_urls"][0]
        f.add(self.one, self.two)
        for url in (
            "https://attacker.test/file.zip",
            "http://release-assets.githubusercontent.com/payload",
            "https://admin:pass@release-assets.githubusercontent.com/payload",
            "https://release-assets.githubusercontent.com:444/payload",
            "https://release-assets.githubusercontent.com/file/../payload",
        ):
            with self.subTest(url=url):
                f.responses[target] = httpx.Response(302, headers={"Location": url})
                fresh = f.make_manager()
                count = len(f.calls)
                self.assertEqual((await fresh.install_pack(PACK))["state"], "failed")
                self.assertEqual(f.calls[count:], [target])

        async def looped(req, private):
            return httpx.Response(302, headers={"Location": CDN})

        f.responses[target] = looped
        f.responses[CDN] = looped
        fresh = f.make_manager()
        count = len(f.calls)
        self.assertEqual((await fresh.install_pack(PACK))["error"], "redirect_denied")
        self.assertEqual(f.calls[count:], [target, CDN, CDN, CDN])

        f.responses[target] = httpx.ConnectError("unreachable")
        f.settings["asset_mirror_base_url"] = MIRROR
        mirrored = MIRROR + "/v2.0.0/wiki.zip"
        dest = MIRROR + "/cache/wiki.zip"

        async def mirror(req, private):
            if not private:
                raise httpx.ConnectError("private IP denied")
            return httpx.Response(301, headers={"Location": dest})

        f.responses[mirrored] = mirror
        f.responses[dest] = self.two[1]
        fresh = f.make_manager()
        self.assertEqual((await fresh.install_pack(PACK))["error"], "network_error")
        self.assertEqual(f.transports[-2:], [False, False])
        f.settings["allow_private_urls"] = True
        fresh = f.make_manager()
        self.assertEqual((await fresh.install_pack(PACK))["source"], "mirror")
        self.assertEqual(f.transports[-2:], [False, True])
        self.assertEqual(f.calls[-3:], [target, mirrored, dest])

        f.add(self.one, self.two, self.three)
        target = self.three[0]["download_urls"][0]
        mirrored = MIRROR + "/v3.0.0/wiki.zip"
        f.responses[target] = httpx.ConnectError("unreachable")
        for loc in (
            "https://other.test/assets/cache.zip",
            "/elsewhere/cache.zip",
            "/assets/cache.zip?sig=secret",
        ):
            with self.subTest(loc=loc):
                f.responses[mirrored] = httpx.Response(302, headers={"Location": loc})
                fresh = f.make_manager()
                self.assertEqual((await fresh.install_pack(PACK))["state"], "failed")
                self.assertEqual(f.calls[-2:], [target, mirrored])
        f.responses[target] = reply(b"bad hash")
        fresh = f.make_manager()
        self.assertEqual((await fresh.install_pack(PACK))["error"], "archive_sha_mismatch")
        self.assertEqual(f.calls[-1], target)

    async def test_official_proxy_connect_and_tls_use_original_domains(self):
        from core import api_client

        f = self.f
        f.add(self.one)
        token = "signing-token-canary"
        auth = "proxy-secret-canary"
        f.settings["proxy"] = f"http://proxy-user:{auth}@127.0.0.1:7897"
        signed = f"https://release-assets.githubusercontent.com/archive.zip?sig={token}"
        settings = [
            (
                "github.com",
                b"HTTP/1.1 302 Found\r\nLocation: "
                + signed.encode()
                + b"\r\nContent-Length: 0\r\n\r\n",
            ),
            (
                "release-assets.githubusercontent.com",
                b"HTTP/1.1 200 OK\r\nContent-Length: "
                + str(len(self.one[1])).encode()
                + b"\r\n\r\n"
                + self.one[1],
            ),
        ]

        for bad_cert in (True, False):
            with self.subTest(bad_cert=bad_cert):
                requests, connections, tls = [], [], []
                planned = iter(settings)

                class Wire(httpcore.AsyncNetworkStream):
                    def __init__(self, hostname, response):
                        self.hostname = hostname
                        self.responses = iter(
                            (b"HTTP/1.1 200 Connection established\r\n\r\n", response)
                        )

                    async def write(self, buffer, timeout=None):
                        requests.append(buffer)

                    async def read(self, max_bytes, timeout=None):
                        return next(self.responses, b"")

                    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
                        tls.append(server_hostname)
                        assert server_hostname == self.hostname and ssl_context.check_hostname
                        if bad_cert:
                            raise httpcore.ConnectError("certificate verify failed")
                        return self

                    async def aclose(self):
                        pass

                    def get_extra_info(self, info):
                        return None

                async def connect(backend, host, port, **kwargs):
                    connections.append((host, port))
                    return Wire(*next(planned))

                manager = f.make_manager(transport=None)
                with (
                    patch.object(httpcore.AnyIOBackend, "connect_tcp", connect),
                    patch.object(api_client, "resolve_public_url", new_callable=AsyncMock) as dns,
                    self.assertLogs("httpcore", level="DEBUG") as core_logs,
                    (
                        self.assertNoLogs("httpx", level="DEBUG")
                        if bad_cert
                        else self.assertLogs("httpx", level="DEBUG")
                    ) as client_logs,
                ):
                    receipt = await manager.install_pack(PACK)
                dns.assert_not_awaited()
                self.assertEqual(
                    tls, ["github.com"] if bad_cert else [pair[0] for pair in settings]
                )
                self.assertTrue(all(target == ("127.0.0.1", 7897) for target in connections))
                self.assertIn(b"CONNECT github.com:443", b"".join(requests))
                if bad_cert:
                    self.assertEqual(receipt["error"], "network_error")
                else:
                    self.assertIn(
                        b"CONNECT release-assets.githubusercontent.com:443", b"".join(requests)
                    )
                    self.assertIn(token.encode(), b"".join(requests))
                    self.assertEqual(receipt["source"], "official")
                    f.folder.joinpath("active.json").unlink()
                await manager.close()
                for value in (token, auth, "proxy-user"):
                    self.assertNotIn(value, repr(manager.status()) + repr(receipt))
                    self.assertNotIn(
                        value,
                        "\n".join(core_logs.output + (client_logs.output if client_logs else [])),
                    )

    async def test_official_fake_ip_and_wrong_proxy_do_not_connect_to_target(self):
        from core import api_client

        f = self.f
        f.add(self.one)
        loop = asyncio.get_running_loop()
        targets = ("198.19.0.26", "127.0.0.1", "192.168.1.4")
        for ips in (*((ip,) for ip in targets), ("8.8.8.8", "198.19.0.26")):
            with self.subTest(ips=ips):
                addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ips]
                with patch.object(
                    loop, "getaddrinfo", new=AsyncMock(return_value=addresses)
                ) as dns:
                    manager = f.make_manager(transport=None)
                    self.assertEqual((await manager.install_pack(PACK))["error"], "network_error")
                    dns.assert_awaited_once()

        f.settings["proxy"] = "ftp://user:proxy-secret@127.0.0.1:7897"
        manager = f.make_manager(transport=None)
        with patch.object(api_client, "resolve_public_url", new_callable=AsyncMock) as dns:
            response = await manager.install_pack(PACK)
        self.assertEqual(response["error"], "network_error")
        self.assertNotIn("proxy-secret", repr(response))
        dns.assert_not_awaited()

    async def test_official_proxy_enforces_redirect_digest_and_mirror_boundaries(self):
        from core import api_client

        f = self.f
        f.add(self.one)
        proxy = "http://127.0.0.1:7897"
        f.settings.update(proxy=proxy, asset_mirror_base_url=MIRROR)
        origin = self.one[0]["download_urls"][0]
        mirror = MIRROR + "/v1.0.0/wiki.zip"
        variants = [
            (
                httpx.Response(302, headers={"Location": "https://other.test/archive.zip"}),
                "redirect_denied",
                [origin],
            ),
            (reply(self.one[1][:-1] + b"X"), "archive_sha_mismatch", [origin]),
            (httpx.Response(404), "mirror", [origin, mirror]),
        ]
        for response, expected, calls in variants:
            with self.subTest(expected=expected):
                f.responses.update({origin: response, mirror: self.one[1]})
                f.calls.clear()
                manager = f.make_manager(transport=None)
                with (
                    patch.object(
                        api_client,
                        "official_asset_proxy_transport",
                        side_effect=lambda _: f.transport(False),
                    ) as routed,
                    patch.object(
                        api_client, "font_url_transport", side_effect=lambda **_: f.transport(False)
                    ) as direct,
                ):
                    receipt = await manager.install_pack(PACK)
                routed.assert_called_once_with(proxy)
                if expected == "mirror":
                    direct.assert_called_once_with(proxy="")
                    self.assertEqual(receipt["source"], "mirror")
                else:
                    direct.assert_not_called()
                    self.assertEqual(receipt["error"], expected)
                self.assertEqual(f.calls, calls)

    async def test_real_transport_rejects_private_official_and_pins_configured_mirror(self):
        f = self.f
        f.add(self.one)
        settings = f.settings
        settings["allow_private_urls"] = True
        loop = asyncio.get_running_loop()
        address = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with patch.object(loop, "getaddrinfo", new=AsyncMock(return_value=address)) as dns:
            real = f.make_manager(transport=A.AssetPackManager._transport)
            self.assertEqual((await real.install_pack(PACK))["error"], "network_error")
            self.assertEqual(dns.await_args.args[:2], ("github.com", 443))
            self.assertEqual(dns.await_count, 1)
            transport = A._private_mirror_transport()
            async with transport:
                with patch.object(
                    transport.transport,
                    "handle_async_request",
                    new=AsyncMock(return_value=httpx.Response(200)),
                ) as sent:
                    req = httpx.Request("GET", MIRROR + "/v1.0.0/wiki.zip")
                    await transport.handle_async_request(req)
                    forwarded = sent.await_args.args[0]
                    self.assertEqual(forwarded.url.host, "127.0.0.1")
                    self.assertEqual(forwarded.headers["Host"], "mirror.test")
                    self.assertEqual(forwarded.extensions["sni_hostname"], "mirror.test")
            self.assertEqual(dns.await_count, 2)


@unittest.skipUnless(
    (Path(__file__).resolve().parents[1] / "scripts/build_asset_packs.py").is_file(),
    "冻结构建器仅在私有构建树中提供",
)
class FrozenBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scripts = str(Path(__file__).resolve().parents[1] / "scripts")
        with patch.object(sys, "path", [scripts, *sys.path]):
            import build_asset_packs

        cls.builder = build_asset_packs

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="sdjk-frozen-build-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.old, self.old_raw, _ = pack("1.0.0")
        self.current, self.current_raw, _ = pack("1.0.1")
        self.manifest = self.root / A.MANIFEST
        self.original = (json.dumps({"schema": 1, "packs": [self.old]}, indent=2) + "\n").encode()
        self.manifest.write_bytes(self.original)
        data = patch.object(self.builder, "DATA", self.root)
        data.start()
        self.addCleanup(data.stop)

    def test_new_version_preserves_history_and_identical_rebuild_is_idempotent(self):
        packs = [("old.zip", self.old_raw, self.old), ("new.zip", self.current_raw, self.current)]
        rows = self.builder.merge_rows(packs)
        self.assertEqual(rows, [self.old, self.current])
        self.assertEqual(self.manifest.read_bytes(), self.original)
        self.manifest.write_text(json.dumps({"schema": 1, "packs": rows}), encoding="utf-8")
        self.assertEqual(self.builder.merge_rows(packs), rows)

    def test_frozen_version_rejects_content_and_compatibility_changes(self):
        for field, value in (
            ("archive_sha256", "0" * 64),
            ("base_fingerprints", {BASE: sha(b"changed base")}),
            ("files", [{"path": "tables/first.json", "sha256": "0" * 64}]),
        ):
            with self.subTest(field=field):
                changed = {**self.old, field: value}
                with self.assertRaises(SystemExit) as rejected:
                    self.builder.merge_rows([("old.zip", self.old_raw, changed)])
                self.assertIn("必须使用新版本", str(rejected.exception))
                self.assertIn(field, str(rejected.exception))
                self.assertEqual(self.manifest.read_bytes(), self.original)

    def test_manifest_mismatch_reports_diff_before_writing_any_output(self):
        out = self.root / "out"
        with self.assertRaises(SystemExit) as rejected:
            self.builder.write_packs(
                out,
                [("new.zip", self.current_raw, self.current)],
                [self.old, self.current],
                self.manifest,
            )
        self.assertIn("冻结清单与构建结果不一致", str(rejected.exception))
        self.assertIn('"version": "1.0.1"', str(rejected.exception))
        self.assertFalse(out.exists())
        self.assertEqual(self.manifest.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
