"""冻结资产清单、事务安装与同代读取。运行时持久化仅使用显式注入的官方数据目录。"""

from __future__ import annotations

import errno
import hashlib
import ipaddress
import json
import lzma
import os
import re
import stat
import time
import threading
import unicodedata
import uuid
import zipfile
import zlib
from contextlib import ExitStack, aclosing, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO
from urllib.parse import urljoin, urlsplit


from . import __version__, paths
from .logging_compat import logger, redact_httpcore_trace

if TYPE_CHECKING:
    import asyncio

MANIFEST = "asset_packs.json"
OFFICIAL_BASE = "https://github.com/skyti1437/Warframe-SDJK-Assets/releases/download"
OFFICIAL_CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
# 只有发布包内的静态名称/键表可以成为绑定依据。
BASE_TABLES = {
    "aliases.json",
    "de/name_bilingual.json",
    "de/zh_ext.json",
    "portable_display_names.json",
    "de/name_en.json",
    "de/name_zh.json",
    "de/languages_en.json",
    "de/languages_zh.json",
    "wiki_effect_zh.json",
    "legacy_term_ids.json",
}
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_EXTRACTED = 256 * 1024 * 1024
BLOCK = 64 * 1024
RECEIPT = ".asset-receipt.json"
ID = re.compile(r"[a-z][a-z0-9-]{0,47}")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
SHA = re.compile(r"[a-fA-F0-9]{64}")
URL_SEGMENT = re.compile(r"[A-Za-z0-9_~-][A-Za-z0-9._~-]*")
HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
FONT_MAGIC = {".otf": {b"OTTO"}, ".ttf": {b"\0\1\0\0", b"true"}, ".ttc": {b"ttcf"}}
TEXT = {".txt", ".md"}
SUFFIXES = {
    "skin": {".png", ".json", ".md"},
    "font": FONT_MAGIC.keys() | TEXT,
    "wiki": {".json"} | TEXT,
    "locale": {".json"} | TEXT,
}
REDIRECTS = {301, 302, 303, 307, 308}
_DIR_FD_WRITES = (
    os.name == "posix"
    and {os.open, os.mkdir, os.stat, os.rename, os.unlink, os.rmdir} <= os.supports_dir_fd
    and os.listdir in os.supports_fd
    and os.stat in os.supports_follow_symlinks
)


class AssetPackError(ValueError):
    """稳定且可对面板公开的错误码，不携带 URL、查询串或本地路径。"""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class LocalePackDisplay:
    id: str
    config_value: str
    html_lang: str
    native_name: str
    font_pack_id: str | None
    download_hint: str
    suffixes: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Descriptor:
    pack_id: str
    kind: str
    version: str
    min_plugin_version: str
    base_fingerprints: dict[str, str]
    download_urls: tuple[str, ...]
    archive_sha256: str
    archive_max_bytes: int
    extracted_max_bytes: int
    files: dict[str, str]
    panel_locale: LocalePackDisplay | None = None
    locale_protocol: int | None = None

    @property
    def target(self) -> tuple[str, str]:
        return self.pack_id, self.version


@dataclass(eq=False)
class _InstallJob:
    state: dict
    automatic: bool


def _version(value) -> tuple[int, ...]:
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise AssetPackError("invalid_manifest")
    return tuple(map(int, value.split(".")))


def _digest(value) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise AssetPackError("invalid_manifest")
    return value.lower()


def _cap(value, limit: int) -> int:
    if type(value) is not int or not 0 < value <= limit:
        raise AssetPackError("invalid_manifest")
    return value


def _https(url: str, *, query=False):
    try:
        if not isinstance(url, str) or any(ord(c) <= 32 or ord(c) >= 127 for c in url):
            raise ValueError
        parts = urlsplit(url)
        host = parts.hostname
        if (
            parts.scheme != "https"
            or not host
            or parts.port not in (None, 443)
            or parts.username is not None
            or parts.password is not None
            or "#" in url
            or "\\" in url
            or (not query and "?" in url)
        ):
            raise ValueError
        try:
            host = ipaddress.ip_address(host)
        except ValueError:
            if len(host) > 253 or not all(HOST_LABEL.fullmatch(p) for p in host.split(".")):
                raise ValueError from None
        if "%" in str(host) or parts.netloc.endswith(":"):
            raise ValueError
        if parts.path and not all(URL_SEGMENT.fullmatch(p) for p in parts.path[1:].split("/")):
            raise ValueError
        return parts
    except ValueError:
        raise AssetPackError("invalid_url") from None


def normalize_mirror_base(value: str) -> str:
    """校验配置的 HTTPS 镜像前缀，空值表示关闭配置镜像。"""
    if not isinstance(value, str) or len(value) > 2000:
        raise AssetPackError("invalid_mirror")
    value = value.strip()
    if not value:
        return ""
    try:
        parts = _https(value.removesuffix("/"))
        return f"https://{parts.netloc.lower()}{parts.path}"
    except AssetPackError:
        raise AssetPackError("invalid_mirror") from None


def _member_parts(name: str) -> tuple[str, ...]:
    if not isinstance(name, str):
        raise AssetPackError("unsafe_member")
    parts = tuple(name.split("/"))
    if any(
        not part
        or part in (".", "..")
        or part.endswith((".", " "))
        or part.casefold() == RECEIPT
        or re.search(r'[\\:\x00-\x1f\x7f<>|"?*]', part)
        or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])", part.split(".")[0], re.I)
        for part in parts
    ):
        raise AssetPackError("unsafe_member")
    return parts


def _path_keys(tree: dict, parts: tuple[str, ...], *, directory: bool) -> None:
    """同时检查文件和隐式父目录的大小写及 Unicode 规范化别名。"""
    for size in range(1, len(parts) + 1):
        actual = parts[:size]
        key = tuple(unicodedata.normalize("NFC", p.casefold()) for p in actual)
        entry = (actual, directory or size < len(parts))
        if tree.setdefault(key, entry) != entry:
            raise AssetPackError("member_collision")


_LOCALE_DISPLAY_FIELDS = {
    "id",
    "config_value",
    "html_lang",
    "native_name",
    "font_pack_id",
    "download_hint",
}


