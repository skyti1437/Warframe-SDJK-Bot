"""Reviewed 45.0.2 delta over the previous fixed-input rebuild. Offline, no engine import.

The initial scan digest and counts describe the historical 439-card scan. The 23
additions have independent per-rank evidence and did not take part in that scan.
Only the old names and explicitly retained legacy fields come from the seed.
"""

from __future__ import annotations

import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

SOURCE = Path(__file__).with_name("mod_sources_4502.json")
SOURCE_SHA256 = "465b8bc88a1c7beb3262c0d19b25f3061e1b3af06af327d1d0072d04fd9e4f44"
LEGACY_SHA256 = "0e5e4b6e0471a5c6c3909f390388344756ef77637a3f552369310881e16f9adf"
POLARITY = {"AP_ATTACK": "madurai", "AP_TACTIC": "naramon", "AP_UMBRA": "umbra"}
WEAPONS = {
    "ArchGun": "Archgun",
    "ArchMeleeWeapon": "Archmelee",
    "BeastPetMeleeWeaponBase": "Claws",
    "LotusPistol": "Pistol",
    "LotusRifle": "Rifle",
    "LotusShotgun": "Shotgun",
    "PlayerMeleeWeapon": "Melee",
}
SCALARS = {
    "Fire Rate": "fire_rate",
    "Attack Speed": "fire_rate",
    "Damage": "base_dmg",
    "Melee Damage": "base_dmg",
    "Critical Chance": "crit_chance",
    "Critical Damage": "crit_dmg",
    "Weak Point Damage": "headshot_bonus",
    "Status Chance": "status_chance",
    "Status Duration": "status_duration",
}
CONDITIONAL = re.compile(
    r"(?:Increase max stacks of Puncture Status by \+\d+|\+[\d.]+% Ammo Maximum|"
    r"\+[\d.]+% Weakpoint Damage to enemies open to Mercy Kills|"
    r"Weak Point hits apply Void Status effect with a duration of [\d.]+ sec\.)"
)


def inputs():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("45.0.2 input digest mismatch")
    data = json.loads(raw)
    first, second = data["physical"], data["weapons"]
    paths = {row["uniqueName"] for row in [*first.values(), *second.values()]}
    if (
        data["version"] != "45.0.2"
        or (len(first), len(second), len(paths)) != (40, 23, 63)
        or first.keys() & second.keys()
    ):
        raise ValueError("45.0.2 scope changed")
    return data


def prepare(seed, data):
    """Remove the later additions and every revised rank before replaying the DE scan."""
    rows = copy.deepcopy(seed["mods"])
    for name in data["weapons"]:
        rows.pop(name, None)
    if len(rows) != 439 or len(seed["names"]) != 727:
        raise ValueError("Expected the reviewed pre-update compatibility list")
    for key, src in data["physical"].items():
        rec = rows[key]
        if rec.get("_source_unique_name") != src["uniqueName"]:
            raise ValueError(f"Identity mismatch for {key}")
        # Only the field order and the existence of empty containers are legacy
        # inputs here. The old exporter writes values into them, never this delta.
        rec["effects"] = {name: {} for name in src["previousFields"]}
        rec["levels"] = [copy.deepcopy(rec["effects"]) for _ in range(rec["max_rank"] + 1)]
    return {"_meta": {}, "mods": rows, "names": seed["names"]}


