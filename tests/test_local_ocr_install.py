"""冻结安装器的离线资源/生命周期测试；子进程和下载均用桩替代。"""

import asyncio
import hashlib
import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

import httpx
from packaging.tags import Tag, cpython_tags, mac_platforms
from packaging.utils import parse_wheel_filename

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import data_registry, local_ocr as ocr, local_ocr_install as install
from core.local_ocr_install import LocalOCRInstaller, MARKER, _official_url
from scripts import lock_ocr_wheels as locker


ROOT = Path(__file__).resolve().parents[1]
DARWIN_TAGS = tuple(mac_platforms((14, 0), "arm64"))


def linux_tags(arch, glibc_minor=28):
    return [f"manylinux_2_{minor}_{arch}" for minor in range(glibc_minor, 16, -1)] + [
        f"manylinux2014_{arch}"
    ]


@contextmanager
def simulated_host(
    system, machine, platforms, *, version=(3, 12), implementation="CPython", bits=64
):
    tags = set(cpython_tags((3, 12), abis=["cp312"], platforms=platforms))
    tags.add(Tag("py3", "none", "any"))
    with (
        patch.object(install.platform, "system", return_value=system),
        patch.object(install.platform, "machine", return_value=machine),
        patch.object(install.platform, "python_implementation", return_value=implementation),
        patch.dict(os.environ, {"PROCESSOR_ARCHITEW6432": machine}),
        patch.object(
            install,
            "sys",
            SimpleNamespace(
                version_info=version,
                maxsize=2 ** (bits - 1) - 1,
                executable=sys.executable,
            ),
        ),
        patch.object(install, "_host_tags", return_value=tags),
    ):
        yield


