"""A Studio Riven uses one ordinary slot. Only the host can build engine effects."""

from __future__ import annotations

import json
import math

from . import engine_scope

FACTIONS = frozenset(("C", "G", "I", "FO", "FT", "FS"))
POLARITIES = ("", "AP_ATTACK", "AP_DEFENSE", "AP_TACTIC")

# Frozen v18 fallback, from the same exported 45.0.2 templates as v19.
# Keep separate allowlists for buffs and curses. A new trait cannot opt itself in.
_GUN_ROLLS = (
    frozenset(
        "0 1 2 3 4 5 6 7 8 9 A C D F G I L P R S V W Y AE HR SD GA CO VI RA BL MA FO FT FS".split()
    ),
    frozenset("0 1 2 3 8 9 A C D F G I L R S V".split()),
)
_MELEE_ROLLS = (
    frozenset(
        "0 1 2 3 4 5 6 7 8 9 A C G I J K O T HC PA SL HD SD GA CO VI RA BL MA FO FT FS".split()
    ),
    frozenset("0 1 2 3 8 9 A C G I J T".split()),
)
_COMPANION = "companion:"


def _companion_rule(kind, row, rule, model):
    if kind not in ("rifle", "pistol", "shotgun", "melee"):
        return None
    allowed = _MELEE_ROLLS if kind == "melee" else _GUN_ROLLS
    flags = row.get("companion")
    result = rule.copy()
    for sign, key in enumerate(("canPositive", "canNegative")):
        permit = row["code"] in allowed[sign]
        if model in engine_scope.COMPANION_BUILDS:
            permit = permit and type(flags) is dict and flags.get(key) is True
        result[1 + sign] = rule[1 + sign] and permit
    return result if result[1] or result[2] else None


def labels():
    """Share the card reader's code map and locale-specific attribute names."""
    from . import i18n
    from .formatters import _splice_damage_name
    from .portable_riven import GUN_CODES, MELEE_CODES
    from .riven_rating import stat_label

    names = {
        code: stat_label(key, melee=key in MELEE_CODES, full=True)
        for key, code in (GUN_CODES | MELEE_CODES).items()
    }
    names["D"] = _splice_damage_name("gun")
    names["K"] = _splice_damage_name("melee")
    if i18n.current_lang() == "zh":
        from .formatters import _splice_full

        names["J"] = _splice_full("attack_speed")
    return names


def rules(raw, weapons):
    """Compact rank-8 limits from the same pinned catalog used for simulation."""
    from . import riven_limits
    from .portable_riven import GUN_CODES, MELEE_CODES
    from .riven_analysis import FACTOR

    disposition = raw.get("rivenDisposition") or {}
    if disposition.get("mode") != "uniform" or disposition.get("value") != 1.2:
        return {}
    known = set(GUN_CODES.values()) | set(MELEE_CODES.values())
    types = {}
    model = None
    if engine_scope.advertises_v20(raw):
        # These builds use the same signed ranges. Keep the exact
        # catalog identity for the companion gate in available/picker_rules.
        caps = raw["capabilities"]
        if "damagePoolsV1" in caps:
            if not {"measuredU45V1", "contactDefenseV1"}.issubset(caps):
                return {}
            if "xataFormationV1" in caps or "analysisReplayV1" in caps or "chargeAimV1" in caps:
                if not {"xataFormationV1", "xataDirectV1", "analysisReplayV1"}.issubset(caps):
                    return {}
                model = (
                    engine_scope.CHARGE_AIM_FINGERPRINT
                    if "chargeAimV1" in caps
                    else engine_scope.REPLAY_FINGERPRINT
                )
            elif "xataDirectV1" in caps:
                model = engine_scope.UNIFIED_FINGERPRINT
            else:
                model = engine_scope.POOL_FINGERPRINT
        elif "measuredU45V1" in caps:
            if "contactDefenseV1" not in caps:
                return {}
            model = engine_scope.MIXED_FINGERPRINT
        elif "contactDefenseV1" in caps:
            model = engine_scope.CONTACT_FINGERPRINT
        else:
            model = engine_scope.FAMILY_FINGERPRINT
    elif engine_scope.advertises_v19(raw):
        model = engine_scope.COMPANION_FINGERPRINT
    elif "capabilities" not in raw:
        model = engine_scope.FORMATION_FINGERPRINT
    for kind, rows in (raw.get("statsByType") or {}).items():
        if kind not in ("rifle", "shotgun", "pistol", "melee", "archgun"):
            continue
        traits, companions = {}, {}
        for row in rows:
            code, base = row.get("code"), row.get("baseValue")
            if (
                code not in known
                or code in traits
                or type(base) not in (int, float)
                or not 0 < base < 1000
                or row.get("unit") not in ("flat", "percent")
            ):
                continue
            traits[code] = [
                base * disposition["value"],
                row.get("canPositive") is True,
                row.get("canNegative") is True,
                row.get("isFusion") is True,
                "x" if code in FACTIONS else row["unit"],
                row.get("objectiveSupported") is True,
            ]
            if model and (entry := _companion_rule(kind, row, traits[code], model)):
                companions[code] = entry
        if traits:
            types[kind] = traits
        if sum(row[1] for row in companions.values()) >= 2:
            types[_COMPANION + kind] = companions
    visible = set(weapons)
    candidates = (
        w
        for w in raw["weapons"]
        if w.get("disposition") == disposition["value"]
        and not w.get("isExalted")
        and w["path"] != engine_scope.LIZZIE
        and w["path"] in visible
    )
    eligible, by_path, pool_ids, pools = {}, {}, {}, []
    for w, pool in riven_limits.project(candidates):
        path, kind = w["path"], pool["kind"]
        if model in engine_scope.FAMILY_BUILDS:
            # A stale/incomplete engine export may never widen a local allowlist.
            published = raw.get("rivenPools")
            i = w.get("rivenPool")
            if (
                type(published) is not list
                or type(i) is not int
                or not 0 <= i < len(published)
                or published[i] != pool
                or kind != w["rivenType"]
            ):
                continue
        if w.get("weaponType") == w.get("slot") == "companion":
            kind = _COMPANION + kind
        rows = types.get(kind, {})
        if sum(code in pool["positive"] and row[1] for code, row in rows.items()) < 2:
            continue
        key = json.dumps(pool, sort_keys=True)
        if key not in pool_ids:
            pool_ids[key] = len(pools)
            pools.append(pool)
        eligible[path], by_path[path] = kind, pool_ids[key]
    if not eligible:
        return {}
    used = set(eligible.values())
    return {
        "byWeapon": [eligible.get(path) for path in weapons],
        "poolByWeapon": [by_path.get(path) for path in weapons],
        "pools": pools,
        "types": {kind: traits for kind, traits in types.items() if kind in used},
        "companionModel": model,
        "commandRanges": model in engine_scope.FAMILY_BUILDS,
        "factors": {f"{n}{neg}": list(pair) for (n, neg), pair in FACTOR.items()},
        "disposition": disposition["value"],
    }


