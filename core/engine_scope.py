"""Visible scope of the audited v3 builds. Unknown engines keep their own behavior."""

import math

RELEASE_FINGERPRINT = "e2aef55bf17e5ade"
BASE_CAST_FINGERPRINT = "78a4cb24e40a5782"
CALIBRATED_FINGERPRINT = "46ec1d5506a706ce"
MEASURED_FINGERPRINT = "0515dc39b178ccfa"
TICK_FINGERPRINT = "15c738d0605c149b"
TAU_FINGERPRINT = "7235551a0ee47f14"
WFSIM_FINGERPRINT = "676a7b4c3ded7d7a"
FORMATION_FINGERPRINT = "5eda5a456b56bd23"
COMPANION_FINGERPRINT = "e6b08ba30074ce1f"
FAMILY_FINGERPRINT = "5d6c85f0ac71dd53"
CONTACT_FINGERPRINT = "763bc0bde52bafdd"
MIXED_FINGERPRINT = "dc7424b8c9bf816b"
POOL_FINGERPRINT = "59553b57407a81e6"
ORDERED_POOL_FINGERPRINT = "548b1b96dbc9c358"
FORTIFIER_POOL_FINGERPRINT = "1fb28d11911c867c"
UNIFIED_FINGERPRINT = "6969933e93c7bcb5"
REPLAY_FINGERPRINT = "3235b88c0e316bb0"
CHARGE_AIM_FINGERPRINT = "98fe429d8f82ba27"
REPLAY_BUILDS = (REPLAY_FINGERPRINT, CHARGE_AIM_FINGERPRINT)
UNIFIED_BUILDS = (UNIFIED_FINGERPRINT, *REPLAY_BUILDS)
POOL_BUILDS = (POOL_FINGERPRINT, *UNIFIED_BUILDS)
MIXED_BUILDS = (MIXED_FINGERPRINT, *POOL_BUILDS)
CONTACT_BUILDS = (CONTACT_FINGERPRINT, *MIXED_BUILDS)
FAMILY_BUILDS = (FAMILY_FINGERPRINT, *CONTACT_BUILDS)
MOTOVORE = "/Lotus/Weapons/Infested/InfestedLich/Melee/InfestedHammer/InfLichHammerWeapon"
WHEEL_TYPES = ("DT_IMPACT", "DT_PUNCTURE", "DT_SLASH")
COMPANION_BUILDS = (COMPANION_FINGERPRINT, *FAMILY_BUILDS)
FORMATION_BUILDS = (FORMATION_FINGERPRINT, *COMPANION_BUILDS)
WFSIM_BUILDS = (WFSIM_FINGERPRINT, *FORMATION_BUILDS)
V19_FEATURES = frozenset(
    (
        "measuredStatusTicks",
        "radialStatusClock",
        "manualRivenV1",
        "companionRivenV1",
        "formationV1",
        "formationErrorsV1",
    )
)
V20_FEATURES = V19_FEATURES | {"familyRivenV1"}
TAU_BUILDS = (TAU_FINGERPRINT, *WFSIM_BUILDS)
INFLUENCE = "/Lotus/Upgrades/CosmeticEnhancers/Offensive/MeleeProcsSpread"
HYSTERIA = "/Lotus/Weapons/Tenno/Melee/MeleeTrees/BerserkerMeleeTree"
TALONS = frozenset(
    (
        "/Lotus/Powersuits/Berserker/BerserkerMelee",
        "/Lotus/Powersuits/Berserker/BerserkerMeleePrime",
    )
)
MEASURED_BUILDS = (MEASURED_FINGERPRINT, TICK_FINGERPRINT, *TAU_BUILDS)
CHIPFLIP = "/Lotus/Upgrades/CosmeticEnhancers/Offensive/ShotgunCrossBuff"
PLATED_ROUND = "/Lotus/Upgrades/CosmeticEnhancers/Offensive/PrimaryDamagePerAmmoOnReload"
# PC 45.0 excludes battery primaries, including the untagged Haalvu. The
# BATTERY tag alone also matches Archguns and the Nataruk. Use the eight
# primary assets with automatic recharge profiles in the pinned data.
BATTERY_PRIMARIES = frozenset(
    "/Lotus/Weapons/" + suffix
    for suffix in (
        "ClanTech/Energy/CrpLaserRifle",
        "Infested/InfestedLich/LongGuns/CodaBubonico/CodaBubonicoCannon",
        "Infested/LongGuns/InfArmCannon/InfArmCannon",
        "Sentients/SentOctaMiniGun/SentOctaMiniGun",
        "Sentients/SentRifleNewWar/SentRifleNewWarGun",
        "Sentients/Shedu/SheduHeavyWeapon",
        "Tenno/LongGuns/PrimeFulmin/PrimeFulmin",
        "Tenno/LongGuns/TnWispRifle/TnWispRifle",
    )
)
COMPRESSION = "/Lotus/Upgrades/CosmeticEnhancers/Utility/ConvergeRadialAttackOnAim"
BURSTON = {
    "/Lotus/Weapons/Tenno/Rifle/BurstRifle",
    "/Lotus/Weapons/Tenno/LongGuns/PrimeBurston/PrimeBurston",
}
TERMINAL = {"burstonBlastOffset": 0, "burstonRadialEvolution": False}
LIZZIE = "/Lotus/Powersuits/Temple/ExaltedGuitar"
BACKBEAT = {"lizzieRank": 3, "lizzieFuel": 275, "lizzieRefillBeats": 0, "lizzieOnBeat": False}
_EPITAPH = {
    "/Lotus/Weapons/Tenno/Pistols/TnWraitheSidearm/TnWraitheSidearmWeapon",
    "/Lotus/Weapons/Tenno/Pistols/PrimeEpitaph/PrimeEpitaphSidearmWeapon",
}
_LOANER = "/Lotus/Weapons/Tenno/Pistol/CoHLoanerPistol"


