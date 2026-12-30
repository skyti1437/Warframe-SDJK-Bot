"""本地 OCR 管理回归：临时配置与真实桩子进程，不下载、不运行推理。"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import local_ocr as ocr  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "local_ocr_worker_test", ROOT / "core/local_ocr_worker.py"
)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)

ENOUGH = {"ok": True, "ram_available_bytes": 512 * ocr.MIB, "swap_available_bytes": 2048 * ocr.MIB}
STUB = """import json,os,sys,time,signal,subprocess
from pathlib import Path
q=json.loads(sys.stdin.buffer.readline()); p=Path(q['model_dir']); mode=(p/'mode').read_text()
def publish_pid(path,pid):
 tmp=path.with_suffix('.ready'); tmp.write_text(str(pid)); os.replace(tmp,path)
if mode in ('sleep','descendant'):
 signal.signal(signal.SIGTERM,signal.SIG_IGN)
publish_pid(p/'pid',os.getpid())
if mode=='backpressure': time.sleep(30)
if mode=='pipes-first': sys.stderr.write('x'*1048576); sys.stderr.flush()
if mode=='oversize-stderr': sys.stderr.write('x'*3000000); sys.stderr.flush()
if mode=='early-error':
 print(json.dumps({'status':'local_error','code':'model_digest','message':str(p),'trace':{'image':'private-sentinel'}}))
 sys.exit(2)
raw=sys.stdin.buffer.read(); assert len(raw)==q['image_bytes']
if mode=='boundary': assert len(raw)==10*1024*1024 and raw==bytes(range(256))*40960
if mode in ('descendant','orphaned-pipe'):
 child_code="import os,signal,sys,time;from pathlib import Path;signal.signal(signal.SIGTERM,signal.SIG_IGN);p=Path(sys.argv[1]);tmp=p.with_suffix('.ready');tmp.write_text(str(os.getpid()));os.replace(tmp,p);time.sleep(30)"
 c=subprocess.Popen([sys.executable,'-c',child_code,str(p/'child_pid')])
if mode in ('sleep','descendant'):
 time.sleep(30)
if mode=='oversize': print('x'*3000000); sys.exit()
if mode=='gated-crash':
 while not (p/'release').exists(): time.sleep(.01)
 os._exit(17)
