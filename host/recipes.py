"""Portable workshop documents. Imported content is data; no paths are extracted."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import secrets
import time
import zipfile
from collections import OrderedDict
from threading import Lock

if "." in __package__:
    from ..presentation import resources, workshop
else:
    from presentation import resources, workshop

MAX_DOCUMENT = 4096
MAX_SIZE = 2_010_000
TYPES = {"json": "application/json", "zip": "application/zip"}


def _stored(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data)
    return output.getvalue()


def _base(library, key):
    desc = library.catalog.get(key)
    if desc is None:
        return None
    if library.status_item_installed(key):
        with library.manager.open_pack_snapshot(desc.pack_id) as snap:
            files = {p: snap.read_bytes(p) for p in snap.members}
    else:
        files = resources.bundled_files(desc)
    if not files:
        raise ValueError("Base skin not installed")
    packed = _stored(files)
    _verify(packed, desc)
    return packed


def _verify(packed, desc):
    if (
        len(packed) != desc.archive_max_bytes
        or hashlib.sha256(packed).hexdigest() != desc.archive_sha256
    ):
        raise ValueError("Unknown base skin")


def document(key, style, *, signed=False):
    return json.dumps(
        {"schema": "sdjk-style-v1", "layout": key, "style": style.document(signature=signed)},
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
    ).encode()


def export(library, key, style, kind, signed):
    if type(kind) is not str or kind not in TYPES or type(signed) is not bool:
        raise ValueError("Unknown export")
    raw = document(key, style, signed=signed)
    if len(raw) > MAX_DOCUMENT:
        raise ValueError("Style too large")
    if kind == "json":
        return raw
    entries = {"style.json": raw}
    payload = _base(library, key)
    if payload:
        entries["base.zip"] = payload
    return _stored(entries)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate setting")
    return obj


def _read_packed(source):
    # Reject extra fields, symlinks, padded archives and compressed members.
    # The optional inner bytes must later match a locally pinned base archive.
    if (
        len(source) < 22
        or source[-22:-18] != b"PK\x05\x06"
        or int.from_bytes(source[-12:-10], "little") not in (1, 2)
    ):
        raise ValueError("Unexpected ZIP structure")
    try:
        with zipfile.ZipFile(io.BytesIO(source)) as z:
            if sorted(z.namelist()) not in (["style.json"], ["base.zip", "style.json"]):
                raise ValueError("Unexpected style entries")
            for f in z.infolist():
                limit = MAX_DOCUMENT if f.filename == "style.json" else 2_000_000
                if (
                    f.flag_bits
                    or f.compress_type != zipfile.ZIP_STORED
                    or f.compress_size != f.file_size
                    or f.file_size > limit
                    or f.external_attr >> 16 != 0o100644
                ):
                    raise ValueError("Unsafe style member")
            members = {name: z.read(name) for name in z.namelist()}
        if _stored(members) != source:
            raise ValueError("Noncanonical package")
        return members["style.json"], members.get("base.zip")
    except (zipfile.BadZipFile, RuntimeError, EOFError, NotImplementedError) as exc:
        raise ValueError("Invalid ZIP") from exc


def unpack(library, encoded):
    if not isinstance(encoded, str) or len(encoded) > (MAX_SIZE + 2) // 3 * 4:
        raise ValueError("Invalid archive size")
    raw = base64.b64decode(encoded, validate=True)
    if len(raw) > MAX_SIZE:
        raise ValueError("Oversized archive")
    text, base = _read_packed(raw) if raw.startswith(b"PK") else (raw, None)
    if len(text) > MAX_DOCUMENT:
        raise ValueError("Style too large")
    try:
        cfg = json.loads(text.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (RecursionError, UnicodeError, ValueError) as exc:
        raise ValueError("Invalid document") from exc
    if (
        not isinstance(cfg, dict)
        or set(cfg) != {"schema", "style", "layout"}
        or cfg["schema"] != "sdjk-style-v1"
    ):
        raise ValueError("Unknown style")
    key = cfg["layout"]
    if key in ("orokin", "classic"):
        key = "classic" if library.native else "orokin"
    if not library.valid(key):
        raise ValueError("Unknown layout")
    style = workshop.Style.parse(cfg["style"])
    if base is not None:
        desc = library.catalog.get(key)
        if not desc:
            raise ValueError("Unexpected base")
        _verify(base, desc)
    if base is None and not library.available(key):
        raise ValueError("Install the base skin first")
    return key, style, base


class Downloads:
    """Opaque short-lived download tickets, consumed once. No file paths or user IDs."""

    def __init__(self):
        self._entries = OrderedDict()
        self._lock = Lock()

    def put(self, data, name, kind):
        token = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._entries[token] = (now + 90, name, TYPES[kind], data)
            while len(self._entries) > 4 or next(iter(self._entries.values()))[0] <= now:
                self._entries.popitem(last=False)
        return token

    def take(self, key):
        with self._lock:
            entry = self._entries.pop(key, None) if type(key) is str else None
        if entry and entry[0] > time.monotonic():
            return entry[1:]
        return None

    def clear(self):
        with self._lock:
            self._entries.clear()