def verified_model(engine):
    if engine and engine.get("buildLabel") == "45.0.2":
        fingerprint = engine.get("engineFingerprint")
        # These builds have identical catalog capabilities. Never alias receipt or cache identities.
        if fingerprint in (ORDERED_POOL_FINGERPRINT, FORTIFIER_POOL_FINGERPRINT):
            return POOL_FINGERPRINT
        if fingerprint in (
            RELEASE_FINGERPRINT,
            BASE_CAST_FINGERPRINT,
            CALIBRATED_FINGERPRINT,
            *MEASURED_BUILDS,
        ):
            return fingerprint
    return None


def measured(engine):
    return verified_model(engine) in MEASURED_BUILDS


def tick_option(engine):
    return verified_model(engine) in (TICK_FINGERPRINT, *TAU_BUILDS)


def radial_option(engine):
    return verified_model(engine) in TAU_BUILDS


def wfsim_rules(engine):
    return verified_model(engine) in WFSIM_BUILDS


def contact_option(engine):
    return verified_model(engine) in CONTACT_BUILDS


def mixed_option(engine):
    return verified_model(engine) in MIXED_BUILDS


def pool_option(engine):
    return verified_model(engine) in POOL_BUILDS


def charge_aim_option(engine):
    return verified_model(engine) == CHARGE_AIM_FINGERPRINT


def formation_option(engine):
    return verified_model(engine) in FORMATION_BUILDS


def advertises_v19(payload):
    """Check a capability declaration without trusting it as a model identity."""
    features = payload.get("capabilities")
    return (
        type(features) is list
        and all(type(item) is str for item in features)
        and V19_FEATURES.issubset(features)
    )


def advertises_v20(payload):
    return advertises_v19(payload) and V20_FEATURES.issubset(payload["capabilities"])


def tick_fields(engine):
    fields = {}
    if tick_option(engine):
        fields["measuredTicks"] = "measuredStatusTicks"
    if radial_option(engine):
        fields["radialClock"] = "radialStatusClock"
    return fields


def cycle_available(cat, weapon, mode):
    # The loaner shares a name and an adapter with the standard Lato, but the
    # verified build lacks a charging profile for this exact asset.
    row = cat.book["weapons"][weapon]
    return cat.weapons[weapon] != _LOANER and any(
        m[0] == mode and m[1] == "incarnon" for m in row[3]
    )


