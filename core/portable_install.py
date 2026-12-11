"""完整模拟引擎运行包的下载与校验。"""

from __future__ import annotations

import asyncio
import json
import ntpath
import platform
import re
import sys
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath, PureWindowsPath

from .logging_compat import private_httpx_stream

# 验收包只含服务、冻结输入和原生模块。按成员读取，既不信任归档路径也不解压符号链接。
MAX_BUNDLE_SIZE = 60 * 1024 * 1024
MAX_UNPACKED_SIZE = 160 * 1024 * 1024
RUST_RUNTIME = "rust-standalone"
RUST_BINARY = "wfcore-server"
SHA256 = re.compile(r"[a-f0-9]{64}")
UPSTREAM_REVISION = "d62e4ae56387e241d512dcf9176f3bfd3d426de7"
UPSTREAM_DATA = (
    "https://raw.githubusercontent.com/superexboom/warframe-weapon-loadout-build/"
    + UPSTREAM_REVISION
)


class InstallIssue(ValueError):
    """插件安装诊断及其结构化面板回执。"""

    def __init__(self, detail_code: str, message: str, *, diagnostic: str = "", **params):
        super().__init__(message)
        self.detail_code = detail_code
        self.params = params
        self.diagnostic = diagnostic


RELEASE_REPO = "https://github.com/skyti1437/warframe-damage-engine"
RELEASE_DOWNLOAD = RELEASE_REPO + "/releases/download/"
RELEASE_MANIFEST = RELEASE_REPO + "/releases/latest/download/release-rust.json"
SUPPORTED_RUST_PLATFORMS = frozenset(
    ("darwin-arm64", "linux-x86_64", "linux-arm64", "windows-x86_64")
)
FINGERPRINT_FORMAT = re.compile(r"[a-f0-9]{16}")
DATA_VERSION_FORMAT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
UPSTREAM_FORMAT = re.compile(r"[A-Fa-f0-9]{40}")
UPSTREAM_REPO = "https://raw.githubusercontent.com/superexboom/warframe-weapon-loadout-build"
MAX_RELEASE_MANIFEST_SIZE = 64 * 1024


@dataclass(frozen=True)
class EngineIdentity:
    fingerprint: str
    data_version: str

    def fields(self):
        return {"engineFingerprint": self.fingerprint, "buildLabel": self.data_version}


@dataclass(frozen=True)
class RustRelease:
    tag: str
    identity: EngineIdentity
    upstream: str | None
    digest: str
    name: str
    sha256: str
    size: int

    @property
    def url(self):
        return RELEASE_DOWNLOAD + self.tag + "/" + self.name


def engine_identity(fingerprint, data_version):
    if not (
        isinstance(fingerprint, str)
        and FINGERPRINT_FORMAT.fullmatch(fingerprint)
        and isinstance(data_version, str)
        and DATA_VERSION_FORMAT.fullmatch(data_version)
        and ".." not in data_version
    ):
        raise ValueError("运行包指纹或数据标记无效")
    return EngineIdentity(fingerprint, data_version)


def rust_binary_for(plat: str) -> str:
    return RUST_BINARY + ".exe" if plat.startswith("windows-") else RUST_BINARY


def _windows_reserved(name: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return ":" in name or name.endswith((".", " ")) or PureWindowsPath(name).is_reserved()


def parse_rust_release(data, platform):
    try:
        identity = engine_identity(data["engineFingerprint"], data["dataVersion"])
        tag = "portable-rust-" + identity.fingerprint
        upstream = data.get("upstream")
        digest = data["runtimeDigest"]
        fields = {
            "runtime": RUST_RUNTIME,
            "upstream": upstream,
            "dataVersion": identity.data_version,
            "runtimeDigest": digest,
        }
        assets = data["assets"]
        if (
            data["tag"] != tag
            or data["binary"] != RUST_BINARY
            or upstream is not None
            and not UPSTREAM_FORMAT.fullmatch(upstream)
            or not FINGERPRINT_FORMAT.fullmatch(digest)
            or data["runtime"] != RUST_RUNTIME
            or not isinstance(assets, dict)
        ):
            raise ValueError
        for key in SUPPORTED_RUST_PLATFORMS & assets.keys():
            asset = assets[key]
            if (
                asset["platform"] != key
                or asset["binary"] != rust_binary_for(key)
                or asset["name"] != "portable-rust-" + key + ".zip"
                or asset["fingerprint"] != identity.fingerprint
                or not SHA256.fullmatch(asset["sha256"])
                or type(asset["size"]) is not int
                or not 0 < asset["size"] <= MAX_BUNDLE_SIZE
                or any(asset.get(field) != value for field, value in fields.items())
            ):
                raise ValueError
    except (KeyError, ValueError, TypeError):
        raise InstallIssue("release_manifest_invalid", "独立引擎发行清单字段无效") from None
    if platform not in SUPPORTED_RUST_PLATFORMS or platform not in assets:
        raise InstallIssue("platform_unsupported", "当前平台暂无匹配的公开运行包")
    asset = assets[platform]
    return RustRelease(
        tag, identity, upstream, digest, asset["name"], asset["sha256"], asset["size"]
    )


async def fetch_rust_release(client):
    async with private_httpx_stream(client, "GET", RELEASE_MANIFEST) as response:
        response.raise_for_status()
        payload = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=8192):
            payload.extend(chunk)
            if len(payload) > MAX_RELEASE_MANIFEST_SIZE:
                raise InstallIssue("release_manifest_invalid", "独立引擎发行清单超过体积上限")
    try:
        data = json.loads(payload)
    except ValueError:
        raise InstallIssue("release_manifest_invalid", "独立引擎发行清单不是合法 JSON") from None
    return parse_rust_release(data, current_platform())


