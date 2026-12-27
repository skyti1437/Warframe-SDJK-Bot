"""Plugin adapter for manual Kuva, Tenet and Coda commands with verified v3 inputs."""

from __future__ import annotations

import asyncio
import math
import re

from . import damage_calc as dc
from . import damage_engine as de
from . import i18n, studio_builds, studio_catalog
from .ui_messages import ui

ELEMENTS = {
    "heat": "DT_FIRE",
    "toxin": "DT_POISON",
    "cold": "DT_FREEZE",
    "electricity": "DT_ELECTRICITY",
    "impact": "DT_IMPACT",
    "magnetic": "DT_MAGNETIC",
    "radiation": "DT_RADIATION",
}


_WORDS = {
    "火焰": "火",
    "电击": "电",
    "電擊": "电",
    "冰冻": "冰",
    "冰凍": "冰",
    "毒素": "毒",
    "輻射": "辐射",
    "衝擊": "冲击",
    "電": "电",
}
_VALENCE = re.compile(
    r"(?:赤毒|信条|信條|终幕|終幕|回响|迴響|加成)"
    r"(火焰|冰冻|冰凍|电击|電擊|毒素|辐射|輻射|冲击|衝擊|磁力|火|冰|电|電|毒)?"
    r"(\d+(?:\.\d+)?)%?"
)


def bonus_words(words):
    """Normalize only explicit progenitor options, never ordinary damage modifiers."""
    out = []
    i = 0
    while i < len(words):
        word = words[i]
        width = 1
        if word.startswith(("加成", "回响", "迴響")):
            for count in (3, 2):
                group = "".join(words[i : i + count])
                if (
                    len(words) - i >= count
                    and _VALENCE.fullmatch(group)
                    and not any(c.isdigit() for c in "".join(words[i : i + count - 1]))
                ):
                    word, width = group, count
                    break
        if match := _VALENCE.fullmatch(word):
            element, amount = match.groups("")
            word = "回响" + _WORDS.get(element, element) + amount
        out.append(word)
        i += width
    return out


def uses_bonus(weapon, spec):
    # Only select the adapter here. The source of truth is always the engine candidate list.
    return spec.get("lich_bonus") is not None or weapon.get("name", "").startswith(
        ("Kuva ", "Tenet ", "Coda ", "Dual Coda ")
    )


def resolve(cat, weapon, choice):
    default = studio_builds.bonus(cat, weapon, {})
    if not default:
        raise de.EngineError("该武器不支持额外元素加成。")
    kind, amount = default
    if choice is not None:
        if type(choice) is not dict or not de._bounded_number(choice.get("pct"), low=25, high=60):
            raise de.EngineError("元素加成应为 25% 至 60%。")
        if element := choice.get("element"):
            kind = ELEMENTS.get(element)
        amount = choice["pct"]
    if kind not in cat.elements[str(weapon)]:
        raise de.EngineError("该武器不支持所选属性，请从引擎列出的属性中选择。")
    return {"innateElement": kind, "innateElementValue": amount / 100}


def verify_bonus(result, request):
    if "innateElement" not in request and "innateElementValue" not in request:
        return
    innate = result.get("innateElement")
    if (
        not isinstance(innate, dict)
        or not de._bounded_number(innate.get("value"), low=0.25, high=0.60)
        or ("innateElement" in request and innate.get("damageType") != request["innateElement"])
        or (
            "innateElementValue" in request
            and not math.isclose(innate["value"], request["innateElementValue"], abs_tol=1e-9)
        )
    ):
        raise de.EngineError("引擎回执与所选元素加成不一致。")


def bonus_line(request, selection):
    kind = request["innateElement"]
    amount = request["innateElementValue"] * 100
    automatic = not (selection or {}).get("element")
    if i18n.is_en():
        label = next(k.title() for k, v in ELEMENTS.items() if v == kind)
        fallback = " (default element)" if automatic else ""
        return f"◆ Progenitor bonus: {label} +{amount:g}%{fallback}"
    label = studio_catalog.PROGENITOR_TYPES[kind]
    if i18n.uses_tc_pack():
        label = label.translate(str.maketrans("冻电击冲辐", "凍電擊衝輻"))
        fallback = "（預設屬性）" if automatic else ""
    else:
        fallback = "（默认属性）" if automatic else ""
    return f"◆ 元素加成：{label} +{amount:g}%{fallback}"


