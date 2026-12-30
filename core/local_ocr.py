"""本地紫卡 OCR：默认关闭、只读检查、原子配置与单次隔离进程。

本模块不导入推理库、不安装依赖、不下载模型，也不调用任何云端渠道。
"""

from __future__ import annotations

import asyncio
import base64
import errno
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path

MODEL_HASHES = {
    "PP-OCRv6_det_small.onnx": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "PP-OCRv6_rec_small.onnx": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx": "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
}
DEPENDENCIES = {"rapidocr": "3.10.0", "onnxruntime": "1.31.1"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_OUTPUT_BYTES = 2 * 1024 * 1024
CHECK_TIMEOUT = 20
RECOGNIZE_TIMEOUT = 45
MIB = 1024 * 1024
WORKER_FAILURE_MESSAGES = {
    "protocol_error": "本地 OCR 图片请求格式无效",
    "invalid_image": "本地 OCR 无法读取图片，请发送清晰原图",
    "image_pixels": "图片像素超过本地 OCR 上限",
    "model_directory": "本地 OCR 模型目录无效",
    "model_missing": "缺少本地 OCR 模型，请检查模型目录",
    "model_digest": "本地 OCR 模型 SHA-256 不符，请重新检查模型",
    "output_limit": "本地 OCR 子进程输出超限",
}


def _subprocess_kwargs():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _terminate(process, *, force=False):
    try:
        if os.name == "posix" and type(getattr(process, "pid", None)) is int:
            os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        elif process.returncode is None:
            if force:
                process.kill()
            else:
                process.terminate()
    except ProcessLookupError:
        pass


def decode_image_data_url(value: str) -> bytes:
    """只接已下载的图片数据，不把任意 URL 交给本地进程。"""
    if not isinstance(value, str) or len(value) > 14 * MIB:
        raise ValueError("本地 OCR 图片数据过大或格式无效")
    prefix, separator, encoded = value.partition(",")
    if not separator or prefix.lower() not in {
        "data:image/png;base64",
        "data:image/jpeg;base64",
        "data:image/jpg;base64",
        "data:image/webp;base64",
    }:
        raise ValueError("本地 OCR 只接受 PNG、JPEG 或 WebP 图片数据")
    try:
        image = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise ValueError("本地 OCR 图片编码无效") from exc
    if not image or len(image) > MAX_IMAGE_BYTES:
        raise ValueError("本地 OCR 图片不能为空且不能超过 10MiB")
    return image


class OCRConflict(ValueError):
    """配置已由另一请求修改；调用方应重新读取修订号。"""


class _OCRCheckError(ValueError):
    def __init__(self, code: str, message: str, **params):
        super().__init__(message)
        self.code = code
        self.params = params


def checked_models(directory: Path) -> dict[str, str]:
    """只读本地文件，缺件或哈希不符立即拒绝。"""
    paths = {}
    for name, expected in MODEL_HASHES.items():
        path = directory / name
        if not path.is_file():
            raise _OCRCheckError("model_missing", f"缺少本地模型：{name}", model=name)
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(MIB), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise _OCRCheckError("model_digest", f"本地模型 SHA-256 不符：{name}", model=name)
        paths[name] = str(path)
    return paths


def _windows_memory():
    import ctypes

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_uint32),
            ("dwMemoryLoad", ctypes.c_uint32),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, 0
    # ullAvailPageFile 是当前进程可再提交的总量，其中已包括可用物理内存。
    ram = min(status.ullAvailPhys, status.ullAvailPageFile)
    return ram, status.ullAvailPageFile - ram


