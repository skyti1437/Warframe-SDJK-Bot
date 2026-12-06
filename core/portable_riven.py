"""用已验收的工况锁定实卡，并复用标准靶求解结果。"""

import asyncio
import hashlib
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from threading import Lock

from . import damage_calc as dc
from . import damage_engine, riven_analysis, riven_rating
from .damage_calc import _load_evo_data, _weapon_family_key, find_enemy_exact, find_weapon_exact
from .formatters import _stat_name, dps_removal_columns
from .game_terms import game_label, language_term, tc_mod_name, term
from .i18n import is_en, uses_tc_pack
from .ui_messages import ui
from .logging_compat import logger
from .parser import _STAT_LOOKUP
from .paths import atomic_write_text
from .request_queue import QueueUnavailable

# 上游的 weapon path 和 fireMode 与插件的武器 ID、玩法名各自独立。
FINGERPRINT = damage_engine.PORTABLE_FINGERPRINT
TARGET = dc.DEFAULT_ENEMY_PATH
REFERENCE_DISPOSITION = 1.2
MODES = {
    ("braton_prime", "base"): ("/Lotus/Weapons/Tenno/Rifle/BratonPrime", 0, 0.0),
    ("boar_prime", "incarnon"): ("/Lotus/Weapons/Tenno/Shotgun/PrimeBoar", 1, 0.0),
    ("latron_prime", "incarnon"): ("/Lotus/Weapons/Tenno/Rifle/LatronPrime", 1, 0.0),
    ("ocucor", "base"): (
        "/Lotus/Weapons/Corpus/Pistols/CrpSentExperimentPistol/CrpSentExperimentPistol",
        0,
        0.0,
    ),
    ("grimoire", "base"): ("/Lotus/Weapons/Tenno/Grimoire/TnGrimoire", 0, 0.0),
    ("burston_prime", "base"): (
        "/Lotus/Weapons/Tenno/LongGuns/PrimeBurston/PrimeBurston",
        0,
        0.5,
    ),
}
POLARITIES = {"madurai": "AP_ATTACK", "naramon": "AP_TACTIC", "vazarin": "AP_DEFENSE"}
# 引擎只接受三种实卡极性。未知时用受支持的值回放，展示和极化计划单独标记。
_RIVEN_POLARITY_PLACEHOLDER = POLARITIES["naramon"]
POLARITY_KEYS = {
    **{code: key for key, code in POLARITIES.items()},
    "AP_POWER": "zenurik",
    "AP_WARD": "unairu",
    "AP_PRECEPT": "penjaga",
    "AP_UMBRA": "umbra",
    "AP_ANY": "universal",
}
_NO_POLARITY = frozenset({None, "", "AP_UNIVERSAL", "AP_NONE", "NONE", "NULL"})
HEADSHOT_REQUIRED_WEAPONS = frozenset(
    {
        "/Lotus/Weapons/Tenno/Pistols/TnPriestPistolScope/TnPriestPistolWeapon",
        "/Lotus/Weapons/Tenno/Pistols/PrimeKnell/PrimeKnellWeapon",
        "/Lotus/Weapons/Infested/Pistols/InfVomitGun/InfVomitGunWep",
        "/Lotus/Weapons/Infested/Pistols/InfUzi/InfUziWeapon",
        "/Lotus/Weapons/Tenno/LongGuns/TnQuadSniper/TnQuadSniper",
        "/Lotus/Weapons/Tenno/LongGuns/PrimePerigale/PrimePerigaleSniper",
    }
)
RESULT_TTL_S = 600
_LIVE_CACHE_FORMAT = 3
_SLOT_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sdjk-slots")
LIVE_CACHE_ENTRY_BYTES = 512 * 1024
SOLVE_TIMEOUT_S = 600
# 标准配卡的引擎预算为 600 秒，额外留 30 秒接收结果。
BUILD_SOLVE_TIMEOUT_S = 630
SOLVE_QUEUE_TIMEOUT_S = 180
_TRAIT_MATRIX_ENDPOINT = "/api/trait-matrix"
_TRAIT_FLAGS = {
    "spliced": riven_rating._TRAIT_SPLICED,
    "neutral": riven_rating._TRAIT_NEUTRAL,
    "weakpoint": riven_rating._TRAIT_WEAKPOINT,
    "reoptimized": riven_rating._TRAIT_REOPTIMIZED,
}
_LIVE_CACHE_WRITE_LOCK = Lock()
_HEAVY_CALIBER = "/Lotus/Upgrades/Mods/Rifle/DualStat/CorruptedDamageRecoilRifle"
_SERRATION = "/Lotus/Upgrades/Mods/Rifle/WeaponDamageAmountMod"
_MELEE_DUPLICATE = "/Lotus/Upgrades/CosmeticEnhancers/Offensive/ReplayLightCritHits"
_MELEE_INFLUENCE = "/Lotus/Upgrades/CosmeticEnhancers/Offensive/MeleeProcsSpread"
_NONCRIT_EVOLUTIONS = {"Devastating Attrition": "毁灭损耗", "Devouring Attrition": "压制损耗"}

# 词条 ID 对应上游 RIVEN_RULES，效应、投影和资格由 /api/analyze 判定。
FUSION_CODES = {
    "gas": "GA",
    "corrosive": "CO",
    "viral": "VI",
    "radiation": "RA",
    "blast": "BL",
    "magnetic": "MA",
    "status_damage": "SD",
    "ammo_efficiency": "AE",
    "reload_while_holstered": "HR",
    "damage_to_orokin": "FO",
    "damage_to_techrot": "FT",
    "damage_to_scaldra": "FS",
    "weak_point_damage": "W",
    "weak_point_critical_chance": "Y",
}
GUN_CODES = {
    "critical_chance": "0",
    "critical_damage": "1",
    "status_chance": "2",
    "status_duration": "3",
    "heat": "4",
    "cold": "5",
    "toxin": "6",
    "electricity": "7",
    "impact": "8",
    "puncture": "9",
    "slash": "A",
    "damage_to_corpus": "C",
    "damage": "D",
    "reload_speed": "F",
    "damage_to_grineer": "G",
    "zoom": "H",
    "damage_to_infested": "I",
    "magazine_capacity": "L",
    "ammo_maximum": "M",
    "punch_through": "P",
    "fire_rate": "R",
    "multishot": "S",
    "projectile_speed": "V",
    "weapon_recoil": "Z",
    **FUSION_CODES,
}
MELEE_FUSION_CODES = {
    "heavy_attack_wind_up_speed": "HC",
    "melee_damage_on_heavy_attack": "HD",
    "slam_attack_damage": "SL",
    "parry_angle": "PA",
}
MELEE_CODES = {
    "attack_speed": "J",
    "melee_damage": "K",
    "range": "T",
    "finisher_damage": "X",
    "initial_combo": "B",
    "combo_duration": "N",
    "additional_combo_count_chance": "O",
    "chance_to_gain_combo_count": "Q",
    "critical_chance_for_slide_attack": "E",
    "heavy_attack_efficiency": "U",
    **MELEE_FUSION_CODES,
}
MELEE_ALIASES = {
    "extra_combo_chance": "additional_combo_count_chance",
    "combo_gain_chance": "chance_to_gain_combo_count",
    "slide_crit_chance": "critical_chance_for_slide_attack",
    "heavy_attack_wind_up": "heavy_attack_wind_up_speed",
    "heavy_attack_damage": "melee_damage_on_heavy_attack",
    "slam_damage": "slam_attack_damage",
}


class CoverageUnavailable(damage_engine.EngineBuildError):
    """便携引擎明确拒绝该武器的分析。"""


async def discover_weapons(host, port, choices):
    service = getattr(host, "damage_engine", None)
    if service is None:
        return {}
    try:
        await service.ensure_portable(port)
        catalog, _ = await damage_engine.portable_catalog(service, port)
    except (damage_engine.EngineError, QueueUnavailable, KeyError, TypeError, ValueError):
        return {}
    return _match_catalog(catalog, choices)


def _match_catalog(catalog, choices):
    found = {}
    for weapon in choices:
        stats = find_weapon_exact(weapon["name"]) or {}
        row = damage_engine.find_catalog_weapon(catalog, stats or weapon)
        if row:
            found[weapon["engine_id"]] = row
    return found


async def recommendation_weapons(host, port, query, choices):
    service = getattr(host, "damage_engine", None)
    if service is None:
        raise damage_engine.EngineUnreachable(
            ui("riven.build.the_standalone_engine_is_offline_or_unreachable")
        )
    await service.ensure_portable(port)
    catalog, _ = await damage_engine.portable_catalog(service, port, include_unavailable=True)
    if choices:
        return choices, _match_catalog(catalog, choices)
    choices = riven_rating.match_portable_weapon(query, catalog)
    return choices, {weapon["engine_id"]: catalog[weapon["engine_id"]] for weapon in choices}


def _is_melee_weapon(weapon):
    return weapon.get("weaponType") in {"melee", "zaw"} or weapon.get("category") == "Melee"


def _has_unmodeled_melee_incarnon_tier1(weapon_meta):
    return _is_melee_weapon(weapon_meta) and any(
        option.get("unsupported") or option.get("complete") is False
        for tier in (weapon_meta.get("incarnon") or ())
        if tier.get("tier") == 1
        for option in (tier.get("options") or ())
    )


def _melee_incarnon_tier1_notes(weapon):
    if not _has_unmodeled_melee_incarnon_tier1(weapon):
        return []
    return [ui("riven.build.incarnon_melee_note_tier_2_4_evolutions")]


def _mode_kind(row):
    for kind, form in (("incarnon", "incarnon"), ("alternate", "alt_fire"), ("base", "base")):
        if damage_engine._scan_mode_matches(row, form):
            return kind
    return "other"


def weapon_modes(weapon_id, catalog_weapon, mode, *, require_analysis=True):
    defaults = {label: trial for (wid, label), trial in MODES.items() if wid == weapon_id}
    fire_modes = {
        row["index"]: row
        for row in (catalog_weapon or {}).get("fireModes", ())
        if type(row.get("index")) is int and row["index"] >= 0
    }
    trials = {}
    for label, (path, index, hit) in defaults.items():
        if fire_modes:
            if index not in fire_modes or _mode_kind(fire_modes[index]) != label:
                continue
            path = catalog_weapon["path"]
        if index not in fire_modes or _searchable_mode(fire_modes[index], require_analysis):
            trials[path, index, hit] = label
    if fire_modes:
        path = catalog_weapon["path"]
        for index, row in fire_modes.items():
            if not _searchable_mode(row, require_analysis):
                continue
            label = _mode_kind(row)
            hit = defaults.get(label, (None, None, 0.0))[2]
            trials.setdefault((path, index, hit), label)
    return [(label, trial) for trial, label in trials.items() if mode is None or label == mode]


def _searchable_mode(row, require_analysis):
    return (
        row.get("available") is not False
        and row.get("buildAvailable") is not False
        and (not require_analysis or row.get("analysisAvailable") is not False)
    )


def recommendation_mode(weapon, catalog_weapon, mode, *, require_analysis=True, prefer_cycle=True):
    capability = "analysisAvailable" if require_analysis else "buildAvailable"
    if not catalog_weapon or any(
        catalog_weapon.get(key) is False for key in ("available", capability)
    ):
        raise CoverageUnavailable(ui("riven.build.the_standalone_engine_does_not_support_this"))
    modes = weapon_modes(
        weapon["engine_id"], catalog_weapon, None, require_analysis=require_analysis
    )
    available = {label for label, _ in modes}
    melee = (
        weapon["category"] == "Melee"
        and (catalog_weapon.get("exalted") or {}).get("tier") != "cast"
    )
    if "incarnon" in available:
        available.add("cycle")
        if prefer_cycle and mode is None and not melee:
            mode = "cycle"
    tags = set()
    if "base" in available and melee:
        available.update(("heavy", "slam"))
        tags = {str(tag).upper() for tag in catalog_weapon.get("compatTags") or ()}
        if mode is None:
            # 实时目录按上游默认路线所用的架势标签选择。
            if "GLAIVES_STANCE" in tags:
                mode = "heavy"
            elif "HAMMERS_STANCE" in tags:
                mode = "slam"
            else:
                mode = "base"
    scenario = {}
    selected = mode
    if mode in {"heavy", "slam"} and mode in available:
        selected = "base"
        if mode == "slam":
            route = "slamBullet" if "HAMMERS_STANCE" in tags else "slam"
        else:
            route = "glaive" if "GLAIVES_STANCE" in tags else "combo"
        scenario = {"heavyAttack": True, "combatState": {"meleeRoute": route}}
    elif mode == "cycle" and "cycle" in available:
        selected, scenario = "incarnon", {"incarnonCycle": True}
    if selected is None:
        modes.sort(key=lambda entry: (entry[0] != "incarnon", entry[0] != "base", entry[1][1]))
    else:
        modes = [entry for entry in modes if entry[0] == selected]
    if not modes:
        labels = ui("common.list_separator").join(
            riven_rating.mode_label(kind, melee=melee)
            for kind in riven_rating.MODE_LABELS
            if kind in available
        ) or ui("subscription.none")
        raise CoverageUnavailable(
            ui("riven.build.this_weapon_does_not_support_the_selected", labels=labels)
        )
    label, scope = modes[0]
    if label == "base" and not scenario and melee:
        scenario["combatState"] = {"meleeRoute": "combo"}
    return mode or label, scope, scenario


