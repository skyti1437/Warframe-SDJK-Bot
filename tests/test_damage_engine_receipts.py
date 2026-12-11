"""离线核对完整模拟和固定回放的成功回执。"""

import asyncio
import json
import sys
import tempfile
import unittest
from hashlib import sha256
from io import BytesIO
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
from core.webpanel import WebPanel  # noqa: E402


_RUST_PLATFORM = "linux-x86_64"
_RUST_DIGEST = "34b8c146dfb5a24e"


def _rust_bundle(identity, *, exports, upstream_count, revision):
    export = f"data/export/{identity.data_version}"
    packed = {
        pi.RUST_BINARY: b"standalone executable",
        "LICENSE": b"license",
        "THIRD_PARTY_NOTICES.md": b"notices",
        f"{export}/incarnon_defaults.json": b"{}",
    }
    if exports:
        packed.update(
            {
                "data/source-lock.json": json.dumps(
                    {"activeBuild": identity.data_version}
                ).encode(),
                f"{export}/weapons.json": b"[]",
                f"{export}/mods.json": b"[]",
            }
        )
    external = {f"data/reference-{index}.json": b"{}" for index in range(upstream_count)}
    manifest = {
        "runtime": pi.RUST_RUNTIME,
        "binary": pi.RUST_BINARY,
        "platform": _RUST_PLATFORM,
        "fingerprint": identity.fingerprint,
        "runtimeDigest": _RUST_DIGEST,
        "dataVersion": identity.data_version,
        "upstreamFiles": list(external),
        "files": {name: sha256(data).hexdigest() for name, data in (packed | external).items()},
    }
    if revision is not None:
        manifest["upstream"] = revision
    contents = BytesIO()
    with ZipFile(contents, "w") as archive:
        for name, data in packed.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    return contents.getvalue(), packed, external


def _rust_release_manifest(identity, bundle, revision):
    fields = {
        "runtime": pi.RUST_RUNTIME,
        "binary": pi.RUST_BINARY,
        "runtimeDigest": _RUST_DIGEST,
        "dataVersion": identity.data_version,
    }
    if revision is not None:
        fields["upstream"] = revision
    return {
        **fields,
        "tag": f"portable-rust-{identity.fingerprint}",
        "engineFingerprint": identity.fingerprint,
        "assets": {
            _RUST_PLATFORM: {
                **fields,
                "platform": _RUST_PLATFORM,
                "name": f"portable-rust-{_RUST_PLATFORM}.zip",
                "fingerprint": identity.fingerprint,
                "sha256": sha256(bundle).hexdigest(),
                "size": len(bundle),
            }
        },
    }


class RustBundleCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    def test_accepts_release_labels_and_packed_exports(self):
        cases = (
            ("2026.08.13.13.24", "a149e75d38f02bd6", False, 42, pi.UPSTREAM_REVISION),
            ("45.0.2", "1fc35a4062b8de97", True, 28, "5a" * 20),
            ("45.0.2", "d96c8403be72f51a", True, 0, None),
            ("46.0.0", "72c8d5a9e1b64f30", True, 0, "3B" * 20),
            ("46.1.0-rc_1", "b00f4362a9578cde", True, 0, None),
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(pi, "current_platform", return_value=_RUST_PLATFORM),
        ):
            root = Path(folder)
            path = root / "bundle.zip"
            for version, fingerprint, exports, count, revision in cases:
                with self.subTest(version=version, fingerprint=fingerprint, external=count):
                    identity = pi.EngineIdentity(fingerprint, version)
                    bundle, packed, external = _rust_bundle(
                        identity, exports=exports, upstream_count=count, revision=revision
                    )
                    data = _rust_release_manifest(identity, bundle, revision)
                    release = pi.parse_rust_release(data, _RUST_PLATFORM)
                    self.assertEqual(release.identity, identity)
                    self.assertEqual(release.upstream, revision)
                    path.write_bytes(bundle)
                    dest = root / fingerprint
                    inputs, _ = pi.unpack(
                        path,
                        dest,
                        release.sha256,
                        fingerprint,
                        version,
                        upstream_revision=revision if count else pi.UPSTREAM_REVISION,
                        runtime_digest=release.digest,
                        require_rust=True,
                    )
                    self.assertEqual(
                        inputs, {n: sha256(b).hexdigest() for n, b in external.items()}
                    )
                    self.assertTrue(
                        all((dest / name).read_bytes() == b for name, b in packed.items())
                    )
                    self.assertTrue(all(not (dest / name).exists() for name in external))

    def test_unsafe_versions_are_rejected_by_release_and_unpack(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bundle.zip"
            dest = path.with_name("unpacked")
            for version in ("45..2", "45/0.2", r"46\0.0", ".46.0.0", "a" * 81):
                with self.subTest(version=version):
                    identity = pi.EngineIdentity("1fc35a4062b8de97", version)
                    bundle, _, _ = _rust_bundle(
                        identity, exports=True, upstream_count=0, revision=None
                    )
                    data = _rust_release_manifest(identity, bundle, None)
                    with self.assertRaises(pi.InstallIssue) as release_error:
                        pi.parse_rust_release(data, _RUST_PLATFORM)
                    self.assertEqual(
                        release_error.exception.detail_code, "release_manifest_invalid"
                    )
                    path.write_bytes(bundle)
                    with self.assertRaises(pi.InstallIssue) as bundle_error:
                        pi.unpack(
                            path, dest, sha256(bundle).hexdigest(), identity.fingerprint, version
                        )
                    self.assertEqual(bundle_error.exception.detail_code, "manifest_invalid")
                    self.assertFalse(dest.exists())

    def test_external_downloads_require_matching_revision(self):
        identity = pi.EngineIdentity("1fc35a4062b8de97", "45.0.2")
        cases = (
            (0, "main", "manifest_invalid"),
            (28, None, "upstream_list_mismatch"),
            (28, "a" * 40, "upstream_list_mismatch"),
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(pi, "current_platform", return_value=_RUST_PLATFORM),
        ):
            path = Path(folder) / "bundle.zip"
            dest = path.with_name("unpacked")
            for count, revision, code in cases:
                with self.subTest(upstream_count=count, revision=revision):
                    bundle, _, _ = _rust_bundle(
                        identity, exports=True, upstream_count=count, revision=revision
                    )
                    path.write_bytes(bundle)
                    with self.assertRaises(pi.InstallIssue) as issue:
                        pi.unpack(
                            path,
                            dest,
                            sha256(bundle).hexdigest(),
                            identity.fingerprint,
                            identity.data_version,
                            upstream_revision=pi.UPSTREAM_REVISION,
                        )
                    self.assertEqual(issue.exception.detail_code, code)
                    self.assertFalse(dest.exists())

    async def test_panel_discovers_upgrades_imports_and_reloads_dynamic_identity(self):
        first = pi.EngineIdentity("1fc35a4062b8de97", "45.0.2")
        newer = pi.EngineIdentity("72c8d5a9e1b64f30", "46.0.0")
        imported = pi.EngineIdentity("d96c8403be72f51a", "46.0.0")
        revision = "5a" * 20
        requests = []
        downloads = {}
        http_client = httpx.AsyncClient

        def serve(request):
            url = str(request.url)
            requests.append(url)
            return httpx.Response(200, content=downloads[url])

        def client(**kwargs):
            return http_client(transport=httpx.MockTransport(serve), **kwargs)

        def publish(identity, upstream_count, upstream_revision):
            bundle, packed, external = _rust_bundle(
                identity, exports=True, upstream_count=upstream_count, revision=upstream_revision
            )
            manifest = _rust_release_manifest(identity, bundle, upstream_revision)
            release = pi.parse_rust_release(manifest, _RUST_PLATFORM)
            downloads.clear()
            downloads[pi.RELEASE_MANIFEST] = json.dumps(manifest).encode()
            downloads[release.url] = bundle
            for name, data in external.items():
                downloads[f"{pi.UPSTREAM_REPO}/{upstream_revision}/{name}"] = data
            return packed | external

        def health(identity, schema=3):
            return {"ok": True, "schemaVersion": schema, **identity.fields()}

        async def probe(cwd, executable, option, **_kwargs):
            self.assertEqual((executable, option), (str(cwd / pi.RUST_BINARY), "--probe"))
            for name, data in expected_files.items():
                self.assertEqual((cwd / name).read_bytes(), data)
            return json.dumps(health(expected_identity, schema)).encode()

        async def start(*_args, **_kwargs):
            return SimpleNamespace(returncode=None)

        async def action(name):
            panel._body.return_value = {"action": name, "confirmed": True}
            return await panel.damage_engine_action()

        async def install():
            self.assertTrue((await action("install"))["running"])
            await service.task
            return await panel.damage_engine_status()

        async def assert_running(identity, status):
            self.assertTrue(status["started"], status["install_error"])
            self.assertIsNone(status["install_error"]["code"])
            self.assertEqual(
                (status["release"], status["build"]), (identity.fingerprint, identity.data_version)
            )
            receipt = await action("check")
            self.assertEqual(
                (receipt["version"], receipt["data_revision"]),
                (identity.fingerprint, identity.data_version),
            )
            reopened = de.EngineService(Path(folder))
            self.assertEqual(reopened.portable_release, service.portable_release)
            self.assertEqual(reopened.portable_identity, identity)
            self.assertTrue(reopened.portable_ready())
            await reopened.close()

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(pi, "current_platform", return_value=_RUST_PLATFORM),
            patch.object(de, "current_platform", return_value=_RUST_PLATFORM),
            patch.object(de.httpx, "AsyncClient", side_effect=client),
            patch.object(
                de.asyncio, "open_connection", AsyncMock(side_effect=ConnectionRefusedError)
            ),
            patch.object(
                de.asyncio, "create_subprocess_exec", AsyncMock(side_effect=start)
            ) as spawn,
            patch.object(de, "portable_request", AsyncMock()) as request,
        ):
            service = de.EngineService(Path(folder))
            self.addAsyncCleanup(service.close)
            service._run = probe
            service._stop = AsyncMock()
            cfg = {"damage_engine_portable_port": 8765}
            panel = WebPanel(
                SimpleNamespace(cfg=cfg, damage_engine=service), "astrbot_plugin_warframe_sdjkbot"
            )
            panel._body = AsyncMock()
            schema = 3

            for expected_identity, count, upstream in ((first, 28, revision), (newer, 0, None)):
                expected_files = publish(expected_identity, count, upstream)
                requests.clear()
                available = await action("check_release")
                self.assertEqual(
                    available["available_release"], f"portable-rust-{expected_identity.fingerprint}"
                )
                self.assertEqual(available["upgrade_available"], expected_identity == newer)
                request.return_value = health(expected_identity)
                status = await install()
                self.assertCountEqual(requests, list(downloads))
                self.assertFalse(status["upgrade_available"])
                await assert_running(expected_identity, status)

            previous = service.portable_release
            expected_identity = imported
            bundle, expected_files, _ = _rust_bundle(
                imported, exports=True, upstream_count=0, revision=None
            )
            (service.root / "portable-runtime.zip").write_bytes(bundle)
            requests.clear()
            for digest, schema, error in (
                ("a" * 64, 3, "bundle_digest_mismatch"),
                (sha256(bundle).hexdigest(), 3.0, "probe_version_mismatch"),
            ):
                cfg["damage_engine_portable_bundle_sha256"] = digest
                failed = await install()
                self.assertEqual(failed["install_error"]["detail_code"], error)
                self.assertEqual(service.portable_release, previous)
                self.assertEqual(service.portable_identity, newer)
                self.assertTrue(failed["started"])

            schema = 3
            request.return_value = health(imported)
            await assert_running(imported, await install())
            self.assertEqual(requests, [])
            self.assertEqual(spawn.await_count, 3)
            self.assertEqual(
                spawn.await_args.args,
                (str(service.portable_release / pi.RUST_BINARY), "--port", "8765"),
            )
            self.assertEqual(spawn.await_args.kwargs["cwd"], service.portable_release)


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

        import httpcore

        async def exchange(pool, raw):
            self.assertEqual(raw.url.host, b"8.8.8.8")
            headers = httpx.Headers(raw.headers)
            request = httpx.Request(
                raw.method.decode(),
                "https://" + headers["Host"] + raw.url.target.decode(),
                headers=headers,
            )
            reply = respond(request)
            return httpcore.Response(
                reply.status_code,
                headers=reply.headers.raw,
                content=httpx.ByteStream(reply.content),
            )

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(
                de.api_client, "resolve_public_url", AsyncMock(return_value=("", ("8.8.8.8",)))
            ),
            patch.object(httpcore.AsyncConnectionPool, "handle_async_request", exchange),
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