def read_bundle_manifest(path, digest):
    # 手动导入先校验管理员提供的摘要，再接受包内身份。
    with checked_bundle(path, digest) as stream, zipfile.ZipFile(stream) as archive:
        entry = archive.getinfo("manifest.json")
        if entry.file_size > MAX_RELEASE_MANIFEST_SIZE:
            raise InstallIssue("manifest_invalid", "独立引擎运行包清单超过体积上限")
        value = json.loads(archive.read(entry))
    if not isinstance(value, dict):
        raise InstallIssue("manifest_invalid", "独立引擎运行包清单无效")
    return value


def current_platform() -> str:
    machine = platform.machine().lower()
    if sys.platform == "linux":
        machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    if sys.platform == "win32":
        return "windows-" + ("x86_64" if machine == "amd64" else machine)
    return f"{sys.platform}-{machine}"


def installed_runtime(release_dir: Path) -> str:
    try:
        manifest = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        return "python"
    return (
        RUST_RUNTIME
        if isinstance(manifest, dict) and manifest.get("runtime") == RUST_RUNTIME
        else "python"
    )


def portable_command(release_dir: Path, *args: str) -> tuple[str, ...]:
    try:
        manifest = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        manifest = {}
    if not isinstance(manifest, dict):
        raise InstallIssue("manifest_invalid", "独立引擎运行包清单无效")
    if manifest.get("runtime") == RUST_RUNTIME:
        platform = current_platform()
        binary = release_dir / rust_binary_for(platform)
        if (
            manifest.get("platform") != platform
            or manifest.get("binary") != binary.name
            or not binary.is_file()
        ):
            raise InstallIssue("executable_invalid", "独立引擎运行包的启动程序无效")
        return (str(binary), *args)
    return (sys.executable, "launch.py", *args)


async def download_file(client, url, path, limit, expected=None, *, progress=None):
    digest = sha256()
    count = 0
    async with private_httpx_stream(client, "GET", url) as response:
        response.raise_for_status()
        with path.open("wb") as output:
            async for block in response.aiter_bytes(chunk_size=256 * 1024):
                count += len(block)
                if count > limit:
                    raise InstallIssue("download_size_limit", "引擎下载文件超过体积上限")
                digest.update(block)
                output.write(block)
                if progress is not None:
                    progress(count, limit)
    if expected is not None and digest.hexdigest() != expected:
        raise InstallIssue("download_digest", f"引擎文件摘要不一致（{path.name}）", file=path.name)
    return count


async def download_inputs(
    client, dest, files, remaining, *, revision=UPSTREAM_REVISION, progress=None
):
    base = UPSTREAM_REPO + "/" + revision
    slots = asyncio.Semaphore(4)
    completed = 0

    async def fetch(name, digest):
        nonlocal completed
        async with slots:
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            size = await download_file(client, f"{base}/{name}", path, remaining, digest)
            completed += 1
            if progress is not None:
                progress(completed, len(files))
            return size

    sizes = await asyncio.gather(
        *(fetch(name, digest) for name, digest in files.items()), return_exceptions=True
    )
    for size in sizes:
        if isinstance(size, Exception):
            raise size
    if sum(sizes) > remaining:
        raise InstallIssue("data_size_limit", "引擎数据超过安装体积上限")


@contextmanager
def checked_bundle(bundle, expected):
    if not SHA256.fullmatch(expected):
        raise InstallIssue("bundle_digest_required", "请填写收到的运行包 SHA-256")
    if bundle.stat().st_size > MAX_BUNDLE_SIZE:
        raise InstallIssue("bundle_size_limit", "独立引擎运行包体积超过安装上限")
    with bundle.open("rb") as stream:
        digest = sha256()
        while block := stream.read(1024 * 1024):
            digest.update(block)
        if digest.hexdigest() != expected:
            raise InstallIssue("bundle_digest_mismatch", "运行包 SHA-256 不一致")
        stream.seek(0)
        yield stream


