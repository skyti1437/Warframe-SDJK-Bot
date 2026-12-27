"""紫卡武器识别、词条显示与实卡输入。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from . import damage_calc, damage_engine, formatters, matching, paths, riven_analysis, riven_modes
from .game_terms import game_label, language_term, tc_name_matches, tc_query_english, term
from .i18n import is_en, uses_tc_pack
from .ui_messages import ui

_DATA = Path(__file__).resolve().parent / "data"
_TRAIT_MODELED = 1
_TRAIT_UNCONFIRMED = 2
_TRAIT_SPLICED = 4
_TRAIT_INELIGIBLE = 16
_TRAIT_NEUTRAL = 64
_TRAIT_WEAKPOINT = 128
_TRAIT_REOPTIMIZED = 256
_ELEMENT_BUILD_LABELS = {
    "corrosive": ("腐蚀套", "Corrosive"),
    "viral": ("病毒套", "Viral"),
    "heat": ("火焰套", "Heat"),
    "blast": ("爆炸套", "Blast"),
    "gas": ("毒气套", "Gas"),
    "magnetic": ("磁力套", "Magnetic"),
    "radiation": ("辐射套", "Radiation"),
    "electricity": ("纯电套", "Electricity"),
    "cold": ("纯冰套", "Cold"),
    "toxin": ("纯毒套", "Toxin"),
}
_RESERVE_AMMO_STATS = {"ammo_max", "ammo_maximum"}
_INCARNON_AMMO_STATS = {
    "magazine_capacity",
    "reload_speed",
    "ammo_efficiency",
} | _RESERVE_AMMO_STATS
_CONTEXTUAL_MALUSES = {"recoil", "weapon_recoil", "projectile_speed"} | _RESERVE_AMMO_STATS

MODES = {
    alias: mode
    for mode, aliases in {
        "base": (
            "主射",
            "主要",
            "主要射击",
            "主形态",
            "普通形态",
            "常态",
            "原型",
            "基础",
            "基础形态",
            "平砍",
            "平a",
            "轻击",
            "base",
            "primary",
            "pri",
            "neutral",
        ),
        "incarnon": ("灵化形态", "灵化模式", "纯灵化", "incarnon", "inc"),
        "alternate": (
            "副射",
            "次要",
            "次要射击",
            "副开火",
            "副形态",
            "alternate",
            "alt",
            "secondary",
            "sec",
        ),
        "heavy": ("重击", "重攻击", "重砍", "heavy"),
        "slam": ("震地", "重击震地", "下砸", "slam", "heavyslam"),
        "cycle": ("灵化", "灵化循环", "循环", "cycle"),
    }.items()
    for alias in aliases
}
_MODE_MESSAGES = {
    "base": "riven.mode.base",
    "melee_base": "riven.mode.melee_base",
    "alternate": "riven.mode.alternate",
    "heavy": "riven.mode.heavy",
    "slam": "riven.mode.slam",
    "cycle": "riven.mode.cycle",
    "incarnon": "riven.mode.incarnon",
}
MODE_LABELS = tuple(key for key in _MODE_MESSAGES if key != "melee_base")
_MODE_TERMS = {
    "base": "/Lotus/Language/Labels/WEAPON_PRIMARY_FIRE",
    "melee_base": "/Lotus/Language/Menu/Input_FIGHTER_SWING",
    "alternate": "/Lotus/Language/Labels/WEAPON_ALT_FIRE",
    "heavy": "/Lotus/Language/Labels/AVATAR_HEAVY_ATTACK",
    "slam": "/Lotus/Language/Labels/AVATAR_HEAVY_SLAM_ATTACK",
    "incarnon": "/Lotus/Language/Mods/ZarimanRifleAltFireUnlockEvo",
}


def tc_mode(token):
    for mode, key in _MODE_TERMS.items():
        word = language_term(key, "tc")
        if word.resolved_locale == "tc" and token.casefold() == word.text.casefold():
            return "base" if mode == "melee_base" else mode
    incarnon = language_term("/Lotus/Language/Zariman/EvolutionTitle", "tc")
    if incarnon.resolved_locale == "tc" and token in {
        incarnon.text,
        ui("riven.mode.incarnon_cycle", "tc", incarnon=incarnon.text),
    }:
        return "cycle"
    return None


def incarnon_name(zh="灵化"):
    return game_label("/Lotus/Language/Zariman/EvolutionTitle", zh, "Incarnon")


def mode_label(mode, *, melee=False):
    if mode == "base" and melee:
        mode = "melee_base"
    if uses_tc_pack():
        if key := _MODE_TERMS.get(mode):
            return language_term(key).text
        if mode == "cycle":
            return ui("riven.mode.incarnon_cycle", incarnon=incarnon_name())
    return ui(_MODE_MESSAGES[mode])


POLARITIES = {
    "madurai": "madurai",
    "v": "madurai",
    "vazarin": "vazarin",
    "d": "vazarin",
    "naramon": "naramon",
    "-": "naramon",
}
_STAT = {
    "crit_chance": "critical_chance",
    "crit_damage": "critical_damage",
    "recoil": "weapon_recoil",
    "ammo_max": "ammo_maximum",
    "slide_crit": "critical_chance_for_slide_attack",
    "weakpoint_damage": "weak_point_damage",
    "weakpoint_crit_chance": "weak_point_critical_chance",
    "reload_holstered": "reload_while_holstered",
    "melee_heavy_attack_damage": "melee_damage_on_heavy_attack",
    "melee_heavy_attack_charge": "heavy_attack_wind_up_speed",
    "melee_parry_angle": "parry_angle",
    "melee_slam_damage": "slam_attack_damage",
    "combo_gain_chance": "chance_to_gain_combo_count",
    "extra_combo_count": "additional_combo_count_chance",
    "electric_damage": "electricity",
    **{
        f"{kind}_damage": kind
        for kind in (
            "blast",
            "cold",
            "corrosive",
            "gas",
            "heat",
            "impact",
            "magnetic",
            "puncture",
            "radiation",
            "slash",
            "toxin",
            "viral",
        )
    },
}
_ENGINE_STAT = {engine: plugin for plugin, engine in _STAT.items()}


def melee_route(scenario):
    return ((scenario or {}).get("combatState") or {}).get("meleeRoute")


def incarnon_cycle_label(weapon, scenario, headshot_chance):
    # 实时目录没有充能类型字段。当前灵化资料中，托里德是唯一的直接命中充能武器。
    if (
        headshot_chance < 1.0
        and (scenario.get("combatState") or {}).get("gaugeChargingHeadshots") is True
        and weapon.get("chargeOn") not in {"direct_hits", "kills"}
        and weapon.get("path") != "/Lotus/Weapons/ClanTech/Bio/BioWeapon"
    ):
        return ui("riven.traits.incarnon_cycle_weakpoint_charge")
    return mode_label("cycle")


def melee_scenario_mode_label(scenario):
    route = melee_route(scenario)
    if route == "glaive":
        return game_label("/Lotus/Language/Labels/AVATAR_THROW_ATTACK", "重击投掷", "Glaive throw")
    if route in {"slam", "slamBullet", "slamContinuous"}:
        return mode_label("slam")
    if scenario.get("heavyAttack"):
        return mode_label("heavy")
    if route == "combo":
        return mode_label("base", melee=True)
    return None


@lru_cache(maxsize=1)
def display_names() -> dict:
    try:
        data = json.loads((_DATA / "portable_display_names.json").read_bytes())
        if data["source"]["fingerprint"] == damage_engine.PORTABLE_FINGERPRINT:
            return data
    except (OSError, TypeError, ValueError, KeyError):
        pass
    return {}


def _weapon_index() -> dict:
    return paths.load_table("riven_weapon_index.json", root=_DATA, required=True)


def physical_evidence(family: str, *, positive: bool) -> dict[str, bool]:
    try:
        table = _weapon_index()
    except (OSError, ValueError):
        return {}
    families = paths.table_section(table, "range_evidence")
    evidence = paths.table_section(
        paths.table_section(families, family.lower()), "positive" if positive else "negative"
    )
    # 贤者 Prime（GrnOrokinPistol）实测可洗出正负冲击词条；仅在内存视图补录该词条。
    if family.lower() == "grnorokinpistol":
        return {**evidence, "impact_damage": True}
    return evidence


@lru_cache(maxsize=1)
def _weapon_names() -> dict:
    index = {}
    for wid, row in _weapon_index()["weapons"].items():
        weapon = {key: row[key] for key in ("name", "zh", "category")} | {"engine_id": wid}
        weapon["label"] = row.get("label", (row["zh"], row["name"]))
        for alias in dict.fromkeys((wid, row["name"], row["zh"], *row.get("aliases", ()))):
            if key := matching.normalize(alias):
                choices = index.setdefault(key, {})
                choices[wid] = weapon
    return {key: tuple(choices.values()) for key, choices in index.items()}


def match_weapon(query: str) -> tuple[dict, ...]:
    if ids := riven_modes.names_for_query(query):
        if len(ids) != 1:
            return ()
        query = ids[0]
    query = tc_query_english(query)
    names = _weapon_names()
    for key in dict.fromkeys((matching.normalize(query), *matching.expand_variants(query))):
        if key in names:
            return names[key]
    weapon = damage_calc.find_weapon_exact(query)
    return names.get(matching.normalize(weapon["name"]), ()) if weapon else ()


def match_portable_weapon(query, catalog):
    if ids := riven_modes.names_for_query(query):
        if len(ids) != 1:
            return ()
        query = ids[0]
    query = tc_query_english(query)
    key = matching.normalize(query)
    if not key:
        return ()
    matches = [
        row
        for row in catalog.values()
        if key
        in {matching.normalize(row.get(field) or "") for field in ("path", "nameEn", "nameZh")}
        and row.get("nameEn")
    ]
    return tuple(
        {
            "engine_id": row["path"],
            "name": row["nameEn"],
            "zh": row.get("nameZh"),
            "category": {"melee": "Melee", "zaw": "Melee"}.get(row.get("weaponType"), ""),
        }
        for row in matches
    )


def card_weapon_name(title: str) -> str:
    """按精确武器名核对 OCR 标题，允许末尾带卡片拉丁词缀。"""
    title = title.strip(" ·?？")
    if match_weapon(title):
        return title
    prefix, _, suffix = title.rpartition(" ")
    clean = "".join(suffix.split("-"))
    return prefix if clean.isascii() and clean.isalpha() and match_weapon(prefix) else ""


def related_weapons(choices: tuple[dict, ...]) -> tuple[dict, ...]:
    index = matching.family_index_snapshot()
    ids = {choice["engine_id"] for choice in choices}
    families = {matching.family_key(choice["name"], index) for choice in choices} - {""}
    ids.update(
        wid
        for wid, row in _weapon_index()["weapons"].items()
        if matching.family_key(row["name"], index) in families
    )
    names = _weapon_names()
    return tuple(
        row
        for wid in sorted(ids)
        for row in names[matching.normalize(wid)]
        if row["engine_id"] == wid
    )


@lru_cache(maxsize=1)
def _historical_dispositions():
    try:
        return json.loads((_DATA / "dispositions_rivenmirror.json").read_bytes())["entries"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def rank_context(weapon):
    name = weapon["name"]
    entries = _historical_dispositions()
    index = matching.family_index_snapshot()
    family = matching.family_key(name, index)
    history = tuple(
        row["disposition"]
        for variant, row in entries.items()
        if matching.family_key(variant, index) == family and row.get("disposition")
    )
    identity = entries.get(name, {})
    stats = damage_calc.find_weapon_exact(name) or {}
    riven_type = identity.get("riven_type") or ""
    cls = riven_analysis.weapon_class(
        riven_type or stats.get("type", ""), identity.get("group") or weapon["category"]
    )
    return {
        "cls": riven_analysis.kitgun_mode_class(name, cls, riven_type),
        "historical_dispositions": history,
        "stat_multipliers": riven_analysis.weapon_stat_multipliers(name),
    }


def weapon_label(weapon: dict) -> str:
    name = weapon.get("name") or weapon.get("en") or weapon.get("nameEn") or ""
    if uses_tc_pack():
        if title := riven_modes.mode_label_tc(name, weapon.get("label")):
            return title
        ref = weapon.get("game_ref") or weapon.get("path") or weapon.get("uniqueName")
        engine_id = weapon.get("engine_id", "")
        if not ref and engine_id.casefold().startswith("/lotus/"):
            ref = engine_id
        if not ref:
            ref = (damage_calc.find_weapon_exact(name) or {}).get("uniqueName")
        if ref:
            result = term(ref, "name")
            if result.resolved_locale == result.requested_locale:
                return result.text
        matches = tc_name_matches(name)
        names = {
            tc
            for path, tc, en in matches
            if en.casefold() == name.casefold() and path.startswith("/lotus/weapons/")
        }
        if len(names) == 1:
            return next(iter(names))
        names = matching.riven_tc_names()
        return names.get(name) or names.get(name.partition(" (")[0]) or ui("term.missing")
    if "label" in weapon:
        return weapon["label"][is_en()]
    return name if is_en() else weapon.get("zh") or name


def stat_label(sid: str, melee: bool = False, *, full: bool = False) -> str:
    plugin = _ENGINE_STAT.get(sid, sid)
    cls = "melee" if melee else "rifle"
    if sid == "damage":
        plugin = "melee_damage"
    elif sid.startswith("damage_to_"):
        plugin = sid.replace("damage_to_", "damage_vs_", 1)
    if uses_tc_pack():
        return formatters._stat_name(plugin, cls)
    if full and not is_en() and plugin not in {"melee_damage", "fire_rate", "attack_speed"}:
        names = {
            "crit_damage": "暴击伤害",
            # 45.0.4 官方术语（解析器仍保留旧别名）
            "status_duration": "触发时间",
            "status_damage": "异常状态伤害",
            "projectile_speed": "投射物速度",
            "reload_holstered": "收枪装填",
            "slide_crit": "滑行攻击暴击几率",
        }
        full_name = names.get(plugin) or formatters._splice_full(plugin)
        if full_name:
            return full_name
    return formatters._stat_name(plugin, cls)


def _trait_amount(stat: str, value: float, unit: str) -> str:
    if unit == "x":
        return f"×{value:.2f}"
    if unit == "percent":
        unit = "%"
    elif unit in ("", "flat"):
        unit = {
            "range": " m",
            "punch_through": " m",
            "combo_duration": " s",
            "parry_angle": "°",
        }.get(stat, "")
    if unit in {"m", "s"}:
        unit = " " + unit
    if unit in {" m", " s"}:
        unit = ui("riven.traits.metres" if unit == " m" else "riven.traits.seconds")
    return f"{value:+.1f}{unit}"


class _TraitResult(NamedTuple):
    stat: str
    shown: float
    unit: str
    flags: int
    kpm: float | None
    pct: float | None
    low: float | None
    high: float | None
    elem_build: str | None = None


def _element_label(kind, built_in):
    if uses_tc_pack():
        from .portable_riven import damage_type_label

        return ui("riven.traits.element_build", element=damage_type_label(kind))
    return built_in[is_en()]


def _contextual_trait(stat, change, *, positive, scene):
    cycle = scene.get("incarnon_cycle")
    if not cycle and scene.get("incarnon_form") and stat in _INCARNON_AMMO_STATS:
        return ui("riven.traits.incarnon_n_a"), "n"
    if change is not None and abs(change) >= 0.05:
        return None
    if stat in {"recoil", "weapon_recoil"}:
        return ui("riven.traits.handling"), "v"
    if stat == "projectile_speed":
        return ui("riven.traits.ballistics"), "v"
    if stat in _RESERVE_AMMO_STATS:
        if not positive and scene.get("low_ammo"):
            return ui("riven.traits.low_ammo"), "m"
        return (ui("riven.traits.charge_only") if cycle else ui("riven.traits.reserve")), "v"
    return None


def trait_matrix(weapon: dict, complete: dict, *, roll=None, variant="default") -> list[str]:
    """同一条词条只列一次，按模式显示固定配装的变化。"""
    from .portable_riven import _is_melee_weapon, _melee_incarnon_tier1_notes

    melee = _is_melee_weapon(weapon)
    labels = {}
    rows: dict[tuple[bool, str], dict[str, tuple[_TraitResult, bool]]] = {}
    for mode, (label, scene) in complete.items():
        labels[mode] = mode_label("cycle") if scene.get("incarnon_cycle") else label
        for positive, direction in ((True, "positive"), (False, "negative")):
            for values in scene[direction]:
                trait = _TraitResult(*values)
                if trait.flags & _TRAIT_INELIGIBLE:
                    continue
                uncertain = bool(trait.flags & _TRAIT_UNCONFIRMED)
                rows.setdefault((positive, trait.stat), {})[mode] = (trait, uncertain)
    if not rows:
        return []

    has_weakpoint = any(
        trait.flags & _TRAIT_WEAKPOINT
        for measurements in rows.values()
        for trait, _ in measurements.values()
    )
    multiple = len(labels) > 1
    sections: list[list[str]] = [[], [], [], []]
    for (positive, stat), measurements in rows.items():
        name = stat_label(stat, melee, full=True)
        element = stat.removesuffix("_damage")
        elemental = element in _ELEMENT_BUILD_LABELS or element == "electric"
        fusion = any(trait.flags & _TRAIT_SPLICED for trait, _ in measurements.values())
        uncertain = all(flag for _, flag in measurements.values())
        group = 3 if uncertain else 2 if fusion else 0 if positive else 1
        amounts = {
            mode: _trait_amount(stat, trait.shown, trait.unit)
            for mode, (trait, _) in measurements.items()
        }
        same_amount = len(set(amounts.values())) == 1
        value = next(iter(amounts.values())) if same_amount else ui("riven.traits.see_modes")
        if uncertain:
            name = ("+ " if positive else "− ") + name
        columns = [f"⟦w⟧{name}⟦/w⟧", f"⟦n⟧{value}⟦/n⟧"]
        for mode in labels:
            if mode not in measurements:
                columns.append("⟦n⟧—⟦/n⟧")
                continue
            trait, flag = measurements[mode]
            scene = complete[mode][1]
            change = trait.pct
            high = change if trait.high is None else trait.high
            note, note_color = "", "n"
            effect = "⟦n⟧—⟦/n⟧"
            if flag:
                note = ui("riven.traits.unconfirmed")
            elif not roll and stat.startswith("damage_to_"):
                note = ui("riven.traits.faction")
            elif contextual := _contextual_trait(stat, change, positive=positive, scene=scene):
                note, note_color = contextual
            elif change is None or stat == "reload_while_holstered":
                note = ui("riven.traits.unmodeled")
            else:
                low = change if trait.low is None else trait.low
                element_note = (
                    _ELEMENT_BUILD_LABELS.get(trait.elem_build)
                    if positive and elemental and change >= -0.05
                    else None
                )
                if element_note:
                    effect = f"⟦y⟧{change:+.1f}%⟦/y⟧" if change >= 0.05 else "⟦n⟧0.0%⟦/n⟧"
                elif not (positive and elemental and change < -0.05):
                    color = "n" if abs(change) < 0.05 else "y" if change > 0 else "m"
                    effect = (
                        f"⟦{color}⟧{abs(change):.1f}%⟦/{color}⟧"
                        if color == "n"
                        else f"⟦{color}⟧{change:+.1f}%⟦/{color}⟧"
                    )
                if element_note:
                    note, note_color = _element_label(trait.elem_build, element_note), "v"
                elif stat.startswith("damage_to_"):
                    note = ui("riven.traits.faction")
                elif trait.flags & _TRAIT_WEAKPOINT:
                    note, note_color = ui("riven.traits.weakpoint"), "v"
                elif trait.flags & _TRAIT_REOPTIMIZED or elemental or fusion:
                    note, note_color = ui("riven.traits.build_specific"), "v"
                elif not positive and high <= -25:
                    note, note_color = ui("riven.traits.high_risk"), "m"
                elif not positive and (trait.flags & _TRAIT_NEUTRAL or low > -3 and high < 3):
                    note = ui("riven.traits.low_impact")
                elif not positive:
                    note = ui("riven.traits.trade_off")
            if (
                scene.get("incarnon_cycle")
                and stat in _INCARNON_AMMO_STATS
                and stat not in _RESERVE_AMMO_STATS
                and not flag
            ):
                note, note_color = (
                    (ui("riven.traits.high_risk"), "m")
                    if not positive and high is not None and high <= -25
                    else (ui("riven.traits.charge_only"), "v")
                )
            if not same_amount:
                effect += f" ⟦n⟧({amounts[mode]})⟦/n⟧"
            annotation = f"⟦{note_color}⟧{note}⟦/{note_color}⟧" if note else ""
            if multiple:
                columns.append(" ".join((effect, annotation)).strip())
            else:
                columns.extend((effect, annotation or "⟦n⟧—⟦/n⟧"))
        sections[group].append("· " + "　".join(columns))

    headings = [ui("riven.traits.trait"), ui("riven.traits.median_roll")]
    metric = "KPM" if roll else "DPS"
    if multiple:
        headings.extend(f"{label} {metric}" for label in labels.values())
    else:
        headings.extend((ui("riven.traits.change", metric=metric), ui("riven.traits.notes")))
    if roll:
        hint = ui(
            "riven.traits.median_max_rank_rolls_named_element_tags", roll=roll.replace("-", "−")
        )
        if variant == "overguard":
            hint += (
                ui("riven.traits.add_2_1_or_shield")
                if roll == "3+1-"
                else ui("riven.traits.the_default_is_3_1")
            ) + ui("riven.traits.omit_overguard_for_the_default_target")
        elif variant == "shield":
            hint += (
                ui("riven.traits.add_2_1_or_overguard")
                if roll == "3+1-"
                else ui("riven.traits.the_default_is_3_1")
            ) + ui("riven.traits.omit_shield_for_the_default_target")
        else:
            hint += (
                ui("riven.traits.add_2_1_overguard_or_shield")
                if roll == "3+1-"
                else ui("riven.traits.the_default_is_3_1_add_overguard")
            )
        lines = [ui("riven.traits.live_reference_builds_all_traits"), hint]
        if has_weakpoint:
            lines.append(
                ui(
                    "riven.traits.weakpoint_scope_only_use_100_weakpoint_hits",
                    weakpoint_damage=formatters._game_stat_text(
                        "弱点伤害", "Weak Point Damage", "weakpoint_damage"
                    ),
                    weakpoint_critical=formatters._game_stat_text(
                        "弱点暴击几率", "Critical Chance", "weakpoint_crit_chance"
                    ),
                )
            )
        lines.append(ui("riven.traits.kpm_means_kills_per_minute"))
    else:
        lines = [
            ui("riven.traits.all_traits"),
            ui("riven.traits.fixed_build_with_median_max_rank_3"),
        ]
    lines.extend(_melee_incarnon_tier1_notes(weapon))
    for (heading, color), group in zip(
        (
            (ui("riven.traits.bonuses"), "y"),
            (ui("riven.traits.maluses"), "m"),
            (ui("riven.traits.fusion_traits"), "v"),
            (ui("riven.traits.roll_eligibility_unconfirmed"), "n"),
        ),
        sections,
    ):
        if group:
            lines.extend(
                (f"◆ ⟦{color}⟧{heading}⟦/{color}⟧ · {len(group)}", "　".join(headings), *group)
            )
    return lines


def engine_stat_id(sid, *, melee):
    """紫卡词条 ID → 独立引擎标准属性 ID。"""
    if sid == "melee_damage" and not melee:
        return "damage"
    return _STAT.get(sid, sid).replace("damage_vs_", "damage_to_", 1)


def typed_card(weapon, positive, negative, rank, polarity, *, faction_magnitudes=False):
    if len(positive) not in {2, 3} or len(negative) > 1:
        raise damage_engine.EngineError(ui("riven.traits.enter_2_or_3_bonuses_and_at"))

    def line(sid, magnitude, penalty):
        sign = -1 if penalty != riven_analysis.is_inverted(sid) else 1
        stat = engine_stat_id(sid, melee=weapon["category"] == "Melee")
        if sid.startswith("damage_vs_"):
            value = (
                1 + sign * magnitude / 100 if faction_magnitudes or magnitude >= 3 else magnitude
            )
            return {"id": stat, "value": value}
        return {"id": stat, "value": sign * magnitude}

    return {
        "weapon": weapon["engine_id"],
        "rank": rank,
        "polarity": polarity,
        "bonuses": [line(sid, value, False) for sid, value in positive],
        "malus": line(*negative[0], True) if negative else None,
    }


class CardError(damage_engine.EngineError):
    """紫卡指令参数不完整或无效。"""