class EngineNetworkTests(unittest.IsolatedAsyncioTestCase):
    async def test_static_configuration_and_runtime_denials(self):
        token = "fixture-secret"
        self.assertEqual(de.DAMAGE_ENGINE_NETWORK_POLICIES, ("public", "lan"))
        for value in (None, "", "PUBLIC?", [], 123):
            self.assertEqual(de.normalize_damage_engine_network_policy(value), "public")
        for base, policy, credential, reason in (
            ("http://localhost:9000", "public", token, ""),
            ("http://[::1]", "public", token, ""),
            ("http://127.0.0.2", "public", token, ""),
            ("http://engine", "lan", "", ""),
            ("https://10.0.0.4", "lan", token, ""),
            ("http://[fd00::2]", "lan", "", ""),
            ("https://engine.example", "public", token, ""),
            ("http://engine.example", "public", "", "engine_https_required"),
            ("http://8.8.8.8", "lan", "", "engine_https_required"),
            ("http://engine", "lan", token, "engine_token_requires_https"),
            ("https://10.0.0.4", "public", "", "engine_address_restricted"),
            ("https://[::ffff:192.168.1.7]", "public", "", "engine_address_restricted"),
            ("https://169.254.169.254", "lan", "", "engine_address_restricted"),
            ("https://[fe80::2]", "lan", "", "engine_address_restricted"),
            ("https://[fec0::2]", "lan", "", "engine_address_restricted"),
            ("https://224.0.0.1", "lan", "", "engine_address_restricted"),
            ("https://0.0.0.0", "lan", "", "engine_address_restricted"),
            ("https://engine.example", "public", "bad token", "token_ascii"),
            ("https://user@engine", "lan", "", "engine_url"),
        ):
            with self.subTest(base=base, policy=policy):
                self.assertEqual(
                    de.validate_damage_engine_network_config(base, credential, policy),
                    (not reason, reason),
                )
                if not reason:
                    continue
                cfg = dict(
                    damage_engine_url=base,
                    damage_engine_token=credential,
                    damage_engine_network_policy=policy,
                )
                remote = de._PortableRemote(base, credential, policy)
                with patch.object(httpx, "AsyncClient") as client:
                    for call in (
                        de.portable_response(remote, "/api/health"),
                        de._request(cfg, "/healthz"),
                    ):
                        with self.assertRaises(de.EngineError) as error:
                            await call
                        self.assertNotIn(token, str(error.exception))
                    client.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            service = de.EngineService(Path(tmp))
            cfg = dict(damage_engine_url="http://engine", damage_engine_token=token)
            self.assertTrue(service.status(cfg)["remote_configured"])
            self.assertEqual(
                service.install(cfg)["network_policy_error"], "engine_token_requires_https"
            )
            self.assertIsNone(service.task)
            with self.assertRaises(de.EngineError):
                de.portable_endpoint(cfg, service)

    async def test_pinned_addresses_tls_and_policy_changes(self):
        import httpcore
        import ssl

        connections, tls, sent = [], [], []

        class Wire(httpcore.AsyncNetworkStream):
            async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
                tls.append((server_hostname, ssl_context.verify_mode, ssl_context.check_hostname))
                return self

            async def write(self, buffer, timeout=None):
                sent.append(buffer)

            async def read(self, max_bytes, timeout=None):
                return b'HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\n{"ok":true}'

            def get_extra_info(self, info):
                return None

            async def aclose(self):
                pass

        class Network(httpcore.AsyncNetworkBackend):
            async def connect_tcp(self, host, port, **kwargs):
                connections.append((host, port))
                return Wire()

        answers = []

        async def dns(host, port, **kw):
            return [(0, 0, 0, "", (ip, port)) for ip in answers]

        factory = de.api_client.public_url_transport

        def transport(proxy, **kw):
            self.assertEqual(proxy, "")
            return factory(proxy, network_backend=Network(), **kw)

        cfg = dict(
            damage_engine_url="https://engine.test:8443/service", damage_engine_token="fixture-key"
        )
        with (
            patch.object(de.api_client, "public_url_transport", transport),
            patch.object(asyncio.get_running_loop(), "getaddrinfo", dns),
        ):
            for policy, addresses in (("public", ["8.8.8.8"]), ("lan", ["fd00::5", "10.0.0.5"])):
                cfg["damage_engine_network_policy"] = policy
                answers[:] = addresses
                endpoint = de.portable_endpoint(cfg)
                self.assertTrue((await de.portable_request(endpoint, "/api/health"))["ok"])
                self.assertTrue((await de._request(cfg, "/healthz"))["ok"])
                expected_ip = next((ip for ip in addresses if ":" not in ip), addresses[0])
                self.assertEqual(connections[-2:], [(expected_ip, 8443)] * 2)
                for invalid in (["8.8.8.8", "10.0.0.5"], ["127.0.0.1"], ["169.254.169.254"], []):
                    answers[:] = invalid
                    count = len(connections)
                    for call in (
                        de.portable_request(endpoint, "/api/health"),
                        de._request(cfg, "/healthz"),
                    ):
                        with self.assertRaises(de.EngineError):
                            await call
                    self.assertEqual(len(connections), count)
            self.assertEqual(tls, [("engine.test", ssl.CERT_REQUIRED, True)] * 4)
            wire = b"".join(sent).lower()
            self.assertEqual(wire.count(b"host: engine.test:8443"), 4)
            self.assertEqual(wire.count(b"authorization: bearer fixture-key"), 4)
            cfg["damage_engine_network_policy"] = "public"
            self.assertNotEqual(
                de.portable_endpoint_key(endpoint),
                de.portable_endpoint_key(de.portable_endpoint(cfg)),
            )
            with self.assertRaises(de.EngineError):
                await de.portable_request(endpoint, "/api/health")
            self.assertEqual(len(connections), 4)
            answers[:] = ["172.18.0.3"]
            cfg.update(
                damage_engine_url="http://engine:9000",
                damage_engine_network_policy="lan",
                damage_engine_token="",
            )
            self.assertTrue((await de._request(cfg, "/healthz"))["ok"])
            self.assertEqual(connections[-1], ("172.18.0.3", 9000))
            self.assertNotIn(b"authorization", b"".join(sent).lower().rsplit(b"get ", 1)[-1])

            cfg.update(
                damage_engine_url="https://engine.test",
                damage_engine_network_policy="public",
                damage_engine_token="fixture-key",
            )
            endpoint = de.portable_endpoint(cfg)
            with tempfile.TemporaryDirectory() as tmp:
                service = de.EngineService(Path(tmp))
                with self.assertRaises(de.EngineError):
                    await service.check(cfg)
                self.assertEqual(
                    service.status(cfg)["network_policy_error"], "engine_address_restricted"
                )

            count = len(connections)

            async def pending_dns(*args, **kw):
                await asyncio.Event().wait()

            with patch.object(asyncio.get_running_loop(), "getaddrinfo", pending_dns):
                for call in (
                    de.portable_request(endpoint, "/api/health", timeout=0.04),
                    de._request(cfg, "/healthz", timeout=0.04),
                ):
                    with self.assertRaises(de.EngineError):
                        await call
            self.assertEqual(len(connections), count)
            answers[:] = ["8.8.8.8"]
            size = len(sent)
            with patch.object(
                Wire, "start_tls", side_effect=httpcore.ConnectError("certificate verify failed")
            ):
                for call in (
                    de.portable_request(endpoint, "/api/health"),
                    de._request(cfg, "/healthz"),
                ):
                    with self.assertRaises(de.EngineError):
                        await call
            self.assertEqual(len(sent), size)

    async def test_raw_response_limits_and_cancellation(self):
        class Body(httpx.AsyncByteStream):
            def __init__(self, chunks, slow=False):
                self.chunks, self.slow = chunks, slow
                self.reads = 0
                self.started, self.closed = asyncio.Event(), asyncio.Event()

            async def __aiter__(self):
                self.started.set()
                for block in self.chunks:
                    self.reads += 1
                    yield block
                if self.slow:
                    await asyncio.Event().wait()

            async def aclose(self):
                self.closed.set()

        client = httpx.AsyncClient

        def respond(request):
            self.assertEqual(request.headers["Accept-Encoding"], "identity")
            self.assertEqual(request.url.host, "127.0.0.1")
            return httpx.Response(status, headers=headers, stream=body)

        def fixture(**kw):
            return client(transport=httpx.MockTransport(respond), **kw)

        cfg = dict(damage_engine_url="http://localhost:9012")

        async def fetch(portable, path, timeout=1):
            if portable:
                return await de.portable_response(de.portable_endpoint(cfg), path, timeout=timeout)
            return await de._request(cfg, path, timeout=timeout)

        with (
            patch.object(httpx, "AsyncClient", side_effect=fixture),
            patch.dict(de._ENGINE_RESPONSE_LIMITS, {"/api/health": 11}),
        ):
            for portable in (True, False):
                for headers, chunks, reads, good in (
                    ({}, [b'{"ok":true}'], 1, True),
                    ({"Content-Length": "11"}, [b'{"ok":', b"true}"], 2, True),
                    ({}, [b'{"ok":true}', b" "], 2, False),
                    ({"Content-Length": "12"}, [], 0, False),
                    ([("Content-Length", "11"), ("Content-Length", "11")], [], 0, False),
                    ({"Content-Length": "-1"}, [], 0, False),
                    ({"Content-Length": "11"}, [b"{}"], 1, False),
                    ({"Content-Encoding": "gzip"}, [], 0, False),
                ):
                    status, body = 200, Body(chunks)
                    if good:
                        result = await fetch(portable, "/api/health")
                        self.assertEqual(result.json() if portable else result, {"ok": True})
                    else:
                        with self.assertRaises(de.EngineError):
                            await fetch(portable, "/api/health")
                    self.assertEqual(body.reads, reads)
                    self.assertTrue(body.closed.is_set())
                headers, status = {"Content-Length": str(de._ENGINE_ERROR_BYTES + 1)}, 400
                body = Body([])
                with self.assertRaises(de.EngineError):
                    await fetch(portable, "/api/catalog")
                self.assertTrue(body.closed.is_set())
                for status in (401, 404):
                    body = Body([b"unused"])
                    if portable:
                        self.assertEqual(
                            (await fetch(True, "/api/trait-matrix")).status_code, status
                        )
                    else:
                        with self.assertRaises(de.EngineError) as rejected:
                            await fetch(False, de.SEARCH_PATH)
                        if status == 401:
                            self.assertEqual(
                                rejected.exception.detail_code, "request_token_rejected"
                            )
                    self.assertTrue(body.closed.is_set())
                    self.assertEqual(body.reads, 0)
                headers, status = {}, 200
                body = Body([], slow=True)
                with self.assertRaises(de.EngineError):
                    await fetch(portable, "/api/simulate", 0.05)
                self.assertTrue(body.closed.is_set())
                body = Body([], slow=True)
                pending = asyncio.create_task(fetch(portable, "/api/analyze", 600))
                await asyncio.wait_for(body.started.wait(), 2)
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending
                self.assertTrue(body.closed.is_set())
                chunk = b" " * (1024 * 1024)
                body = Body([b'{"ok":true,"weapons":[],"enemies":[]}', *([chunk] * 17)])
                result = await fetch(portable, "/api/catalog")
                self.assertEqual(
                    result.json() if portable else result,
                    {"ok": True, "weapons": [], "enemies": []},
                )

    async def test_blocked_cleanup_and_unpack_lifetimes(self):
        import threading

        entered, release = asyncio.Event(), asyncio.Event()

        async def stuck():
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()

        with patch.object(de, "_NETWORK_CLEANUP_SECONDS", 0.02):
            task = asyncio.create_task(de._finish_compute(stuck()))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 1)
            release.set()
        running, finish = threading.Event(), threading.Event()

        def unpack():
            running.set()
            finish.wait(2)

        task = asyncio.create_task(de._finish_unpack(asyncio.to_thread(unpack)))
        await asyncio.to_thread(running.wait, 1)
        task.cancel()
        try:
            await asyncio.sleep(0.02)
            self.assertFalse(task.done())
        finally:
            finish.set()
        with self.assertRaises(asyncio.CancelledError):
            await task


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