def _manual(weapon, spec, equipment):
    de.check_options(spec, None, portable=True, weapon=weapon)
    melee = weapon.get("category") == "Melee"
    combo = spec.get("combo_hits")
    tier = "comboTier" in (spec.get("combat_options") or {})
    if (
        weapon.get("_panel_derived")
        or spec.get("loadout_slots") is not None
        or spec.get("form") not in (None, "base", "alt_fire", "incarnon")
        or (not melee and (combo or tier or spec.get("heavy") or spec.get("stance")))
        or spec.get("deployment")
        or spec.get("errors")
        or spec.get("enemy_miss")
    ):
        raise de.EngineError(ui("engine.fixed_inputs.these_items_or_fight_options_outside"))
    if combo and tier:
        raise de.EngineError(ui("engine.fixed_inputs.specify_either_combo_hits_or_combo"))
    if spec.get("unknown"):
        raise de.EngineError(ui("damage.damage_reply.check_equipment_names_ranks"))
    options = {}
    mods = []
    for item in spec["mods"]:
        if item.get("compat") == "Stance":
            stance = de._equipment_match(item, equipment["stances"])
            if not stance or "stancePath" in options or not melee:
                raise de.EngineError(ui("engine.fixed_inputs.specify_single_supported_stance"))
            options["stancePath"] = stance["path"]
        elif de._equipment_match(item, equipment["utilityMods"]):
            if "exilus" in options:
                raise de.EngineError(ui("engine.fixed_inputs.use_at_most_one_exilus_mod"))
            options["exilus"] = de.catalog_equipment(
                item, equipment["utilityMods"], ui("riven.recommend.exilus_mod")
            )
        else:
            mod = de.catalog_equipment(item, equipment["manualMods"], "MOD")
            mods.append({**mod, "slot": len(mods)})
    if len(mods) > 8:
        raise de.EngineError(ui("engine.fixed_inputs.use_up_to_eight_distinct_regular"))
    if spec.get("arcanes"):
        options["arcanes"] = [
            de.catalog_equipment(x, equipment["arcanes"], ui("rank.category_arcane"))
            for x in spec["arcanes"]
        ]
    scene = {}
    if spec.get("heavy"):
        scene["heavyAttack"] = True
    if combo:
        scene["comboTier"] = int(dc.combo_multiplier(combo)[0]) - 1
    if scene:
        options["scenario"] = scene
    return mods, options


@de.portable_operation
async def replay(host, port, weapon, spec):
    """Manual queries only. Never infer a bonus from an unconfirmed image."""
    try:
        service = host.damage_engine
        async with service.replays.slot():
            await service.ensure_portable(port)
            identity = de.current_portable_identity()
            rows, enemies, equipment = await de._portable_catalog(service, port)
            active = de.find_catalog_weapon(rows, weapon)
            if not active:
                raise de.EngineError(
                    ui("engine.portable_fixed_lines.weapon_or_enemy_cannot_be_matched")
                )
            cat = await studio_catalog.get_catalog(host, port, identity.fields())
            idx = cat.weapons.index(active["path"])
            options = resolve(cat, idx, spec.get("lich_bonus"))
            mods, extra = await asyncio.to_thread(_manual, weapon, spec, equipment)
            options.update(extra)
            path, model = de.portable_target_enemy(spec, enemies)
            modes, _, route, _ = de._scan_context_candidates(active, spec)
            matched = [m for m in modes if de._scan_mode_matches(m, spec.get("form") or "base")]
            if len(matched) != 1:
                raise de.EngineError(
                    ui("engine.portable_fixed_lines.selected_attack_mode_is_unavailable_or")
                )
            mode = matched[0]
            if route:
                options["incarnonChoices"] = route
            request = de.portable_damage_request(
                active["path"], path, mods, spec, fire_mode=mode["index"], options=options
            )
            request.update(model)
            # Use the same family, slot, rank and compatibility rules as the inline editor.
            studio_builds.requests(cat, request, studio_builds.initial(cat, request))
            result = await de._finish_compute(de.portable_request(port, "/api/simulate", request))
            verify_bonus(result, request)
        enemy = spec.get("enemy")
        lines, name, mode_name, target = de._fixed_reply(
            result,
            request,
            weapon,
            enemy,
            active,
            mode=mode,
            target_label=de._target(spec)[1] if enemy is None else None,
        )
        lines.insert(1, bonus_line(request, spec.get("lich_bonus")))
        return de.FixedReplay(
            identity, request, result, active, equipment, name, mode_name, target, "", lines
        )
    except de.EngineError:
        raise
    except studio_builds.BuildError as exc:
        raise de.EngineError(str(exc)) from None
    except (StopIteration, KeyError, IndexError, AttributeError, TypeError, ValueError):
        raise de.EngineError("当前引擎无法确认武器、属性或配装，请核对名称和等级。") from None