if mode=='nested-json': print('['*2000+'0'+']'*2000); sys.exit()
if mode=='invalid-json': print(str(p)+'private-sentinel'); sys.exit()
if mode=='invalid-state': print(json.dumps({'status':'ok','recognition_state':['accepted']})); sys.exit()
state=mode if mode in ('accepted','partial','rejected') else 'accepted'
print(json.dumps({'status':'ok','recognition_state':state,'structured':{'weapon':'测试'},'raw':{'rows':[]},'trace':{},'reasons':['保留原因'],'configuration_revision':99999}))
"""


def alive(pid):
    try:
        os.kill(pid, 0)
        if sys.platform.startswith("linux"):
            try:
                stat = Path(f"/proc/{pid}/stat").read_text(errors="replace")
            except FileNotFoundError:
                # 子进程可能刚退出。再次确认，避免在无 procfs 时误判活进程已回收。
                os.kill(pid, 0)
            else:
                # 进程名允许含空格和右括号。僵尸已退出，无需等待 init 收割。
                return stat.rsplit(") ", 1)[1].split()[0] != "Z"
        return True
    except ProcessLookupError:
        return False


class ProcessProbeTests(unittest.TestCase):
    def test_exit_between_probe_and_stat_read(self):
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(os, "kill", side_effect=[None, ProcessLookupError()]) as probe,
            patch.object(Path, "read_text", side_effect=FileNotFoundError),
        ):
            self.assertFalse(alive(23))
            self.assertEqual(probe.call_count, 2)

    def test_missing_procfs_does_not_hide_a_live_child(self):
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(os, "kill") as probe,
            patch.object(Path, "read_text", side_effect=FileNotFoundError),
        ):
            self.assertTrue(alive(23))
            self.assertEqual(probe.call_count, 2)

    def test_state_follows_the_complete_process_name(self):
        for state in ("Z", "S"):
            with (
                self.subTest(state=state),
                patch.object(sys, "platform", "linux"),
                patch.object(os, "kill"),
                patch.object(Path, "read_text", return_value=f"23 (stub ) worker) {state} 1"),
            ):
                self.assertEqual(alive(23), state != "Z")


class ConfigTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plugin = self.root / "plugin"
        (self.plugin / "core").mkdir(parents=True)
        (self.plugin / "core/local_ocr_worker.py").write_text(STUB)
        self.models = self.root / "models"
        self.models.mkdir()
        (self.models / "mode").write_text("accepted")
        self.manager = ocr.LocalRivenOCR(self.root / "data", self.plugin)
        self.addAsyncCleanup(self.manager.close)
        self.payload = dict(
            engine="rapidocr", python=sys.executable, model_dir=str(self.models), revision=0
        )
        self.resources = patch.object(ocr, "resource_snapshot", return_value=ENOUGH)
        self.resources.start()
        self.addCleanup(self.resources.stop)

    async def ready(self):
        await self.manager.save(self.payload)
        with patch.object(
            self.manager, "_check_settings", new=AsyncMock(return_value={"ok": True})
        ):
            await self.manager.check("rapidocr", sys.executable, str(self.models))
        await self.manager.enable(True, self.manager.status()["revision"])

    async def wait_pid(self, path=None):
        path = path or self.models / "pid"
        deadline = asyncio.get_running_loop().time() + 10
        while asyncio.get_running_loop().time() < deadline:
            try:
                pid = int(path.read_text())
                if pid > 0:
                    return pid
            except (FileNotFoundError, ValueError):
                pass
            await asyncio.sleep(0.01)
        self.fail(f"桩进程未发布可解析的正 PID：{path.name}")

    async def test_pid_handshake_rejects_empty_invalid_and_nonpositive_markers(self):
        path = self.root / "handshake-pid"
        for content in ("", "not-a-pid", "0", "-1"):
            path.write_text(content)
            task = asyncio.create_task(self.wait_pid(path))
            try:
                await asyncio.sleep(0)
                self.assertFalse(task.done())
                ready = path.with_suffix(".ready")
                ready.write_text(str(os.getpid()))
                os.replace(ready, path)
                self.assertEqual(await asyncio.wait_for(task, 10), os.getpid())
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_default_status_has_no_side_effect_or_process(self):
        with patch("asyncio.create_subprocess_exec", side_effect=AssertionError("禁止启动")):
            status = self.manager.status()
            self.assertFalse(status["enabled"])
            self.assertIsNone(status["check_ok"])
            self.assertEqual(status["revision"], 0)
            self.assertEqual((await self.manager.recognize(b"image"))["state"], "disabled")
        self.assertFalse(self.manager.path.parent.exists())

    async def test_save_cas_disable_check_and_restart_persistence(self):
        await self.ready()
        before = self.manager.status()
        self.assertTrue(before["enabled"])
        other = ocr.LocalRivenOCR(self.manager.path.parent, self.plugin)
        self.assertEqual(other.status()["revision"], before["revision"])
        with self.assertRaises(ocr.OCRConflict):
            await other.save(self.payload)
        await other.save({**self.payload, "revision": before["revision"]})
        self.assertFalse(self.manager.status()["enabled"])
        self.assertIsNone(self.manager.status()["check_ok"])
        with self.assertRaises(ValueError):
            await self.manager.enable(True, self.manager.status()["revision"])
        await other.close()

    async def test_concurrent_cas_has_one_winner(self):
        def write():
            manager = ocr.LocalRivenOCR(self.manager.path.parent, self.plugin)
            try:
                asyncio.run(manager.save(self.payload))
                return "saved"
            except ocr.OCRConflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: write(), range(2)))
        self.assertCountEqual(results, ["saved", "conflict"])
        self.assertEqual(self.manager.status()["revision"], 1)

    async def test_paths_engine_boolean_and_corrupt_config_reject(self):
        for change in (
            {"engine": "cloud"},
            {"python": "python"},
            {"model_dir": "models"},
            {"model_dir": str(self.plugin / "weights")},
        ):
            with self.assertRaises(ValueError):
                await self.manager.save({**self.payload, **change})
        await self.manager.save(self.payload)
        with self.assertRaises(ValueError):
            await self.manager.enable("false", 1)
        self.manager.path.write_text("{broken")
        self.assertFalse(self.manager.status()["ok"])
        self.assertEqual((await self.manager.recognize(b"i"))["state"], "invalid_config")
        self.assertEqual(self.manager.path.read_text(), "{broken")

    async def test_check_draft_and_stale_check_cannot_mutate_saved(self):
        await self.ready()
        before = self.manager.path.read_bytes()
        with patch.object(
            self.manager, "_check_settings", new=AsyncMock(return_value={"ok": False})
        ):
            result = await self.manager.check("rapidocr", sys.executable, str(self.root / "other"))
        self.assertFalse(result["check_persisted"])
        self.assertEqual(self.manager.path.read_bytes(), before)
        started, release = asyncio.Event(), asyncio.Event()

        async def checking(_):
            started.set()
            await release.wait()
            return {"ok": True}

        with patch.object(self.manager, "_check_settings", new=checking):
            task = asyncio.create_task(
                self.manager.check("rapidocr", sys.executable, str(self.models))
            )
            await started.wait()
            await self.manager.save({**self.payload, "revision": self.manager.status()["revision"]})
            release.set()
            self.assertFalse((await task)["check_persisted"])
        self.assertIsNone(self.manager.status()["check_ok"])

    def metadata_probe(self, name, source):
        # 内核按空格截断 shebang 中的解释器路径。用 exec 保留被测进程的 PID 和信号语义。
        probe = self.root / name
        probe.with_suffix(".py").write_text(source, encoding="utf-8")
        probe.write_text(
            f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -B "$0.py" "$@"\n',
            encoding="utf-8",
        )
        probe.chmod(0o700)
        return probe

    async def test_metadata_check_missing_hash_version_and_no_model_import(self):
        probe = self.metadata_probe(
            "metadata probe",
            "import sys,json\nfrom pathlib import Path\n"
            f"Path({str(self.root / 'probe_code')!r}).write_text(sys.argv[-1])\n"
            "print(json.dumps({'python':[3,12,1],'versions':{'rapidocr':'3.10.0','onnxruntime':'1.31.1'}}))\n",
        )
        payload = {**self.payload, "python": str(probe)}
        await self.manager.save(payload)
        result = await self.manager.check("rapidocr", str(probe), str(self.models))
        self.assertFalse(result["ok"])
        self.assertIn("缺少本地模型", result["message"])
        code = (self.root / "probe_code").read_text()
        self.assertIn("importlib.metadata", code)
        self.assertNotIn("import rapidocr", code)
        content = b"stub model"
        model = self.models / "stub.onnx"
        model.write_bytes(content)
        with patch.object(ocr, "MODEL_HASHES", {"stub.onnx": hashlib.sha256(content).hexdigest()}):
            result = await self.manager.check("rapidocr", str(probe), str(self.models))
            self.assertTrue(result["ok"])
            self.assertTrue(self.manager.status()["check_ok"])
            model.write_bytes(b"tampered")
            result = await self.manager.check("rapidocr", str(probe), str(self.models))
            self.assertFalse(result["ok"])
            self.assertIn("SHA-256", result["message"])
        script = probe.with_suffix(".py")
        script.write_text(script.read_text().replace("'3.10.0'", "'0.0.0'"))
        result = await self.manager.check("rapidocr", str(probe), str(self.models))
        self.assertIn("依赖版本", result["message"])

    async def test_recognition_preserves_partial_and_isolated_args(self):
        await self.ready()
        revision = self.manager.status()["revision"]
        for state in ("accepted", "partial", "rejected"):
            (self.models / "mode").write_text(state)
            before_path, before_env = sys.path[:], dict(os.environ)
            with patch(
                "asyncio.create_subprocess_exec", wraps=asyncio.create_subprocess_exec
            ) as spawn:
                result = await self.manager.recognize(b"image", expected_revision=revision)
            self.assertEqual(spawn.call_args.args[:3], (sys.executable, "-I", "-B"))
            for key, value in ocr._subprocess_kwargs().items():
                self.assertEqual(spawn.call_args.kwargs[key], value)
            self.assertNotIn("env", spawn.call_args.kwargs)
            self.assertNotIn("shell", spawn.call_args.kwargs)
            self.assertEqual(result["state"], state)
            self.assertEqual(result["ok"], state == "accepted")
            self.assertEqual(result["structured"], {"weapon": "测试"})
            self.assertEqual(result["reasons"], ["保留原因"])
            self.assertEqual(result["configuration_revision"], revision)
            self.assertEqual(sys.path, before_path)
            self.assertEqual(dict(os.environ), before_env)
            self.assertFalse(alive(await self.wait_pid()))

    async def test_stale_confirmation_rejects_before_resources_or_spawn(self):
        await self.ready()
        stale = self.manager.status()["revision"]
        await self.manager.enable(False, stale)
        await self.manager.enable(True, self.manager.status()["revision"])
        current = self.manager.status()["revision"]
        with (
            patch.object(ocr, "resource_snapshot") as resources,
            patch("asyncio.create_subprocess_exec") as spawn,
            patch.object(self.manager, "_try_run_slot") as slot,
        ):
            for expected in (stale, True):
                result = await self.manager.recognize(b"image", expected_revision=expected)
                self.assertEqual(result["state"], "revision_conflict")
                self.assertFalse(result["ok"])
                self.assertEqual(result["configuration_revision"], current)
            resources.assert_not_called()
            slot.assert_not_called()
            spawn.assert_not_called()
        self.assertFalse(self.manager._busy)
        # 聊天调用不携带确认修订号，继续按当前配置识别。
        result = await self.manager.recognize(b"image")
        self.assertTrue(result["ok"])
        self.assertEqual(result["configuration_revision"], current)

    async def test_configuration_change_during_resources_still_prevents_spawn(self):
        await self.ready()
        revision = self.manager.status()["revision"]

        def change_configuration():
            data = self.manager._read()
            data.update(enabled=False, revision=data["revision"] + 1)
            self.manager._write(data)
            return ENOUGH

        with (
            patch.object(ocr, "resource_snapshot", side_effect=change_configuration),
            patch("asyncio.create_subprocess_exec") as spawn,
        ):
            result = await self.manager.recognize(b"image", expected_revision=revision)
            spawn.assert_not_called()
        self.assertEqual(result["state"], "disabled")
        self.assertEqual(result["configuration_revision"], revision)
        self.assertEqual(self.manager.status()["revision"], revision + 1)

    async def test_busy_cancel_and_process_group_kill(self):
        await self.ready()
        (self.models / "mode").write_text("descendant")
        task = asyncio.create_task(self.manager.recognize(b"image"))
        try:
            pid = await self.wait_pid()
            child = await self.wait_pid(self.models / "child_pid")
            self.assertEqual((await self.manager.recognize(b"image"))["state"], "busy")
            other = ocr.LocalRivenOCR(self.manager.path.parent, self.plugin)
            self.assertEqual((await other.recognize(b"image"))["state"], "busy")
            await other.close()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertFalse(alive(pid))
            for _ in range(100):
                if not alive(child):
                    break
                await asyncio.sleep(0.01)
            self.assertFalse(alive(child))
            self.assertFalse(self.manager._busy)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_timeout_output_limit_disable_and_close_cleanup(self):
        await self.ready()
        (self.models / "mode").write_text("sleep")
        real_wait = asyncio.wait

        async def recognize_timeout_after_ready(tasks, *, timeout=None, return_when=None):
            if timeout == ocr.RECOGNIZE_TIMEOUT:
                await self.wait_pid()
                return set(), set(tasks)
            return await real_wait(tasks, timeout=timeout, return_when=return_when)

        with patch("asyncio.wait", new=recognize_timeout_after_ready):
            result = await self.manager.recognize(b"image")
        self.assertEqual(result["state"], "timeout")
        self.assertFalse(alive(await self.wait_pid()))
        (self.models / "mode").write_text("oversize")
        result = await self.manager.recognize(b"image")
        self.assertIn("输出超限", result["message"])
        for method in ("disable", "close"):
            (self.models / "mode").write_text("sleep")
            (self.models / "pid").unlink()
            task = asyncio.create_task(self.manager.recognize(b"image"))
            try:
                pid = await self.wait_pid()
                if method == "disable":
                    await self.manager.enable(False, self.manager.status()["revision"])
                    await self.manager.enable(True, self.manager.status()["revision"])
                else:
                    await self.manager.close()
                self.assertEqual((await task)["state"], "disabled")
                self.assertFalse(alive(pid))
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self.assertEqual((await self.manager.recognize(b"image"))["state"], "closed")

    async def test_cancel_during_spawn_still_reaps_process(self):
        await self.ready()
        original = asyncio.create_subprocess_exec
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        finish = self.manager._finish_recognition
        processes = []

        async def delayed(*args, **kwargs):
            started.set()
            await release.wait()
            process = await original(*args, **kwargs)
            processes.append(process)
            return process

        async def observe_cleanup(task):
            cleaning.set()
            await finish(task)

        with (
            patch("asyncio.create_subprocess_exec", new=delayed),
            patch.object(self.manager, "_finish_recognition", observe_cleanup),
        ):
            task = asyncio.create_task(self.manager.recognize(b"image"))
            try:
                await asyncio.wait_for(started.wait(), 10)
                task.cancel()
                await asyncio.wait_for(cleaning.wait(), 10)
                self.assertFalse(task.done())
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 10)
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].returncode)
        self.assertFalse(alive(processes[0].pid))
        self.assertFalse(self.manager._busy)

    async def test_deadline_covers_spawn_and_holds_slot_until_reaped(self):
        await self.ready()
        real_spawn, real_wait = asyncio.create_subprocess_exec, asyncio.wait
        spawned, timed_out, allow_handle = asyncio.Event(), asyncio.Event(), asyncio.Event()
        original_finish = self.manager._finish_recognition
        processes = []

        async def spawn(*args, **kwargs):
            process = await real_spawn(*args, **kwargs)
            processes.append(process)
            spawned.set()
            await allow_handle.wait()
            return process

        async def expire(tasks, *, timeout=None, return_when=asyncio.ALL_COMPLETED):
            if timeout == ocr.RECOGNIZE_TIMEOUT:
                await spawned.wait()
                return set(), set(tasks)
            return await real_wait(tasks, timeout=timeout, return_when=return_when)

        async def finish(task):
            timed_out.set()
            await original_finish(task)

        with (
            patch("asyncio.create_subprocess_exec", new=spawn),
            patch("asyncio.wait", new=expire),
            patch.object(self.manager, "_finish_recognition", new=finish),
        ):
            task = asyncio.create_task(self.manager.recognize(b"image"))
            try:
                await asyncio.wait_for(timed_out.wait(), 10)
                self.assertFalse(task.done())
                self.assertEqual((await self.manager.recognize(b"image"))["state"], "busy")
                self.assertFalse((self.models / "pid").exists())
            finally:
                allow_handle.set()
            result = await asyncio.wait_for(task, 10)
        self.assertEqual(result["state"], "timeout")
        self.assertIsNotNone(processes[0].returncode)
        self.assertFalse(alive(processes[0].pid))
        self.assertTrue((await self.manager.recognize(b"image"))["ok"])

    async def test_close_releases_an_unstarted_recognition_waiting_on_resources(self):
        await self.ready()
        entered, release = asyncio.Event(), asyncio.Event()

        async def resources(_):
            entered.set()
            await release.wait()
            return ENOUGH

        with (
            patch("asyncio.to_thread", new=resources),
            patch("asyncio.create_subprocess_exec") as spawn,
        ):
            task = asyncio.create_task(self.manager.recognize(b"image"))
            try:
                await asyncio.wait_for(entered.wait(), 10)
                await asyncio.wait_for(self.manager.close(), 10)
                self.assertEqual((await task)["state"], "disabled")
                self.assertFalse(self.manager.status()["busy"])
                spawn.assert_not_called()
            finally:
                release.set()

    async def test_closed_manager_cannot_rewrite_configuration(self):
        await self.ready()
        revision = self.manager.status()["revision"]
        config = self.manager.path.read_bytes()
        await self.manager.close()
        with self.assertRaises(ValueError):
            await self.manager.save({**self.payload, "revision": revision})
        with self.assertRaises(ValueError):
            await self.manager.enable(False, revision)
        self.assertEqual(self.manager.path.read_bytes(), config)

    async def test_configuration_change_while_worker_handle_is_pending_never_sends_image(self):
        await self.ready()
        revision = self.manager.status()["revision"]
        real_spawn = asyncio.create_subprocess_exec
        original_stop = self.manager._stop_active
        spawned, stopping, allow_handle = asyncio.Event(), asyncio.Event(), asyncio.Event()
        processes = []

        async def spawn(*args, **kwargs):
            process = await real_spawn(*args, **kwargs)
            processes.append(process)
            spawned.set()
            await allow_handle.wait()
            return process

        async def stop():
            stopping.set()
            await original_stop()

        with (
            patch("asyncio.create_subprocess_exec", new=spawn),
            patch.object(self.manager, "_stop_active", new=stop),
        ):
            recognition = asyncio.create_task(
                self.manager.recognize(b"image", expected_revision=revision)
            )
            await asyncio.wait_for(spawned.wait(), 10)
            saving = asyncio.create_task(self.manager.save({**self.payload, "revision": revision}))
            try:
                await asyncio.wait_for(stopping.wait(), 10)
                self.assertFalse(saving.done())
            finally:
                allow_handle.set()
            result, saved = await asyncio.wait_for(asyncio.gather(recognition, saving), 10)
        self.assertEqual(result["state"], "disabled")
        self.assertEqual(result["configuration_revision"], revision)
        self.assertEqual(saved["revision"], revision + 1)
        self.assertFalse((self.models / "pid").exists())
        self.assertFalse(alive(processes[0].pid))

    async def test_other_manager_revises_config_before_worker_crash_receipt(self):
        await self.ready()
        (self.models / "mode").write_text("gated-crash")
        revision = self.manager.status()["revision"]
        task = asyncio.create_task(self.manager.recognize(b"image", expected_revision=revision))
        other = ocr.LocalRivenOCR(self.manager.path.parent, self.plugin)
        try:
            pid = await self.wait_pid()
            await other.enable(False, revision)
            await other.enable(True, revision + 1)
            (self.models / "release").touch()
            result = await asyncio.wait_for(task, 10)
            self.assertEqual(result["state"], "disabled")
            self.assertEqual(result["configuration_revision"], revision)
            self.assertFalse(alive(pid))
            (self.models / "mode").write_text("accepted")
            result = await other.recognize(b"image", expected_revision=revision + 2)
            self.assertTrue(result["ok"])
            self.assertEqual(result["configuration_revision"], revision + 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await other.close()

    async def test_metadata_recheck_retires_previous_revision(self):
        await self.ready()
        (self.models / "mode").write_text("sleep")
        revision = self.manager.status()["revision"]
        task = asyncio.create_task(self.manager.recognize(b"image"))
        try:
            pid = await self.wait_pid()
            with patch.object(
                self.manager, "_check_settings", new=AsyncMock(return_value={"ok": True})
            ):
                result = await self.manager.check("rapidocr", sys.executable, str(self.models))
            self.assertTrue(result["check_persisted"])
            self.assertTrue(result["enabled"])
            self.assertEqual(result["revision"], revision + 1)
            self.assertFalse(alive(pid))
            self.assertEqual((await task)["state"], "disabled")
            (self.models / "mode").write_text("accepted")
            self.assertTrue((await self.manager.recognize(b"image"))["ok"])
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_concurrent_cancel_disable_and_close_wait_for_one_reaper(self):
        await self.ready()
        (self.models / "mode").write_text("sleep")
        revision = self.manager.status()["revision"]
        reaping, release = asyncio.Event(), asyncio.Event()
        original_finish = self.manager._finish_process
        processes = []

        async def finish(process):
            processes.append(process)
            reaping.set()
            await release.wait()
            await original_finish(process)

        with patch.object(self.manager, "_finish_process", new=finish):
            recognizing = asyncio.create_task(self.manager.recognize(b"image"))
            tasks = [recognizing]
            try:
                pid = await self.wait_pid()
                disabling = asyncio.create_task(self.manager.enable(False, revision))
                tasks.append(disabling)
                await asyncio.wait_for(reaping.wait(), 10)
                closing = asyncio.create_task(self.manager.close())
                tasks.append(closing)
                recognizing.cancel()
                disabling.cancel()
                checkpoint = asyncio.Event()
                asyncio.get_running_loop().call_soon(checkpoint.set)
                await checkpoint.wait()
                recognizing.cancel()
                self.assertTrue(all(not task.done() for task in tasks))
                self.assertTrue(self.manager.status()["busy"])
            finally:
                release.set()
                results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 10)
        self.assertIsInstance(results[0], asyncio.CancelledError)
        self.assertIsInstance(results[1], asyncio.CancelledError)
        self.assertIsNone(results[2])
        self.assertEqual([process.pid for process in processes], [pid])
        self.assertFalse(alive(pid))
        self.assertFalse(self.manager.status()["busy"])

    async def test_stdio_backpressure_and_errors_during_large_input(self):
        await self.ready()
        revision = self.manager.status()["revision"]
        image = b"x" * ocr.MAX_IMAGE_BYTES
        for mode, expected in (
            ("pipes-first", "本地 OCR 识别完成"),
            ("oversize-stderr", "输出超限"),
            ("early-error", "SHA-256 不符"),
            ("invalid-json", "无效回执"),
            ("nested-json", "无效回执"),
            ("invalid-state", "无效回执"),
        ):
            with self.subTest(mode=mode):
                (self.models / "mode").write_text(mode)
                result = await asyncio.wait_for(self.manager.recognize(image), 10)
                self.assertEqual(result["ok"], mode == "pipes-first")
                self.assertIn(expected, result["message"])
                self.assertEqual(result["configuration_revision"], revision)
                self.assertNotIn(str(self.models), str(result))
                self.assertNotIn("private-sentinel", str(result))
                self.assertFalse(alive(await self.wait_pid()))
                self.assertFalse(self.manager.status()["busy"])

    async def test_pipe_close_failure_is_collected_after_process_exit(self):
        from unittest.mock import AsyncMock, MagicMock

        process = MagicMock()
        process.wait = AsyncMock(return_value=0)
        process.stdin.wait_closed = AsyncMock(side_effect=BrokenPipeError)
        with patch.object(ocr, "_terminate"):
            await self.manager._finish_process(process)
        process.stdin.wait_closed.assert_awaited_once()

    async def test_stop_reaps_group_when_leader_exits_before_inherited_pipes_close(self):
        await self.ready()
        (self.models / "mode").write_text("orphaned-pipe")
        task = asyncio.create_task(self.manager.recognize(b"image"))
        try:
            pid = await self.wait_pid()
            child = await self.wait_pid(self.models / "child_pid")
            for _ in range(100):
                if not alive(pid):
                    break
                await asyncio.sleep(0.01)
            self.assertFalse(alive(pid))
            self.assertFalse(task.done())
            await asyncio.wait_for(self.manager.close(), 10)
            self.assertEqual((await task)["state"], "disabled")
            for _ in range(100):
                if not alive(child):
                    break
                await asyncio.sleep(0.01)
            self.assertFalse(alive(child))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def cancel_twice_during_reap(self, task):
        entered, release = asyncio.Event(), asyncio.Event()
        finish = self.manager._finish_process

        async def reap(process):
            entered.set()
            await release.wait()
            await finish(process)

        with patch.object(self.manager, "_finish_process", reap):
            task.cancel()
            try:
                await asyncio.wait_for(entered.wait(), 10)
                task.cancel()
                self.assertFalse(task.done())
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 10)

    async def test_check_timeout_and_cancel_reap_metadata_process(self):
        pid_path = self.root / "metadata-pid"
        probe = self.metadata_probe(
            "slow-python",
            "import os,time,signal\nfrom pathlib import Path\n"
            "signal.signal(signal.SIGTERM,signal.SIG_IGN)\n"
            f"p=Path({str(pid_path)!r}); tmp=p.with_suffix('.ready')\n"
            "tmp.write_text(str(os.getpid())); os.replace(tmp,p)\n"
            "time.sleep(30)\n",
        )
        await self.manager.save({**self.payload, "python": str(probe)})
        real_wait = asyncio.wait
        real_wait_for = asyncio.wait_for
        real_spawn = asyncio.create_subprocess_exec
        spawn_entered = asyncio.Event()
        allow_spawn = asyncio.Event()
        deadline_entered = asyncio.Event()

        async def ready_pid():
            return await self.wait_pid(pid_path)

        async def delayed_spawn(*args, **kwargs):
            spawn_entered.set()
            await allow_spawn.wait()
            return await real_spawn(*args, **kwargs)

        async def timeout_after_ready(tasks, *, timeout=None, return_when=asyncio.ALL_COMPLETED):
            if timeout != ocr.CHECK_TIMEOUT:
                return await real_wait(tasks, timeout=timeout, return_when=return_when)
            deadline_entered.set()
            await real_wait_for(ready_pid(), 10)
            # Drive exactly the outer check deadline after a live SIGTERM-ignoring
            # process acknowledges readiness. The inner eight-second collector is real.
            return set(), set(tasks)

        task = None
        try:
            with (
                patch("asyncio.create_subprocess_exec", new=delayed_spawn),
                patch("asyncio.wait", new=timeout_after_ready),
            ):
                task = asyncio.create_task(
                    self.manager.check("rapidocr", str(probe), str(self.models))
                )
                await real_wait_for(spawn_entered.wait(), 10)
                await real_wait_for(deadline_entered.wait(), 10)
                # Deterministically hold startup until after the deadline wrapper
                # is waiting: no elapsed-time assumption can make the PID appear.
                self.assertFalse(pid_path.exists())
                self.assertFalse(task.done())
                allow_spawn.set()
                result = await real_wait_for(task, 15)
            self.assertEqual(result["state"], "check_timeout")
            self.assertFalse(alive(await ready_pid()))
            self.assertFalse(self.manager.status()["check_ok"])
        finally:
            allow_spawn.set()
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        pid_path.unlink()
        task = asyncio.create_task(self.manager.check("rapidocr", str(probe), str(self.models)))
        try:
            pid = await real_wait_for(ready_pid(), 10)
            await self.cancel_twice_during_reap(task)
            self.assertFalse(alive(pid))
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_check_repeated_cancel_waits_for_owned_finally_and_cancels_once(self):
        entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        cancellations = []

        async def checking(_):
            try:
                entered.set()
                await asyncio.Future()
            except asyncio.CancelledError:
                cancellations.append("cancel")
                raise
            finally:
                cleaning.set()
                await release.wait()

        with patch.object(self.manager, "_check_settings", new=checking):
            task = asyncio.create_task(
                self.manager.check("rapidocr", sys.executable, str(self.models))
            )
            await entered.wait()
            task.cancel()
            await cleaning.wait()
            task.cancel()
            # 只让已排队的取消执行一轮，不用延长sleep掩盖进程清理竞态。
            checkpoint = asyncio.Event()
            asyncio.get_running_loop().call_soon(checkpoint.set)
            await checkpoint.wait()
            premature = task.done()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(premature, "调用方不能在所属检查finally完成前返回取消")
        self.assertEqual(cancellations, ["cancel"])
        self.assertFalse(self.manager._check_tasks)
        self.assertFalse(self.manager._check_cancelled)

    def slow_metadata_probe(self):
        return self.metadata_probe(
            "spawn-slow-python",
            "import time,signal\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\ntime.sleep(30)\n",
        )

    async def test_metadata_spawn_cancel_still_waits_for_handle_and_reaps(self):
        probe = self.slow_metadata_probe()
        original_spawn = asyncio.create_subprocess_exec
        original_finish = self.manager._finish_check
        spawned, cleanup, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        processes = []

        async def gated_spawn(*args, **kwargs):
            process = await original_spawn(*args, **kwargs)
            processes.append(process)
            spawned.set()
            await release.wait()
            return process

        async def finishing(task):
            cleanup.set()
            await original_finish(task)

        with (
            patch("asyncio.create_subprocess_exec", new=gated_spawn),
            patch.object(self.manager, "_finish_check", new=finishing),
        ):
            task = asyncio.create_task(self.manager.check("rapidocr", str(probe), str(self.models)))
            try:
                await asyncio.wait_for(spawned.wait(), 10)
                task.cancel()
                await asyncio.wait_for(cleanup.wait(), 10)
                task.cancel()
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(len(processes), 1)
        self.assertFalse(alive(processes[0].pid))
        self.assertIsNotNone(processes[0].returncode)
        self.assertFalse(self.manager._check_tasks)

    async def test_close_during_metadata_spawn_waits_and_rejects_later_check(self):
        probe = self.slow_metadata_probe()
        original_spawn = asyncio.create_subprocess_exec
        original_cancel = self.manager._cancel_check_once
        spawned, cancelling, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        processes = []

        async def gated_spawn(*args, **kwargs):
            process = await original_spawn(*args, **kwargs)
            processes.append(process)
            spawned.set()
            await release.wait()
            return process

        def cancel(task):
            original_cancel(task)
            cancelling.set()

        with (
            patch("asyncio.create_subprocess_exec", new=gated_spawn),
            patch.object(self.manager, "_cancel_check_once", new=cancel),
        ):
            checking = asyncio.create_task(
                self.manager.check("rapidocr", str(probe), str(self.models))
            )
            try:
                await asyncio.wait_for(spawned.wait(), 10)
                closing = asyncio.create_task(self.manager.close())
                await asyncio.wait_for(cancelling.wait(), 10)
                self.assertFalse(closing.done())
            finally:
                release.set()
            await closing
            with self.assertRaises(asyncio.CancelledError):
                await checking
            result = await self.manager.check("rapidocr", str(probe), str(self.models))
        self.assertEqual(result["state"], "closed")
        self.assertEqual(len(processes), 1)
        self.assertFalse(alive(processes[0].pid))
        self.assertIsNotNone(processes[0].returncode)
        self.assertFalse(self.manager._check_tasks)

    async def test_repeated_cancel_during_worker_cleanup(self):
        await self.ready()
        (self.models / "mode").write_text("sleep")
        task = asyncio.create_task(self.manager.recognize(b"image"))
        try:
            pid = await self.wait_pid()
            await self.cancel_twice_during_reap(task)
            self.assertFalse(alive(pid))
            self.assertFalse(self.manager.status()["busy"])
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_binary_boundary_and_cancel_during_backpressure(self):
        await self.ready()
        image = bytes(range(256)) * 40960
        (self.models / "mode").write_text("boundary")
        self.assertEqual((await self.manager.recognize(image))["recognition_state"], "accepted")
        (self.models / "pid").unlink()
        (self.models / "mode").write_text("backpressure")
        task = asyncio.create_task(self.manager.recognize(image))
        pid = await self.wait_pid()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(alive(pid))

    async def test_resource_and_size_fail_without_spawn(self):
        await self.ready()
        with patch("asyncio.create_subprocess_exec", side_effect=AssertionError("禁止启动")):
            self.assertEqual((await self.manager.recognize(b""))["state"], "invalid_image")
            self.assertEqual(
                (await self.manager.recognize(b"x" * (ocr.MAX_IMAGE_BYTES + 1)))["state"],
                "invalid_image",
            )
            with patch.object(
                ocr, "resource_snapshot", return_value={"ok": False, "message": "不足"}
            ):
                self.assertEqual((await self.manager.recognize(b"i"))["state"], "resources")


class ResourceAndWorkerTests(unittest.TestCase):
    def test_worker_protocol_lengths_and_legacy(self):
        self.assertEqual(
            worker.read_request(io.BytesIO(b'{"model_dir":"/tmp","image":"AP8="}')),
            ("/tmp", b"\x00\xff"),
        )
        pretty = json.dumps({"model_dir": "/tmp", "image": "AP8="}, indent=2)
        self.assertEqual(
            worker.read_request(io.BytesIO(pretty.encode() + b"\n")), ("/tmp", b"\x00\xff")
        )
        for size, data in (
            (0, b""),
            (True, b"x"),
            (ocr.MAX_IMAGE_BYTES + 1, b""),
            (2, b"x"),
            (1, b"xx"),
        ):
            packet = json.dumps({"model_dir": "/tmp", "image_bytes": size}).encode() + b"\n" + data
            with self.assertRaises(ValueError):
                worker.read_request(io.BytesIO(packet))
        for model_dir in (None, False, [], "", "bad\0path"):
            packet = json.dumps({"model_dir": model_dir, "image": "AP8="}).encode() + b"\n"
            with self.assertRaises(ValueError):
                worker.read_request(io.BytesIO(packet))
        header = b'{"model_dir":"/tmp","image_bytes":2}\n'
        with patch.object(worker, "MAX_REQUEST_BYTES", len(header) + 1):
            with self.assertRaises(ValueError):
                worker.read_request(io.BytesIO(header + b"xx"))

    def test_worker_protocol_suppresses_exception_text_and_limits_framed_output(self):
        code = (
            "import importlib.util\n"
            f"s=importlib.util.spec_from_file_location('w',{str(ROOT / 'core/local_ocr_worker.py')!r})\n"
            "w=importlib.util.module_from_spec(s);s.loader.exec_module(w)\n"
            "def recognize(model_dir, image):\n"
            " if image == b'overflow': return {'text': 'x' * (w.MAX_OUTPUT_BYTES - 12)}\n"
            " raise RuntimeError(f'{model_dir}; raw={image!r}; session=secret-value')\n"
            "w.recognize=recognize\n"
            "raise SystemExit(w.main())\n"
        )
        with tempfile.TemporaryDirectory() as model_dir:
            for image, expected in (
                (None, "protocol_error"),
                ("dGVzdC1kYXRh", "worker_failed"),
                ("b3ZlcmZsb3c=", "output_limit"),
            ):
                request_body = (
                    json.dumps({"model_dir": model_dir, "image": image}).encode("utf-8")
                    if image is not None
                    else b"bad-secret-request"
                )
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-c", code],
                    input=request_body,
                    capture_output=True,
                    timeout=5,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(
                    json.loads(result.stdout), {"status": "local_error", "code": expected}
                )
                self.assertEqual(result.stderr, b"")

    def test_worker_composites_alpha_before_ocr_and_preserves_exif_orientation(self):
        from PIL import Image

        def prepare(image, **options):
            output = io.BytesIO()
            image.save(output, "PNG", **options)
            return worker.decode_image(output.getvalue())

        rgba = Image.new("RGBA", (3, 1))
        rgba.putdata([(255, 255, 255, 0), (255, 0, 0, 128), (30, 40, 50, 255)])
        exif = rgba.getexif()
        exif[274] = 6
        image, orientation = prepare(rgba, exif=exif)
        self.assertEqual(orientation, 6)
        self.assertEqual(image.size, (1, 3))
        self.assertEqual(
            [image.getpixel((0, y)) for y in range(3)], [(0, 0, 0), (128, 0, 0), (30, 40, 50)]
        )

        palette = Image.new("P", (2, 1))
        palette.putpalette([255, 255, 255, 40, 50, 60])
        palette.putdata([0, 1])
        image, _ = prepare(palette, transparency=0)
        self.assertEqual([image.getpixel((x, 0)) for x in range(2)], [(0, 0, 0), (40, 50, 60)])

        rgb = Image.new("RGB", (2, 1), (255, 255, 255))
        rgb.putpixel((1, 0), (40, 50, 60))
        image, _ = prepare(rgb, transparency=(255, 255, 255))
        self.assertEqual([image.getpixel((x, 0)) for x in range(2)], [(0, 0, 0), (40, 50, 60)])

        with patch.object(worker, "MAX_IMAGE_PIXELS", 1):
            with self.assertRaises(worker._WorkerError) as exc:
                prepare(rgb)
        self.assertEqual(exc.exception.code, "image_pixels")
        with self.assertRaises(worker._WorkerError) as exc:
            worker.decode_image(b"image-private-sentinel")
        self.assertEqual(exc.exception.code, "invalid_image")

    def test_windows_ram_and_commit_headroom(self):
        import ctypes
        from unittest.mock import Mock

        kernel = Mock()
        with (
            patch.object(ocr, "os", wraps=os) as win_os,
            patch.object(ctypes, "windll", create=True) as windll,
        ):
            win_os.name = "nt"
            windll.kernel32 = kernel
            for ram, commit, success, ready in (
                (512, 1024, True, True),
                (255, 2048, True, False),
                (2048, 900, True, False),
                (2048, 2048, False, False),
            ):

                def query(pointer):
                    status = pointer._obj
                    self.assertEqual(status.dwLength, 64)
                    status.ullAvailPhys = ram * ocr.MIB
                    status.ullAvailPageFile = commit * ocr.MIB
                    return success

                kernel.GlobalMemoryStatusEx.side_effect = query
                snapshot = ocr.resource_snapshot()
                self.assertEqual(snapshot["ok"], ready)
                self.assertFalse(snapshot["cgroup_applied"])
                if success:
                    self.assertEqual(
                        snapshot["ram_available_bytes"] + snapshot["swap_available_bytes"],
                        commit * ocr.MIB,
                    )

    @unittest.skipUnless(os.name == "posix", "使用 Linux proc 与 cgroup 夹具")
    def test_ram_swap_and_cgroup_headroom(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            proc, group = root / "proc", root / "cgroup"
            (proc / "self").mkdir(parents=True)
            group.mkdir()
            (proc / "meminfo").write_text("MemAvailable: 437248 kB\nSwapFree: 2097152 kB\n")
            (proc / "self/cgroup").write_text("0::/container\n")
            self.assertTrue(ocr.resource_snapshot(proc, group)["ok"])
            (group / "memory.max").write_text(str(1024 * ocr.MIB))
            (group / "memory.current").write_text(str(800 * ocr.MIB))
            self.assertFalse(ocr.resource_snapshot(proc, group)["ok"])
            (group / "memory.current").write_text(str(600 * ocr.MIB))
            (group / "memory.swap.max").write_text("0")
            (group / "memory.swap.current").write_text("0")
            self.assertFalse(ocr.resource_snapshot(proc, group)["ok"])
            (group / "memory.swap.max").write_text(str(2048 * ocr.MIB))
            self.assertTrue(ocr.resource_snapshot(proc, group)["ok"])

    def test_downloader_and_network_audit_deny(self):
        with self.assertRaises(PermissionError):
            worker.deny_download({"url": "https://example.invalid/model"})
        for event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen"):
            with self.assertRaises(PermissionError):
                worker.network_guard(event, ())
        worker.network_guard("open", ())
        # 在真实子进程中安装审计钩子，socket.connect 不会到达操作系统网络层。
        code = (
            "import importlib.util,socket,sys;"
            f"s=importlib.util.spec_from_file_location('w',{str(ROOT / 'core/local_ocr_worker.py')!r});"
            "w=importlib.util.module_from_spec(s);s.loader.exec_module(w);sys.addaudithook(w.network_guard);"
            "socket.create_connection(('127.0.0.1',9))"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code], capture_output=True, timeout=5
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("禁止访问网络".encode(), result.stderr)


if __name__ == "__main__":
    result = unittest.main(exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("ALL PASS")
