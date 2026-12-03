"""管理员主动部署冻结的本地 OCR 环境并校验配置。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import platform
import re
import sys
import uuid
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx
from packaging.tags import Tag, mac_platforms, sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from .local_ocr import MODEL_HASHES, OCRConflict, _subprocess_kwargs, _terminate, checked_models
from .logging_compat import private_httpx_stream


MAX_ASSET_BYTES = 256 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 1024 * 1024 * 1024
MAX_COMMAND_OUTPUT = 256 * 1024
MARKER = ".local-ocr-installer.json"
OWNER = "warframe-local-ocr-installer-v1"
OFFICIAL_HOSTS = frozenset(
    {
        "pypi.org",
        "files.pythonhosted.org",
        "modelscope.cn",
        "www.modelscope.cn",
        "modelscope.com",
        "www.modelscope.com",
    }
)
MODELSCOPE_ENTRY_HOSTS = frozenset(
    {"modelscope.cn", "www.modelscope.cn", "modelscope.com", "www.modelscope.com"}
)
MODELSCOPE_MODEL_CDN = "cdn-lfs-cn-1.modelscope.cn"
WHEEL_COUNT = 25


PLATFORMS = {
    "linux-x86_64": ("Linux", "x86_64"),
    "windows-x86_64": ("Windows", "AMD64"),
    "darwin-arm64": ("Darwin", "arm64"),
    "linux-arm64": ("Linux", "aarch64"),
}
PURE_WHEEL = Tag("py3", "none", "any")


class UnsupportedPlatform(ValueError):
    """当前宿主不能运行冻结的 OCR 环境。"""


def _platform_key():
    system, machine = platform.system(), platform.machine().lower()
    if system == "Windows":
        native = os.environ.get("PROCESSOR_ARCHITEW6432", machine).lower()
        if machine in {"amd64", "x86_64"} and native in {"amd64", "x86_64"}:
            return "windows-x86_64"
        raise UnsupportedPlatform("Windows 自动部署需要 x86_64 主机和解释器")
    if system == "Darwin":
        if machine == "arm64":
            return "darwin-arm64"
        raise UnsupportedPlatform(
            "macOS 自动部署需要原生 Apple Silicon 解释器，Rosetta x86_64 无法使用"
        )
    if system == "Linux":
        if machine in {"arm64", "aarch64"}:
            return "linux-arm64"
        if machine == "x86_64":
            return "linux-x86_64"
    raise UnsupportedPlatform(f"没有适用于 {system} {machine} 的冻结 wheel")


@lru_cache(maxsize=1)
def _host_tags():
    return frozenset(sys_tags())


def _supported_platform():
    if (
        platform.python_implementation() != "CPython"
        or sys.version_info[:2] != (3, 12)
        or sys.maxsize <= 2**32
    ):
        raise UnsupportedPlatform("自动部署需要 64 位 CPython 3.12")
    key = _platform_key()
    if key.startswith("linux-"):
        baseline = "manylinux_2_28_" + PLATFORMS[key][1]
        requirement = "Linux 需要 glibc 2.28 或更高版本，musl 无法使用"
    elif key == "darwin-arm64":
        baseline = "macosx_14_0_arm64"
        requirement = "Apple Silicon 需要 macOS 14 或更高版本"
    else:
        baseline = "win_amd64"
        requirement = "Windows 需要支持 win_amd64 wheel 的解释器"
    if Tag("cp312", "cp312", baseline) not in _host_tags():
        raise UnsupportedPlatform(requirement)
    return key


@lru_cache(maxsize=4)
def frozen_wheel_tags(key):
    """为最低支持系统生成冻结标签，维护脚本可在任意宿主上选包。"""
    if key == "darwin-arm64":
        platforms = tuple(mac_platforms((14, 0), "arm64"))
    elif key == "windows-x86_64":
        platforms = ["win_amd64"]
    else:
        arch = PLATFORMS[key][1]
        platforms = ["_".join(("manylinux_2", str(minor), arch)) for minor in range(28, 16, -1)]
        platforms.append("manylinux2014_" + arch)
    native = (("cp312", "cp312"), ("cp310", "abi3"), ("cp37", "abi3"))
    tags = [Tag(py, abi, plat) for py, abi in native for plat in platforms]
    return (*tags, PURE_WHEEL)


def platform_assets(manifest, key):
    if not isinstance(manifest, dict):
        raise ValueError("冻结资源清单必须是对象")
    selected = manifest
    alternatives = manifest.get("additional_platforms", {})
    if not isinstance(alternatives, dict):
        raise ValueError("冻结资源平台清单必须是对象")
    if key != "linux-x86_64":
        selected = alternatives.get(key)
    system, machine = PLATFORMS[key]
    if not isinstance(selected, dict) or selected.get("platform") != {
        "system": system,
        "machine": machine,
        "python": "3.12",
    }:
        raise ValueError(f"冻结资源清单缺少正确的平台描述：{key}")
    return selected


def _venv_python(runtime_dir):
    return runtime_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _official_url(url: str) -> tuple[str, str, int | None]:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in OFFICIAL_HOSTS
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.fragment
    ):
        raise ValueError("冻结资源缺少可信官方 HTTPS 地址")
    return parsed.scheme, parsed.hostname, parsed.port or 443


def _redirect_allowed(kind, origin, current_url: str, target_url: str) -> bool:
    """保持同源限制；仅冻结模型允许官方入口直跳实测精确 CDN 对象路径。

    CDN 不加入冻结入口白名单，也不允许其继续跨源跳转；完整文件仍须通过 SHA256。
    """
    try:
        if _official_url(target_url) == origin and _official_url(current_url) == origin:
            return True
    except ValueError:
        pass
    if kind != "models" or origin[1] not in MODELSCOPE_ENTRY_HOSTS:
        return False
    try:
        if _official_url(current_url) != origin:
            return False
        parsed = urlsplit(target_url)
        path = unquote(parsed.path)
        prefix = "/prod/lfs-objects/"
        return (
            parsed.scheme == "https"
            and parsed.hostname == MODELSCOPE_MODEL_CDN
            and parsed.username is None
            and parsed.password is None
            and parsed.port in (None, 443)
            and not parsed.fragment
            and path.startswith(prefix)
            and len(path) > len(prefix)
            and not any(part in (".", "..") for part in path.split("/"))
            and "\\" not in path
        )
    except ValueError:
        return False


async def _finish(task):
    """清理等待不受调用方再次取消打断；原取消由调用方继续传播。"""
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            continue
    return task.result()


class LocalOCRInstaller:
    def __init__(self, data_dir: Path, plugin_root: Path):
        self.root = Path(data_dir) / "riven-ocr"
        self.wheels = self.root / "wheels"
        self.models = self.root / "models"
        self.runtime = self.root / "runtime"
        self.manifest_path = Path(plugin_root) / "core" / "data" / "local_ocr_assets.json"
        self._model_identity = None
        self._models_verified = False
        self._task = None
        self._proc = None
        self._closed = False
        self._downloaded = 0
        self._job = {
            "job_id": uuid.uuid4().hex,
            "state": "idle",
            "progress": 0,
            "message": "尚未执行安装",
        }

    def settings(self):
        return {
            "engine": "rapidocr",
            "python": str(_venv_python(self.runtime)),
            "model_dir": str(self.models),
        }

    def readiness(self, status):
        settings = self.settings()
        managed = (
            all(status.get(key) == value for key, value in settings.items())
            and (self.runtime / MARKER).is_file()
        )
        return {"managed": managed, "installed_ready": managed and self._verified(status)}

    def _verified(self, status):
        if not (
            status.get("ok")
            and status.get("check_ok") is True
            and status.get("models_found")
            and os.access(status["python"], os.X_OK)
            and Path(status["python"]).is_file()
        ):
            return False
        try:
            marker = json.loads((self.runtime / MARKER).read_bytes())
            _, digest = self._platform_manifest()
            if marker != {"owner": OWNER, "manifest_sha256": digest, "state": "succeeded"}:
                return False
            identity = []
            for name in MODEL_HASHES:
                st = (self.models / name).stat()
                identity.append((st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns))
            if identity != self._model_identity:
                try:
                    checked_models(self.models)
                    verified = True
                except (OSError, ValueError):
                    verified = False
                self._model_identity, self._models_verified = identity, verified
            return self._models_verified
        except (OSError, ValueError):
            return False

    def status(self) -> dict:
        return {
            **self._job,
            "code": "ocr.install." + self._job.get("reason_code", self._job["state"]),
            "params": self._job.get("params", {}),
            "running": self._task is not None and not self._task.done(),
            "recommended_python": str(_venv_python(self.runtime))
            if self._job["state"] == "succeeded"
            else "",
            "model_dir": str(self.models),
        }

    @staticmethod
    def _supported() -> bool:
        try:
            _supported_platform()
        except UnsupportedPlatform:
            return False
        return True

    def _platform_manifest(self, key=None):
        content = self.manifest_path.read_bytes()
        manifest = json.loads(content)
        selected = platform_assets(manifest, key or _platform_key())
        if manifest.pop("additional_platforms", {}):
            # 保持旧 Linux 和 Windows 的平台投影、字段顺序及成功标记。
            manifest.update(
                platform=selected["platform"], dependencies=selected.get("dependencies")
            )
            content = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        return manifest, hashlib.sha256(content).hexdigest()

    def _manifest(self):
        key = _supported_platform()
        manifest, digest = self._platform_manifest(key)
        allowed = _host_tags().intersection(frozen_wheel_tags(key))
        files = []
        seen = set()
        wheels = set()
        for kind in ("dependencies", "models"):
            entries = manifest.get(kind)
            expected = WHEEL_COUNT if kind == "dependencies" else len(MODEL_HASHES)
            if not isinstance(entries, list) or len(entries) != expected:
                raise ValueError("冻结资源清单不完整")
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("冻结资源条目不是对象")
                filename = entry.get("filename", "")
                sha = entry.get("sha256", "")
                if (
                    not isinstance(filename, str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", filename)
                    or filename in seen
                    or not isinstance(sha, str)
                    or not re.fullmatch(r"[a-fA-F0-9]{64}", sha)
                ):
                    raise ValueError("冻结资源名称或 SHA256 无效")
                if type(entry.get("bytes")) is not int or not 0 < entry["bytes"] <= MAX_ASSET_BYTES:
                    raise ValueError(f"冻结资源字节数无效：{filename}")
                _, host, _ = _official_url(entry.get("url", ""))
                if kind == "dependencies":
                    name, version, _, tags = parse_wheel_filename(filename)
                    if (
                        tags.isdisjoint(allowed)
                        or host != "files.pythonhosted.org"
                        or urlsplit(entry["url"]).path.rsplit("/", 1)[-1] != filename
                        or not isinstance(entry.get("name"), str)
                        or canonicalize_name(entry["name"]) != name
                        or name in wheels
                        or not isinstance(entry.get("version"), str)
                        or Version(entry["version"]) != version
                    ):
                        raise ValueError(f"冻结依赖的名称、版本、地址或平台标签不匹配：{filename}")
                    wheels.add(name)
                elif MODEL_HASHES.get(filename) != sha.lower():
                    raise ValueError("冻结模型名称或 SHA256 无效")
                seen.add(filename)
                files.append((kind, {**entry, "sha256": sha.lower()}))
        return manifest, files, digest

    async def start(
        self,
        confirm: bool = False,
        *,
        expected_job_id: str | None = None,
        service=None,
        revision=None,
        force=False,
    ) -> dict:
        if self._closed:
            return {**self.status(), "accepted": False, "reason": "closed"}
        if confirm is not True:
            return {**self.status(), "accepted": False, "reason": "confirmation_required"}
        if not isinstance(expected_job_id, str) or expected_job_id != self._job["job_id"]:
            return {**self.status(), "accepted": False, "reason": "job_conflict"}
        if self._task is not None and not self._task.done():
            return {**self.status(), "accepted": False, "reason": "busy"}
        if service is not None:
            status = service.status()
            if revision is None:
                revision = status["revision"]
            if not status.get("ok") or type(revision) is not int or revision != status["revision"]:
                return {**self.status(), "accepted": False, "reason": "revision_conflict"}
            if not force and self.readiness(status)["installed_ready"]:
                return {
                    **self.status(),
                    "accepted": False,
                    "reason": "already_installed",
                    "installed_ready": True,
                }
        # 比较、换代和排队之间不让出事件循环；旧窗口不能重用已消费的状态世代。
        job_id = uuid.uuid4().hex
        try:
            manifest, files, digest = self._manifest()
        except UnsupportedPlatform as exc:
            self._job = {
                "job_id": job_id,
                "state": "unsupported",
                "progress": 0,
                "message": str(exc),
                "message_key": "ocr.setup.unsupported",
                "diagnostic": str(exc),
            }
            return {**self.status(), "accepted": False, "reason": "unsupported"}
        except (OSError, TypeError, ValueError) as exc:
            self._job = {
                "job_id": job_id,
                "state": "failed",
                "progress": 0,
                "message": f"冻结清单不可用：{exc}",
                "reason_code": "invalid_manifest",
                "diagnostic": str(exc),
            }
            return {**self.status(), "accepted": False, "reason": "invalid_manifest"}
        self._job = {
            "job_id": job_id,
            "state": "queued",
            "progress": 0,
            "message": "已确认，准备校验冻结资源",
        }
        self._task = asyncio.create_task(
            self._run(manifest, files, digest, service, revision, force)
        )
        return {**self.status(), "accepted": True}

    async def _cache_matches(self, path: Path, entry) -> bool:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ASSET_BYTES:
            raise ValueError(f"资源不是允许大小的普通文件：{path.name}")
        if path.stat().st_size != entry["bytes"]:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
                await asyncio.sleep(0)
        return digest.hexdigest() == entry["sha256"]

    async def _asset(self, client, kind, entry, *, repair=False):
        directory = self.wheels if kind == "dependencies" else self.models
        if directory.is_symlink():
            raise ValueError("资源缓存目录不能是符号链接")
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / entry["filename"]
        if target.exists() or target.is_symlink():
            if await self._cache_matches(target, entry):
                return
            if not repair:
                raise ValueError(f"已有缓存字节数或 SHA256 不符，未覆盖：{target.name}")
        temporary = directory / ("." + entry["filename"] + "." + uuid.uuid4().hex + ".part")
        url = entry["url"]
        origin = _official_url(url)

        async def download():
            current = url
            for redirect in range(4):
                async with private_httpx_stream(client, "GET", current) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        next_url = urljoin(current, response.headers.get("location", ""))
                        if redirect == 3 or not _redirect_allowed(kind, origin, current, next_url):
                            raise ValueError("资源重定向超出官方同源边界")
                        current = next_url
                        continue
                    response.raise_for_status()
                    declared = response.headers.get("content-length")
                    if declared and int(declared) > MAX_ASSET_BYTES:
                        raise ValueError("资源超过大小上限")
                    digest, size = hashlib.sha256(), 0
                    with temporary.open("xb") as stream:
                        async for chunk in response.aiter_bytes(1024 * 1024):
                            size += len(chunk)
                            self._downloaded += len(chunk)
                            if size > MAX_ASSET_BYTES or self._downloaded > MAX_DOWNLOAD_BYTES:
                                raise ValueError("下载超过大小上限")
                            if size > entry["bytes"]:
                                raise ValueError(f"下载资源字节数不符：{target.name}")
                            digest.update(chunk)
                            stream.write(chunk)
                    if size != entry["bytes"]:
                        raise ValueError(f"下载资源字节数不符：{target.name}")
                    if digest.hexdigest() != entry["sha256"]:
                        raise ValueError(f"下载资源 SHA256 不符：{entry['filename']}")
                    os.replace(temporary, target)
                    return
            raise ValueError("资源重定向过多")

        try:
            await asyncio.wait_for(download(), 90)
        finally:
            temporary.unlink(missing_ok=True)

    async def _stop(self, process):
        _terminate(process)
        try:
            await asyncio.wait_for(process.wait(), 3)
        except asyncio.TimeoutError:
            _terminate(process, force=True)
            await process.wait()
        finally:
            # venv/ensurepip 可能有子进程；进程组只由本次创建，不留下后台安装。
            if os.name == "posix" and type(getattr(process, "pid", None)) is int:
                _terminate(process, force=True)

    async def _command(self, args):
        env = dict(os.environ)
        for name in (
            "PYTHONPATH",
            "PYTHONHOME",
            "VIRTUAL_ENV",
            "PIP_INDEX_URL",
            "PIP_EXTRA_INDEX_URL",
        ):
            env.pop(name, None)
        env.update(
            PYTHONNOUSERSITE="1",
            PIP_NO_INDEX="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
            PIP_CONFIG_FILE=os.devnull,
        )
        spawn = asyncio.create_task(
            asyncio.create_subprocess_exec(
                *map(str, args),
                env=env,
                **_subprocess_kwargs(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
        )
        try:
            process = await asyncio.shield(spawn)
        except asyncio.CancelledError:
            process = await _finish(spawn)
            await _finish(asyncio.create_task(self._stop(process)))
            raise
        self._proc = process
        try:
            output = bytearray()
            while chunk := await process.stdout.read(8192):
                output.extend(chunk)
                if len(output) > MAX_COMMAND_OUTPUT:
                    raise ValueError("安装子进程输出超过上限")
            code = await process.wait()
            text = output.decode("utf-8", errors="replace")
            if code:
                raise ValueError(f"安装子进程失败（exit={code}）：{text[-1200:]}")
            return text
        finally:
            await _finish(asyncio.create_task(self._stop(process)))
            self._proc = None

    async def _versions(self, manifest):
        expected = {entry["name"]: entry["version"] for entry in manifest["dependencies"]}
        script = (
            "import importlib.metadata as m,json,sys; "
            "print(json.dumps({name:m.version(name) for name in json.loads(sys.argv[1])}))"
        )
        actual = json.loads(
            await self._command(
                [
                    _venv_python(self.runtime),
                    "-I",
                    "-B",
                    "-c",
                    script,
                    json.dumps(list(expected)),
                ]
            )
        )
        if actual != expected:
            raise ValueError("隔离运行环境的实际依赖版本与冻结清单不符")

    def _marker(self, digest, state, **extra):
        content = {"owner": OWNER, "manifest_sha256": digest, "state": state, **extra}
        temporary = self.runtime / (MARKER + "." + uuid.uuid4().hex + ".tmp")
        try:
            temporary.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.runtime / MARKER)
        finally:
            temporary.unlink(missing_ok=True)

    async def _runtime(self, manifest, digest, *, repair=False):
        if self.runtime.exists() or self.runtime.is_symlink():
            if self.runtime.is_symlink() or (self.runtime / MARKER).is_symlink():
                raise ValueError("runtime 已存在且是符号链接，未覆盖；请使用手动环境路径")
            try:
                marker = json.loads((self.runtime / MARKER).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError(
                    "runtime 已存在且不属于本安装器，未覆盖；请使用手动环境路径"
                ) from exc
            if not isinstance(marker, dict) or marker.get("owner") != OWNER:
                raise ValueError("已有运行环境不属于本安装器，未覆盖")
            if not repair:
                if marker != {"owner": OWNER, "manifest_sha256": digest, "state": "succeeded"}:
                    raise ValueError(
                        "runtime 已存在但标记/版本不匹配，未覆盖；请检查保留的安装诊断"
                    )
                await self._versions(manifest)
                return
        else:
            self.runtime.mkdir()
        self._marker(digest, "installing")
        try:
            self._job.update(state="creating_venv", progress=70, message="创建专用 Python 虚拟环境")
            await self._command([sys.executable, "-I", "-B", "-m", "venv", self.runtime])
            self._job.update(state="installing", progress=80, message="仅从冻结 wheel 缓存安装依赖")
            await self._command(
                [
                    _venv_python(self.runtime),
                    "-I",
                    "-B",
                    "-m",
                    "pip",
                    "install",
                    *(["--force-reinstall"] if repair else []),
                    "--no-index",
                    "--find-links",
                    self.wheels,
                    "--only-binary=:all:",
                    "--no-deps",
                    *[self.wheels / entry["filename"] for entry in manifest["dependencies"]],
                ]
            )
            await self._versions(manifest)
            self._marker(digest, "succeeded")
        except BaseException as exc:
            self._marker(digest, "failed", error=type(exc).__name__)
            raise

    async def _run(self, manifest, files, digest, service=None, revision=None, force=False):
        self._downloaded = 0

        async def prepare():
            nonlocal revision
            if self.root.is_symlink():
                raise ValueError("部署目录不能是符号链接")
            if force and service is not None:
                current = service.status()
                if all(current.get(k) == v for k, v in self.settings().items()):
                    await service.save({**self.settings(), "revision": revision})
                    revision += 1
            self.root.mkdir(parents=True, exist_ok=True)
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(60, connect=15), follow_redirects=False, trust_env=False
            ) as client:
                for index, (kind, entry) in enumerate(files):
                    self._job.update(
                        state="downloading",
                        progress=int(index * 65 / len(files)),
                        message=f"校验/准备冻结资源：{entry['filename']}",
                        params={"file": entry["filename"]},
                    )
                    await self._asset(client, kind, entry, repair=force)
            await asyncio.wait_for(self._runtime(manifest, digest, repair=force), 300)

        try:
            await asyncio.wait_for(prepare(), 900)
            if service is not None:
                result = await service.save_and_check({**self.settings(), "revision": revision})
                if not result["ok"]:
                    self._job.update(
                        state="failed",
                        reason_code="check_failed",
                        message=result["message"],
                        diagnostic=result.get("code", "ocr.check_failed"),
                    )
                    return
            self._job.update(
                state="succeeded",
                progress=100,
                message="专用环境与模型已准备好",
                reason_code="ready" if service is not None else "succeeded",
            )
        except OCRConflict:
            self._job.update(
                state="failed", reason_code="revision_conflict", message="配置已变化，请重新读取"
            )
        except asyncio.CancelledError:
            self._job.update(
                state="cancelled", reason_code="stopped", message="安装已取消；自建环境诊断已保留"
            )
            raise
        except asyncio.TimeoutError:
            self._job.update(
                state="failed",
                message="资源准备或隔离环境安装超时（单件90秒、安装300秒、整项900秒）",
            )
        except Exception as exc:  # noqa: BLE001 - 后台任务错误必须进入可观察状态
            self._job.update(state="failed", message=f"准备失败：{exc}", diagnostic=str(exc)[:300])

    async def close(self):
        self._closed = True
        task = self._task
        if task is not None and not task.done():
            task.cancel()
        if task is not None:
            cleanup = asyncio.ensure_future(asyncio.gather(task, return_exceptions=True))
            await _finish(cleanup)
            if task.cancelled():
                self._job.update(state="cancelled", reason_code="stopped", message="安装已取消")
