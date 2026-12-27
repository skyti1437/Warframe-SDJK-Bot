"""配卡工作台。首次发送使用 compare_view_result，动作回调只接收平台认证的事件。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from collections import deque
from dataclasses import dataclass, field
from uuid import uuid4

from . import damage_engine as de
from . import engine_scope, i18n, progenitor_replay, studio_formation
from .commands.base import Reply
from .request_queue import QueueUnavailable
from .store import group_scope
from .ui_messages import ui

CALCULATE = "astrbot_plugin_warframe_sdjkbot:loadout_compare"
EXPLAIN = "astrbot_plugin_warframe_sdjkbot:loadout_explain"
CANCEL = "astrbot_plugin_warframe_sdjkbot:loadout_cancel"
VIEW_SPEC = {
    "name": "loadout-compare",
    "title": "配卡对比",
    "target": "chat_workbench",
    "version": 1,
    "actions": [CALCULATE, EXPLAIN, CANCEL],
}


def _scope(event, token):
    origin = getattr(event, "unified_msg_origin", None)
    sender = getattr(event, "get_sender_id", lambda: None)()
    if not all(isinstance(s, str) and s.strip() for s in (origin, sender)):
        return None
    return hashlib.sha256(json.dumps([token, origin, sender]).encode()).hexdigest()


@dataclass
class LoadoutCompareReply(Reply):
    """快照随 Reply 的页脚、按钮等 dataclasses.replace 操作保留。"""

    loadout_compare: dict = field(default_factory=dict, repr=False)


def _supports_view(event):
    return (
        getattr(getattr(event, "platform_meta", None), "support_ui_interaction", False) is True
        and callable(getattr(event, "view_result", None))
        and callable(getattr(event, "get_ui_interaction", None))
    )


def compare_view_result(event, reply):
    """发送层传入最终的 Reply。返回可 yield 的视图，普通卡返回 None。"""
    if not isinstance(reply, LoadoutCompareReply) or not _supports_view(event):
        return None
    data = reply.loadout_compare
    if data["scope"] != _scope(event, data["token"]):
        return None
    from .render import text_card

    try:
        return event.view_result(
            name=VIEW_SPEC["name"],
            title=VIEW_SPEC["title"],
            data=data,
            text=text_card(reply.title, reply.lines, reply.footer),
        )
    except (ValueError, TypeError):
        return None


async def fixed_lines_for_view(host, event, port, weapon, spec, overrides=None):
    """旧平台仍走原文字入口，工作台从同一次回放取得数据。"""
    if overrides is None and progenitor_replay.uses_bonus(weapon, spec):
        replay = await progenitor_replay.replay(host, port, weapon, spec)
        return replay.lines, replay if _supports_view(event) and _scope(event, "") else None
    args = (host, port, weapon, spec)
    if overrides is not None:
        args += (overrides,)
    interactive = _supports_view(event) and _scope(event, "")
    if interactive or engine_scope.is_cast(weapon.get("uniqueName")):
        replay = await de.portable_fixed_replay(*args)
        body = replay.request
        note = engine_scope.cast_notice(
            body.get("weapon"), body.get("fireMode"), i18n.current_lang(), replay.identity.fields()
        )
        lines = replay.lines
        if note and not note["blocked"]:
            lines = [*lines, note["text"]]
        return lines, replay if interactive else None
    return await de.portable_fixed_lines(*args), None


def _catalog(weapon, equipment):
    ancestry = {p.rstrip("/").casefold() for p in [weapon["path"], *weapon.get("ancestry", ())]}
    tags = {t.casefold() for t in weapon.get("compatTags", ())}
    choices = {}
    for name, rows in equipment["manualMods"].items():
        for row in rows:
            base = (row.get("compatibility") or "").rstrip("/").casefold()
            required = row.get("compatibilityTags") or ()
            if (
                (base and base not in ancestry)
                or (required and not any(t.casefold() in tags for t in required))
                or any(t.casefold() in tags for t in row.get("incompatibilityTags") or ())
                or type(row.get("maxRank")) is not int
                or row["maxRank"] < 0
            ):
                continue
            choices[row["path"]] = {"name": row.get("nameZh") or name, "maxRank": row["maxRank"]}
            if row.get("modFamily"):
                choices[row["path"]]["family"] = row["modFamily"]
    return choices


def _slots(rows, catalog):
    if type(rows) is not list or len(rows) > 8:
        raise ValueError("普通 MOD 最多八槽。")
    positions, paths = set(), set()
    for row in rows:
        if type(row) is not dict or row.keys() != {"slot", "path", "rank"}:
            raise ValueError("槽位仅接受位置、MOD 和等级。")
        slot, path, rank = row["slot"], row["path"], row["rank"]
        if type(slot) is not int or not 0 <= slot < 8 or slot in positions:
            raise ValueError("槽位越界或重复。")
        if (
            type(path) is not str
            or path not in catalog
            or (catalog[path].get("family") or path) in paths
        ):
            raise ValueError("MOD 必须来自这把武器的目录，且不能重复。")
        if type(rank) is not int or not 0 <= rank <= catalog[path]["maxRank"]:
            raise ValueError("MOD 等级超出目录范围。")
        positions.add(slot)
        paths.add(catalog[path].get("family") or path)
    return sorted((dict(row) for row in rows), key=lambda row: row["slot"])


def _pending(spec, replay, command):
    if command != "scandamage":
        return []
    from .loadout_ocr import _slot_label

    notes = [
        " ".join((_slot_label(row["id"]), ui("riven.build.unconfirmed")))
        for row in spec.get("loadout_slots", ())
        if row.get("state") not in {"installed", "empty", "locked"}
    ]
    if "loadout_slots" not in spec:
        notes.append("截图未记录的槽位待确认")
    if spec.get("simulation_panel_uncertain"):
        notes.append("截图面板与已确认槽位有差异，面板待确认")
    if replay.context == "optimized":
        notes.append("进化选择待确认，复算固定使用本次引擎选出的路线")
    return notes


def _weapon_panel(receipt, engine=None):
    """Only panel scalars and typed damage. Never forward raw paths or error text."""
    stats = receipt.get("moddedStats")
    if type(stats) is not dict:
        return None

    def valid(value):
        return type(value) in (float, int) and 0 <= value <= 1e18

    keys = (
        "totalDamage",
        "perProjectileDamage",
        "critChance",
        "critMultiplier",
        "statusChance",
        "fireRate",
        "multishot",
        "magazine",
        "reloadTime",
        "initial_combo",
        "combo_duration",
        "heavy_attack_efficiency",
        "charge_seconds",
        "bow_draw_seconds",
    )
    projected = {k: stats[k] for k in keys if valid(stats.get(k))}
    if (
        engine_scope.mixed_option(engine)
        and ((receipt.get("selection") or {}).get("weapon") or {}).get("path")
        == engine_scope.MOTOVORE
        and stats.get("physicalWheel") in engine_scope.WHEEL_TYPES
    ):
        projected["physicalWheel"] = stats["physicalWheel"]
    types = stats.get("damageTypes")
    if not all(k in projected for k in keys[:7]) or type(types) is not dict or len(types) > 32:
        return None
    if any(
        type(k) is not str
        or len(k) > 40
        or not k.startswith("DT_")
        or not k.isascii()
        or not k.replace("_", "").isalnum()
        or not valid(v)
        for k, v in types.items()
    ):
        return None
    if not math.isclose(sum(types.values()), projected["perProjectileDamage"], abs_tol=1e-5):
        return None
    return {
        **projected,
        "damageTypes": types.copy(),
        "continuous": stats.get("continuous") is True,
        "partial": bool(stats.get("unsupported") or stats.get("skipped") or receipt.get("skipped")),
    }


def _values(result, body, engine=None):
    """复核伤害指标及实际防御，任一缺失则整对作废。"""
    error = "工况或伤害回执不完整，请重新计算。"
    timeline = result["benchmarkTimeline"]
    context = timeline["context"]
    selection = result["selection"]
    target = result["targetDamage"]
    values = {
        "perShot": target["perShot"],
        "totalWindowDamage": timeline["totalWindowDamage"],
        "windowDps": timeline["windowDps"],
    }
    if engine_scope.pool_option(engine):
        layers = result.get("modelLayers") or {}
        if (
            not isinstance(layers, dict)
            or layers.get("damagePools") != "per-type-armour-pool-write-v1"
            or layers.get("slashToxinTicks") != "application-v1"
        ):
            raise ValueError(error)
        values["layerPerHit"] = target.get("layerPerHit")
        values["perHit"] = target.get("perHit")
    protection = timeline.get("contactDefense")
    if isinstance(protection, dict) and protection.get("helmetPerLife") == 100:
        values["helmetAbsorbed"] = protection["helmetAbsorbed"]
    defense = {k: target[k] for k in ("health", "armour", "shield", "overguard")}
    if not all(de._bounded_number(v) for v in (*values.values(), *defense.values())):
        raise ValueError(error)
    if (
        type(context["level"]) is not int
        or type(selection["targetLevel"]) is not int
        or type(selection["fireMode"]) is not int
        or not de._bounded_number(timeline["windowSeconds"], low=0.1, high=600)
        or not de._bounded_number((result.get("headshotMix") or {}).get("chance", 0), high=1)
        or type(result["loadoutValidation"]["valid"]) is not bool
        or any(type(m["slot"]) is not int for m in result["loadoutValidation"]["assignments"])
    ):
        raise ValueError(error)
    if not math.isclose(
        values["totalWindowDamage"] / body["windowSeconds"], values["windowDps"], rel_tol=1e-8
    ):
        raise ValueError(error)
    progenitor_replay.verify_bonus(result, body)
    enhancements = result["enemyEnhancements"]
    expected = {
        "eximus": False,
        "archimedea": False,
        "empowered": False,
        "magneticStacks": 0,
        "playerCount": None,
        **body["enemyEnhancements"],
    }
    if (
        not isinstance(enhancements, dict)
        or any(enhancements.get(k, v) != v for k, v in expected.items())
        or any(enhancements.get(k) != v for k, v in body["enemyEnhancements"].items())
        or enhancements != context["enhancements"]
        or enhancements != selection["enemyEnhancements"]
        or type(context["steelPath"]) is not bool
        or selection["steelPath"] is not body["steelPath"]
        or selection["enemy"]["path"] != body["enemy"]
        or selection["targetLevel"] != body["level"]
        or any(selection[k] != body.get(k, 0) for k in ("armourStrip", "elementalArmourStrip"))
        or (result.get("incarnonChoices") or {}) != (body.get("incarnonChoices") or {})
    ):
        raise ValueError(error)
    return values, defense


def _warnings(result):
    notes = []
    if result["loadoutValidation"]["valid"] is False:
        notes.append("当前极性下容量超限")
    if any(
        reason != "loadout-over-capacity"
        for section in (result, result["benchmarkTimeline"])
        for reason in section.get("unsupported") or ()
    ):
        notes.append("部分效果未计入估算")
    if any(
        card.get("path") == engine_scope.PLATED_ROUND and card.get("canTrigger") is False
        for card in result.get("arcanes") or ()
    ):
        notes.append("当前模式无法触发主要·镀金弹头")
    return notes


async def attach_compare_view(
    host, reply: Reply, event, replay: de.FixedReplay | None, spec, command
) -> Reply:
    """保留原文字卡及动作，同时携带由宿主保存的初始快照。"""
    if replay is None:
        return reply

    request = dict(replay.request)
    receipt = replay.receipt
    if route := receipt.get("incarnonChoices"):
        request["incarnonChoices"] = route
    innate = receipt.get("innateElement")
    if (
        isinstance(innate, dict)
        and isinstance(innate.get("damageType"), str)
        and de._bounded_number(innate.get("value"), low=0.25, high=0.60)
    ):
        request.setdefault("innateElement", innate["damageType"])
        request.setdefault("innateElementValue", innate["value"])
    choices = {}
    mods = request["mods"]
    try:
        choices = _catalog(replay.catalog_weapon, replay.equipment)
        mods = _slots(request["mods"], choices)
        values, defense = _values(receipt, request, replay.identity.fields())
        status = ""
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        # 保留原文字回执，工作台允许玩家用最新目录重算。
        values, defense = None, None
        status = "初始回执或目录缺项，请重新计算。"
    fixed = de.combat_condition_lines(request)
    if route:
        fixed.append("进化 " + " / ".join(route.values()))
    special = [("扩展槽", receipt.get("exilus")), ("架势", receipt["selection"].get("stance"))]
    special.extend(("赋能", row) for row in receipt.get("arcanes", ()) if row["applied"])
    for label, row in special:
        if row and row.get("rank") is not None:
            fixed.append(
                ui(
                    "engine.fixed_reply.rank_2",
                    label=label,
                    name=de._equipment_label(row),
                    rank=row["rank"],
                )
            )
    try:
        cid = await host.context.conversation_manager.get_curr_conversation_id(
            event.unified_msg_origin
        )
    except Exception:
        cid = None
    token = uuid4().hex
    data = {
        "token": token,
        "conversation": hashlib.sha256(cid.encode()).hexdigest() if cid else None,
        "fixed": fixed,
        "unconfirmedSlots": command == "scandamage" and "loadout_slots" not in spec,
        "scope": _scope(event, token),
        "lang": i18n.current_lang(),
        "command": command,
        "revision": 1,
        "engine": replay.identity.fields(),
        "request": request,
        "catalog": choices,
        "weapon": replay.weapon_name,
        "mode": replay.mode_label,
        "enemy": replay.target_name,
        "defense": defense,
        "initial": values,
        "weaponPanels": {
            "a": _weapon_panel(receipt, replay.identity.fields()) if values is not None else None
        },
        "b": mods,
        "comparison": None,
        "pending": _pending(spec, replay, command),
        "warningsA": _warnings(receipt),
        "compressionA": engine_scope.compression_detail(receipt, replay.identity.fields()),
        "chipflipA": engine_scope.chipflip_detail(receipt, replay.identity.fields()),
        "explained": False,
        "cancellable": False,
        "status": status,
    }
    return LoadoutCompareReply(**vars(reply), loadout_compare=data)


async def _check_engine(port, identity):
    # simulate 回执可以只有 buildLabel，另读健康回执区分同数据版的不同引擎。
    health = await de.portable_request(port, "/api/health", timeout=2)
    de.EngineService._validate_portable_health(health, identity, require_fingerprint=True)


def _difference(a, b, catalog, rivens=(None, None)):
    def describe(row):
        if row and "riven" in row:
            card = row["riven"]
            return {"name": "紫卡", "rank": card.get("rank", 8)}
        if row:
            return {"name": catalog[row["path"]]["name"], "path": row["path"], "rank": row["rank"]}
        return None

    left, right = ({row["slot"]: row for row in side} for side in (a, b))
    for side, card in zip((left, right), rivens, strict=True):
        if card and type(card.get("slot")) is int:
            side[card["slot"]] = {"riven": card}
    return [
        {"slot": slot, "a": describe(left.get(slot)), "b": describe(right.get(slot))}
        for slot in sorted(left.keys() | right.keys())
        if left.get(slot) != right.get(slot)
    ]


@de.portable_operation
async def _compare(host, port, event, data, edited):
    service = host.damage_engine
    identity = de.current_portable_identity()
    if identity.fields() != data["engine"]:
        raise de.EngineVersionMismatch("引擎已切换，请重新发送伤害指令。")
    body = data["request"]
    async with service.replays.slot(wait_timeout=12):
        _check_command(host, event, data["command"])
        await service.ensure_portable(port)
        await _check_engine(port, identity)
        weapons, _, equipment = await de._portable_catalog(service, port)
        weapon = weapons.get(body["weapon"])
        if not weapon or not any(
            m.get("available") and m["index"] == body["fireMode"] for m in weapon["fireModes"]
        ):
            raise ValueError("目录无法确认武器或攻击模式，请重新发送伤害指令。")
        catalog = _catalog(weapon, equipment)
        a, b = _slots(body["mods"], catalog), _slots(edited, catalog)
        result = await compare_pair(
            host,
            event,
            port,
            data["command"],
            identity,
            [{**body, "mods": a}, {**body, "mods": b}],
            catalog,
            data["defense"],
        )
        return {**result, "b": b, "catalog": catalog}


async def compare_pair(host, event, port, command, identity, pair, catalog, baseline_defense=None):
    """The caller holds a replay slot. Publish nothing until both receipts agree."""
    sides = []
    panels = []
    compression = []
    chipflip = []
    formations = []
    tick_rows = []
    rules = engine_scope.tick_fields(identity.fields()).values()
    enabled = {
        rule
        for rule in rules
        if any(((req.get("scenario") or {}).get("combatState") or {}).get(rule) for req in pair)
    }
    for request in pair:
        _check_command(host, event, command)
        receipt = await de._finish_compute(de.portable_request(port, "/api/simulate", request))
        formations.append(studio_formation.verified(receipt, request, identity.fields()))
        de.validate_fixed_replay(receipt, request)
        if engine_scope.measured(identity.fields()):
            engine_scope.validate_transition(receipt, request)
        values, defense = _values(receipt, request, identity.fields())
        panels.append(_weapon_panel(receipt, identity.fields()))
        scenario = receipt["selection"].get("scenario") or {}
        used = {
            k: scenario[k] for k in de.PortableCombatScenario.__optional_keys__ if k in scenario
        }
        if enabled:
            tick_rows.append(
                engine_scope.tick_breakdown(receipt, radial="radialStatusClock" in enabled)
            )
            # validate_transition has checked the per-side rule. All other combat
            # conditions still have to match, including fuel and terminal distance.
            shared = dict(used.pop("combatState", None) or {})
            for rule in rules:
                shared.pop(rule, None)
            if shared:
                used["combatState"] = shared
        if (
            request.get("stancePath")
            and (receipt["selection"].get("stance") or {}).get("path") != request["stancePath"]
        ):
            raise ValueError("所选架势未生效，请重新选择。")
        sides.append((values, defense, used, _warnings(receipt)))
        compression.append(engine_scope.compression_detail(receipt, identity.fields()))
        chipflip.append(engine_scope.chipflip_detail(receipt, identity.fields()))
        await _check_engine(port, identity)
    (left, defense_a, scenario_a, warnings_a), (right, defense_b, scenario_b, warnings_b) = sides
    if any(formations):
        if not all(formations) or formations[0]["scenario"] != formations[1]["scenario"]:
            raise ValueError("群体试算需要使用相同的阵形和靶标。")
        if pair[0] == pair[1] and formations[0] != formations[1]:
            raise ValueError("相同配装的群体回执不一致。")
    if scenario_a != scenario_b:
        raise ValueError("两次回执的战斗条件不同。")
    if pair[0] == pair[1] and (
        left != right or chipflip[0] != chipflip[1] or (tick_rows and tick_rows[0] != tick_rows[1])
    ):
        raise ValueError("相同配装的两次回执数值不同。")
    if defense_a != defense_b or (baseline_defense is not None and defense_a != baseline_defense):
        raise ValueError("两次回执的实际防御不同，请重新计算。")
    metrics = {}
    for key, baseline in left.items():
        delta = right[key] - baseline
        relative = delta / baseline if baseline else None
        if not math.isfinite(delta) or (relative is not None and not math.isfinite(relative)):
            raise ValueError("伤害差值超出范围，请重新计算。")
        metrics[key] = {"a": baseline, "b": right[key], "delta": delta, "relative": relative}
    return {
        "defense": defense_a,
        "initial": left,
        "weaponPanels": dict(zip(("a", "b"), panels, strict=True)),
        "warningsA": warnings_a,
        "compressionA": compression[0],
        "chipflipA": chipflip[0],
        "comparison": {
            "id": uuid4().hex,
            "metrics": metrics,
            "slots": _difference(
                pair[0]["mods"],
                pair[1]["mods"],
                catalog,
                (pair[0].get("riven"), pair[1].get("riven")),
            ),
            "warningsB": warnings_b,
            "compressionB": compression[1],
            "chipflipB": chipflip[1],
            **({"tickRows": tick_rows} if tick_rows else {}),
            **({"formations": formations} if any(formations) else {}),
        },
    }


@dataclass
class _Actions:
    busy: set = field(default_factory=set)
    runs: dict = field(default_factory=dict)
    submitted: deque = field(default_factory=lambda: deque(maxlen=256))
    closed: bool = False


def _actions(host):
    if (actions := getattr(host, "_loadout_compare_actions", None)) is None:
        actions = host._loadout_compare_actions = _Actions()
    return actions


def _check_command(host, event, command):
    from .webpanel import _global_disabled_commands

    if _actions(host).closed:
        raise ValueError("工作台已关闭。")
    groups = getattr(host, "groups", None)
    if (
        command not in {"damage", "scandamage"}
        or command in _global_disabled_commands(host.cfg)
        or (groups is not None and command in groups.disabled_commands(group_scope(event, groups)))
    ):
        raise ValueError("本会话的来源指令已关闭。")


async def _watch(actions, key, run):
    try:
        await run.result()
    except Exception:
        pass  # 宿主管理模型输出，工作台保留数值。
    finally:
        if key in actions.runs and actions.runs[key][0] is run:
            actions.runs.pop(key)


async def _explain(host, event, data, actions, key):
    pair = data["comparison"]
    if not pair:
        return "请先复算 A、B。"
    ticket = (key, pair["id"])
    if data["explained"] or ticket in actions.submitted or key in actions.runs:
        return "解释已提交，可在当前会话查看。"
    try:
        from astrbot.api.agents import PlainInput

        origin = event.unified_msg_origin
        cid = await host.context.conversation_manager.get_curr_conversation_id(origin)
        if data["conversation"] and (
            not cid or hashlib.sha256(cid.encode()).hexdigest() != data["conversation"]
        ):
            return "对话已切换，请在当前对话重新打开配装。"
        if not cid or actions.closed:
            return "当前会话无法提交解释，仍可查看对比。"
        _check_command(host, event, data["command"])
        # 输入仅取服务端已确认的槽位和数值。缺项、原图、OCR 原文及玩家输入不进入 turn。
        summary = {
            "metrics": pair["metrics"],
            "slots": pair["slots"],
            "windowSeconds": data["request"]["windowSeconds"],
        }
        instruction = {
            "en": "Explain in English how B differs from A under the same conditions. "
            "Relative changes are ratios. A null ratio means a zero baseline. "
            "Use only differences supported by the figures.",
            "tc": "請用繁體中文解釋在相同條件下，B 相對於 A 的變化。relative 為相對變化比例，空值代表基準為零。只解釋有數值依據的差異。",
        }.get(
            data.get("lang"),
            "请根据同一工况的复算解释 B 相对 A 的变化。relative 为相对变化比例，空值表示基线为零。只解释有数值依据的差异。",
        )
        prompt = instruction + "\n" + json.dumps(summary, ensure_ascii=False, allow_nan=False)
        run = await host.context.agent.run_turn(
            umo=origin, conversation_id=cid, input_message=[PlainInput(text=prompt)]
        )
        if actions.closed:
            await run.cancel()
            return "工作台已关闭。"
        actions.submitted.append(ticket)
        actions.runs[key] = run, asyncio.create_task(_watch(actions, key, run))
        data["explained"] = True
        return "解释已提交，结果将发到当前会话。"
    except Exception:
        return "当前无法提交模型解释，可继续查看数值对比。"


async def handle_compare_action(host, event, *, editor=None):
    """在 ui_action 处理器中 yield await handle_compare_action(self, event)。"""
    view_spec = editor.VIEW_SPEC if editor else VIEW_SPEC
    calculate, explain, cancel = view_spec["actions"]
    action = event.get_ui_interaction()
    view = getattr(action, "view", None)
    scope = _scope(event, view.data.get("token")) if view else None
    if (
        not scope
        or getattr(action, "source", None) != "view"
        or not getattr(view, "id", None)
        or view.name != view_spec["name"]
        or view.version != view_spec["version"]
        or action.action_id not in view_spec["actions"]
        or not action.interaction_id
        or view.data.get("scope") != scope
        or view.data.get("instance", view.id) != view.id
    ):
        raise ValueError("工作台与当前会话或操作者不匹配。")
    if editor:
        editor.authorize(host, event, view.data)
    payload = action.data
    fields = (
        {"revision", "draft" if editor else "slots"}
        if action.action_id == calculate
        else {"revision"}
    )
    if type(payload) is not dict or payload.keys() != fields:
        raise ValueError("无效的工作台动作参数。")
    revision = payload["revision"]
    if type(revision) is not int or revision != view.revision or revision != view.data["revision"]:
        raise ValueError("工作台已更新，请刷新后再操作。")
    state = {**view.data, "instance": view.id, "revision": revision + 1, "error": ""}
    key = (scope, view.id)
    actions = _actions(host)
    if key in actions.busy or actions.closed:
        raise ValueError("工作台繁忙或已关闭，请稍后重试。")
    actions.busy.add(key)
    try:
        if action.action_id != cancel:
            _check_command(host, event, state["command"])
        if action.action_id == calculate:
            state.update(comparison=None, explained=False)
            try:
                if not editor:
                    state["b"] = _slots(payload["slots"], state["catalog"])
                if not de.engine_ready(host.cfg, host.damage_engine):
                    raise ValueError("伤害引擎未就绪。")
                port = de.portable_endpoint(host.cfg, host.damage_engine)
                result = (
                    await editor.compare(host, port, event, state, payload["draft"])
                    if editor
                    else await _compare(host, port, event, state, state["b"])
                )
                state.update(result)
                status = "已按相同工况复算。"
            except de.EngineVersionMismatch:
                status = "引擎身份已变化或无法确认，请重新发送伤害指令并复算。"
            except (ValueError, QueueUnavailable) as exc:
                status = "未完成两侧复算，请重新计算。"
                state["error"] = editor.safe_error(exc) if editor else str(exc)
            except (TypeError, KeyError, AttributeError, IndexError, ArithmeticError):
                status = "引擎回执损坏，请重新计算。"
        elif action.action_id == explain:
            status = await _explain(host, event, state, actions, key)
        elif key in actions.runs:
            run, watcher = actions.runs[key]
            try:
                await run.cancel()
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
                actions.runs.pop(key, None)
                status = "已取消解释。"
            except Exception:
                status = "取消未获确认，请重试。"
        else:
            status = "当前没有运行中的解释。"
        state.update(status=status, cancellable=key in actions.runs)
        return event.view_result(data=state)
    finally:
        actions.busy.discard(key)


async def close_compare(host):
    """插件停止时取消实际模型回合，等待本地结果监听退出。"""
    actions = _actions(host)
    actions.closed = True
    runs = list(actions.runs.values())
    await asyncio.gather(*(run.cancel() for run, _ in runs), return_exceptions=True)
    for _, watcher in runs:
        watcher.cancel()
    await asyncio.gather(*(watcher for _, watcher in runs), return_exceptions=True)
    actions.runs.clear()
