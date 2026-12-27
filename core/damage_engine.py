# -*- coding: utf-8 -*-
"""独立伤害服务的配置、配装适配和同机运行。"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from weakref import WeakKeyDictionary
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import zipfile
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field as dataclass_field
from functools import wraps
from hashlib import sha256
from inspect import signature
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, TypedDict
from urllib.parse import urlsplit

import httpx

from . import api_client, i18n
from .game_terms import term
from .ui_messages import ui
from . import damage_calc as dc
from .cache import TTLCache
from .portable_install import (
    FINGERPRINT_FORMAT,
    SUPPORTED_RUST_PLATFORMS,
    UPSTREAM_REVISION,
    EngineIdentity,
    fetch_rust_release,
    engine_identity,
    read_bundle_manifest,
    RUST_RUNTIME,
    InstallIssue,
    current_platform,
    download_file,
    download_inputs,
    installed_runtime,
    portable_command,
    unpack,
)
from .request_queue import QueueUnavailable, RequestQueue, send_queue_position

REPO = "https://github.com/skyti1437/warframe-damage-engine"
RELEASE = "2419c5c76a83aae34428fafc5da2eee21ec16093"
DEFAULT_URL = "http://127.0.0.1:8788"
DEFAULT_PORTABLE_PORT = 8765
DAMAGE_ENGINE_NETWORK_POLICIES = ("public", "lan")
_LAN_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)
_ENGINE_RESPONSE_LIMITS = {
    "/api/health": 64 * 1024,
    "/healthz": 64 * 1024,
    "/api/catalog": 64 * 1024 * 1024,
    "/api/simulate": 4 * 1024 * 1024,
    "/api/analyze": 16 * 1024 * 1024,
    "/api/build": 16 * 1024 * 1024,
    "/api/compute/optimize": 16 * 1024 * 1024,
    "/api/trait-matrix": 16 * 1024 * 1024,
}
_ENGINE_ERROR_BYTES = 16 * 1024
_NETWORK_CLEANUP_SECONDS = 0.5
_PARSE_SLOTS = WeakKeyDictionary()
PORTABLE_FINGERPRINT = "535ed49f5a51149d"
PORTABLE_DATA = "2026.08.13.13.24"
PORTABLE_TAG = f"portable-{PORTABLE_FINGERPRINT}"
PORTABLE_SOURCE_URL = f"{REPO}/tree/{PORTABLE_TAG}"
LEGACY_PORTABLE_IDENTITY = EngineIdentity(PORTABLE_FINGERPRINT, PORTABLE_DATA)
_ACTIVE_PORTABLE_DIR = re.compile(r"portable-rust-[a-f0-9]{16}-[a-z0-9_]{8}")
NAME = "warframe-damage-engine"
SEARCH_PATH = "/api/compute/optimize"
SEARCH_META_PATH = "/api/meta"
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.-]+)?\Z")
_REVISION = re.compile(r"[0-9a-f]{40}\Z")
_TARGET_FIELDS = {
    "enemy",
    "enemy_miss",
    "faction",
    "level",
    "headshot",
    "steel_path",
    "base_armor",
    "overguard",
    "overguard_mode",
    "shield_mode",
    "combat_options",
    "fire_seconds",
    "heavy",
    "form",
    "lich_bonus",
}
_BUILD_FIELDS = {"mods", "arcanes", "stance", "notes", "conditional", "arcane_texts"}


def _subprocess_kwargs():
    if sys.platform == "win32":
        return {
            "creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        }
    return {"start_new_session": True}


class EngineError(ValueError):
    """可以显示给用户的独立引擎错误。"""

    def __init__(
        self, message: str = "", *, detail_code: str = "engine_failed", diagnostic: str = ""
    ):
        super().__init__(message)
        self.detail_code = detail_code
        self.diagnostic = diagnostic


def _installation_issue(exc: Exception) -> InstallIssue:
    if isinstance(exc, InstallIssue):
        return exc
    if isinstance(exc, EngineError):
        return InstallIssue(exc.detail_code, str(exc), diagnostic=exc.diagnostic)
    if isinstance(exc, httpx.HTTPStatusError):
        return InstallIssue("http_status", str(exc), status=exc.response.status_code)
    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
        return InstallIssue("timeout", "安装操作超时")
    if isinstance(exc, httpx.HTTPError):
        return InstallIssue("http_failed", str(exc), error_type=type(exc).__name__)
    if isinstance(exc, OSError):
        return InstallIssue("io_failed", str(exc), diagnostic=exc.strerror or "")
    return InstallIssue("invalid_data", str(exc) or type(exc).__name__)


class EngineBuildError(EngineError):
    """引擎明确拒绝该配装。"""


class EngineVersionMismatch(EngineError):
    """服务回执明确给出了不兼容的构建身份。"""


class EngineTimeout(EngineError):
    """已连接引擎，等待结果超时。"""


class EngineUnreachable(EngineError):
    """无法连接独立引擎。"""


class ScanReplayUnconfirmed(EngineError):
    """配装可见，但复算所需的形态、进化或装备还无法确认。"""


class PortableRankedEquipment(TypedDict):
    path: str
    rank: int


class PortableArcane(PortableRankedEquipment, total=False):
    stacks: int
    uptime: float


class PortableWarframeContext(TypedDict, total=False):
    """预留的战甲上下文接口（独立引擎已校验结构，待后续预算接入具体技能模型）。"""

    path: str
    abilityStrength: float
    abilityDuration: float
    abilityEfficiency: float
    abilityRange: float
    buffs: list[str | dict[str, object]]


class PortableCompanionLoadout(TypedDict, total=False):
    """预留的同伴配装接口（独立引擎已校验结构，待后续预算接入同伴 DPS 模型）。"""

    path: str
    weaponPath: str
    mods: list[str | dict[str, object]]
    bonds: list[str | dict[str, object]]


class PortableCombatState(TypedDict, total=False):
    gaugeChargingHeadshots: bool
    reinforcedBond: bool
    tenaciousBond: bool
    companion: bool
    companionPlayerStacks: bool
    incarnonMeleeActive: bool
    nearbyEnemies: int
    nearbyRadius: float
    equippedWeapons: list[str]
    emptySlots: list[Literal["primary", "secondary", "melee"]]
    punchthroughTargets: int
    frameArmor: float
    frameShield: float
    energyPool: float
    sprintMultiplier: float
    overshields: bool
    channeling: bool
    abilityUses: int
    abilityUseAt: float
    abilityUseInterval: float
    energySpent: float
    energySpendPerSecond: float
    equipFromPrimaryAt: float
    equipFromPrimaryInterval: float
    warframe: PortableWarframeContext
    companionLoadout: PortableCompanionLoadout


class PortableCombatScenario(TypedDict, total=False):
    aiming: bool
    heavyAttack: bool
    comboTier: int
    incarnonCycle: bool
    distance: float
    nearestEnemyDistance: float
    modelSpread: bool
    cloaked: bool
    triggerPolicy: Literal["emergent", "assumed_max"]
    combatState: PortableCombatState | dict[str, object]
    detonationDelaySeconds: float
    detonationBatchSize: int


class PortableEnemyEnhancements(TypedDict, total=False):
    eximus: bool
    archimedea: bool
    empowered: bool
    noOverguard: bool
    shieldOverride: float | None
    playerCount: int
    magneticStacks: int


class PortableAutoExilus(TypedDict):
    mode: Literal["auto"]


class _PortableOptions(TypedDict, total=False):
    arcanes: list[PortableArcane]
    incarnonChoices: dict[str, str]
    innateElement: str
    innateElementValue: float
    kitgunParts: list[str]
    scenario: PortableCombatScenario


class PortableBenchmarkTarget(TypedDict, total=False):
    enemy: str
    level: int
    steelPath: bool
    headshotChance: float
    windowSeconds: float
    enemyEnhancements: PortableEnemyEnhancements
    damageModel: Literal["target", "custom"]
    defenseSnapshot: dict


def validate_benchmark_target(target):
    if (
        not isinstance(target, dict)
        or target.keys() - PortableBenchmarkTarget.__optional_keys__
        or not {
            "enemy",
            "level",
            "steelPath",
            "headshotChance",
            "windowSeconds",
            "enemyEnhancements",
        }
        <= target.keys()
    ):
        raise EngineError(ui("engine.validate_benchmark_target.invalid_benchmark_target"))


class PortableAnalysisOptions(_PortableOptions, total=False):
    exilus: PortableRankedEquipment | PortableAutoExilus
    benchmarkTarget: PortableBenchmarkTarget


class PortableReplayOptions(_PortableOptions, total=False):
    exilus: PortableRankedEquipment
    stancePath: str
    slotPolarities: list[str | None]
    specialSlotPolarities: dict[str, str | None]
    armourStrip: float
    elementalArmourStrip: float
    externalBuffs: list[dict[str, object]]
    forcedProcs: dict[str, float]


def _field_error(label, message):
    return EngineError(ui("engine.validation.field_error", label=label, message=message))


def _bounded_number(value, *, low=0, high=None):
    try:
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and value >= low
            and (high is None or value <= high)
        )
    except OverflowError:
        return False


def _reject_custom_defense(values):
    if values.get("base_armor") is not None:
        raise _field_error(
            ui("engine.reject_custom_defense.base_armor"),
            ui("engine.validation.override_unsupported"),
        )
    if values.get("overguard") is not None:
        raise EngineError(
            ui("engine.reject_custom_defense.overguard_cannot_be_overridden_in_portable")
        )


def _validate_portable_context(values, *, analysis=False):
    _reject_custom_defense(values)
    if "benchmarkTarget" in values:
        validate_benchmark_target(values["benchmarkTarget"])
    scenario = values.get("scenario", {})
    if not isinstance(scenario, dict) or scenario.keys() - PortableCombatScenario.__optional_keys__:
        raise EngineError(
            ui("engine.validate_portable_context.unknown_or_malformed_combat_options")
        )
    for key, label in (
        ("aiming", ui("riven.build.aiming")),
        ("heavyAttack", ui("riven.mode.heavy")),
        ("incarnonCycle", ui("riven.mode.cycle")),
        ("cloaked", ui("engine.validate_portable_context.cloaking")),
        ("modelSpread", ui("engine.validate_portable_context.spread_modeling")),
    ):
        if key in scenario and type(scenario[key]) is not bool:
            raise _field_error(label, ui("engine.validation.boolean"))
    for key, label in (
        ("distance", ui("engine.validate_portable_context.distance")),
        ("nearestEnemyDistance", ui("engine.validate_portable_context.nearest_enemy_distance")),
        ("detonationDelaySeconds", ui("engine.validate_portable_context.detonation_delay")),
    ):
        if key in scenario and not _bounded_number(scenario[key]):
            unit = (
                ui("engine.validate_portable_context.seconds")
                if key == "detonationDelaySeconds"
                else ui("engine.validate_portable_context.meters")
            )
            raise _field_error(label, ui("engine.validation.nonnegative_value", unit=unit))
    if "detonationBatchSize" in scenario and (
        type(scenario["detonationBatchSize"]) is not int
        or not 1 <= scenario["detonationBatchSize"] <= 8
    ):
        raise EngineError(ui("engine.validate_portable_context.detonation_batch_size_must_be_an"))
    if "comboTier" in scenario and (
        type(scenario["comboTier"]) is not int or not 0 <= scenario["comboTier"] <= 11
    ):
        raise _field_error(
            ui("engine.validate_portable_context.combo_tier"), ui("engine.validation.combo_tier")
        )
    if "triggerPolicy" in scenario and scenario["triggerPolicy"] not in ("emergent", "assumed_max"):
        raise EngineError(ui("engine.validate_portable_context.invalid_trigger_policy"))
    state = scenario.get("combatState", {})
    if not isinstance(state, dict):
        raise EngineError(ui("engine.validate_portable_context.combat_state_must_be_an_object"))
    if "gaugeChargingHeadshots" in state and type(state["gaugeChargingHeadshots"]) is not bool:
        raise _field_error(
            ui("engine.validate_portable_context.weak_point_charge"),
            ui("engine.validation.boolean"),
        )
    for flag in ("reinforcedBond", "tenaciousBond", "companion", "companionPlayerStacks"):
        if flag in state and type(state[flag]) is not bool:
            raise _field_error(flag, ui("engine.validation.boolean"))
    for ctx_key in ("warframe", "companionLoadout"):
        if ctx_key in state and not isinstance(state[ctx_key], dict):
            raise EngineError(ui("engine.validate_portable_context.combat_state_must_be_an_object"))
    for key, label in (
        ("armourStrip", ui("engine.validate_portable_context.armor_strip_fraction")),
        (
            "elementalArmourStrip",
            ui("engine.validate_portable_context.elemental_armor_strip_fraction"),
        ),
        ("headshotChance", ui("engine.validate_portable_context.weak_point_hit_chance")),
    ):
        if key in values and not _bounded_number(values[key], high=1):
            raise _field_error(label, ui("engine.validation.unit_interval"))
    if "innateElementValue" in values and not _bounded_number(
        values["innateElementValue"], low=0.25, high=0.60
    ):
        raise _field_error(
            ui("engine.validate_portable_context.innate_element_value"),
            ui("engine.validation.innate_value"),
        )
    if "exilus" in values:
        exilus = values["exilus"]
        if analysis and exilus == {"mode": "auto"}:
            return
        if (
            not isinstance(exilus, dict)
            or exilus.keys() != {"path", "rank"}
            or not _ranked_equipment(exilus)
        ):
            raise EngineError(
                ui("engine.validate_portable_context.invalid_exilus_equipment_or_rank")
            )


def _ranked_equipment(item):
    return (
        isinstance(item, dict)
        and isinstance(item.get("path"), str)
        and bool(item["path"].strip())
        and type(item.get("rank")) is int
        and item["rank"] >= 0
    )


def _with_portable_options(request, options, contract):
    """合入内部已规范化字段，并保护武器、普通槽、目标和牌面等既有输入。"""
    options = {} if options is None else options
    if not isinstance(options, dict):
        raise EngineError(ui("engine.with_portable_options.engine_options_must_be_an_object"))
    _reject_custom_defense(options)
    if options.keys() - contract.__optional_keys__ or any(
        key in request and request[key] != value for key, value in options.items()
    ):
        raise EngineError(ui("riven.build.engine_options_conflict_with_the_request"))
    merged = {**request, **options}
    _validate_portable_context(merged, analysis=contract is PortableAnalysisOptions)
    if "arcanes" in merged:
        arcanes = merged["arcanes"]
        if (
            not isinstance(arcanes, list)
            or len(arcanes) > 4
            or any(
                not _ranked_equipment(row)
                or row.keys()
                - (PortableArcane.__required_keys__ | PortableArcane.__optional_keys__)
                or ("stacks" in row and (type(row["stacks"]) is not int or row["stacks"] < 0))
                or ("uptime" in row and not _bounded_number(row["uptime"], high=1))
                for row in arcanes
            )
            or len({row["path"] for row in arcanes}) != len(arcanes)
        ):
            raise EngineError(
                ui("engine.with_portable_options.invalid_arcane_equipment_rank_or_stacks")
            )
    return merged


def with_portable_analysis_options(request: dict, options: PortableAnalysisOptions | None = None):
    return _with_portable_options(request, options, PortableAnalysisOptions)


def with_portable_replay_options(request: dict, options: PortableReplayOptions | None = None):
    return _with_portable_options(request, options, PortableReplayOptions)


def with_gauge_charging_headshots(request):
    scenario = request.get("scenario") or {}
    target = request.get("benchmarkTarget", request)
    state = scenario.get("combatState") or {}
    if (
        scenario.get("incarnonCycle")
        and target.get("headshotChance", 0.0) < 1.0
        and "gaugeChargingHeadshots" not in state
    ):
        return {
            **request,
            "scenario": {**scenario, "combatState": {**state, "gaugeChargingHeadshots": True}},
        }
    return request


def with_companion_bonds(request, *, reinforced: bool = False, tenacious: bool = False):
    """在请求工况中启用已建模的同伴连结（强化连结 / 坚韧连结）。"""
    scenario = request.get("scenario") or {}
    state = dict(scenario.get("combatState") or {})
    if reinforced:
        state["reinforcedBond"] = True
    if tenacious:
        state["tenaciousBond"] = True
    if not state:
        return request
    return {**request, "scenario": {**scenario, "combatState": state}}


def with_reserved_loadout_context(
    request,
    *,
    warframe: PortableWarframeContext | None = None,
    companion_loadout: PortableCompanionLoadout | None = None,
):
    """写入预留的战甲/同伴上下文结构，便于后续版本直接接入完整联动模型。"""
    scenario = request.get("scenario") or {}
    state = dict(scenario.get("combatState") or {})
    if warframe is not None:
        if not isinstance(warframe, dict):
            raise EngineError(ui("engine.validate_portable_context.combat_state_must_be_an_object"))
        state["warframe"] = dict(warframe)
    if companion_loadout is not None:
        if not isinstance(companion_loadout, dict):
            raise EngineError(ui("engine.validate_portable_context.combat_state_must_be_an_object"))
        state["companionLoadout"] = dict(companion_loadout)
    if not state:
        return request
    return {**request, "scenario": {**scenario, "combatState": state}}


def weakpoint_target_option(tokens):
    """读取「弱点 50%」一类参数，保留用户指定的零值。"""
    for end in range(min(3, len(tokens)), 0, -1):
        label = " ".join(tokens[:end])
        if match := re.fullmatch(r"(?:弱点|weak[ -]?points?)\s*(\d+(?:\.\d+)?)\s*%", label):
            chance = float(match[1]) / 100
            if not _bounded_number(chance, high=1):
                raise EngineError(ui("engine.weakpoint_target_option.weak_point_chance_must_be"))
            return {"headshot": chance}, end
    return {}, 0


@dataclass(frozen=True)
class _PortableRemote:
    url: str
    token: str = dataclass_field(repr=False)
    network_policy: str = "public"
    config: dict | None = dataclass_field(default=None, repr=False, compare=False)

    def check(self):
        if self.config is not None and _portable_remote(self.config) != self:
            raise _policy_error("settings_changed")


@dataclass(frozen=True)
class _PortableOperation:
    service: EngineService
    port: int | _PortableRemote
    generation: int
    identity: EngineIdentity
    health_error: EngineError | None = None
    host: object = None

    def check(self):
        if isinstance(self.port, _PortableRemote) and self.host is not None:
            if _portable_remote(self.host.cfg) != self.port:
                raise _policy_error("settings_changed")
        if self.service.portable_generation != self.generation:
            raise EngineVersionMismatch(
                ui("engine.portable_health.local_standalone_engine_version_does_match")
            )

    def verified_identity(self):
        if self.health_error is not None:
            raise self.health_error
        return self.identity


_portable_operation = ContextVar("_portable_operation", default=None)


def current_portable_identity():
    operation = _portable_operation.get()
    return operation.verified_identity() if operation is not None else LEGACY_PORTABLE_IDENTITY


def _portable_receipt_identity(health):
    try:
        return engine_identity(health["engineFingerprint"], health["buildLabel"])
    except (KeyError, TypeError, ValueError):
        raise EngineVersionMismatch(
            ui("engine.portable_health.local_standalone_engine_version_does_match")
        ) from None


def portable_operation(function):
    """同一条指令及其缓存、重算和渲染共享已确认的引擎身份。"""
    parameters = signature(function)

    @wraps(function)
    async def pinned(*args, **kwargs):
        arguments = parameters.bind(*args, **kwargs).arguments
        host = arguments.get("host", arguments.get("self"))
        service = arguments.get("service", getattr(host, "damage_engine", None))
        if "port" in arguments:
            port = arguments["port"]
        else:
            cfg = getattr(host, "cfg", None)
            port = portable_endpoint(cfg, service) if engine_ready(cfg, service) else 0
        if not port or not isinstance(service, EngineService):
            return await function(*args, **kwargs)
        current = _portable_operation.get()
        if current is not None and current.service is service and current.port == port:
            current.check()
            return await function(*args, **kwargs)
        remote = isinstance(port, _PortableRemote)
        async with service.lock:
            generation = service.portable_generation
            identity = service.portable_identity
            managed = not remote and service.portable_installed()
            if not managed and not remote and port in service._external_portable_identities:
                identity = service._external_portable_identities[port]
        health_error = None
        if not managed:
            try:
                health = await service.external_portable_health(port)
                identity = _portable_receipt_identity(health)
                if not remote and service.portable_generation == generation:
                    service._external_portable_identities[port] = identity
            except EngineError as exc:
                if remote:
                    health_error = exc
        operation = _PortableOperation(
            service,
            port,
            generation,
            identity,
            health_error,
            host if hasattr(host, "cfg") else None,
        )
        token = _portable_operation.set(operation)
        try:
            operation.check()
            result = await function(*args, **kwargs)
            operation.check()
            return result
        finally:
            _portable_operation.reset(token)

    return pinned


def portable_replay_fingerprint(request: dict) -> str:
    """给同引擎同配装的离线对照生成跨主机身份，包含所有已传装备和战斗参数。"""
    identity = json.dumps(
        [current_portable_identity().fingerprint, request], sort_keys=True, allow_nan=False
    )
    return sha256(identity.encode()).hexdigest()


def target_enhancements(spec) -> PortableEnemyEnhancements:
    _reject_custom_defense(spec)
    enhancements = {"eximus": False, "noOverguard": spec.get("overguard_mode") != "on"}
    shield = dc.target_shield_override(
        spec.get("enemy", dc.find_enemy_exact(dc.DEFAULT_ENEMY)), spec.get("shield_mode")
    )
    if shield is not None:
        enhancements["shieldOverride"] = shield
    return enhancements


def portable_target_fields(enemy, spec):
    return {
        "enemy": enemy,
        "level": spec["level"],
        "steelPath": spec["steel_path"],
        "headshotChance": float(spec["headshot"]),
        "windowSeconds": spec["fire_seconds"],
        "enemyEnhancements": target_enhancements(spec),
    }


def portable_target_enemy(spec, enemies):
    if enemy := spec.get("enemy"):
        paths = enemies.get(enemy["name"], ())
        if len(paths) == 1:
            return paths[0], {}
        raise EngineError(ui("engine.portable_target_enemy.enemy_cannot_be_matched_exactly"))

    target, _ = _target(spec)
    stats = target["stats"]
    faction = {
        "kuva_grineer": "RK_GRINEER_KUVA_FACTION",
        "the_murmur": "RK_MITW_FACTION",
        "scaldra": "RK_LASRIA_FACTION",
        "techrot": "RK_PROTOINFESTED_FACTION",
    }.get(target["faction"], f"RK_{target['faction'].upper()}_FACTION")
    return "__custom_enemy__", {
        "damageModel": "custom",
        "defenseSnapshot": {
            "health": stats["health"],
            "armour": stats["armor"],
            "shield": stats["shield"],
            "baseLevel": stats["base_level"],
            "healthType": "RK_HEALTH",
            "armourType": "RK_ARMOR",
            "shieldType": "RK_SHIELD",
            "factionResistance": faction,
        },
    }


def portable_defense_labels(enemy, enhancements):
    return dc.defense_labels(
        enemy, enhancements.get("noOverguard", True), enhancements.get("shieldOverride")
    )


def portable_damage_request(
    source: str,
    enemy: str,
    mods: list[dict],
    spec: dict,
    *,
    fire_mode: int = 0,
    enemy_enhancements: PortableEnemyEnhancements | None = None,
    options: PortableReplayOptions | None = None,
):
    _reject_custom_defense(spec)
    if type(spec["level"]) is not int or spec["level"] < 0:
        raise _field_error(
            ui("engine.portable_damage_request.enemy_level"),
            ui("engine.validation.nonnegative_integer"),
        )
    if type(spec["steel_path"]) is not bool:
        raise _field_error(ui("steel_path.title"), ui("engine.validation.boolean"))
    if not isinstance(spec["headshot"], bool) and not _bounded_number(spec["headshot"], high=1):
        raise _field_error(
            ui("engine.validate_portable_context.weak_point_hit_chance"),
            ui("engine.validation.unit_interval"),
        )
    if not _bounded_number(spec["fire_seconds"], low=0.1, high=600):
        raise _field_error(
            ui("engine.portable_damage_request.combat_window"),
            ui("engine.validation.seconds_range"),
        )
    if type(fire_mode) is not int or fire_mode < 0:
        raise EngineError(ui("engine.portable_damage_request.invalid_fire_mode_index"))
    manual = combat_replay_options(spec.get("combat_options") or {})
    if options and "scenario" in manual and isinstance(options.get("scenario"), dict):
        scenario = manual.pop("scenario")
        if any(
            key in scenario and scenario[key] != value for key, value in options["scenario"].items()
        ):
            raise EngineError(ui("engine.portable_damage_request.conflicting_combat_options"))
        manual["scenario"] = {**scenario, **options["scenario"]}
        options = {key: value for key, value in options.items() if key != "scenario"}
    target = portable_target_fields(enemy, spec)
    if enemy_enhancements is not None:
        target["enemyEnhancements"].update(enemy_enhancements)
    request = with_portable_replay_options(
        {
            "weapon": source,
            "fireMode": fire_mode,
            **target,
            "damageModel": "target",
            "metric": "windowedDps",
            "mods": mods,
            **manual,
        },
        options,
    )
    return with_gauge_charging_headshots(request)


def combat_replay_options(fields):
    fields = dict(fields)
    if "weaponAiming" in fields:
        # 工况在独立引擎的公开请求中使用 scenario.aiming。
        fields["aiming"] = fields.pop("weaponAiming")
    options = {}
    for key in ("armourStrip", "elementalArmourStrip"):
        if key in fields:
            options[key] = fields.pop(key)
    if fields:
        options["scenario"] = fields
    return options


def replay_scenario(result):
    return {
        key: value
        for key, value in (result or {}).items()
        if key in PortableCombatScenario.__optional_keys__ and value is not None
    }


def install_hint() -> str:
    return ui("engine.install_hint")


def portable_port(cfg) -> int:
    value = (cfg or {}).get("damage_engine_portable_port", 0)
    return value if type(value) is int and 0 < value < 65536 else 0


def _portable_remote(cfg):
    value = (cfg or {}).get("damage_engine_url")
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    token = cfg.get("damage_engine_token", "")
    ok, reason = validate_damage_engine_network_config(
        value, token, cfg.get("damage_engine_network_policy")
    )
    if not ok:
        raise _policy_error(reason)
    url = engine_url(value)
    if url == DEFAULT_URL:
        return None
    return _PortableRemote(
        url,
        token,
        normalize_damage_engine_network_policy(cfg.get("damage_engine_network_policy")),
        cfg,
    )


def _portable_local_ready(service) -> bool:
    ready = getattr(service, "portable_ready", None)
    return bool(ready and ready())


def portable_install_port(cfg, service=None) -> int:
    return portable_port(cfg) or (DEFAULT_PORTABLE_PORT if _portable_local_ready(service) else 0)


def portable_endpoint(cfg, service=None):
    return _portable_remote(cfg) or portable_install_port(cfg, service)


def engine_ready(cfg, service=None) -> bool:
    try:
        return bool(_portable_remote(cfg) or _portable_local_ready(service))
    except EngineError:
        return False


def portable_endpoint_key(port):
    if isinstance(port, _PortableRemote):
        return sha256(json.dumps([port.url, port.token, port.network_policy]).encode()).hexdigest()
    return port


def portable_diagnostic(port, detail):
    text = str(detail or "")
    if isinstance(port, _PortableRemote) and port.token:
        text = text.replace(port.token, "…")
    return " ".join(text.split())[:120]


async def portable_request(port, path, body=None, *, timeout=12.0):
    operation = _portable_operation.get()
    if operation is not None and operation.port != port:
        operation = None
    if operation is not None:
        operation.check()
        identity = operation.verified_identity()
    result = await _portable_http(port, path, body, timeout=timeout)
    if operation is not None:
        operation.check()
        if path != "/api/health" and any(
            result.get(key) not in (None, "", value) for key, value in identity.fields().items()
        ):
            raise EngineVersionMismatch(
                ui("engine.portable_health.local_standalone_engine_version_does_match")
            )
    return result


def normalize_damage_engine_network_policy(value) -> str:
    return value if value in DAMAGE_ENGINE_NETWORK_POLICIES else "public"


def _ip_scope(host):
    if "%" in host:
        return "restricted"
    if host.rstrip(".").lower() == "localhost":
        return "loopback"
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return "hostname"
    if addr.is_loopback:
        return "loopback"
    addr = getattr(addr, "ipv4_mapped", None) or addr
    if any(addr in network for network in _LAN_NETWORKS):
        return "lan"
    return "public" if api_client.public_ip_address(str(addr)) else "restricted"


def validate_damage_engine_network_config(
    url: str, token: str = "", network_policy: str = "public"
) -> tuple[bool, str]:
    """同步校验面板合并后的配置，返回稳定原因码。域名的全部答案在每次建连前校验。"""
    if not isinstance(url, str):
        return False, "engine_url"
    try:
        target = httpx.URL(engine_url(url or DEFAULT_URL))
    except EngineError:
        return False, "engine_url"
    if not isinstance(token, str) or any(not 33 <= ord(ch) <= 126 for ch in token):
        return False, "token_ascii"
    scope = _ip_scope(target.host)
    if scope == "loopback":
        return True, ""
    if target.scheme != "https" and token:
        return False, "engine_token_requires_https"
    lan = normalize_damage_engine_network_policy(network_policy) == "lan"
    if scope == "restricted" or (scope == "lan" and not lan):
        return False, "engine_address_restricted"
    if target.scheme != "https" and (not lan or scope == "public"):
        return False, "engine_https_required"
    return True, ""


def _policy_error(reason):
    hints = {
        "engine_token_requires_https": (
            "非回环引擎使用令牌时必须配置 HTTPS",
            "A non-loopback engine with a token requires HTTPS",
        ),
        "engine_address_restricted": (
            "引擎地址不符合已配置的网络策略，请检查地址和 DNS",
            "Check the engine address and DNS against the configured network policy",
        ),
        "engine_https_required": (
            "请为公网引擎配置 HTTPS，内网 HTTP 需要显式启用 LAN 策略",
            "Use HTTPS for a public engine, or enable the LAN policy for internal HTTP",
        ),
        "token_ascii": (
            "引擎令牌只接受可见 ASCII 字符",
            "Use visible ASCII characters for the engine token",
        ),
    }
    if reason in hints:
        message = hints[reason][1 if i18n.is_en() else 0]
    elif reason == "settings_changed":
        message = ui("engine.ensure_portable.full_simulation_settings_have_changed")
    else:
        message = ui("engine.engine_url.use_valid_http_or_https_service")
    return EngineError(message, detail_code=reason)


async def _resolve_lan_engine(url):
    target = httpx.URL(url)
    if _ip_scope(target.host) == "hostname":
        try:
            rows = await asyncio.get_running_loop().getaddrinfo(
                target.raw_host.decode("ascii"),
                target.port or (443 if target.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except (OSError, UnicodeError, ValueError):
            return "引擎域名解析失败", ()
        ips = tuple(dict.fromkeys(row[4][0] for row in rows))
    else:
        ips = (target.host,)
    scopes = {_ip_scope(ip) for ip in ips}
    if scopes == {"lan"} or (scopes == {"public"} and target.scheme == "https"):
        return "", ips
    return "引擎地址不符合 LAN 策略", ()


class _EngineResponse(httpx.Response):
    """保留 HTTP 状态及原始内容，并让普通 json() 调用复用限时解析结果。"""

    def json(self, **kwargs):
        if kwargs:
            return super().json(**kwargs)
        if hasattr(self, "_parsed"):
            return self._parsed
        raise ValueError("引擎响应不是有效 JSON")


async def _parse_engine_body(body):
    if len(body) < 256 * 1024:
        return json.loads(body)
    loop = asyncio.get_running_loop()
    slots = _PARSE_SLOTS.setdefault(loop, asyncio.Semaphore(2))
    await slots.acquire()

    def finished(task):
        slots.release()
        if not task.cancelled():
            task.exception()

    task = asyncio.create_task(asyncio.to_thread(json.loads, body))
    task.add_done_callback(finished)
    return await asyncio.shield(task)


async def _engine_response(endpoint, path, body, timeout):
    deadline = time.monotonic() + timeout
    endpoint.check()
    operation = _portable_operation.get()
    if operation is not None:
        operation.check()
    base, token, policy = endpoint.url, endpoint.token, endpoint.network_policy
    ok, reason = validate_damage_engine_network_config(base, token, policy)
    if not ok:
        raise _policy_error(reason)
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        raise _policy_error("engine_url")
    target = httpx.URL(engine_url(base) + path)
    local = _ip_scope(target.host) == "loopback"
    headers = {"Accept-Encoding": "identity"}
    options = {}
    if local:
        if target.host.lower().rstrip(".") == "localhost":
            target = target.copy_with(host="127.0.0.1")
        if token:
            headers["Authorization"] = "Bearer " + token
    else:

        async def resolve(url):
            resolver = _resolve_lan_engine if policy == "lan" else api_client.resolve_public_url
            result = await resolver(url)
            endpoint.check()
            if operation is not None:
                operation.check()
            return result

        options["transport"] = api_client.public_url_transport(
            proxy="",
            resolver=resolve,
            bearer_token=token,
        )

    opened = []

    async def exchange():
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=False, trust_env=False, **options
        ) as client:
            async with client.stream(
                "GET" if body is None else "POST", target, headers=headers, json=body
            ) as response:
                opened.append(response)
                limit = (
                    _ENGINE_RESPONSE_LIMITS.get(path, 4 * 1024 * 1024)
                    if response.is_success
                    else _ENGINE_ERROR_BYTES
                )
                raw = (
                    b""
                    if response.status_code == 401
                    or (
                        response.status_code == 404
                        and path in {SEARCH_PATH, SEARCH_META_PATH, "/api/trait-matrix"}
                    )
                    else bytes(await api_client.read_limited_body(response, limit))
                )
                reply = _EngineResponse(
                    response.status_code,
                    content=raw,
                    headers=response.headers if raw else {},
                    request=response.request,
                )
                if raw:
                    try:
                        reply._parsed = await _parse_engine_body(raw)
                    except (ValueError, RecursionError):
                        pass
                if time.monotonic() >= deadline:
                    raise asyncio.TimeoutError
                return reply

    try:
        return await _finish_compute(
            exchange(), timeout=max(0, deadline - time.monotonic()), opened=opened
        )
    except api_client.PublicURLRejected:
        raise _policy_error("engine_address_restricted") from None
    except api_client._JSONResponseRejected:
        raise EngineError(
            "伤害引擎响应长度或编码无效", detail_code="engine_response_invalid"
        ) from None


async def portable_response(port, path, body=None, *, timeout=12.0):
    if isinstance(port, _PortableRemote):
        endpoint = port
    elif type(port) is int and 0 < port < 65536:
        endpoint = _PortableRemote(str(httpx.URL(DEFAULT_URL).copy_with(port=port)), "")
    else:
        raise EngineError(ui("engine.portable_request.check_standalone_engine_port"))
    try:
        return await _engine_response(endpoint, path, body, timeout)
    except EngineError:
        raise
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise EngineUnreachable(
            ui("riven.build.the_standalone_engine_is_offline_or_unreachable")
        ) from None
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise EngineTimeout(
            ui("engine.portable_request.request_timed_out_first_calculation_can")
        ) from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise EngineError(
            ui("riven.build.the_standalone_engine_returned_an_invalid_response")
        ) from None


async def _portable_http(port, path, body, *, timeout):
    response = await portable_response(port, path, body, timeout=timeout)
    if response.status_code == 401:
        raise EngineError(
            ui("engine.request.simulation_service_rejected_token"),
            detail_code="request_token_rejected",
        )
    try:
        result = response.json()
    except ValueError:
        raise EngineError(
            ui("riven.build.the_standalone_engine_returned_an_invalid_response")
        ) from None
    if not response.is_success or not isinstance(result, dict):
        error = result.get("error") if isinstance(result, dict) else None
        detail = portable_diagnostic(port, error.get("message") if isinstance(error, dict) else "")
        message = ui("engine.portable_request.loadout_could_be_calculated")
        if detail and not i18n.uses_tc_pack():
            message = f"{message} · {detail}"
        raise EngineBuildError(message)
    return result


def find_catalog_weapon(catalog, weapon):
    if row := catalog.get(weapon.get("uniqueName")):
        return row
    matches = [row for row in catalog.values() if row.get("nameEn") == weapon.get("name")]
    return matches[0] if len(matches) == 1 else None


def _equipment_match(item, names):
    path = item.get("_source_unique_name")
    if path:
        for rows in names.values():
            for row in rows:
                if row["path"] == path:
                    return row
    matches = names.get(item["name"], ())
    return matches[0] if len(matches) == 1 else None


def catalog_equipment(item, names, label):
    row = _equipment_match(item, names)
    rank = item.get("rank", item.get("max_rank"))
    if row and _ranked_equipment({"path": row["path"], "rank": rank}) and rank <= row["maxRank"]:
        return {"path": row["path"], "rank": rank}
    name = dc._zh_or_name(item)
    raise EngineError(
        ui("engine.catalog_equipment.engine_catalog_cannot_confirm_at_rank", label=label, name=name)
    )


def _fixed_inputs(weapon, spec, overrides, equipment):
    scanned = overrides is not None and "loadout_slots" in spec
    _reject_custom_defense(spec)
    checked_overrides = (
        {k: v for k, v in overrides.items() if k not in {"evo_keys", "form_word"}}
        if scanned
        else overrides
    )
    check_options(spec, checked_overrides, portable=True, weapon=weapon)
    melee = weapon.get("category") == "Melee"
    if (
        weapon.get("_panel_derived")
        or (scanned and melee)
        or weapon["name"].startswith(("Kuva ", "Tenet ", "Coda "))
        or spec.get("form") not in {None, "keep", "base", "incarnon", "alt_fire"}
        or (
            (
                spec.get("stance")
                or spec.get("heavy")
                or spec.get("combo_hits")
                or "comboTier" in (spec.get("combat_options") or {})
            )
            and not melee
        )
        or spec.get("deployment")
        or spec.get("lich_bonus")
        or spec.get("errors")
        or spec.get("enemy_miss")
    ):
        raise EngineError(ui("engine.fixed_inputs.these_items_or_fight_options_outside"))

    if overrides is not None:
        slots = spec.get("confirmed_replay_slots")
        if slots is None:
            raise EngineError(ui("engine.fixed_inputs.fixed_replay_requires_confirmed_slots_ranks"))
        items = slots
    else:
        items = enumerate(spec["mods"])
    mods, options = [], {}
    for slot, mod in items:
        if overrides is None and mod.get("compat") == "Stance":
            stance = _equipment_match(mod, equipment.get("stances", {}))
            if not stance or "stancePath" in options:
                raise EngineError(ui("engine.fixed_inputs.specify_single_supported_stance"))
            options["stancePath"] = stance["path"]
            continue
        if overrides is None and _equipment_match(mod, equipment.get("utilityMods", {})):
            if "exilus" in options:
                raise EngineError(ui("engine.fixed_inputs.use_at_most_one_exilus_mod"))
            options["exilus"] = catalog_equipment(
                mod, equipment["utilityMods"], ui("riven.recommend.exilus_mod")
            )
            continue
        path = mod.get("_source_unique_name")
        rank = mod.get("rank")
        if rank is None and overrides is None:
            rank = mod.get("max_rank")
        if not path:
            # 部分随包条目有精确身份和容量数据，但缺 DE 路径。只接收目录中唯一同身份条目。
            matched = {
                row["path"]
                for row in equipment.get("manualMods", {}).get(mod["name"], ())
                if row.get("baseDrain") == mod["base_drain"]
                and row.get("maxRank") == mod["max_rank"]
                and row.get("polarity") == _REPLAY_POLARITIES.get(mod.get("polarity"))
            }
            if len(matched) == 1:
                path = matched.pop()
        if not path or type(rank) is not int or not 0 <= rank <= mod["max_rank"]:
            raise EngineError(ui("engine.fixed_inputs.mod_identity_or_rank_is_unconfirmed"))
        mods.append({"slot": len(mods) if overrides is None else slot, "path": path, "rank": rank})
    if len(mods) > 8 or len({row["path"] for row in mods}) != len(mods):
        raise EngineError(ui("engine.fixed_inputs.use_up_to_eight_distinct_regular"))
    if overrides is None:
        if spec.get("arcanes"):
            options["arcanes"] = [
                catalog_equipment(arc, equipment.get("arcanes", {}), ui("rank.category_arcane"))
                for arc in spec["arcanes"]
            ]
        scenario = {}
        if spec.get("heavy"):
            scenario["heavyAttack"] = True
        if spec.get("combo_hits"):
            if "comboTier" in (spec.get("combat_options") or {}):
                raise EngineError(ui("engine.fixed_inputs.specify_either_combo_hits_or_combo"))
            tier, _ = dc.combo_multiplier(spec["combo_hits"])
            scenario["comboTier"] = int(tier) - 1
        if scenario:
            options["scenario"] = scenario
    return mods, options


async def portable_catalog(service, port, *, include_unavailable=False):
    if include_unavailable:
        weapons, enemies, _ = await _portable_catalog(service, port, include_unavailable=True)
    else:
        weapons, enemies, _ = await _portable_catalog(service, port)
    return weapons, enemies


@portable_operation
async def _portable_catalog(service, port, *, include_unavailable=False):
    async def fetch():
        result = await portable_request(port, "/api/catalog", timeout=8)
        if (
            result.get("buildLabel") != current_portable_identity().data_version
            or result.get("schemaVersion") != 3
        ):
            raise EngineVersionMismatch(
                ui("engine.fetch.local_standalone_engine_data_version_does")
            )
        catalog = {row["path"]: row for row in result["weapons"]}
        fields = (
            "path",
            "nameEn",
            "nameZh",
            "weaponType",
            "fireModes",
            "polarities",
            "incarnon",
            "available",
            "buildAvailable",
            "analysisAvailable",
            "compatTags",
            "ancestry",
        )
        # 目录也会导出镜像敌人的同名武器，玩家输入应命中它继承的原武器。
        weapons = {
            path: {key: row[key] for key in fields if key in row}
            for path, row in catalog.items()
            if not (
                "doppelganger" in row.get("nameInternal", "").casefold()
                and any(
                    parent != path and catalog.get(parent, {}).get("nameEn") == row["nameEn"]
                    for parent in row.get("ancestry", ())
                )
            )
        }
        enemies = {}
        for row in result["enemies"]:
            if row.get("complete") and row.get("scalingSupported"):
                enemies.setdefault(row["nameEn"], []).append(row["path"])
        riven_stats = {
            kind: {stat["code"]: stat for stat in stats}
            for kind, stats in result.get("statsByType", {}).items()
        }
        for path, row in weapons.items():
            stats = riven_stats.get(catalog[path].get("rivenType"), {})
            row["referenceRivenBases"] = {
                stat["code"]: stat["baseValue"]
                for stat in stats.values()
                if stat.get("canPositive") and stat.get("code") in ("0", "1", "2")
            }
            if stats and row.get("weaponType") != "companion":
                row["rivenStats"] = stats
        equipment = {"utilityMods": {}, "arcanes": {}, "manualMods": {}, "stances": {}}
        for kind, names in equipment.items():
            for row in result.get(kind, ()):
                if row.get("nameEn") and row.get("path"):
                    names.setdefault(row["nameEn"], []).append(
                        {
                            key: row[key]
                            for key in (
                                "path",
                                "nameZh",
                                "maxRank",
                                "baseDrain",
                                "drain",
                                "polarity",
                                "compatibility",
                                "compatibilityTags",
                                "incompatibilityTags",
                                "modFamily",
                            )
                            if key in row
                        }
                    )
        return weapons, enemies, equipment

    weapons, enemies, equipment = await service.portable_catalog.get_or_fetch(
        portable_replay_fingerprint({"port": portable_endpoint_key(port)}), 600, fetch
    )
    if not include_unavailable:
        weapons = {
            path: row
            for path, row in weapons.items()
            if row.get("available") and row.get("buildAvailable")
        }
    return weapons, enemies, equipment


_REPLAY_POLARITIES = {
    "madurai": "AP_ATTACK",
    "naramon": "AP_TACTIC",
    "vazarin": "AP_DEFENSE",
    "zenurik": "AP_POWER",
    "unairu": "AP_WARD",
    "penjaga": "AP_PRECEPT",
    "umbra": "AP_UMBRA",
}


def _scan_slot_polarity(drain, raw, polarity):
    """容量相同即可复现；红槽的实际极性无法仅由容量唯一确定。"""
    if drain == raw:
        return "AP_UNIVERSAL", drain
    if polarity and drain == math.ceil(raw / 2):
        return polarity, drain
    if polarity and drain == int(raw * 1.25 + 0.5):
        mismatch = "AP_ATTACK" if polarity != "AP_ATTACK" else "AP_DEFENSE"
        # 截图红槽按最近整数显示，当前上游按向上取整校验容量。
        return mismatch, math.ceil(raw * 1.25)
    raise ScanReplayUnconfirmed(
        ui("engine.scan_slot_polarity.screenshot_capacity_disagrees_engine_catalog")
    )


def _scan_replay_equipment(spec, equipment):
    from . import loadout_ocr

    polarities = ["AP_UNIVERSAL"] * 8
    drains = {}
    for index, mod in spec["confirmed_replay_slots"]:
        raw = mod["base_drain"] + mod["rank"]
        drain = mod["scan_drain"]
        polarities[index], drains[index] = _scan_slot_polarity(
            drain, raw, _REPLAY_POLARITIES.get(mod.get("polarity"))
        )
    request: PortableReplayOptions = {"slotPolarities": polarities}
    for slot in spec["loadout_slots"]:
        kind = slot["kind"]
        if kind not in {"exilus", "arcane"} or slot["state"] != "installed":
            continue
        if type(slot.get("rank")) is not int or slot["rank"] < 0:
            raise ScanReplayUnconfirmed(
                ui("engine.scan_replay_equipment.exilus_or_arcane_rank_needs_confirmation")
            )
        if kind == "exilus":
            name = slot.get("mod_name")
            rows = equipment.get("utilityMods", {}).get(name, ())
        else:
            arc = dc.find_arcane(slot["name"])
            name = (arc or {}).get("name")
            rows = equipment.get("arcanes", {}).get(name, ())
        if len(rows) != 1 or slot["rank"] > rows[0]["maxRank"]:
            raise ScanReplayUnconfirmed(
                ui(
                    "engine.scan_replay_equipment.engine_catalog_could_confirm_at_rank",
                    name=(
                        loadout_ocr._slot_name(slot)
                        if i18n.uses_tc_pack()
                        else (slot["name"] if i18n.current_lang() == "zh" else name or slot["name"])
                    ),
                )
            )
        row = rows[0]
        selected = {"path": row["path"], "rank": slot["rank"]}
        if kind == "arcane":
            request["arcanes"] = [selected]
        else:
            request["exilus"] = selected
            raw = row["drain"] - row["maxRank"] + slot["rank"]
            polarity, drains[8] = _scan_slot_polarity(slot["drain"], raw, row.get("polarity"))
            request["specialSlotPolarities"] = {"exilus": polarity}
    return request, drains


_SCAN_PANEL_FIELDS = {
    "crit_chance": ("critChance", 100, 0.6),
    "crit_damage": ("critMultiplier", 1, 0.06),
    "status_chance": ("statusChance", 100, 0.6),
    "attack_speed": ("fireRate", 1, 0.06),
    "magazine": ("magazine", 1, 0.49),
    "reload": ("reloadTime", 1, 0.06),
}


def _matches_scan_panel(observed, stats):
    # 面板总伤和多重可能混有显示乘区与镀层的预计算层数。先核对独立可见属性，
    # 逐系伤害用占比核对构成，保留差异作诊断而不把它当成额外增益注入。
    scalars = [(key, *data) for key, data in _SCAN_PANEL_FIELDS.items() if key in observed]
    if len(scalars) < 2:
        return False
    for key, engine_key, multiplier, tolerance in scalars:
        value = stats.get(engine_key)
        if type(value) not in (int, float) or not math.isfinite(value):
            return False
        if abs(value * multiplier - observed[key]) > tolerance:
            return False
    # 0 值分项不提供组成证据，且部分模式只有一种有效伤害。
    rows = {key: value for key, value in observed.get("damage_types", {}).items() if value > 0}
    if not rows:
        return True
    damage = {}
    for key, value in (stats.get("damageTypes") or {}).items():
        if value > 0:
            name = key.removeprefix("DT_").lower()
            name = _PANEL_TYPE_ALIASES.get(name, name)
            damage[name] = damage.get(name, 0) + value
    if not rows.keys() <= damage.keys():
        return False
    # 截图可裁掉下方若干伤害行，只比较双方均有的分项比例。
    seen_total = sum(rows.values())
    engine_total = sum(damage[k] for k in rows)
    return math.isclose(seen_total, engine_total, rel_tol=0.12) and all(
        abs(seen / seen_total - damage[key] / engine_total) <= 0.025 for key, seen in rows.items()
    )


def _scan_mode_label(row):
    if i18n.uses_tc_pack():
        from .riven_rating import mode_label

        if row.get("isIncarnonForm"):
            return mode_label("incarnon")
        if row.get("isAlternateFire"):
            return mode_label("alternate")
        if row["index"] == 0:
            return mode_label("base")
    if row.get("isIncarnonForm"):
        return ui("riven.mode.incarnon")
    if row.get("isAlternateFire"):
        return ui("engine.scan_mode_label.alternate_fire")
    if row["index"] == 0:
        return ui("engine.scan_mode_label.primary_fire")
    return ui("engine.scan_mode_label.mode", value_1=row["index"] + 1)


def _scan_mode_matches(mode, form):
    if form == "incarnon":
        return mode.get("isIncarnonForm")
    if form == "alt_fire":
        return mode.get("isAlternateFire") and not mode.get("isIncarnonForm")
    if form == "base":
        return mode["index"] == 0 and not (
            mode.get("isIncarnonForm") or mode.get("isAlternateFire")
        )
    return True


_SCAN_SECTION_FORMS = {
    "primary_fire": "base",
    "secondary_fire": "alt_fire",
    "incarnon": "incarnon",
}


def _scan_context_candidates(catalog_weapon, spec):
    modes = [m for m in catalog_weapon.get("fireModes", ()) if m.get("available")]
    tiers = {
        f"tier{tier['tier']}": [option["id"] for option in tier["options"]]
        for tier in catalog_weapon.get("incarnon", ())
        if tier.get("selectable")
    }
    explicit = {}
    for code in spec.get("evo_keys") or spec.get("scan_evolutions") or ():
        key = f"tier{code.split('-', 1)[0]}"
        if key in explicit or code not in tiers.get(key, ()):
            raise ScanReplayUnconfirmed(
                ui("engine.scan_context_candidates.evolution_code_is_invalid_or_repeated")
            )
        explicit[key] = code
    alternatives = [
        ([explicit[key]] if key in explicit else options) for key, options in tiers.items()
    ]
    return modes, tiers, explicit, alternatives


def _scan_context_message(matches, modes, tiers, catalog_weapon, *, few_reads=False):
    if matches:
        modes_used = {mode["index"]: mode for mode, _ in matches}
        fixed = [
            values.pop()
            for key in tiers
            if len(values := {route[key] for _, route in matches}) == 1
        ]
        confirmed = (
            [_scan_mode_label(next(iter(modes_used.values())))] if len(modes_used) == 1 else []
        )
        options = {
            option["id"]: option
            for tier in catalog_weapon.get("incarnon", ())
            for option in tier["options"]
        }
        for code in fixed:
            if i18n.uses_tc_pack():
                path = catalog_weapon.get("path")
                label = term(f"{path}/evolution/{code}", "name").text if path else ""
            else:
                label = options.get(code, {}).get(
                    "label" if i18n.current_lang() == "zh" else "labelEn"
                )
            confirmed.append(f"{code} {label}" if label and label != code else code)
        if confirmed:
            line = ui(
                "engine.scan_context_message.panel_matches_other_choices_need_confirmation",
                value_1=ui("common.list_separator").join(confirmed),
            )
        else:
            line = ui("engine.scan_context_message.several_modes_or_evolution_routes_match")
    elif few_reads:
        line = ui("engine.scan_context_message.too_few_usable_panel_stats_to")
    else:
        line = ui("engine.scan_context_message.panel_stats_disagree_engine_candidates")
    samples = matches[0][1] if matches else {key: values[0] for key, values in tiers.items()}
    if samples:
        example = " ".join(dc.evolution_command(code) for code in samples.values())
        example_mode = matches[0][0] if matches else modes[0]
        if example_mode.get("isIncarnonForm"):
            form = "incarnon"
        elif example_mode.get("isAlternateFire"):
            form = "alt_fire"
        else:
            form = "base"
        line += ui(
            "engine.scan_context_message.verifying_your_choices_use_scandamage",
            mode=" " + dc.form_command(form),
            example=example,
        )
    elif len(modes) != 1:
        line += ui("engine.scan_context_message.specify_base_form_alt_fire_or")
    return ScanReplayUnconfirmed(line)


async def _resolve_scan_context(service, port, request, catalog_weapon, spec):
    modes, tiers, explicit, alternatives = _scan_context_candidates(catalog_weapon, spec)
    requested_modes = [m for m in modes if _scan_mode_matches(m, spec.get("form"))]
    if not requested_modes:
        raise ScanReplayUnconfirmed(
            ui("engine.resolve_scan_context.selected_fire_mode_is_unavailable")
        )
    if len(explicit) == len(tiers) and len(requested_modes) == 1:
        return (
            requested_modes[0],
            explicit,
            "explicit" if explicit or spec.get("form") != "keep" else "single_mode",
        )
    panel = spec.get("scan_panel") or {}
    if sum(key in panel for key in _SCAN_PANEL_FIELDS) < 2:
        raise _scan_context_message([], modes, tiers, catalog_weapon, few_reads=True)
    observed_form = _SCAN_SECTION_FORMS.get(panel.get("_section"))
    panel_modes = [mode for mode in modes if _scan_mode_matches(mode, observed_form)]
    additional = []
    for section in panel.get("_sections") or ():
        form = _SCAN_SECTION_FORMS.get(section.get("_section"))
        section_modes = [mode for mode in modes if form and _scan_mode_matches(mode, form)]
        if len(section_modes) == 1 and sum(key in section for key in _SCAN_PANEL_FIELDS) >= 2:
            additional.append((section_modes[0]["index"], section))
    if not panel_modes:
        raise _scan_context_message([], modes, tiers, catalog_weapon)
    observed_indices = {mode["index"] for mode in panel_modes} | {i for i, _ in additional}
    probe_modes = [mode for mode in modes if mode["index"] in observed_indices]
    if len(probe_modes) * math.prod(map(len, alternatives)) > 48:
        raise ScanReplayUnconfirmed(
            ui("engine.resolve_scan_context.specify_your_evolutions_to_narrow_candidate")
        )
    probe = {
        **request,
        "damageModel": "panel",
        "metric": "shotDamage",
        **portable_target_fields(dc.DEFAULT_ENEMY_PATH, dc.default_target()),
        "scenario": {
            key: value for key, value in request.get("scenario", {}).items() if key != "aiming"
        },
    }
    probe.pop("defenseSnapshot", None)
    if "arcanes" in probe:
        probe["arcanes"] = [{**arc, "stacks": 0} for arc in probe["arcanes"]]
    key = portable_replay_fingerprint(
        {"scan": [portable_endpoint_key(port), probe, panel, modes, alternatives]}
    )

    async def fetch():
        matches = []
        section_routes = [[] for _ in additional]
        deadline = asyncio.get_running_loop().time() + 16
        for choices in product(*alternatives):
            route = dict(zip(tiers, choices))
            for mode in probe_modes:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise ScanReplayUnconfirmed(
                        ui("engine.fetch.panel_matching_timed_out_specify_your")
                    )
                try:
                    result = await _finish_compute(
                        portable_request(
                            port,
                            "/api/simulate",
                            {**probe, "fireMode": mode["index"], "incarnonChoices": route},
                            timeout=min(4.0, remaining),
                        )
                    )
                except EngineError as exc:
                    raise ScanReplayUnconfirmed(
                        ui("engine.fetch.panel_matching_is_temporarily_unavailable_specify")
                    ) from exc
                if (
                    result.get("buildLabel") != current_portable_identity().data_version
                    or result.get("selection", {}).get("fireMode") != mode["index"]
                    or (result.get("incarnonChoices") or {}) != route
                ):
                    raise ScanReplayUnconfirmed(
                        ui("engine.fetch.engine_returned_different_evolution_route")
                    )
                stats = result.get("moddedStats") or {}
                if mode in panel_modes and _matches_scan_panel(panel, stats):
                    matches.append((mode, route))
                for (index, section), corroborated in zip(additional, section_routes):
                    if mode["index"] == index and _matches_scan_panel(section, stats):
                        corroborated.append(route)
        # 副段只能收窄主段已匹配的路线。读数残缺或不相容时仍保留主段证据。
        narrowed = [
            entry
            for entry in matches
            if all(entry[1] in routes for routes in section_routes if routes)
        ]
        return narrowed or matches

    matches = await service.portable_scan_context.get_or_fetch(key, 600, fetch)
    if len({mode["index"] for mode, _ in matches}) > 1 and len(requested_modes) == 1:
        matches = [entry for entry in matches if entry[0]["index"] == requested_modes[0]["index"]]
    if not matches or len({mode["index"] for mode, _ in matches}) != 1:
        raise _scan_context_message(matches, modes, tiers, catalog_weapon)
    inferred_mode, route = matches[0]
    mode = requested_modes[0] if len(requested_modes) == 1 else inferred_mode
    if len(matches) == 1:
        return mode, route, "panel" if mode == inferred_mode else "explicit"
    return mode, [candidate for _, candidate in matches], "optimized"


async def _best_scan_replay(port, request, routes, drains):
    """所有不能由面板区分的进化，以完全相同的配装、靶和窗口比较。"""
    best = None
    for route in routes:
        body = {**request, "incarnonChoices": route}
        result = await _finish_compute(portable_request(port, "/api/simulate", body))
        if (result.get("incarnonChoices") or {}) != route:
            raise ScanReplayUnconfirmed(
                ui("engine.best_scan_replay.replay_differs_selected_evolutions")
            )
        window, validation = validate_fixed_replay(result, body)
        actual = {slot["slot"]: slot["drain"] for slot in validation["assignments"]}
        if result.get("exilus"):
            actual[8] = result["exilus"]["drain"]
        if actual != drains:
            raise ScanReplayUnconfirmed(
                ui("engine.best_scan_replay.replay_capacity_differs_screenshot")
            )
        if best is None or window["windowDps"] > best[0]:
            best = window["windowDps"], body, result
    return best[1], best[2]


@dataclass
class FixedReplay:
    """同一次固定配装复算的请求、已校验回执及其目录上下文。"""

    identity: EngineIdentity
    request: dict
    receipt: dict
    catalog_weapon: dict
    equipment: dict
    weapon_name: str
    mode_label: str
    target_name: str
    context: str
    lines: list[str]


async def portable_fixed_lines(host, port, weapon, spec, overrides=None):
    replay = await portable_fixed_replay(host, port, weapon, spec, overrides)
    return replay.lines


@portable_operation
async def portable_fixed_replay(host, port, weapon, spec, overrides=None) -> FixedReplay:
    """按手填配装或识卡确认的槽位复算。"""
    try:
        service = host.damage_engine
        scanned = overrides is not None and "loadout_slots" in spec
        _reject_custom_defense(spec)
        async with service.replays.slot():
            await service.ensure_portable(port)
            data, enemies, equipment = await _portable_catalog(service, port)
            mods, options = await asyncio.to_thread(
                _fixed_inputs, weapon, spec, overrides, equipment
            )
            enemy = spec.get("enemy")
            path, target_model = portable_target_enemy(spec, enemies)
            catalog_weapon = find_catalog_weapon(data, weapon)
            if not catalog_weapon:
                raise EngineError(
                    ui("engine.portable_fixed_lines.weapon_or_enemy_cannot_be_matched")
                )
            source = catalog_weapon["path"]
            mode = None
            context = ""
            scan_capacity = None
            optimized_codes = ()
            if scanned:
                scan_capacity = spec.get("scan_capacity")
                extra, drains = _scan_replay_equipment(spec, equipment)
                request = portable_damage_request(source, path, mods, spec, options=extra)
                request.update(target_model)
                mode, route, context = await _resolve_scan_context(
                    service, port, request, catalog_weapon, spec
                )
                request["fireMode"] = mode["index"]
                routes = route if context == "optimized" else [route]
                request, result = await _best_scan_replay(port, request, routes, drains)
                if context == "optimized":
                    optimized_codes = tuple(
                        code
                        for tier, code in request["incarnonChoices"].items()
                        if len({candidate[tier] for candidate in routes}) > 1
                    )
            else:
                modes, _, route, _ = _scan_context_candidates(catalog_weapon, spec)
                form = spec.get("form") or "base"
                matched = [mode for mode in modes if _scan_mode_matches(mode, form)]
                if len(matched) != 1:
                    raise EngineError(
                        ui("engine.portable_fixed_lines.selected_attack_mode_is_unavailable_or")
                    )
                (mode,) = matched
                if route:
                    options["incarnonChoices"] = route
                request = portable_damage_request(
                    source, path, mods, spec, fire_mode=mode["index"], options=options
                )
                request.update(target_model)
                result = await _finish_compute(portable_request(port, "/api/simulate", request))
                if overrides is not None and result.get("incarnonChoices"):
                    raise EngineError(
                        ui("engine.portable_fixed_lines.incarnon_choices_unconfirmed_in_scan")
                    )
        lines, weapon_name, mode_label, target_name = _fixed_reply(
            result,
            request,
            weapon,
            enemy,
            catalog_weapon,
            target_label=_target(spec)[1] if enemy is None else None,
            mode=mode,
            context=context,
            scan_capacity=scan_capacity,
            optimized_codes=optimized_codes,
        )
        return FixedReplay(
            current_portable_identity(),
            request,
            result,
            catalog_weapon,
            equipment,
            weapon_name,
            mode_label,
            target_name,
            context,
            lines,
        )
    except EngineError:
        raise
    except (KeyError, TypeError, ValueError):
        raise EngineError(
            ui("engine.portable_fixed_lines.could_estimate_loadout_damage_try_again")
        ) from None


def validate_fixed_replay(result, request, *, require_build_label=True):
    def mod_identity(row):
        if type(row.get("rank")) is not int:
            raise EngineError(ui("engine.mod_identity.invalid_mod_rank_in_replay"))
        return row["slot"], row["path"], row["rank"]

    given = {mod_identity(row) for row in request["mods"]}
    if exilus := request.get("exilus"):
        equipped = result.get("exilus") or {}
        special = request.get("specialSlotPolarities") or {}
        if (
            equipped.get("incompatible")
            or type(equipped.get("rank")) is not int
            or type(exilus.get("rank")) is not int
            or any(equipped.get(key) != exilus[key] for key in ("path", "rank"))
            or ("exilus" in special and special["exilus"] != equipped.get("slotPolarity"))
        ):
            raise EngineError(ui("engine.validate_fixed_replay.exilus_slot_does_match_build"))
        if equipped.get("catalogJoined"):
            given.add((8, exilus["path"], exilus["rank"]))
    arcanes = request.get("arcanes") or []
    reported = result.get("arcanes", ())
    if not isinstance(reported, (list, tuple)) or any(
        not isinstance(row, dict)
        or type(row.get("applied")) is not bool
        or type(row.get("rank")) is not int
        for row in reported
    ):
        raise EngineError(ui("engine.validate_fixed_replay.arcanes_do_match_build"))
    active = [row for row in reported if row["applied"]]
    by_identity = {(row.get("path"), row.get("rank")): row for row in active}
    if (
        len(active) != len(arcanes)
        or len(by_identity) != len(active)
        or any(
            type(arc.get("rank")) is not int
            or (matched := by_identity.get((arc["path"], arc["rank"]))) is None
            or any(
                key in arc
                and (
                    type(arc[key]) not in (int, float)
                    or type(matched.get(key)) not in (int, float)
                    or matched[key] != arc[key]
                )
                for key in ("stacks", "uptime")
            )
            for arc in arcanes
        )
    ):
        raise EngineError(ui("engine.validate_fixed_replay.arcanes_do_match_build"))
    if (
        request.get("stancePath")
        and (result["selection"].get("stance") or {}).get("path") != request["stancePath"]
    ):
        raise EngineError(ui("engine.validate_fixed_replay.stance_does_match_build"))
    route = result.get("incarnonChoices") or {}
    if any(
        route.get(tier) != choice for tier, choice in request.get("incarnonChoices", {}).items()
    ):
        raise EngineError(ui("engine.validate_fixed_replay.evolutions_do_match_build"))
    scenario = request.get("scenario") or {}
    selected_scenario = result["selection"].get("scenario") or {}
    response_scenario = result.get("scenario") or {}
    returned = selected_scenario or response_scenario
    spread = scenario.get("modelSpread", False)
    used_spread = [
        row["modelSpread"] for row in (selected_scenario, response_scenario) if "modelSpread" in row
    ]
    if any(used is not spread for used in (used_spread or [False])):
        raise EngineError(
            ui("engine.validate_fixed_replay.standalone_engine_did_confirm_spread_modeling")
        )
    for key in ("distance", "nearestEnemyDistance", "heavyAttack", "comboTier", "aiming"):
        if (
            key in scenario
            and returned.get(key, False if key == "aiming" else None) != scenario[key]
        ):
            raise EngineError(
                ui("engine.validate_fixed_replay.standalone_replay_different_combat_options")
            )
    given_defense = request.get("enemyEnhancements", {})
    used_defense = result.get("enemyEnhancements") or {}
    if used_defense.get("shieldOverride") != given_defense.get(
        "shieldOverride"
    ) or used_defense.get("noOverguard", True) != given_defense.get("noOverguard", True):
        raise EngineError(
            ui("engine.validate_fixed_replay.standalone_engine_did_confirm_shields_or")
        )
    validation = result["loadoutValidation"]
    assignments = validation["assignments"]
    used = {mod_identity(row) for row in assignments}
    window = result.get("benchmarkTimeline")
    if window is None:
        raise EngineError(
            ui("engine.validate_fixed_replay.dps_unavailable_attack_in_standalone_engine")
        )
    context = window["context"]
    dps = window["windowDps"]
    build_label = current_portable_identity().data_version
    allowed_labels = (build_label,) if require_build_label else (build_label, None, "")
    if (
        result.get("buildLabel") not in allowed_labels
        or result["damageModel"] != request.get("damageModel", "target")
        or result["selection"]["weapon"]["path"] != request["weapon"]
        or len(given) != len(assignments)
        or used != given
        or window["windowSeconds"] != request["windowSeconds"]
        or context["enemyPath"] != request["enemy"]
        or context["level"] != request["level"]
        or context["steelPath"] != request["steelPath"]
        or result["selection"]["fireMode"] != request["fireMode"]
        or (result.get("headshotMix") or {}).get("chance", 0) != request["headshotChance"]
        or not _bounded_number(dps)
    ):
        raise EngineError(
            ui("engine.validate_fixed_replay.could_estimate_damage_selected_build_enemy")
        )
    return window, validation


PANEL_FIELDS = (
    "totalDamage",
    "critChance",
    "critMultiplier",
    "statusChance",
    "fireRate",
    "multishot",
)

_PANEL_TYPE_ALIASES = {
    "fire": "heat",
    "freeze": "cold",
    "poison": "toxin",
    "explosion": "blast",
    "radiant": "void",
    "sentient": "tau",
    "sentient_impact": "tau_impact",
    "sentient_puncture": "tau_puncture",
    "sentient_slash": "tau_slash",
    "tau_impact": "tau_impact",
    "tau_puncture": "tau_puncture",
    "tau_slash": "tau_slash",
    "bind": "tau_impact",
    "marrow": "tau_puncture",
    "rend": "tau_slash",
}
_PANEL_PHYSICAL_TYPES = frozenset(dc.PHYS_ALIASES.values())
_PANEL_ELEMENTAL_TYPES = frozenset((*dc.ELEM_ALIASES.values(), *dc.COMPOSITE.values()))


def _panel_damage_lines(damage_types, total, multishot, *, show_empty_groups=False):
    if not isinstance(damage_types, dict) or total <= 0:
        return []
    # 模拟器返回单弹丸分项。面板总伤害已乘同一套多重系数。
    multiplier = max(multishot, 1.0)
    amounts = {}
    for code, value in damage_types.items():
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            return []
        if value:
            name = code.removeprefix("DT_").lower()
            name = _PANEL_TYPE_ALIASES.get(name, name)
            kind = name if name in dc.TYPE_ZH else "other"
            amounts[kind] = amounts.get(kind, 0) + value * multiplier
    if not math.isclose(sum(amounts.values()), total, rel_tol=1e-6):
        return []

    physical, elemental, special = [], [], []
    for kind in (*dc.TYPE_ZH, "other"):
        if kind not in amounts:
            continue
        amount = amounts[kind]
        label = ui("riven.build.other_damage") if kind == "other" else dc._ty(kind)
        if kind in _PANEL_PHYSICAL_TYPES:
            parts = physical
        elif kind in _PANEL_ELEMENTAL_TYPES:
            parts = elemental
        else:
            parts = special
        parts.append((label, amount))

    lines = []
    for label, parts, show_empty in (
        (ui("riven.build.panel_physical"), physical, show_empty_groups),
        (ui("riven.build.panel_elemental"), elemental, show_empty_groups),
        (ui("riven.build.panel_special"), special, False),
    ):
        if parts:
            group_share = sum(amount for _, amount in parts) / total
            text = " / ".join(
                f"{name} {amount:,.1f} ({amount / total:.1%})" for name, amount in parts
            )
            lines.append(f"· {label} {group_share:.1%} · {text}")
        elif show_empty:
            lines.append(f"· {label} 0.0%")
    return lines


def weapon_panel_lines(stats, *, show_empty_groups=False, melee=False):
    if not stats:
        return []
    values = [stats.get(key) for key in PANEL_FIELDS]
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
        return []
    damage, crit, multiplier, status, rate, multishot = values
    radial = stats.get("damageComponent") == "radial"
    label = (
        ui("engine.weapon_panel_lines.explosion_damage_per_hit") if radial else ui("lich.damage")
    )
    rate_label = dc.attack_rate_label(melee)
    rate_text = ui("engine.weapon_panel_lines.value", rate_label=rate_label, rate=f"{rate:.2f}")
    if not melee:
        rate_text += ui("engine.weapon_panel_lines.multishot", multishot=f"{multishot:.2f}")
    return [
        ui("riven.build.weapon_stats"),
        ui(
            "engine.weapon_panel_lines.critical_chance_critical_multiplier",
            label=label,
            damage=f"{damage:,.1f}",
            crit=f"{crit:.1%}",
            multiplier=f"{multiplier:.2f}",
        ),
        ui("engine.weapon_panel_lines.status_chance", status=f"{status:.1%}", rate_text=rate_text),
        *_panel_damage_lines(
            stats.get("damageTypes"),
            damage,
            1.0 if radial else multishot,
            show_empty_groups=show_empty_groups,
        ),
    ]


def _equipment_label(row):
    if i18n.uses_tc_pack():
        return dc._zh_or_name({"path": row.get("path"), "name": row.get("nameEn")})
    if i18n.current_lang() == "zh" and row.get("nameZh"):
        return row["nameZh"]
    return row.get("nameEn")


def _fixed_reply(
    result,
    request,
    weapon,
    enemy,
    catalog_weapon,
    *,
    target_label=None,
    mode=None,
    context="",
    scan_capacity=None,
    optimized_codes=(),
):
    from .portable_riven import enemy_label, evolution_lines

    window, validation = validate_fixed_replay(result, request)
    name = dc._zh_or_name(weapon)
    target = target_label or enemy_label(request["enemy"], enemy["name"], enemy.get("zh"))
    defense = " · ".join(portable_defense_labels(enemy, request.get("enemyEnhancements", {})))
    difficulty = ui("steel_path.title") if request["steelPath"] else ui("subscription.rule.normal")
    chance = request["headshotChance"]
    hit = (
        ui("engine.fixed_reply.weak_points", chance=f"{chance:.0%}")
        if chance
        else ui("damage.card_lines.body_2")
    )
    secs = window["windowSeconds"]
    melee = weapon.get("category") == "Melee"
    if melee and request.get("scenario", {}).get("heavyAttack"):
        mode_label = ui("riven.mode.heavy")
    elif melee and _scan_mode_matches(mode or {"index": 0}, "base"):
        mode_label = ui("engine.fixed_reply.neutral_attack")
    else:
        mode_label = _scan_mode_label(mode) if mode else ui("engine.scan_mode_label.primary_fire")
    lines = [
        f"◆ {name} · {mode_label}",
        ui(
            "engine.fixed_reply.target",
            target=target,
            level=request["level"],
            difficulty=difficulty,
            hit=hit,
            defense=defense,
        ),
        ui("engine.fixed_reply.standalone_engine"),
        ui(
            "engine.fixed_reply.average_dps_over",
            secs=f"{secs:g}",
            value_2=f"{window['windowDps']:,.1f}",
        ),
    ]
    lines.extend(combat_condition_lines(request))
    if context == "panel":
        lines.append(ui("engine.fixed_reply.mode_evolutions_matched_to_screenshot_panel"))
    elif context == "optimized":
        codes = ", ".join(optimized_codes)
        lines.append(
            ui("engine.fixed_reply.same_panel_evolutions_selected_by_highest", codes=codes)
        )
    elif context == "explicit":
        lines.append(ui("engine.fixed_reply.mode_or_evolutions_specified_in_command"))
    cap = validation["capacity"]
    limit = validation["capacityLimit"]
    if not validation["valid"] and scan_capacity is None:
        lines.append(ui("engine.fixed_reply.over_capacity_default_polarities_confirm_your"))
    lines.extend(
        (
            ui(
                "engine.fixed_reply.screenshot_capacity",
                value_1=scan_capacity[0],
                value_2=scan_capacity[1],
            )
            if scan_capacity is not None
            else ui("engine.fixed_reply.capacity_default_polarities", cap=cap, limit=limit),
            ui("engine.fixed_reply.attacks", shots=window["shots"])
            if melee
            else ui(
                "engine.fixed_reply.shots_reloads", shots=window["shots"], reloads=window["reloads"]
            ),
        )
    )
    names = {row["path"]: _equipment_label(row) for row in result["selection"]["mods"]}
    for row in sorted(validation["assignments"], key=lambda mod: mod["slot"]):
        if row["slot"] >= 8:
            continue
        lines.append(ui("engine.fixed_reply.rank", name=names[row["path"]], rank=row["rank"]))
    for label, rows in (
        (ui("riven.build.exilus_label"), [result["exilus"]] if result.get("exilus") else []),
        (ui("rank.category_arcane"), result.get("arcanes") or []),
        (
            ui("riven.build.stance_label"),
            [result["selection"]["stance"]]
            if (result["selection"].get("stance") or {}).get("rank") is not None
            else [],
        ),
    ):
        for row in rows:
            equipment_name = _equipment_label(row) or label
            lines.append(
                ui("engine.fixed_reply.rank_2", label=label, name=equipment_name, rank=row["rank"])
            )
    lines.extend(weapon_panel_lines(result.get("moddedStats"), melee=melee))
    lines.extend(evolution_lines(catalog_weapon, result.get("incarnonChoices")))
    if result.get("unsupported") or window.get("unsupported"):
        lines.append(ui("engine.fixed_reply.some_effects_were_excluded_damage_estimate"))
    return lines, name, mode_label, target


def combat_condition_lines(request):
    scenario = request.get("scenario") or {}
    parts = []
    if scenario.get("aiming"):
        parts.append(ui("riven.build.aiming"))
    if scenario.get("heavyAttack"):
        parts.append(ui("riven.mode.heavy"))
    if (tier := scenario.get("comboTier")) is not None:
        parts.append(ui("engine.combat_condition_lines.combo", value_1=tier + 1))
    if (distance := scenario.get("distance")) is not None:
        parts.append(ui("riven.build.combat_distance", distance=f"{distance:g}"))
    if (distance := scenario.get("nearestEnemyDistance")) is not None:
        parts.append(ui("riven.build.nearest_enemy_distance", distance=f"{distance:g}"))
    if "modelSpread" in scenario:
        parts.append(
            ui("riven.build.spread_on") if scenario["modelSpread"] else ui("riven.build.spread_off")
        )
    for key, label in (
        ("armourStrip", ui("engine.combat_condition_lines.armor_strip")),
        ("elementalArmourStrip", ui("engine.combat_condition_lines.elemental_armor_strip")),
    ):
        if request.get(key):
            parts.append(f"{label} {request[key]:.0%}")
    return ["· " + " · ".join(parts)] if parts else []


def engine_url(value: str) -> str:
    url = value.strip().rstrip("/")
    try:
        parsed = urlsplit(url)
        port = parsed.port
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or "@" in parsed.netloc
            or "?" in url
            or "#" in url
            or port == 0
            or any(ch.isspace() or ord(ch) < 32 or ch == "\\" for ch in url)
        ):
            raise ValueError
        return str(httpx.URL(url))
    except (ValueError, httpx.InvalidURL):
        raise EngineError(ui("engine.engine_url.use_valid_http_or_https_service")) from None


def _id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower().replace("’", "'").replace("'", "")).strip("_")


def _unsupported():
    return EngineError(ui("engine.unsupported_options"))


def check_options(spec: dict, overrides: dict | None, *, portable=False, weapon=None) -> None:
    if spec.get("enemy_miss"):
        raise _unsupported()
    if not portable and set(spec.get("combat_options") or {}) - {"weaponAiming"}:
        raise _unsupported()
    if overrides is not None:
        if overrides.keys() - _TARGET_FIELDS or overrides.get("enemy_miss"):
            raise _unsupported()
        return
    # 手写指令的数值已经聚合。用同一解析器扣除装备自带加成，防止手填值在模拟端静默消失。
    names = [m["name"] for m in spec["mods"] if m.get("name")]
    if weapon:
        names.insert(0, weapon["name"])
    for arc in spec["arcanes"]:
        names.extend(("赋能", f"{arc['name']}@{arc.get('rank', arc.get('max_rank'))}"))
    items_only, _ = dc.parse_args(names)
    supported = _TARGET_FIELDS | _BUILD_FIELDS
    if portable:
        supported |= {"combo_hits", "evo_keys", "form_word", "combat_options"}
    for key, value in spec.items():
        if key not in supported and value != items_only.get(key):
            raise _unsupported()


def _target(spec: dict) -> tuple[dict, str]:
    enemy = spec.get("enemy", dc.find_enemy_exact(dc.DEFAULT_ENEMY))
    faction = (enemy or {}).get("faction") or spec.get("faction", dc.DEFAULT_FACTION)
    fac = _id(faction)
    scaling = {
        "grineer": "grineer",
        "kuva_grineer": "grineer",
        "corpus": "corpus",
        "infested": "infested",
        "orokin": "corrupted",
        "corrupted": "corrupted",
        "techrot": "techrot",
    }.get(fac, "unaffiliated")
    base = enemy or {}
    armor = spec.get("base_armor")
    if armor is None:
        armor = base.get("base_armor") if enemy else dc.DEFAULT_BASE_ARMOR.get(faction, 0)
    hp = float(base.get("base_health") or 700)
    name = base.get("name") or f"{faction} test target"
    if not enemy:
        label = ui(
            "engine.target.test_target_base_health",
            faction=dc.faction_label(faction) if i18n.uses_tc_pack() else faction,
        )
    elif i18n.uses_tc_pack():
        label = dc._zh_or_name(base)
    else:
        label = (base.get("zh") or name) if i18n.current_lang() == "zh" else name
    body = [
        {"name": "body", "multiplier": 1.0},
        {
            "name": "head",
            "multiplier": float(base.get("head_mul", 3.0)),
            "is_head": True,
            "crit_bonus": base.get("head_crit", True),
        },
    ]
    shield = dc.target_shield_override(enemy, spec.get("shield_mode"))
    overguard = spec.get("overguard")
    if spec.get("overguard_mode") == "on" and overguard is None:
        overguard = (base.get("base_overguard") or 0.0) * dc.overguard_multiplier(spec["level"])
    return {
        "id": "plugin_target",
        "name": name,
        "synthetic": not enemy,
        "faction": fac,
        "scaling_faction": scaling,
        "body_parts": body,
        "stats": {
            "base_level": base.get("base_level", 1),
            "health": hp,
            "armor": armor or 0,
            "shield": (base.get("base_shield") or 0) if shield is None else shield,
            "overguard": overguard or 0,
            "affinity": 0,
        },
    }, label


def simulation_target_fields(spec):
    target, label = _target(spec)
    return {
        "enemy": target["id"],
        "custom_enemies": [target],
        "level": max(1, min(9999, spec["level"])),
        "headshot_pct": round(float(spec["headshot"]) * 100),
        "steel_path": spec["steel_path"],
        "eximus": False,
        "duration": spec["fire_seconds"],
    }, label


def simulation_request(weapon: dict, spec: dict) -> tuple[dict, str]:
    name = weapon.get("name") or ""
    if not name or weapon.get("_panel_derived") or spec.get("evo_keys") or spec.get("deployment"):
        raise _unsupported()
    if name.startswith(("Kuva ", "Tenet ", "Coda ")) and not spec.get("lich_bonus"):
        raise EngineError(
            ui("engine.simulation_request.simulation_requires_confirmed_valence_element_value")
        )
    ids = []
    for mod in spec["mods"]:
        card = _id(mod["name"])
        rank = mod.get("rank")
        if rank is not None and rank < mod["max_rank"]:
            card = f"{card}@{rank}"
        ids.append(card)
    arcane, arcane_rank = [], []
    for arc in spec["arcanes"]:
        # 识卡装着但等级不明的赋能只留在 loadout_slots，手写指令按卡库等级。
        rank = arc.get("rank", arc.get("max_rank"))
        if rank is None:
            raise EngineError(ui("engine.simulation_request.unconfirmed_arcane_rank"))
        arcane.append(_id(arc["name"]))
        arcane_rank.append(rank)
    form = spec.get("form")
    if form not in {None, "keep", "base"}:
        raise _unsupported()
    _reject_custom_defense({"overguard": spec.get("overguard")})
    if (spec.get("combat_options") or {}).get("weaponAiming"):
        raise EngineError(ui("engine.simulation_request.aiming_requires_portable_engine"))
    target, label = simulation_target_fields(spec)
    req = {
        "weapon": _id(name),
        "mods": ids,
        "arcane": arcane,
        "arcane_rank": arcane_rank,
        "form": "heavy" if spec["heavy"] and weapon.get("category") == "Melee" else "base",
        "evolutions": [],
        "evolutions_as_given": True,
        **target,
        "assume_max": False,
        "infinite_ammo": True,
        "distance": 0,
        "seed": 1,
        "runs": 16,
    }
    valence = spec.get("lich_bonus")
    if valence:
        if not valence.get("element"):
            raise EngineError(ui("engine.simulation_request.specify_valence_element"))
        req.update(valence_element=valence["element"], valence_bonus=valence["pct"] / 100)
    return req, label


async def _request(cfg: dict, path: str, body: dict | None = None, timeout=12.0):
    url = engine_url(str(cfg.get("damage_engine_url") or DEFAULT_URL))
    token = cfg.get("damage_engine_token") or ""
    try:
        remote = _portable_remote(cfg) or _PortableRemote(url, token)
        reply = await _engine_response(remote, path, body, timeout)
        data = None if reply.status_code in (401, 404) else reply.json()
    except EngineError:
        raise
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise EngineError(ui("engine.request.timeout"), detail_code="request_timeout") from None
    except (httpx.HTTPError, ValueError):
        raise EngineError(
            ui("engine.request.simulation_service_unreachable_or_returned_invalid"),
            detail_code="request_unreachable",
        ) from None
    if reply.status_code == 401:
        raise EngineError(
            ui("engine.request.simulation_service_rejected_token"),
            detail_code="request_token_rejected",
        )
    if reply.status_code == 404 and path in {SEARCH_PATH, SEARCH_META_PATH}:
        raise EngineError(ui("engine.request.update_connected_engine_to_enable_build"))
    if not isinstance(data, dict) or not reply.is_success or data.get("ok") is not True:
        if reply.status_code == 400 and isinstance(data, dict):
            if i18n.uses_tc_pack():
                raise EngineBuildError(
                    ui("engine.request.simulation_rejected_build_tc"), detail_code="build_rejected"
                )
            # 引擎的拒绝原因只用于诊断，不能释放响应中的令牌或任意长文本。
            error = str(data.get("error") or "")
            if token:
                error = error.replace(token, "…")
            diagnostic = " ".join(error.split())[:120]
            raise EngineBuildError(
                ui("engine.request.simulation_rejected_build") + " · " + diagnostic,
                detail_code="build_rejected",
                diagnostic=diagnostic,
            )
        raise EngineError(
            ui("engine.request.simulation_service_unavailable"), detail_code="request_unavailable"
        )
    return data


def _process_response(raw: bytes) -> dict:
    envelope = json.loads(raw)
    response = envelope.get("response") if isinstance(envelope, dict) else None
    if not isinstance(response, dict):
        raise ValueError("引擎回执缺少有效的 response 对象")
    return response


def _version(data: dict) -> dict:
    version, revision = data.get("version", ""), data.get("data_revision", "")
    if (
        data.get("engine") != NAME
        or not isinstance(version, str)
        or not _VERSION.fullmatch(version)
        or not isinstance(revision, str)
        or not _REVISION.fullmatch(revision)
    ):
        raise EngineError(
            ui("engine.version.unexpected_service_or_missing_engine_version"),
            detail_code="service_version_invalid",
        )
    return {"version": version, "data_revision": revision}


async def _finish_compute(request, *, timeout=None, opened=()):
    """网络取消会主动关流；清理超过宽限也要允许队列继续推进。"""
    task = asyncio.create_task(request)
    try:
        done, _ = await asyncio.wait({task}, timeout=timeout)
        if not done:
            raise asyncio.TimeoutError
        return task.result()
    except (asyncio.CancelledError, asyncio.TimeoutError):
        task.cancel()
        pending = [task, *(asyncio.create_task(r.aclose()) for r in opened if not r.is_closed)]
        for item in pending:
            item.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        await asyncio.wait(pending, timeout=_NETWORK_CLEANUP_SECONDS)
        raise


async def _finish_unpack(request):
    # 临时目录只能在线程真正退出后删除。
    task = asyncio.create_task(request)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:  # noqa: BLE001 - 保留调用方取消，消费结束的请求异常
                break
        if not task.cancelled():
            task.exception()
        raise


def _invalid_simulation_field(field):
    return EngineError(
        ui("engine.simulation_lines.simulation_returned_incomplete_damage_data"),
        detail_code="invalid_simulation_" + str(field),
    )


async def _run_simulation(cfg: dict, request: dict, *, require_damage=False):
    result = await _finish_compute(_request(cfg, "/api/simulate", request, timeout=32.0))
    rating = "score" in result or "score_runs" in result
    for field in ("dps", "kills"):
        if (require_damage or not rating or field in result) and not _bounded_number(
            result.get(field)
        ):
            raise _invalid_simulation_field(field)
    if rating:
        for field in ("score", "duration"):
            if not _bounded_number(result.get(field)):
                raise _invalid_simulation_field(field)
        if not result["duration"]:
            raise _invalid_simulation_field("duration")
        if "score_runs" in result:
            runs = result["score_runs"]
            if not isinstance(runs, list) or any(not _bounded_number(value) for value in runs):
                raise _invalid_simulation_field("score_runs")
    return result


async def search_request(host, cfg, path, body):
    """托管版直接调用同一冻结引擎的搜索入口，外接版沿用 HTTP。"""
    timeout = 70 if path == SEARCH_PATH else 12
    service = getattr(host, "damage_engine", None)
    if (
        service is not None
        and service.installed()
        and engine_url(str(cfg.get("damage_engine_url") or DEFAULT_URL)) == DEFAULT_URL
    ):
        return await service.search_request(path, body, timeout=timeout)
    return await _finish_compute(_request(cfg, path, body, timeout=timeout))


@asynccontextmanager
async def simulation_session(host, event=None, *, managed=True, wait_timeout=None):
    """整组模拟共用一次排位和同一份配置。"""
    service = getattr(host, "damage_engine", None)
    if service is None:
        yield dict(getattr(host, "cfg", {}) or {})
        return

    async def notify(position):
        await send_queue_position(
            event, getattr(host, "_messaging", None), ui("engine.notify.simulation"), position
        )

    async with service.simulations.slot(notify, wait_timeout=wait_timeout):
        cfg = dict(getattr(host, "cfg", {}) or {})
        if managed:
            await service.ensure_running(cfg)
        yield cfg


async def simulate(host, weapon: dict, spec: dict, overrides: dict | None = None, *, event=None):
    check_options(spec, overrides)
    req, label = simulation_request(weapon, spec)
    async with simulation_session(host, event) as cfg:
        return await _run_simulation(cfg, req, require_damage=True), req, label


async def simulation_lines(host, weapon, spec, overrides=None, *, event=None):
    try:
        result, req, target = await simulate(host, weapon, spec, overrides, event=event)
        dps, kills = result["dps"], result["kills"]
    except (EngineError, QueueUnavailable) as exc:
        return [ui("engine.simulation_lines.simulation_unavailable"), f"· {exc}"], False
    name = dc._zh_or_name(weapon)
    shot = (
        ui("engine.simulation_lines.heavy_attack")
        if req["form"] == "heavy"
        else ui("engine.simulation_lines.default_attack")
    )
    enemy = spec.get("enemy")
    shield = dc.target_shield_override(enemy, spec.get("shield_mode"))
    defense = " · ".join(
        dc.defense_labels(enemy, not req["custom_enemies"][0]["stats"]["overguard"], shield)
    )
    difficulty = ui("steel_path.title") if req["steel_path"] else ui("subscription.rule.normal")
    lines = [
        ui("engine.simulation_lines.simulation", name=name),
        ui(
            "engine.simulation_lines.lv",
            target=target,
            level=req["level"],
            difficulty=difficulty,
            shot=shot,
            defense=defense,
        ),
        ui(
            "engine.simulation_lines.runs_mean_dps_mean_kills",
            duration=f"{req['duration']:g}",
            runs=req["runs"],
            dps=f"{dps:,.1f}",
            kills=f"{kills:,.2f}",
        ),
    ]
    for arc, arc_id, rank in zip(spec["arcanes"], req["arcane"], req["arcane_rank"]):
        shown = dc._zh_or_name(arc)
        lines.append(ui("engine.simulation_lines.rank", shown=shown, rank=rank))
        if arc_id == "melee_exposure":
            lines.append(ui("engine.simulation_lines.engine_models_melee_exposure_at_four"))
    if spec.get("loadout_slots"):
        for s in spec["loadout_slots"]:
            if s["kind"] == "arcane" and s["state"] == "installed" and s["rank"] is None:
                raw = s["name"]
                arcane = dc.find_arcane(raw)
                display = (
                    dc._zh_or_name(arcane or {})
                    if i18n.uses_tc_pack()
                    else (raw if i18n.current_lang() == "zh" else (arcane or {}).get("name", raw))
                )
                lines.append(
                    ui(
                        "engine.simulation_lines.rank_is_unknown_confirmed_equipment",
                        raw=display,
                    )
                )
        if spec.get("simulation_panel_uncertain"):
            lines.append(
                ui("engine.simulation_lines.screenshot_stats_differ_simulation_uses_confirmed")
            )
    return lines, True


@dataclass
class _ManagedHealth:
    last_success: float = 0
    failures: int = 0
    restart_after: float = 0
    port: int | None = None


_INSTALL_PHASE_MESSAGES = {
    "download": "engine.install.download",
    "build": "engine.install.build",
    "verify": "engine.install.verify",
    "start": "engine.install.start",
}


class EngineService:
    """按需安装独立引擎，托管进程由插件生命周期管理。"""

    def __init__(self, data_dir: Path):
        self.root = data_dir.absolute() / "damage-engine"
        self.release = self.root / RELEASE
        self.task = None
        self.child = None
        self.portable_child = None
        self._managed_health = {name: _ManagedHealth() for name in ("child", "portable_child")}
        self.portable_child_port = 0
        self._configured_port: int | None = None
        self._installing_port = 0
        self._portable_legacy_release = self.root / PORTABLE_TAG
        self._portable_active = self.root / "active-rust.json"
        self.portable_release = self._read_portable_active()
        self.portable_identity = self._read_portable_identity(self.portable_release)
        self.portable_generation = 0
        self._external_portable_identities = {}
        self._remote_policy_failure = None
        self._rust_release = None
        self._release_error = None
        self.token = None
        self.closed = False
        self._install_error = None
        self._install_activity: tuple[str, tuple[int, int] | None] | None = None
        self.lock = asyncio.Lock()
        self.simulations = RequestQueue(workers=1, max_waiting=4)
        self.riven_build_cache = TTLCache(maxsize=32)
        self.portable_gains = TTLCache(maxsize=32)
        self.portable_catalog = TTLCache(maxsize=2)
        self.portable_scan_context = TTLCache(maxsize=24)
        self.replays = RequestQueue(workers=1, max_waiting=2)

    @property
    def error(self) -> str:
        if self._install_error is None:
            return ""
        phase, issue = self._install_error
        if phase == "prerequisites":
            return ui("engine.install.prerequisites")
        detail = str(issue)
        detailed = {"zh": True}.get(i18n.locale_spec().id, False)
        if phase == "portable":
            if detailed:
                return ui("engine.install.portable_failed", detail=detail)
            return ui("engine.install.portable_failed_summary")
        label = ui(_INSTALL_PHASE_MESSAGES[phase])
        if detailed:
            return ui("engine.install.phase_failed_detail", phase=label, detail=detail)
        return ui("engine.install.phase_failed", phase=label)

    @property
    def binary(self) -> Path:
        return self.release / f"target/release/{NAME}"

    def installed(self) -> bool:
        return (self.release / "server.py").is_file() and (
            self.release / f"target/release/{NAME}"
        ).is_file()

    def status(self, cfg=None) -> dict:
        phase, issue = self._install_error or ("", None)
        error = {
            "code": "engine.install." + phase if phase else None,
            "params": {},
            "detail_code": issue.detail_code if issue else None,
            "detail_params": issue.params if issue else {},
            "diagnostic": issue.diagnostic if issue else "",
        }
        task = self.task
        running = task is not None and not task.done()
        stage, progress = (self._install_activity if running else None) or (None, None)
        activity = {
            "running": running,
            "install_stage": stage,
            "install_progress": {"done": progress[0], "total": progress[1]} if progress else None,
        }
        if cfg is not None:
            reason = ""
            try:
                remote = _portable_remote(cfg)
            except EngineError as exc:
                remote = None
                reason = exc.detail_code
            if remote and self._remote_policy_failure == portable_endpoint_key(remote):
                reason = "engine_address_restricted"
            platform = current_platform()
            installed = self.portable_installed()
            return {
                "source_url": REPO + "/releases",
                "installed": installed,
                **activity,
                "started": self.portable_child is not None
                and self.portable_child.returncode is None,
                "error": str(_policy_error(reason)) if reason else self.error,
                "install_error": error,
                "release": self.portable_identity.fingerprint if installed else None,
                "build": self.portable_identity.data_version if installed else None,
                "available_release": self._rust_release.tag if self._rust_release else None,
                "release_error": str(self._release_error) if self._release_error else None,
                "backend": "portable",
                "runtime": self.portable_runtime(),
                "upgrade_available": self.portable_upgrade_available(),
                "local_bundle": (self.root / "portable-runtime.zip").is_file(),
                "download_supported": platform in SUPPORTED_RUST_PLATFORMS,
                "platform": platform,
                "port": portable_install_port(cfg, self),
                "remote_configured": remote is not None or bool(reason),
                "network_policy_error": reason,
                "engine_ready": not reason and engine_ready(cfg, self),
            }
        return {
            "source_url": PORTABLE_SOURCE_URL,
            "installed": self.installed(),
            **activity,
            "started": self.child is not None and self.child.returncode is None,
            "error": self.error,
            "install_error": error,
            "release": RELEASE,
        }

    async def search_request(self, path, body, *, timeout):
        packet = json.dumps({"path": path, "body": body}, allow_nan=False).encode() + b"\n"
        try:
            raw = await self._run(
                self.release,
                str(self.release / f"target/release/{NAME}"),
                timeout=timeout,
                input_bytes=packet,
            )
            result = _process_response(raw)
        except asyncio.TimeoutError:
            raise EngineError(ui("engine.search_request.build_search_timed_out")) from None
        except (ValueError, OSError, KeyError):
            raise EngineError(
                ui("engine.search_request.managed_build_search_is_unavailable")
            ) from None
        if result.get("ok") is False:
            raise EngineBuildError(
                ui("engine.search_request.engine_rejected_search_input")
                + " · "
                + " ".join(str(result.get("error") or "").split())[:120]
            )
        return result

    async def check(self, cfg: dict) -> dict:
        if isinstance(port := portable_endpoint(cfg, self), _PortableRemote):
            data = await self.external_portable_health(port)
            _portable_receipt_identity(data)
        elif port:
            await self.ensure_portable(port)
            data = await self._portable_health(port, require_fingerprint=self.portable_installed())
        elif self.installed():
            return await self._check_legacy(cfg)
        else:
            raise EngineError(install_hint(), detail_code="engine_not_ready")
        return {
            **data,
            "version": data.get("engineFingerprint") or ui("engine.check.fingerprint_unavailable"),
            "data_revision": data["buildLabel"],
        }

    async def _check_legacy(self, cfg):
        async with self.lock:
            if self.portable_child is not None:
                await self._discard_child("portable_child")
                self._managed_health["portable_child"] = _ManagedHealth()
        await self.ensure_running(cfg)
        version = _version(await _request(cfg, "/healthz", timeout=4))
        # 健康接口公开版本，计算接口再证明令牌能实际使用。
        await _request(cfg, "/api/panel", {"weapon": "braton_prime", "mods": []}, timeout=6)
        return {"ok": True, **version}

    def install(self, cfg: dict) -> dict:
        status = self.status(cfg)
        if status["network_policy_error"]:
            return status
        if port := portable_install_port(cfg, self):
            if not self.closed and (self.task is None or self.task.done()):
                self._install_error = None
                self._installing_port = port
                self.task = asyncio.create_task(self._install_portable(cfg, port))
            return self.status(cfg)
        if self.closed or (self.task is not None and not self.task.done()) or self.installed():
            return self.status()
        if os.name != "posix" or not all(
            shutil.which(cmd) for cmd in ("git", "bash", "cargo", "rustc")
        ):
            self._install_error = ("prerequisites", None)
            return self.status()
        self._install_error = None
        self._installing_port = 0
        self.task = asyncio.create_task(self._install(cfg))
        return self.status()

    def _read_portable_active(self):
        try:
            record = json.loads(self._portable_active.read_bytes())
            name = record["directory"]
            if isinstance(name, str) and _ACTIVE_PORTABLE_DIR.fullmatch(name):
                release = self.root / name
                manifest = json.loads((release / "manifest.json").read_bytes())
                identity = engine_identity(manifest["fingerprint"], manifest["dataVersion"])
                if (
                    manifest.get("runtime") == RUST_RUNTIME
                    and record["fingerprint"] == identity.fingerprint
                    and record["dataVersion"] == identity.data_version
                    and name.startswith("portable-rust-" + identity.fingerprint + "-")
                ):
                    return release
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return self._portable_legacy_release

    @staticmethod
    def _read_portable_identity(release):
        try:
            manifest = json.loads((release / "manifest.json").read_bytes())
            return engine_identity(manifest["fingerprint"], manifest["dataVersion"])
        except (OSError, ValueError, KeyError, TypeError):
            return LEGACY_PORTABLE_IDENTITY

    def portable_installed(self):
        return (self.portable_release / "manifest.json").is_file()

    def portable_runtime(self) -> str:
        return installed_runtime(self.portable_release)

    def portable_ready(self) -> bool:
        if self.portable_runtime() != RUST_RUNTIME:
            return False
        try:
            portable_command(self.portable_release)
        except (OSError, ValueError):
            return False
        return True

    def portable_upgrade_available(self) -> bool:
        if not self.portable_installed():
            return False
        if (self.root / "portable-runtime.zip").is_file():
            return True
        if self.portable_runtime() != RUST_RUNTIME:
            return current_platform() in SUPPORTED_RUST_PLATFORMS
        return not self.portable_ready() or (
            self._rust_release is not None and self._rust_release.identity != self.portable_identity
        )

    async def check_portable_release(self, cfg):
        if self.task is None or self.task.done():
            self._release_error = None
            try:
                async with httpx.AsyncClient(
                    follow_redirects=True, timeout=httpx.Timeout(12.0, connect=6.0)
                ) as client:
                    release = await asyncio.wait_for(fetch_rust_release(client), 16)
                if self.task is None or self.task.done():
                    self._rust_release = release
            except (InstallIssue, httpx.HTTPError, asyncio.TimeoutError) as exc:
                self._release_error = _installation_issue(exc)
                self._rust_release = None
        return self.status(cfg)

    async def _install_portable(self, cfg, port):
        # 阶段和进度由安装所在的事件循环更新，解包线程不写状态。
        # 用同一快照发布两者，状态查询不会读到前一阶段的计数。
        def bundle_progress(done, total):
            self._install_activity = ("download_bundle", (done, total))

        def inputs_progress(done, total):
            self._install_activity = ("download_inputs", (done, total))

        try:
            self.root.mkdir(parents=True, exist_ok=True)
            selected = self._rust_release
            bundle = self.root / "portable-runtime.zip"
            if (
                not bundle.is_file()
                and selected is not None
                and self.portable_ready()
                and self.portable_identity == selected.identity
            ):
                self._install_activity = ("probe", None)
                await self.ensure_portable(port)
                return
            with TemporaryDirectory(prefix="portable-install-", dir=self.root) as scratch:
                tmp = Path(scratch)
                dest = tmp / "runtime"
                dest.mkdir()
                async with httpx.AsyncClient(
                    follow_redirects=True, timeout=httpx.Timeout(20.0, connect=6.0)
                ) as client:
                    if bundle.is_file():
                        self._install_activity = ("unpack", None)
                        expected = (
                            str(cfg.get("damage_engine_portable_bundle_sha256") or "")
                            .strip()
                            .lower()
                        )
                        manifest = await asyncio.to_thread(read_bundle_manifest, bundle, expected)
                        is_rust = manifest.get("runtime") == RUST_RUNTIME
                        if is_rust:
                            identity = engine_identity(
                                manifest.get("fingerprint"), manifest.get("dataVersion")
                            )
                            upstream = manifest.get("upstream")
                            runtime_digest = manifest.get("runtimeDigest")
                            if not isinstance(
                                runtime_digest, str
                            ) or not FINGERPRINT_FORMAT.fullmatch(runtime_digest):
                                raise InstallIssue("manifest_invalid", "独立引擎运行包清单无效")
                        else:
                            if self.portable_installed():
                                raise InstallIssue("rust_bundle_required", "请换用纯 Rust 运行包")
                            identity = LEGACY_PORTABLE_IDENTITY
                            upstream, runtime_digest = UPSTREAM_REVISION, None
                    else:
                        self._install_activity = ("fetch_release", None)
                        release = selected or await asyncio.wait_for(fetch_rust_release(client), 20)
                        self._rust_release = release
                        self._release_error = None
                        if self.portable_ready() and self.portable_identity == release.identity:
                            self._install_activity = ("probe", None)
                            await self.ensure_portable(port)
                            return
                        is_rust = True
                        identity, upstream, runtime_digest = (
                            release.identity,
                            release.upstream,
                            release.digest,
                        )
                        bundle = tmp / release.name
                        expected = release.sha256
                        bundle_progress(0, release.size)
                        received = await download_file(
                            client,
                            release.url,
                            bundle,
                            release.size,
                            expected,
                            progress=bundle_progress,
                        )
                        if received != release.size:
                            raise InstallIssue(
                                "bundle_size_mismatch",
                                "引擎运行包字节数不一致",
                                actual=received,
                                expected=release.size,
                            )
                    # 解包线程先退出，再由临时目录的上下文清理中止的安装。
                    self._install_activity = ("unpack", None)
                    inputs, remaining = await _finish_unpack(
                        asyncio.to_thread(
                            unpack,
                            bundle,
                            dest,
                            expected,
                            identity.fingerprint,
                            identity.data_version,
                            upstream_revision=upstream,
                            runtime_digest=runtime_digest,
                            require_rust=is_rust,
                        )
                    )
                    if inputs:
                        inputs_progress(0, len(inputs))
                        await asyncio.wait_for(
                            download_inputs(
                                client,
                                dest,
                                inputs,
                                remaining,
                                revision=upstream,
                                progress=inputs_progress,
                            ),
                            100,
                        )

                self._install_activity = ("probe", None)
                raw = await self._run(
                    dest, *portable_command(dest, "--probe"), input_bytes=b"", timeout=25
                )
                try:
                    probe = json.loads(raw)
                except (ValueError, TypeError):
                    raise InstallIssue("probe_invalid", "运行包探针回执不是合法 JSON") from None
                if (
                    not isinstance(probe, dict)
                    or probe.get("ok", not is_rust) is not True
                    or is_rust
                    and (type(probe.get("schemaVersion")) is not int or probe["schemaVersion"] != 3)
                    or any(probe.get(key) != value for key, value in identity.fields().items())
                ):
                    raise InstallIssue(
                        "probe_version_mismatch",
                        "运行包探针的版本不符",
                        fingerprint=identity.fingerprint,
                        build=identity.data_version,
                    )

                name = "portable-rust-" + identity.fingerprint + "-" + tmp.name.rsplit("-", 1)[-1]
                candidate = self.root / name if is_rust else self._portable_legacy_release
                record = tmp / "active"
                record.write_text(
                    json.dumps(
                        {
                            "directory": name,
                            "fingerprint": identity.fingerprint,
                            "dataVersion": identity.data_version,
                        }
                    ),
                    encoding="utf-8",
                )
                async with self.lock:
                    if self.closed or self._configured_port not in (None, port):
                        raise EngineError(
                            ui("engine.ensure_portable.full_simulation_settings_have_changed")
                        )
                    dest.rename(candidate)
                    previous = self.portable_release
                    previous_identity = self.portable_identity
                    had_child = (
                        self.portable_child is not None and self.portable_child.returncode is None
                    )
                    self.portable_generation += 1
                    try:
                        await self._discard_child("portable_child")
                        self._managed_health["portable_child"] = _ManagedHealth(port=port)
                        await self._ensure_portable_locked(
                            port, candidate, identity, force_spawn=True
                        )
                        if is_rust:
                            record.replace(self._portable_active)
                    except BaseException:
                        await self._discard_child("portable_child")
                        self._managed_health["portable_child"] = _ManagedHealth(port=port)
                        shutil.rmtree(candidate, ignore_errors=True)
                        if had_child and not self.closed and self._configured_port in (None, port):
                            await self._ensure_portable_locked(port, previous, previous_identity)
                        raise
                    self.portable_release = candidate
                    self.portable_identity = identity
        except (
            EngineError,
            httpx.HTTPError,
            ValueError,
            asyncio.TimeoutError,
            OSError,
            KeyError,
            zipfile.BadZipFile,
        ) as exc:
            self._install_error = ("portable", _installation_issue(exc))
        finally:
            self._install_activity = None

    async def external_portable_health(self, port):
        try:
            value = await _portable_http(port, "/api/health", None, timeout=0.8)
        except EngineError as exc:
            if isinstance(port, _PortableRemote) and exc.detail_code == "engine_address_restricted":
                self._remote_policy_failure = portable_endpoint_key(port)
            raise
        if isinstance(
            port, _PortableRemote
        ) and self._remote_policy_failure == portable_endpoint_key(port):
            self._remote_policy_failure = None
        return self._validate_portable_health(value, None, require_fingerprint=False)

    async def _portable_health(self, port, *, require_fingerprint, identity=None):
        value = await portable_request(port, "/api/health", timeout=0.8)
        expected = identity or (self.portable_identity if require_fingerprint else None)
        return self._validate_portable_health(
            value, expected, require_fingerprint=require_fingerprint
        )

    @staticmethod
    def _validate_portable_health(value, expected, *, require_fingerprint):
        message = ui("engine.portable_health.local_standalone_engine_version_does_match")
        if (
            "schemaVersion" in value
            and (type(value["schemaVersion"]) is not int or value["schemaVersion"] != 3)
            or expected
            and value.get("buildLabel", expected.data_version) != expected.data_version
        ):
            raise EngineVersionMismatch(message)
        if (
            value.get("ok") is not True
            or "buildLabel" not in value
            or "schemaVersion" not in value
            or require_fingerprint
            and value.get("engineFingerprint") != expected.fingerprint
        ):
            raise EngineVersionMismatch(message)
        return value

    async def reconfigure_portable(self, port):
        """让过期请求退出，停止属于旧端口的安装或本机进程。"""
        if self._configured_port != port:
            self.portable_generation += 1
            self._external_portable_identities.clear()
        self._configured_port = port
        task = self.task
        if self._installing_port and self._installing_port != port and task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        async with self.lock:
            if self.portable_child is not None and self.portable_child_port != port:
                await self._discard_child("portable_child")

    async def ensure_portable(self, port):
        if isinstance(port, _PortableRemote):
            self._check_open()
            operation = _portable_operation.get()
            if operation is not None and operation.service is self and operation.port == port:
                operation.check()
                operation.verified_identity()
            else:
                _portable_receipt_identity(await self.external_portable_health(port))
                self._check_open()
            return
        async with self.lock:
            if self.closed:
                raise EngineError(
                    ui("engine.ensure_portable.engine_is_shutting_down"),
                    detail_code="manager_closing",
                )
            if self._configured_port is not None and port != self._configured_port:
                raise EngineError(
                    ui("engine.ensure_portable.full_simulation_settings_have_changed"),
                    detail_code="settings_changed",
                )
            if not self.portable_installed():
                return
            await self._ensure_portable_locked(port, self.portable_release, self.portable_identity)

    async def _ensure_portable_locked(self, port, release, identity, *, force_spawn=False):
        if self.portable_child is not None and self.portable_child_port != port:
            await self._discard_child("portable_child")
        if self._managed_health["portable_child"].port != port:
            self._managed_health["portable_child"] = _ManagedHealth(port=port)

        async def spawn():
            if force_spawn:
                try:
                    _, writer = await asyncio.wait_for(
                        asyncio.open_connection("127.0.0.1", port), 0.5
                    )
                except OSError:
                    pass
                else:
                    writer.close()
                    await writer.wait_closed()
                    raise EngineUnreachable(
                        ui("engine.ensure_healthy.managed_engine_failed_startup_check"),
                        detail_code="startup_check_failed",
                    )
            self._check_open()
            try:
                command = portable_command(release, "--port", str(port))
            except ValueError as exc:
                if not isinstance(exc, InstallIssue):
                    exc = InstallIssue("manifest_invalid", "独立引擎运行包清单无效")
                message = {"zh": str(exc)}.get(i18n.locale_spec().id) or ui(
                    "engine.ensure_portable.invalid_runtime"
                )
                raise EngineUnreachable(message, detail_code=exc.detail_code) from exc
            with (self.root / "install.log").open("ab") as log:
                proc = await asyncio.create_subprocess_exec(
                    *command,
                    cwd=release,
                    stdout=log,
                    stderr=log,
                    **_subprocess_kwargs(),
                )
            self.portable_child_port = port
            return proc

        async def probe():
            # 更新时要求新进程成功启动，避免命中同端口的其他进程。
            if force_spawn and self.portable_child is None:
                raise EngineUnreachable()
            if identity == self.portable_identity:
                return await self._portable_health(port, require_fingerprint=True)
            return await self._portable_health(port, require_fingerprint=True, identity=identity)

        await self._ensure_healthy(
            "portable_child",
            probe,
            spawn,
            attempts=80,
            interval=0.25,
            startup_timeout=20,
        )

    async def _install(self, cfg: dict):
        phase = "download"
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix="install-", dir=self.root) as tmp:
                dest = Path(tmp) / "source"
                dest.mkdir()
                await self._run(dest, "git", "init", "--quiet")
                await self._run(
                    dest, "git", "fetch", "--depth=1", "--no-tags", REPO + ".git", RELEASE
                )
                await self._run(dest, "git", "checkout", "--quiet", "--detach", RELEASE)
                phase = "build"
                await self._run(dest, "bash", "build.sh", timeout=1200)
                phase = "verify"
                raw = await self._run(
                    dest,
                    str(dest / f"target/release/{NAME}"),
                    input_bytes=b'{"path":"/healthz","body":{}}\n',
                )
                _version(_process_response(raw))
                if not self.installed():
                    dest.rename(self.release)
            phase = "start"
            local_cfg = dict(cfg)
            if engine_url(str(local_cfg.get("damage_engine_url") or DEFAULT_URL)) != DEFAULT_URL:
                # 已有服务的令牌只用于该服务。同机部署固定使用回环地址。
                local_cfg = {"damage_engine_url": DEFAULT_URL}
            await self.check(local_cfg)
        except (ValueError, OSError, asyncio.TimeoutError, KeyError) as exc:
            self._install_error = (phase, _installation_issue(exc))

    async def _run(self, cwd, *args, timeout=90, input_bytes=None):
        with (self.root / "install.log").open("ab") as log:
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=cwd,
                stdin=asyncio.subprocess.PIPE
                if input_bytes is not None
                else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE if input_bytes is not None else log,
                stderr=log,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                **_subprocess_kwargs(),
            )
            try:
                out, _ = await asyncio.wait_for(proc.communicate(input_bytes), timeout)
            finally:
                if proc.returncode is None:
                    await self._stop(proc)
            if proc.returncode:
                raise InstallIssue(
                    "process_failed", "引擎构建子进程失败", returncode=proc.returncode
                )
        return out

    @staticmethod
    async def _stop(proc):
        if proc.returncode is None:
            try:
                if sys.platform == "win32" or not hasattr(os, "killpg"):
                    proc.kill()
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()

    async def ensure_running(self, cfg):
        if (
            not self.installed()
            or engine_url(str(cfg.get("damage_engine_url") or DEFAULT_URL)) != DEFAULT_URL
        ):
            return
        async with self.lock:
            self._check_open()
            token = cfg.get("damage_engine_token") or ""
            if self.child is not None and token != self.token:
                await self._discard_child("child")
                self._managed_health["child"] = _ManagedHealth()

            async def probe():
                _version(await _request(cfg, "/healthz", timeout=0.6))

            async def spawn():
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "server.py",
                    cwd=self.release,
                    env={**os.environ, "WARFRAME_ENGINE_TOKEN": token},
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    **_subprocess_kwargs(),
                )
                self.token = token
                return proc

            await self._ensure_healthy("child", probe, spawn, attempts=15, interval=0.1)

    async def _discard_child(self, name):
        child = getattr(self, name)
        if child is not None:
            await self._stop(child)
            setattr(self, name, None)
        if name == "portable_child":
            self.portable_child_port = 0

    def _check_open(self):
        if self.closed:
            raise EngineError(
                ui("engine.ensure_running.manager_closing"), detail_code="manager_closing"
            )

    async def _ensure_healthy(
        self, name, probe, spawn, *, attempts, interval, startup_timeout=None
    ):
        """在生命周期锁内探活。只有本实例创建并保存的句柄可以终止。"""
        now = asyncio.get_running_loop().time
        health = self._managed_health[name]

        async def healthy():
            self._check_open()
            try:
                await probe()
            except EngineError:
                health.failures += 1
            else:
                health.last_success = now()
                health.failures = 0
            self._check_open()
            return health.failures == 0

        child = getattr(self, name)
        if child is not None and child.returncode is not None:
            await self._discard_child(name)
        if await healthy():
            return
        if getattr(self, name) is not None:
            while health.failures < 3:
                await asyncio.sleep(interval)
                if await healthy():
                    return
            await self._discard_child(name)
        self._check_open()
        if now() < health.restart_after:
            raise EngineError(
                ui("engine.ensure_healthy.engine_restart_pending_retry_shortly"),
                detail_code="restart_pending",
            )
        health.restart_after = now() + 5
        try:
            child = await spawn()
        except OSError:
            raise EngineUnreachable(
                ui("engine.ensure_healthy.cannot_start_managed_engine"), detail_code="start_failed"
            ) from None
        setattr(self, name, child)
        deadline = now() + startup_timeout if startup_timeout else None
        try:
            for _ in range(attempts):
                if child.returncode is not None or deadline is not None and now() >= deadline:
                    break
                if await healthy():
                    return
                await asyncio.sleep(interval)
            raise EngineUnreachable(
                ui("engine.ensure_healthy.managed_engine_failed_startup_check"),
                detail_code="startup_check_failed",
            )
        except BaseException:
            await self._discard_child(name)
            health.restart_after = now() + 5
            raise

    async def close(self):
        self.closed = True
        self.simulations.close()
        self.replays.close()
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        async with self.lock:
            await self._discard_child("child")
            await self._discard_child("portable_child")
