"""Per-render resource binding; a skin is verified data, never an imported module."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Mapping
import json
import re


@dataclass(frozen=True, eq=False)
class Skin:
    key: str
    layout: str
    version: str
    colors: Mapping[str, str]
    components: Mapping[str, str]
    icons: Mapping[str, bytes]

    def icon(self, group, name):
        return self.icons.get(f"{group}/{name}.png")


LAYOUTS = {"panels": "atlas", "bands": "void", "compact": "prism"}
_current: ContextVar[Skin | None] = ContextVar("card_skin", default=None)


def decode(key, version, members):
    spec = json.loads(members["skin.json"])
    if (
        set(spec)
        != {
            "schema",
            "skin_api",
            "id",
            "version",
            "layout",
            "preset",
            "title",
            "icons",
            "colors",
            "components",
        }
        or (spec["schema"], spec["skin_api"], spec["id"], spec["version"]) != (1, 1, key, version)
        or spec["layout"] not in LAYOUTS
        or set(spec["icons"]) - {"menu", "void_icons", "factions"}
        or set(spec["components"]) != {"timers", "market", "fissures", "help"}
        or any(
            v not in {"table", "routes", "clocks", "offers", "directory"}
            for v in spec["components"].values()
        )
        or not all(
            re.fullmatch(r"[a-z_]{1,32}", k) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)
            for k, v in spec["colors"].items()
        )
    ):
        raise ValueError("Incompatible card skin")
    images = {k: raw for k, raw in members.items() if k.endswith(".png")}
    return Skin(
        key,
        LAYOUTS[spec["layout"]],
        version,
        MappingProxyType(spec["colors"]),
        MappingProxyType(spec["components"]),
        MappingProxyType(images),
    )


def bundled_files(desc):
    root = Path(__file__).parent / "builtin"
    key = desc.pack_id.removeprefix("skin-")
    if not (root / key / "skin.json").is_file():
        return None
    members = {}
    for path, expected in desc.files.items():
        source = (root / key if path == "skin.json" else root / "shared") / path
        if not source.resolve().is_relative_to(root.resolve()) or source.is_symlink():
            raise ValueError("Invalid bundled path")
        data = source.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError("Invalid bundled skin")
        members[path] = data
    return members


def bundled(desc):
    members = bundled_files(desc)
    if members is None:
        return None
    return decode(desc.pack_id.removeprefix("skin-"), desc.version, members)


@contextmanager
def using(skin):
    marker = _current.set(skin)
    try:
        yield
    finally:
        _current.reset(marker)


def current():
    return _current.get()