def measured_picker(cat, engine):
    if not measured(engine):
        return {}
    return {
        "tap": [i for i, path in enumerate(cat.weapons) if path in _EPITAPH],
        "lizzie": cat.weapons.index(LIZZIE) if LIZZIE in cat.weapons else None,
        "cycles": [
            i
            for i, row in enumerate(cat.book["weapons"])
            if any(cycle_available(cat, i, m[0]) for m in row[3])
        ],
        "plated": cat.paths.index(PLATED_ROUND) if PLATED_ROUND in cat.paths else None,
        "compression": cat.paths.index(COMPRESSION) if COMPRESSION in cat.paths else None,
        "burston": [i for i, path in enumerate(cat.weapons) if path in BURSTON],
        "tickOption": tick_option(engine),
        "radialOption": radial_option(engine),
        **({"twoStage": True} if wfsim_rules(engine) else {}),
        **({"contactDefense": True} if contact_option(engine) else {}),
        **({"measuredU45": True} if mixed_option(engine) else {}),
        **({"updatedFormation": True} if verified_model(engine) in UNIFIED_BUILDS else {}),
        **({"chargeAim": True} if charge_aim_option(engine) else {}),
        **({"damagePools": True} if pool_option(engine) else {}),
        **(
            {
                "formation": True,
                "talons": [i for i, path in enumerate(cat.weapons) if path in TALONS],
                "influence": cat.paths.index(INFLUENCE) if INFLUENCE in cat.paths else None,
            }
            if formation_option(engine)
            else {}
        ),
        "chipflip": cat.paths.index(CHIPFLIP)
        if radial_option(engine) and CHIPFLIP in cat.paths
        else None,
    }


def compression_detail(receipt, engine):
    """Pass only a recognized form receipt and bounded figures to the web view."""
    if not measured(engine):
        return None
    for card in receipt.get("arcanes") or ():
        if card.get("path") != COMPRESSION or card.get("compressionScope") != "selected-form":
            continue
        reason = card.get("inactiveReason")
        if card.get("active") is False and reason in (
            "disabled",
            "not-aiming",
            "no-radial",
            "unverified-attack",
            "no-effect",
        ):
            return {"status": reason}
        values = card.get("compression")
        if card.get("active") is not True or not isinstance(values, dict):
            return None
        figures = {}
        for key in ("metresLost", "baseDamageBonus", "directDamageBonus", "ammoEfficiency"):
            value = values.get(key)
            if type(value) not in (float, int) or not 0 <= value <= 100 or not math.isfinite(value):
                return None
            figures[key] = value
        if figures["metresLost"] <= 0 or type(values.get("radiusReduced")) is not bool:
            return None
        return {"status": "active", "radiusReduced": values["radiusReduced"], **figures}
    return None


def chipflip_detail(receipt, engine):
    """Return sampled activity, never an inferred probability of meeting the threshold."""
    if not radial_option(engine):
        return None
    two_stage = wfsim_rules(engine)
    shared = mixed_option(engine)
    model = "wfsim-two-stage-direct" if two_stage else "expected-direct-hits"
    if shared:
        model = "u45-shared-pass-direct"
    reference = "openwf-u45-20261217" if shared else "wfsim-9480c660"
    for card in receipt.get("arcanes") or ():
        if card.get("path") != CHIPFLIP:
            continue
        rank = card.get("rank")
        if (
            type(rank) is not int
            or not 0 <= rank <= 5
            or card.get("eventModel") != "chipflip"
            or card.get("ruleVersion") != "45.0.4"
            or card.get("pelletModel") != model
            or (
                two_stage
                and (
                    card.get("reference") != reference
                    or card.get("sharedPassCounter", False) is not shared
                    or card.get("qualifyingPasses") != 8 - rank
                    or card.get("contactWindowSeconds") != 0.25
                )
            )
            or card.get("pelletsPerShot") != 8 - rank
            or card.get("durationSeconds") != 5
            or card.get("weakPointCritChance") != 1.5
            or card.get("nonWeakPointCritDamage") != 1.5
            or type(card.get("applied")) is not bool
        ):
            raise ValueError("霰弹·逆转的规则回执不一致。")
        values = {"pellets": 8 - rank, "enabled": card["applied"]}
        if two_stage:
            values["twoStage"] = True
        if shared:
            values["sharedPassCounter"] = True
        if not card["applied"]:
            return values
        timeline = receipt.get("benchmarkTimeline") or {}
        n = len(timeline.get("points") or ())
        series = timeline.get("triggerSeries") or ()
        for kind, field in (("chipflip-weakpoint", "chance"), ("chipflip-non-weakpoint", "damage")):
            matches = [s for s in series if s.get("kind") == kind]
            samples = matches[0].get("series") if len(matches) == 1 else None
            if (
                not n
                or not isinstance(samples, list)
                or len(samples) != n
                or any(type(v) not in (int, float) or v not in (0, 1) for v in samples)
            ):
                raise ValueError("霰弹·逆转缺少有效的触发记录。")
            values[field] = sum(samples) / n
        return values
    return None