def unpack(
    bundle,
    dest,
    expected,
    fingerprint,
    data_version,
    *,
    upstream_revision=UPSTREAM_REVISION,
    runtime_digest=None,
    require_rust=False,
):
    with checked_bundle(bundle, expected) as stream:
        with zipfile.ZipFile(stream) as archive:
            members = archive.infolist()
            names = {m.filename for m in members}
            size = sum(m.file_size for m in members)
            if len(names) != len(members) or size > MAX_UNPACKED_SIZE:
                raise InstallIssue(
                    "archive_entries_invalid", "独立引擎运行包文件有重复或超过解包上限"
                )
            if archive.getinfo("manifest.json").file_size > MAX_RELEASE_MANIFEST_SIZE:
                raise InstallIssue("manifest_invalid", "独立引擎运行包清单超过体积上限")
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict):
                raise InstallIssue("manifest_invalid", "独立引擎运行包清单无效")
            runtime = manifest.get("runtime", "python")
            if require_rust and runtime != RUST_RUNTIME:
                raise InstallIssue("rust_bundle_required", "请换用纯 Rust 运行包")
            if runtime == RUST_RUNTIME:
                try:
                    identity = engine_identity(
                        manifest.get("fingerprint"), manifest.get("dataVersion")
                    )
                except ValueError as exc:
                    raise InstallIssue("manifest_invalid", str(exc)) from None
                host_platform = current_platform()
                binary = rust_binary_for(host_platform)
                if (
                    identity.fingerprint != fingerprint
                    or identity.data_version != data_version
                    or manifest.get("platform") != host_platform
                    or manifest.get("binary") != binary
                    or runtime_digest is not None
                    and manifest.get("runtimeDigest") != runtime_digest
                ):
                    raise InstallIssue(
                        "rust_manifest_mismatch", "独立引擎运行包的版本、系统或启动程序不匹配"
                    )
                required = {
                    binary,
                    "LICENSE",
                    "THIRD_PARTY_NOTICES.md",
                    f"data/export/{data_version}/incarnon_defaults.json",
                }
            elif runtime == "python":
                if (
                    manifest["fingerprint"] != fingerprint
                    or manifest["dataVersion"] != data_version
                    or manifest["platform"] != f"{sys.platform}-{platform.machine()}"
                    or manifest["python"] != f"{sys.version_info.major}.{sys.version_info.minor}"
                ):
                    raise InstallIssue(
                        "python_manifest_mismatch", "独立引擎运行包的版本、系统或 Python ABI 不匹配"
                    )
                required = {
                    "launch.py",
                    "LICENSE",
                    "THIRD_PARTY_NOTICES.md",
                    "portable-views.json",
                    "analysis-statics.json",
                    "app.py",
                }
            else:
                raise InstallIssue("runtime_unknown", "独立引擎运行包的运行时类型未知")
            files = manifest["files"]
            if not isinstance(files, dict):
                raise InstallIssue("file_list_invalid", "运行包文件清单无效")
            upstream = manifest.get("upstreamFiles", [])
            if not isinstance(upstream, list) or len(upstream) > 64:
                raise InstallIssue("upstream_list_invalid", "上游数据清单无效")
            revision = manifest.get("upstream")
            if (
                runtime == RUST_RUNTIME
                and revision is not None
                and (not isinstance(revision, str) or not UPSTREAM_FORMAT.fullmatch(revision))
            ):
                raise InstallIssue("manifest_invalid", "运行包的上游数据提交无效")
            if upstream and (
                revision is None
                or revision != upstream_revision
                or any(
                    not isinstance(name, str) or not name.startswith("data/") for name in upstream
                )
                or len(upstream) != len(set(upstream))
                or not set(upstream) <= files.keys()
            ):
                raise InstallIssue("upstream_list_mismatch", "上游数据清单不符")
            external = {name: files[name] for name in upstream}
            # 新旧包都用文件清单声明随包数据，进化默认值始终随包提供。
            packed = files.keys() - external.keys()
            if names != (packed | {"manifest.json"}) or not required <= packed:
                raise InstallIssue("manifest_incomplete", "独立引擎运行包清单不完整")
            for name, expected_sha in files.items():
                part = PurePosixPath(name)
                if (
                    part.is_absolute()
                    or ".." in part.parts
                    or part.as_posix() != name
                    or "\\" in name
                    or sys.platform == "win32"
                    and any(_windows_reserved(item) for item in part.parts)
                    or not isinstance(expected_sha, str)
                    or not SHA256.fullmatch(expected_sha)
                ):
                    raise InstallIssue(
                        "archive_member_invalid", "独立引擎运行包含无效路径或文件摘要"
                    )
                if name in external:
                    continue
                raw = archive.read(name)
                if sha256(raw).hexdigest() != expected_sha:
                    raise InstallIssue("archive_member_digest", "独立引擎运行包内的文件摘要不符")
                file = dest / part
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(raw)

            if runtime == RUST_RUNTIME and sys.platform != "win32":
                (dest / binary).chmod(0o755)
            (dest / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            return external, MAX_UNPACKED_SIZE - size