def legacy_digest(base):
    raw = (json.dumps(base, ensure_ascii=False, indent=1) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != LEGACY_SHA256:
        raise ValueError("The pre-45.0.2 compatibility table failed to reproduce")
    return digest


def _level(lines, src, rank, physical):
    fields, ips, elements, notes = {}, {}, {}, []
    for line in lines:
        text = re.sub(r"<DT_[A-Z]+_COLOR>", "", line).strip()
        match = re.fullmatch(r"\+([\d.]+)% (.+)", text)
        if match:
            amount = float(match[1])
            name = match[2]
            if name in SCALARS:
                fields[SCALARS[name]] = amount
                continue
            if name in {"Slash", "Impact", "Puncture"}:
                ips[name.lower()] = amount
                continue
            if name in {"Toxin", "Electricity", "Cold", "Corrosive", "Tau Damage"}:
                elements[name.split()[0].lower()] = amount
                continue
        if faction := re.fullmatch(r"x([\d.]+) Damage to Sentients", text):
            fields.update(faction_dmg=float((Decimal(faction[1]) - 1) * 100), faction_of="Sentient")
        elif "rangePerRank" in src and re.fullmatch(r"\+[\d.]+ Range", text):
            # The first and third labels round 0.25 and 0.75 to 0.3 and 0.8.
            # This ADD value is explicit in the data, not an interpolated guess.
            value = Decimal(str(src["rangePerRank"])) * (rank + 1)
            if abs(Decimal(text.split()[0]) - value) > Decimal(".05"):
                raise ValueError("Range label mismatch")
            notes.append(f"+{float(value):g} Range")
        elif CONDITIONAL.fullmatch(text):
            notes.append(text)
        else:
            raise ValueError(f"Unreviewed 45.0.2 stat {text}")
    if physical != bool(ips):
        raise ValueError("Unexpected physical status")
    if ips:
        fields["physical"] = ips
    if elements or ips:
        fields["elements"] = elements
    if notes:
        fields["conditional"] = notes
    return fields


def levels(base, data):
    legacy_digest(base)
    result = copy.deepcopy(base)
    mods = result["mods"]
    for group in ("physical", "weapons"):
        for key, src in data[group].items():
            path = src["uniqueName"]
            source = f"DE ExportUpgrades_en.json 45.0.2 (37fbdd50) {path}"
            physical = group == "physical"
            ranks = [
                _level(lines, src, rank, physical) for rank, lines in enumerate(src["levelStats"])
            ]
            maximum = mods[key]["max_rank"] if physical else src["maxRank"]
            if maximum + 1 != len(ranks):
                raise ValueError(f"Missing rank for {key}")
            if physical:
                rec = mods[key]
                rec.update(effects=copy.deepcopy(ranks[-1]), levels=ranks)
                rec["src"]["effects"] = source
                continue
            if key in mods or src["nameEn"].lower() != key:
                raise ValueError(f"Conflicting name for {key}")
            cost = src["baseDrain"]
            mods[key] = dict(
                name=src["nameEn"],
                zh=src["nameZh"],
                compat=WEAPONS[src["compatibility"].split("/")[-1]],
                polarity=POLARITY[src["polarity"]],
                rarity=src["rarity"].title(),
                drain=cost,
                base_drain=cost,
                drain_at_max=cost + maximum,
                max_rank=maximum,
                effects=copy.deepcopy(ranks[-1]),
                levels=ranks,
                _variant=0,
                _unparsed_stats=[],
                _source_unique_name=path,
                _legacy_fields=[],
                src={
                    "name": source,
                    "zh": source.replace("_en.json", "_zh.json"),
                    "effects": source,
                },
            )
    result["mods"] = dict(sorted(mods.items()))
    result["_meta"]["u45_sync"] = (
        "DE ExportUpgrades 45.0.2 (37fbdd50): 40 physical mod updates + 23 U45 weapon mods"
    )
    return result


def add_pairs(rules, data):
    """Append the two reviewed families in release order. Do not infer other exclusions."""
    source = "wfsim e4aa1e976 / DE 45.0.2"
    pairs = 0
    for base in ("hornet strike", "gunslinger"):
        variant = "kinbound " + base
        if variant not in data["weapons"] or base in rules or variant in rules:
            raise ValueError("Changed compatibility family")
        for key, peer in ((base, variant), (variant, base)):
            rules[key] = {
                "family": base.replace(" ", "_"),
                "incompatible_with": [peer],
                "src": {"family": source, "incompatible_with": source},
            }
        pairs += 1
    return pairs