def _fire_mode(weapon, index):
    for row in weapon.get("fireModes") or ():
        if row.get("index") == index:
            return row
    # 旧版运行缓存可能只记录武器路径和索引。
    incarnon = any(
        path == weapon.get("path") and fire == index and kind == "incarnon"
        for (_, kind), (path, fire, _) in MODES.items()
    )
    return {"index": index, "isIncarnonForm": incarnon}


def _attack_mode_name(row):
    if is_en():
        return row.get("nameEn") or row.get("name")
    return row.get("nameZh") or row.get("name") or row.get("nameEn")


def _mode_label(weapon, index, *, melee=False):
    row = _fire_mode(weapon, index)
    if (
        melee
        and damage_engine._scan_mode_matches(row, "base")
        and not any(row.get(key) for key in ("nameZh", "nameEn", "name"))
    ):
        return riven_rating.mode_label("base", melee=True)
    if uses_tc_pack():
        kind = _mode_kind(row)
        if kind == "other":
            return ui("riven.mode.index", index=row["index"] + 1)
        return riven_rating.mode_label(kind, melee=melee)
    label = damage_engine._scan_mode_label(row)
    name = _attack_mode_name(row)
    return f"{label}（{name}）" if name and name.casefold() != label.casefold() else label


def comparison_context(result, catalog_weapon, mode):
    target = result["evaluationTarget"]
    row = _fire_mode(catalog_weapon or result.get("weapon", {}), result["fireMode"])
    kind = mode
    if mode != "cycle" and (catalog_weapon or result.get("weapon", {}).get("fireModes")):
        kind = _mode_kind(row)
    # 同一武器的多个副射或其它形态也可能使用不同攻击。
    form = (
        (kind, row.get("nameEn") or row.get("name") or row["index"])
        if kind in {"alternate", "other"}
        else (kind,)
    )
    return (
        form,
        result["scoreMetric"],
        *(
            target[key]
            for key in (
                "enemyPath",
                "level",
                "steelPath",
                "headshotChance",
                "windowSeconds",
                "hitLocation",
            )
        ),
    )


def _cycle_mode_hint(modes):
    aliases = {"base": ("主射", "base"), "incarnon": ("灵化形态", "incarnon")}
    if uses_tc_pack():
        mode_names = ui("common.list_separator").join(
            f"「{riven_rating.mode_label(mode)}」" for mode in modes
        )
    elif is_en():
        mode_names = ", ".join(f'"{aliases[mode][1]}"' for mode in modes)
    else:
        mode_names = "".join(f"「{aliases[mode][0]}」" for mode in modes)
    return ui("riven.build.showing_incarnon_cycle_by_default_add_to", modes=mode_names)


def live_cycle_hint(weapon, catalog, *, require_analysis=True):
    modes = weapon_modes(weapon["engine_id"], catalog, None, require_analysis=require_analysis)
    kinds = {label for label, _ in modes}
    alternatives = [kind for kind in ("base", "incarnon") if kind in kinds]
    return [_cycle_mode_hint(alternatives)] if alternatives else []


def _headshot_chance(weapon, target):
    return float(target.get("headshot", weapon in HEADSHOT_REQUIRED_WEAPONS or dc.DEFAULT_HEADSHOT))


def _trait_result(stat, shown, unit, flags, pct, element_build):
    if stat.startswith("damage_vs_"):
        stat = stat.replace("damage_vs_", "damage_to_", 1)
    return riven_rating._TraitResult(stat, shown, unit, flags, None, pct, None, None, element_build)


def _heat_reference(build):
    """优先看成品面板。缺少面板时只注明已装备的火焰 MOD，避开混合元素。"""
    damage_types = (build.get("stats") or {}).get("damageTypes")
    if damage_types is not None and not damage_types.get("DT_FIRE"):
        return ""
    innate = build.get("innateElement")
    if damage_types is None and innate:
        element = innate.get("damageType") if isinstance(innate, dict) else innate
        if element in {"DT_FREEZE", "DT_ELECTRICITY", "DT_POISON"}:
            return ""
    count = 0
    for mod in build.get("mods") or ():
        if not mod:
            continue
        record = dc.find_mod_exact(mod.get("nameEn") or mod.get("nameZh") or "") or {}
        elements = (record.get("effects") or {}).get("elements") or {}
        if damage_types is None and elements.keys() & {"cold", "electricity", "toxin"}:
            return ""
        if elements.get("heat", 0) > 0:
            count += 1
    if count:
        return ui("riven.traits.heat_mods", count=count)
    return ui("riven.traits.heat_damage") if damage_types else ""


def _trait_reference(weapon, build, rows):
    drivers, notes = [], []
    crit_loss = any(
        row.stat in {"crit_chance", "critical_chance"} and row.pct is not None and row.pct <= -3
        for row in rows.get("positive", ())
    )
    for arcane in build.get("arcanes") or ():
        path = arcane.get("path")
        name = _equipment_name(arcane) or (term(path, "name").text if path else "")
        if name:
            rank = arcane.get("rank")
            drivers.append(
                ui("riven.build.rank", name=name, rank=rank) if rank is not None else name
            )
            if arcane.get("uptime") == 0:
                continue
            identity = path or arcane.get("nameEn")
            if crit_loss and identity in (_MELEE_DUPLICATE, "Melee Duplicate"):
                notes.append(ui("riven.traits.duplicate_crit_loss", name=name))
            if identity in (_MELEE_INFLUENCE, "Melee Influence"):
                drivers.append(ui("riven.traits.influence_spread"))

    if choice := (build.get("incarnonChoices") or {}).get("tier5"):
        path = weapon.get("path")
        perks = riven_rating.display_names().get("incarnon", {}).get(path, {})
        if (perk := perks.get(choice)) and (zh := _NONCRIT_EVOLUTIONS.get(perk[0])):
            name = _equipment_name(
                {"path": _evolution_identity(path, choice), "nameZh": zh, "nameEn": perk[0]}
            )
            drivers.append(ui("riven.traits.noncrit_evolution", name=name, choice=choice))
            if crit_loss:
                notes.append(ui("riven.traits.noncrit_loss"))

    duration_loss = any(
        row.stat == "status_duration" and row.pct is not None and row.pct <= -25
        for row in rows.get("negative", ())
    )
    if duration_loss and (heat := _heat_reference(build)):
        drivers.append(heat)
        notes.append(ui("riven.traits.short_status_ticks"))
    return drivers, notes


def _live_trait_summary(result, scene, rows, roll, *, melee, drivers=()):
    ammo_stats = riven_rating._INCARNON_AMMO_STATS
    pure_form = scene.get("incarnon_form")
    positive = sorted(
        (
            row
            for row in rows["positive"]
            if row.elem_build is None
            and row.pct is not None
            and row.pct > 0
            and not (pure_form and row.stat in ammo_stats)
        ),
        key=lambda row: row.pct,
        reverse=True,
    )
    negative = sorted(
        (
            row
            for row in rows["negative"]
            if row.pct is not None
            and not row.stat.startswith("damage_to_")
            and row.stat not in riven_rating._CONTEXTUAL_MALUSES
            and not (pure_form and row.stat in ammo_stats)
            and (row.flags & riven_rating._TRAIT_NEUTRAL or abs(row.pct) < 3)
        ),
        key=lambda row: abs(row.pct),
    )
    dps, kpm = scene["baseline_dps"], scene["baseline_kpm"]
    lines = [
        ui("riven.build.single_trait_simulation", roll=roll),
        "· " + scenario_line(result).removeprefix("◆ "),
        " · ".join(
            (ui("riven.build.reference_dps_kpm", dps=f"{dps:,.0f}", kpm=f"{kpm:,.2f}"), *drivers)
        ),
    ]
    weakpoint_note = ui("riven.build.n_100_weakpoint_n")
    charge_note = ui("riven.build.v_charge_only_v")
    for label, picks, color in (
        (
            ui("riven.build.rollable_bonuses"),
            [row for row in positive if not row.flags & riven_rating._TRAIT_SPLICED],
            "y",
        ),
        (
            ui("riven.build.fusion_options"),
            [row for row in positive if row.flags & riven_rating._TRAIT_SPLICED],
            "v",
        ),
        (ui("riven.build.low_impact_maluses"), negative, "n"),
    ):
        values = []
        for row in picks[:3]:
            value = f"{riven_rating.stat_label(row.stat, melee)} ⟦{color}⟧{row.pct:+.1f}%⟦/{color}⟧"
            if row.flags & riven_rating._TRAIT_WEAKPOINT:
                value += weakpoint_note
            if scene.get("incarnon_cycle") and row.stat in ammo_stats:
                value += " " + charge_note
            values.append(value)
        if values:
            lines.append(f"· ⟦w⟧{label}⟦/w⟧  " + " / ".join(values))
    if scene.get("incarnon_cycle") and not any(charge_note in line for line in lines):
        lines.append(
            ui(
                "riven.build.charge_ammo_stats",
                stats=_ammo_labels(
                    "弹匣、装填、弹药效率及弹药上限",
                    "Magazine, reload, ammo efficiency and reserve",
                ),
            )
            + charge_note
        )
    return lines


def _combat_condition_lines(options):
    if not uses_tc_pack():
        return damage_engine.combat_condition_lines(options)
    scenario = options.get("scenario") or {}
    parts = []
    if scenario.get("aiming"):
        parts.append(ui("riven.build.aiming"))
    if scenario.get("heavyAttack"):
        parts.append(riven_rating.mode_label("heavy"))
    if (tier := scenario.get("comboTier")) is not None:
        parts.append(ui("riven.build.combo", multiplier=tier + 1))
    for field, message in (
        ("distance", "riven.build.combat_distance"),
        ("nearestEnemyDistance", "riven.build.nearest_enemy_distance"),
    ):
        if (distance := scenario.get(field)) is not None:
            parts.append(ui(message, distance=f"{distance:g}"))
    if "modelSpread" in scenario:
        parts.append(
            ui("riven.build.spread_on" if scenario["modelSpread"] else "riven.build.spread_off")
        )
    for field, message in (
        ("armourStrip", "riven.build.armour_strip"),
        ("elementalArmourStrip", "riven.build.elemental_armour_strip"),
    ):
        if fraction := options.get(field):
            parts.append(ui(message, fraction=f"{fraction:.0%}"))
    return ["· " + " · ".join(parts)] if parts else []


def _trait_condition_lines(result):
    options = result.get("confirmedAnalysisOptions") or {}
    if (result.get("evaluationScenario") or {}).get("heavyAttack"):
        scenario = dict(options.get("scenario") or {})
        scenario.pop("heavyAttack", None)
        options = {**options, "scenario": scenario}
    return _combat_condition_lines(options)


def _reported_identity(reply, *, empty_is_missing=False):
    identity = damage_engine.current_portable_identity().fields()
    fields = {key: reply[key] for key in identity if key in reply}
    if empty_is_missing:
        fields = {key: value for key, value in fields.items() if value not in (None, "")}
    if any(value != identity[key] for key, value in fields.items()):
        raise damage_engine.EngineVersionMismatch(
            ui("riven.build.the_standalone_engine_reported_a_different_version")
        )
    return fields


def _has_live_identity(result):
    return all(
        result.get(key) == value
        for key, value in damage_engine.current_portable_identity().fields().items()
    )


class _LiveEngineIdentity:
    """同一批求解只向实际端口补查一次健康回执，每条计算回执仍须分别核验。"""

    def __init__(self, service, port):
        self.service = service
        self.port = port
        self.health = None
        self.confirmed = True

    async def verify(self, reply, *, empty_is_missing=False):
        identity = damage_engine.current_portable_identity().fields()
        fields = _reported_identity(reply, empty_is_missing=empty_is_missing)
        if fields == identity:
            return reply
        if self.health is None:
            try:
                health = await self.service._portable_health(self.port, require_fingerprint=False)
            except damage_engine.EngineVersionMismatch:
                raise
            except damage_engine.EngineError:
                health = {}
            self.health = _reported_identity(health, empty_is_missing=True)
        fields = {**self.health, **fields}
        if fields != identity:
            self.confirmed = False
        return {**reply, **fields}


def _persistent_cache_key(port, endpoint, request):
    payload = {"endpoint": endpoint, "request": request}
    if isinstance(key := damage_engine.portable_endpoint_key(port), str):
        payload["server"] = key
    return damage_engine.portable_replay_fingerprint(payload)


