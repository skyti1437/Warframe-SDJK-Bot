"""离线核对完整模拟和固定回放的成功回执。"""

import asyncio
import json
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zipfile import ZipFile

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import damage_calc as dc  # noqa: E402
from core import damage_engine as de  # noqa: E402
from core import i18n, portable_install as pi  # noqa: E402
from core.commands.riven import RivenCommands  # noqa: E402
from core.commands.scan import ScanCommands  # noqa: E402
from core.commands.vision import VisionCommands  # noqa: E402
from core.commands.wiki_misc import WikiMiscCommands  # noqa: E402
from core.parser import parse  # noqa: E402


class StandaloneEngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_four_commands_guide_installation_in_each_language_for_legacy_config(self):
        class Host(WikiMiscCommands, ScanCommands, RivenCommands, VisionCommands):
            pass

        host = Host()
        host.cfg = {"damage_engine_mode": "builtin", "disabled_commands": []}
        routes = {
            "damage Braton Prime": host._h_damage,
            "scandamage": host._h_scan_damage,
            "loadoutrecommend Braton Prime": host._h_loadout_recommend,
            "riventraits": host._h_riven_traits,
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            i18n.use_registry(i18n.loadout_tc_registry(i18n.registry())),
            patch.object(de, "portable_fixed_lines", AsyncMock()) as replay,
            patch.object(de, "portable_request", AsyncMock()) as request,
        ):
            host.damage_engine = de.EngineService(Path(folder))
            for lang, expected in (
                ("zh", "指令开关"),
                ("en", "Command Switches"),
                ("tc", "指令開關"),
            ):
                with i18n.use_lang(lang):
                    for command, handler in routes.items():
                        with self.subTest(language=lang, command=command):
                            reply = await handler(parse(command), None, "pc")
                            text = "\n".join(reply.lines)
                            self.assertIn(expected, text)
                            self.assertIn("Rust", text)
            replay.assert_not_awaited()
            request.assert_not_awaited()
            self.assertFalse(hasattr(dc, "calculate"))

    def test_release_manifest_has_four_platforms_and_legacy_top_level_binary(self):
        platforms = ("darwin-arm64", "linux-x86_64", "linux-arm64", "windows-x86_64")
        fingerprint = "a" * 16
        fields = {
            "runtime": pi.RUST_RUNTIME,
            "upstream": pi.UPSTREAM_REVISION,
            "dataVersion": de.PORTABLE_DATA,
            "runtimeDigest": "b" * 16,
        }
        assets = {
            platform: {
                **fields,
                "platform": platform,
                "binary": "wfcore-server.exe" if platform == "windows-x86_64" else "wfcore-server",
                "name": f"portable-rust-{platform}.zip",
                "fingerprint": fingerprint,
                "sha256": "c" * 64,
                "size": 19,
            }
            for platform in platforms
        }
        release = {
            **fields,
            "tag": "portable-rust-" + fingerprint,
            "binary": "wfcore-server",
            "engineFingerprint": fingerprint,
            "assets": assets,
        }
        self.assertEqual(pi.SUPPORTED_RUST_PLATFORMS, frozenset(platforms))
        for platform in platforms:
            with self.subTest(platform=platform):
                result = pi.parse_rust_release(release, platform)
                self.assertEqual(result.name, assets[platform]["name"])
                self.assertEqual(result.identity.fingerprint, fingerprint)
                self.assertEqual(result.url, f"{pi.RELEASE_DOWNLOAD}{result.tag}/{result.name}")
        with self.assertRaises(pi.InstallIssue) as wrong_top_level:
            pi.parse_rust_release(dict(release, binary="wfcore-server.exe"), "linux-x86_64")
        self.assertEqual(wrong_top_level.exception.detail_code, "release_manifest_invalid")
        legacy_windows = assets.pop("windows-x86_64")
        self.assertEqual(pi.parse_rust_release(release, "linux-x86_64").identity, result.identity)
        with self.assertRaises(pi.InstallIssue) as unsupported:
            pi.parse_rust_release(release, "windows-x86_64")
        self.assertEqual(unsupported.exception.detail_code, "platform_unsupported")
        assets["windows-x86_64"] = dict(legacy_windows, binary="wfcore-server")
        with self.assertRaises(pi.InstallIssue) as wrong_platform_binary:
            pi.parse_rust_release(release, "windows-x86_64")
        self.assertEqual(wrong_platform_binary.exception.detail_code, "release_manifest_invalid")

    def test_windows_unpack_and_launch_use_exe_without_chmod(self):
        binary = "wfcore-server.exe"
        manifest = {
            "binary": binary,
            "dataVersion": de.PORTABLE_DATA,
            "fingerprint": de.PORTABLE_FINGERPRINT,
            "platform": "windows-x86_64",
            "runtime": pi.RUST_RUNTIME,
            "upstream": pi.UPSTREAM_REVISION,
        }
        payload = {
            binary: b"executable fixture",
            "LICENSE": b"license fixture",
            "THIRD_PARTY_NOTICES.md": b"notices fixture",
            f"data/export/{de.PORTABLE_DATA}/incarnon_defaults.json": b"{}",
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(pi, "sys", SimpleNamespace(platform="win32")),
            patch.object(pi.platform, "machine", return_value="AMD64") as machine,
            patch.object(Path, "chmod") as chmod,
        ):
            self.assertEqual(pi.current_platform(), "windows-x86_64")
            machine.return_value = "x86_64"
            self.assertEqual(pi.current_platform(), "windows-x86_64")
            root = Path(folder)
            bundle, dest = root / "bundle.zip", root / "deps"
            with ZipFile(bundle, "w") as archive:
                for name, data in payload.items():
                    archive.writestr(name, data)
                manifest["files"] = {
                    name: sha256(data).hexdigest() for name, data in payload.items()
                }
                archive.writestr("manifest.json", json.dumps(manifest))
            pi.unpack(
                bundle,
                dest,
                sha256(bundle.read_bytes()).hexdigest(),
                de.PORTABLE_FINGERPRINT,
                de.PORTABLE_DATA,
                require_rust=True,
            )
            chmod.assert_not_called()
            self.assertEqual((dest / binary).read_bytes(), payload[binary])
            self.assertEqual(pi.portable_command(dest, "--probe"), (str(dest / binary), "--probe"))
            machine.return_value = "ARM64"
            self.assertEqual(pi.current_platform(), "windows-arm64")
            with self.assertRaises(pi.InstallIssue):
                pi.portable_command(dest, "--probe")

    async def test_windows_launch_uses_creation_flags_in_all_three_paths(self):
        async def start_child(name, probe, spawn, **kwargs):
            await spawn()

        child = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"{}", b"")))
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(de, "sys", SimpleNamespace(platform="win32", executable=sys.executable)),
            patch.object(
                de,
                "subprocess",
                SimpleNamespace(CREATE_NO_WINDOW=0x08000000, CREATE_NEW_PROCESS_GROUP=0x00000200),
            ),
            patch.object(
                de, "portable_command", return_value=("wfcore-server.exe", "--port", "8765")
            ),
            patch.object(
                asyncio, "create_subprocess_exec", AsyncMock(return_value=child)
            ) as launch,
        ):
            service = de.EngineService(Path(folder))
            service.root.mkdir()
            with (
                patch.object(service, "_ensure_healthy", side_effect=start_child),
                patch.object(service, "installed", return_value=True),
            ):
                await service._ensure_portable_locked(
                    8765, service.portable_release, service.portable_identity
                )
                await service._run(service.root, "wfcore-server.exe", "--probe", input_bytes=b"")
                await service.ensure_running({})
            self.assertEqual(launch.await_count, 3)
            for call in launch.await_args_list:
                self.assertEqual(call.kwargs["creationflags"], 0x08000200)
                self.assertNotIn("start_new_session", call.kwargs)

    async def test_stop_kills_windows_child_and_posix_group(self):
        for platform, kill_group in (("win32", True), ("linux", False), ("linux", True)):
            proc = SimpleNamespace(returncode=None, pid=42, kill=Mock(), wait=AsyncMock())
            os_calls = SimpleNamespace(**({"killpg": Mock()} if kill_group else {}))
            with (
                self.subTest(platform=platform, kill_group=kill_group),
                patch.object(de, "sys", SimpleNamespace(platform=platform)),
                patch.object(de, "os", os_calls),
            ):
                await de.EngineService._stop(proc)
                proc.wait.assert_awaited_once()
                if platform == "linux" and kill_group:
                    os_calls.killpg.assert_called_once_with(proc.pid, de.signal.SIGKILL)
                    proc.kill.assert_not_called()
                else:
                    proc.kill.assert_called_once()
                    if kill_group:
                        os_calls.killpg.assert_not_called()

    def test_readiness_accepts_actual_portable_binary_and_rejects_unconfigured_local(self):
        with tempfile.TemporaryDirectory() as folder:
            service = de.EngineService(Path(folder))
            cfg = {
                "damage_engine_mode": "builtin",
                "damage_engine_url": de.DEFAULT_URL,
                "damage_engine_portable_port": 8765,
            }
            self.assertFalse(de.engine_ready({}, service))
            self.assertFalse(de.engine_ready(cfg, service))
            self.assertFalse(service.status(cfg)["remote_configured"])
            for url in (
                "https://",
                "ftp://engine.test",
                "https://user@engine.test",
                "https://engine.test?",
                "https://engine.test#",
                "HTTP://127.0.0.1:08788/",
                de.DEFAULT_URL,
            ):
                self.assertFalse(de.engine_ready(dict(cfg, damage_engine_url=url), service))
            platform = pi.current_platform()
            binary = pi.rust_binary_for(platform)
            service.portable_release.mkdir(parents=True)
            manifest = service.portable_release / "manifest.json"
            manifest.write_text(
                json.dumps({"runtime": pi.RUST_RUNTIME, "binary": binary, "platform": platform})
            )
            self.assertFalse(de.engine_ready(cfg, service))
            executable = service.portable_release / binary
            executable.touch()
            self.assertTrue(de.engine_ready(cfg, service))
            self.assertEqual(de.portable_endpoint(cfg, service), 8765)
            self.assertEqual(de.portable_endpoint({}, service), de.DEFAULT_PORTABLE_PORT)

    async def test_custom_remote_routes_catalog_and_simulation_with_token_and_identity(self):
        cfg = {
            "damage_engine_mode": "builtin",
            "damage_engine_portable_port": 8765,
            "damage_engine_url": "https://engine.example.test/service/",
            "damage_engine_token": "engine-token-fixture",
        }
        identity = de.EngineIdentity("d" * 16, "2026.10.02.05.02")
        calls = []

        def respond(request):
            self.assertEqual(request.url.host, "engine.example.test")
            self.assertEqual(request.headers.get("Authorization"), "Bearer engine-token-fixture")
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/offline"):
                raise httpx.ConnectError("offline")
            if request.url.path.endswith("/timeout"):
                raise httpx.ReadTimeout("fixture timeout")
            if request.url.path.endswith("/missing"):
                return httpx.Response(404)
            if request.url.path.endswith("/rejected"):
                return httpx.Response(400, json={"error": {"message": cfg["damage_engine_token"]}})
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "schemaVersion": 3,
                    **identity.fields(),
                    "weapons": [],
                    "enemies": [],
                },
            )

        client = httpx.AsyncClient
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
            ),
            patch.object(asyncio, "create_subprocess_exec", AsyncMock()) as launch,
        ):
            service = de.EngineService(Path(folder))
            host = SimpleNamespace(cfg=cfg, damage_engine=service)
            status = service.status(cfg)
            self.assertTrue(status["engine_ready"])
            self.assertTrue(status["remote_configured"])
            self.assertFalse(status["installed"])
            endpoint = de.portable_endpoint(cfg, service)
            self.assertNotIn(cfg["damage_engine_token"], repr(endpoint))
            self.assertNotEqual(
                de.portable_endpoint_key(endpoint),
                de.portable_endpoint_key(
                    de.portable_endpoint(dict(cfg, damage_engine_token="new"))
                ),
            )
            self.assertEqual((await service.check(cfg))["version"], identity.fingerprint)
            calls.clear()

            @de.portable_operation
            async def compute(host):
                self.assertEqual(de.current_portable_identity(), identity)
                await host.damage_engine.ensure_portable(endpoint)
                self.assertEqual(await de.portable_catalog(service, endpoint), ({}, {}))
                self.assertTrue((await de.portable_request(endpoint, "/api/simulate", {}))["ok"])

            await compute(host)
            self.assertEqual(
                calls,
                [
                    ("GET", "/service/api/health"),
                    ("GET", "/service/api/catalog"),
                    ("POST", "/service/api/simulate"),
                ],
            )
            with self.assertRaises(de.EngineUnreachable):
                await de.portable_request(endpoint, "/offline")
            with self.assertRaises(de.EngineTimeout):
                await de.portable_request(endpoint, "/timeout")
            with self.assertRaises(de.EngineBuildError) as rejected:
                await de.portable_request(endpoint, "/rejected")
            self.assertNotIn(cfg["damage_engine_token"], str(rejected.exception))
            self.assertEqual((await de.portable_response(endpoint, "/missing")).status_code, 404)
            launch.assert_not_awaited()


