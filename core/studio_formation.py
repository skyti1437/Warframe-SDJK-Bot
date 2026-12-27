"""Check the optional WFSim comparison against the server-built request."""

from __future__ import annotations

import math

from . import engine_scope

REVISION = "f8f0bf5cd0104877b74b53dcaf6b1ef8020282b6"
UNIFIED_REVISION = "b9cef4127b3132084debce011ededeecb627df55"
SHAPES = {"row": (5, 1), "column": (1, 5), "grid": (3, 3), "square": (5, 5)}

# Stable v19 failure codes. Earlier workers returned just a localized message.
_WORKER = {
    "worker_missing": (
        "引擎目录中缺少 wfsim-formation。",
        "引擎目錄中缺少 wfsim-formation。",
        "wfsim-formation is missing from the engine folder.",
    ),
    "worker_permission": (
        "没有权限运行群体试算组件。",
        "沒有權限執行群體試算元件。",
        "Permission to run the formation worker was denied.",
    ),
    "worker_start": (
        "群体试算组件启动失败。",
        "群體試算元件啟動失敗。",
        "Could not start the formation worker.",
    ),
    "worker_handshake": (
        "群体试算组件启动后未正确响应。",
        "群體試算元件啟動後未正確回應。",
        "The formation worker failed its startup check.",
    ),
    "worker_version": (
        "群体组件版本不匹配，请使用同一伤害引擎包。",
        "群體元件版本不符，請使用同一傷害引擎包。",
        "Use the formation worker from the same engine package.",
    ),
    "worker_protocol": (
        "群体试算返回的数据格式无效。",
        "群體試算傳回的資料格式無效。",
        "Invalid response from the formation worker.",
    ),
    "worker_disconnected": (
        "群体试算组件重试后仍断开。",
        "群體試算元件重試後仍中斷。",
        "The formation worker disconnected again after one retry.",
    ),
    "worker_timeout": (
        "群体试算超时，请减少模拟次数或靶数。",
        "群體試算逾時，請減少模擬次數或靶數。",
        "Formation timed out. Reduce the run count or group size.",
    ),
    "worker_input": (
        "群体配装输入过长。",
        "群體配置輸入過長。",
        "This loadout exceeds the formation input limit.",
    ),
}
_REASONS = {
    "群体试算组件不可用，请核对伤害引擎包版本": (
        "群體試算元件無法使用，請核對傷害引擎包版本。",
        "Formation worker unavailable. Check the engine package version.",
    ),
    "群体试算超时，建议减少模拟次数或靶数": _WORKER["worker_timeout"][1:],
    "群体配装输入过长": _WORKER["worker_input"][1:],
    "WFSim 暂无这件武器的唯一对应项": (
        "WFSim 無法唯一對應這件武器。",
        "No unique WFSim match for this weapon.",
    ),
    "WFSim 没有可核对的近战路线或连段": (
        "WFSim 沒有可核對的近戰路線或連段。",
        "WFSim has no matching melee route or combo.",
    ),
    "WFSim 此射击模式的对应关系未核实": (
        "此射擊模式尚未與 WFSim 核對。",
        "This firing mode has not been matched to WFSim.",
    ),
    "模块化部件尚未接入 WFSim 群体场景": (
        "WFSim 群體情境尚未支援模組化部件。",
        "Modular parts are not supported in WFSim group tests.",
    ),
    "WFSim 尚无对应的射击模式或连段": (
        "WFSim 尚無對應的射擊模式或連段。",
        "No matching WFSim firing mode or combo.",
    ),
    "WFSim 未收录当前架势与连段的组合": (
        "WFSim 未收錄此架式與連段組合。",
        "WFSim has no matching stance and combo.",
    ),
    "WFSim 此形态暂不支持充能循环": (
        "WFSim 此型態暫不支援充能循環。",
        "WFSim does not support a charge cycle for this form.",
    ),
    "WFSim 暂无对应的元素加成": (
        "WFSim 尚無對應的元素加成。",
        "WFSim has no matching progenitor bonus.",
    ),
    "WFSim 未给此武器分配紫卡池": (
        "WFSim 未提供此武器的裂罅詞條。",
        "WFSim has no Riven pool for this weapon.",
    ),
    "紫卡词条或组合不在该武器的 WFSim 词条池中": (
        "WFSim 未收錄此武器的裂罅詞條組合。",
        "WFSim has no matching Riven combination for this weapon.",
    ),
    "紫卡数值超出 WFSim 可核对范围": (
        "裂罅數值超出 WFSim 可核對範圍。",
        "Riven values exceed WFSim's supported range.",
    ),
    "WFSim 尚未模拟这张紫卡的全部词条": (
        "WFSim 尚未模擬此裂罅的全部詞條。",
        "WFSim does not model every stat on this Riven.",
    ),
    "WFSim 暂无该紫卡词条": ("WFSim 尚無此裂罅詞條。", "WFSim does not support this Riven stat."),
}


