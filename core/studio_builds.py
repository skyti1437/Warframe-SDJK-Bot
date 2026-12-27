"""Validate both loadouts against the server's catalog before spending a simulation slot."""

from __future__ import annotations

import math
from copy import deepcopy

from . import damage_engine as de
from . import engine_scope, studio_arcanes, studio_rivens

_FRAME_STATS = {
    "frameArmor": 100000,
    "frameShield": 100000,
    "energyPool": 100000,
    "sprintMultiplier": 100,
}
_FRAME_FLAGS = ("overshields", "channeling")


class BuildError(ValueError):
    """Only safe, local validation messages can escape a rejected edit."""


def _assert(condition, message="配装数据无效，请重新选择。"):
    if not condition:
        raise BuildError(message)


def _number(value, low, high, *, integer=False):
    _assert(
        type(value) in ((int,) if integer else (int, float))
        and low <= value <= high
        and math.isfinite(value),
        "数值或等级超出允许范围。",
    )
    return value


def _bool(value):
    _assert(type(value) is bool)
    return value


def _index(value, rows):
    return _number(value, 0, len(rows) - 1, integer=True)


def _keys(value, keys):
    _assert(
        type(value) is dict and value.keys() == set(keys.split()), "选项缺失或包含未开放的参数。"
    )


def bonus(cat, weapon, original):
    """Mirror the v3 select_innate default, preferring the command's verified selection."""
    candidates = cat.elements.get(str(weapon))
    if not candidates:
        return None
    kind = "DT_FIRE" if "DT_FIRE" in candidates else candidates[0]
    amount = 0.60
    if cat.weapons[weapon] == original.get("weapon"):
        kind = original.get("innateElement") or kind
        amount = original.get("innateElementValue", amount)
    return [kind, round(amount * 100, 9)]


_FORMATION = {"layout": "off", "spacing": 3, "runs": 32, "target": "training"}
_TALONS_INPUTS = (
    "auto",
    "CC_GROUND",
    "CC_GROUND_BRANCH_A",
    "CC_GROUND_BRANCH_B",
    "CC_GROUND_BRANCH_C",
    "CC_AIR",
    "CC_SLIDING",
)