def _read_live_result(path):
    try:
        if path.stat().st_size <= LIVE_CACHE_ENTRY_BYTES:
            result = json.loads(path.read_bytes())
            if (
                isinstance(result, dict)
                and result.pop("cacheFormat", None) == _LIVE_CACHE_FORMAT
                and _has_live_identity(result)
            ):
                return result
    except (OSError, ValueError):
        pass
    return None


def _check_reference_result(result, request):
    check_result(result, request)
    _build_slots(result["baseline"], with_riven=False)
    for key in (
        "recommendedPositiveTiers",
        "recommendedNegative",
        "fatalNegative",
        "fatalNegativeAbove",
    ):
        if key not in result:
            raise ValueError("缺少词条推荐回执")


def _write_live_result(path, result):
    if not _has_live_identity(result):
        return
    try:
        payload = json.dumps(
            {**result, "cacheFormat": _LIVE_CACHE_FORMAT},
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        if len(payload.encode()) > LIVE_CACHE_ENTRY_BYTES:
            return
        with _LIVE_CACHE_WRITE_LOCK:
            atomic_write_text(path, payload)
    except (OSError, ValueError):
        logger.warning("[sdjk] 无法保存独立引擎推荐缓存")


def _reference_analysis_request(mode, catalog_weapon, options, roll):
    # 样卡指定搜索的正词条数。回图只取无卡基线和理论词条推荐。
    bases = catalog_weapon.get("referenceRivenBases") or {}
    codes = ("0", "1", "2")
    if not all(damage_engine._bounded_number(bases.get(code), low=1e-9) for code in codes):
        raise CoverageUnavailable(ui("riven.build.the_standalone_engine_has_no_trait_model"))
    weapon, fire_mode, headshot = mode
    weights = (1.2375, 1.2375, -0.495) if roll == "2+1-" else (0.75,) * 3
    request = {
        "weapon": weapon,
        "fireMode": fire_mode,
        "headshotChance": headshot,
        "disposition": REFERENCE_DISPOSITION,
        "rivenCard": {"rank": 8, "polarity": POLARITIES["naramon"]},
        "stats": [
            {
                "code": code,
                "value": bases[code] * REFERENCE_DISPOSITION * abs(weight),
                "negative": weight < 0,
            }
            for code, weight in zip(codes, weights, strict=True)
        ],
        "profile": "standard",
        "_reuseIncarnonWitness": True,
        "_useBakedIncarnonBaselines": True,
    }
    return damage_engine.with_portable_analysis_options(request, options)


async def _trait_matrix_request(port, request):
    # 只有 404 代表版本不支持。通用便携请求会把 HTTP 状态压成同一种错误。
    response = await damage_engine.portable_response(
        port, _TRAIT_MATRIX_ENDPOINT, request, timeout=SOLVE_TIMEOUT_S
    )
    if response.status_code == 404:
        return None
    try:
        result = response.json()
    except ValueError:
        raise damage_engine.EngineError(
            ui("riven.build.the_standalone_engine_returned_an_invalid_response")
        ) from None
    if not response.is_success or not isinstance(result, dict):
        error = result.get("error") if isinstance(result, dict) else None
        detail = error.get("message") if isinstance(error, dict) else ""
        message = ui("riven.build.these_traits_could_not_be_calculated")
        detail = damage_engine.portable_diagnostic(port, detail)
        raise damage_engine.EngineBuildError(f"{message} · {detail}" if detail else message)
    return result


def _check_trait_matrix(result, request):
    _reported_identity(result, empty_is_missing=True)
    expected = request["benchmarkTarget"]
    target = result["evaluationTarget"]
    build = result["build"]
    scene = result["matrix"]
    if (
        result["weapon"]["path"] != request["weapon"]
        or result["fireMode"] != request["fireMode"]
        or target["enemyPath"] != expected["enemy"]
        or target["steelPath"] is not expected["steelPath"]
        or any(target[key] != expected[key] for key in ("level", "headshotChance", "windowSeconds"))
        or any(
            target[key] != request.get(key, 0) for key in ("armourStrip", "elementalArmourStrip")
        )
        or any(
            target["enemyEnhancements"].get(key) != value
            for key, value in expected["enemyEnhancements"].items()
        )
        or scene["baseline_dps"] != build["full_dps"]
        or scene["baseline_kpm"] != build["kpm"]
        or not build["capacity"]["valid"]
    ):
        raise ValueError("词条回执与所选工况不符")
    _check_scenario(result["evaluationScenario"], request)
    _live_trait_rows(scene, request["roll"])


def _live_trait_rows(scene, roll, *, headshot_chance=0.0):
    suffix = roll[0] + "1"
    return {
        sign: [
            _trait_result(
                row["stat_id"],
                row[f"shown_{suffix}"],
                row["unit"],
                sum(
                    flag
                    for name, flag in _TRAIT_FLAGS.items()
                    if row.get(name) and (name != "weakpoint" or headshot_chance < 1.0)
                ),
                row[f"pct_{suffix}"] if row["modeled"] else None,
                row.get("elem_build"),
            )
            for row in scene[sign]
        ]
        for sign in ("positive", "negative")
    }


def live_trait_lines(result, roll):
    if (scene := result.get("matrix")) is None:
        baseline = result.get("baseline") or {}
        drivers, _ = _trait_reference(
            result["weapon"], {"arcanes": _selected_arcanes(result), **baseline}, {}
        )
        lines = [
            f"{scenario_line(result)} · {roll}",
            *(
                [ui("riven.traits.reference_drivers", drivers=" · ".join(drivers))]
                if drivers
                else []
            ),
            *_trait_condition_lines(result),
            *trait_lines(result),
        ]
        if result["searchWork"]["limited"]:
            lines.append(ui("riven.build.the_older_engine_did_not_finish_the"))
        lines.extend(_melee_incarnon_tier1_notes(result["weapon"]))
        return lines
    weapon = result["weapon"]
    target = result["evaluationTarget"]
    enhancements = target["enemyEnhancements"]
    variant = "default"
    if not enhancements.get("noOverguard", True):
        variant = "overguard"
    elif enhancements.get("shieldOverride"):
        variant = "shield"
    fire_mode = result["fireMode"]
    cycle = bool((result.get("evaluationScenario") or {}).get("incarnonCycle"))
    scene = {
        **scene,
        "incarnon_cycle": cycle,
        "incarnon_form": not cycle and bool(_fire_mode(weapon, fire_mode).get("isIncarnonForm")),
    }
    rows = _live_trait_rows(scene, roll, headshot_chance=target["headshotChance"])
    drivers, notes = _trait_reference(weapon, result.get("build") or {}, rows)
    return [
        *_live_trait_summary(
            result, scene, rows, roll, melee=_is_melee_weapon(weapon), drivers=drivers
        ),
        *notes,
        *_trait_condition_lines(result),
        *riven_rating.trait_matrix(
            weapon,
            {fire_mode: (_scenario_mode_label(result), {**scene, **rows})},
            roll=roll,
            variant=variant,
        ),
    ]


async def _reference_traits(host, event, port, mode, catalog_weapon, options, roll, on_solve):
    weapon, fire_mode, _ = mode
    request = damage_engine.with_portable_analysis_options(
        {"weapon": weapon, "fireMode": fire_mode, "profile": "standard", "roll": roll}, options
    )
    identity = _persistent_cache_key(port, _TRAIT_MATRIX_ENDPOINT, request)
    service = host.damage_engine
    path = service.root / "portable-live-cache" / f"{identity}.json"

    async def solve():
        if (cached := await asyncio.to_thread(_read_live_result, path)) is not None:
            try:
                _check_trait_matrix(cached, request)
                return cached
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
        async with damage_engine.simulation_session(
            host, event, managed=False, wait_timeout=SOLVE_QUEUE_TIMEOUT_S
        ):
            await service.ensure_portable(port)
            if on_solve is not None:
                await on_solve()
            result = await damage_engine._finish_compute(_trait_matrix_request(port, request))
            if result is None:
                legacy = _reference_analysis_request(mode, catalog_weapon, options, roll)
                result = await _solve_analysis(port, legacy)
                _check_reference_result(result, legacy)
            else:
                _check_trait_matrix(result, request)
                result = await _LiveEngineIdentity(service, port).verify(
                    result, empty_is_missing=True
                )
                target = result["evaluationTarget"]
                result = {
                    **result,
                    "evaluationTarget": {**target, "enemyName": target["nameEn"]},
                }
        result = {**result, "confirmedAnalysisOptions": options}
        # 旧版摘要由短期缓存复用，运行时更新后还能重新探测完整矩阵。
        if "matrix" in result and _has_live_identity(result):
            await asyncio.to_thread(_write_live_result, path, result)
        return result

    return await service.riven_build_cache.get_or_fetch(
        f"portable-traits:{damage_engine.portable_endpoint_key(port)}:{identity}",
        RESULT_TTL_S,
        solve,
        cache_if=lambda result: result.get("searchWork", {}).get("limited", 0) == 0,
    )


@damage_engine.portable_operation
async def recommendation_result(
    host,
    event,
    port,
    scope,
    catalog_weapon,
    options,
    *,
    traits=True,
    roll="3+1-",
    on_solve=None,
):
    options = damage_engine.with_gauge_charging_headshots(options)
    mode = (*scope[:2], options["benchmarkTarget"]["headshotChance"])
    if not traits:
        return await _reference_build(
            host, event, port, mode, catalog_weapon, options, on_solve=on_solve
        )
    return await _reference_traits(host, event, port, mode, catalog_weapon, options, roll, on_solve)


async def _reference_build(host, event, port, mode, catalog_weapon, options, *, on_solve=None):
    weapon, fire_mode, _ = mode
    fields = damage_engine.with_portable_analysis_options({}, options)
    target = fields.pop("benchmarkTarget")
    metric = "attackDps" if catalog_weapon.get("weaponType") in {"melee", "zaw"} else "sustainedDps"
    request = {
        **target,
        **fields,
        "weapon": weapon,
        "fireMode": fire_mode,
        "metric": metric,
        "profile": "standard",
    }
    if "arcanes" not in fields:
        request["autoArcane"] = True
    if "incarnonChoices" not in fields:
        request["autoIncarnon"] = True
    identity = _persistent_cache_key(port, "/api/build", request)
    service = host.damage_engine
    path = service.root / "portable-live-cache" / f"{identity}.json"

    async def solve():
        if (cached := await asyncio.to_thread(_read_live_result, path)) is not None:
            try:
                _build_slots(cached["baseline"], with_riven=False)
                return cached
            except (KeyError, TypeError, ValueError):
                pass
        async with damage_engine.simulation_session(
            host, event, managed=False, wait_timeout=SOLVE_QUEUE_TIMEOUT_S
        ):
            await service.ensure_portable(port)
            if on_solve is not None:
                await on_solve()
            reply = await damage_engine._finish_compute(
                damage_engine.portable_request(
                    port, "/api/build", request, timeout=BUILD_SOLVE_TIMEOUT_S
                )
            )
            engine = _LiveEngineIdentity(service, port)
            reply = await engine.verify(reply)
        result = _reference_build_result(reply, request, options)
        if engine.confirmed:
            await asyncio.to_thread(_write_live_result, path, result)
        return result

    return await service.riven_build_cache.get_or_fetch(
        f"portable-build:{damage_engine.portable_endpoint_key(port)}:{identity}",
        RESULT_TTL_S,
        solve,
    )


def _reference_build_result(reply, request, options, *, with_riven=False):
    context = reply["evaluationContext"]
    target = reply["evaluationTarget"]
    scenario = reply["evaluationScenario"]
    enhancements = context["enemy_enhancements"]
    if (
        reply["weapon"]["path"] != request["weapon"]
        or reply["fireMode"] != request["fireMode"]
        or reply["scoreMetric"] != "killsPerMinute"
        or target["path"] != request["enemy"]
        or context["level"] != request["level"]
        or context["steel_path"] is not request["steelPath"]
        or context["headshotChance"] != request["headshotChance"]
        or context["windowSeconds"] != request["windowSeconds"]
        or context["armour_strip"] != request.get("armourStrip", 0)
        or context["elemental_armour_strip"] != request.get("elementalArmourStrip", 0)
        or any(
            enhancements.get(key) != value for key, value in request["enemyEnhancements"].items()
        )
    ):
        raise ValueError("配装回执与所选工况不符")
    _check_scenario(scenario, request)
    route = reply.get("incarnonChoices") or {}
    if any(
        route.get(tier) != branch for tier, branch in request.get("incarnonChoices", {}).items()
    ):
        raise ValueError("配装回执的灵化路线与指定选择不符")
    build = {**reply["build"], "incarnonChoices": route}
    if not with_riven:
        _build_slots(build, with_riven=False)
    chosen = ((reply.get("autoLoadout") or {}).get("arcane") or {}).get("chosen") or ()
    arcanes = []
    for arc in chosen:
        name_zh, name_en = arc.get("nameZh"), arc.get("nameEn")
        if not name_en:
            name_en = (dc.find_arcane(name_zh or "", exact=True) or {}).get("name")
        name_en = name_en or arc["path"].rsplit("/", 1)[-1]
        arcanes.append(
            {
                "path": arc["path"],
                "rank": arc["rank"],
                **{key: arc[key] for key in ("stacks", "uptime") if key in arc},
                "nameZh": name_zh or name_en,
                "nameEn": name_en,
            }
        )
    return {
        **_reported_identity(reply),
        "weapon": reply["weapon"],
        "fireMode": reply["fireMode"],
        "stance": reply.get("stance"),
        "exilus": reply.get("exilus"),
        "arcanes": arcanes,
        "innateElement": reply.get("innateElement"),
        ("actual" if with_riven else "baseline"): build,
        "evaluationScenario": scenario,
        "evaluationTarget": {
            "enemyPath": target["path"],
            "enemyName": target["nameEn"],
            "level": context["level"],
            "steelPath": context["steel_path"],
            "headshotChance": context["headshotChance"],
            "windowSeconds": context["windowSeconds"],
            "hitLocation": context["hit_location"],
            "armourStrip": context["armour_strip"],
            "elementalArmourStrip": context["elemental_armour_strip"],
            "enemyEnhancements": request["enemyEnhancements"],
        },
        "confirmedAnalysisOptions": options,
    }


def _valid_target(result, headshot, requested=None, *, armour_strip=0, elemental_strip=0):
    expected = (
        damage_engine.portable_target_fields(TARGET, dc.default_target())
        if requested is None
        else requested
    )
    target = result["evaluationTarget"]
    return (
        target["enemyPath"] == expected["enemy"]
        and target["level"] == expected["level"]
        and target["steelPath"] is expected["steelPath"]
        and target["enemyEnhancements"] == expected["enemyEnhancements"]
        and target["headshotChance"] == headshot
        and target["windowSeconds"] == expected["windowSeconds"]
        and target["armourStrip"] == armour_strip
        and target["elementalArmourStrip"] == elemental_strip
        and target["hitLocation"] == "body"
        and result["scoreMetric"] == "windowedDps"
        and (requested is not None or len(result["targetCalibration"]["hardnessNodes"]) == 3)
    )


async def benchmark_options(host, port, target):
    spec = {**dc.default_target(), **target}
    enemies = {dc.DEFAULT_ENEMY: [TARGET]}
    if spec["enemy"] and spec["enemy"]["name"] != dc.DEFAULT_ENEMY:
        service = host.damage_engine
        await service.ensure_portable(port)
        _, enemies = await damage_engine.portable_catalog(service, port)
    path, model = damage_engine.portable_target_enemy(spec, enemies)
    return {
        "benchmarkTarget": {**damage_engine.portable_target_fields(path, spec), **model},
        **damage_engine.combat_replay_options(spec.get("combat_options", {})),
    }


def weapon_benchmark_options(options, weapon, target):
    if "benchmarkTarget" not in options:
        return options
    benchmark = {**options["benchmarkTarget"], "headshotChance": _headshot_chance(weapon, target)}
    return {**options, "benchmarkTarget": benchmark}


def analysis_request(
    mode,
    card,
    polarity,
    *,
    source_disposition=None,
    options: damage_engine.PortableAnalysisOptions | None = None,
):
    weapon, fire_mode, _ = mode
    if (
        type(card.get("rank")) is not int
        or not 0 <= card["rank"] <= 8
        or (polarity is not None and polarity not in POLARITIES)
    ):
        raise damage_engine.EngineError(ui("riven.build.enter_the_riven_upgrade_rank_0_8"))
    if source_disposition is not None and (
        not math.isfinite(source_disposition) or not 0 < source_disposition <= 2
    ):
        raise damage_engine.EngineError(ui("riven.build.check_the_disposition_when_the_card_was"))
    stats = []
    card_weapon = card.get("weapon")
    melee = card_weapon and any(
        row["category"] == "Melee" for row in riven_rating.match_weapon(card_weapon)
    )
    for negative, lines in ((False, card["bonuses"]), (True, (card["malus"],))):
        for line in lines:
            if line is None:
                continue
            stat, value = line["id"], line["value"]
            if stat == "damage" and melee:
                stat = "melee_damage"
            stat = MELEE_ALIASES.get(stat, riven_rating._STAT.get(stat, stat))
            code = MELEE_CODES.get(stat) or GUN_CODES.get(stat)
            if code is None:
                raise damage_engine.EngineError(
                    ui("riven.build.this_stat_cannot_be_used_in_the", stat=stat)
                )
            if stat.startswith("damage_to_") and (value > 1) == negative:
                raise damage_engine.EngineError(
                    ui("riven.build.check_the_faction_multiplier_and_trait_direction")
                )
            magnitude = (
                round(abs(value - 1) * 100, 8) if stat.startswith("damage_to_") else abs(value)
            )
            if not math.isfinite(magnitude) or not magnitude > 0:
                raise damage_engine.EngineError(ui("riven.build.check_the_trait_values"))
            stats.append({"code": code, "value": magnitude, "negative": negative})
    if len({stat["code"] for stat in stats}) != len(stats):
        raise damage_engine.EngineError(ui("riven.build.a_trait_is_repeated"))
    request = {
        "weapon": weapon,
        "fireMode": fire_mode,
        "disposition": REFERENCE_DISPOSITION,
        "stats": stats,
        "rivenCard": {
            "rank": card["rank"],
            "polarity": POLARITIES.get(polarity, _RIVEN_POLARITY_PLACEHOLDER),
        },
        "profile": "standard",
        "headshotChance": (options or {})
        .get("benchmarkTarget", {})
        .get("headshotChance", _headshot_chance(weapon, {})),
        "_reuseIncarnonWitness": True,
        "_useBakedIncarnonBaselines": True,
    }
    if source_disposition is not None:
        request["sourceDisposition"] = source_disposition
    request = damage_engine.with_portable_analysis_options(request, options)
    return damage_engine.with_gauge_charging_headshots(request)


def check_result(result, request):
    returned = result["actual"]["riven"]
    target_disposition = request["disposition"]
    scale = target_disposition / request.get("sourceDisposition", target_disposition)
    expected_stats, actual_stats = request["stats"], returned["stats"]
    same_stats = len(expected_stats) == len(actual_stats) and all(
        before["code"] == after["code"]
        and before["negative"] is after["negative"]
        and math.isclose(before["value"] * scale, after["value"], rel_tol=1e-12, abs_tol=1e-8)
        for before, after in zip(expected_stats, actual_stats)
    )
    if (
        result["engineFingerprint"] != damage_engine.current_portable_identity().fingerprint
        or result["weapon"]["path"] != request["weapon"]
        or result["fireMode"] != request["fireMode"]
        or result["scoreMetric"] != "windowedDps"
        or result["disposition"] != target_disposition
        or not same_stats
        or type(returned["rank"]) is not int
        or any(returned[key] != value for key, value in request["rivenCard"].items())
        or type(returned["drain"]) is not int
        or returned["drain"] != 10 + returned["rank"]
        or not _valid_target(
            result,
            request["headshotChance"],
            request.get("benchmarkTarget"),
            armour_strip=request.get("armourStrip", 0),
            elemental_strip=request.get("elementalArmourStrip", 0),
        )
        or type(result["searchWork"]["limited"]) is not int
    ):
        raise damage_engine.EngineError(ui("riven.build.the_estimate_did_not_match_this_card"))
    _placement(result["actual"], stance=result.get("stance"))
    if requested := request.get("exilus"):
        selected = result.get("exilus") or result["actual"].get("exilus")
        acknowledged = "exilus" in result or "exilus" in result["actual"]
        if not acknowledged or (
            requested.get("mode") != "auto"
            and any((selected or {}).get(key) != value for key, value in requested.items())
        ):
            raise damage_engine.EngineError(
                ui("riven.build.the_standalone_engine_did_not_confirm_the")
            )
    if arcanes := request.get("arcanes"):
        active = {
            (row["path"], row["rank"])
            for row in result.get("arcaneStates", ())
            if row.get("applied")
        }
        if active != {(row["path"], row["rank"]) for row in arcanes}:
            raise damage_engine.EngineError(
                ui("riven.build.the_build_search_used_different_arcanes")
            )
    _check_scenario(result.get("evaluationScenario") or {}, request)


def _check_scenario(actual_scenario, request):
    for key, value in request.get("scenario", {}).items():
        actual = actual_scenario.get(key, False if key == "modelSpread" else None)
        if key == "combatState" and isinstance(actual, dict):
            actual = {name: actual.get(name) for name in value}
        if actual != value:
            raise damage_engine.EngineError(ui("riven.build.the_standalone_engine_did_not_use_the"))


async def _solve_analysis(port, request, *, rank=None):
    try:
        return await damage_engine._finish_compute(
            damage_engine.portable_request(port, "/api/analyze", request, timeout=SOLVE_TIMEOUT_S)
        )
    except damage_engine.EngineBuildError as exc:
        detail = str(exc)
        if any(
            text in detail.casefold()
            for text in (
                "weapon is not in the portable riven catalog",
                "weapon analysis is unavailable",
                "weapon is unavailable",
            )
        ):
            raise CoverageUnavailable(detail) from None
        if (
            rank is not None
            and rank < 8
            and re.search(
                r"\b(?:max[ -]?rank|rank\s*(?:must be|[:=])?\s*8|full[ -]?rank)\b",
                detail,
                re.I,
            )
        ):
            raise damage_engine.EngineBuildError(
                ui("riven.build.this_portable_engine_only_supports_max_rank")
            ) from None
        if "Riven stat" in detail and "outside" in detail:
            hint = ui("riven.build.traits_fall_outside_the_entered_disposition_range")
            raise damage_engine.EngineBuildError(hint) from None
        raise


@damage_engine.portable_operation
async def analyze(
    host,
    event,
    port,
    mode,
    card,
    polarity,
    *,
    source_disposition=None,
    options: damage_engine.PortableAnalysisOptions | None = None,
    on_solve=None,
):
    request = analysis_request(
        mode, card, polarity, source_disposition=source_disposition, options=options
    )
    unspecified_polarity = polarity is None
    identity = damage_engine.portable_replay_fingerprint(
        {"request": request, "unspecifiedPolarity": unspecified_polarity}
    )
    service = host.damage_engine

    async def solve():
        async with damage_engine.simulation_session(
            host, event, managed=False, wait_timeout=SOLVE_QUEUE_TIMEOUT_S
        ):
            await service.ensure_portable(port)
            if on_solve is not None:
                await on_solve()
            result = await _solve_analysis(port, request, rank=card["rank"])
        check_result(result, request)
        if unspecified_polarity:
            result = _fit_unspecified_riven_polarity(result)
        return {
            **result,
            "cardSourceDisposition": source_disposition,
            **({"confirmedAnalysisOptions": options} if options else {}),
        }

    return await service.riven_build_cache.get_or_fetch(
        f"portable-result:{damage_engine.portable_endpoint_key(port)}:{identity}",
        RESULT_TTL_S,
        solve,
        cache_if=lambda result: result["searchWork"]["limited"] == 0,
    )


def _riven_build_request(analysis, catalog):
    """只有目录可核对牌面资格和数值时，才使用只消费实值的配装接口。"""
    if analysis["rivenCard"]["rank"] != 8 or not catalog.get("rivenStats"):
        return None
    stats = analysis["stats"]
    negatives = sum(row["negative"] for row in stats)
    factors = riven_analysis.FACTOR.get((len(stats) - negatives, negatives))
    if factors is None:
        return None
    disposition = analysis["disposition"]
    source = analysis.get("sourceDisposition", disposition)
    fusion = 0
    for row in stats:
        rule = catalog["rivenStats"].get(row["code"], {})
        negative = row["negative"]
        base = rule.get("baseValue")
        if rule.get(
            "canNegative" if negative else "canPositive"
        ) is not True or not damage_engine._bounded_number(base, low=1e-12):
            return None
        fusion += bool(rule.get("isFusion"))
        nominal = base * source * factors[negative]
        if (negative and rule.get("isFusion")) or not (
            nominal * 0.9 - 0.11 <= row["value"] <= nominal * 1.1 + 0.11
        ):
            return None
    if fusion > 1:
        return None
    target = analysis.get("benchmarkTarget") or {
        **damage_engine.portable_target_fields(TARGET, dc.default_target()),
        "headshotChance": analysis["headshotChance"],
    }
    options = {
        key: value
        for key, value in analysis.items()
        if key in damage_engine.PortableAnalysisOptions.__optional_keys__
        and key != "benchmarkTarget"
    }
    return {
        **target,
        **options,
        "weapon": analysis["weapon"],
        "fireMode": analysis["fireMode"],
        "profile": analysis["profile"],
        "metric": "killsPerMinute",
        "autoArcane": "arcanes" not in options,
        "autoIncarnon": "incarnonChoices" not in options,
        "riven": {
            **analysis["rivenCard"],
            "stats": [{**row, "value": row["value"] * (disposition / source)} for row in stats],
        },
    }


@damage_engine.portable_operation
async def build_riven(
    host, event, port, mode, card, polarity, catalog, *, source_disposition, options, on_solve
):
    """走标准档配装搜索，使用固定回放恢复可实际使用的槽序。"""
    analysis = analysis_request(
        mode, card, polarity, source_disposition=source_disposition, options=options
    )
    request = _riven_build_request(analysis, catalog)
    if request is None:
        return None
    service = host.damage_engine
    identity = damage_engine.portable_replay_fingerprint(
        {
            "endpoint": "/api/build",
            "request": request,
            "sourceDisposition": source_disposition,
            "unspecifiedPolarity": polarity is None,
        }
    )

    async def solve():
        async with damage_engine.simulation_session(
            host, event, managed=False, wait_timeout=SOLVE_QUEUE_TIMEOUT_S
        ):
            await service.ensure_portable(port)
            await on_solve()
            reply = await damage_engine._finish_compute(
                damage_engine.portable_request(
                    port, "/api/build", request, timeout=BUILD_SOLVE_TIMEOUT_S
                )
            )
            engine = _LiveEngineIdentity(service, port)
            reply = await engine.verify(reply)
        result = _reference_build_result(reply, request, options, with_riven=True)
        actual = result["actual"]
        returned = actual["riven"]
        exilus = request.get("exilus")
        auto = reply.get("autoLoadout") or {}
        score = actual["objectiveScore"]
        if (
            actual["includesRiven"] is not True
            or any(returned.get(key) != value for key, value in request["riven"].items())
            or not damage_engine._bounded_number(score)
            or (
                request["autoArcane"]
                and not isinstance((auto.get("arcane") or {}).get("chosen"), list)
            )
            or (request["autoIncarnon"] and actual["incarnonChoices"] and not auto.get("incarnon"))
            or (
                exilus
                and (
                    "exilus" not in reply
                    or (
                        exilus.get("mode") != "auto"
                        and any(
                            (result["exilus"] or {}).get(key) != value
                            for key, value in exilus.items()
                        )
                    )
                )
            )
        ):
            raise ValueError("带卡配装回执与输入不符")
        actual["riven"] = {**returned, "drain": 10 + returned["rank"]}
        if polarity is None:
            result["unspecifiedRivenPolarity"] = True
        async with service.replays.slot():
            actual["forma"] = await _riven_slot_plan(port, result, catalog, engine=engine)
        _placement(actual, stance=result.get("stance"))
        return {
            **result,
            "disposition": analysis["disposition"],
            "cardSourceDisposition": source_disposition,
            "scoreMetric": reply["scoreMetric"],
            "scoringValues": {"actual": score},
            "searchWork": {"limited": 0},
        }

    return await service.riven_build_cache.get_or_fetch(
        f"portable-riven-build:{damage_engine.portable_endpoint_key(port)}:{identity}",
        RESULT_TTL_S,
        solve,
    )


def _polarity_label(code):
    key = POLARITY_KEYS.get(code)
    if key is None:
        return None
    if uses_tc_pack():
        if key == "universal":
            name = language_term("/Lotus/Language/Mobile/Universal").text
        else:
            name = language_term(f"/Lotus/Language/TennoWay/{key.capitalize()}").text
    else:
        name = ui("riven.build.universal") if key == "universal" else key.capitalize()
    return f"⟦pol:{key}⟧{name}"


def _placement(actual, *, stance=None):
    plan = actual["forma"]
    riven = actual["riven"]
    placement = plan["placement"]
    by_origin = {mod["slot"]: mod for mod in actual["mods"]}
    origins = [slot["origin"] for slot in placement if slot is not None]
    card_slots = [
        slot for slot in placement if slot is not None and slot["origin"] == riven["slot"]
    ]
    raw_drain = riven["drain"]
    exilus_drain = (actual.get("exilus") or {}).get("drain", 0)
    stance = stance or actual.get("stance")
    limit = actual.get("capacityLimit")
    expected_limit = 60
    if stance:
        gain = stance.get("capacityGain", 0)
        if type(gain) is not int or gain < 0:
            raise ValueError("架势容量增益无效")
        expected_limit = limit if limit is not None else 60 + gain
    if (
        plan["fits"] is not True
        or type(exilus_drain) is not int
        or exilus_drain < 0
        or type(expected_limit) is not int
        or expected_limit < 60
        or (limit is not None and (type(limit) is not int or limit != expected_limit))
        or type(plan["limit"]) is not int
        or plan["limit"] != expected_limit
        or plan["drain"]
        != exilus_drain + sum(slot["drain"] for slot in placement if slot is not None)
        or not 0 <= plan["drain"] <= plan["limit"]
        or len(placement) != 8
        or riven["slot"] in by_origin
        or len(by_origin) != len(actual["mods"])
        or len(origins) != len(set(origins))
        or set(origins) != {*by_origin, riven["slot"]}
        or any(
            type(slot["drain"]) is not int or slot["drain"] < 0
            for slot in placement
            if slot is not None
        )
        or len(card_slots) != 1
        or card_slots[0]["drain"]
        not in (math.ceil(raw_drain / 2), raw_drain, math.ceil(raw_drain * 1.25))
    ):
        raise ValueError("配装容量或槽位无效")
    return plan, riven, placement, by_origin


def _fit_unspecified_riven_polarity(result):
    """未知极性不能预先匹配原生槽，除非该槽本来就是通用极性。"""
    actual = result["actual"]
    plan, riven, placement, _ = _placement(actual, stance=result.get("stance"))
    index, slot = next(
        (index, slot)
        for index, slot in enumerate(placement)
        if slot is not None and slot["origin"] == riven["slot"]
    )
    if slot.get("polarity") != "AP_ANY":
        changes = plan.get("slots", {})
        added = int(str(index) not in changes)
        half = (riven["drain"] + 1) // 2
        placement = list(placement)
        placement[index] = {**slot, "drain": half, "polarity": riven["polarity"]}
        plan = {
            **plan,
            "drain": plan["drain"] - slot["drain"] + half,
            "total": plan["total"] + added,
            "slots": {**changes, str(index): riven["polarity"]},
            "placement": placement,
        }
        if "regular" in plan:
            plan["regular"] += added
        actual = {**actual, "forma": plan}
        _placement(actual, stance=result.get("stance"))
    return {**result, "actual": actual, "unspecifiedRivenPolarity": True}


def enemy_label(path, english, fallback=""):
    if uses_tc_pack():
        if path:
            return term(path, "name", official_en=english or "").display()
        return ui("term.missing")
    if is_en():
        return english
    name = riven_rating.display_names().get("enemies", {}).get(path)
    return name or fallback or (find_enemy_exact(english) or {}).get("zh") or english


def _scenario_mode_label(result):
    weapon = result.get("weapon") or {}
    scenario = result.get("evaluationScenario") or {}
    if label := riven_rating.melee_scenario_mode_label(scenario):
        return label
    if scenario.get("incarnonCycle"):
        return riven_rating.incarnon_cycle_label(
            weapon, scenario, (result.get("evaluationTarget") or {}).get("headshotChance", 0.0)
        )
    melee = (
        bool(result.get("stance"))
        or weapon.get("category") == "Melee"
        or weapon.get("weaponType") in {"melee", "zaw"}
    )
    return _mode_label(weapon, result["fireMode"], melee=melee)


def scenario_line(result, *, show_defense=True):
    target = result["evaluationTarget"]
    mode = _scenario_mode_label(result)
    weakpoint_chance = target["headshotChance"]
    hit = (
        ui("riven.build.weak_points", weakpoint_chance=f"{weakpoint_chance:.0%}")
        if weakpoint_chance
        else ui("riven.build.body")
    )
    if weakpoint_chance == 1.0 and (
        (result.get("weapon") or {}).get("path") in HEADSHOT_REQUIRED_WEAPONS
    ):
        hit += ui("riven.build.headshot_triggered")
    english = target["enemyName"]
    name = enemy_label(target.get("enemyPath"), english)
    if (distance := target.get("distance")) is not None:
        hit += ui("riven.build.target_distance", distance=f"{distance:g}")
    difficulty = (
        _steel_path_name()
        if target.get("steelPath", True)
        else game_label("/Lotus/Language/Labels/NormalModeShort", "普通", "Normal")
    )
    defense = " · " + _defense_line(target) if show_defense else ""
    if show_defense and (seconds := target.get("windowSeconds")) is not None:
        defense += ui("riven.build.target_duration", seconds=f"{seconds:g}")
    return ui(
        "riven.build.target_scenario",
        mode=mode,
        difficulty=difficulty,
        enemy=name,
        level=target["level"],
        hit=hit,
        defense=defense,
    )


def _defense_line(target):
    enemy = find_enemy_exact(target["enemyName"])
    enhancements = target.get("enemyEnhancements") or {}
    if not uses_tc_pack():
        return " · ".join(damage_engine.portable_defense_labels(enemy, enhancements))

    guard = ui(
        "riven.build.without_layer"
        if enhancements.get("noOverguard", True)
        else "riven.build.with_layer",
        layer=_overguard_name(),
    )
    shield = language_term("/Lotus/Language/Labels/HUD_COLOR_SHIELD").text
    override = enhancements.get("shieldOverride")
    if override:
        shield = ui("riven.build.simulated_shield", shield=shield, base=f"{override:g}")
    elif override == 0 or not (enemy or {}).get("base_shield"):
        shield = ui("riven.build.without_layer", layer=shield)
    else:
        shield = ui("riven.build.native_shield", shield=shield)
    return f"{guard} · {shield}"


def _card_basis_line(result):
    target = result["disposition"]
    source = result.get("cardSourceDisposition")
    if source is None:
        return ui("riven.build.uses_the_card_values_shown_original_disposition")
    return ui(
        "riven.build.original_disposition_reference", source=f"{source:g}", target=f"{target:g}"
    )


def _evolution_identity(path, code):
    return f"{path}/evolution/{code}" if path else None


def evolution_lines(weapon, choices, *, reference=False):
    """列出本次实际采用的进化，英文按同版本的武器路径与分支取显示数据。"""
    choices = choices or {}
    options = {
        option["id"]: option
        for tier in (weapon.get("incarnon") or ())
        for option in tier["options"]
    }
    codes = [choices[key] for key in sorted(choices)]
    if "1-1" in options and "1-1" not in codes:
        codes.insert(0, "1-1")
    notes = _melee_incarnon_tier1_notes(weapon) if reference else []
    if not codes and not notes:
        return []
    names = riven_rating.display_names()
    path = weapon.get("path")
    descriptions = names.get("incarnon", {}).get(path, {})
    descriptions_zh = names.get("incarnonZh", {}).get(path, {})
    evo, _ = _load_evo_data()
    tiers = evo.get(_weapon_family_key({"name": weapon.get("nameEn")}), {}).get("tiers", {})
    lines = [ui("riven.build.incarnon_evolutions"), *notes]
    for code in codes:
        option = options.get(code, {})
        en_label, en_effect = descriptions.get(code, ("", ""))
        tier, _, position = code.partition("-")
        fallback_options = tiers.get(tier, ())
        fallback = (
            fallback_options[int(position) - 1]
            if position.isdecimal() and 1 <= int(position) <= len(fallback_options)
            else {}
        )
        if uses_tc_pack():
            identity = _evolution_identity(path, code)
            label = (
                _incarnon_form_name()
                if code == "1-1"
                else (
                    term(
                        identity, "name", official_en=en_label or option.get("labelEn") or ""
                    ).display()
                    if identity
                    else ui("term.missing")
                )
            )
            description = term(identity, "description") if identity else None
            effect = (
                description.text
                if description and description.resolved_locale
                else ui("riven.build.effect_unavailable")
            )
        elif is_en():
            label = (
                en_label or option.get("labelEn") or option.get("label") or fallback.get("name", "")
            )
            effect = (
                en_effect
                or option.get("descriptionEn")
                or option.get("description")
                or fallback.get("description")
            )
            effect = effect or "Effect description unavailable"
        else:
            label = option.get("label") or en_label or fallback.get("name", "")
            effect = (
                descriptions_zh.get(code)
                or option.get("description")
                or fallback.get("description", "")
            )
            effect = effect.replace("。；", "。").replace("；", "，").replace("。：", "，")
            if "射速/攻速" in effect:
                english = en_effect.casefold()
                melee = "attack speed" in english or (
                    "fire rate" not in english and _is_melee_weapon(weapon)
                )
                effect = effect.replace("射速/攻速", "攻速" if melee else "射速")
        if code == "1-1" and (not label or label == code):
            label = _incarnon_form_name()
        name = f"{code} {label}" if label and label != code else code
        lines.append(f"· {name} · {effect}" if effect else f"· {name}")
    return lines


def _build_slots(build, *, with_riven, stance=None):
    slots = [None] * 8
    if with_riven:
        _, card, placement, mods = _placement(build, stance=stance)
        for index, slot in enumerate(placement):
            if slot is None:
                continue
            origin = slot["origin"]
            placed = card if origin == card["slot"] else mods[origin]
            slots[index] = {**placed, "slot": index}
    else:
        if build["includesRiven"] or not build["forma"]["fits"]:
            raise ValueError("无紫卡底表装配不可用")
        if placement := build["forma"].get("placement"):
            mods = {mod["slot"]: mod for mod in build["mods"]}
            origins = [slot["origin"] for slot in placement if slot is not None]
            if len(placement) != 8 or len(origins) != len(mods) or set(origins) != mods.keys():
                raise ValueError("无紫卡底表槽位无效")
            return [
                {**mods[slot["origin"]], "slot": index} if slot is not None else None
                for index, slot in enumerate(placement)
            ]
        for mod in build["mods"]:
            index = mod["slot"]
            if not 0 <= index < len(slots) or slots[index] is not None:
                raise ValueError("无紫卡底表槽位无效")
            slots[index] = mod
    return slots


def _fit_reference_slots(request, validation):
    """旧参考表缺少移槽后的槽序，按现有槽序补足极化。"""
    deficit = validation["capacity"] - validation["capacityLimit"]
    polarities = list(request["slotPolarities"])
    changes = sorted(
        (
            (row["drain"] - (row["rawDrain"] + 1) // 2, row["slot"], row["modPolarity"])
            for row in validation["assignments"]
            if row["modPolarity"] and row["slot"] < len(polarities)
        ),
        reverse=True,
    )
    for saving, slot, polarity in changes:
        if saving <= 0:
            break
        polarities[slot] = polarity
        deficit -= saving
        if deficit <= 0:
            return {**request, "slotPolarities": polarities}
    raise damage_engine.EngineBuildError("参考配装超过容量")


def _serration_alternative(request):
    """在原工况同槽试算满级膛线。"""
    mods = request["mods"]
    if "riven" in request or any(mod["path"] == _SERRATION for mod in mods):
        return None
    for index, mod in enumerate(mods):
        if mod["path"] == _HEAVY_CALIBER and mod["rank"] == 10:
            replacement = {**mod, "path": _SERRATION}
            return mod["slot"], {
                **request,
                "mods": [*mods[:index], replacement, *mods[index + 1 :]],
            }
    return None


@damage_engine.portable_operation
async def _mod_gains(
    service, port, request, *, baseline_request=None, persistent=False, unspecified_polarity=False
):
    """用完整配装和各槽留空时的同靶 DPS 作对照。"""
    fields = [
        damage_engine.current_portable_identity().fields(),
        damage_engine.portable_endpoint_key(port),
        request,
        baseline_request,
    ]
    if unspecified_polarity:
        fields.append("unspecifiedRivenPolarity")
    identity = hashlib.sha256(json.dumps(fields, sort_keys=True).encode())
    key = identity.hexdigest()

    async def fetch():
        if persistent:
            disk_key = _persistent_cache_key(port, "/api/simulate", request)
            path = service.root / "portable-live-cache" / f"{disk_key}.json"
            if (cached := await asyncio.to_thread(_read_live_result, path)) is not None:
                try:
                    return {
                        **cached,
                        "without": {int(slot): dps for slot, dps in cached["without"].items()},
                    }
                except (AttributeError, KeyError, ValueError):
                    pass
        body = request
        replacement_slot = None
        capacity_saved = 0
        comparison_complete = True
        baseline = None
        engine = _LiveEngineIdentity(service, port)

        async def replay(body):
            response = await damage_engine._finish_compute(
                damage_engine.portable_request(port, "/api/simulate", body, timeout=5)
            )
            response = await engine.verify(response)
            window, validation = damage_engine.validate_fixed_replay(
                response, body, require_build_label=False
            )
            if (response.get("incarnonChoices") or {}) != body["incarnonChoices"]:
                raise damage_engine.EngineError("固定回放的灵化路线不符")
            return window["windowDps"], validation, response

        async def fitted(body):
            measurement = await replay(body)
            if not measurement[1]["valid"] and "riven" not in body:
                body = _fit_reference_slots(body, measurement[1])
                measurement = await replay(body)
            if not measurement[1]["valid"]:
                raise damage_engine.EngineBuildError(ui("riven.build.the_build_exceeds_capacity"))
            return body, measurement

        async with service.replays.slot():
            await service.ensure_portable(port)
            body, (full, validation, response) = await fitted(body)
            if baseline_request is not None:
                try:
                    _, (baseline, _, _) = await fitted(baseline_request)
                except damage_engine.EngineVersionMismatch:
                    raise
                except damage_engine.EngineError:
                    comparison_complete = False
            if (alternative := _serration_alternative(body)) is not None:
                slot, alternate_body = alternative
                try:
                    alternate_dps, alternate_loadout, alternate_response = await replay(
                        alternate_body
                    )
                    saving = validation["capacity"] - alternate_loadout["capacity"]
                    valid = alternate_loadout["valid"]
                except damage_engine.EngineVersionMismatch:
                    raise
                except (KeyError, TypeError, ValueError):
                    comparison_complete = False
                else:
                    if valid and saving > 0 and math.isclose(full, alternate_dps, rel_tol=1e-12):
                        body, full = alternate_body, alternate_dps
                        validation, response = alternate_loadout, alternate_response
                        replacement_slot, capacity_saved = slot, saving
            stats = response.get("moddedStats") or {}
            zero_stack_panel = None
            stacked = [
                arc
                for arc in response.get("arcanes", ())
                if arc.get("applied") and (arc.get("stacks") or 0) > 0
            ]
            if stacked and body.get("arcanes"):
                paths = {arc["path"] for arc in stacked}
                neutral = [
                    {**arc, "stacks": 0} if arc["path"] in paths else arc for arc in body["arcanes"]
                ]
                try:
                    _, _, initial = await replay({**body, "arcanes": neutral})
                    zero_stack_panel = initial.get("moddedStats")
                except damage_engine.EngineVersionMismatch:
                    raise
                except damage_engine.EngineError:
                    comparison_complete = False
            unsupported = set(response.get("unsupported") or ())
            variants = {}
            for mod in body["mods"]:
                replaced = [row for row in body["mods"] if row["slot"] != mod["slot"]]
                if f"weapon-mod-mechanic-unmodeled:{mod['path']}" not in unsupported:
                    variants[mod["slot"]] = {**body, "mods": replaced}
            if card := body.get("riven"):
                variants[card["slot"]] = {k: v for k, v in body.items() if k != "riven"}
            without = {}
            for slot, variant in variants.items():
                try:
                    dps, variant_loadout, _ = await replay(variant)
                    if variant_loadout["valid"]:
                        without[slot] = dps
                except damage_engine.EngineBuildError:
                    continue
                except damage_engine.EngineVersionMismatch:
                    raise
                except damage_engine.EngineError:
                    break
        shown = zero_stack_panel or stats
        equipment = {
            "exilus": response.get("exilus") if body.get("exilus") else None,
            "arcanes": response.get("arcanes", []) if body.get("arcanes") else [],
            "stance": response.get("stance") or (response.get("selection") or {}).get("stance"),
        }
        result = {
            "full": full,
            "baseline": baseline,
            "without": without,
            "capacity": validation,
            "stats": {key: shown.get(key) for key in (*damage_engine.PANEL_FIELDS, "damageTypes")},
            "panel_stack_assumptions": [
                {key: arc.get(key) for key in ("nameEn", "nameZh", "stacks")} for arc in stacked
            ],
            "panel_includes_stacks": bool(stacked and not zero_stack_panel),
            "stacked_panel": {
                key: stats[key]
                for key in damage_engine.PANEL_FIELDS
                if zero_stack_panel and key in stats and zero_stack_panel.get(key) != stats[key]
            },
            "has_overguard": bool((response.get("targetDamage") or {}).get("overguard")),
            "polarities": body["slotPolarities"],
            "equipment": equipment,
            "serration_slot": replacement_slot,
            "capacity_saved": capacity_saved,
            "complete": comparison_complete and len(without) == len(variants),
        }
        if engine.confirmed:
            result.update(_reported_identity(response))
            if persistent and result["complete"]:
                await asyncio.to_thread(_write_live_result, path, result)
        return result

    return await service.portable_gains.get_or_fetch(
        key, RESULT_TTL_S, fetch, cache_if=lambda result: result["complete"]
    )


def build_replay_request(
    result,
    weapon_path,
    slots,
    polarities,
    route,
    *,
    with_riven=False,
    options: damage_engine.PortableReplayOptions | None = None,
):
    """整套配装和拆卡对照共用请求。调用方先核对辅助装备属于本次求解工况。"""
    target = result["evaluationTarget"]
    request = {
        "weapon": weapon_path,
        "fireMode": result["fireMode"],
        "enemy": target["enemyPath"],
        "level": target["level"],
        "steelPath": target["steelPath"],
        "headshotChance": target["headshotChance"],
        "armourStrip": target["armourStrip"],
        "elementalArmourStrip": target["elementalArmourStrip"],
        "enemyEnhancements": {
            key: value
            for key, value in target["enemyEnhancements"].items()
            if key in damage_engine.PortableEnemyEnhancements.__optional_keys__
        },
        "windowSeconds": target["windowSeconds"],
        "metric": "windowedDps",
        "damageModel": "target",
        "slotPolarities": polarities,
        "incarnonChoices": route,
        "mods": [
            {key: row[key] for key in ("path", "rank", "slot")}
            for row in slots
            if row is not None and "path" in row
        ],
    }
    if with_riven:
        request["riven"] = next(row for row in slots if row is not None and "path" not in row)
    request = damage_engine.with_portable_replay_options(request, options)
    return damage_engine.with_gauge_charging_headshots(request)


def _selected_arcanes(result):
    if "arcanes" in result:
        return result["arcanes"] or []
    return [arc for arc in result.get("arcaneStates", ()) if arc.get("applied") is True]


def _build_replay_options(result, build, confirmed=None):
    confirmed = {**(result.get("confirmedAnalysisOptions") or {}), **(confirmed or {})}
    options = {
        key: confirmed[key]
        for key in ("arcanes", "innateElement", "innateElementValue", "kitgunParts")
        if key in confirmed
    }
    if innate := result.get("innateElement"):
        options.setdefault("innateElement", innate["damageType"])
        options.setdefault("innateElementValue", innate["value"])
    if "arcanes" not in options:
        arcanes = _selected_arcanes(result)
        if "arcanes" in result or arcanes:
            keys = ("path", "rank", "stacks", "uptime") if "arcanes" in result else ("path", "rank")
            options["arcanes"] = [
                {key: arc[key] for key in keys if arc.get(key) is not None} for arc in arcanes
            ]
    selected = build.get("exilus") or result.get("exilus")
    fixed = confirmed.get("exilus") or {}
    exilus = selected or (fixed if fixed.get("path") else None)
    if exilus:
        options["exilus"] = {key: exilus[key] for key in ("path", "rank")}
        if (polarity := exilus.get("slotPolarity")) is not None:
            options["specialSlotPolarities"] = {"exilus": polarity}
    if (stance := result.get("stance")) and stance.get("path") and not stance.get("builtIn"):
        options["stancePath"] = stance["path"]
    scenario = damage_engine.replay_scenario(
        result.get("evaluationScenario") or result.get("scenario")
    )
    scenario.update(confirmed.get("scenario") or {})
    if scenario:
        options["scenario"] = scenario
    return options


def _request_for_build(result, weapon, *, with_riven=False, confirmed=None):
    build = result["actual" if with_riven else "baseline"]
    plan = build["forma"]
    slots = _build_slots(build, with_riven=with_riven, stance=result.get("stance"))
    original = (list(weapon.get("polarities") or ()) + [None] * 10)[:10]
    polarities = original[:8]
    for slot, polarity in plan.get("slots", {}).items():
        polarities[int(slot)] = polarity
    route = build.get("incarnonChoices") or {}
    options = _build_replay_options(result, build, confirmed=confirmed)
    request = build_replay_request(
        result, weapon["path"], slots, polarities, route, with_riven=with_riven, options=options
    )
    benchmark = (confirmed or {}).get("benchmarkTarget") or (
        result.get("confirmedAnalysisOptions") or {}
    ).get("benchmarkTarget", {})
    if benchmark.get("damageModel") == "custom":
        request.update(damageModel="custom", defenseSnapshot=benchmark["defenseSnapshot"])
    return request, original


# 高位对应靠前的槽位。先最少极化，再尽量保留靠前槽位的原生极性。
_POLARITY_MASKS = tuple(sorted(range(256), key=lambda mask: (mask.bit_count(), mask)))


def _fit_riven_slots(
    original_order, polarities, costs, riven_slot, elemental_order, exilus_drain, limit, unspecified
):
    # 每个格子的两个容量分别对应保持原极性和极化。无效选项不能参与解。
    def slot_cost(origin, polarity):
        if origin is None:
            return 0, math.inf
        raw, mod = costs[origin]
        half = (raw + 1) // 2
        if unspecified and origin == riven_slot and polarity != "AP_ANY":
            return math.inf, half
        native = raw
        if mod not in _NO_POLARITY and polarity not in _NO_POLARITY:
            native = half if mod == polarity or "AP_ANY" in (mod, polarity) else (5 * raw + 3) // 4
        return native, half if mod not in _NO_POLARITY and half < native else math.inf

    drains = [[slot_cost(origin, p) for origin in original_order] for p in polarities]
    predecessors = {}
    earlier = 0
    for origin in elemental_order:
        predecessors[origin] = earlier
        earlier |= 1 << original_order.index(origin)

    @lru_cache(maxsize=None)
    def choices(remaining):
        # 与原排列顺序一致，同层的多个空位只尝试第一个。
        result = []
        seen_empty = False
        for index, origin in enumerate(original_order):
            bit = 1 << index
            if not remaining & bit or predecessors.get(origin, 0) & remaining:
                continue
            if origin is None:
                if seen_empty:
                    continue
                seen_empty = True
            result.append((index, remaining ^ bit))
        return result

    @lru_cache(maxsize=None)
    def minimum(remaining, mask, moves):
        """给定剩余卡、槽位极化和允许移槽数，求后缀最低容量。"""
        if not remaining:
            return 0
        slot = 8 - remaining.bit_count()
        bit = 1 << (7 - slot)
        changed = bool(mask & bit)
        suffix = mask & (bit - 1)
        best = math.inf
        for index, rest in choices(remaining):
            budget = moves - (original_order[index] != original_order[slot])
            used = drains[slot][index][changed]
            if budget >= 0 and used < best:
                total = used + minimum(rest, suffix, min(budget, 7 - slot))
                best = min(best, total)
        return best

    capacity = limit - exilus_drain
    # 按掩码一次判定全部保序排列的可行性。首个可装掩码同时给出全局最优
    # 极化数和槽序；其后所有掩码均无需再评估。
    mask = next((m for m in _POLARITY_MASKS if minimum(255, m, 8) <= capacity), None)
    if mask is None:
        raise ValueError("原生辅助槽下配装容量不足")
    moves = next(n for n in range(9) if minimum(255, mask, n) <= capacity)
    order, placement, changes = [], [], {}
    remaining = 255
    for slot, polarity in enumerate(polarities):
        bit = 1 << (7 - slot)
        changed = bool(mask & bit)
        mask &= bit - 1
        for index, rest in choices(remaining):
            origin = original_order[index]
            budget = moves - (origin != original_order[slot])
            used = drains[slot][index][changed]
            if budget < 0 or used + minimum(rest, mask, min(budget, 7 - slot)) > capacity:
                continue
            if changed:
                polarity = changes[str(slot)] = costs[origin][1]
            order.append(origin)
            placement.append(
                None if origin is None else {"origin": origin, "drain": used, "polarity": polarity}
            )
            remaining, moves, capacity = rest, budget, capacity - used
            break
    return tuple(order), changes, placement, limit - capacity


async def _riven_slot_plan(port, result, weapon, *, engine=None):
    # /api/build 给出求解顺序和极化摘要，摘要里的槽位对应移槽后的顺序。
    # 先在原顺序回放以取得每张卡的原始容量，再求保留元素顺序的可装布局。
    actual = result["actual"]
    riven = actual["riven"]
    mods = {mod["slot"]: mod for mod in actual["mods"]}
    cards = {**mods, riven["slot"]: riven}
    if len(cards) != len(mods) + 1 or not cards.keys() <= set(range(8)):
        raise ValueError("配装槽位无效")
    polarities = (list(weapon.get("polarities") or ()) + [None] * 8)[:8]
    options = _build_replay_options(result, actual)

    async def replay(order, slot_polarities):
        slots = [
            {**cards[origin], "slot": slot} if origin is not None else None
            for slot, origin in enumerate(order)
        ]
        request = build_replay_request(
            result,
            weapon["path"],
            slots,
            slot_polarities,
            actual["incarnonChoices"],
            with_riven=True,
            options=options,
        )
        reply = await damage_engine._finish_compute(
            damage_engine.portable_request(port, "/api/simulate", request, timeout=5)
        )
        if engine is not None:
            reply = await engine.verify(reply)
        else:
            _reported_identity(reply)
        window, validation = damage_engine.validate_fixed_replay(
            reply, request, require_build_label=engine is None
        )
        return window["windowDps"], validation, reply.get("exilus")

    original_order = [index if index in cards else None for index in range(8)]
    full, validation, exilus = await replay(original_order, polarities)
    riven_slot = riven["slot"]
    costs = {
        row["slot"]: (row["rawDrain"], row["modPolarity"])
        for row in validation["assignments"]
        if row["slot"] in mods
    }
    costs[riven_slot] = (riven["drain"], riven["polarity"])
    # 保留化合所依赖的单元素卡顺序，最终还要与原顺序的完整伤害对拍。
    elements = {"DT_FIRE", "DT_FREEZE", "DT_ELECTRICITY", "DT_POISON"}
    elemental = {
        index
        for index, mod in mods.items()
        if any(row["damageType"] in elements and row["value"] > 0 for row in mod["displayEffects"])
    }
    if any(row["code"] in {"4", "5", "6", "7"} and not row["negative"] for row in riven["stats"]):
        elemental.add(riven_slot)
    elemental_order = sorted(elemental)
    exilus_drain = (exilus or {}).get("drain", 0)
    limit = validation["capacityLimit"]
    order, changes, placement, drain = await asyncio.get_running_loop().run_in_executor(
        _SLOT_WORKER,
        _fit_riven_slots,
        original_order,
        polarities,
        costs,
        riven_slot,
        elemental_order,
        exilus_drain,
        limit,
        result.get("unspecifiedRivenPolarity"),
    )
    fitted = [changes.get(str(slot), value) for slot, value in enumerate(polarities)]
    fitted_dps, checked, _ = await replay(order, fitted)
    if (
        not checked["valid"]
        or checked["capacity"] != drain
        or not math.isclose(full, fitted_dps, rel_tol=1e-10)
    ):
        raise ValueError("移槽后的配装容量或伤害不符")
    return {
        "fits": True,
        "slots": changes,
        "placement": placement,
        "limit": limit,
        "drain": drain,
        "total": len(changes),
    }


@damage_engine.portable_operation
async def build_view(host, port, result, *, with_riven=False, options=None):
    """展示按目标选出的配装、单卡影响与灵化。"""
    _reported_identity(result, empty_is_missing=True)
    build = result["actual" if with_riven else "baseline"]
    plan = build["forma"]
    slots = _build_slots(build, with_riven=with_riven, stance=result.get("stance"))
    lines = []
    limited = result.get("searchWork", {}).get("limited", 0) > 0
    unspecified_polarity = with_riven and result.get("unspecifiedRivenPolarity", False)
    replay_options = {"unspecified_polarity": True} if unspecified_polarity else {}
    customized = bool(
        options
        or result.get("confirmedAnalysisOptions")
        or result.get("exilus")
        or "arcanes" in result
        or result.get("arcaneStates")
    )
    if with_riven:
        lines.append(_card_basis_line(result))

    service = host.damage_engine
    weapon = result["weapon"]
    target = result["evaluationTarget"]
    route = build.get("incarnonChoices") or {}
    replay = {}
    original_polarities = []
    try:
        await service.ensure_portable(port)
        weapons, _ = await damage_engine.portable_catalog(service, port)
        weapon = {**weapon, **weapons[weapon["path"]]}
        request, original_polarities = _request_for_build(
            result, weapon, with_riven=with_riven, confirmed=options
        )
        if with_riven and customized and not limited and result.get("baseline"):
            baseline, _ = _request_for_build(result, weapon, confirmed=options)
            # 无卡整套保留同一份辅助装备和工况，采用该套自己的普通槽位与进化。
            for key in ("arcanes", "exilus", "specialSlotPolarities", "scenario", "stancePath"):
                if key in request:
                    baseline[key] = request[key]
                else:
                    baseline.pop(key, None)
            replay = await _mod_gains(
                service, port, request, baseline_request=baseline, **replay_options
            )
        else:
            replay = await _mod_gains(
                service,
                port,
                request,
                **({"persistent": True} if not with_riven else replay_options),
            )
    except (damage_engine.EngineError, QueueUnavailable, KeyError, TypeError, ValueError):
        # 局部回放不可用时，已确认的配装、推荐极性及进化仍然可以展示。
        pass

    if with_riven:
        gain_line = ui("riven.build.overall_riven_comparison_pending")
        if not limited and not customized:
            gain = result["actualGain"]
            gain_line = ui(
                "riven.build.estimated_output_vs_a_no_riven_build",
                gain=f"{gain:+.1f}",
                overguard=_overguard_name(),
            )
        elif not limited and (baseline := replay.get("baseline")) is not None and baseline > 0:
            gain = (replay["full"] / baseline - 1) * 100
            gain_line = ui(
                "riven.build.no_riven_build_under_the_same_conditions",
                baseline=f"{baseline:,.0f}",
                gain=f"{gain:+.1f}",
            )
        lines.insert(0, gain_line)

    context = _build_replay_options(result, build, confirmed=options)
    shown_scenario = {
        key: val for key, val in context.get("scenario", {}).items() if key != "comboTier" or val
    }
    lines[:0] = [
        scenario_line({**result, "weapon": weapon}, show_defense=False),
        "· " + _defense_line(target),
        *_combat_condition_lines({"scenario": shown_scenario}),
    ]
    analysis_equipment = None
    if not replay:
        arcane_details = {row["path"]: row for row in _selected_arcanes(result)}
        analysis_equipment = {
            "exilus": build.get("exilus") or result.get("exilus"),
            "arcanes": [
                {**arcane_details.get(row["path"], {}), **row} for row in context.get("arcanes", ())
            ],
            "stance": result.get("stance") or build.get("stance"),
        }
    lines.extend(
        _fixed_build_lines(
            target,
            slots,
            plan,
            replay,
            original_polarities,
            with_riven=with_riven,
            limited=limited,
            analysis_equipment=analysis_equipment,
            melee=bool(result.get("stance")) or _is_melee_weapon(weapon),
            unspecified_polarity=unspecified_polarity,
        )
    )
    return lines + evolution_lines(weapon, route, reference=not with_riven)


def _serration_name():
    return game_label("/Lotus/Language/Items/RifleModDamageAmount", "膛线", "Serration")


def _steel_path_name():
    return game_label("/Lotus/Language/Labels/HardModeShort", "钢铁之路", "Steel Path")


def _incarnon_form_name():
    return game_label(
        "/Lotus/Language/Mods/ZarimanRifleAltFireUnlockEvo", "灵化形态", "Incarnon Form"
    )


def _overguard_name():
    return game_label("/Lotus/Language/Labels/HUD_COLOR_PROTECTED_HEALTH", "超宏防护", "Overguard")


def _equipment_name(row, *, fallback_zh=False):
    en = row.get("nameEn")
    zh = row.get("nameZh")
    if uses_tc_pack():
        if path := row.get("path"):
            return term(path, "name", official_en=en or "").display()
        match = tc_mod_name(en or zh)
        return match if match and match != (en or zh) else ui("term.missing")
    if is_en():
        return (en or zh) if fallback_zh else en
    return zh or en


def _ammo_labels(zh, en):
    if uses_tc_pack():
        return ui("common.list_separator").join(
            _stat_name(sid)
            for sid in ("magazine_capacity", "reload_speed", "ammo_efficiency", "ammo_max")
        )
    return en if is_en() else zh


def _weapon_stat_text(zh, en, stat):
    return _stat_name(stat) if uses_tc_pack() else en if is_en() else zh


def damage_type_label(kind):
    api_kind = {
        "electricity": "ELECTRICITY",
        "toxin": "POISON",
        "blast": "EXPLOSION",
        "heat": "FIRE",
        "cold": "FREEZE",
        "void": "RADIANT",
        "tau": "SENTIENT",
    }.get(kind, kind.upper())
    return language_term(f"/Lotus/Language/Game/DT_{api_kind}_NoIcon").text


def _tc_weapon_panel(stats, *, melee):
    if not stats:
        return []
    values = [stats.get(key) for key in damage_engine.PANEL_FIELDS]
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
        return []
    damage, crit, multiplier, status, rate, multishot = values
    radial = stats.get("damageComponent") == "radial"
    damage_label = _stat_name("damage")
    if radial:
        damage_label = ui("riven.build.panel_radial", damage=damage_label)
    lines = [
        ui("riven.build.weapon_stats"),
        ui(
            "riven.build.panel_damage",
            damage_label=damage_label,
            damage=f"{damage:,.1f}",
            crit_label=_stat_name("crit_chance"),
            crit=f"{crit:.1%}",
            multiplier_label=language_term("/Lotus/Language/Labels/WEAPON_CRIT_MULTIPLIER").text,
            multiplier=f"{multiplier:.2f}",
        ),
        ui(
            "riven.build.panel_rate",
            status_label=_stat_name("status_chance"),
            status=f"{status:.1%}",
            rate_label=_stat_name("attack_speed" if melee else "fire_rate"),
            rate=f"{rate:.2f}",
        ),
    ]
    if not melee:
        lines[-1] += ui(
            "riven.build.panel_multishot", label=_stat_name("multishot"), amount=f"{multishot:.2f}"
        )

    breakdown = stats.get("damageTypes")
    if not isinstance(breakdown, dict) or damage <= 0:
        return lines
    # 面板总伤害已包含多重系数，分项沿用独立引擎的显示口径。
    factor = 1.0 if radial else max(multishot, 1.0)
    amounts = {}
    for code, value in breakdown.items():
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            return lines
        if value:
            kind = code.removeprefix("DT_").lower()
            kind = damage_engine._PANEL_TYPE_ALIASES.get(kind, kind)
            kind = kind if kind in dc.TYPE_ZH else "other"
            amounts[kind] = amounts.get(kind, 0) + value * factor
    if not math.isclose(sum(amounts.values()), damage, rel_tol=1e-6):
        return lines
    physical = damage_engine._PANEL_PHYSICAL_TYPES
    elemental = damage_engine._PANEL_ELEMENTAL_TYPES
    special = set(amounts) - physical - elemental
    for group, key in (
        (physical, "riven.build.panel_physical"),
        (elemental, "riven.build.panel_elemental"),
        (special, "riven.build.panel_special"),
    ):
        parts = {
            kind: amounts[kind]
            for kind in (*dc.TYPE_ZH, "other")
            if kind in group and kind in amounts
        }
        if not parts and group is special:
            continue
        share = sum(parts.values()) / damage
        line = f"· {ui(key)} {share:.1%}"
        if parts:
            names = (
                (
                    ui("riven.build.other_damage") if kind == "other" else damage_type_label(kind),
                    amount,
                )
                for kind, amount in parts.items()
            )
            line += " · " + " / ".join(
                f"{name} {amount:,.1f} ({amount / damage:.1%})" for name, amount in names
            )
        lines.append(line)
    return lines


def _fixed_build_lines(
    target,
    slots,
    plan,
    replay,
    original_polarities,
    *,
    with_riven=False,
    limited=False,
    analysis_equipment=None,
    melee=False,
    unspecified_polarity=False,
):
    lines = []
    full = replay.get("full")
    without = replay.get("without", {})
    if full is not None:
        secs = target["windowSeconds"]
        defense = (
            ui("riven.build.overguard_suffix", overguard=_overguard_name())
            if replay["has_overguard"]
            else ""
        )
        lines.append(
            ui(
                "riven.build.average_dps_over_s",
                source=ui("riven.build.standalone_engine"),
                secs=f"{secs:g}",
                full=f"{full:,.0f}",
                defense=defense,
            )
        )
    else:
        lines.append(ui("riven.build.standalone_engine_dps_unavailable"))
    stats = replay.get("stats")
    panel = (
        _tc_weapon_panel(stats, melee=melee)
        if uses_tc_pack()
        else damage_engine.weapon_panel_lines(stats, show_empty_groups=True, melee=melee)
    )
    lines.extend(panel or [ui("riven.build.weapon_stats"), ui("riven.build.panel_unavailable")])
    if replay.get("panel_includes_stacks"):
        lines[1] += ui("riven.build.includes_assumed_arcane_stacks_zero_stack_panel")
    validation = replay.get("capacity", {})
    if with_riven:
        changes = plan["slots"]
        used = plan["drain"]
        limit = plan["limit"]
        drains = {
            index: slot["drain"] for index, slot in enumerate(plan["placement"]) if slot is not None
        }
    else:
        used = validation.get("capacity")
        limit = validation.get("capacityLimit", 60)
        drains = {slot["slot"]: slot["drain"] for slot in validation.get("assignments", ())}
        changes = {
            str(index): changed
            for index, (original, changed) in enumerate(
                zip(original_polarities, replay.get("polarities", ()))
            )
            if changed != original
        }
    heading = (
        ui("riven.build.provisional_build_calculation_incomplete")
        if limited
        else ui("riven.build.recommended_build")
        if with_riven
        else ui("riven.build.no_riven_reference_build")
    )
    capacity = ui("riven.build.capacity", used=used, limit=limit) if used is not None else ""
    forms = plan["total"] if with_riven else len(changes)
    equipment = replay.get("equipment") or {}
    exilus = equipment.get("exilus")
    if exilus and exilus.get("slotPolarity") not in _NO_POLARITY:
        index = 9 if melee else 8
        innate = original_polarities[index] if len(original_polarities) > index else None
        forms += int(exilus["slotPolarity"] != innate)
    forma = ui("riven.build.forma", forms=forms) if with_riven or replay else ""
    lines.append("◆ " + " · ".join(part for part in (heading, capacity, forma) if part))
    lines.append(ui("riven.build.slot_mod_rank_drain_polarity_dps_without"))
    for index, mod in enumerate(slots):
        number = f"{index + 1:02d}"
        if mod is None:
            lines.append(f"· {number}　{ui('riven.build.empty')}　—　—　—　—　—")
            continue
        riven = "path" not in mod
        if riven:
            name = ui("riven.build.your_riven")
        elif index == replay.get("serration_slot"):
            name = _serration_name()
        else:
            name = _equipment_name(mod)
        used_slot = str(drains.get(index, "—"))
        polarity = changes.get(str(index))
        if with_riven and "polarity" in plan["placement"][index]:
            polarity = plan["placement"][index]["polarity"]
        elif polarity is None and index < len(original_polarities):
            polarity = original_polarities[index]
        polarity = (
            ui("riven.build.riven_polarity")
            if riven and unspecified_polarity
            else _polarity_label(polarity) or "—"
        )
        dps, change = dps_removal_columns(full, without.get(index))
        lines.append(f"· {number}　{name}　{mod['rank']}　{used_slot}　{polarity}　{dps}　{change}")
    lines.extend(_equipment_lines(equipment or analysis_equipment or {}, verified=bool(replay)))
    if stacked_panel := replay.get("stacked_panel"):
        buffs = []
        for arc in replay["panel_stack_assumptions"]:
            name = _equipment_name(arc)
            stacks = arc["stacks"]
            buffs.append(ui("riven.build.at_stacks", name=name, stacks=f"{stacks:g}"))
        joined = ui("common.list_separator").join(buffs)
        values = []
        if (chance := stacked_panel.get("statusChance")) is not None:
            values.append(
                ui(
                    "riven.build.stacks_status_chance",
                    chance=f"{chance:.1%}",
                    status_chance=_weapon_stat_text("触发几率", "status chance", "status_chance"),
                )
            )
        if (multishot := stacked_panel.get("multishot")) is not None:
            values.append(
                ui(
                    "riven.build.stacks_multishot",
                    multishot=f"{multishot:.2f}",
                    multishot_name=_weapon_stat_text("多重射击", "multishot", "multishot"),
                )
            )
        effects = ui("common.list_separator").join(values)
        detail = (
            ui("riven.build.gives", effects=effects)
            if effects
            else ui("riven.build.is_the_assumed_arcane_state")
        )
        lines.append(
            ui("riven.build.weapon_stats_show_values_before_stacking", joined=joined, detail=detail)
        )
    if saving := replay.get("capacity_saved"):
        lines.append(
            ui(
                "riven.build.in_the_same_slot_gives_equal_simulated",
                saving=saving,
                serration=_serration_name(),
            )
        )
    if without:
        lines.append(ui("riven.build.each_row_compares_dps_with_that_slot"))
    if len(without) < sum(mod is not None for mod in slots):
        lines.append(ui("riven.build.means_the_impact_is_unavailable"))
    return lines


def _equipment_lines(equipment, *, verified):
    empty = ui("riven.build.empty_detail") if verified else ui("riven.build.unconfirmed")
    exilus = equipment.get("exilus")
    utility = empty
    if exilus:
        name = _equipment_name(exilus)
        set_bonus = ""
        if exilus["rank"] == 0 and (exilus.get("modSet") or exilus.get("setNameZh")):
            set_bonus = ui("riven.build.full_set_bonus_at_rank_0_saves")
        utility = ui(
            "riven.build.rank_drain",
            name=name,
            rank=exilus["rank"],
            drain=exilus["drain"],
            set_bonus=set_bonus,
        )
        if polarity := _polarity_label(exilus.get("slotPolarity")):
            utility += f" · {polarity}"
    arcs = []
    for arc in equipment.get("arcanes") or ():
        name = (
            _equipment_name(arc)
            if uses_tc_pack()
            else (arc.get("nameZh") if not is_en() else None)
            or arc.get("nameEn")
            or arc["path"].rsplit("/", 1)[-1]
        )
        arcs.append(ui("riven.build.rank", name=name, rank=arc["rank"]))
    lines = [
        ui("riven.build.additional_equipment"),
        ui("riven.build.exilus", utility=utility),
        ui("riven.build.arcane", arcanes=" / ".join(arcs) or empty),
    ]
    if stance := equipment.get("stance"):
        name = _equipment_name(stance, fallback_zh=True)
        name = name or stance.get("path") or empty
        if gain := stance.get("capacityGain"):
            name += ui("riven.build.capacity_detail", gain=gain)
        if polarity := _polarity_label(stance.get("slotPolarity")):
            name += f" · {polarity}"
        lines.append(ui("riven.build.stance", name=name))
    return lines


def _recommendation_label(label):
    sid = _STAT_LOOKUP.get(label.casefold())
    return riven_rating.stat_label(sid, full=True) if sid else label


def trait_lines(result):
    groups = {"rollable": [], "fusion": []}
    for tier in result["recommendedPositiveTiers"]:
        for row in tier["stats"]:
            label = _recommendation_label(row["label"])
            gain = row["gain"]
            group = (
                "fusion"
                if row["code"] in FUSION_CODES.values()
                or row["code"] in MELEE_FUSION_CODES.values()
                else "rollable"
            )
            color = "v" if group == "fusion" else "y"
            groups[group].append(f"⟦w⟧{label}⟦/w⟧ ⟦{color}⟧{gain:+.1f}%⟦/{color}⟧")

    lines = [ui("riven.build.reroll_priorities")]
    for group, title in (
        ("rollable", ui("riven.build.rollable_bonuses")),
        ("fusion", ui("riven.build.fusion_options")),
    ):
        picks = groups[group]
        for start in range(0, len(picks), 3):
            label = f"⟦w⟧{title}⟦/w⟧" if not start else ""
            lines.append(f"· {label}　" + " / ".join(picks[start : start + 3]))

    negatives = [
        label
        for label in result["recommendedNegative"]
        if _STAT_LOOKUP.get(label.casefold()) not in riven_rating._CONTEXTUAL_MALUSES
    ]
    if negatives:
        names = " / ".join(map(_recommendation_label, negatives))
        lines.append(ui("riven.build.low_impact_maluses_detail", names=names))
    thresholds = result["fatalNegativeAbove"]
    warnings = [label for label in result["fatalNegative"] if label not in thresholds]
    if warnings:
        names = " / ".join(map(_recommendation_label, warnings))
        lines.append(ui("riven.build.high_risk_maluses", names=names))
    for label, threshold in thresholds.items():
        name = _recommendation_label(label)
        lines.append(
            ui(
                "riven.build.high_risk_malus_reduced_by_more_than",
                name=name,
                threshold=f"{threshold:g}",
            )
        )
    if len(lines) == 1:
        lines.clear()
    if any(groups.values()):
        lines.append(ui("riven.build.suggested_gains_use_builds_reoptimized_for_each"))
    scenario = result.get("evaluationScenario") or {}
    if scenario.get("incarnonCycle") and result.get("weapon", {}).get("category") != "Melee":
        lines.append(
            ui(
                "riven.build.v_charge_only_v_detail",
                stats=_ammo_labels(
                    "弹匣容量、装填速度、弹药效率、弹药最大值",
                    "Magazine Capacity, Reload Speed, Ammo Efficiency, Ammo Maximum",
                ),
            )
        )
    return lines