def reason_text(row, lang):
    if code := row.get("reasonCode"):
        if code in _WORKER:
            return _WORKER[code][{"tc": 1, "en": 2}.get(lang, 0)]
    reason = row["reason"]
    if lang not in ("tc", "en"):
        return reason
    if reason in _REASONS:
        return _REASONS[reason][lang == "en"]
    if reason.startswith("WFSim 没有可核对的卡片 · "):
        return (
            "WFSim has no match for an equipped card."
            if lang == "en"
            else "WFSim 未收錄已裝備的卡片。"
        )
    if reason.startswith("WFSim 等级不匹配 · "):
        return (
            "The equipped rank differs from WFSim." if lang == "en" else "裝備等級與 WFSim 不符。"
        )
    if lang == "en" and reason.isascii():
        return reason
    return (
        "Group test unavailable for this setup." if lang == "en" else "此配置暫時無法進行群體試算。"
    )


class InfluenceUnavailable(ValueError):
    def __init__(self, row):
        self.row = row
        super().__init__(self.label("zh"))

    def label(self, lang):
        prefix = {
            "en": "Melee Influence requires a group test. ",
            "tc": "近戰·侵染需要可用的群體試算。",
        }.get(lang, "近战·侵染需要可用的群体场景。")
        return prefix + reason_text(self.row, lang)


def _require(ok):
    if not ok:
        raise ValueError("群体场景或分靶数据与配装不一致，请重新计算。")


def _number(n):
    return type(n) in (int, float) and math.isfinite(n) and n >= 0


def _summary(raw, count, seconds):
    _require(type(raw) is dict)
    keys = ("effective", "effectiveDps", "stdEffective", "kills", "shots", "transforms")
    _require(all(_number(raw.get(k)) for k in keys))
    bodies = raw.get("bodies")
    _require(type(bodies) is list and len(bodies) == count)
    hits = []
    for body in bodies:
        _require(type(body) is dict and _number(body.get("effective")))
        _require(
            all(type(body.get(k)) in (int, float) and math.isfinite(body[k]) for k in ("x", "y"))
        )
        hits.append({k: body[k] for k in ("x", "y", "effective")})
    for expected in (raw["effectiveDps"] * seconds, math.fsum(v["effective"] for v in hits)):
        _require(math.isclose(raw["effective"], expected, rel_tol=1e-7, abs_tol=1e-5))
    return {**{k: raw[k] for k in keys}, "bodies": hits}