def initial(cat, request, *, engine=None):
    """Translate a verified, fixed command to editable ids, retaining unedited engine options."""
    weapon = cat.weapons.index(request["weapon"])
    target = -1 if request["enemy"] == "__custom_enemy__" else cat.targets.index(request["enemy"])
    scenario = request.get("scenario") or {}
    defense = request["enemyEnhancements"]
    settings = {
        "weapon": weapon,
        "target": target,
        "mode": request["fireMode"],
        "level": request["level"],
        "steel": request["steelPath"],
        "seconds": request["windowSeconds"],
        "headshot": request["headshotChance"] * 100,
        "strip": request.get("armourStrip", 0) * 100,
        "elementStrip": request.get("elementalArmourStrip", 0) * 100,
        "eximus": defense.get("eximus", False),
        "guard": not defense.get("noOverguard", True),
        "deep": defense.get("archimedea", False),
        "empowered": defense.get("empowered", False),
        "players": defense.get("playerCount") or 1,
        "magnetic": defense.get("magneticStacks", 0),
        "aim": scenario.get("aiming", False),
        "stealth": scenario.get("cloaked", False),
        "heavy": scenario.get("heavyAttack", False),
        "combo": scenario.get("comboTier", 0),
        "distance": scenario.get("distance"),
        "nearest": scenario.get("nearestEnemyDistance"),
        "trigger": scenario.get("triggerPolicy") or "default",
        "spread": scenario.get("modelSpread", False),
    }
    if engine_scope.measured(engine):
        combat = scenario.get("combatState") or {}
        if engine_scope.formation_option(engine):
            settings["formation"] = {**_FORMATION, **(request.get("formation") or {})}
            settings["talonsCombo"] = (
                combat.get("meleeCombo") or "auto"
                if request["weapon"] in engine_scope.TALONS
                else "auto"
            )
        settings.update({key: combat.get(key) for key in _FRAME_STATS})
        settings.update({key: combat.get(key, False) for key in _FRAME_FLAGS})
        if request["weapon"] == engine_scope.LIZZIE:
            settings.update({k: combat.get(k, v) for k, v in engine_scope.BACKBEAT.items()})
        if request["weapon"] in engine_scope.BURSTON:
            settings.update({k: combat.get(k, v) for k, v in engine_scope.TERMINAL.items()})
        cycle = "fixed"
        if scenario.get("incarnonCycle") and engine_scope.cycle_available(
            cat, weapon, settings["mode"]
        ):
            assisted = (scenario.get("combatState") or {}).get("gaugeChargingHeadshots", True)
            if combat.get("aimHeadWhileCharging") is True:
                _assert(engine_scope.charge_aim_option(engine))
                cycle = "aimed"
            else:
                cycle = "assisted" if assisted else "normal"
        settings["cycle"] = cycle
        settings["plated"] = (
            scenario.get("platedRoundIncarnon", "reload") if cycle != "fixed" else "reload"
        )

    def ranked(section, row):
        if not row:
            return None
        pair = [cat.locate(weapon, section, row["path"]), row["rank"]]
        if section == "arcanes" and ("stacks" in row or "uptime" in row):
            pair.extend([row.get("stacks"), row.get("uptime")])
        return pair

    mods = [None] * 8
    for row in request["mods"]:
        mods[row["slot"]] = ranked("mods", row)
    route = request.get("incarnonChoices") or {}
    stance = request.get("stancePath")
    if engine_scope.formation_option(engine) and request["weapon"] in engine_scope.TALONS:
        _assert(
            not stance or stance == engine_scope.HYSTERIA,
            "Valkyr 的利爪仅可使用固定架势 Hysteria。",
        )
        stance = None
    side = {
        "mods": mods,
        "exilus": ranked("exilus", request.get("exilus")),
        "arcanes": [ranked("arcanes", row) for row in request.get("arcanes", [])],
        "stance": cat.locate(weapon, "stance", stance) if stance else None,
        "bonus": bonus(cat, weapon, request),
        "evo": {
            key: route.get(key) or info[0] or info[1][0][0]
            for key, info in cat.book["evo"].get(str(weapon), {}).items()
        },
    }
    for field, rule in engine_scope.tick_fields(engine).items():
        side[field] = combat.get(rule, False)
    if request.get("riven"):
        _assert(type(request["riven"]) is dict, "原配装的紫卡无效。")
        side["riven"] = {"slot": request["riven"].get("slot"), "replaced": None, "roll": None}
    elif studio_rivens.available(cat, weapon, engine):
        side["riven"] = None
    return {"settings": settings, "a": side, "b": deepcopy(side)}


def _transition(cat, weapon, settings, scene, engine):
    cycle, plated = settings["cycle"], settings["plated"]
    _assert(cycle in ("fixed", "normal", "assisted", "aimed") and plated in ("reload", "clear"))
    _assert(cycle != "aimed" or engine_scope.charge_aim_option(engine))
    enabled = cycle != "fixed"
    _assert(not enabled or engine_scope.cycle_available(cat, weapon, settings["mode"]))
    _assert(enabled or plated == "reload")
    if enabled or "incarnonCycle" in scene:
        scene["incarnonCycle"] = enabled
    # Strip just the derived charging option when leaving the cycle. Preserve
    # the command's other combat-state options, including companion effects.
    combat = dict(scene.get("combatState") or {})
    if cat.weapons[weapon] in engine_scope.BURSTON:
        offset = _number(settings["burstonBlastOffset"], 0, 20)
        evolution = _bool(settings["burstonRadialEvolution"])
        if settings["mode"] == 1:
            if offset or "burstonBlastOffset" in combat:
                combat["burstonBlastOffset"] = offset
            if evolution or "burstonRadialEvolution" in combat:
                combat["burstonRadialEvolution"] = evolution
        else:
            _assert(offset == 0 and not evolution)
    if cat.weapons[weapon] == engine_scope.LIZZIE:
        wave = settings["mode"] != 0
        combat["lizzieRank"] = _number(settings["lizzieRank"], 0, 3, integer=True)
        combat["lizzieFuel"] = _number(settings["lizzieFuel"], 2 if wave else 1, 275, integer=True)
        combat["lizzieRefillBeats"] = _number(settings["lizzieRefillBeats"], 0, 128, integer=True)
        combat["lizzieOnBeat"] = _bool(settings["lizzieOnBeat"])
        _assert(wave or not combat["lizzieOnBeat"])
    for key, limit in _FRAME_STATS.items():
        if settings[key] is None:
            combat.pop(key, None)
        else:
            combat[key] = _number(settings[key], 0, limit)
    for key in _FRAME_FLAGS:
        if _bool(settings[key]) or key in combat:
            combat[key] = settings[key]
    if cycle == "aimed":
        combat["aimHeadWhileCharging"] = True
    else:
        combat.pop("aimHeadWhileCharging", None)
    if enabled:
        combat["gaugeChargingHeadshots"] = cycle == "assisted"
    else:
        combat.pop("gaugeChargingHeadshots", None)
    if combat:
        scene["combatState"] = combat
    else:
        scene.pop("combatState", None)
    if plated == "clear":
        scene["platedRoundIncarnon"] = plated
    else:
        scene.pop("platedRoundIncarnon", None)


