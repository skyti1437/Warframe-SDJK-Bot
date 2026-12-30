"""Create short-lived planning choices from one world-state clock and local player records."""

from __future__ import annotations

import asyncio
import re
import sqlite3
import time
from dataclasses import dataclass

from . import checklist, collection_catalog, formatters, today
from .activity_plan import Activity, Request, schedule
from .commands import directory
from .api_client import WarframeAPIError
from .expedition.catalog import TIERS
from .expedition.language import Language
from .player_cards import localized
from .worldstate.tiers import FISSURE_TIERS

_TASKS = {task.key: task for task in checklist.TASKS}
_BOUNTIES = {
    "OstronSyndicate": ("希图斯", "Cetus", "希圖斯"),
    "SolarisSyndicate": ("福尔图娜", "Fortuna", "福爾圖娜"),
    "EntratiSyndicate": ("殁世幽都", "Necralisk", "亡骸殿"),
    "HoldfastsSyndicate": ("扎里曼号", "Zariman", "扎日曼"),
}
_FAST = {
    "capture",
    "extermination",
    "exterminate",
    "rescue",
    "捕获",
    "捕獲",
    "歼灭",
    "殲滅",
    "救援",
    "mt_capture",
    "mt_extermination",
    "mt_rescue",
}
_LABEL = re.compile(r"[^\x00-\x1f\x7f<>⟦⟧\u202a-\u202e\u2066-\u2069]{1,64}")


@dataclass(frozen=True, slots=True)
class Plan:
    request: Request
    steps: tuple[Activity, ...]
    asof: int
    source: str
    fresh_until: int
    notices: tuple[str, ...]


def _safe(value):
    return value.strip() if isinstance(value, str) and _LABEL.fullmatch(value) else ""


def _capture(bundle, blocked, now, lang):
    """Keep a small allowlist only. Never pass raw upstream records to the UI."""
    data = today.summarize(bundle, blocked, now, lang)
    data["openings"] = []
    data["bounties"] = []
    if data["state"] != "ok":
        return data
    failed = set(bundle.get("_failed") or ())
    rows = bundle.get("fissures")
    if "fissures" not in blocked and data.get("hasFissures") and isinstance(rows, list):
        for row in rows[:256]:
            if not today._active(row, now) or row.get("isStorm") or row.get("isHard"):
                continue
            node = _safe(row.get("node"))
            tier = _safe(row.get("tier"))
            detail = {
                key: _safe(row.get(key))
                for key in ("missionCode", "missionType", "missionKey", "nodeKey")
            }
            if not node or tier not in FISSURE_TIERS:
                continue
            mission = _safe(formatters.fissure_mission_name(detail))
            if not mission:
                continue
            fast = any(
                detail[k].casefold() in _FAST for k in ("missionType", "missionKey", "missionCode")
            )
            data["openings"].append(
                (today._stamp(row["expiry"]), 5 if fast else 10, node, mission, tier)
            )
    rows = bundle.get("syndicateMissions")
    if "bounty" not in blocked and "syndicateMissions" not in failed and isinstance(rows, list):
        for row in rows[:96]:
            if (
                not today._active(row, now)
                or not isinstance(row.get("jobs"), list)
                or not row["jobs"]
            ):
                continue
            label = _BOUNTIES.get(_safe(row.get("syndicateKey")))
            if label:
                data["bounties"].append((today._stamp(row["expiry"]), localized(lang)(*label)))
    return data


async def _shop(host):
    # This method only reads a previously validated weekly cache. No polling or refetch.
    from .natahgasa import offer_label

    try:
        doc = await asyncio.wait_for(host.client.natahgasa_week(), timeout=1.5)
        if isinstance(doc, dict) and isinstance(doc.get("items"), list):
            end = today._stamp(doc.get("next_reset"))
            for item in doc["items"][:12]:
                if not isinstance(item, dict):
                    continue
                english = _safe(item.get("en"))
                label = _safe(
                    formatters.natahgasa_item_name(english, _safe(item.get("name")) or english)
                )
                if label and end:
                    return end, offer_label(label, item)
    except (WarframeAPIError, OSError, ValueError, TypeError, AttributeError, asyncio.TimeoutError):
        pass
    return 0, ""


async def _records(tools, event, lang, blocked, req):
    if not req.personal:
        return None, None, None, False
    try:
        owner = checklist.identity(event)
    except ValueError:
        return None, None, None, True
    progress = index = inventory = None
    missing = False
    if "checklist" not in blocked:
        try:
            progress = await tools.book.access(owner)
        except (sqlite3.Error, OSError, ValueError):
            missing = True
    if {"foundry", "mastery"} - blocked:
        try:
            index = await asyncio.to_thread(collection_catalog.catalog, lang)
            inventory = await tools.collection.shelf.access(owner, index)
        except (sqlite3.Error, OSError, ValueError, KeyError):
            missing = True
    return progress, index, inventory, missing


