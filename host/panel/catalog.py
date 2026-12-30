"""面板文案清单和翻译字段校验。"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from .operations import PLUGIN_ROOT
from .runtime import COMMUNITY_FILES, COMMUNITY_RESULTS, _EV_EN, _MESSAGES, _unique_object
from .vision import _VISION_ROUTES


def panel_catalog(page):
    text = page.read_text(encoding="utf-8")
    copy = text.split("  const copy = {", 1)[1].split("  const escapeRegExp", 1)[0]
    catalog = {category: {} for category in ("words", "formats", "fields", "manual", "dynamic")}
    seen = set()

    def add(category, key, zh, en):
        if key in seen:
            raise ValueError(f"Duplicate panel message ID: {key}")
        seen.add(key)
        catalog[category][key] = zh, en

    schema = json.loads(
        (page.parents[2] / "_conf_schema.json").read_bytes(), object_pairs_hook=_unique_object
    )
    target = None
    for line in copy.splitlines():
        row = line.strip().removesuffix(",")
        if row in {'"words": [', '"formats": [', '"fields": {'}:
            target = row.split('"')[1]
        elif target in {"words", "formats"} and row.startswith("["):
            key, zh, en = json.loads(row)
            if target == "formats":
                zh = re.sub(r"\{(\d+)\}", r"{arg\1}", zh)
                en = re.sub(r"\{(\d+)\}", r"{arg\1}", en)
            add(target, key, zh, en)
        elif target == "fields" and row.startswith('"'):
            ((key, (label, *hints)),) = json.loads("{" + row + "}").items()
            spec = schema[key]
            add("fields", f"field.{key}.label", spec["description"], label)
            if hints and hints[0]:
                (hint,) = hints
                add("fields", f"field.{key}.hint", spec.get("hint", ""), hint)

    hand = text.split("  for (const [id, zh, en] of [", 1)[1].split("]) catalog.set", 1)[0]
    for row in hand.splitlines():
        if row.strip().startswith("["):
            key, zh, en = json.loads(row.strip().removesuffix(","))
            add("manual", key, zh, en)
    for key in ("heading", "sync_hint", "save_error"):
        add("manual", key, *_MESSAGES[f"panel.{key}"])

    english = {zh: en for zh, en in catalog["words"].values()}
    for name, zh in COMMUNITY_FILES:
        add("dynamic", f"community.label.{name}", zh, english.get(zh, zh))
    for event, (_, en, _) in _EV_EN.items():
        add("dynamic", f"subscriptions.event.{event}", event, en)

    # 这三个对象是生产面板用于动态 ID 的实际显示表。
    for variable, prefix in (
        ("COMM", "community.status."),
        ("VTASK", "vision.route."),
        ("VSOURCE", "vision.source."),
    ):
        literal = text.split(f"  const {variable} = {{", 1)[1].split("};", 1)[0]
        entries = re.findall(r'(\w+):\s*(?:\[\s*)?("(?:[^"\\]|\\.)*")', literal)
        keys = {key for key, _ in entries}
        if variable == "COMM" and keys != COMMUNITY_RESULTS.keys():
            raise ValueError("Panel community states differ from backend states")
        for key, value in entries:
            zh = json.loads(value)
            add("dynamic", prefix + key, zh, english.get(zh, zh))
        if variable == "VTASK":
            for key in _VISION_ROUTES.keys() - keys:
                add("dynamic", prefix + key, key, key)
    return catalog


def panel_template_fields(template):
    return frozenset(re.findall(r"\{(?:\d+|[a-zA-Z_]\w*)\}", template))


@lru_cache(maxsize=1)
def _panel_template_fields():
    page = PLUGIN_ROOT / "pages/sdjk/index.html"
    return {
        key: panel_template_fields(en)
        for entries in panel_catalog(page).values()
        for key, (_, en) in entries.items()
    }


def validate_panel_messages(rows):
    expected = _panel_template_fields()
    if not {"heading", "sync_hint", "save_error", "assets.download_hint"} <= rows.keys():
        raise ValueError("panel.json: required messages")
    for key, value in rows.items():
        if key not in expected or panel_template_fields(value) != expected[key]:
            raise ValueError(f"panel.json: {key}")
