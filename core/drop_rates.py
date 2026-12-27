"""Check an entire reward pool before restoring repeated entries from the full table."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict

# PC 45.0.4 changed these enemy pools. Keep this list scoped to known
# source/item pairs until the per-card table is independently checked.
_SUMP = {
    "污沼派掷弹兵",
    "污沼派绑架者",
    "污沼派重骑兵",
    "Sump Grenadier",
    "Sump Captor",
    "Sump Cataphract",
}
_OLD_HUB = {
    "联盟线轴使",
    "Alliance Clotholyst",
}
_HUB = {
    "溺亡党线轴使",
    "溺亡党蛛行使",
    "溺亡党搬投使",
    "溺亡党空飞旋",
    "溺亡党空飞球",
    "溺亡党空飞翼",
    "Drowner Clotholyst",
    "Drowner Raknolyst",
    "Drowner Stevidact",
    "Drowner Aerospira",
    "Drowner Aeroglabe",
    "Drowner Aerofolis",
}
_CAUSTIC = {
    "caustic " + name
    for name in (
        "span",
        "severity",
        "induction",
        "bloodlust",
        "ruinate",
        "barillet",
        "fortuity",
        "reach",
        "edge",
        "trigger",
        "furor",
        "ravage",
        "ammo chain",
        "scope",
    )
}
_WEAK = {
    "focus fire",
    "overkill",
    "crack shot",
    "exploitation",
    "point attraction",
    "death sender",
    "final mercy",
}
_SENSATE = {
    "sensate rounds",
    "sensate shell",
    "sensate shot",
    "sensate strike",
    "sensate claws",
    "sensate edge",
    "sensate barrel",
}
_FORNAX = _SENSATE | _WEAK

# Exact group names point to existing rows. Keep broad searches such as
# "Fornax" and "Sump" available for missions, enemies and other rewards.
POOL_GROUPS = (
    ("source", _SUMP, "caustic", ("Sump Elite", "Sump Elites", "污沼派精英", "合污流精英")),
    (
        "item",
        _CAUSTIC,
        "caustic",
        ("Caustic Mod", "Caustic Mods", "腐蚀系列", "腐蚀系列 MOD", "腐蝕系列", "腐蝕系列 MOD"),
    ),
    (
        "item",
        _SENSATE,
        "fornax",
        ("Sensate Mod", "Sensate Mods", "感知系列", "感知系列 MOD", "感智系列", "感智系列 MOD"),
    ),
    (
        "item",
        _WEAK,
        "fornax",
        ("Weak Point Mod", "Weak Point Mods", "Weakpoint Damage Mods", "弱点 MOD", "弱點 MOD"),
    ),
)


def pending_pool(item, source):
    if item in _CAUSTIC and source in _SUMP:
        return "caustic"
    if item in _FORNAX and source in _HUB:
        return "fornax"
    if item in _FORNAX and source in _OLD_HUB:
        return "unconfirmed"
    return ""


def display_table(table, *, show_unconfirmed=False):
    """Mask unverified rates before indexing, including the Wiki fallback.

    Leave the shared JSON and unrelated receipts intact. A later table date
    alone cannot establish that these particular pools have been refreshed.
    """
    items = table.get("items")
    places = table.get("places")
    if not isinstance(items, dict) or not isinstance(places, dict):
        return table
    changes = {}
    for key in _CAUSTIC | _FORNAX:
        rows = items.get(key)
        if not isinstance(rows, list):
            continue
        projected = []
        for row in rows:
            if isinstance(row, (list, tuple)) and len(row) == 3:
                pending = pending_pool(key, places.get(str(row[0])))
                # Only the bidirectional Lab view can explain why this
                # historical source is absent from DE's 45.0.4 enemy list.
                if pending == "unconfirmed" and not show_unconfirmed:
                    continue
                if pending and row[2] is not None:
                    row = [row[0], row[1], None]
            projected.append(row)
        if projected != rows:
            changes[key] = projected
    return dict(table, items=items | changes) if changes else table


def rate(value):
    if type(value) not in (int, float, str):
        return None
    try:
        value = float(value)
    except (ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and 0 < value <= 100 else None


def signature(place, rows):
    raw = json.dumps([place, sorted(rows)], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def verified_pool(place, rows, proofs):
    """Only merge repeated outcomes from one verified, mutually exclusive roll."""
    if not rows or any(p is None for _, p in rows):
        return None
    proof = proofs.get(signature(place, rows))
    if proof is None:
        return None
    rates = defaultdict(list)
    for item, chance in rows:
        rates[item].append(chance)
    for item, extra in proof.items():
        if item not in rates or any(x not in rates[item] for x in extra):
            return None
        rates[item].extend(extra)
    if abs(math.fsum(x for values in rates.values() for x in values) - 100) > 0.5:
        return None
    return {k: tuple(sorted(values)) for k, values in rates.items()}