class LegacySimulationTests(unittest.IsolatedAsyncioTestCase):
    async def test_managed_process_receipt_requires_objects(self):
        with tempfile.TemporaryDirectory() as folder:
            service = de.EngineService(Path(folder))
            for envelope in (None, [], {"response": []}, {"response": None}):
                with (
                    self.subTest(envelope=envelope),
                    patch.object(
                        service, "_run", AsyncMock(return_value=json.dumps(envelope).encode())
                    ),
                ):
                    with self.assertRaises(de.EngineError):
                        await service.search_request("/search", {}, timeout=1)
                    await service._install({})
                    error = service.status()["install_error"]
                    self.assertEqual(error["code"], "engine.install.verify")
                    self.assertFalse(service.installed())
            valid = {"ok": True, "items": []}
            with patch.object(
                service, "_run", AsyncMock(return_value=json.dumps({"response": valid}).encode())
            ):
                self.assertEqual(await service.search_request("/search", {}, timeout=1), valid)

    async def test_close_during_failed_probe_skips_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            service = de.EngineService(Path(folder))
            entered, release = asyncio.Event(), asyncio.Event()

            async def probe(*args, **kwargs):
                entered.set()
                await release.wait()
                raise de.EngineUnreachable()

            child = SimpleNamespace(returncode=1)
            with (
                patch.object(service, "installed", return_value=True),
                patch.object(de, "_request", side_effect=probe),
                patch.object(
                    asyncio, "create_subprocess_exec", AsyncMock(return_value=child)
                ) as spawn,
            ):
                lookup = asyncio.create_task(service.ensure_running({}))
                await asyncio.wait_for(entered.wait(), 2)
                closing = asyncio.create_task(service.close())
                await asyncio.sleep(0)
                release.set()
                result, _ = await asyncio.gather(lookup, closing, return_exceptions=True)
            self.assertIsInstance(result, de.EngineError)
            self.assertEqual(result.detail_code, "manager_closing")
            spawn.assert_not_awaited()
            self.assertIsNone(service.child)

    async def test_bad_numeric_receipts(self):
        for field in ("dps", "kills"):
            for bad in (float("nan"), float("inf"), float("-inf"), -1, "garbage", True, None):
                with self.subTest(field=field, bad=bad):
                    result = {"ok": True, "dps": 100.0, "kills": 2, field: bad}
                    with patch.object(de, "_request", AsyncMock(return_value=result)):
                        with self.assertRaises(de.EngineError) as error:
                            await de._run_simulation({}, {})
                    self.assertEqual(error.exception.detail_code, f"invalid_simulation_{field}")

    async def test_rating_kill_counts(self):
        base = {"ok": True, "score": 0, "score_runs": [0, 0.5], "duration": 30}
        with patch.object(de, "_request", AsyncMock(return_value=base)):
            self.assertEqual(await de._run_simulation({}, {}), base)
        for field in ("score", "score_runs", "duration"):
            for bad in (float("nan"), float("inf"), -1, "?"):
                with self.subTest(field=field, bad=bad):
                    result = {**base, field: [0, bad] if field == "score_runs" else bad}
                    with patch.object(de, "_request", AsyncMock(return_value=result)):
                        with self.assertRaises(de.EngineError) as error:
                            await de._run_simulation({}, {})
                    self.assertEqual(error.exception.detail_code, f"invalid_simulation_{field}")

    async def test_command_rejects_bad_receipt_and_accepts_zero(self):
        weapon, _ = dc.find_weapon("Soma")
        spec, _ = dc.parse_args([])
        host = SimpleNamespace(cfg={"damage_engine_mode": "simulation"})
        for dps, valid in ((float("nan"), False), (0, True)):
            with self.subTest(dps=dps):
                result = {"ok": True, "dps": dps, "kills": 0}
                with patch.object(de, "_request", AsyncMock(return_value=result)):
                    lines, ok = await de.simulation_lines(host, weapon, spec, {})
                self.assertEqual(ok, valid)
                self.assertTrue(lines)


