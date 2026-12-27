"""Explicit per-part lookups. No polling, automatic price fan-out or chat sends."""

from __future__ import annotations

import asyncio
import time

from . import drop_results
from .api_client import WarframeAPIError
from .formatters import build_whisper
from .market_contacts import public_name

from .expedition.catalog import Options
from .expedition.language import Language
from .expedition.planner import plan


def _drops(index, gear, part):
    t = Language(index.lang)
    data = drop_results.project(part.english, "item", index.lang)
    if data["outcome"] != "matches":
        raise ValueError("No matching drop record")
    return {
        "command": t("掉落 物品 ", "drops item ", "掉落 物品 ") + part.english,
        "rows": [
            {key: r.get(key) for key in ("name", "p", "listed", "group")} for r in data["rows"]
        ],
        "updated": data["updated"],
    }


def _plan(index, gear, part, squad):
    t = Language(index.lang)
    # This is a plan for the next copy only, not a probability of collecting
    # two copies or finishing the entire recipe. Reuse Expedition's exact DP.
    result = plan(index.planner, Options(gear.target, squad=squad, focus=part.index))
    extra = t(f" {squad}人 只看=", f" {squad}p focus=", f" {squad}人 只看=")
    cmd = t("远征 ", "wfplan ", "遠征 ") + gear.en + extra + str(part.index + 1)
    # A relic may be vaulted, in Baro's inventory or currently unlisted.
    # Offer one explicitly hypothetical opening for each relic, never count
    # those as additional rounds of the normal farming route.
    alternatives = []
    for label, slots in index.planner.items[gear.target]["relics"].items():
        if not any(pos == part.index for pos, _ in slots):
            continue
        sample = Options(gear.target, squad=squad, focus=part.index, rounds=1, stock=((label, 1),))
        step = plan(index.planner, sample)["route"][0]
        relic = t.relic(label)
        alternatives.append(
            {
                "relic": relic,
                "grade": t.grade(step["grade"]),
                "cost": step["cost"],
                "chance": round(step["hit"] * 100, 2),
                "command": cmd
                + t(" 1轮 库存=", " 1r stock=", " 1輪 庫存=")
                + relic.replace(" ", "")
                + "*1",
            }
        )
    alternatives.sort(key=lambda r: (-r["chance"], r["cost"], r["relic"]))
    return {
        "command": cmd,
        "squad": squad,
        "alternatives": alternatives,
        "chance": round(result["finish"] * 100, 2),
        "rows": [
            {
                "relic": t.relic(step["relic"]),
                "grade": t.grade(step["grade"]),
                "cost": step["cost"],
                "chance": round(step["hit"] * 100, 2),
            }
            for step in result["route"]
        ],
    }


def sellers(orders, item):
    pool = []
    for o in orders:
        if (
            not isinstance(o, dict)
            or o.get("order_type") != "sell"
            or o.get("visible", True) is not True
        ):
            continue
        user = o.get("user")
        name = public_name(user)
        price = o.get("platinum")
        quantity = o.get("quantity", 1)
        if (
            not name
            or user.get("status") not in ("online", "ingame")
            or type(price) is not int
            or price < 1
            or type(quantity) is not int
            or quantity < 1
        ):
            continue
        msg = build_whisper(o, item)
        if msg:
            pool.append(
                {
                    "name": name,
                    "price": price,
                    "count": quantity,
                    "ingame": user["status"] == "ingame",
                    "message": msg,
                }
            )
    pool.sort(key=lambda r: (not r["ingame"], r["price"], r["name"].casefold()))
    return pool[:6]


async def _market(index, part, client, platform):
    t = Language(index.lang)
    cmd = t("wm ", "wm ", "wm ") + part.english + " -" + platform
    result = {"command": cmd, "rows": [], "platform": platform}
    if client is None:
        result["unavailable"] = True
        return result
    try:
        orders, info = await client.wm_orders(part.key, platform)
        result.update(
            rows=sellers(orders, part.english),
            partial=bool(info.get("partial")),
            checked=int(time.time()),
        )
    except (WarframeAPIError, OSError, TimeoutError):
        result["unavailable"] = True
    return result


async def lookup(index, client, platform, blocked, args):
    source, key, squad = args["source"], args["part"], args["squad"]
    if (
        type(source) is not str
        or source not in ("drops", "wfplan", "wm")
        or source in blocked
        or "foundry" in blocked
        or type(key) is not str
        or key not in index.by_part
        or type(squad) is not int
        or squad not in range(1, 5)
    ):
        raise ValueError("Invalid link")
    gear, part = index.by_part[key]
    if part.built:
        raise ValueError("Follow a built component via its set")
    if source == "drops":
        result = await asyncio.to_thread(_drops, index, gear, part)
    elif source == "wfplan":
        result = await asyncio.to_thread(_plan, index, gear, part, squad)
    else:
        result = await _market(index, part, client, platform)
    return dict(result, part=part.key, source=source, target=gear.key)