def _linked(index, item, parts, openings, lang):
    # A recorded missing part does not imply possession of a relic. The suggestion
    # names one compatible option, never claiming it is still farmable or owned.
    entry = index.planner.items.get(item.target)
    if not entry or not openings:
        return None
    need = {part.index: part for part, _ in parts if not part.built}
    possible = []
    for relic, slots in entry["relics"].items():
        for pos, rarity in slots:
            if pos not in need:
                continue
            for end, cost, node, mission, era in openings:
                if era != "Omnia" and TIERS.get(era.lower()) != relic[:2]:
                    continue
                possible.append(
                    (
                        not bool(index.planner.sources.get(relic)),
                        cost,
                        rarity,
                        end,
                        pos,
                        relic,
                        node,
                        mission,
                    )
                )
    if not possible:
        return None
    _, minutes, _, end, pos, relic, node, mission = min(possible)
    t = localized(lang)
    name = Language(lang).relic(relic)
    part = need[pos]
    reason = t(
        f"若有{name}，可在 {node} 开启",
        f"Open {name} at {node} if owned",
        f"若有{name}，可於 {node} 開啟",
    )
    cmd = (
        t("远征 ", "wfplan ", "遠征 ")
        + item.en
        + t(" 只看=", " focus=", " 只看=")
        + str(pos + 1)
        + t(" 1轮 库存=", " 1r stock=", " 1輪 庫存=")
        + name.replace(" ", "")
        + "*1"
    )
    return Activity(
        item.key,
        "gear",
        f"{item.name} · {part.name} / {mission}",
        minutes,
        87,
        reason,
        cmd,
        end,
        ("gear", "relic"),
        ("relic",),
    )


def _targets(index, inventory, blocked, lang, openings):
    if not index or not inventory:
        return []
    t = localized(lang)
    result = []
    count = 0
    for key in sorted(inventory.track) if "foundry" not in blocked else ():
        if not inventory.track[key] or key not in index.gear:
            continue
        item = index.gear[key]
        parts = [
            (part, part.need - inventory.stock.get(part.key, 0))
            for part in item.parts
            if part.need > inventory.stock.get(part.key, 0)
        ]
        if not parts:
            continue
        if not {"fissures", "wfplan"} & blocked:
            linked = _linked(index, item, parts, openings, lang)
            if linked:
                result.append(linked)
        part, n = parts[0]
        copy = t("缺件 ", "foundry ", "缺件 ") + item.en
        if item.target in index.planner.items and "wfplan" not in blocked:
            copy = (
                t("远征 ", "wfplan ", "遠征 ")
                + item.en
                + t(" 只看=", " focus=", " 只看=")
                + str(part.index + 1)
            )
        missing = sum(m for _, m in parts)
        why = t(
            f"你关注的目标还缺 {missing} 件，先查遗物来源",
            f"{missing} missing on your watchlist. Check relic sources first",
            f"關注目標還缺 {missing} 件，先查遺物來源",
        )
        result.append(
            Activity(
                key,
                "gear",
                f"{item.name} · {part.name} ×{n}",
                8,
                35 + int(missing == 1) * 9,
                why,
                copy,
                tags=("gear",),
            )
        )
        count += 1
        if count == 8:
            break
    if "mastery" not in blocked:
        gear = next(
            (
                index.gear[k]
                for k in sorted(inventory.stage)
                if inventory.stage[k] == 1 and k in index.gear and index.gear[k].masterable
            ),
            None,
        )
        if gear:
            result.append(
                Activity(
                    "level",
                    "mastery",
                    gear.name,
                    12,
                    32,
                    t(
                        "继续练级，完成后再手动登记",
                        "Keep leveling. Record the result when done",
                        "繼續練級，完成後再手動登記",
                    ),
                    t("精通 ", "mastery ", "精通 ") + gear.en,
                    tags=("mastery",),
                )
            )
    return result


