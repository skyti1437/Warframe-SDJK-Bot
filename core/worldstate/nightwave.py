"""午夜电波挑战与社区回退。"""

from __future__ import annotations

import re

from .. import i18n
from ..game_terms import language_term, term

from .language import _prettify, language_text
from .tables import _load_file
from .times import _iso_of, _oid


def _event_identity(source, asset_id="", language_key="", parameters=None):
    return {
        "asset_id": asset_id,
        "language_key": language_key,
        "parameters": dict(parameters or {}),
        "source": source,
    }


def _script_parameters(row):
    raw = row.get("parameters") or row.get("params") or {}
    if isinstance(raw, dict):
        return dict(raw)
    if not isinstance(raw, (list, tuple)):
        return {}
    return {
        entry["n"]: entry["v"]
        for entry in raw
        if isinstance(entry, dict) and "n" in entry and "v" in entry
    }


def _bind_script_text(text, parameters):
    for slot, value in parameters.items():
        text = text.replace(f"|{slot}|", str(value))
    return text


def _nightwave_metadata():
    return (_load_file("nightwave_zh.json") or {}).get("challenges") or {}


def _nightwave_keys(path):
    base = f"/Lotus/Language/NightwaveChallenges/Challenge_{path.rsplit('/', 1)[-1]}"
    return base + "_Name", base + "_Description"


def nightwave_text(path: str) -> tuple[str, str]:
    """活动资产键对应的英文标题和描述模板。"""
    english = _load_file("languages_en.json") or {}
    name, description = _nightwave_keys(path)
    return english.get(name) or "", english.get(description) or ""


def _nightwave_challenge(path, source, row):
    meta = _nightwave_metadata().get(path) or {}
    title_key, desc_key = _nightwave_keys(path) if path else ("", "")
    params = _script_parameters(row)
    count = row.get("required", meta.get("required"))
    if count is not None:
        params.setdefault("COUNT", count)
    title = desc = ""
    title_source = desc_source = "client"
    if path and i18n.uses_tc_pack():
        name_result = language_term(title_key)
        desc_result = term(desc_key, "text", parameters=params)
        title = name_result.text if name_result.resolved_locale else ""
        desc = desc_result.text if desc_result.resolved_locale else ""
    elif path and i18n.is_en():
        title, desc = nightwave_text(path)
    elif path:
        title, desc = meta.get("name") or "", meta.get("desc") or ""
    if not title:
        title = row.get("title") or language_text(path)[0] or _prettify(path)
        title_source = source if row.get("title") else "asset"
    if not desc:
        desc = row.get("desc") or row.get("description") or ""
        desc_source = source if desc else ""
    if i18n.current_lang() != "zh":
        desc = _bind_script_text(desc, params)
    return {
        "id": _oid(row.get("id") or row.get("_id")),
        "title": re.sub(r"^Season (Daily|Weekly) (Permanent )?", "", title),
        "desc": desc,
        "standing": row.get("standing") or row.get("reputation") or meta.get("standing"),
        "required": params.get("COUNT"),
        "path": path,
        "isDaily": bool(
            row.get("isDaily") or row.get("Daily") or row.get("IsDaily") or "/Daily/" in path
        ),
        "isElite": bool(
            row.get("isElite")
            or row.get("Elite")
            or row.get("IsElite")
            or "Elite" in title
            or "/WeeklyHard/" in path
        ),
        "activation": row.get("activation") or _iso_of(row, "Activation"),
        "expiry": row.get("expiry") or _iso_of(row, "Expiry"),
        "title_source": title_source,
        "desc_source": desc_source,
        "description_key": desc_key,
        **_event_identity(source, path, title_key, params),
    }


def _parse_nightwave(season: dict) -> dict:
    return {
        "id": _oid(season.get("_id")),
        "season": season.get("Season"),
        "phase": season.get("Phase"),
        "activation": _iso_of(season, "Activation"),
        "expiry": _iso_of(season, "Expiry"),
        "activeChallenges": [
            _nightwave_challenge(ch.get("Challenge") or "", "de", ch)
            for ch in season.get("ActiveChallenges") or []
        ],
    }


def community_nightwave(value):
    by_tail = {}
    for path in _nightwave_metadata():
        by_tail.setdefault(path.rsplit("/", 1)[-1].casefold(), []).append(path)
    rows = []
    for row in value.get("activeChallenges") or []:
        path = row.get("asset_id") or row.get("path") or row.get("uniqueName") or ""
        if not path:
            tail = re.sub(r"^\d+", "", str(row.get("id") or "")).casefold()
            matches = by_tail.get(tail) or []
            path = matches[0] if len(matches) == 1 else ""
        rows.append(_nightwave_challenge(path, "community", row))
    return dict(value, activeChallenges=rows, source="community")