def tick_breakdown(receipt, *, radial=False):
    """Expose only damage numbers from the verified replay, never raw response metadata."""
    timeline = receipt["benchmarkTimeline"]
    dots = timeline.get("dotByType")
    if type(dots) is not dict:
        raise ValueError("缺少异常伤害明细。")
    values = {
        "direct": timeline.get("directWindow"),
        "heat": dots.get("DT_FIRE", 0),
        "toxin": dots.get("DT_POISON", 0),
        "bleed": dots.get("DT_CINEMATIC", 0),
    }
    if radial:
        values.update(electric=dots.get("DT_ELECTRICITY", 0), gas=dots.get("DT_GAS", 0))
    if any(type(n) not in (int, float) or not 0 <= n < 1e100 for n in values.values()):
        raise ValueError("异常伤害数值无效。")
    return values


def validate_transition(receipt, request):
    """Check the opted-in assumptions in addition to the standard v3 receipt."""
    scenario = request.get("scenario") or {}
    expected = scenario.get("combatState") or {}
    state = ((receipt.get("selection") or {}).get("scenario") or {}).get("combatState") or {}
    for key, label in (
        ("measuredStatusTicks", "异常每跳"),
        ("radialStatusClock", "共享计时"),
        ("aimHeadWhileCharging", "充能时瞄头"),
    ):
        desired = expected.get(key, False)
        if type(desired) is not bool or state.get(key, False) is not desired:
            raise ValueError(f"引擎未确认{label}的计算方式。")
    if request.get("weapon") in BURSTON and request.get("fireMode") == 1:
        for key, default in TERMINAL.items():
            value = state.get(key, default)
            if isinstance(value, bool) != isinstance(default, bool) or value != expected.get(
                key, default
            ):
                raise ValueError("引擎未确认伯斯顿的末端爆炸条件。")
    if request.get("weapon") == LIZZIE:
        for key, default in BACKBEAT.items():
            if type(state.get(key)) is not type(default) or state[key] != expected.get(
                key, default
            ):
                raise ValueError("引擎未确认丽兹的反拍设置。")
        if (receipt.get("benchmarkTimeline") or {}).get("reloads") != 0:
            raise ValueError("丽兹的反拍燃料不能通过换弹恢复。")
    if scenario.get("incarnonCycle"):
        points = (receipt.get("benchmarkTimeline") or {}).get("points")
        if not points or points[0].get("form") != "base":
            raise ValueError("引擎未确认灵化循环。")
    for card in receipt.get("arcanes") or ():
        if card.get("path") == PLATED_ROUND and (
            card.get("platedRoundIncarnon") != scenario.get("platedRoundIncarnon", "reload")
            or type(card.get("canTrigger")) is not bool
        ):
            raise ValueError("引擎未确认装填规则。")


# No translated labels or array indices are used for matching. A future
# alternate attack needs a new review before it can inherit a scope notice.
_CASTS = {
    "/Lotus/Powersuits/" + name + variant: kind
    for name, kind in (("Brawler/AtlasPunchWeapon", "atlas"), ("Glass/GaraShankWeapon", "gara"))
    for variant in ("", "Prime")
}
_MESSAGES = {
    "missing": (
        "当前引擎缺少此模式的伤害数据。请换用其他武器，或在支持该模式的引擎中重新查询。",
        "目前引擎缺少此模式的傷害資料。請改用其他武器，或在支援此模式的引擎中重新查詢。",
        "This engine lacks damage data for this mode. Pick another weapon or start a new query with a compatible engine.",
    ),
    "atlas": (
        "仅估算首次施放的基础伤害（350 冲击）。不含连招倍率和技能联动。",
        "僅估算首次施放的基礎傷害（350 衝擊）。不含連招倍率和技能連動。",
        "Base cast only (350 Impact). Combo scaling and ability interactions are excluded.",
    ),
    "gara": (
        "仅估算点按的基础伤害（400 穿刺）。不含长按横扫和技能联动。",
        "僅估算輕按的基礎傷害（400 穿刺）。不含長按橫掃和技能連動。",
        "Tap cast only (400 Puncture). The held sweep and ability interactions are excluded.",
    ),
}


def is_cast(path):
    return path in _CASTS


def cast_notice(path, mode, lang, engine):
    kind = _CASTS.get(path)
    if not kind or mode != 0 or not (model := verified_model(engine)):
        return None
    blocked = model == RELEASE_FINGERPRINT
    text = _MESSAGES["missing" if blocked else kind][{"tc": 1, "en": 2}.get(lang, 0)]
    return {"blocked": blocked, "text": text}


def picker_notices(weapons, lang, engine):
    return {
        str(idx): notice
        for idx, path in enumerate(weapons)
        if (notice := cast_notice(path, 0, lang, engine))
    }