def _common(cat, original, settings, engine):
    measured = engine_scope.measured(engine)
    _assert(type(settings) is dict)
    i = _index(settings.get("weapon"), cat.weapons)
    _keys(
        settings,
        "weapon target mode level steel seconds headshot strip elementStrip eximus guard deep empowered players magnetic aim stealth heavy combo distance nearest trigger spread"
        + (" formation talonsCombo" if engine_scope.formation_option(engine) else "")
        + (" cycle plated " + " ".join((*_FRAME_STATS, *_FRAME_FLAGS)) if measured else "")
        + (
            " " + " ".join(engine_scope.TERMINAL)
            if measured and cat.weapons[i] in engine_scope.BURSTON
            else ""
        )
        + (
            " " + " ".join(engine_scope.BACKBEAT)
            if measured and cat.weapons[i] == engine_scope.LIZZIE
            else ""
        ),
    )
    info = cat.book["weapons"][i]
    changed = cat.weapons[i] != original["weapon"]
    target = settings["target"]
    if type(target) is int and target == -1 and original["enemy"] == "__custom_enemy__":
        enemy = original["enemy"]
    else:
        enemy = cat.targets[_index(target, cat.targets)]
    _assert(
        type(settings["mode"]) is int and any(m[0] == settings["mode"] for m in info[3]),
        "这把武器不支持所选模式。",
    )
    trigger = settings["trigger"]
    _assert(trigger in ("default", "emergent", "assumed_max"))
    # The client sends no paths, custom defenses, buffs, polarities or user-authored effects.
    # Preserve only server-originated extras if they still belong to this weapon/target.
    body = {k: original[k] for k in ("externalBuffs", "forcedProcs") if k in original}
    if not changed:
        for key in (
            "slotPolarities",
            "specialSlotPolarities",
            "kitgunParts",
            "riven",
        ):
            if key in original:
                body[key] = original[key]
    if enemy == "__custom_enemy__":
        body["defenseSnapshot"] = original["defenseSnapshot"]
    enhancements = {
        "eximus": _bool(settings["eximus"]),
        "noOverguard": not _bool(settings["guard"]),
        "archimedea": _bool(settings["deep"]),
        "empowered": _bool(settings["empowered"]),
        "magneticStacks": _number(settings["magnetic"], 0, 10, integer=True),
    }
    if enemy == original["enemy"] and "shieldOverride" in original["enemyEnhancements"]:
        enhancements["shieldOverride"] = original["enemyEnhancements"]["shieldOverride"]
    players = _number(settings["players"], 1, 4, integer=True)
    if enhancements["empowered"]:
        enhancements["playerCount"] = players
    previous = original.get("scenario") or {}
    scene = {} if changed or original["fireMode"] != settings["mode"] else dict(previous)
    if measured:
        _transition(cat, i, settings, scene, engine)
    for key, field in (
        ("aiming", "aim"),
        ("heavyAttack", "heavy"),
        ("cloaked", "stealth"),
        ("modelSpread", "spread"),
    ):
        value = _bool(settings[field])
        if value or key in scene:
            scene[key] = value
    if measured and cat.weapons[i] == engine_scope.LIZZIE and settings["mode"] != 0:
        scene["aiming"] = True
    combo = _number(settings["combo"], 0, 11, integer=True)
    if combo or "comboTier" in scene:
        scene["comboTier"] = combo
    _assert(info[2] == "melee" or not (combo or settings["heavy"]), "仅近战可设重击和连击。")
    if trigger != "default":
        scene["triggerPolicy"] = trigger
    else:
        scene.pop("triggerPolicy", None)
    for key, field in (("distance", "distance"), ("nearestEnemyDistance", "nearest")):
        if settings[field] is not None:
            scene[key] = _number(settings[field], 0, 10000)
        else:
            scene.pop(key, None)
    if scene:
        body["scenario"] = scene
    body.update(
        weapon=cat.weapons[i],
        fireMode=settings["mode"],
        enemy=enemy,
        damageModel="custom" if enemy == "__custom_enemy__" else "target",
        metric="windowedDps",
        level=_number(settings["level"], 0, 9999, integer=True),
        steelPath=_bool(settings["steel"]),
        headshotChance=_number(settings["headshot"], 0, 100) / 100,
        windowSeconds=_number(settings["seconds"], 0.1, 600),
        enemyEnhancements=enhancements,
        armourStrip=_number(settings["strip"], 0, 100) / 100,
        elementalArmourStrip=_number(settings["elementStrip"], 0, 100) / 100,
    )
    body.pop("formation", None)
    if engine_scope.formation_option(engine):
        cfg = settings["formation"]
        _keys(cfg, "layout spacing runs target")
        _assert(cfg["layout"] in ("off", "row", "column", "grid", "square"))
        targets = ("training", "corrupted_heavy_gunner")
        if engine_scope.contact_option(engine):
            targets += ("crewman", "corrupted_crewman")
        _assert(cfg["target"] in targets)
        _number(cfg["spacing"], 1, 20)
        _assert(type(cfg["runs"]) is int and cfg["runs"] in (8, 16, 32, 64))
        if cfg["layout"] != "off":
            _assert(1 <= body["windowSeconds"] <= 60, "群体试算的窗口为 1 至 60 秒。")
            _assert(body["level"] >= 1, "群体试算需要至少 1 级。")
            _assert((settings["distance"] or 0) <= 100, "群体试算的距离上限为 100 米。")
            body["formation"] = dict(cfg)
        combo = settings["talonsCombo"]
        _assert(combo in _TALONS_INPUTS)
        if cat.weapons[i] in engine_scope.TALONS:
            combat = dict(scene.get("combatState") or {})
            if combo == "auto" or settings["heavy"]:
                combat.pop("meleeCombo", None)
            else:
                combat.update(meleeRoute="combo", meleeCombo=combo)
            if combat or "combatState" in scene:
                scene["combatState"] = combat
                body["scenario"] = scene
        else:
            _assert(combo == "auto")
    return de.with_gauge_charging_headshots(body)