class FrozenPlatformTests(unittest.TestCase):
    def test_platforms_and_shipped_wheels(self):
        installer = LocalOCRInstaller(ROOT, ROOT)
        frozen = json.loads(installer.manifest_path.read_bytes())
        legacy = {
            "linux-x86_64": "e885fbe20300ada0bf7cadc6fdc12caf15e0e08b6926c4d3d35f970ed554c933",
            "windows-x86_64": "d945826558f63a2bec9623f407208435bd5f3c0b50e7e141899678d0b8632681",
        }
        pins = {e["name"]: e["version"] for e in frozen["dependencies"]}
        common = [e for e in frozen["dependencies"] if e["filename"].endswith("-none-any.whl")]
        for key, system, machine, tags in (
            ("windows-x86_64", "Windows", "AMD64", ["win_amd64"]),
            ("windows-x86_64", "Windows", "x86_64", ["win_amd64"]),
            ("linux-x86_64", "Linux", "x86_64", linux_tags("x86_64")),
            ("linux-arm64", "Linux", "aarch64", linux_tags("aarch64")),
            ("linux-arm64", "Linux", "ARM64", linux_tags("aarch64")),
            ("darwin-arm64", "Darwin", "arm64", DARWIN_TAGS),
        ):
            with self.subTest(key=key, machine=machine), simulated_host(system, machine, tags):
                self.assertTrue(installer._supported())
                manifest, files, digest = installer._manifest()
                selected = frozen if key == "linux-x86_64" else frozen["additional_platforms"][key]
                wheels = [entry for kind, entry in files if kind == "dependencies"]
                models = [entry for kind, entry in files if kind == "models"]
                self.assertEqual(manifest["platform"], selected["platform"])
                self.assertEqual(wheels, selected["dependencies"])
                self.assertEqual(len(wheels), 25)
                self.assertEqual({e["name"]: e["version"] for e in wheels}, pins)
                self.assertEqual(
                    [e for e in wheels if e["filename"].endswith("-none-any.whl")], common
                )
                self.assertEqual(len(common), 16)
                for entry in wheels:
                    filename = entry["filename"]
                    self.assertFalse(
                        parse_wheel_filename(filename)[3].isdisjoint(install._host_tags())
                    )
                    url = urlsplit(entry["url"])
                    self.assertEqual((url.scheme, url.netloc), ("https", "files.pythonhosted.org"))
                    self.assertEqual(url.path.rsplit("/", 1)[1], filename)
                    self.assertRegex(entry["sha256"], r"^[a-f0-9]{64}$")
                    self.assertGreater(entry["bytes"], 0)
                    self.assertEqual(entry["metadata_source"], locker.metadata_source(entry))
                self.assertEqual(models, frozen["models"])
                self.assertEqual(len(models), 3)
                self.assertEqual({e["filename"]: e["sha256"] for e in models}, ocr.MODEL_HASHES)
                if key in legacy:
                    self.assertEqual(digest, legacy[key])
                if key == "darwin-arm64":
                    self.assertEqual(
                        {e["name"] for e in wheels if "universal2" in e["filename"]},
                        {"charset-normalizer", "protobuf", "pyclipper"},
                    )

    def test_health_checks_all_platform_counts(self):
        path = ROOT / "core/data/local_ocr_assets.json"
        meta = data_registry.REGISTRY[path.name]
        for key in (*install.PLATFORMS, "models"):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                frozen = json.loads(path.read_bytes())
                copy = Path(directory) / path.name
                if key == "models":
                    frozen["models"].pop()
                else:
                    install.platform_assets(frozen, key)["dependencies"].pop()
                copy.write_text(json.dumps(frozen))
                self.assertIn("error", data_registry._fields(copy, meta))

    def test_lock_rejects_incompatible_or_withdrawn_candidates_and_ranks_native_tags(self):
        frozen = json.loads((ROOT / "core/data/local_ocr_assets.json").read_bytes())
        pin = next(p for p in frozen["dependencies"] if p["name"] == "numpy")

        def row(tag):
            filename = f"numpy-{pin['version']}-{tag}.whl"
            return {
                "filename": filename,
                "packagetype": "bdist_wheel",
                "yanked": False,
                "requires_python": ">=3.12",
                "size": 8,
                "digests": {"sha256": "a" * 64},
                "url": "https://files.pythonhosted.org/packages/" + filename,
            }

        best = row("cp312-cp312-macosx_14_0_arm64")
        wrong = [
            row("cp312-cp312-macosx_15_0_arm64"),
            row("cp311-cp311-macosx_14_0_arm64"),
            row("cp312-cp312-macosx_14_0_x86_64"),
            row("cp311-abi3-macosx_14_0_arm64"),
            {**best, "packagetype": "sdist"},
            {**best, "yanked": True},
            {**best, "requires_python": ">=3.13"},
        ]
        key = "darwin-arm64"
        with self.assertRaisesRegex(ValueError, "numpy=="):
            locker.select_wheel(pin, {"urls": wrong}, key)
        for rows in (
            [*wrong, best, row("cp312-cp312-macosx_11_0_arm64")],
            [row("cp37-abi3-macosx_14_0_arm64"), best],
        ):
            entry = locker.select_wheel(pin, {"urls": rows}, key)
            self.assertEqual(entry["filename"], best["filename"])
            self.assertEqual(entry["sha256"], best["digests"]["sha256"])

    def test_release_preflight_rejects_wrong_metadata_for_the_exact_windows_wheel(self):
        manifest = json.loads(locker.MANIFEST.read_bytes())
        releases = {}
        for key in install.PLATFORMS:
            for entry in install.platform_assets(manifest, key)["dependencies"]:
                releases.setdefault(entry["metadata_source"], {})[entry["filename"]] = {
                    "filename": entry["filename"],
                    "packagetype": "bdist_wheel",
                    "yanked": False,
                    "size": entry["bytes"],
                    "digests": {"sha256": entry["sha256"]},
                    "url": entry["url"],
                }
        windows = manifest["additional_platforms"]["windows-x86_64"]["dependencies"]
        pin = next(e for e in windows if e["name"] == "numpy")
        linux = next(e for e in manifest["dependencies"] if e["name"] == "numpy")
        requests = []

        def respond(request):
            self.assertEqual(request.url.host, "pypi.org")
            requests.append(str(request.url))
            return httpx.Response(200, json={"urls": list(releases[str(request.url)].values())})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(locker.check_frozen_wheels(manifest, client), 100)
            self.assertEqual(len(requests), 25)
            for field, wrong in (
                ("bytes", linux["bytes"]),
                ("sha256", linux["sha256"]),
                ("url", pin["url"].replace("/packages/", "/packages/wrong/")),
            ):
                with self.subTest(field=field), patch.dict(pin, {field: wrong}):
                    with self.assertRaisesRegex(ValueError, f"windows-x86_64 .*{field}"):
                        locker.check_frozen_wheels(manifest, client)
            releases[pin["metadata_source"]].pop(pin["filename"])
            with self.assertRaisesRegex(ValueError, "windows-x86_64 .*匹配数 0"):
                locker.check_frozen_wheels(manifest, client)

    def test_lock_verifies_actual_response_bytes_and_digest(self):
        content = b"wheel"
        entry = {
            "filename": "example.whl",
            "url": "https://files.pythonhosted.org/example.whl",
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
        for body in (content, content[:-1], content + b"!", b"other"):
            with (
                self.subTest(body=body),
                httpx.Client(
                    transport=httpx.MockTransport(lambda _: httpx.Response(200, content=body))
                ) as client,
            ):
                if body == content:
                    locker.verify_download(client, entry)
                else:
                    with self.assertRaises(ValueError):
                        locker.verify_download(client, entry)


class UnsupportedHostTests(unittest.IsolatedAsyncioTestCase):
    async def test_unsupported_platform_has_no_download_or_subprocess(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        installer = LocalOCRInstaller(Path(directory.name), ROOT)
        for system, machine, tags, overrides, reason in (
            ("Darwin", "x86_64", ["macosx_14_0_x86_64"], {}, "Rosetta"),
            ("Darwin", "arm64", tuple(mac_platforms((13, 0), "arm64")), {}, "macOS 14"),
            ("Linux", "aarch64", linux_tags("aarch64", 27), {}, "glibc"),
            ("Linux", "aarch64", ["musllinux_1_2_aarch64"], {}, "musl"),
            ("Linux", "x86_64", ["musllinux_1_2_x86_64"], {}, "musl"),
            ("Windows", "ARM64", ["win_arm64"], {}, "x86_64"),
            ("Linux", "x86_64", linux_tags("x86_64"), {"bits": 32}, "64 位"),
            ("Linux", "x86_64", linux_tags("x86_64"), {"implementation": "PyPy"}, "CPython"),
            ("Linux", "x86_64", linux_tags("x86_64"), {"version": (3, 13)}, "3.12"),
        ):
            with (
                self.subTest(system=system, machine=machine, overrides=overrides, reason=reason),
                simulated_host(system, machine, tags, **overrides),
                patch.object(installer, "_run", new_callable=AsyncMock) as run,
            ):
                self.assertFalse(installer._supported())
                out = await installer.start(True, expected_job_id=installer.status()["job_id"])
                self.assertFalse(out["accepted"])
                self.assertEqual(out["state"], "unsupported")
                self.assertIn(reason, out["diagnostic"])
                self.assertIsNone(installer._task)
                self.assertFalse(installer.root.exists())
                run.assert_not_awaited()


class InstallerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.plugin = self.base / "plugin"
        (self.plugin / "core" / "data").mkdir(parents=True)
        self.installer = LocalOCRInstaller(self.base / "data", self.plugin)
        self.addAsyncCleanup(self.installer.close)
        self.payloads = {
            "demo-1.0-py3-none-any.whl": b"frozen wheel",
            "model.onnx": b"frozen model",
        }
        self.manifest = {
            "platform": {"system": "Linux", "machine": "x86_64", "python": "3.12"},
            "dependencies": [
                {
                    "name": "demo",
                    "version": "1.0",
                    "filename": "demo-1.0-py3-none-any.whl",
                    "url": "https://files.pythonhosted.org/packages/demo-1.0-py3-none-any.whl",
                }
            ],
            "models": [
                {
                    "filename": "model.onnx",
                    "url": "https://www.modelscope.cn/models/fixed/model.onnx",
                }
            ],
        }
        for kind in ("dependencies", "models"):
            for entry in self.manifest[kind]:
                entry["bytes"] = len(self.payloads[entry["filename"]])
                entry["sha256"] = hashlib.sha256(self.payloads[entry["filename"]]).hexdigest()
        self.save_manifest()
        for stub in (
            patch.object(install, "_supported_platform", return_value="linux-x86_64"),
            patch.object(install, "_host_tags", return_value={install.PURE_WHEEL}),
            patch.object(install, "WHEEL_COUNT", 1),
            patch.object(
                install, "MODEL_HASHES", {"model.onnx": self.manifest["models"][0]["sha256"]}
            ),
        ):
            stub.start()
            self.addCleanup(stub.stop)
        self.commands = []

    async def start_current(self):
        return await self.installer.start(True, expected_job_id=self.installer.status()["job_id"])

    async def test_job_id_status_unconfirmed_and_closed_are_side_effect_free(self):
        job = self.installer.status()["job_id"]
        self.assertRegex(job, r"^[0-9a-f]{32}$")
        other = LocalOCRInstaller(self.base / "other", self.plugin)
        self.assertNotEqual(job, other.status()["job_id"])
        with (
            patch.object(self.installer, "_manifest", side_effect=AssertionError("不得读清单")),
            patch(
                "core.local_ocr_install.httpx.AsyncClient", side_effect=AssertionError("不得联网")
            ),
            patch("asyncio.create_subprocess_exec", side_effect=AssertionError("不得安装")),
        ):
            for _ in range(3):
                self.assertEqual(self.installer.status()["job_id"], job)
            out = await self.installer.start(False, expected_job_id="stale")
            self.assertEqual(out["reason"], "confirmation_required")
            await self.installer.close()
            self.assertEqual((await self.installer.start(True))["reason"], "closed")
            self.assertEqual(self.installer.status()["job_id"], job)
        self.assertFalse(self.installer.root.exists())

    async def test_job_conflict_rejects_missing_invalid_and_stale_without_work(self):
        before = self.installer.status()
        with (
            patch.object(
                install, "_supported_platform", side_effect=AssertionError("不得检查安装")
            ),
            patch.object(self.installer, "_manifest", side_effect=AssertionError("不得读清单")),
            patch("asyncio.create_task", side_effect=AssertionError("不得排队")),
        ):
            for kwargs in (
                {},
                *({"expected_job_id": value} for value in (None, 1, True, [], {}, "", "0" * 32)),
            ):
                out = await self.installer.start(True, **kwargs)
                self.assertEqual(out, {**before, "accepted": False, "reason": "job_conflict"})
        self.assertFalse(self.installer.root.exists())

    async def test_same_observed_id_cannot_restart_after_instant_completion(self):
        observed = self.installer.status()["job_id"]

        async def instant(*args):
            self.installer._job.update(state="succeeded", progress=100)

        with patch.object(self.installer, "_run", side_effect=instant) as run:
            first = await self.installer.start(True, expected_job_id=observed)
            self.assertTrue(first["accepted"])
            self.assertNotEqual(first["job_id"], observed)
            await self.installer._task
            second = await self.installer.start(True, expected_job_id=observed)
            self.assertEqual(second["reason"], "job_conflict")
            self.assertEqual(second["job_id"], first["job_id"])
            run.assert_awaited_once()
            third = await self.installer.start(True, expected_job_id=first["job_id"])
            self.assertTrue(third["accepted"])
            self.assertNotEqual(third["job_id"], first["job_id"])
            await self.installer._task

    async def test_busy_keeps_current_id_and_old_id_conflicts(self):
        observed = self.installer.status()["job_id"]
        with patch.object(
            self.installer, "_run", side_effect=lambda *args, **kwargs: asyncio.sleep(100)
        ):
            first = await self.installer.start(True, expected_job_id=observed)
            current = first["job_id"]
            busy = await self.installer.start(True, expected_job_id=current)
            self.assertEqual(busy["reason"], "busy")
            stale = await self.installer.start(True, expected_job_id=observed)
            self.assertEqual(stale["reason"], "job_conflict")
            self.assertEqual(self.installer.status()["job_id"], current)
            await self.installer.close()
            self.assertEqual(self.installer.status()["job_id"], current)

    async def test_rejected_attempt_allocates_new_id_without_rewriting_previous_job(self):
        await self.complete_cached()
        previous = dict(self.installer._job)
        with patch.object(
            install, "_supported_platform", side_effect=install.UnsupportedPlatform("宿主不支持")
        ):
            out = await self.installer.start(True, expected_job_id=previous["job_id"])
        self.assertEqual(out["reason"], "unsupported")
        self.assertFalse(out["accepted"])
        self.assertNotEqual(out["job_id"], previous["job_id"])
        self.assertEqual(previous["state"], "succeeded")
        with patch.object(self.installer, "_manifest", side_effect=ValueError("坏清单")):
            failed = await self.installer.start(True, expected_job_id=out["job_id"])
        self.assertEqual(failed["reason"], "invalid_manifest")
        self.assertFalse(failed["accepted"])
        self.assertNotEqual(failed["job_id"], out["job_id"])

    async def test_real_run_progress_success_failure_and_cancel_keep_id(self):
        states = []

        async def asset(*args, **kwargs):
            states.append(self.installer.status())

        async def command(args):
            states.append(self.installer.status())
            return await self.command(args)

        with (
            patch.object(self.installer, "_asset", side_effect=asset),
            patch.object(self.installer, "_command", side_effect=command),
        ):
            out = await self.start_current()
            await self.installer._task
        states.append(self.installer.status())
        self.assertEqual(
            {s["state"] for s in states},
            {"downloading", "creating_venv", "installing", "succeeded"},
        )
        self.assertEqual({s["job_id"] for s in states}, {out["job_id"]})
        with patch.object(self.installer, "_asset", side_effect=ValueError("失败桩")):
            failed = await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")
        self.assertEqual(self.installer.status()["job_id"], failed["job_id"])
        with patch.object(
            self.installer, "_asset", side_effect=lambda *args, **kwargs: asyncio.sleep(100)
        ):
            cancelled = await self.start_current()
            await self.installer.close()
        self.assertEqual(self.installer.status()["state"], "cancelled")
        self.assertEqual(self.installer.status()["job_id"], cancelled["job_id"])

    def save_manifest(self):
        self.installer.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def cached(self):
        for kind, directory in (
            ("dependencies", self.installer.wheels),
            ("models", self.installer.models),
        ):
            directory.mkdir(parents=True, exist_ok=True)
            for entry in self.manifest[kind]:
                (directory / entry["filename"]).write_bytes(self.payloads[entry["filename"]])

    async def command(self, args):
        self.commands.append(list(map(str, args)))
        return json.dumps({"demo": "1.0"}) if "-c" in args else ""

    async def complete_cached(self):
        self.cached()
        with (
            patch.object(self.installer, "_command", side_effect=self.command),
            patch.object(
                httpx.AsyncClient, "stream", side_effect=AssertionError("缓存命中不得下载")
            ),
        ):
            response = await self.start_current()
            self.assertTrue(response["accepted"])
            await self.installer._task

    async def test_construction_status_and_unconfirmed_start_have_no_side_effect(self):
        with (
            patch(
                "core.local_ocr_install.httpx.AsyncClient", side_effect=AssertionError("不能下载")
            ),
            patch("asyncio.create_subprocess_exec", side_effect=AssertionError("不能安装")),
        ):
            self.assertEqual(self.installer.status()["state"], "idle")
            self.assertFalse((await self.installer.start(False))["accepted"])
            self.assertFalse((await self.installer.start(1))["accepted"])
            self.assertFalse(self.installer.root.exists())

    async def test_cached_install_is_venv_only_and_never_enables(self):
        await self.complete_cached()
        status = self.installer.status()
        self.assertEqual(status["state"], "succeeded")
        self.assertEqual(
            status["recommended_python"], str(install._venv_python(self.installer.runtime))
        )
        self.assertEqual(
            self.commands[0],
            [sys.executable, "-I", "-B", "-m", "venv", str(self.installer.runtime)],
        )
        pip = self.commands[1]
        self.assertEqual(pip[0], status["recommended_python"])
        for flag in ("--no-index", "--no-deps", "--only-binary=:all:"):
            self.assertIn(flag, pip)
        self.assertIn(
            str(self.installer.wheels / self.manifest["dependencies"][0]["filename"]), pip
        )
        self.assertFalse(
            any("enabled" in p.name or "config" in p.name for p in self.base.rglob("*"))
        )

    async def test_windows_runtime_uses_same_interpreter_for_install_check_and_readiness(self):
        self.manifest["additional_platforms"] = {
            "windows-x86_64": {
                "platform": {"system": "Windows", "machine": "AMD64", "python": "3.12"},
                "dependencies": self.manifest["dependencies"],
            }
        }
        self.save_manifest()
        with (
            patch.object(install, "_supported_platform", return_value="windows-x86_64"),
            patch.object(install, "os", wraps=os) as win_os,
        ):
            win_os.name = "nt"
            runtime = PureWindowsPath("C:/OCR data/runtime")
            self.assertEqual(install._venv_python(runtime), runtime / "Scripts" / "python.exe")
            await self.complete_cached()
            settings = self.installer.settings()
            python = str(self.installer.runtime / "Scripts" / "python.exe")
            self.assertEqual(self.installer.status()["recommended_python"], python)
            self.assertEqual(settings["python"], python)
            _, pip, probe = self.commands
            self.assertEqual((pip[0], probe[0]), (python, python))
            self.assertEqual(pip[pip.index("--find-links") + 1], str(self.installer.wheels))
            self.assertTrue(self.installer.readiness(settings)["managed"])

    async def test_windows_subprocess_flags_and_stop_without_posix_signals(self):
        process = Mock(
            pid=12345, returncode=None, wait=AsyncMock(side_effect=[asyncio.TimeoutError, 0])
        )
        process.stdout.read = AsyncMock(return_value=b"")
        with (
            patch.object(ocr, "os", wraps=os) as win_os,
            patch.object(install, "os", win_os),
            patch.object(ocr, "signal", object()),
            patch.object(ocr.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
            patch.object(ocr.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, create=True),
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as spawn,
        ):
            win_os.name = "nt"
            win_os.killpg = Mock(side_effect=AssertionError("Windows 不使用进程组信号"))
            await self.installer._stop(process)
            process.terminate.assert_called_once_with()
            process.kill.assert_called_once_with()
            process.returncode = 0
            process.wait = AsyncMock(return_value=0)
            spawn.return_value = process
            await self.installer._command(["python.exe", "-m", "pip"])
            self.assertEqual(spawn.call_args.kwargs["creationflags"], 0x08000200)
            self.assertNotIn("start_new_session", spawn.call_args.kwargs)

    async def test_successful_owned_runtime_reuses_after_version_check(self):
        await self.complete_cached()
        self.commands.clear()
        with patch.object(self.installer, "_command", side_effect=self.command):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "succeeded")
        self.assertEqual(len(self.commands), 1)
        self.assertIn("-c", self.commands[0])

    async def test_successful_runtime_is_reusable_by_new_instance_after_reload(self):
        await self.complete_cached()
        await self.installer.close()
        reloaded = LocalOCRInstaller(self.base / "data", self.plugin)
        self.addAsyncCleanup(reloaded.close)
        self.assertEqual(reloaded.status()["state"], "idle")
        self.assertNotEqual(reloaded.status()["job_id"], self.installer.status()["job_id"])
        self.commands.clear()
        with patch.object(reloaded, "_command", side_effect=self.command):
            await reloaded.start(True, expected_job_id=reloaded.status()["job_id"])
            await reloaded._task
        self.assertEqual(reloaded.status()["state"], "succeeded")
        self.assertEqual(len(self.commands), 1)
        self.assertIn("-c", self.commands[0])

    async def test_request_cancellation_does_not_cancel_background_install(self):
        started, release, response_sent = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def blocked(*args, **kwargs):
            started.set()
            await release.wait()

        async def request():
            response = await self.start_current()
            self.assertTrue(response["accepted"])
            response_sent.set()
            await asyncio.Future()

        with (
            patch.object(self.installer, "_asset", side_effect=blocked),
            patch.object(self.installer, "_runtime", new_callable=AsyncMock) as runtime,
        ):
            caller = asyncio.create_task(request())
            await response_sent.wait()
            await started.wait()
            caller.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await caller
            self.assertFalse(self.installer._task.done())
            release.set()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "succeeded")
        runtime.assert_awaited_once()

    async def test_existing_unowned_runtime_is_never_overwritten(self):
        self.cached()
        self.installer.runtime.mkdir()
        sentinel = self.installer.runtime / "user.txt"
        sentinel.write_text("用户环境")
        with patch.object(self.installer, "_command", side_effect=AssertionError("不应执行")):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")
        self.assertEqual(sentinel.read_text(), "用户环境")
        self.assertFalse((self.installer.runtime / MARKER).exists())

    async def test_bad_cache_sha_fails_before_install_and_preserves_file(self):
        self.cached()
        wheel = self.installer.wheels / self.manifest["dependencies"][0]["filename"]
        wheel.write_bytes(b"wrong")
        with patch.object(self.installer, "_command", side_effect=AssertionError("不得安装")):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")
        self.assertIn("SHA256", self.installer.status()["message"])
        self.assertEqual(wheel.read_bytes(), b"wrong")

    async def test_busy_and_close_cancel_inflight_job(self):
        entered = asyncio.Event()

        async def blocked(*args, **kwargs):
            entered.set()
            await asyncio.Future()

        with patch.object(self.installer, "_asset", side_effect=blocked):
            await self.start_current()
            await entered.wait()
            self.assertEqual((await self.start_current())["reason"], "busy")
            await self.installer.close()
        self.assertEqual(self.installer.status()["state"], "cancelled")
        self.assertFalse(self.installer.status()["running"])
        self.assertEqual((await self.start_current())["reason"], "closed")

    async def test_close_before_background_first_step_sets_cancelled(self):
        await self.start_current()
        await self.installer.close()
        self.assertEqual(self.installer.status()["state"], "cancelled")
        self.assertFalse(self.installer.status()["running"])

    async def test_untrusted_manifest_url_rejected_before_job(self):
        self.manifest["models"][0]["url"] = "https://evil.example/model.onnx"
        self.save_manifest()
        out = await self.start_current()
        self.assertFalse(out["accepted"])
        self.assertEqual(out["state"], "failed")
        self.assertFalse(self.installer.root.exists())

    def test_manifest_rejects_wrong_architecture_abi_or_platform_floor(self):
        wheel = self.manifest["dependencies"][0]
        for key, system, arch, tags, invalid in (
            (
                "windows-x86_64",
                "Windows",
                "AMD64",
                ["win_amd64"],
                [
                    "cp312-cp312-manylinux_2_28_x86_64",
                    "cp312-cp312-win_arm64",
                    "cp311-cp311-win_amd64",
                ],
            ),
            (
                "darwin-arm64",
                "Darwin",
                "arm64",
                DARWIN_TAGS,
                [
                    "cp312-cp312-macosx_14_0_x86_64",
                    "cp311-cp311-macosx_14_0_arm64",
                    "cp312-cp312-macosx_15_0_arm64",
                ],
            ),
            (
                "linux-arm64",
                "Linux",
                "aarch64",
                linux_tags("aarch64"),
                [
                    "cp312-cp312-manylinux_2_28_x86_64",
                    "cp311-cp311-manylinux_2_28_aarch64",
                    "cp312-cp312-manylinux_2_29_aarch64",
                    "cp312-cp312-musllinux_1_2_aarch64",
                ],
            ),
        ):
            alternative = {"platform": {"system": system, "machine": arch, "python": "3.12"}}
            self.manifest["additional_platforms"] = {key: alternative}
            for tag in [*invalid, None]:
                with (
                    self.subTest(key=key, tag=tag),
                    simulated_host(system, arch, tags),
                    patch.object(install, "_supported_platform", return_value=key),
                ):
                    name = f"demo-1.0-{tag}.whl"
                    alternative["dependencies"] = (
                        [
                            {
                                **wheel,
                                "filename": name,
                                "url": "https://files.pythonhosted.org/" + name,
                            }
                        ]
                        if tag
                        else []
                    )
                    self.save_manifest()
                    with self.assertRaises(ValueError):
                        self.installer._manifest()

    async def test_bytes_and_digest_are_independent_for_cache_and_download(self):
        self.cached()
        for kind, directory in (
            ("dependencies", self.installer.wheels),
            ("models", self.installer.models),
        ):
            entry = self.manifest[kind][0]
            target = directory / entry["filename"]
            content = target.read_bytes()
            for bad_entry, reason in (
                ({**entry, "bytes": len(content) + 1}, "字节数"),
                ({**entry, "bytes": len(content) - 1}, "字节数"),
                ({**entry, "sha256": "f" * 64}, "SHA256"),
            ):
                with self.subTest(kind=kind, reason=reason):
                    requests = []

                    def respond(request):
                        requests.append(request)
                        return httpx.Response(200, content=content)

                    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                        with self.assertRaisesRegex(ValueError, reason):
                            await self.installer._asset(client, kind, bad_entry)
                        self.assertFalse(requests)
                        with self.assertRaisesRegex(ValueError, reason):
                            await self.installer._asset(client, kind, bad_entry, repair=True)
                        self.assertEqual(len(requests), 1)
                    self.assertEqual(target.read_bytes(), content)
                    self.assertFalse(list(directory.glob(".*.part")))

    async def test_download_only_frozen_url_then_checks_sha(self):
        _, files, _ = self.installer._manifest()
        kind, entry = files[0]
        seen = []

        def respond(request):
            seen.append(str(request.url))
            return httpx.Response(200, content=self.payloads[entry["filename"]])

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await self.installer._asset(client, kind, entry)
        self.assertEqual(seen, [entry["url"]])
        self.assertEqual(
            (self.installer.wheels / entry["filename"]).read_bytes(),
            self.payloads[entry["filename"]],
        )
        self.assertEqual(list(self.installer.wheels.glob("*.part")), [])

    async def test_repair_only_replaces_corrupt_cache_after_verification(self):
        self.cached()
        _, files, _ = self.installer._manifest()
        kind, entry = files[0]
        target = self.installer.wheels / entry["filename"]
        target.write_bytes(b"old")
        for content in (b"wrong", self.payloads[entry["filename"]]):
            transport = httpx.MockTransport(lambda _: httpx.Response(200, content=content))
            async with httpx.AsyncClient(transport=transport) as client:
                if content == b"wrong":
                    with self.assertRaises(ValueError):
                        await self.installer._asset(client, kind, entry, repair=True)
                    self.assertEqual(target.read_bytes(), b"old")
                else:
                    await self.installer._asset(client, kind, entry, repair=True)
                    self.assertEqual(target.read_bytes(), content)

    async def test_force_redeploy_protects_unmanaged_runtime(self):
        self.cached()
        self.installer.runtime.mkdir()
        sentinel = self.installer.runtime / "user.txt"
        sentinel.write_text("保留")
        with patch.object(self.installer, "_command", new=AsyncMock()) as command:
            await self.installer.start(
                True, expected_job_id=self.installer.status()["job_id"], force=True
            )
            await self.installer._task
        command.assert_not_awaited()
        self.assertEqual(self.installer.status()["state"], "failed")
        self.assertEqual(sentinel.read_text(), "保留")

    async def test_bad_download_sha_and_cross_origin_redirect_leave_no_target(self):
        _, files, _ = self.installer._manifest()
        kind, entry = files[0]
        for response in (
            httpx.Response(200, content=b"wrong"),
            httpx.Response(302, headers={"location": "https://pypi.org/other.whl"}),
        ):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _: response)
            ) as client:
                with self.assertRaises(ValueError):
                    await self.installer._asset(client, kind, entry)
            self.assertFalse((self.installer.wheels / entry["filename"]).exists())
            self.assertFalse(any(self.installer.wheels.iterdir()))

    async def test_modelscope_precise_cdn_redirect_downloads_and_requires_full_sha(self):
        entry = self.manifest["models"][0]
        # 形态来自首尔实际302：精确CDN、对象路径及临时签名查询参数。
        cdn = (
            "https://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/e4/7a/"
            "cedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c"
            "?filename=model.onnx&namespace=RapidAI&repository=RapidOCR"
            "&revision=v3.10.0&tag=model&auth_key=fixture-signature"
        )
        for body, valid in ((b"broken model", False), (self.payloads[entry["filename"]], True)):
            with self.subTest(valid_sha=valid):
                seen = []

                def respond(request):
                    seen.append(str(request.url))
                    if len(seen) == 1:
                        return httpx.Response(302, headers={"location": cdn})
                    return httpx.Response(200, content=body)

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    if valid:
                        await self.installer._asset(client, "models", entry)
                    else:
                        with self.assertRaisesRegex(ValueError, "SHA256"):
                            await self.installer._asset(client, "models", entry)
                self.assertEqual(seen, [entry["url"], cdn])
                target = self.installer.models / entry["filename"]
                self.assertEqual(target.exists(), valid)
                if valid:
                    self.assertEqual(target.read_bytes(), body)
                self.assertFalse(list(self.installer.models.glob(".*.part")))

    async def test_cdn_exception_rejects_other_origins_paths_and_protocols(self):
        model = self.manifest["models"][0]
        wheel = self.manifest["dependencies"][0]
        permitted = "https://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/e4/7a/object"
        cases = [
            ("dependencies", wheel, permitted),
            ("models", {**model, "url": "https://files.pythonhosted.org/model.onnx"}, permitted),
            ("models", model, "https://cdn-lfs-cn-2.modelscope.cn/prod/lfs-objects/object"),
            ("models", model, "https://evil.modelscope.cn/prod/lfs-objects/object"),
            (
                "models",
                model,
                "https://cdn-lfs-cn-1.modelscope.cn.evil.example/prod/lfs-objects/object",
            ),
            ("models", model, "http://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/object"),
            ("models", model, "https://cdn-lfs-cn-1.modelscope.cn:8443/prod/lfs-objects/object"),
            ("models", model, "https://u:p@cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/object"),
            ("models", model, "https://@cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/object"),
            ("models", model, permitted + "#fragment"),
            ("models", model, "https://cdn-lfs-cn-1.modelscope.cn/other/object"),
            ("models", model, "https://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects-evil/object"),
            ("models", model, "https://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/"),
            ("models", model, "https://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/%2e%2e/other"),
        ]
        for kind, entry, target in cases:
            with self.subTest(kind=kind, source=entry["url"], target=target):
                seen = []

                def respond(request):
                    seen.append(str(request.url))
                    return httpx.Response(302, headers={"location": target})

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    with self.assertRaisesRegex(ValueError, "重定向"):
                        await self.installer._asset(client, kind, entry)
                self.assertEqual(seen, [entry["url"]])
                directory = (
                    self.installer.wheels if kind == "dependencies" else self.installer.models
                )
                self.assertFalse(any(directory.iterdir()))
        # CDN不能成为新的冻结入口，初始URL白名单没有扩大。
        with self.assertRaises(ValueError):
            _official_url(permitted)

    async def test_same_origin_wheel_redirect_still_allowed_and_cdn_cannot_chain_elsewhere(self):
        entry = self.manifest["dependencies"][0]
        seen = []

        def wheel_response(request):
            seen.append(str(request.url))
            return (
                httpx.Response(302, headers={"location": "/packages/fixed.whl"})
                if len(seen) == 1
                else httpx.Response(200, content=self.payloads[entry["filename"]])
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(wheel_response)) as client:
            await self.installer._asset(client, "dependencies", entry)
        self.assertEqual(seen, [entry["url"], "https://files.pythonhosted.org/packages/fixed.whl"])
        model = self.manifest["models"][0]
        cdn = "https://cdn-lfs-cn-1.modelscope.cn/prod/lfs-objects/e4/7a/object"
        for target in (
            "https://pypi.org/model.onnx",
            "https://cdn-lfs-cn-2.modelscope.cn/prod/lfs-objects/object",
            model["url"],
        ):
            with self.subTest(next_target=target):
                seen = []

                def model_response(request):
                    seen.append(str(request.url))
                    return httpx.Response(
                        302, headers={"location": cdn if len(seen) == 1 else target}
                    )

                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(model_response)
                ) as client:
                    with self.assertRaisesRegex(ValueError, "重定向"):
                        await self.installer._asset(client, "models", model)
                self.assertEqual(seen, [model["url"], cdn])
                self.assertFalse(any(self.installer.models.iterdir()))

    async def test_download_size_limit_leaves_no_partial_file(self):
        _, files, _ = self.installer._manifest()
        kind, entry = files[0]
        with patch("core.local_ocr_install.MAX_ASSET_BYTES", 3):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"oversized"))
            ) as client:
                with self.assertRaises(ValueError):
                    await self.installer._asset(client, kind, entry)
        self.assertFalse(any(self.installer.wheels.iterdir()))

    async def test_cancelling_download_closes_response_and_removes_own_partial(self):
        _, files, _ = self.installer._manifest()
        kind, entry = files[0]
        entered = asyncio.Event()

        class BlockedBody(httpx.AsyncByteStream):
            closed = False

            async def __aiter__(self):
                yield b"first"
                entered.set()
                await asyncio.Future()

            async def aclose(self):
                self.closed = True

        body = BlockedBody()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=body))
        ) as client:
            task = asyncio.create_task(self.installer._asset(client, kind, entry))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(body.closed)
        self.assertFalse(any(self.installer.wheels.iterdir()))

    async def test_install_failure_keeps_only_its_owned_diagnostics(self):
        self.cached()
        with patch.object(self.installer, "_command", side_effect=ValueError("ensurepip 不可用")):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")
        marker = json.loads((self.installer.runtime / MARKER).read_text())
        self.assertEqual(marker["state"], "failed")
        with patch.object(
            self.installer, "_command", side_effect=AssertionError("不能覆盖失败目录")
        ):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")

    async def test_version_mismatch_in_owned_runtime_is_not_reused(self):
        await self.complete_cached()
        with patch.object(self.installer, "_command", return_value='{"demo":"0.9"}'):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")
        self.assertIn("实际依赖版本", self.installer.status()["message"])

    async def test_install_timeout_becomes_visible_failure(self):
        self.cached()
        with patch.object(self.installer, "_runtime", side_effect=asyncio.TimeoutError("安装超时")):
            await self.start_current()
            await self.installer._task
        self.assertEqual(self.installer.status()["state"], "failed")
        self.assertIn("超时", self.installer.status()["message"])

    async def test_python310_compatible_wait_for_preserves_90_300_900_limits(self):
        manifest, files, digest = self.installer._manifest()
        kind, entry = files[0]
        with (
            patch("core.local_ocr_install.asyncio.wait_for", wraps=asyncio.wait_for) as wait,
            patch(
                "core.local_ocr_install.asyncio.timeout",
                side_effect=AssertionError("3.10没有此API"),
                create=True,
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _: httpx.Response(200, content=self.payloads[entry["filename"]])
                )
            ) as client:
                await self.installer._asset(client, kind, entry)
            with (
                patch.object(self.installer, "_asset", new_callable=AsyncMock),
                patch.object(self.installer, "_runtime", new_callable=AsyncMock),
            ):
                await self.installer._run(manifest, files, digest)
        self.assertEqual([call.args[1] for call in wait.call_args_list], [90, 900, 300])
        self.assertEqual(self.installer.status()["state"], "succeeded")

    async def test_command_cancellation_terminates_and_waits_for_owned_process(self):
        process = AsyncMock()
        process.returncode = None
        process.terminate = unittest.mock.Mock()
        process.kill = unittest.mock.Mock()
        entered = asyncio.Event()

        async def read(_):
            entered.set()
            await asyncio.Future()

        process.stdout.read.side_effect = read
        process.wait.return_value = 0
        with patch("asyncio.create_subprocess_exec", return_value=process) as spawn:
            task = asyncio.create_task(self.installer._command(["dedicated-python", "-m", "pip"]))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        process.terminate.assert_called_once()
        process.wait.assert_awaited()
        environment = spawn.call_args.kwargs["env"]
        self.assertEqual(environment["PIP_NO_INDEX"], "1")
        self.assertEqual(environment["PIP_CONFIG_FILE"], sys.modules["os"].devnull)
        self.assertNotIn("PYTHONPATH", environment)
        for key, value in install._subprocess_kwargs().items():
            self.assertEqual(spawn.call_args.kwargs[key], value)

    @unittest.skipUnless(os.name == "posix", "仅 POSIX 提供进程组信号")
    async def test_process_group_cleanup_kills_descendants_after_parent_exit(self):
        process = AsyncMock()
        process.pid = 12345
        process.returncode = 0
        process.wait.return_value = 0
        with patch("core.local_ocr_install.os.killpg") as kill:
            await self.installer._stop(process)
        self.assertEqual(kill.call_count, 2)
        self.assertEqual({call.args[0] for call in kill.call_args_list}, {12345})

    def test_url_whitelist_rejects_credentials_http_and_ports(self):
        for url in (
            "http://pypi.org/a",
            "https://pypi.org.evil.example/a",
            "https://u:p@pypi.org/a",
            "https://pypi.org:8443/a",
        ):
            with self.assertRaises(ValueError):
                _official_url(url)


if __name__ == "__main__":
    unittest.main(verbosity=2)