class FixedReplayTests(unittest.TestCase):
    def test_spread_setting_must_match(self):
        request = {
            "weapon": "/Weapon",
            "mods": [],
            "enemy": "/Enemy",
            "level": 100,
            "steelPath": False,
            "fireMode": 0,
            "windowSeconds": 30,
            "headshotChance": 0,
        }
        receipt = {
            "buildLabel": de.PORTABLE_DATA,
            "damageModel": "target",
            "selection": {"weapon": {"path": request["weapon"]}, "fireMode": 0},
            "loadoutValidation": {"assignments": []},
            "benchmarkTimeline": {
                "windowSeconds": 30,
                "windowDps": 0,
                "context": {"enemyPath": request["enemy"], "level": 100, "steelPath": False},
            },
        }
        for asked, returned, valid in (
            (True, True, True),
            (True, False, False),
            (True, None, False),
            (False, True, False),
            (False, False, True),
            (False, None, True),
            (None, True, False),
            (None, None, True),
            (False, 0, False),
        ):
            with self.subTest(asked=asked, returned=returned):
                request["scenario"] = {} if asked is None else {"modelSpread": asked}
                receipt["selection"]["scenario"] = (
                    {} if returned is None else {"modelSpread": returned}
                )
                if valid:
                    de.validate_fixed_replay(receipt, request)
                else:
                    with self.assertRaisesRegex(de.EngineError, "散布"):
                        de.validate_fixed_replay(receipt, request)
        request["scenario"] = {"modelSpread": False}
        receipt["selection"]["scenario"] = {"modelSpread": False}
        receipt["scenario"] = {"modelSpread": True}
        with self.assertRaisesRegex(de.EngineError, "散布"):
            de.validate_fixed_replay(receipt, request)


if __name__ == "__main__":
    unittest.main()