def build(host, req, lang, now, blocked, world, shop, records):
    t = localized(lang)
    progress, index, inventory, missing = records
    excluded = (
        progress.done | progress.hidden if progress and "checklist" not in blocked else frozenset()
    )
    disabled = {t.command for t in checklist.TASKS if t.key in excluded}
    notices = []
    choices = []
    if missing and req.personal:
        notices.append(
            t("部分个人记录不可用", "Some personal records are unavailable", "部分個人記錄無法讀取")
        )
    if not req.personal and {"foundry", "mastery", "checklist"} - blocked:
        notices.append(
            t(
                "公共方案，加入「我的」可在本会话展示个人进度",
                "Public plan. Add mine to show your progress in this chat",
                "公共規劃，加「我的」可在此對話顯示個人進度",
            )
        )
    source = ""
    valid = 0
    valid_rows = []
    if world["state"] == "ok" and now < world["validUntil"]:
        source = world["source"] + " · " + world["date"]
        valid = world["validUntil"]
        if world["partial"]:
            notices.append(t("部分轮换缺失", "Some rotations unavailable", "部分輪換缺失"))
        for event in world["events"]:
            cmd = event["command"]
            if cmd in blocked | disabled or cmd not in ("sortie", "archon"):
                continue
            daily = cmd == "sortie"
            choices.append(
                Activity(
                    cmd,
                    cmd,
                    event["label"],
                    20 if daily else 28,
                    54 if daily else 56,
                    event["value"]
                    + " · "
                    + t("预留整组时间", "Allow time for the full set", "預留整組時間"),
                    directory.example_for(host, cmd),
                    event["until"],
                    ("daily" if daily else "weekly",),
                )
            )
        if "fissures" not in blocked:
            valid_rows = [
                v
                for v in sorted(world.get("openings", ()), key=lambda v: (v[1], v[0]))
                if v[0] > now + 60 * (v[1] + 1)
            ]
            for end, cost, node, mission, tier in valid_rows[:4]:
                text = formatters.tier_cn(tier) + " · " + mission
                choices.append(
                    Activity(
                        "relic",
                        "relic",
                        text,
                        cost,
                        31 if cost == 5 else 24,
                        node + t("，自备对应遗物", ". Bring a matching relic", "，自備對應遺物"),
                        directory.example_for(host, "fissures"),
                        end,
                        ("relic",),
                    )
                )
        if "bounty" not in blocked | disabled:
            for end, place in sorted(world.get("bounties", ()))[:4]:
                choices.append(
                    Activity(
                        "standing",
                        "standing",
                        t("赏金 · ", "Bounty · ", "賞金 · ") + place,
                        14,
                        32,
                        t(
                            "做一轮，顺带获取声望",
                            "One run toward standing",
                            "完成一輪，順帶取得聲望",
                        ),
                        directory.example_for(host, "bounty"),
                        end,
                        ("daily",),
                    )
                )
    elif world["state"] != "disabled":
        notices.append(
            t(
                "实时数据不可用，已排除限时战斗",
                "Live data unavailable. Timed missions omitted",
                "即時資料無法使用，已略過限時戰鬥",
            )
        )
    week = checklist.deadlines(now)["weekly"]
    if "natahgasa" not in blocked | disabled:
        end, label = shop
        if now < end <= week + 60 and label:
            choices.append(
                Activity(
                    "natahgasa",
                    "shop",
                    _TASKS["natahgasa"].name(lang),
                    3,
                    17,
                    t("核对本周材料 · ", "Check this week’s costs · ", "核對本週材料 · ") + label,
                    directory.example_for(host, "natahgasa"),
                    end,
                    ("weekly",),
                )
            )
        elif req.focus == "weekly":
            notices.append(
                t("周商店暂无有效货单", "No verified weekly wares", "週商店暫無有效貨單")
            )
    for key, cost, points, reason in (
        (
            "calendar",
            5,
            12,
            t(
                "选定本周奖励与下一项目标",
                "Review rewards and choose the next goal",
                "選定本週獎勵與下一項目標",
            ),
        ),
        (
            "teshin",
            3,
            10,
            t(
                "核对兑换清单和钢铁精华",
                "Check offers and your Steel Essence",
                "核對兌換清單與鋼韌精華",
            ),
        ),
        (
            "steel_circuit",
            18,
            26,
            t(
                "先看本周可选奖励，再推进一段",
                "Review rewards and make some progress",
                "先看本週可選獎勵，再推進一段",
            ),
        ),
        (
            "nightwave",
            10,
            13,
            t(
                "挑一项能和其他目标一起做的挑战",
                "Choose a challenge that overlaps another goal",
                "選一項可與其他目標一起做的挑戰",
            ),
        ),
    ):
        task = _TASKS[key]
        if task.command in blocked | disabled:
            continue
        choices.append(
            Activity(
                key,
                "shop" if key == "teshin" else key,
                task.name(lang),
                cost,
                points,
                reason,
                directory.example_for(host, task.command),
                week,
                ("weekly",),
            )
        )
    choices.extend(_targets(index, inventory, blocked, lang, valid_rows[:32]))
    steps = schedule(req, choices, now)
    if req.focus != "balanced" and not any(req.focus in step.tags for step in steps):
        notices.append(
            t(
                "当前没有合适的首选项目，已列替代方案",
                "No preferred activity fits. Showing alternatives",
                "目前沒有合適的優先項目，已列替代方案",
            )
            if steps
            else t("暂无可安排的首选项目", "No preferred activity fits", "暫無可安排的優先項目")
        )
    return Plan(req, steps, now, source, valid, tuple(notices))


async def create(tools, event, platform, lang, req: Request):
    host = tools.plugin
    before = directory.disabled_for(host, event)

    # Covers changes to group policy while the data requests were in flight.
    async def wares():
        if "natahgasa" in before:
            return 0, ""
        return await _shop(host)

    world, shop, records = await asyncio.gather(
        today.fetch(
            host,
            platform,
            before,
            lang,
            extract=_capture,
            commands={"sortie", "fissures", "bounty", "archon"},
        ),
        wares(),
        _records(tools, event, lang, before, req),
    )
    blocked = directory.disabled_for(host, event) | before
    if "today" in blocked:
        raise ValueError("Plan unavailable")
    return build(host, req, lang, int(time.time()), blocked, world, shop, records)