def _locale_display(row, kind: str, protocol) -> LocalePackDisplay | None:
    if row is None:
        return None
    if (
        kind != "locale"
        or not isinstance(row, dict)
        or row.keys() - {"suffixes", "aliases"} != _LOCALE_DISPLAY_FIELDS
        or (protocol == 3 and not {"suffixes", "aliases"} <= row.keys())
    ):
        raise AssetPackError("invalid_manifest")
    for key, pattern in (
        ("id", r"[a-z][a-z0-9]{0,15}"),
        ("config_value", r"[a-z][a-z0-9]{0,15}"),
        ("html_lang", r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*"),
    ):
        if not isinstance(row[key], str) or not re.fullmatch(pattern, row[key]):
            raise AssetPackError("invalid_manifest")
    name, font = row["native_name"], row["font_pack_id"]
    if (
        not isinstance(name, str)
        or not name.strip()
        or not name.isprintable()
        or not isinstance(row["download_hint"], str)
        or not row["download_hint"].isprintable()
        or row["download_hint"].count("{size}") != 1
        or (font is not None and (not isinstance(font, str) or not ID.fullmatch(font)))
    ):
        raise AssetPackError("invalid_manifest")
    from .i18n import LocaleSpec

    aliases = row.get("aliases", [])
    suffixes = row.get("suffixes", [row["id"]])
    try:
        if not isinstance(aliases, list) or not isinstance(suffixes, list):
            raise ValueError("locale aliases")
        spec = LocaleSpec(row["id"], row["config_value"], row["html_lang"], name, aliases, suffixes)
    except ValueError:
        raise AssetPackError("invalid_manifest") from None
    return LocalePackDisplay(**{**row, "suffixes": spec.suffixes, "aliases": spec.aliases})


def _descriptor(row: dict) -> Descriptor:
    if not isinstance(row, dict) or (set(row) - {"panel_locale", "locale_protocol"}) != {
        "pack_id",
        "kind",
        "version",
        "schema",
        "min_plugin_version",
        "base_fingerprints",
        "download_urls",
        "archive_sha256",
        "archive_max_bytes",
        "extracted_max_bytes",
        "files",
    }:
        raise AssetPackError("invalid_manifest")
    pack_id, kind = row["pack_id"], row["kind"]
    protocol = row.get("locale_protocol")
    if (
        not isinstance(pack_id, str)
        or not ID.fullmatch(pack_id)
        or not isinstance(kind, str)
        or kind not in SUFFIXES
        or type(row["schema"]) is not int
        or row["schema"] != 1
        or (
            "locale_protocol" in row
            and (kind != "locale" or type(protocol) is not int or protocol not in (1, 2, 3))
        )
        or (protocol == 3 and row.get("panel_locale") is None)
    ):
        raise AssetPackError("invalid_manifest")
    _version(row["version"])
    _version(row["min_plugin_version"])
    base = row["base_fingerprints"]
    if (
        not isinstance(base, dict)
        or (kind not in ("font", "skin") and not base)
        or base.keys() - BASE_TABLES
    ):
        raise AssetPackError("invalid_manifest")
    urls = row["download_urls"]
    if not isinstance(urls, list) or not urls or not isinstance(urls[0], str):
        raise AssetPackError("invalid_manifest")
    if kind == "skin":
        if not pack_id.startswith("skin-") or base:
            raise AssetPackError("invalid_manifest")
        lead = "https://github.com/skyti1437/Warframe-SDJK-Skins/releases/download/"
    else:
        lead = OFFICIAL_BASE + "/"
    frozen = urls[0].removeprefix(lead).split("/")
    if not urls[0].startswith(lead) or len(frozen) != 2 or not frozen[1].endswith(".zip"):
        raise AssetPackError("invalid_manifest")
    suffix = "/" + "/".join(frozen)
    for url in urls:
        _https(url)
        if not url.endswith(suffix) or not url[: -len(suffix)].removeprefix("https://"):
            raise AssetPackError("invalid_manifest")
    if len(set(urls)) != len(urls):
        raise AssetPackError("invalid_manifest")
    if not isinstance(row["files"], list) or not row["files"]:
        raise AssetPackError("invalid_manifest")
    files, tree = {}, {}
    for member in row["files"]:
        if not isinstance(member, dict) or set(member) != {"path", "sha256"}:
            raise AssetPackError("invalid_manifest")
        name = member["path"]
        parts = _member_parts(name)
        if name in files or Path(parts[-1]).suffix not in SUFFIXES[kind]:
            raise AssetPackError("invalid_manifest")
        _path_keys(tree, parts, directory=False)
        files[name] = _digest(member["sha256"])
    return Descriptor(
        pack_id,
        kind,
        row["version"],
        row["min_plugin_version"],
        {name: _digest(digest) for name, digest in base.items()},
        tuple(urls),
        _digest(row["archive_sha256"]),
        _cap(row["archive_max_bytes"], MAX_ARCHIVE),
        _cap(row["extracted_max_bytes"], MAX_EXTRACTED),
        files,
        _locale_display(row.get("panel_locale"), kind, protocol),
        protocol,
    )


def validate_manifest(data: object) -> dict[tuple[str, str], Descriptor]:
    """校验发布清单结构，不读运行副本、不联网、不写盘。"""
    if (
        not isinstance(data, dict)
        or set(data) != {"schema", "packs"}
        or type(data["schema"]) is not int
        or data["schema"] != 1
        or not isinstance(data["packs"], list)
    ):
        raise AssetPackError("invalid_manifest")
    descriptors, kinds = {}, {}
    try:
        for row in data["packs"]:
            desc = _descriptor(row)
            if desc.target in descriptors or kinds.setdefault(desc.pack_id, desc.kind) != desc.kind:
                raise AssetPackError("invalid_manifest")
            descriptors[desc.target] = desc
        latest = {}
        for desc in sorted(descriptors.values(), key=lambda d: _version(d.version)):
            latest[desc.pack_id] = desc
        from .i18n import BUILTIN_REGISTRY, LocaleRegistry, LocaleSpec

        catalog_specs = []
        for desc in latest.values():
            if display := desc.panel_locale:
                if display.font_pack_id and kinds.get(display.font_pack_id) != "font":
                    raise AssetPackError("invalid_manifest")
                catalog_specs.append(
                    LocaleSpec(
                        display.id,
                        display.config_value,
                        display.html_lang,
                        display.native_name,
                        display.aliases,
                        display.suffixes,
                    )
                )
        if catalog_specs:
            LocaleRegistry((*BUILTIN_REGISTRY.specs.values(), *catalog_specs))
    except (AssetPackError, ValueError):
        raise AssetPackError("invalid_manifest") from None
    return descriptors


def _unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key")
    return data


def _invalid_constant(_):
    raise ValueError("invalid JSON constant")


def parse_manifest(raw: bytes) -> dict[tuple[str, str], Descriptor]:
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise AssetPackError("invalid_manifest") from None
    return validate_manifest(data)


def _check_type(info, is_type) -> None:
    if not is_type(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise AssetPackError("unsafe_storage")


def _path_stat(path):
    if os.name == "nt":
        # Windows lstat 仍可能跟随非名称替代型重解析点。
        import ctypes
        from ctypes import wintypes

        attrs = ctypes.WinDLL("kernel32", use_last_error=True).GetFileAttributesW
        attrs.argtypes = [wintypes.LPCWSTR]
        attrs.restype = wintypes.DWORD
        flags = attrs(os.fsdecode(path))
        if flags == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        if flags & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise AssetPackError("unsafe_storage")
    return os.lstat(path)


def _directory(path: Path) -> Path:
    _check_type(_path_stat(path), stat.S_ISDIR)
    return path


def _regular(path, dir_fd=None):
    info = (
        _path_stat(path) if dir_fd is None else os.stat(path, dir_fd=dir_fd, follow_symlinks=False)
    )
    _check_type(info, stat.S_ISREG)
    return info


def _read_file(path, dir_fd=None) -> BinaryIO:
    before = _regular(path, dir_fd)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    flags_extra = nofollow | getattr(os, "O_NONBLOCK", 0)
    stream = open(
        path, "rb", opener=lambda name, flags: os.open(name, flags | flags_extra, dir_fd=dir_fd)
    )
    try:
        opened = os.fstat(stream.fileno())
        _check_type(opened, stat.S_ISREG)
        if not os.path.samestat(before, opened) or (
            not nofollow and not os.path.samestat(_regular(path, dir_fd), opened)
        ):
            raise AssetPackError("unsafe_storage")
    except BaseException:
        stream.close()
        raise
    return stream


def load_manifest(package_data: Path) -> dict[tuple[str, str], Descriptor]:
    """读取显式发布根中的清单，拒绝其管理路径上的符号链接。"""
    try:
        with _read_file(_directory(package_data) / MANIFEST) as stream:
            return parse_manifest(stream.read())
    except OSError:
        raise AssetPackError("manifest_unavailable") from None


def _member(root: Path, name: str) -> Path:
    parts = _member_parts(name)
    for part in parts[:-1]:
        root = _directory(root / part)
    return root / parts[-1]


def _require_write_support() -> None:
    if not _DIR_FD_WRITES or not getattr(os, "O_NOFOLLOW", 0) or not getattr(os, "O_DIRECTORY", 0):
        raise AssetPackError("storage_unavailable")


@contextmanager
def _open_dir(name, parent=None):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise AssetPackError("unsafe_storage") from None
        raise
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _subdir(root, parts, *, create=False):
    with ExitStack() as stack:
        for name in parts:
            if isinstance(root, Path):
                root = _directory(root / name)
                continue
            if create:
                try:
                    os.mkdir(name, mode=0o700, dir_fd=root)
                except FileExistsError:
                    pass
            root = stack.enter_context(_open_dir(name, root))
        yield root


def _open_at(folder, name):
    return _read_file(folder / name) if isinstance(folder, Path) else _read_file(name, folder)


def _entries(folder) -> set[str]:
    return set(os.listdir(folder))


def _same_entry(parent, name, fd):
    return os.path.samestat(os.stat(name, dir_fd=parent, follow_symlinks=False), os.fstat(fd))


def _file_identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns, info.st_mtime_ns)


def _declared_tree(desc: Descriptor) -> dict[tuple[str, ...], set[str]]:
    tree = {(): {RECEIPT}}
    for name in desc.files:
        parts = _member_parts(name)
        for index, part in enumerate(parts):
            tree.setdefault(parts[:index], set()).add(part)
    return tree


def _remove_verified_file(parent, name, expected, holding) -> None:
    with _open_at(parent, name) as stream:
        found = os.fstat(stream.fileno())
        if _file_identity(found) != _file_identity(expected):
            raise AssetPackError("unmanaged_entries")
        # 先移入本次清理专用目录，再核对实际移入的对象。改名会更新 ctime。
        os.rename(name, name, src_dir_fd=parent, dst_dir_fd=holding)
        moved = os.stat(name, dir_fd=holding, follow_symlinks=False)
        if os.path.samestat(found, moved) and (found.st_size, found.st_mtime_ns) == (
            moved.st_size,
            moved.st_mtime_ns,
        ):
            _unlink(holding, name)
            return
        if stat.S_ISREG(moved.st_mode):
            try:
                os.link(name, name, src_dir_fd=holding, dst_dir_fd=parent, follow_symlinks=False)
            except (OSError, NotImplementedError):
                pass  # 原位置可能已被占用，保留专用目录中的内容。
            else:
                _unlink(holding, name)
        raise AssetPackError("unmanaged_entries")


def _remove_declared(root, desc, *, identities=None, holding=None) -> None:
    tree = _declared_tree(desc)
    if identities is not None:
        for parts, allowed in tree.items():
            with _subdir(root, parts) as parent:
                if _entries(parent) - allowed:
                    raise AssetPackError("unmanaged_entries")
    for parts in sorted(tree, key=len, reverse=True):
        try:
            with _subdir(root, parts) as parent:
                names = _entries(parent)
                if identities is not None and (
                    names - tree[parts] or not os.path.samestat(os.fstat(parent), identities[parts])
                ):
                    raise AssetPackError("unmanaged_entries")
                for name in names & tree[parts]:
                    entry = (*parts, name)
                    if entry in tree:
                        continue
                    if identities is None:
                        _regular(name, parent)
                        _unlink(parent, name)
                    else:
                        _remove_verified_file(parent, name, identities[entry], holding)
                if _entries(parent):
                    raise AssetPackError("unmanaged_entries")
                if parts:
                    with _subdir(root, parts[:-1]) as ancestor:
                        _remove_empty(ancestor, parts[-1], parent)
        except FileNotFoundError:
            continue


def _remove_empty(parent, name, fd) -> None:
    try:
        if not _same_entry(parent, name, fd):
            raise AssetPackError("unmanaged_entries")
        os.rmdir(name, dir_fd=parent)
    except OSError as exc:
        if exc.errno in (errno.EEXIST, errno.ENOTEMPTY):
            raise AssetPackError("unmanaged_entries") from None
        raise


def _hash(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    while chunk := stream.read(BLOCK):
        digest.update(chunk)
    return digest.hexdigest()


async def _file_work(function, /, *args, **kwargs):
    """取消时等待线程交还文件句柄，再退出目录上下文或释放安装锁。"""
    import asyncio
    from .store import finish_write

    return await finish_write(asyncio.to_thread(function, *args, **kwargs))


def _create_file(folder, name, mode, **kwargs):
    return open(
        name,
        mode,
        opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW, 0o600, dir_fd=folder),
        **kwargs,
    )


def _unlink(folder, name) -> None:
    try:
        os.unlink(name, dir_fd=folder)
    except FileNotFoundError:
        pass


def _atomic_json(folder, name, data, *, check=None) -> None:
    tmp = f".{uuid.uuid4().hex}.tmp"
    f = _create_file(folder, tmp, "x", encoding="utf-8")
    with f:
        try:
            json.dump(data, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
            if check is not None:
                check()
            if not _same_entry(folder, tmp, f.fileno()):
                raise AssetPackError("operation_conflict")
            os.replace(tmp, name, src_dir_fd=folder, dst_dir_fd=folder)
        finally:
            try:
                if _same_entry(folder, tmp, f.fileno()):
                    _unlink(folder, tmp)
            except FileNotFoundError:
                pass


def _archive_members(z: zipfile.ZipFile, desc: Descriptor):
    ancestors = {
        parent.as_posix()
        for name in desc.files
        for parent in Path(name).parents
        if parent != Path(".")
    }
    tree, seen, payload = {}, set(), {}
    total = 0
    for info in z.infolist():
        directory = info.is_dir()
        name = info.orig_filename.removesuffix("/") if directory else info.orig_filename
        parts = _member_parts(name)
        _path_keys(tree, parts, directory=directory)
        if name in seen:
            raise AssetPackError("member_collision")
        seen.add(name)
        mode = info.external_attr >> 16
        if (
            info.flag_bits & 1
            or stat.S_IFMT(mode) not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
            or (not directory and mode & 0o111)
            or (directory and info.file_size)
        ):
            raise AssetPackError("unsafe_member")
        if directory:
            if name not in ancestors:
                raise AssetPackError("unexpected_member")
            continue
        if Path(name).suffix not in SUFFIXES[desc.kind]:
            raise AssetPackError("unsafe_member")
        total += info.file_size
        if total > desc.extracted_max_bytes:
            raise AssetPackError("extracted_too_large")
        payload[name] = info
    if payload.keys() != desc.files.keys():
        raise AssetPackError("unexpected_member")
    return payload


def _check_content(name: str, f: BinaryIO) -> None:
    suffix = Path(name).suffix
    f.seek(0)
    try:
        if suffix in FONT_MAGIC:
            if f.read(4) not in FONT_MAGIC[suffix]:
                raise AssetPackError("invalid_member_content")
        elif suffix == ".json":
            json.loads(f.read().decode("utf-8"), parse_constant=_invalid_constant)
    except AssetPackError:
        raise
    except (ValueError, RecursionError):
        raise AssetPackError("invalid_member_content") from None


def _extract(archive: BinaryIO, target: int, desc: Descriptor) -> int:
    total = 0
    try:
        with zipfile.ZipFile(archive) as z:
            for name, info in _archive_members(z, desc).items():
                parts = _member_parts(name)
                digest = hashlib.sha256()
                with (
                    _subdir(target, parts[:-1], create=True) as parent,
                    z.open(info) as source,
                    _create_file(parent, parts[-1], "x+b") as dest,
                ):
                    while chunk := source.read(BLOCK):
                        total += len(chunk)
                        if total > desc.extracted_max_bytes:
                            raise AssetPackError("extracted_too_large")
                        digest.update(chunk)
                        dest.write(chunk)
                    if digest.hexdigest() != desc.files[name]:
                        raise AssetPackError("member_sha_mismatch")
                    _check_content(name, dest)
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        RuntimeError,
        EOFError,
        lzma.LZMAError,
        zlib.error,
    ) as exc:
        raise AssetPackError("invalid_archive") from exc
    return total


def _private_mirror_transport():
    import asyncio
    import socket

    import httpx

    class _PrivateMirrorTransport(httpx.AsyncBaseTransport):
        """只用于已检查过的配置镜像路径，固定一次解析并保留原域名 SNI。"""

        def __init__(self):
            self.transport = httpx.AsyncHTTPTransport(trust_env=False)

        async def handle_async_request(self, request):
            host = request.url.host
            try:
                ip = str(ipaddress.ip_address(host))
            except ValueError:
                infos = await asyncio.get_running_loop().getaddrinfo(
                    host, 443, type=socket.SOCK_STREAM
                )
                if not infos:
                    raise httpx.ConnectError("mirror DNS unavailable")
                ip = str(ipaddress.ip_address(infos[0][4][0]))
            if "%" in ip:
                raise httpx.ConnectError("invalid mirror address")
            request.extensions["sni_hostname"] = host
            request.url = request.url.copy_with(host=ip)
            return await self.transport.handle_async_request(request)

        async def aclose(self):
            await self.transport.aclose()

    return _PrivateMirrorTransport()


def _asset_download_transport(transport):
    import httpx

    class Transport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            query = request.extensions.pop("asset_query")
            wire = httpx.Request(
                request.method,
                request.url.copy_with(query=query or None),
                headers=request.headers,
                stream=request.stream,
                extensions={**request.extensions, "trace": redact_httpcore_trace},
            )
            response = await transport.handle_async_request(wire)
            response.extensions.pop("reason_phrase", None)
            return response

        async def aclose(self):
            await transport.aclose()

    return Transport()


class PackSnapshot:
    def __init__(self, version: str, members: dict[str, BinaryIO]):
        self.version = version
        self.members = tuple(members)
        self._streams = members

    def read_bytes(self, name: str) -> bytes:
        f = self._streams[name]
        f.seek(0)
        return f.read()


class AssetPackManager:
    def __init__(
        self,
        data_dir: Path | None,
        *,
        package_data: Path | None = None,
        settings=None,
        plugin_version: str = __version__,
        transport=None,
        clock=time.monotonic,
    ):
        import asyncio

        self.package_data = paths.PKG_DATA if package_data is None else Path(package_data)
        self.data_dir = Path(data_dir).absolute() if data_dir is not None else None
        self.settings = settings if settings is not None else dict
        self.plugin_version = plugin_version
        self.transport = transport
        self.clock = clock
        self._locks: dict[str, asyncio.Lock] = {}
        self._locale_mutations = asyncio.Lock()
        self._jobs: dict[tuple[str, str], tuple[_InstallJob, asyncio.Task]] = {}
        self._uploads: dict[asyncio.Task, str] = {}
        self._failures: dict[tuple[str, str], tuple[int, float, str]] = {}
        self._states: dict[str, dict] = {}
        self._cleanup_errors: dict[str, str] = {}
        self._base_cache: dict[Path, tuple[tuple, str]] = {}
        self._closing = False
        self._snapshot_lock = threading.RLock()
        self._snapshot_cache: dict[str, tuple] = {}
        self._snapshot_errors: dict[str, str] = {}
        self._published_kinds = None

    def descriptor_ids(self, kind: str) -> tuple[str, ...]:
        with self._snapshot_lock:
            if self._closing:
                return ()
            try:
                stamp = _file_identity(_path_stat(self.package_data / MANIFEST))
            except OSError:
                self._published_kinds = None
                return ()
            cached = self._published_kinds
            if cached is None or cached[0] != stamp:
                packs = {}
                manifest = load_manifest(self.package_data)
                for desc in manifest.values():
                    packs.setdefault(desc.kind, set()).add(desc.pack_id)
                cached = self._published_kinds = (
                    stamp,
                    {key: tuple(sorted(ids)) for key, ids in packs.items()},
                    tuple(desc for desc in self._latest(manifest).values() if desc.panel_locale),
                )
            return cached[1].get(kind, ())

    @staticmethod
    def _latest(descriptors):
        latest = {}
        for desc in sorted(descriptors.values(), key=lambda d: (d.pack_id, _version(d.version))):
            latest[desc.pack_id] = desc
        return latest

    def release_cached_data(self):
        with self._snapshot_lock:
            self._snapshot_cache.clear()
            self._base_cache.clear()
            self._snapshot_errors.clear()

    def locale_catalog(self):
        with self._snapshot_lock:
            self.descriptor_ids("locale")
            return self._published_kinds[2] if self._published_kinds and not self._closing else ()

    def locale_snapshot(self, pack_id):
        from .i18n import _decode_locale

        return self.snapshot_value(
            pack_id,
            lambda snap: _decode_locale(pack_id, snap, self._descriptor(pack_id, snap.version)),
        )

    def _locale_candidate(self, desc, version):
        from .i18n import _decode_locale

        try:
            with ExitStack() as stack:
                members = {}
                for name, digest in desc.files.items():
                    parts = _member_parts(name)
                    parent = stack.enter_context(_subdir(version, parts[:-1]))
                    stream = stack.enter_context(_open_at(parent, parts[-1]))
                    if _hash(stream) != digest:
                        raise AssetPackError("version_conflict")
                    members[name] = stream
                return _decode_locale(desc.pack_id, PackSnapshot(desc.version, members), desc)
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            if isinstance(exc, AssetPackError):
                raise
            logger.warning("Locale pack %s %s rejected: %s", desc.pack_id, desc.version, exc)
            raise AssetPackError("invalid_locale") from None

    def _check_locale_activation(self, desc, candidate):
        from .i18n import locale_registry

        with self._snapshot_lock:
            views = [
                view
                for pack_id in self.descriptor_ids("locale")
                if pack_id != desc.pack_id and (view := self.locale_snapshot(pack_id)) is not None
            ]
            try:
                locale_registry((*views, candidate), self.locale_catalog())
            except ValueError as exc:
                logger.warning("Locale pack %s %s rejected: %s", desc.pack_id, desc.version, exc)
                raise AssetPackError("locale_conflict") from None

    def _descriptor(self, pack_id: str, version: str | None = None) -> Descriptor:
        if not isinstance(pack_id, str) or not ID.fullmatch(pack_id):
            raise AssetPackError("invalid_pack_id")
        descriptors = load_manifest(self.package_data)
        if version is not None:
            desc = descriptors.get((pack_id, version))
        else:
            desc = max(
                (d for d in descriptors.values() if d.pack_id == pack_id),
                key=lambda d: _version(d.version),
                default=None,
            )
        if desc is None:
            raise AssetPackError("unknown_pack")
        return desc

    def _compatible(self, desc: Descriptor, *, cached=False, rehash=True) -> None:
        if _version(self.plugin_version) < _version(desc.min_plugin_version):
            raise AssetPackError("plugin_incompatible")
        for name, expected in desc.base_fingerprints.items():
            try:
                path = _member(_directory(self.package_data), name)
                with _read_file(path) as stream:
                    key = _file_identity(os.fstat(stream.fileno()))
                    previous = self._base_cache.get(path)
                    if (cached or not rehash) and previous and previous[0] == key:
                        actual = previous[1]
                    elif rehash:
                        actual = _hash(stream)
                        self._base_cache[path] = (key, actual)
                    else:
                        actual = None
            except (OSError, AssetPackError):
                raise AssetPackError("base_unavailable") from None
            if actual != expected:
                raise AssetPackError("base_mismatch")

    def _storage_root(self) -> Path:
        root = self.data_dir
        if root is None:
            raise AssetPackError("storage_unavailable")
        try:
            _directory(root)
            if root.name == "..":
                root = root.resolve(strict=True)
            else:
                root = root.parent.resolve(strict=True) / root.name
        except FileNotFoundError:
            raise AssetPackError("storage_unavailable") from None
        if root.is_relative_to(paths.PKG_DATA.parent.parent.resolve()) or root.is_relative_to(
            self.package_data.resolve()
        ):
            raise AssetPackError("storage_unavailable")
        return root

    def _pack_dir(self, pack_id: str) -> Path:
        return _directory(_directory(self._storage_root() / "assets") / pack_id)

    @contextmanager
    def _open_pack_dir(self, pack_id: str, *, create=False):
        _require_write_support()
        root = self._storage_root()
        with (
            _open_dir(root.anchor) as anchor,
            _subdir(anchor, root.parts[1:]) as base,
            _subdir(base, ("assets",), create=create) as assets,
            _subdir(assets, (pack_id,), create=create) as folder,
        ):
            yield base, assets, folder

    def _check_pack_identity(self, pack_id: str, directories) -> None:
        try:
            with self._open_pack_dir(pack_id) as current:
                if all(
                    os.path.samestat(os.fstat(a), os.fstat(b)) for a, b in zip(current, directories)
                ):
                    return
        except (OSError, AssetPackError):
            pass
        raise AssetPackError("operation_conflict")

    def _pointer(self, folder) -> dict:
        try:
            stream = _open_at(folder, "active.json")
        except FileNotFoundError:
            return {"current": None, "previous": None}
        try:
            with stream:
                data = json.load(stream, object_pairs_hook=_unique_object)
            if (
                not isinstance(data, dict)
                or set(data) != {"current", "previous"}
                or data["current"] is None
                or data["current"] == data["previous"]
            ):
                raise ValueError
            for version in data.values():
                if version is not None:
                    _version(version)
        except (OSError, ValueError, RecursionError):
            raise AssetPackError("invalid_pointer") from None
        return data

    def _installed(self, folder, desc: Descriptor, *, verify=False, identities=None) -> dict:
        with ExitStack() as stack:
            try:
                version = stack.enter_context(_subdir(folder, (desc.version,)))
            except FileNotFoundError:
                raise AssetPackError("not_installed") from None
            return self._receipt(version, desc, verify=verify, identities=identities)

    def _receipt(self, version, desc: Descriptor, *, verify=False, identities=None) -> dict:
        try:
            with _open_at(version, RECEIPT) as f:
                receipt = json.load(f, object_pairs_hook=_unique_object)
                if identities is not None:
                    identities[(RECEIPT,)] = os.fstat(f.fileno())
            if (
                not isinstance(receipt, dict)
                or receipt.get("pack_id") != desc.pack_id
                or receipt.get("version") != desc.version
                or receipt.get("archive_sha256") != desc.archive_sha256
                or receipt.get("source") not in ("official", "mirror", "local")
                or type(receipt.get("archive_bytes")) is not int
                or not 0 < receipt["archive_bytes"] <= desc.archive_max_bytes
                or type(receipt.get("extracted_bytes")) is not int
                or not 0 <= receipt["extracted_bytes"] <= desc.extracted_max_bytes
                or receipt.get("members") != len(desc.files)
            ):
                raise ValueError
            tree = _declared_tree(desc)
            for parts, expected in tree.items():
                with _subdir(version, parts) as parent:
                    if _entries(parent) != expected:
                        raise ValueError
                    if identities is not None:
                        identities[parts] = os.fstat(parent)
            size = 0
            for name, digest in desc.files.items():
                parts = _member_parts(name)
                with _subdir(version, parts[:-1]) as parent:
                    if verify:
                        with _open_at(parent, parts[-1]) as f:
                            st = os.fstat(f.fileno())
                            if _hash(f) != digest:
                                raise ValueError
                    else:
                        st = (
                            _regular(parent / parts[-1])
                            if isinstance(parent, Path)
                            else _regular(parts[-1], parent)
                        )
                if st.st_mode & 0o111:
                    raise ValueError
                size += st.st_size
                if identities is not None:
                    identities[parts] = st
            if size != receipt["extracted_bytes"]:
                raise ValueError
        except (OSError, ValueError, RecursionError):
            raise AssetPackError("version_conflict") from None
        return receipt

    def _check_open(self):
        if self._closing:
            raise AssetPackError("closed")

    def _check_target(self, desc: Descriptor, *, rehash=True):
        self._check_open()
        if self._descriptor(*desc.target) != desc:
            raise AssetPackError("manifest_changed")
        self._compatible(desc, rehash=rehash)

    def _auto_disabled(self, job):
        return (
            job is not None
            and job.automatic
            and self.settings().get("asset_auto_download", True) is False
        )

    @staticmethod
    def _transport(private: bool, *, official_proxy: str = ""):
        if private:
            return _private_mirror_transport()
        from .api_client import font_url_transport, official_asset_proxy_transport

        if official_proxy:
            return official_asset_proxy_transport(official_proxy)
        return font_url_transport(proxy="")

    async def _stream(self, client, url, *, official, base="", archive_limit, job):
        import httpx

        base_parts = _https(base) if base else None
        for hop in range(4):
            parts = _https(url, query=official and hop > 0)
            if official:
                if hop and parts.hostname not in OFFICIAL_CDN:
                    raise AssetPackError("redirect_denied")
            elif (
                parts.hostname != base_parts.hostname
                or (parts.port or 443) != (base_parts.port or 443)
                or not parts.path.startswith(base_parts.path + "/")
            ):
                raise AssetPackError("redirect_denied")
            target = httpx.URL(url)
            if self._auto_disabled(job):
                raise AssetPackError("auto_disabled")
            async with client.stream(
                "GET",
                target.copy_with(query=None),
                headers={"Accept-Encoding": "identity"},
                extensions={"asset_query": target.query},
            ) as r:
                if r.status_code in REDIRECTS:
                    location = r.headers.get("location", "")
                    if not location or hop == 3:
                        raise AssetPackError("redirect_denied")
                    # 检查相对地址原文，避免 urljoin 吞掉越级或控制字符。
                    try:
                        if (
                            any(ord(c) <= 32 or ord(c) >= 127 for c in location)
                            or "\\" in location
                            or any(p in (".", "..") for p in urlsplit(location).path.split("/"))
                        ):
                            raise ValueError
                        url = urljoin(url, location)
                    except ValueError:
                        raise AssetPackError("redirect_denied") from None
                    continue
                if r.status_code != 200:
                    retryable = r.status_code in (404, 429) or 500 <= r.status_code < 600
                    raise AssetPackError("http_unavailable" if retryable else "http_error")
                if r.headers.get("content-encoding", "identity").lower() != "identity":
                    raise AssetPackError("invalid_response")
                length = r.headers.get("content-length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,18}", length) or int(length) > archive_limit
                ):
                    raise AssetPackError("archive_too_large")
                received = 0
                async for chunk in r.aiter_raw(BLOCK):
                    received += len(chunk)
                    yield chunk
                if length is not None and received != int(length):
                    raise AssetPackError("invalid_response")
                return

    async def _receive(self, out: BinaryIO, chunks, desc: Descriptor) -> int:
        def reset():
            out.seek(0)
            out.truncate()

        def write(chunk):
            digest.update(chunk)
            out.write(chunk)

        await _file_work(reset)
        size, digest = 0, hashlib.sha256()
        pending = bytearray()
        async for chunk in chunks:
            self._check_open()
            if not isinstance(chunk, bytes):
                raise AssetPackError("invalid_stream")
            size += len(chunk)
            if size > desc.archive_max_bytes:
                raise AssetPackError("archive_too_large")
            if len(chunk) < BLOCK:
                pending.extend(chunk)
                if len(pending) < BLOCK:
                    continue
                chunk = bytes(pending)
                pending.clear()
            elif pending:
                await _file_work(write, pending)
                pending.clear()
            await _file_work(write, chunk)
        if pending:
            await _file_work(write, pending)
        if digest.hexdigest() != desc.archive_sha256:
            raise AssetPackError("archive_sha_mismatch")
        await _file_work(out.seek, 0)
        return size

    async def _download(self, out: BinaryIO, desc: Descriptor, job):
        import asyncio

        import httpx

        deadline = asyncio.get_running_loop().time() + 90
        settings = self.settings()
        base = normalize_mirror_base(settings.get("asset_mirror_base_url", ""))
        suffix = (
            "/" + desc.download_urls[0].split("/")[-2] + "/" + desc.download_urls[0].split("/")[-1]
        )
        sources = dict.fromkeys((*desc.download_urls, *((base + suffix,) if base else ())))
        unavailable = False
        for index, url in enumerate(sources):
            official = index == 0
            mirror_base = "" if official else url.removesuffix(suffix)
            private = bool(
                not official
                and base
                and url == base + suffix
                and settings.get("allow_private_urls") is True
                and _https(url).hostname not in OFFICIAL_CDN | {"github.com"}
            )
            if self._auto_disabled(job):
                raise AssetPackError("auto_disabled")
            try:
                async with httpx.AsyncClient(
                    transport=_asset_download_transport(
                        self.transport(private)
                        if self.transport is not None
                        else self._transport(
                            private,
                            official_proxy=str(settings.get("proxy") or "").strip()
                            if official
                            else "",
                        )
                    ),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(15, connect=8),
                ) as client:
                    async with aclosing(
                        self._stream(
                            client,
                            url,
                            official=official,
                            base=mirror_base,
                            archive_limit=desc.archive_max_bytes,
                            job=job,
                        )
                    ) as chunks:
                        size = await asyncio.wait_for(
                            self._receive(out, chunks, desc),
                            timeout=max(0, deadline - asyncio.get_running_loop().time()),
                        )
                return size, "official" if official else "mirror"
            except (httpx.RequestError, asyncio.TimeoutError):
                if asyncio.get_running_loop().time() >= deadline:
                    break
            except AssetPackError as exc:
                if exc.code != "http_unavailable":
                    raise
                unavailable = True
                if asyncio.get_running_loop().time() >= deadline:
                    break
        raise AssetPackError("http_error" if unavailable else "network_error")

    def _cleanup(self, directories, pack_id: str, retain: set) -> None:
        self._check_pack_identity(pack_id, directories)
        folder = directories[-1]
        for name in _entries(folder):
            if name in retain or not VERSION.fullmatch(name):
                continue
            try:
                desc = self._descriptor(pack_id, name)
                identities = {}
                self._installed(folder, desc, verify=True, identities=identities)
            except AssetPackError as exc:
                if exc.code in ("version_conflict", "unsafe_storage"):
                    raise AssetPackError("unmanaged_entries") from None
                continue
            except FileNotFoundError:
                continue
            holding_name = f".cleanup-{uuid.uuid4().hex}"
            os.mkdir(holding_name, mode=0o700, dir_fd=folder)
            with _open_dir(holding_name, folder) as holding:
                try:
                    with _open_dir(name, folder) as version:
                        _remove_declared(version, desc, identities=identities, holding=holding)
                        _remove_empty(folder, name, version)
                except AssetPackError as exc:
                    if exc.code == "unsafe_storage":
                        raise AssetPackError("unmanaged_entries") from None
                    raise
                finally:
                    if not _entries(holding):
                        _remove_empty(folder, holding_name, holding)

    @contextmanager
    def _stage(self, folder, desc):
        name = f".install-{uuid.uuid4().hex}"
        os.mkdir(name, mode=0o700, dir_fd=folder)
        with _open_dir(name, folder) as work:
            try:
                os.mkdir("payload", mode=0o700, dir_fd=work)
                with _open_dir("payload", work) as payload:
                    try:
                        yield name, work, payload
                    finally:
                        try:
                            if _same_entry(work, "payload", payload):
                                _remove_declared(payload, desc)
                                _remove_empty(work, "payload", payload)
                        except FileNotFoundError:
                            pass  # 成功发布后 payload 已改名为版本目录。
            finally:
                _unlink(work, "archive.part")
                try:
                    _remove_empty(folder, name, work)
                except FileNotFoundError:
                    pass

    async def _prepare(self, desc, directories, *, stream, validate_only, installed, job):
        folder = directories[-1]
        with self._stage(folder, desc) as (name, work, payload):
            # 接收、摘要校验和解压使用同一个已打开的归档句柄。
            with _create_file(work, "archive.part", "x+b") as archive:
                if stream is None:
                    size, source = await self._download(archive, desc, job)
                else:
                    size, source = await self._receive(archive, stream, desc), "local"
                self._check_open()

                def unpack():
                    extracted = _extract(archive, payload, desc)
                    candidate = (
                        self._locale_candidate(desc, payload) if desc.kind == "locale" else None
                    )
                    return extracted, candidate

                extracted, candidate = await _file_work(unpack)
            await _file_work(self._check_target, desc)
            if candidate is not None:
                await _file_work(self._check_locale_activation, desc, candidate)
            received = {
                "pack_id": desc.pack_id,
                "version": desc.version,
                "source": source,
                "archive_bytes": size,
                "archive_sha256": desc.archive_sha256,
                "extracted_bytes": extracted,
                "members": len(desc.files),
            }
            if not validate_only and not installed:
                self._check_pack_identity(desc.pack_id, directories)
                await _file_work(_atomic_json, payload, RECEIPT, received)
                await _file_work(self._receipt, payload, desc, verify=True)
                self._check_open()
                self._check_pack_identity(desc.pack_id, directories)
                try:
                    if not _same_entry(folder, name, work) or not _same_entry(
                        work, "payload", payload
                    ):
                        raise AssetPackError("operation_conflict")
                except FileNotFoundError:
                    raise AssetPackError("operation_conflict") from None
                if desc.version in _entries(folder):
                    raise AssetPackError("version_conflict")
                os.rename("payload", desc.version, src_dir_fd=work, dst_dir_fd=folder)
            return received, candidate

    def _activate(self, directories, desc, pointer, candidate=None):
        self._check_target(desc)
        folder = directories[-1]

        def check():
            # 校验写指针时文件身份仍与线程里通过哈希的基表相同。
            self._check_target(desc, rehash=False)
            self._check_pointer(desc.pack_id, directories, pointer)

        with self._snapshot_lock if desc.kind == "locale" else nullcontext():
            if desc.kind == "locale":
                with _subdir(folder, (desc.version,)) as version:
                    self._receipt(version, desc, verify=True)
                    if candidate is None:
                        candidate = self._locale_candidate(desc, version)
                self._check_locale_activation(desc, candidate)
            _atomic_json(
                folder,
                "active.json",
                {"current": desc.version, "previous": pointer["current"]},
                check=check,
            )

    def _check_pointer(self, pack_id, directories, pointer):
        if self._pointer(directories[-1]) != pointer:
            raise AssetPackError("operation_conflict")
        self._check_pack_identity(pack_id, directories)

    async def _apply(self, desc: Descriptor, *, stream=None, validate_only=False, job=None) -> dict:
        await _file_work(self._check_target, desc)
        with self._open_pack_dir(desc.pack_id, create=True) as directories:
            folder = directories[-1]
            if validate_only:
                received, _ = await self._prepare(
                    desc, directories, stream=stream, validate_only=True, installed=False, job=job
                )
                return received
            pointer = self._pointer(folder)
            if job is not None and job.automatic and desc.version in pointer.values():
                return {"state": "skipped", "active_version": pointer["current"]}
            receipt = candidate = None
            try:
                receipt = await _file_work(self._installed, folder, desc, verify=True)
            except AssetPackError as exc:
                if exc.code != "not_installed":
                    raise
            if receipt is None or stream is not None:
                # 上传即使目标已安装也要完整验本次流。
                received, candidate = await self._prepare(
                    desc,
                    directories,
                    stream=stream,
                    validate_only=False,
                    installed=receipt is not None,
                    job=job,
                )
                if receipt is None:
                    receipt = received
            if pointer["current"] != desc.version:
                await _file_work(self._activate, directories, desc, pointer, candidate)
                try:
                    await _file_work(
                        self._cleanup, directories, desc.pack_id, {desc.version, pointer["current"]}
                    )
                except (OSError, AssetPackError) as exc:
                    self._cleanup_errors[desc.pack_id] = (
                        "unmanaged_entries"
                        if isinstance(exc, AssetPackError) and exc.code == "unmanaged_entries"
                        else "cleanup_failed"
                    )
                else:
                    self._cleanup_errors.pop(desc.pack_id, None)
            else:
                self._check_pointer(desc.pack_id, directories, pointer)
            return {**receipt, "active_version": desc.version}

    async def _mutate(self, desc, *, stream=None, validate_only=False, job=None):
        import asyncio

        async with (
            self._locks.setdefault(desc.pack_id, asyncio.Lock()),
            self._locale_mutations if desc.kind == "locale" else nullcontext(),
        ):
            if self._auto_disabled(job):
                return {"state": "disabled"}
            try:
                return await self._apply(
                    desc,
                    stream=stream,
                    validate_only=validate_only,
                    job=job,
                )
            except AssetPackError as exc:
                if exc.code == "auto_disabled":
                    return {"state": "disabled"}
                raise
            except OSError:
                raise AssetPackError("storage_error") from None

    async def _network_job(self, desc: Descriptor, job: _InstallJob) -> dict:
        import asyncio

        state = job.state
        try:
            result = await self._mutate(desc, job=job)
        except asyncio.CancelledError:
            result = {"error": "closed"}
            state.update(state="cancelled", last_error="closed")
        except Exception as exc:  # noqa: BLE001 - 后台任务使用脱敏错误，避免泄露签名 URL
            code = exc.code if isinstance(exc, AssetPackError) else "install_failed"
            if code == "install_failed":
                logger.warning("资产包安装异常：%s", type(exc).__name__)
            attempts = self._failures.get(desc.target, (0, 0, ""))[0] + 1
            self._failures[desc.target] = (
                attempts,
                self.clock() + min(3600, 60 * 2 ** min(attempts - 1, 6)),
                code,
            )
            result = {"error": code}
            state.update(state="failed", last_error=code)
        else:
            if result.get("state") != "disabled":
                self._failures.pop(desc.target, None)
            state.update(state=result.get("state", "installed"), last_error=None)
        return {"job_id": state["job_id"], "state": state["state"], **result}

    def _start(self, desc: Descriptor, *, automatic=False):
        import asyncio

        self._check_open()
        running = self._jobs.get(desc.target)
        if running and not running[1].done():
            job, task = running
            if not automatic:
                job.automatic = False
            return {"job_id": job.state["job_id"], "state": "running"}, task
        _, until, error = self._failures.get(desc.target, (0, 0, ""))
        remaining = until - self.clock()
        if remaining > 0:
            return {"state": "cooldown", "error": error, "retry_after": remaining}, None
        try:
            with self._open_pack_dir(desc.pack_id) as directories:
                pointer = self._pointer(directories[-1])
        except FileNotFoundError:
            pointer = {}
        except OSError:
            raise AssetPackError("storage_error") from None
        if automatic and desc.version in (pointer.get("current"), pointer.get("previous")):
            return {}, None
        job_id = uuid.uuid4().hex
        state = {"job_id": job_id, "state": "running", "last_error": None}
        self._states[desc.pack_id] = state
        job = _InstallJob(state, automatic)
        task = asyncio.create_task(self._network_job(desc, job))
        self._jobs[desc.target] = (job, task)

        def forget(done):
            if self._jobs.get(desc.target) == (job, done):
                self._jobs.pop(desc.target)
            if done.cancelled():
                state.update(state="cancelled", last_error="closed")

        task.add_done_callback(forget)
        return {"job_id": job_id, "state": "running"}, task

    async def install_pack(self, pack_id, *, version=None, automatic=False, retry=False, wait=True):
        """提交安装。手动重试与首次提交共用同版本冷却。"""
        import asyncio

        if type(retry) is not bool:
            raise AssetPackError("invalid_retry")
        if automatic and self.settings().get("asset_auto_download", True) is False:
            return {"state": "disabled"}
        self._check_open()
        state, task = self._start(self._descriptor(pack_id, version), automatic=automatic)
        if wait and task is not None:
            try:
                result = await asyncio.shield(task)
            except asyncio.CancelledError:
                if task.cancelled() and self._closing:
                    return {**state, "state": "cancelled", "error": "closed"}
                raise
            error = result.get("error")
            # 保留手动等待入口的兼容性异常，面板非等待入口通过任务状态取结果。
            if not automatic and error in (
                "base_unavailable",
                "base_mismatch",
                "plugin_incompatible",
            ):
                raise AssetPackError(error)
            return result
        return state

    def schedule_auto_downloads(self, pack_ids=None) -> None:
        if self._closing or self.settings().get("asset_auto_download", True) is False:
            return
        try:
            if pack_ids is None:
                pack_ids = sorted({d.pack_id for d in load_manifest(self.package_data).values()})
        except AssetPackError:
            return
        for pack_id in pack_ids:
            try:
                self._start(self._descriptor(pack_id), automatic=True)
            except AssetPackError as exc:
                self._states[pack_id] = {"state": "unavailable", "last_error": exc.code}

    def check_local_import(self, pack_id, *, version=None) -> Descriptor:
        """在宿主解析上传体前检查离线导入入口。"""
        self._check_open()
        desc = self._descriptor(pack_id, version)
        _require_write_support()
        return desc

    async def import_local_archive(self, pack_id, stream, *, version=None, validate_only=False):
        import asyncio

        desc = self.check_local_import(pack_id, version=version)
        task = asyncio.create_task(self._mutate(desc, stream=stream, validate_only=validate_only))
        self._uploads[task] = pack_id
        try:
            result = await task
            if not validate_only:
                self._failures.pop(desc.target, None)
                self._states[pack_id] = {"state": "installed", "last_error": None}
            return result
        finally:
            self._uploads.pop(task, None)

    async def rollback_pack(self, pack_id):
        import asyncio

        self._check_open()
        descriptor = self._descriptor(pack_id)
        _require_write_support()
        lock = self._locks.setdefault(pack_id, asyncio.Lock())
        # 排队中的自动安装在实际取得锁后复核指针。已受理的手动变更需先收尾。
        if (
            lock.locked()
            or any(
                target[0] == pack_id and not job.automatic and not task.done()
                for target, (job, task) in self._jobs.items()
            )
            or any(owner == pack_id and not task.done() for task, owner in self._uploads.items())
        ):
            raise AssetPackError("operation_conflict")
        async with lock, self._locale_mutations if descriptor.kind == "locale" else nullcontext():
            try:
                with self._open_pack_dir(pack_id) as directories:
                    folder = directories[-1]
                    pointer = self._pointer(folder)
                    # 这两版互换后，排队的自动任务仍会被活动/历史指针拦下。
                    if any(
                        target[0] == pack_id
                        and target[1] not in pointer.values()
                        and not task.done()
                        for target, (_, task) in self._jobs.items()
                    ):
                        raise AssetPackError("operation_conflict")
                    version = pointer["previous"]
                    if not version:
                        raise AssetPackError("no_previous_version")
                    desc = self._descriptor(pack_id, version)
                    await _file_work(self._installed, folder, desc, verify=True)
                    await _file_work(self._activate, directories, desc, pointer)
                    return {"active_version": version}
            except FileNotFoundError:
                raise AssetPackError("no_previous_version") from None
            except OSError:
                raise AssetPackError("storage_error") from None

    async def uninstall_pack(self, pack_id):
        """清理受信的本地版本，保留目录内的用户文件。"""
        import asyncio

        self._check_open()
        descriptor = self._descriptor(pack_id)
        _require_write_support()
        async with (
            self._locks.setdefault(pack_id, asyncio.Lock()),
            self._locale_mutations if descriptor.kind == "locale" else nullcontext(),
        ):
            self._check_open()
            try:
                await _file_work(self._uninstall_files, pack_id)
            except FileNotFoundError:
                pass
            except OSError:
                raise AssetPackError("storage_error") from None
            self._states.pop(pack_id, None)
            self._cleanup_errors.pop(pack_id, None)
            self._failures = {key: val for key, val in self._failures.items() if key[0] != pack_id}
            return {"active_version": None}

    def _uninstall_files(self, pack_id):
        with self._open_pack_dir(pack_id) as directories, self._snapshot_lock:
            folder = directories[-1]
            pointer = self._pointer(folder)
            versions = _entries(folder) - {"active.json"}
            for version in sorted(versions):
                if not VERSION.fullmatch(version):
                    raise AssetPackError("unmanaged_entries")
                try:
                    self._installed(folder, self._descriptor(pack_id, version), verify=True)
                except AssetPackError:
                    raise AssetPackError("unmanaged_entries") from None
            self._check_open()
            if pointer["current"]:
                with _open_at(folder, "active.json") as active:
                    expected = os.fstat(active.fileno())
                self._check_pointer(pack_id, directories, pointer)
                name = f".cleanup-{uuid.uuid4().hex}"
                os.mkdir(name, mode=0o700, dir_fd=folder)
                with _open_dir(name, folder) as holding:
                    try:
                        _remove_verified_file(folder, "active.json", expected, holding)
                    finally:
                        if not _entries(holding):
                            _remove_empty(folder, name, holding)
            self._snapshot_cache.pop(pack_id, None)
            self._snapshot_errors.pop(pack_id, None)
            self._cleanup(directories, pack_id, set())
            _remove_empty(directories[-2], pack_id, folder)

    def _snapshot_identity(self, pack_id):
        self._check_open()
        folder = self._pack_dir(pack_id)
        active = folder / "active.json"
        pointer = self._pointer(folder)
        version = pointer["current"]
        if not version:
            raise AssetPackError("not_installed")
        desc = self._descriptor(pack_id, version)
        root = _directory(folder / version)
        members = [_member(root, name) for name in desc.files]
        bases = [_member(self.package_data, name) for name in desc.base_fingerprints]
        files = (active, self.package_data / MANIFEST, root / RECEIPT, *members, *bases)
        return version, tuple(_file_identity(_path_stat(path)) for path in files)

    def snapshot_value(self, pack_id, decode):
        """按活动指针和文件身份缓存一代不可变的消费者数据。"""
        with self._snapshot_lock:
            try:
                identity = self._snapshot_identity(pack_id)
                cached = self._snapshot_cache.get(pack_id)
                if cached is not None and cached[0] == identity:
                    return cached[1]
                with self.open_pack_snapshot(pack_id) as snapshot:
                    value = decode(snapshot)
                # 激活可与解析并行。此请求可以保留已经打开的旧快照，
                # 只有仍指向该代时才把结果发布给下一次请求。
                try:
                    current = self._snapshot_identity(pack_id)
                except (OSError, AssetPackError):
                    current = None
                if self._closing:
                    return None
                if current == identity:
                    self._snapshot_cache[pack_id] = identity, value
                    self._snapshot_errors.pop(pack_id, None)
                return value
            except FileNotFoundError:
                error = (
                    "not_installed"
                    if not (
                        self.data_dir
                        and (self.data_dir / "assets" / pack_id / "active.json").exists()
                    )
                    else "snapshot_unavailable"
                )
            except AssetPackError as exc:
                error = exc.code
            except (OSError, ValueError, TypeError, KeyError):
                error = "snapshot_invalid"
            self._snapshot_cache.pop(pack_id, None)
            self._snapshot_errors[pack_id] = error
            return None

    def snapshot_state(self, pack_id):
        if self._states.get(pack_id, {}).get("state") == "running":
            return "downloading"
        return self._snapshot_errors.get(pack_id, "not_installed")

    @contextmanager
    def open_pack_snapshot(self, pack_id):
        self._check_open()
        self._descriptor(pack_id)
        with ExitStack() as stack:
            try:
                folder = self._pack_dir(pack_id)
                version = self._pointer(folder)["current"]
                if not version:
                    raise AssetPackError("not_installed")
                desc = self._descriptor(pack_id, version)
                self._compatible(desc)
                self._installed(folder, desc)
                root = _directory(folder / version)
                members = {}
                for name, digest in desc.files.items():
                    stream = stack.enter_context(_read_file(_member(root, name)))
                    if _hash(stream) != digest:
                        raise AssetPackError("version_conflict")
                    stream.seek(0)
                    members[name] = stream
            except OSError:
                raise AssetPackError("snapshot_unavailable") from None
            yield PackSnapshot(version, members)

    def _pack_status(self, desc: Descriptor, descriptors) -> dict:
        row = {
            "pack_id": desc.pack_id,
            "kind": desc.kind,
            "target_version": desc.version,
            "target_filename": f"{desc.pack_id}-{desc.version}.zip",
            "target_sha256": desc.archive_sha256,
            "target_max_bytes": desc.archive_max_bytes,
            "release_tag": desc.download_urls[0].split("/")[-2],
            "active_version": None,
            "installed_versions": [],
            "previous_version": None,
            "source": None,
            "archive_bytes": None,
            "extracted_bytes": None,
            "can_rollback": False,
            "state": "idle",
            "last_error": None,
            "retry_after": 0,
            "unknown_entries": [],
        }
        row.update(self._states.get(desc.pack_id, {}))
        if desc.pack_id in self._cleanup_errors:
            row["cleanup_error"] = self._cleanup_errors[desc.pack_id]
        _, until, _ = self._failures.get(desc.target, (0, 0, ""))
        row["retry_after"] = max(0, until - self.clock())
        try:
            folder = self._pack_dir(desc.pack_id)
            pointer = self._pointer(folder)
            current, previous = pointer["current"], pointer["previous"]
            row.update(active_version=current, previous_version=previous)
            for entry in sorted(folder.iterdir()):
                version = entry.name
                if version == "active.json":
                    continue
                candidate = descriptors.get((desc.pack_id, version))
                if candidate is not None:
                    try:
                        receipt = self._installed(folder, candidate)
                        row["installed_versions"].append(version)
                        if version == current:
                            row.update(
                                {
                                    k: receipt[k]
                                    for k in ("source", "archive_bytes", "extracted_bytes")
                                }
                            )
                        if version in (current, previous):
                            self._compatible(candidate, cached=True)
                            if version == previous:
                                row["can_rollback"] = True
                    except AssetPackError as exc:
                        if version in (current, previous):
                            row["last_error"] = exc.code
                        row["unknown_entries"].append(version)
                else:
                    row["unknown_entries"].append(version)
            if current and current not in row["installed_versions"]:
                row["last_error"] = row["last_error"] or "not_installed"
        except FileNotFoundError:
            pass
        except (OSError, AssetPackError) as exc:
            row["last_error"] = exc.code if isinstance(exc, AssetPackError) else "storage_error"
        return row

    def status(self) -> dict:
        result = {
            "asset_auto_download": self.settings().get("asset_auto_download", True) is not False,
            "manifest_status": "ok",
            "packs": [],
        }
        try:
            descriptors = load_manifest(self.package_data)
        except AssetPackError as exc:
            return {**result, "manifest_status": exc.code}
        result["packs"] = [
            self._pack_status(d, descriptors) for d in self._latest(descriptors).values()
        ]
        return result

    def begin_close(self) -> None:
        if not self._closing:
            self._closing = True
            for task in self._tasks():
                task.cancel()

    def _tasks(self):
        return {task for _, task in self._jobs.values() if not task.done()} | self._uploads.keys()

    async def close(self) -> None:
        import asyncio

        self.begin_close()
        await asyncio.gather(
            *(asyncio.shield(task) for task in self._tasks()), return_exceptions=True
        )
        # 面板直接等待的卸载和回滚也可能正在使用目录句柄。
        for lock in tuple(self._locks.values()):
            async with lock:
                pass
