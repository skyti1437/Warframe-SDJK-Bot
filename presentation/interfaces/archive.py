"""校验目录、编辑器草稿和 ZIP。所有路径只作字典键，不解压用户文件。"""

from __future__ import annotations

import base64
import binascii
from copy import deepcopy
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import struct
import zipfile
import zlib

from . import schema
from .schema import Invalid, require

MAX_ZIP = 1_500_000
MAX_DOC = 32768
MAX_ASSET = 384_000
MAX_ROOT = 180_000
MAX_COUNT = 28
MAX_PIXELS = 1_048_576
_NAME = re.compile(
    r"(?:manifest\.json|(?:themes|cards|views|console)/[a-z][a-z0-9-]{0,43}\.json|assets/[a-z][a-z0-9-]{0,31}\.png)"
)


def encoded(raw):
    return base64.b64encode(raw).decode("ascii")


def decoded(text, limit=MAX_ZIP):
    require(type(text) is str and 0 < len(text) <= ((limit + 2) // 3) * 4, "zip", "size")
    try:
        b = base64.b64decode(text, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise Invalid("zip", "encoding") from exc
    require(len(b) <= limit, "zip", "size")
    return b


def serialize(obj):
    return (
        json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "json", "duplicate")
    return result


def _bad_number(_):
    raise ValueError("number")


def _parse(raw, name, *, limit=MAX_DOC, max_digits=7):
    require(0 < len(raw) <= limit, name, "size")
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_bad_number,
            parse_float=_bad_number,
            parse_int=lambda v: int(v) if len(v) <= max_digits else _bad_number(v),
        )
        require(type(doc) is dict, name, "object")
        return doc
    except Invalid as exc:
        raise Invalid(name, exc.reason) from exc
    except json.JSONDecodeError as exc:
        raise Invalid(name, "json", f"{exc.lineno} · {exc.colno}") from exc
    except (RecursionError, TypeError, ValueError, UnicodeError) as exc:
        raise Invalid(name, "json") from exc


def parse_request(raw):
    """在建对象前限制界面包请求。上限包含 base64、清单和框架编码开销。"""
    require(isinstance(raw, bytes), "request", "encoding")
    return _parse(raw, "request", limit=2_500_000, max_digits=16)


def replace_source(document, name, source):
    """按原始文本检查重复键。前端 JSON.parse 会提前覆盖同名的键。"""
    require(
        type(document) is dict
        and type(name) is str
        and _NAME.fullmatch(name)
        and name in document
        and name.endswith(".json")
        and type(source) is str,
        "document",
        "path",
    )
    try:
        raw = source.encode("utf-8")
    except UnicodeError as exc:
        raise Invalid(name, "encoding") from exc
    return compile_document({**document, name: _parse(raw, name)})


def _structure(obj, path):
    # 限制漂亮打印前的深度、总节点及文字长度，防止大量缩进放大短小输入。
    nodes = 0

    def visit(value, depth):
        nonlocal nodes
        nodes += 1
        require(nodes <= 4096 and depth <= 20, path, "complex")
        if type(value) is dict:
            for k, v in value.items():
                require(type(k) is str and len(k) <= 96, path, "text")
                visit(v, depth + 1)
        elif type(value) is list:
            for v in value:
                visit(v, depth + 1)
        elif type(value) is str:
            require(len(value) <= MAX_DOC, path, "size")
        else:
            require(type(value) in (int, bool), path, "invalid")

    visit(obj, 0)


def _normalized_png(raw, path):
    require(0 < len(raw) <= MAX_ASSET, path, "size")
    try:
        from PIL import Image

        with Image.open(BytesIO(raw), formats=["PNG"]) as im:
            require(
                im.mode in ("RGB", "RGBA", "P", "L", "LA") and getattr(im, "n_frames", 1) == 1,
                path,
                "image",
            )
            require(max(im.size) <= 1024 and im.width * im.height <= MAX_PIXELS, path, "pixels")
            pixels = im.width * im.height
            clean = im.convert("RGBA")
        with clean:
            clean.info.clear()
            output = BytesIO()
            clean.save(output, format="PNG")
        data = output.getvalue()
        require(len(data) <= MAX_ASSET, path, "size")
        return data, pixels
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid(path, "image") from exc


def _zip(files):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return buf.getvalue()


@dataclass(frozen=True)
class Pack:
    docs: dict
    images: dict
    raw: bytes
    digest: str

    @property
    def manifest(self):
        return self.docs["manifest.json"]

    @property
    def theme(self):
        return self.docs["themes/main.json"]

    def document(self):
        return {
            **deepcopy(self.docs),
            **{f"assets/{name}.png": encoded(data) for name, data in self.images.items()},
        }

    def info(self):
        return {**deepcopy(self.manifest), "digest": self.digest, "size": len(self.raw)}


def compile_document(document):
    """只接受清单内的 JSON 文件和带来源说明的本地 PNG。规范化后计算摘要。"""
    require(type(document) is dict and 2 <= len(document) <= MAX_COUNT, "manifest.json", "files")
    require(
        all(type(name) is str and _NAME.fullmatch(name) for name in document),
        "manifest.json",
        "path",
    )
    docs = {}
    images = {}
    files = {}
    total = 0
    pixels = 0
    for name, obj in document.items():
        if name.endswith(".json"):
            _structure(obj, name)
            try:
                raw = serialize(obj)
            except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
                raise Invalid(name, "json") from exc
            total += len(raw)
            require(total <= MAX_ROOT, name, "size")
            docs[name] = _parse(raw, name)
            files[name] = raw
    manifest = docs.get("manifest.json")
    expected = schema.manifest(manifest)
    require(
        set(document) == expected,
        "manifest.json",
        "inventory",
        ", ".join(sorted(expected ^ set(document)))[:90],
    )
    for key in manifest["assets"]:
        name = f"assets/{key}.png"
        data, count = _normalized_png(decoded(document[name], MAX_ASSET), name)
        pixels += count
        require(pixels <= MAX_PIXELS * 2, name, "pixels")
        images[key] = data
        files[name] = data
    schema.theme(docs["themes/main.json"])
    for route in manifest["cards"]:
        schema.card(docs[f"cards/{route}.json"], route, images)
    used_images = {
        docs[f"cards/{key}.json"]["layout"]["children"][0].get("image") for key in manifest["cards"]
    }
    require(set(images) <= used_images, "manifest.json.assets", "unused")
    for name in manifest["views"]:
        schema.view(docs[f"views/{name}.json"], name)
    if manifest["console"]:
        schema.console(docs["console/overview.json"])
    raw = _zip(files)
    require(len(raw) <= MAX_ZIP, "zip", "size")
    return Pack(docs, images, raw, hashlib.sha256(raw).hexdigest())


def _file(raw, name):
    return encoded(raw) if name.endswith(".png") else _parse(raw, name)


def read_folder(folder):
    """制作工具与安装入口使用同一个编译器。"""
    root = Path(folder)
    require(root.is_dir() and not root.is_symlink(), "folder", "path")
    document = {}
    for p in root.iterdir():
        if p.name == ".DS_Store":
            continue
        require(not p.is_symlink(), "folder", "path")
        if p.is_dir():
            require(p.name in ("assets", "cards", "views", "themes", "console"), "folder", "path")
            files = p.iterdir()
        else:
            files = (p,)
        for item in files:
            if item.name == ".DS_Store":
                continue
            name = item.relative_to(root).as_posix()
            require(
                _NAME.fullmatch(name) and not item.is_symlink() and item.is_file(), "folder", "path"
            )
            require(len(document) < MAX_COUNT and item.stat().st_size <= MAX_ASSET, name, "size")
            document[name] = _file(item.read_bytes(), name)
    return compile_document(document)


def unpack(raw):
    require(type(raw) is bytes and 22 <= len(raw) <= MAX_ZIP, "zip", "size")
    require(raw[-22:-18] == b"PK\x05\x06" and raw[-2:] == b"\0\0", "zip", "container")
    disk, index, n, count, cdsize, offset = struct.unpack_from("<4H2I", raw, len(raw) - 18)
    require(
        disk == index == 0
        and n == count
        and 2 <= count <= MAX_COUNT
        and offset + cdsize == len(raw) - 22
        and cdsize <= 8192,
        "zip",
        "container",
    )
    parts = {}
    total = 0
    cursor = 0
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            entries = z.infolist()
            require(len(entries) == count, "zip", "container")
            for info in sorted(entries, key=lambda i: i.header_offset):
                name = info.filename
                require(
                    name == info.orig_filename and _NAME.fullmatch(name) and name not in parts,
                    "zip",
                    "path",
                )
                require(
                    stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                    and not (info.external_attr & 0x10)
                    and not info.flag_bits
                    and not info.extra
                    and not info.comment
                    and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    name,
                    "entry",
                )
                require(
                    cursor == info.header_offset and raw[cursor : cursor + 4] == b"PK\x03\x04",
                    name,
                    "container",
                )
                flags, method, _, _, crc, size, full, fn, extra = struct.unpack_from(
                    "<4H3I2H", raw, cursor + 6
                )
                require(
                    (flags, method, crc, size, full, fn, extra)
                    == (
                        0,
                        info.compress_type,
                        info.CRC,
                        info.compress_size,
                        info.file_size,
                        len(name),
                        0,
                    ),
                    name,
                    "entry",
                )
                cursor += 30 + fn + size
                total += full
                limit = MAX_ASSET if name.endswith(".png") else MAX_DOC
                require(
                    0 < full <= limit and total <= MAX_ZIP and size > 0 and full <= size * 100,
                    name,
                    "size",
                )
                with z.open(info) as stream:
                    data = stream.read(full + 1)
                require(len(data) == full, name, "size")
                parts[name] = _file(data, name)
            require(cursor == offset, "zip", "container")
    except Invalid:
        raise
    except (
        OSError,
        ValueError,
        EOFError,
        RuntimeError,
        NotImplementedError,
        struct.error,
        zipfile.BadZipFile,
        zlib.error,
    ) as exc:
        raise Invalid("zip", "container") from exc
    return compile_document(parts)