def available(cat, index, engine):
    if (
        engine_scope.radial_option(engine)
        and cat.rivens
        and type(index) is int
        and 0 <= index < len(cat.weapons)
    ):
        kind = cat.rivens["byWeapon"][index]
        if kind and (
            not kind.startswith(_COMPANION)
            or engine_scope.verified_model(engine) == cat.rivens.get("companionModel")
        ):
            return kind
    return None


def picker_rules(cat, engine):
    if not engine_scope.radial_option(engine) or not cat.rivens:
        return {}
    rules = dict(cat.rivens)
    model = rules.pop("companionModel", None)
    if engine_scope.verified_model(engine) != model:
        types = {k: v for k, v in rules["types"].items() if not k.startswith(_COMPANION)}
        rules.update(types=types, byWeapon=[k if k in types else None for k in rules["byWeapon"]])
    return rules


def _card_value(code, negative, value, *, command=False):
    """Round in card units, then return the magnitude used by the engine."""
    # 词条范围 formats stat_range()'s two-decimal limits at card precision.
    if command:
        value = round(value, 2)
    scale = 1 if code in FACTIONS or code == "B" else 10
    reverse = negative and code in FACTIONS
    raw = 100 - value if reverse else value
    rounded = math.floor(raw * scale + 0.5 + 1e-8) / scale
    return 100 - rounded if reverse else rounded


def manual(cat, weapon, engine, roll):
    """Recreate the Riven from allowlisted codes and bounded magnitudes, never paths."""
    kind = available(cat, weapon, engine)
    if (
        not kind
        or type(roll) is not dict
        or roll.keys() != {"weapon", "stats", "polarity"}
        or type(roll["weapon"]) is not int
        or roll["weapon"] != weapon
    ):
        return None
    lines, polarity = roll["stats"], roll["polarity"]
    if type(lines) is not list or not 2 <= len(lines) <= 4 or polarity not in POLARITIES:
        return None
    traits = cat.rivens["types"][kind]
    pool = cat.rivens["pools"][cat.rivens["poolByWeapon"][weapon]]
    stats = []
    seen = set()
    fusion = 0
    for line in lines:
        if type(line) is not list or len(line) != 3:
            return None
        code, value, negative = line
        if (
            type(code) is not str
            or code not in traits
            or code in seen
            or type(negative) is not bool
            or type(value) not in (float, int)
            or not 0 < value <= 2000
            or not math.isfinite(value)
        ):
            return None
        rule = traits[code]
        if (
            code not in pool["negative" if negative else "positive"]
            or not rule[2 if negative else 1]
            or (rule[3] and negative)
        ):
            return None
        fusion += rule[3]
        seen.add(code)
        stats.append({"code": code, "value": value, "negative": negative})
    negatives = sum(s["negative"] for s in stats)
    factors = cat.rivens["factors"].get(f"{len(stats) - negatives}{negatives}")
    if fusion > 1 or not factors:
        return None
    for stat in stats:
        code = stat["code"]
        scale = pool.get("multipliers", {}).get(code, 1)
        nominal = traits[code][0] * scale * factors[stat["negative"]]
        command = cat.rivens["commandRanges"]
        lower = _card_value(code, stat["negative"], nominal * 0.9, command=command)
        upper = _card_value(code, stat["negative"], nominal * 1.1, command=command)
        if not lower <= stat["value"] <= upper:
            return None
    card = {"rank": 8, "disposition": cat.rivens["disposition"], "stats": stats}
    if polarity:
        card["polarity"] = polarity
    return card