def resource_snapshot(proc_root: Path = Path("/proc"), cgroup_root: Path = Path("/sys/fs/cgroup")):
    """读取可用 RAM/swap；cgroup 的剩余配额进一步收紧宿主数值。

    swap 仅用于避免资源明显不足时启动，不能据此保证推理速度。
    """
    if os.name == "nt":
        return _resource_result(*_windows_memory(), cgroup_applied=False)
    memory, swap = None, 0
    try:
        entries = {}
        for line in (proc_root / "meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            entries[key] = int(value.strip().split()[0]) * 1024
        memory = entries.get("MemAvailable")
        swap = entries.get("SwapFree", 0)
    except (OSError, ValueError):
        if sys.platform == "darwin":
            try:
                info = subprocess.check_output(["/usr/bin/vm_stat"], timeout=2, text=True)
                page = int(re.search(r"page size of (\d+) bytes", info)[1])
                counts = dict(re.findall(r"^([^:]+):\s+(\d+)\.", info, re.M))
                memory = (
                    sum(
                        int(counts.get(key, 0))
                        for key in ("Pages free", "Pages inactive", "Pages speculative")
                    )
                    * page
                )
                usage = subprocess.check_output(
                    ["/usr/sbin/sysctl", "-n", "vm.swapusage"], timeout=2, text=True
                )
                match = re.search(r"free\s*=\s*([\d.]+)M", usage)
                swap = int(float(match[1]) * MIB) if match else 0
            except (OSError, ValueError, subprocess.SubprocessError, TypeError):
                memory = None
    cgroup_applied = False
    try:
        groups = (proc_root / "self/cgroup").read_text().splitlines()
    except OSError:
        groups = []
    for row in groups:
        parts = row.split(":", 2)
        if len(parts) != 3:
            continue
        if parts[0] == "0" and parts[1] == "":
            root = cgroup_root.resolve()
            path = root / parts[2].lstrip("/")
            # 容器命名空间可能给出宿主路径；挂载根也是有效的限制来源。
            directories = [root]
            if path.resolve().is_relative_to(root):
                directories += [path, *[p for p in path.parents if p != root and root in p.parents]]
            for directory in directories:
                for name, current, kind in (
                    ("memory.max", "memory.current", "ram"),
                    ("memory.swap.max", "memory.swap.current", "swap"),
                ):
                    try:
                        limit = (directory / name).read_text().strip()
                        if limit == "max":
                            continue
                        available = max(0, int(limit) - int((directory / current).read_text()))
                    except (OSError, ValueError):
                        continue
                    cgroup_applied = True
                    if kind == "ram":
                        memory = min(memory, available) if memory is not None else available
                    else:
                        swap = min(swap, available)
        elif "memory" in parts[1].split(","):
            directory = cgroup_root / "memory" / parts[2].lstrip("/")
            try:
                limit = int((directory / "memory.limit_in_bytes").read_text())
                used = int((directory / "memory.usage_in_bytes").read_text())
                available = max(0, limit - used)
                memory = min(memory, available) if memory is not None else available
                cgroup_applied = True
                try:
                    combined = int((directory / "memory.memsw.limit_in_bytes").read_text())
                    combined_used = int((directory / "memory.memsw.usage_in_bytes").read_text())
                    # v1 memsw 是 RAM+swap 的合并预算，不能重复给两种资源分配。
                    swap = min(swap, max(0, combined - combined_used - (memory or 0)))
                except (OSError, ValueError):
                    pass
            except (OSError, ValueError):
                pass
    return _resource_result(memory, swap, cgroup_applied)


def _resource_result(memory, swap, cgroup_applied):
    ok = memory is not None and memory >= 256 * MIB and memory + swap >= 1024 * MIB
    return {
        "ok": ok,
        "ram_available_bytes": memory,
        "swap_available_bytes": swap,
        "cgroup_applied": cgroup_applied,
        "message": (
            "资源检查通过；使用 swap 时推理可能变慢"
            if ok
            else "本地 OCR 需要可用 RAM ≥256MiB，且可用 RAM+swap ≥1024MiB"
        ),
    }


class LocalRivenOCR:
    def __init__(self, data_dir: Path, plugin_root: Path):
        self.path = Path(data_dir) / "riven_ocr.json"
        self.plugin_root = Path(plugin_root).resolve()
        self._closed = False
        self._recognition = None
        self._check_tasks = set()
        self._check_cancelled = set()

    @property
    def _busy(self):
        return self._recognition is not None

    @staticmethod
    def _default():
        return dict(enabled=False, engine="", python="", model_dir="", revision=0, check_ok=None)

    def _read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self._default()
        except (ValueError, RecursionError) as exc:
            raise ValueError("本地 OCR 配置损坏，未改写文件") from exc
        if (
            not isinstance(data, dict)
            or set(data) != set(self._default())
            or type(data["enabled"]) is not bool
            or type(data["revision"]) is not int
            or data["revision"] < 0
            or any(not isinstance(data[key], str) for key in ("engine", "python", "model_dir"))
            or (data["check_ok"] is not None and type(data["check_ok"]) is not bool)
        ):
            raise ValueError("本地 OCR 配置损坏，未改写文件")
        return data

    def status(self) -> dict:
        """无推理、无子进程、无落盘；仅检查模型文件是否存在，不计算哈希。"""
        try:
            data = self._read()
            models = bool(data["model_dir"]) and all(
                (Path(data["model_dir"]) / name).is_file() for name in MODEL_HASHES
            )
            return {
                **data,
                "ok": True,
                "implemented": True,
                "models_found": models,
                "engines": [{"id": "rapidocr", "label": "RapidOCR"}],
                "busy": self._busy,
                "closed": self._closed,
            }
        except (ValueError, OSError):
            return {
                **self._default(),
                "ok": False,
                "implemented": True,
                "models_found": False,
                "engines": [{"id": "rapidocr", "label": "RapidOCR"}],
                "state": "invalid_config",
                "code": "ocr.invalid_config",
                "params": {},
                "message": "本地 OCR 配置读取失败，请检查配置文件",
            }

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(".json.lock").open("a+b") as stream:
            if sys.platform == "win32":
                import msvcrt

                stream.seek(0, os.SEEK_END)
                if stream.tell() == 0:
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if sys.platform == "win32":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_UN)

    def _write(self, data):
        name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent, prefix=".riven-ocr-", delete=False
            ) as stream:
                name = stream.name
                json.dump(data, stream, ensure_ascii=False, allow_nan=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _cas(data, revision):
        if type(revision) is not int or revision != data["revision"]:
            raise OCRConflict("本地 OCR 配置已变化，请刷新后重试")

    def _settings(self, engine, python, model_dir):
        if engine != "rapidocr":
            raise _OCRCheckError("invalid_engine", "本地 OCR 仅支持 rapidocr", engine="rapidocr")
        settings = {"engine": engine}
        for key, value, label in (
            ("python", python, "解释器"),
            ("model_dir", model_dir, "模型目录"),
        ):
            if (
                not isinstance(value, str)
                or not value
                or "\0" in value
                or not Path(value).is_absolute()
            ):
                raise _OCRCheckError(key + "_absolute_path", f"{label}必须是绝对路径")
            path = Path(value)
            # 解释器可以位于已有独立 venv；模型不得写进发行源码目录。
            if key == "model_dir" and path.resolve().is_relative_to(self.plugin_root):
                raise _OCRCheckError("model_in_source", "模型目录不能位于插件源码目录内")
            settings[key] = str(path.absolute())
        return settings

    async def save(self, payload: dict) -> dict:
        if self._closed:
            raise ValueError("本地 OCR 管理器已关闭")
        if not isinstance(payload, dict):
            raise ValueError("本地 OCR 配置必须是对象")
        settings = self._settings(
            payload.get("engine"), payload.get("python"), payload.get("model_dir")
        )
        with self._locked():
            data = self._read()
            self._cas(data, payload.get("revision"))
            data.update(settings, enabled=False, check_ok=None, revision=data["revision"] + 1)
            self._write(data)
        await self._stop_active()
        return {
            **self.status(),
            "state": "saved",
            "code": "ocr.saved",
            "params": {},
            "message": "配置已保存，请检查通过后启用",
        }

    async def save_and_check(self, payload):
        try:
            await self.save(payload)
        except _OCRCheckError as exc:
            return {
                **self.status(),
                **self._failure(exc.code, str(exc), exc.params),
                "check_persisted": False,
            }
        checked = await self.check(
            payload["engine"],
            payload["python"],
            payload["model_dir"],
            revision=payload["revision"] + 1,
        )
        if not checked.get("check_persisted"):
            raise OCRConflict("本地 OCR 配置已变化，请刷新后重试")
        return checked

    async def check(self, engine, python, model_dir, *, revision=None) -> dict:
        if self._closed:
            return {
                **self.status(),
                "ok": False,
                "state": "closed",
                "code": "ocr.closed",
                "params": {},
                "message": "本地 OCR 已关闭",
            }
        start = self._read()
        if revision is not None:
            self._cas(start, revision)
        task = None
        settings = None
        try:
            settings = self._settings(engine, python, model_dir)
            task = asyncio.create_task(self._check_settings(settings))
            self._check_tasks.add(task)
            done, _ = await asyncio.wait((task,), timeout=CHECK_TIMEOUT)
            if not done:
                raise asyncio.TimeoutError
            result = task.result()
        except asyncio.TimeoutError:
            result = self._failure("check_timeout", "本地 OCR 检查超时")
        except _OCRCheckError as exc:
            result = self._failure(exc.code, str(exc), exc.params)
        except OSError:
            result = self._failure("check_io", "本地 OCR 无法读取解释器或模型")
        except ValueError:
            result = self._failure("check_failed", "本地 OCR 检查失败")
        finally:
            if task is not None:
                try:
                    await self._complete_cleanup(self._finish_check(task))
                finally:
                    self._check_tasks.discard(task)
                    self._check_cancelled.discard(task)
        # 检查草稿不得把其它配置的已检查状态覆盖掉；并发保存后也不回写旧结果。
        persisted = False
        if self._closed:
            result = self._failure("closed", "本地 OCR 已关闭")
        elif settings is not None:
            with self._locked():
                data = self._read()
                if data["revision"] == start["revision"] and all(
                    data[key] == value for key, value in settings.items()
                ):
                    data.update(check_ok=result["ok"], revision=data["revision"] + 1)
                    if not result["ok"]:
                        data["enabled"] = False
                    self._write(data)
                    persisted = True
            if persisted:
                await self._stop_active()
        result.pop("status", None)
        return {**self.status(), **result, "check_persisted": persisted}

    def _cancel_check_once(self, task):
        # close与请求取消可能同时抵达；只有本管理器拥有取消检查任务的权利。
        if not task.done() and task not in self._check_cancelled:
            self._check_cancelled.add(task)
            task.cancel()

    async def _finish_check(self, task):
        self._cancel_check_once(task)
        await asyncio.gather(task, return_exceptions=True)

    async def _check_settings(self, settings):
        python = Path(settings["python"])
        if not python.is_file() or not os.access(python, os.X_OK):
            raise _OCRCheckError("python_unavailable", "本地 OCR 解释器不存在或不可执行")
        probe = (
            "import sys,json,importlib.metadata as m;"
            "print(json.dumps({'python':list(sys.version_info[:3]),"
            "'versions':{k:m.version(k) for k in ('rapidocr','onnxruntime')}}))"
        )
        spawn = asyncio.create_task(
            asyncio.create_subprocess_exec(
                str(python),
                "-I",
                "-B",
                "-c",
                probe,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **_subprocess_kwargs(),
            )
        )
        process = None
        collect = None

        async def cleanup():
            if collect is not None:
                if not collect.done():
                    collect.cancel()
                await asyncio.gather(collect, return_exceptions=True)
            owned = process
            if owned is None:
                # create_subprocess_exec未交回句柄时也不能放弃它，先取得归属再回收。
                try:
                    owned = await spawn
                except OSError:
                    return
            await self._finish_process(owned)

        try:
            process = await asyncio.shield(spawn)
            collect = asyncio.create_task(self._collect(process))
            done, _ = await asyncio.wait((collect,), timeout=8)
            if not done:
                raise asyncio.TimeoutError
            output, _ = collect.result()
            if process.returncode != 0:
                raise _OCRCheckError(
                    "metadata_failed",
                    "解释器元数据检查失败，请安装要求版本的独立本地 OCR 依赖",
                )
            try:
                metadata = json.loads(output)
                version = metadata["python"]
                versions = metadata["versions"]
                if (
                    not isinstance(version, list)
                    or len(version) != 3
                    or not all(type(part) is int for part in version)
                    or not isinstance(versions, dict)
                ):
                    raise TypeError
            except (KeyError, TypeError, ValueError, RecursionError) as exc:
                raise _OCRCheckError("metadata_invalid", "本地 OCR 解释器元数据无效") from exc
            if tuple(version) < (3, 10):
                raise _OCRCheckError(
                    "python_version", "本地 OCR 解释器需要 Python ≥3.10", minimum="3.10"
                )
            if versions != DEPENDENCIES:
                required = " / ".join(f"{name} {version}" for name, version in DEPENDENCIES.items())
                raise _OCRCheckError(
                    "dependency_versions", f"本地 OCR 依赖版本需 {required}", required=required
                )
        finally:
            await self._complete_cleanup(cleanup())
        await asyncio.to_thread(checked_models, Path(settings["model_dir"]))
        resources = await asyncio.to_thread(resource_snapshot)
        if not resources["ok"]:
            raise _OCRCheckError(
                "resource_floor", resources["message"], min_ram=256, min_total=1024
            )
        return {
            "ok": True,
            "state": "checked",
            "code": "ocr.checked",
            "params": {},
            "message": "本地 OCR 检查通过",
            "resources": resources,
        }

    def _check_enable(self, data):
        if self._closed:
            raise ValueError("本地 OCR 管理器已关闭")
        self._settings(data["engine"], data["python"], data["model_dir"])
        if data["check_ok"] is not True:
            raise ValueError("请先保存配置并检查通过")

    def _switch_busy(self):
        return bool(self._busy or self._check_tasks)

    def _write_enabled(self, data, enabled):
        self._write({**data, "enabled": enabled, "revision": data["revision"] + 1})

    async def enable(self, enabled: bool, revision: int) -> dict:
        if self._closed:
            raise ValueError("本地 OCR 管理器已关闭")
        if type(enabled) is not bool:
            raise ValueError("enabled 必须是布尔值")
        with self._locked():
            data = self._read()
            self._cas(data, revision)
            if enabled:
                self._check_enable(data)
            self._write_enabled(data, enabled)
        await self._stop_active()
        return {
            **self.status(),
            "state": "enabled" if enabled else "disabled",
            "code": "ocr.enabled" if enabled else "ocr.disabled",
            "params": {},
            "message": "本地 OCR 已启用" if enabled else "本地 OCR 已关闭",
        }

    async def _collect(self, process, send_input=None):
        async def read_limited(stream):
            chunks, size = [], 0
            while True:
                chunk = await stream.read(65536)
                if not chunk:
                    return b"".join(chunks)
                size += len(chunk)
                if size > MAX_OUTPUT_BYTES:
                    raise _OCRCheckError("output_limit", "本地 OCR 子进程输出超限")
                chunks.append(chunk)

        tasks = [asyncio.create_task(read_limited(s)) for s in (process.stdout, process.stderr)]
        if send_input is not None:
            tasks.append(asyncio.create_task(send_input()))
        try:
            output = await asyncio.gather(*tasks)
            await process.wait()
            return output[:2]
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await self._complete_cleanup(asyncio.gather(*tasks, return_exceptions=True))

    @staticmethod
    async def _complete_cleanup(awaitable):
        """重复取消也只能在清理完成后传播，不能把模型进程留在后台。"""
        task = asyncio.ensure_future(awaitable)
        cancelled = False
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                cancelled = True
        result = task.result()
        if cancelled:
            raise asyncio.CancelledError
        return result

    @staticmethod
    async def _finish_process(process):
        # 即便领进程已退出，仍清理它的会话进程组，避免残存子孙进程。
        _terminate(process)
        try:
            # 回收前收齐管道任务。主动关管道，使等待直系进程退出不受其它写端影响。
            if process.stdin is not None:
                pipe = process.stdin.transport
                if not pipe.is_closing() or pipe.get_write_buffer_size():
                    pipe.abort()
            for descriptor in (1, 2):
                pipe = process._transport.get_pipe_transport(descriptor)
                if pipe is not None and not pipe.is_closing():
                    pipe.close()
            await asyncio.wait_for(process.wait(), timeout=1)
        except asyncio.TimeoutError:
            pass
        finally:
            _terminate(process, force=True)
            await process.wait()
            if process.stdin is not None:
                # An early structured error can break both drain() and the separate
                # pipe-close future. Reap first so a blocked writer cannot delay stop.
                with suppress(BrokenPipeError, ConnectionResetError):
                    await process.stdin.wait_closed()

    async def _stop_active(self):
        if self._recognition is not None:
            stop, settled = self._recognition
            if not stop.done():
                stop.set_result(None)
            await self._complete_cleanup(settled)

    @staticmethod
    def _failure(state, message, params=None):
        return {
            "ok": False,
            "state": state,
            "status": "local_error",
            "code": "ocr." + state,
            "params": params or {},
            "message": message,
        }

    def _try_run_slot(self):
        """跨管理器/热重载实例也只允许一个模型进程，不等待运行席位。"""
        stream = self.path.with_suffix(".active.lock").open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                stream.seek(0, os.SEEK_END)
                if stream.tell() == 0:
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return stream
        except OSError as exc:
            stream.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return None
            raise

    def _require_current(self, data):
        try:
            changed = self._closed or self._read() != data
        except (ValueError, OSError) as exc:
            raise _OCRCheckError("invalid_config", "本地 OCR 配置读取失败") from exc
        if changed:
            raise _OCRCheckError("disabled", "本地 OCR 配置已变化或已关闭")

    async def _send_image(self, process, data, image):
        self._require_current(data)
        header = {"model_dir": data["model_dir"], "image_bytes": len(image)}
        try:
            process.stdin.write(json.dumps(header).encode() + b"\n")
            view = memoryview(image)
            for offset in range(0, len(view), 256 * 1024):
                process.stdin.write(view[offset : offset + 256 * 1024])
                await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            # 子进程可能提前返回结构化错误，仍读完它的协议回执。
            pass
        finally:
            process.stdin.close()

    async def _launch_worker(self, settings, data):
        self._require_current(data)
        return await asyncio.create_subprocess_exec(
            settings["python"],
            "-I",
            "-B",
            str(self.plugin_root / "core/local_ocr_worker.py"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_subprocess_kwargs(),
        )

    async def _run_recognition(self, data, image):
        self._require_current(data)
        run_slot = self._try_run_slot()
        if run_slot is None:
            return self._failure("busy", "本地 OCR 正忙，请稍后重试")
        spawn = None

        async def reap():
            try:
                process = await spawn
            except (OSError, _OCRCheckError):
                return
            await self._finish_process(process)

        try:
            settings = self._settings(data["engine"], data["python"], data["model_dir"])
            resources = await asyncio.to_thread(resource_snapshot)
            if not resources["ok"]:
                return self._failure("resources", resources["message"])
            spawn = asyncio.create_task(self._launch_worker(settings, data))
            process = await asyncio.shield(spawn)
            output, _ = await self._collect(process, lambda: self._send_image(process, data, image))
            if not output and process.returncode != 0:
                return self._failure("worker_error", "本地 OCR 子进程异常退出")
            result = json.loads(output.decode("utf-8"))
            if not isinstance(result, dict):
                raise ValueError("本地 OCR 子进程返回格式无效")
            if process.returncode != 0 or result.get("status") == "local_error":
                code = result.get("code") if result.get("status") == "local_error" else None
                message = WORKER_FAILURE_MESSAGES.get(code) if isinstance(code, str) else None
                return self._failure("worker_error", message or "本地 OCR 子进程异常退出")
            state = result.get("recognition_state")
            if result.get("status") != "ok" or state not in ("accepted", "partial", "rejected"):
                raise ValueError("本地 OCR 子进程返回格式无效")
            return {
                **result,
                "ok": state == "accepted",
                "state": state,
                "message": (
                    "本地 OCR 识别完成"
                    if state == "accepted"
                    else "本地识别字段不完整，请重发清晰原图或改用文字输入"
                ),
            }
        finally:
            try:
                if spawn is not None:
                    await self._complete_cleanup(reap())
            finally:
                run_slot.close()

    @staticmethod
    async def _finish_recognition(task):
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def recognize(self, image: bytes, *, expected_revision: int | None = None) -> dict:
        if self._closed:
            return self._failure("closed", "本地 OCR 已关闭")
        try:
            data = self._read()
        except (ValueError, OSError):
            return self._failure("invalid_config", "本地 OCR 配置读取失败")

        def failure(state, message):
            return {
                **self._failure(state, message),
                "configuration_revision": data["revision"],
            }

        # 面板的确认只授权当时看到的配置；聊天入口不传修订号，仍使用当前配置。
        if expected_revision is not None and (
            type(expected_revision) is not int or expected_revision != data["revision"]
        ):
            return failure("revision_conflict", "本地 OCR 配置已变化，请重新读取并确认试识别")
        if not data["enabled"]:
            return failure("disabled", "本地 OCR 未启用")
        if data["check_ok"] is not True:
            return failure("unchecked", "请先检查本地 OCR 配置")
        if not isinstance(image, bytes) or not image or len(image) > MAX_IMAGE_BYTES:
            return failure("invalid_image", "图片不能为空且不能超过 10MiB")
        if self._busy:
            return failure("busy", "本地 OCR 正忙，请稍后重试")
        loop = asyncio.get_running_loop()
        stop, settled = loop.create_future(), loop.create_future()
        self._recognition = (stop, settled)
        task = asyncio.create_task(self._run_recognition(data, image))
        try:
            done, _ = await asyncio.wait(
                (task, stop), timeout=RECOGNIZE_TIMEOUT, return_when=asyncio.FIRST_COMPLETED
            )
            if stop in done:
                result = self._failure("disabled", "本地 OCR 配置已变化或已关闭")
            elif task in done:
                result = task.result()
            else:
                result = self._failure("timeout", "本地 OCR 识别超时，请稍后重试或改用文字输入")
        except _OCRCheckError as exc:
            state = exc.code if exc.code in ("disabled", "invalid_config") else "worker_error"
            result = self._failure(state, str(exc))
        except (OSError, ValueError, RecursionError):
            result = self._failure("worker_error", "本地 OCR 子进程启动失败或返回无效回执")
        finally:
            try:
                await self._complete_cleanup(self._finish_recognition(task))
            finally:
                self._recognition = None
                settled.set_result(None)
        try:
            self._require_current(data)
        except _OCRCheckError as exc:
            return failure(exc.code, str(exc))
        return {**result, "configuration_revision": data["revision"]}

    async def close(self):
        self._closed = True
        await self._complete_cleanup(self._close_owned())

    async def _close_owned(self):
        checks = list(self._check_tasks)
        for task in checks:
            self._cancel_check_once(task)
        await self._stop_active()
        await asyncio.gather(*checks, return_exceptions=True)
