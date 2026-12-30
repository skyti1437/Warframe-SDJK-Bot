"""On-demand public reads. The cache contains only allow-listed aggregates."""

import asyncio
import math
import re
import time
from collections.abc import Callable
from datetime import datetime
from ..api_client import WarframeAPIError
from .catalog import ERA_ORDER, TIERS, Catalog

TTL = {"world": 60, "market": 120}
STATES = {
    "disabled": "未开启",
    "idle": "尚未查询",
    "ok": "已读取",
    "empty": "暂无符合条件的结果",
    "limited": "服务限流，请稍后再试",
    "busy": "查询繁忙",
    "unavailable": "暂时不可用",
    "invalid": "来源数据异常",
    "stale": "来源快照已过期",
    "closed": "已停止",
}


class FeedError(Exception):
    def __init__(self, code="unavailable", wait=15):
        super().__init__(code)
        self.code = code
        self.wait = wait


class HostedReads:
    """Share the existing client, rate queue, backoff and validated world state."""

    def __init__(self, client, platform):
        self.client = client
        self.platform = platform

    async def read(self, kind, slug):
        client = self.client
        if kind == "world":
            return await client.fissures(self.platform)
        path = f"/orders/item/{slug}/top"
        try:
            envelope = await client._fetch_json(
                f"{client.wm_v2_base}{path}",
                ttl=0,
                headers={"language": "en", "platform": self.platform, "crossplay": "true"},
                retries=0,
                timeout=4,
                cache_key="expedition:" + slug,
                wm_rate_limit=True,
                validator=lambda data: client._validate_wm_v2(data, path),
            )
            return envelope["data"]
        except WarframeAPIError as exc:
            if str(exc) == client.WM_RATE_LIMIT_HINT:
                wait = client._wm_auction_cool_until - time.monotonic()
                raise FeedError("limited", max(1, wait)) from None
            raise FeedError() from None


def summarize_market(data):
    """Return prices only. Never pass through order, seller, item or platform IDs."""
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("sell"), list)
        or len(data["sell"]) > 5
    ):
        raise FeedError("invalid")
    asks = {"ingame": [], "online": []}
    valid = False
    for row in data["sell"]:
        if not isinstance(row, dict) or row.get("type") != "sell":
            continue
        price = row.get("platinum")
        quantity = row.get("quantity", 1)
        user = row.get("user")
        visible = row.get("visible", True)
        if not (
            type(visible) is bool
            and isinstance(user, dict)
            and user.get("status") in ("online", "ingame", "offline")
            and type(price) is int
            and 0 < price < 10_000_000
            and type(quantity) is int
            and quantity > 0
        ):
            continue
        valid = True
        if visible and user["status"] != "offline":
            asks[user["status"]].append(price)
    # A well-formed but offline/hidden book is a successful, empty quote.
    if data["sell"] and not valid:
        raise FeedError("invalid")
    for tier, prices in asks.items():
        if prices:
            return {"lowest": min(prices), "samples": len(prices), "status": tier}
    return {"lowest": None, "samples": 0}


def _timestamp(value):
    if isinstance(value, dict):
        ms = value.get("$date")
        if isinstance(ms, dict):
            ms = ms.get("$numberLong")
        if re.fullmatch(r"[0-9]{12,14}", str(ms)):
            return int(ms) / 1000
    if isinstance(value, str) and len(value) <= 40:
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if date.tzinfo is not None:
                return date.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return None


def summarize_world(data, catalog: Catalog, now: float):
    """Understand DE wire rows or the public plugin's normalized rows."""
    if isinstance(data, dict):
        stamp = data.get("Time")
        if type(stamp) not in (int, float) or not math.isfinite(stamp):
            raise FeedError("invalid")
        if not -90 <= now - stamp <= 300:
            raise FeedError("stale", 60)
        missions, storms = data.get("ActiveMissions"), data.get("VoidStorms", [])
        if not isinstance(missions, list) or not isinstance(storms, list):
            raise FeedError("invalid")
        rows = [(row, False) for row in missions] + [(row, True) for row in storms]
    elif isinstance(data, list):
        rows = [(row, row.get("isStorm") is True) for row in data if isinstance(row, dict)]
    else:
        raise FeedError("invalid")
    if len(rows) > 512:
        raise FeedError("invalid")
    tiers = {
        "VoidT1": "古纪",
        "VoidT2": "前纪",
        "VoidT3": "中纪",
        "VoidT4": "后纪",
        "VoidT6": "全能",
        "Omnia": "全能",
        **{k.title(): v for k, v in TIERS.items()},
    }
    result = []
    seen = set()
    for row, storm in rows:
        if not isinstance(row, dict):
            continue
        tier = row.get("Modifier") or row.get("ActiveMissionTier") or row.get("tier")
        node_key = row.get("Node") or row.get("nodeKey")
        if not isinstance(tier, str) or not isinstance(node_key, str):
            continue
        node = catalog.nodes.get(node_key)
        era = tiers.get(tier)
        if not node or not era:
            continue
        start = row.get("Activation", row.get("activation"))
        end = _timestamp(row.get("Expiry", row.get("expiry")))
        if start and ((_timestamp(start) or math.inf) > now):
            continue
        if not end or not now < end <= now + 86400:
            continue
        mission = row.get("MissionType") or row.get("missionCode")
        name = catalog.missions.get(mission, node[1]) if isinstance(mission, str) else node[1]
        hard = row.get("Hard", row.get("isHard", False)) is True
        identity = (era, node[0], name, hard, storm, end)
        if identity not in seen:
            seen.add(identity)
            result.append(
                {
                    "tier": era,
                    "node": node[0],
                    "type": name,
                    "hard": hard,
                    "storm": storm,
                    "expiry": int(end),
                }
            )
    return result


