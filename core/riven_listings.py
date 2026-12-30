# -*- coding: utf-8 -*-
"""可选、匿名的 Riven.Market 首页挂单抓取（默认关闭）。

仅保留公开交易字段与可见游戏昵称；不保留原始 HTML、账号 ID、个人页链接或用户原始输入。
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from urllib.parse import quote

from . import paths
from .cache import TTLCache
from .market_contacts import public_name, riven_name

LIST_URL = "https://riven.market/_modules/riven/showrivens.php"
PLATFORMS = {"pc": "PC", "ps": "PS4", "xb": "XB1", "sw": "NSW"}
MAX_ROWS = 25
WINDOW_DAYS = 30
CACHE_SECONDS = 300
MIN_GAP = 15
MAX_BYTES = 256 * 1024
_STATS = {
    "Damage": "melee_damage",
    "Multi": "multishot",
    "Speed": "fire_rate",
    **{
        k: "damage_vs_" + k.lower()
        for k in ("Corpus", "Grineer", "Infested", "Orokin", "Scaldra", "Techrot")
    },
    **{
        k: k.lower() + "_damage"
        for k in ("Impact", "Puncture", "Slash", "Cold", "Electric", "Heat", "Toxin")
    },
    "Combo": "combo_duration",
    "CritChance": "crit_chance",
    "CritDmg": "crit_damage",
    "Slide": "slide_crit",
    "Finisher": "finisher_damage",
    "Flight": "projectile_speed",
    "Ammo": "ammo_max",
    "Magazine": "magazine_capacity",
    "Punch": "punch_through",
    "Reload": "reload_speed",
    "Range": "range",
    "StatusC": "status_chance",
    "StatusD": "status_duration",
    "Recoil": "recoil",
    "Zoom": "zoom",
    "InitC": "initial_combo",
    "ComboEfficiency": "heavy_attack_efficiency",
    "ComboGainExtra": "extra_combo_count",
    "AmmoEfficiency": "ammo_efficiency",
    **{
        k + "Damage": k.lower() + "_damage"
        for k in ("Blast", "Corrosive", "Gas", "Magnetic", "Radiation", "Viral", "Status")
    },
    "HeavyAttackWindUpSpeed": "melee_heavy_attack_charge",
    "MeleeDamageOnHeavyAttack": "melee_heavy_attack_damage",
    "ParryAngle": "melee_parry_angle",
    "ReloadWhileHolstered": "reload_holstered",
    "SlamAttackDamage": "melee_slam_damage",
    "WeakpointDamage": "weakpoint_damage",
    "WeakpointCriticalChance": "weakpoint_crit_chance",
}


@dataclass(frozen=True)
class Listings:
    rows: tuple[dict, ...] = field(default=(), repr=False)
    state: str = "ok"
    status: int | None = field(default=None, compare=False)
    checked_at: float | None = field(default=None, compare=False)

    @property
    def valid(self):
        return self.state in ("ok", "partial")


def _weapon_name(slug):
    # 仅允许随包武器词典中已登记的规范武器名发往第二来源站。
    index = paths.load_json(paths.PKG_DATA / "riven_weapon_index.json") or {}
    row = (index.get("weapons") or {}).get(slug) or {}
    name = (row.get("name") or "").replace(" ", "_")
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.&'-]{0,63}", name) else ""


def weapon_page(slug, platform):
    """仅构造公开武器目录页链接，绝不拼接解析出的卖家目标。"""
    weapon = _weapon_name(slug)
    code = PLATFORMS.get(platform)
    if not code or not weapon:
        return ""
    return f"https://riven.market/list/{code}/{quote(weapon, safe='')}"


def _number(value, maximum, minimum=0):
    if not re.fullmatch(r"[0-9]{1,9}", value or ""):
        raise ValueError
    n = int(value)
    if not minimum <= n <= maximum:
        raise ValueError
    return n


def _listing(data, weapon, position):
    from .parser import RIVEN_URL_COMPAT

    if (data.get("data-weapon") or "").replace(" ", "_").casefold() != weapon.casefold():
        raise ValueError
    price = _number(data["data-price"], 99999, 1)
    polarity = (data["data-polarity"] or "").lower()
    if polarity not in ("naramon", "madurai", "vazarin"):
        raise ValueError
    attrs = []
    seen = set()
    for slot in (1, 2, 3, 4):
        field_name = f"data-stat{slot}"
        name = data[field_name]
        if slot >= 3 and not name:
            continue
        sid = _STATS[name]
        slug = RIVEN_URL_COMPAT.get(sid, sid)
        raw = data[field_name + "val"]
        if slug in seen or not re.fullmatch(r"[+-]?[0-9]{1,5}(?:\.[0-9]{1,5})?", raw or ""):
            raise ValueError
        seen.add(slug)
        # 第 4 槽始终为负面词条（即使站点数值存成正数）。
        attrs.append({"url_name": slug, "positive": slot != 4, "value": abs(float(raw))})
    return {
        "id": f"rm:{position}",
        "_source": "rm",
        "buyout_price": price,
        "owner": {"status": "offline"},
        "item": {
            "name": riven_name(weapon, data.get("data-name")),
            "attributes": attrs,
            "re_rolls": _number(data["data-rerolls"], 999999),
            "mod_rank": _number(data["data-rank"], 8),
            "polarity": polarity,
        },
    }


class _ListingPage(HTMLParser):
    def __init__(self, weapon):
        super().__init__()
        self.weapon = weapon
        self.count = self.depth = 0
        self.rows = []
        self.header = ""
        self.current = None
        self.seller_depth = 0
        self.seller_seen = False
        self.seller_text = ""

    def _end_seller(self):
        # 公开 HTML 结构为 <div class="attribute seller">Alias<br>(rep)</div>，仅取首个文本节点。
        name = public_name({"ingame_name": self.seller_text.strip()})
        if name and self.current:
            self.current["owner"]["ingame_name"] = name
        self.seller_depth = 0
        self.seller_text = ""

    def handle_data(self, text):
        if self.seller_depth:
            if self.seller_text or len(text) > 128:
                self.seller_depth = 0
            else:
                self.seller_text = text
        elif not self.count and len(self.header) < 256:
            self.header += " " + text[:256]

    def handle_starttag(self, tag, attrs):
        if self.seller_depth:
            if tag == "br":
                self._end_seller()
            else:
                self.seller_depth = 0
        if tag != "div":
            return
        data = dict(attrs)
        css = set((data.get("class") or "").split())
        if "riven" in css and "data-weapon" in data:
            self.count += 1
            self.depth = 1
            self.seller_seen = False
            if self.count > MAX_ROWS:
                raise ValueError
            try:
                self.current = _listing(data, self.weapon, self.count)
            except (KeyError, ValueError):
                self.current = None
        elif self.depth:
            self.depth += 1
            if self.current and {"attribute", "seller"} <= css:
                if self.seller_seen:
                    self.current["owner"].pop("ingame_name", None)
                else:
                    self.seller_seen = True
                    self.seller_depth = self.depth
                    self.seller_text = ""
            if self.current and {"attribute", "online"} <= css:
                if "offline" not in css:
                    self.current["owner"]["status"] = "ingame" if "ingame" in css else "online"

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            if self.seller_depth == self.depth:
                self._end_seller()
            self.depth -= 1
            if not self.depth and self.current:
                self.rows.append(self.current)
                self.current = None


def parse_listings(html, weapon):
    page = _ListingPage(weapon)
    page.feed(html)
    page.close()
    if page.rows:
        state = "partial" if len(page.rows) != page.count else "ok"
        return Listings(tuple(page.rows), state)
    if not page.count and re.search(
        r"\bShowing Riven\b.*\bfrom 0 total\b", " ".join(page.header.split()), re.I
    ):
        return Listings()
    return Listings(state="invalid")


def _params(platform, weapon):
    return dict(
        baseurl="Lw==",
        platform=platform,
        limit=MAX_ROWS,
        recency=WINDOW_DAYS,
        veiled="false",
        onlinefirst="true",
        polarity="all",
        rank="all",
        mastery=16,
        weapon=weapon,
        stats="Any",
        neg="Any",
        price=99999,
        rerolls=-1,
        sort="price",
        direction="ASC",
        page=1,
    )


class RivenListings:
    """每次缓存未命中仅发起一次前台请求，供 wr 与 rm 共用。"""

    def __init__(self, stream):
        self._stream = stream
        self._cache = TTLCache(maxsize=32)
        self._lock = asyncio.Lock()
        self._until = 0.0

    async def query(self, slug, platform):
        weapon = await asyncio.to_thread(_weapon_name, slug)
        code = PLATFORMS.get(platform)
        if not code or not weapon:
            return Listings(state="unsupported")
        return await self._cache.get_or_fetch(
            f"{code}:{weapon}",
            CACHE_SECONDS,
            lambda: self._fetch(code, weapon),
            cache_if=lambda result: result.valid,
        )

    async def probe(self, platform, *, enabled, attempt):
        """复用与聊天查询相同的公开搜索、缓存与节流，不返回卖家信息。"""

        def skipped(reason, detail):
            return {
                "ok": False,
                "code": "connection.rm_" + reason,
                "params": {},
                "detail": detail,
                "attempts": [],
                "skipped_reason": reason,
            }

        if enabled is not True:
            return skipped("disabled", "双站查询已关闭，未测试。可在「设置 → 数据源」开启。")
        started = time.time()
        result = await self.query("rubico", platform)
        if result.state == "unsupported":
            return skipped("unsupported", "当前平台或测试词条不可用，未测试")
        if result.state == "cooldown" and result.status is None:
            return skipped("cooldown", "RM 请求进行中或处于冷却期，本次未发送请求")

        if result.valid and result.checked_at and result.checked_at < started:
            return {
                "ok": True,
                "code": "connection.rm_cached",
                "params": {},
                "detail": "5 分钟内已读到有效的挂单页，本次未重新请求",
                "attempts": [],
                "skipped_reason": "listing_cache",
                "checked_at": result.checked_at,
                "cached": True,
            }

        count = len(result.rows)
        code, detail = "rm_ok", f"挂单页正常，已解析 {count} 条挂单"
        if result.state == "partial":
            code, detail = "rm_partial", f"已解析 {count} 条挂单，部分条目无法解析"
        elif result.valid and not result.rows:
            code, detail = "rm_empty", "挂单页正常，当前样本没有挂单"
        elif result.state == "invalid":
            code, detail = "rm_invalid", "响应不是有效的挂单页，请稍后重试"
        elif result.status == 429:
            code, detail = "rm_limited", "RM 已限流，查询与测试均已暂停"
        elif not result.valid:
            code, detail = "unreachable", "所测通道未连通"
        return {
            "ok": result.valid,
            "code": "connection." + code,
            "params": {"count": count} if result.valid else {},
            "detail": detail,
            "attempts": [
                {
                    **attempt,
                    "label": "Riven.Market · " + PLATFORMS[platform] + " · Rubico",
                    "ok": result.valid,
                    "status": result.status,
                    "ms": max(0, int((time.time() - started) * 1000)),
                }
            ],
            "skipped_reason": "",
        }

    async def _fetch(self, code, weapon):
        from .sources.errors import WarframeAPIError
        from .sources.http import read_limited_body, wm_retry_after_seconds

        if self._lock.locked() or time.monotonic() < self._until:
            return Listings(state="cooldown")
        async with self._lock:
            self._until = time.monotonic() + MIN_GAP
            status = None
            try:
                async with self._stream(_params(code, weapon)) as response:
                    status = response.status_code
                    if status != 200:
                        gap = 900 if status == 429 else 60
                        if status in (401, 403, 410, 451):
                            gap = 3600
                        after = wm_retry_after_seconds(
                            response.headers.get("retry-after"), fallback=0
                        )
                        self._until = time.monotonic() + max(gap, after)
                        return Listings(
                            state="cooldown" if status == 429 else "unavailable", status=status
                        )
                    if (
                        response.headers.get("content-type", "").split(";")[0].strip().lower()
                        != "text/html"
                    ):
                        raise ValueError("Unexpected listings content type")
                    data = await read_limited_body(response, MAX_BYTES)
                result = parse_listings(data.decode("utf-8"), weapon)
                if not result.valid:
                    self._until = time.monotonic() + 900
                return replace(result, status=status, checked_at=time.time())
            except (WarframeAPIError, UnicodeError, ValueError, AssertionError):
                self._until = time.monotonic() + 900
                return Listings(state="invalid", status=status)
