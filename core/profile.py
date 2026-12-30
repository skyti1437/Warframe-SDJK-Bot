"""Immutable installation identity. Data-source addresses and engine revisions are independent."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class ViewSpec:
    name: str
    title: str
    target: str
    actions: tuple[str, ...]
    version: int = 1


@dataclass(frozen=True)
class PluginProfile:
    plugin_id: str
    author: str
    brand: str
    card_brand: str
    log_prefix: str
    repository: str
    shell: str
    prefixes: tuple[str, ...]
    default_skin: str
    views: tuple[ViewSpec, ...]
    config_aliases: Mapping[str, str]
    defaults: Mapping[str, object]
    layout_setting: str | None = None
    display_names: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    icon_credit: str = ""

    def display_brand(self, language: str) -> str:
        """Localize the visible name without changing the installation identity."""
        return self.display_names.get(language, self.brand)

    @classmethod
    def load(cls, root: Path):
        raw = json.loads((root / "profile.json").read_bytes())
        if not re.fullmatch(r"astrbot_plugin_[a-z0-9_]+", raw["plugin_id"]):
            raise ValueError("Invalid plugin name")
        if not re.fullmatch(r"ui_[a-z0-9_]+", raw["shell"]):
            raise ValueError("Invalid view bundle")
        if not re.fullmatch(r"[a-z0-9_-]{1,40}", raw["log_prefix"]):
            raise ValueError("Invalid logging prefix")
        names = raw.get("display_names", {})
        if not isinstance(names, dict) or not all(
            isinstance(s, str) and s.strip() and s.isprintable() for s in names.values()
        ):
            raise ValueError("Invalid display names")
        raw["display_names"] = MappingProxyType(names)
        raw["prefixes"] = tuple(raw["prefixes"])
        raw["views"] = tuple(
            ViewSpec(**{**s, "actions": tuple(s.get("actions", ()))}) for s in raw["views"]
        )
        names, actions = set(), set()
        for spec in raw["views"]:
            if spec.name in names or not re.fullmatch(r"[a-zA-Z0-9_-]+", spec.name):
                raise ValueError("Duplicate or invalid view")
            names.add(spec.name)
            if spec.target == "plugin_page" and spec.actions:
                raise ValueError("An independent page must use Web API routes")
            for key in spec.actions:
                if key in actions or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                    raise ValueError("Duplicate or invalid view action")
                actions.add(key)
        raw["config_aliases"] = MappingProxyType(raw["config_aliases"])
        schema = json.loads((root / "_conf_schema.json").read_bytes())
        if layout_key := raw.get("layout_setting"):
            layout = schema.get(layout_key) or {}
            if raw["default_skin"] != layout.get("default") or raw[
                "default_skin"
            ] not in layout.get("options", ()):
                raise ValueError("Default skin differs from the installation settings")
        raw["defaults"] = MappingProxyType(
            {k: v["default"] for k, v in schema.items() if "default" in v}
        )
        return cls(**raw)

    def action_id(self, key: str) -> str:
        return f"{self.plugin_id}:{key}"

    def api_path(self, endpoint: str) -> str:
        return f"/{self.plugin_id}/{endpoint.lstrip('/')}"

    def normalize(self, config):
        """Alias old keys only when the canonical key was absent. Never merge installations."""
        result = dict(config or {})
        for legacy, canonical in self.config_aliases.items():
            if legacy in result and canonical not in result:
                result[canonical] = result[legacy]
        return result


PROFILE = PluginProfile.load(Path(__file__).resolve().parents[1])
PLUGIN_ID = PROFILE.plugin_id