def _check_positions(single, crowd, settings):
    columns, rows = SHAPES[settings["layout"]]
    # WFSim uses centre coordinates and a 0.25 m body radius on both sides.
    front = settings["distance"] + 0.5
    gap = settings["spacing"]
    points = [
        ((col - columns // 2) * gap, front + row * gap)
        for row in range(rows)
        for col in range(columns)
    ]
    points[0], points[columns // 2] = points[columns // 2], points[0]
    for body, (x, y) in zip(single["bodies"] + crowd["bodies"], [points[0], *points], strict=True):
        _require(
            math.isclose(body["x"], x, abs_tol=1e-8) and math.isclose(body["y"], y, abs_tol=1e-8)
        )


def verified(receipt, request, engine):
    cfg = request.get("formation")
    if not cfg:
        return None
    raw = receipt.get("formation")
    _require(
        engine_scope.formation_option(engine)
        and type(raw) is dict
        and raw.get("revision")
        == (
            UNIFIED_REVISION
            if engine_scope.verified_model(engine) in engine_scope.UNIFIED_BUILDS
            else REVISION
        )
        and (
            cfg.get("target") not in ("crewman", "corrupted_crewman")
            or (engine_scope.contact_option(engine) and raw.get("contactDefenseV1") is True)
        )
        and raw.get("weapon") == request["weapon"]
        and raw.get("originalRivenSlot") == (request.get("riven") or {}).get("slot")
    )
    scene = request.get("scenario") or {}
    settings = {
        **cfg,
        "seconds": request["windowSeconds"],
        "level": request["level"],
        "steel": request["steelPath"],
        "head": request["headshotChance"],
        "distance": scene.get("distance") or 0,
        "aiming": scene.get("aiming", False),
        "invisible": scene.get("cloaked", False),
        "gaugeHeads": bool(
            scene.get("incarnonCycle")
            and (
                (scene.get("combatState") or {}).get("gaugeChargingHeadshots")
                or (
                    engine_scope.charge_aim_option(engine)
                    and (scene.get("combatState") or {}).get("aimHeadWhileCharging")
                )
            )
        ),
    }
    _require(raw.get("scenario") == settings and settings["layout"] in SHAPES)
    arcanes = request.get("arcanes") or []
    influence = [i for i, card in enumerate(arcanes) if card["path"] == engine_scope.INFLUENCE]
    if raw.get("available") is False:
        _require(type(raw.get("reason")) is str and 0 < len(raw["reason"]) <= 180)
        row = {"reason": raw["reason"], "scenario": settings}
        code = raw.get("reasonCode")
        if isinstance(code, str) and code in _WORKER:
            row["reasonCode"] = code
        if influence:
            raise InfluenceUnavailable(row)
        return row
    stance = (receipt.get("selection") or {}).get("stance") or {}
    expected_mods = (
        len(request.get("mods") or ()) + bool(request.get("exilus")) + bool(stance.get("path"))
    )
    riven = request.get("riven")
    slot = sum(card["slot"] < riven["slot"] for card in request["mods"]) if riven else None
    _require(
        raw.get("available") is True
        and raw.get("measuredU45V1", False) is engine_scope.mixed_option(engine)
        and raw.get("damagePoolsV1", False) is engine_scope.pool_option(engine)
        and raw.get("seed") == 121718
        and raw.get("cycle") is scene.get("incarnonCycle", False)
        and isinstance(raw.get("weaponId"), str)
        and raw["weaponId"]
        and type(raw.get("arcaneIds")) is list
        and len(raw["arcaneIds"]) == len(arcanes)
        and raw.get("arcaneRanks") == [card["rank"] for card in arcanes]
        and [i for i, key in enumerate(raw["arcaneIds"]) if key == "melee_influence"] == influence
        and type(raw.get("modIds")) is list
        and len(raw["modIds"]) == expected_mods
        and raw.get("rivenSlot") == slot
    )
    for i in influence:
        for section in (receipt, receipt["selection"]):
            cards = section.get("arcanes")
            _require(type(cards) is list and len(cards) == len(arcanes))
            card = cards[i]
            _require(
                card.get("path") == engine_scope.INFLUENCE
                and card.get("rank") == arcanes[i]["rank"]
                and card.get("applied") is True
                and card.get("appliedTo") == "formation"
                and card.get("mode") == "formation"
                and card.get("noRefresh") is True
                and card.get("excludeSource", False) is engine_scope.mixed_option(engine)
            )
    wheel = {}
    if engine_scope.mixed_option(engine) and request["weapon"] == engine_scope.MOTOVORE:
        _require(
            raw.get("physicalWheel") in engine_scope.WHEEL_TYPES
            and raw["physicalWheel"] == (receipt.get("moddedStats") or {}).get("physicalWheel")
            and _number(raw.get("rangeMeters"))
        )
        wheel["rangeMeters"] = raw["rangeMeters"]
    single = _summary(raw.get("single"), 1, settings["seconds"])
    crowd = _summary(raw.get("crowd"), math.prod(SHAPES[cfg["layout"]]), settings["seconds"])
    _check_positions(single, crowd, settings)
    notes = raw.get("notes")
    _require(
        type(notes) is list
        and len(notes) <= 16
        and all(type(s) is str and len(s) <= 200 for s in notes)
    )
    return {
        "scenario": settings,
        **wheel,
        "weaponId": raw["weaponId"],
        "sharedTalons": raw.get("sharedTalons", False),
        "single": single,
        "crowd": crowd,
        "notes": notes,
    }