def relevant_fissures(rows, era, now):
    if era not in ERA_ORDER:
        return []
    active = [row for row in rows if row["tier"] in (era, "全能") and row["expiry"] > now]
    active.sort(
        key=lambda row: (
            row["expiry"] - now < 180,
            row["storm"],
            row["hard"],
            row["type"] not in ("捕获", "歼灭", "救援"),
            row["expiry"],
        )
    )
    return active[:4]


class Feeds:
    """One serialized flight per provider, no background polling or automatic retry."""

    def __init__(
        self,
        catalog,
        config,
        reader,
        clock: Callable = time.monotonic,
        wall: Callable = time.time,
    ):
        self.catalog = catalog
        self.config = config
        self.reader = reader
        self.clock, self.wall = clock, wall
        self.cache = {}
        self.flights = {}
        self.next_allowed = dict.fromkeys(TTL, 0.0)
        self.status = dict.fromkeys(TTL, "idle")
        self.closed = False

    def enabled(self, kind):
        return self.config.get("enable_fissures" if kind == "world" else "enable_prices") is True

    def health(self):
        return {
            kind: state if self.enabled(kind) else "disabled" for kind, state in self.status.items()
        }

    async def _load(self, kind, slug):
        try:
            raw = await asyncio.wait_for(self.reader.read(kind, slug), timeout=6)
            value = (
                summarize_market(raw)
                if kind == "market"
                else summarize_world(raw, self.catalog, self.wall())
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            problem = exc if isinstance(exc, FeedError) else FeedError()
            self.status[kind] = problem.code
            self.next_allowed[kind] = max(self.next_allowed[kind], self.clock() + problem.wait)
            return {"state": problem.code}
        self.status[kind] = "ok"
        self.cache[(kind, slug)] = (self.clock(), value)
        return {"state": "ok", "data": value, "age": 0}

    async def _get(self, kind, slug=""):
        if self.closed or not self.enabled(kind):
            return {"state": "closed" if self.closed else "disabled"}
        now = self.clock()
        for key, (start, _) in tuple(self.cache.items()):
            if now - start >= TTL[key[0]]:
                self.cache.pop(key)
        cached = self.cache.get((kind, slug))
        if cached:
            return {"state": "ok", "data": cached[1], "age": int(now - cached[0])}
        if kind in self.flights:
            pending_slug, task = self.flights[kind]
            if pending_slug != slug:
                return {"state": "busy"}
            return await asyncio.shield(task)
        if now < self.next_allowed[kind]:
            state = self.status[kind]
            wait = self.next_allowed[kind] - now
            return {
                "state": "busy" if state == "ok" else state,
                **({"wait": math.ceil(wait)} if math.isfinite(wait) and wait < 1e9 else {}),
            }
        self.next_allowed[kind] = now + (1.1 if kind == "market" else 10)
        task = asyncio.create_task(self._load(kind, slug))
        self.flights[kind] = (slug, task)
        task.add_done_callback(lambda _: self.flights.pop(kind, None))
        return await asyncio.shield(task)

    async def price(self, target, part):
        # Only slugs from the bundled, verified catalog can enter a request.
        slug = self.catalog.items[target]["slugs"][part]
        response = await self._get("market", slug)
        if response["state"] == "ok" and not response["data"]["samples"]:
            return {**response, "state": "empty"}
        return response

    async def fissures(self, label):
        response = await self._get("world")
        if response["state"] != "ok":
            return response
        now = self.wall()
        rows = relevant_fissures(response["data"], label[:2], now)
        return {**response, "data": rows, "now": int(now), "state": "ok" if rows else "empty"}

    async def close(self):
        self.closed = True
        tasks = [task for _, task in self.flights.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.cache.clear()
