"""Warframe Market v2 物品、报价、套装和杜卡德目录。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
from typing import Any, Optional
from urllib.parse import quote

from .. import i18n, paths
from ..logging_compat import logger

from .auctions import MarketAuctions
from .catalog import _name_en_zh, _norm_name_key, localize_variant_en
from .endpoints import DATA_DIR, TTL_WM_DUCATS, TTL_WM_ITEMS, TTL_WM_ORDERS, _WM_PLATFORM
from .errors import WarframeAPIError
from .market_names import (
    _RIVEN_QUERY_TABLES,
    _RivenWeapons,
    _WMItems,
    _tc_wm_display,
    _valid_wm_item,
    _valid_wm_names,
    _wm_item_rows,
)
from .market_search import MarketSearch
from .rankings import MarketRankings


class RewardPrices(dict):
    def __init__(self, prices, identities):
        super().__init__(prices)
        self.identities = identities


class MarketSource(MarketSearch, MarketAuctions, MarketRankings):
    # WM 上游抖动时的重试节奏（2026-10-26 立，源于线上日志实测）：
    #   ① **429 不做重试** —— WM 的限速是「约 90 s 窗口内约 8 次」的**整窗**封禁
    #      （2026-10-25 实测：+0/+30/+60 s 仍 429、+90 s 才恢复）。原先 1.2 s / 2.4 s
    #      的退避重试必然再吃一次 429 —— 既救不回这次请求，又把封禁窗口拖得更长、
    #      给已经吃紧的上游再加压。⇒ 直接把可执行的提示抛给用户。
    #   ② 超时 / 5xx 的退避**逐次拉长**（5 s、10 s，带抖动）—— 上游偶发整段故障实测
    #      持续 45–120 s（期间 ReadTimeout 与 504 交替），0.6 s 级退避会让三次尝试
    #      全落在**同一个**坏窗口里，等于没重试。
    WM_RETRY_BACKOFF_S = 5.0

    # 提示不写具体次数：「90 s 约 8 次」只在 /auctions/search 上实测过，其它 WM 接口标称约 3 次/秒
    WM_RATE_LIMIT_HINT = "warframe.market 限速，请稍后再试"

    WM_AUCTION_COOLDOWN_S = 90

    # 所有前后台WM请求共享：普通0.35秒/次；拍卖最多短时2次，持续15秒补1次。
    # 拍卖等待不占HTTP槽，最多3个在途；有效Retry-After绝不截短。
    WM_MIN_INTERVAL_S = 0.35

    WM_AUCTION_CAPACITY = 2.0

    WM_AUCTION_REFILL_S = 15.0

    LICH_CATEGORY_LIMIT = 128

    MARKET_TABLE_LIMIT = 4

    async def _wm_acquire(self, auction: bool, timeout: Optional[float] = None) -> None:
        """在出口同时预留全局间隔、拍卖额度和在途槽；等待时不占锁或槽。"""
        budget = (
            self._wm_gate_timeout
            if timeout is None
            else min(self._wm_gate_timeout, max(0.0, timeout))
        )
        deadline = time.monotonic() + budget
        busy = "warframe.market 请求额度繁忙，请稍后再试"
        while True:
            self._ensure_open()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WarframeAPIError(busy)
            async with self._wm_lock:
                now = time.monotonic()
                if now < self._wm_auction_cool_until:
                    raise WarframeAPIError(self.WM_RATE_LIMIT_HINT)
                self._wm_auction_tokens = min(
                    self.WM_AUCTION_CAPACITY,
                    self._wm_auction_tokens
                    + max(0.0, now - self._wm_auction_updated) / self.WM_AUCTION_REFILL_S,
                )
                self._wm_auction_updated = now
                # 单调时钟浮点舍入可能留下不足一个时钟精度的尾差，避免零进度忙转。
                if math.isclose(self._wm_auction_tokens, 1.0, rel_tol=0.0, abs_tol=1e-10):
                    self._wm_auction_tokens = 1.0
                delay = max(0.0, self._wm_last + self.WM_MIN_INTERVAL_S - now)
                if auction:
                    delay = max(delay, (1.0 - self._wm_auction_tokens) * self.WM_AUCTION_REFILL_S)
            if delay > 0:
                await asyncio.sleep(min(delay, remaining))
                continue
            # 仅等待Semaphore本身，不把已经预留额度/槽的整段逻辑放进子任务。
            # asyncio.Semaphore取消获取会归还已唤醒但尚未认领的槽。
            try:
                await asyncio.wait_for(self._wm_slots.acquire(), timeout=remaining)
            except asyncio.TimeoutError as exc:
                self._ensure_open()
                raise WarframeAPIError(busy) from exc
            reserved = False
            try:
                self._ensure_open()
                async with self._wm_lock:
                    now = time.monotonic()
                    if now >= deadline:
                        raise WarframeAPIError(busy)
                    if now < self._wm_auction_cool_until:
                        raise WarframeAPIError(self.WM_RATE_LIMIT_HINT)
                    if now < self._wm_last + self.WM_MIN_INTERVAL_S:
                        continue
                    if auction and self._wm_auction_tokens < 1.0:
                        continue
                    self._wm_last = now
                    if auction:
                        self._wm_auction_tokens -= 1.0
                    reserved = True
                    return
            finally:
                if not reserved:
                    self._wm_slots.release()

    async def _wm_try_acquire(self) -> str:
        """探测专用：在同一锁下立即预留普通 WM 请求，绝不排队。"""
        self._ensure_open()
        if self._wm_lock.locked():
            return "wm_quota_busy"
        async with self._wm_lock:
            now = time.monotonic()
            if now < self._wm_auction_cool_until:
                return "cooldown"
            if now < self._wm_last + self.WM_MIN_INTERVAL_S or self._wm_slots.locked():
                return "wm_quota_busy"
            # 锁定期间、已确认槽可用；Semaphore.acquire 的立即路径不让出执行权。
            await self._wm_slots.acquire()
            self._wm_last = now
            return ""

    # ------------------------------------------------------------------
    # Warframe.Market v2：物品字典 / 订单
    # ------------------------------------------------------------------
    async def _wm_v2(
        self,
        path: str,
        *,
        ttl: float,
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        platform: Optional[str] = None,
        stale_data: list | None = None,
        force_refresh: bool = False,
    ) -> Any:
        hdr = {"language": self._lang_code(), "crossplay": "true"}
        if platform:
            hdr["platform"] = _WM_PLATFORM.get(platform, platform)
        # HTTP 字段名不区分大小写；按实际发送值建立缓存身份，避免不同等级串单。
        hdr.update({k.lower(): str(v) for k, v in (headers or {}).items()})
        query = {k: str(v) for k, v in (params or {}).items()}
        url = f"{self.wm_v2_base}{path}"
        identity = json.dumps(
            {"url": url, "params": query, "headers": hdr}, sort_keys=True
        ).encode()
        # 自定义请求头可能含凭据，只保存摘要，不把原值写进缓存键或日志。
        fingerprint = hashlib.sha256(identity).hexdigest()
        key = f"wmv2:{path}|{fingerprint}"
        if force_refresh or stale_data is not None:
            cached = await self.cache.get(key)
            if isinstance(cached, dict) and (force_refresh or cached.get("data") is stale_data):
                # 只失效本语言的旧表；并发刷新继续加入同一次回源。
                await self.cache.set(key, None, ttl=0)

        def validate(data):
            self._validate_wm_v2(data, path)

        async def fetch(lifetime=ttl):
            return await self._fetch_json(
                url,
                ttl=lifetime,
                headers=hdr,
                params=query or None,
                cache_key=key,
                wm_rate_limit=True,
                validator=validate,
            )

        # 仅保存未加筛选条件的公开词典。缓存身份包含来源、语言和跨平台标记。
        if (
            self.reference_tables is not None
            and path in ("/items", "/riven/weapons")
            and not headers
            and not query
            and not platform
            and ttl == TTL_WM_ITEMS
        ):
            prefix = "items" if path == "/items" else "weapons"
            name = prefix + "-" + fingerprint
            data = await self.reference_tables.get(
                name,
                ttl,
                lambda: fetch(0),
                validate,
                force=force_refresh or stale_data is not None,
            )
            return data["data"]
        data = await fetch()
        # 保留调用边界校验，兼容替换 _fetch_json 的离线适配器。
        validate(data)
        return data.get("data") if isinstance(data, dict) else data

    @staticmethod
    def _validate_wm_v2(data: Any, path: str = "") -> None:
        """WM 错误信封必须在写入共享请求缓存之前拒绝。"""
        if not isinstance(data, dict):
            raise WarframeAPIError("warframe.market 返回结构异常（响应应为对象）")
        if data.get("error"):
            raise WarframeAPIError(f"WM v2 接口错误：{data['error']}")
        if "data" not in data:
            raise WarframeAPIError("warframe.market 返回结构异常（缺 data 字段），请稍后再试")

        rows = data["data"]
        if path == "/items":
            if not isinstance(rows, list) or not any(map(_valid_wm_item, rows)):
                raise WarframeAPIError("warframe.market 返回结构异常（无有效物品列表）")
        elif path.startswith("/items/"):
            if (
                not isinstance(rows, dict)
                or {"slug", "setRoot", "setParts"}.isdisjoint(rows)
                or ("slug" in rows and not (isinstance(rows["slug"], str) and rows["slug"].strip()))
                or (rows.get("setRoot") is not None and not isinstance(rows["setRoot"], bool))
                or not _valid_wm_names(rows)
            ):
                raise WarframeAPIError("warframe.market 返回结构异常（无有效物品详情）")
            parts = rows.get("setParts")
            if parts is not None and (
                not isinstance(parts, list)
                or not all(isinstance(part, str) and part for part in parts)
            ):
                raise WarframeAPIError("warframe.market 返回结构异常（套装部件列表）")
        elif path == "/riven/weapons":
            if (
                not isinstance(rows, list)
                or not rows
                or not all(
                    isinstance(row, dict)
                    and isinstance(row.get("slug"), str)
                    and row["slug"].strip()
                    and _valid_wm_names(row)
                    for row in rows
                )
            ):
                raise WarframeAPIError("warframe.market 返回结构异常（紫卡武器列表）")
        elif path.startswith("/orders/item/"):
            if path.endswith("/top"):
                if not isinstance(rows, dict) or not all(
                    isinstance(rows.get(k), list) for k in ("sell", "buy")
                ):
                    raise WarframeAPIError("warframe.market 返回结构异常（订单分组错误）")
                if any(
                    isinstance(order, dict)
                    and order.get("type") in ("buy", "sell")
                    and order["type"] != side
                    for side in ("sell", "buy")
                    for order in rows[side]
                ):
                    raise WarframeAPIError("warframe.market 返回结构异常（订单方向与分组冲突）")
                rows = rows["sell"] + rows["buy"]
            if not isinstance(rows, list) or (
                rows and not any(MarketSource._valid_order(o) for o in rows)
            ):
                raise WarframeAPIError("warframe.market 返回结构异常（无有效订单列表）")

    @staticmethod
    def _valid_order(order):
        return (
            isinstance(order, dict)
            and order.get("type") in ("buy", "sell")
            and type(order.get("platinum")) is int
            and order["platinum"] > 0
            and isinstance(order.get("user", {}), dict)
        )

    async def wm_items(self, *, refresh: bool = False) -> _WMItems:
        """全量物品（含 zh-hans 名称、杜卡德与**满级**），归一化字段。"""
        lang = self._lang_code()
        cache = self._wm_item_tables
        stale = {}
        if refresh:
            # 重载后的第一次强刷还没有内存索引，仍需跳过磁盘中未过期的副本。
            stale = {"stale_data": cache[lang][0]} if lang in cache else {"force_refresh": True}
        raw = await self._wm_v2("/items", ttl=TTL_WM_ITEMS, **stale)
        self._ensure_open()
        if lang in cache and cache[lang][0] is raw:
            cache.move_to_end(lang)
            return cache[lang][1]
        async with self._wm_item_table_lock:
            self._ensure_open()
            if lang in cache and cache[lang][0] is raw:
                cache.move_to_end(lang)
                return cache[lang][1]
            table = await asyncio.to_thread(_WMItems, _wm_item_rows(raw))
            self._ensure_open()
            if not table:
                raise WarframeAPIError("warframe.market 返回结构异常（无有效物品列表）")
            cache[lang] = (raw, table)
            cache.move_to_end(lang)
            if len(cache) > self.MARKET_TABLE_LIMIT:
                cache.popitem(last=False)
            return table

    async def ducats_board(self) -> list[dict]:
        """WM 官方「杜卡德计算器」的同源榜单（网页 tools/ducats 用的就是它）。

        以前是逐项查订单再自己算「杜卡德/白金」，两个问题：
        一是只能抽样十几个 item，排序结果和官网对不上；二是价格口径
        （最低在售 vs 加权均价）不一致。这个接口直接给出权威指标：

        - ``ducats_per_platinum``：按最低价算的 杜/白（官网主排序依据）
        - ``ducats_per_platinum_wa``：按加权均价算的 杜/白（更抗刷单）
        - ``wa_price`` / ``median``：加权均价 / 中位数
        - ``volume``：成交量

        Returns:
            按 ``ducats_per_platinum`` 倒序的榜单；接口不可用时返回空列表。
        """

        def _validate_ducats(data) -> None:
            if not isinstance(data, dict) or data.get("error"):
                raise WarframeAPIError("ducats payload invalid")
            payload = data.get("payload")
            if payload is not None and not isinstance(payload, dict):
                raise WarframeAPIError("ducats payload invalid")
            if isinstance(payload, dict):
                prev = payload.get("previous_hour")
                if prev is not None and not isinstance(prev, list):
                    raise WarframeAPIError("ducats previous_hour invalid")

        try:
            raw = await self._fetch_json(
                f"{self.wm_base}/tools/ducats",
                ttl=TTL_WM_DUCATS,
                wm_rate_limit=True,
                cache_key="wmv1:tools/ducats",
                validator=_validate_ducats,
            )
            payload = raw.get("payload") if isinstance(raw, dict) else None
            rows = payload.get("previous_hour") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                return []
            items = await self.wm_items()
        except Exception:  # noqa: BLE001 - 该接口是增强项，失败要能降级
            return []
        by_id = items.by_id if isinstance(items, _WMItems) else {it.get("id"): it for it in items}
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            it = by_id.get(r.get("item"))
            if not it:
                continue
            try:
                dpp = (
                    float(r["ducats_per_platinum"])
                    if r.get("ducats_per_platinum") is not None
                    else None
                )
                dpp_wa = float(r.get("ducats_per_platinum_wa") or 0)
                plat = float(r["wa_price"]) if r.get("wa_price") is not None else None
                median = float(r["median"]) if r.get("median") is not None else None
                volume = int(r.get("volume") or 0)
            except (TypeError, ValueError):
                continue
            out.append(
                {
                    "name": (it.get("names") or {}).get(i18n.upstream_lang("wm"))
                    or (
                        (it.get("en") or it.get("zh"))
                        if i18n.is_en()
                        else (it.get("zh") or it.get("en"))
                    )
                    or it.get("url_name", ""),
                    "url_name": it.get("url_name", ""),
                    "item_id": it.get("id"),
                    "official_en": it.get("en"),
                    "game_ref": it.get("game_ref"),
                    "ducats": r.get("ducats") if r.get("ducats") is not None else it.get("ducats"),
                    "dpp": dpp,
                    "dpp_wa": dpp_wa,
                    "plat": plat,
                    "median": median,
                    "volume": volume,
                    "tags": it.get("tags") or [],
                }
            )
        out.sort(key=lambda r: -(r["dpp"] or 0))
        return out

    async def ducats_price_map(self) -> dict:
        """``{去空格后的物品名: {"ducats","plat","dpp"}}``，用于给遗物奖励标注价格。

        名称去空格是为了对齐遗物索引里的写法（``席尔火枪Prime枪管``）
        与 WM 的写法（``席尔火枪 Prime 枪管``）。
        """

        async def _build() -> dict:
            rows = await self.ducats_board()
            from ..drops import relic_identity_view

            out, by_wm_id, by_path, by_slug, refs = {}, {}, {}, {}, {}

            def normalize_path(ref):
                return ref.casefold().replace("/storeitems/", "/") if isinstance(ref, str) else ""

            for r in rows:
                key = re.sub(r"\s+", "", r.get("name") or "").casefold()
                quote = {
                    "ducats": r.get("ducats"),
                    "plat": r.get("median") if r.get("median") is not None else r.get("plat"),
                    "dpp": r.get("dpp"),
                }
                if key:
                    out[key] = quote
                slug = r.get("url_name")
                if wm_id := r.get("item_id") or slug:
                    by_wm_id[wm_id] = quote
                    if slug:
                        by_slug.setdefault(slug.casefold(), set()).add(wm_id)
                    if ref := normalize_path(r.get("game_ref")):
                        refs[wm_id] = ref
                        by_path.setdefault(ref, set()).add(wm_id)
            identities = relic_identity_view()[1].values()

            def expected_slug(reward):
                return re.sub(
                    r"[^a-z0-9]+",
                    "_",
                    (reward.get("official_en") or "").casefold().replace("&", " and "),
                ).strip("_")

            paths_by_slug = {}
            for reward in identities:
                if (slug := expected_slug(reward)) and (path := reward.get("asset")):
                    paths_by_slug.setdefault(slug, set()).add(path)
            by_reward_id = {}
            for reward in identities:
                keys = tuple(filter(None, (reward.get("asset"), reward.get("language_key"))))
                paths = {normalize_path(key) for key in keys}
                ids = set().union(*(by_path.get(path, ()) for path in paths))
                if (
                    not ids
                    and (slug := expected_slug(reward))
                    and len(paths_by_slug.get(slug, ())) == 1
                ):
                    # Slug is a fallback for records without a conflicting explicit identity.
                    ids = {
                        wm_id
                        for wm_id in by_slug.get(slug, ())
                        if wm_id not in refs or refs[wm_id] in paths
                    }
                if len(ids) == 1:
                    quote = by_wm_id[next(iter(ids))]
                    for stable in keys:
                        by_reward_id[stable] = quote
            return RewardPrices(out, by_reward_id)

        # 共享上游记录。展示价表属于当前实例和请求快照，旧请求完成时写回自己的键。
        view = i18n.locale_view()
        key = f"wmv1:ducats_price_map|{self._price_view_instance}|{i18n.current_lang()}"
        if view is not None:
            key += f"|{i18n.registry().revision}"
        return await self.cache.get_or_fetch(key, TTL_WM_DUCATS, _build) or {}

    async def wm_orders(
        self, url_name: str, platform: str, rank: Optional[int] = None
    ) -> tuple[list[dict], dict]:
        """某物品近 48h 可见订单，字段向 v1 对齐（order_type/mod_rank/ingame_name）。"""
        path = f"/orders/item/{quote(url_name)}"
        params = {}
        if rank is not None:
            path += "/top"
            params["rank"] = str(rank)
        # WM v2 官方 Orders 文档：rank 是 /top 的 query 参数，不是请求头。
        raw = await self._wm_v2(path, ttl=TTL_WM_ORDERS, platform=platform, params=params or None)
        if isinstance(raw, dict):  # /top 返回 {sell: [...], buy: [...]}
            raw = (raw.get("sell") or []) + (raw.get("buy") or [])
        orders = []
        for o in raw or []:
            if not self._valid_order(o):
                continue
            user = o.get("user") or {}
            orders.append(
                {
                    "id": o.get("id"),
                    "order_type": o["type"],
                    "platinum": o["platinum"],
                    "quantity": o.get("quantity", 1),
                    "mod_rank": o.get("rank"),
                    "subtype": o.get("subtype"),
                    "visible": o.get("visible", True),
                    "platform": user.get("platform", platform),
                    "last_update": o.get("updatedAt", ""),
                    "user": {
                        "ingame_name": user.get("ingameName", "?"),
                        "status": user.get("status", "offline"),
                        "reputation": user.get("reputation", 0),
                    },
                }
            )
        return orders, {}

    async def wm_item_detail(self, slug: str) -> dict:
        """WM v2 物品详情：set_root（是否套装根）/ set_parts（部件物品 ID 列表）。

        2026-09-14 维护者要求：查套装默认仍输出套装单，但要把分件（蓝图/机体/
        枪管…）参考价一起给出 —— 部件在这里按 ID 给出，配合 ``wm_items()``
        的 id -> slug/名称 映射换算成部件物品。
        """
        d = await self._wm_v2(f"/items/{quote(slug)}", ttl=TTL_WM_ITEMS)
        if not isinstance(d, dict):
            return {}
        i18n = d.get("i18n") or {}
        return {
            "slug": d.get("slug", slug),
            "tags": d.get("tags") or [],
            "set_root": d.get("setRoot") if isinstance(d.get("setRoot"), bool) else None,
            "set_parts": list(d.get("setParts") or []),
            "zh": (i18n.get("zh-hans") or {}).get("name", ""),
            "en": (i18n.get("en") or {}).get("name", ""),
        }

    async def wm_set_parts(self, slug: str) -> list[dict]:
        """套装的部件物品列表（zh/en/url_name），保持 WM setParts 顺序。

        非套装（set_root=False 或无 setParts）返回空列表。
        """
        detail = await self.wm_item_detail(slug)
        part_ids = detail.get("set_parts") or []
        if not detail.get("set_root") or not part_ids:
            return []
        items = await self.wm_items()
        for attempt in range(2):
            by_id = (
                items.by_id if isinstance(items, _WMItems) else {it.get("id"): it for it in items}
            )
            parts = []
            missing = 0
            for pid in part_ids:
                it = by_id.get(pid) if isinstance(pid, str) else None
                if not it or not it.get("url_name"):
                    missing += 1
                elif it["url_name"] != slug:
                    parts.append(_tc_wm_display(it))
            if not missing:
                return parts
            if attempt == 0:
                try:
                    items = await self.wm_items(refresh=True)
                except WarframeAPIError as exc:
                    raise WarframeAPIError("WM 套装部件表暂不可用，请稍后重试") from exc
        raise WarframeAPIError(f"WM 套装部件表暂不可用，刷新后仍有 {missing} 项未解析")

    async def wm_riven_weapons(self) -> _RivenWeapons:
        """紫卡武器表（v2，含 zh-hans 名称与倾向指数）。

        ★ 2026-09-23 合并 core/data/dispositions_rivenmirror.json 静态补全：
        WM v2 该端点（2026-09-23 实测 418 条；**2026-10-05 实测 420 条**）几乎
        不含 Prime/新变体（rubico_prime、kuva_zarr、tenet_arca_plasmor 全缺），
        变体倾向会错给本体值。补全数据由 scripts/build_disposition.py 生成
        （riven-mirror 细粒度值 + DE 官方 zh + 基类 riven_type 继承），按
        url_name 去重后追加 ⇒ **合并表 670 条**（420 + 去重并入 250；
        容器内 `wm_riven_weapons()` 实测，2026-10-05）。
        """
        lang = self._lang_code()
        self._ensure_open()
        query_tables = _RIVEN_QUERY_TABLES.get()
        if query_tables is not None and (self, lang) in query_tables:
            return query_tables[self, lang]
        raw = await self._wm_v2("/riven/weapons", ttl=TTL_WM_ITEMS)
        async with self._riven_table_lock:
            local = (
                await asyncio.to_thread(paths.load_json, DATA_DIR / "dispositions_rivenmirror.json")
                or None
            )
            self._ensure_open()
            cached = self._riven_tables.get(lang)
            if cached and cached[0] is raw and cached[1] is local:
                table = cached[2]
            else:
                extra = (local.get("entries") or {}) if isinstance(local, dict) else {}
                table = await self._build_riven_table(raw or (), extra)
                self._ensure_open()
                self._riven_tables[lang] = (raw, local, table)
            self._riven_tables.move_to_end(lang)
            if len(self._riven_tables) > self.MARKET_TABLE_LIMIT:
                self._riven_tables.popitem(last=False)
            if query_tables is not None:
                query_tables[self, lang] = table
            return table

    async def _build_riven_table(self, raw, extra):
        out, seen_urls = await asyncio.to_thread(self._riven_rows, raw, extra)
        await self._fill_variant_zh(out)
        return _RivenWeapons(out, seen_urls - {""})

    @staticmethod
    def _riven_rows(raw, extra):
        out = []
        seen_urls = set()
        for w in raw:
            i18n = w.get("i18n") or {}
            url = w.get("slug", "")
            seen_urls.add(url)
            out.append(
                {
                    "url_name": url,
                    "zh": (i18n.get("zh-hans") or {}).get("name", ""),
                    "en": (i18n.get("en") or {}).get("name", ""),
                    "game_ref": w.get("gameRef", ""),
                    "disposition": w.get("disposition"),
                    "riven_type": w.get("rivenType", ""),
                    "group": w.get("group", ""),
                }
            )
        by_url = {w["url_name"]: w for w in out}
        for en, e in extra.items():
            u = e.get("url_name") or ""
            hit = by_url.get(u)
            if hit is not None:
                # 覆盖：WM 手工维护值滞后于平衡补丁（Vectis Prime 0.9→1.0），
                # wiki 主源的值优先生效；zh 缺失时顺带补。
                hit["disposition"] = e.get("disposition")
                if not hit.get("zh"):
                    hit["zh"] = e.get("zh", "")
                # ★ 2026-10-19：`riven_type`/`group` 也**本地非空则优先**。
                #   本地表这两列绝大多数继承自 WM（同值 ⇒ 无影响），但这样能带上少量
                #   **源数据修正**：WM 把 Bubonico/Coda Bubonico 标成 `rifle`，实为霰弹枪
                #   （实卡 + wfsim `mod_pools: [primary, shotgun]` 双证），按步枪列算会把
                #   暴伤基值 120 当成 90 用。**空值不覆盖** —— 免得把 WM 有值的条目标空
                #   （本地表里仍有 21 条 group/riven_type 为空，多为基类不在表里的形态行）。
                if e.get("riven_type"):
                    hit["riven_type"] = e["riven_type"]
                if e.get("group"):
                    hit["group"] = e["group"]
                continue
            by_url[u] = {
                "url_name": u,
                "zh": e.get("zh", ""),
                "en": en,
                "game_ref": "",
                "disposition": e.get("disposition"),
                "riven_type": e.get("riven_type", ""),
                "group": e.get("group", ""),
            }
            out.append(by_url[u])
        # ★ 2026-09-24：补全条目里有一批没有中文名（实测 48 条），不补会
        #   在倾向卡里漏出英文（玩家报障「Larkspur Prime 倾向 0.80」）。
        return out, seen_urls

    async def _fill_variant_zh(self, entries: list[dict]) -> None:
        """给缺中文名的紫卡武器条目补中文写法（就地写回；补不到保持英文）。

        逐级来源：WM 主物品表（slug / slug+_set / 英文名）→ 译名候选表
        （表内母武器 + DE 官方简中表 de/name_en_zh.json）→ 玄骸武器表 →
        变体规则拼装（``localize_variant_en``）。
        """
        miss = [e for e in entries if not (e.get("zh") or "").strip()]
        if not miss:
            return
        # 只借用已建好的同语言索引。查紫卡不应为了少数变体再下载整张物品表。
        cached = self._wm_item_tables.get(self._lang_code())
        await asyncio.to_thread(
            self._fill_variant_names, entries, miss, cached[1] if cached else []
        )

    def _fill_variant_names(self, entries, miss, items):
        # 译名候选表：表内已带中文的条目（母武器）+ DE 官方简中表
        base_zh: dict[str, str] = {}
        for e in entries:
            zh = (e.get("zh") or "").strip()
            if zh:
                for key in (e.get("en"), e.get("url_name")):
                    k = _norm_name_key(key or "")
                    if k:
                        base_zh.setdefault(k, zh)
        for k, v in _name_en_zh().items():
            base_zh.setdefault(_norm_name_key(k), v)
        # WM 主物品表（套装名去掉「 一套」后缀）
        by_slug: dict[str, str] = {}
        for it in items:
            zh = (it.get("zh") or "").strip()
            if not zh:
                continue
            for suf in (" 一套", " Set"):
                if zh.endswith(suf):
                    zh = zh[: -len(suf)]
                    break
            slug = it.get("url_name") or ""
            if slug:
                by_slug[slug] = zh
            for key in (slug, it.get("en") or ""):
                k = _norm_name_key(key)
                if k:
                    base_zh.setdefault(k, zh)
        filled = 0
        for e in miss:
            url = e.get("url_name") or ""
            en = e.get("en") or ""
            zh = ""
            for cand in (url, url + "_set"):
                zh = by_slug.get(cand, "")
                if zh:
                    break
            if not zh:
                zh = base_zh.get(_norm_name_key(en), "")
            if not zh and url:
                info = self.lich_weapon_info(url)
                # 玄骸表查不到时按前缀回落成 slug（"kuva_x"），不算译名
                if info.get("zh") and info.get("zh") != url:
                    zh = info["zh"]
            if not zh:
                zh = localize_variant_en(en, base_zh)
            if zh:
                e["zh"] = zh
                filled += 1
        logger.info("紫卡武器中文名补全 %d/%d 条（余下保持英文）", filled, len(miss))