def _matched_riven_polarity(cat, weapon, slot, body):
    """Price a manual R8 as matched without re-polarizing any other slot."""
    slots = body.get("slotPolarities")
    if slots is None:
        slots = cat.slot_polarities[weapon]
    _assert(len(slots) >= 8, "武器栏位极性数据不完整。")
    current = slots[slot]
    if current and current in studio_rivens.POLARITIES:
        return current
    # The engine needs a concrete Riven polarity even in a universal (AP_ANY) slot.
    if current != "AP_ANY":
        body["slotPolarities"] = list(slots)
        body["slotPolarities"][slot] = "AP_ATTACK"
    return "AP_ATTACK"


def _equip(cat, weapon, side, common, engine):
    fields = engine_scope.tick_fields(engine)
    _assert(type(side) is dict)
    _keys(
        side,
        "mods exilus arcanes stance evo bonus "
        + " ".join(fields)
        + (" riven" if "riven" in side else ""),
    )
    pool = cat.pool(weapon)
    used = {}

    def ranked(pair, kind, label, *, active=True):
        _assert(type(pair) is list and len(pair) == 2)
        i, rank = pair
        _assert(type(i) is int and i in pool[kind], "卡片与武器或槽位不兼容。")
        item = cat.book["items"][i]
        _number(rank, 0, item[2], integer=True)
        family = item[3]
        if active:
            if family in used:
                raise BuildError(f"{label}与{used[family]}重复或同系列互斥。")
            used[family] = label
        return {"path": cat.paths[i], "rank": rank}

    mods = side["mods"]
    _assert(type(mods) is list and len(mods) == 8, "普通 MOD 需要八个槽位。")
    common = dict(common)
    source = common.pop("riven", None)
    _assert(source is None or type(source) is dict, "原配装的紫卡无效。")
    # Older signed drafts lacked a per-side selection. Preserve their original slot.
    default = {"slot": source.get("slot"), "replaced": None, "roll": None} if source else None
    choice = side.get("riven", default)
    if choice is not None:
        _keys(choice, "slot replaced roll")
        slot = choice["slot"]
        _assert(type(slot) is int and 0 <= slot < 8, "紫卡槽位无效。")
        _assert(mods[slot] is None, "紫卡与普通 MOD 不能占用同一个槽位。")
        if choice["replaced"] is not None:
            # UI-only undo information. It must be a compatible card, but is never equipped.
            ranked(choice["replaced"], "mods", "换下的 MOD", active=False)
        card = (
            source
            if choice["roll"] is None
            else studio_rivens.manual(cat, weapon, engine, choice["roll"])
        )
        _assert(card, "紫卡词条或数值与当前武器不符。")
        common["riven"] = {**card, "slot": slot}
        if choice["roll"] is not None and not card.get("polarity"):
            common["riven"]["polarity"] = _matched_riven_polarity(cat, weapon, slot, common)
    body = {
        **common,
        "mods": [
            {**ranked(pair, "mods", f"第 {idx + 1} 槽"), "slot": idx}
            for idx, pair in enumerate(mods)
            if pair is not None
        ],
    }
    selected = side["bonus"]
    if candidates := cat.elements.get(str(weapon)):
        _assert(
            type(selected) is list and len(selected) == 2 and selected[0] in candidates,
            "请为该武器选择有效的元素加成。",
        )
        body["innateElement"] = selected[0]
        body["innateElementValue"] = _number(selected[1], 25, 60) / 100
    else:
        _assert(selected is None, "当前武器不支持额外元素加成。")
    if side["exilus"] is not None:
        body["exilus"] = ranked(side["exilus"], "exilus", "扩展槽")
    if side["stance"] is not None:
        slot = side["stance"]
        _assert(type(slot) is int and slot in pool["stance"], "架势与武器不兼容。")
        body["stancePath"] = cat.paths[slot]
    arcs = side["arcanes"]
    _assert(
        type(arcs) is list and len(arcs) <= cat.book["weapons"][weapon][5], "赋能超过可用槽位。"
    )
    if arcs:
        body["arcanes"] = []
        for pair in arcs:
            _assert(type(pair) is list and len(pair) in (2, 4))
            arc = ranked(pair[:2], "arcanes", "赋能槽")
            if arc["path"] == engine_scope.INFLUENCE:
                _assert(
                    engine_scope.formation_option(engine)
                    and body.get("formation")
                    and len(pair) == 2,
                    "近战·侵染需要开启群体试算。请先选择阵形或卸下该赋能。",
                )
            if len(pair) == 4:
                controls = cat.arcane_controls.get(str(pair[0]))
                _assert(controls, "当前赋能不支持手动触发。")
                stacks, uptime = pair[2:]
                limits = studio_arcanes.caps(cat, pair[0], engine)
                maximum = limits[pair[1]] if limits else controls["max"]
                if stacks is None and uptime is not None and engine_scope.measured(engine):
                    stacks = maximum
                if stacks is not None:
                    arc["stacks"] = _number(stacks, 0, maximum, integer=True)
                if uptime is not None:
                    arc["uptime"] = _number(uptime, 0, 1)
                _assert("stacks" in arc or "uptime" in arc)
            body["arcanes"].append(arc)
    evo = side["evo"]
    available = cat.book["evo"].get(str(weapon), {})
    _assert(
        type(evo) is dict
        and evo.keys() == available.keys()
        and all(
            any(value == option[0] for option in available[key][1]) for key, value in evo.items()
        ),
        "灵化进化路线已失效。",
    )
    if evo:
        body["incarnonChoices"] = dict(evo)
    for field, rule in fields.items():
        enabled = _bool(side[field])
        scene = body.get("scenario") or {}
        state = scene.get("combatState") or {}
        if enabled or rule in state:
            body["scenario"] = {**scene, "combatState": {**state, rule: enabled}}
    return body


def requests(cat, original, draft, *, engine=None):
    _keys(draft, "settings a b")
    common = _common(cat, original, draft["settings"], engine)
    weapon = draft["settings"]["weapon"]
    pair = tuple(_equip(cat, weapon, draft[key], common, engine) for key in ("a", "b"))
    if engine_scope.measured(engine) and draft["settings"]["plated"] == "clear":
        _assert(
            any(
                card["path"] == engine_scope.PLATED_ROUND
                for body in pair
                for card in body.get("arcanes", ())
            )
        )
    return pair
