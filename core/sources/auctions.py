"""Warframe Market v1 拍卖、统计与紫卡在售参考。"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Iterable, Optional
from urllib.parse import quote

from ..logging_compat import logger
from ..riven_listings import LIST_URL, Listings

from .endpoints import RIVEN_RT_TOP_PRICES, TTL_WM_AUCTIONS, TTL_WM_STATS, _WM_PLATFORM
from .errors import WarframeAPIError, _WMStatisticsFieldError, _WMV1ContentError
from .market_names import _valid_optional_stat
from .network import _SourcePolicy, httpx


class MarketAuctions:
    def _listing_stream(self, params):
        return self._source_stream(
            LIST_URL,
            _SourcePolicy.PUBLIC_NO_REDIRECTS,
            params=params,
            headers={"Accept": "text/html"},
            timeout=min(7.0, self._http.timeout.read or 7.0),
        )

    async def riven_market_listings(self, slug, platform):
        self._ensure_open()
        try:
            return await self._riven_listings.query(slug, platform)
        except (httpx.HTTPError, OSError, asyncio.TimeoutError):
            return Listings(state="unavailable")

    # ------------------------------------------------------------------
    # Warframe.Market v1：价格统计（趋势 / 排行）
    # ------------------------------------------------------------------
    @staticmethod
    def _validate_wm_statistics(data: Any) -> None:
        """拒绝错误/缺字段信封，保留合法的空统计与可缺省的周期。"""
        payload = data.get("payload") if isinstance(data, dict) and not data.get("error") else None
        closed = payload.get("statistics_closed") if isinstance(payload, dict) else None
        if not isinstance(closed, dict):
            raise _WMV1ContentError("warframe.market 返回结构异常（成交统计信封），请稍后再试")
        periods = (closed.get("48hours"), closed.get("90days"))
        for rows in periods:
            if rows is not None and (
                not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
            ):
                raise _WMV1ContentError("warframe.market 返回结构异常（成交统计列表），请稍后再试")
        fields = ("volume", "median", "avg_price", "min_price", "max_price", "mod_rank")
        for rows in periods:
            for row in rows or ():
                if not all(_valid_optional_stat(row.get(field)) for field in fields):
                    raise _WMStatisticsFieldError(closed)

    @staticmethod
    def _validate_wm_auctions(data: Any) -> None:
        """两类拍卖共用信封；空数组代表真实零挂单，缺字段代表接口异常。"""
        payload = data.get("payload") if isinstance(data, dict) and not data.get("error") else None
        rows = payload.get("auctions") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise _WMV1ContentError("warframe.market 返回结构异常（拍卖挂单列表），请稍后再试")

    async def wm_statistics(
        self, slug: str, platform: str = "pc", *, for_trend: bool = False
    ) -> dict:
        """v1 价格统计：近 48 小时逐小时 + 近 90 天逐日。

        返回 {"h48": [{t, volume, median, avg, min, max}], "d90": [...]}
        """
        hdr = {
            "Language": self._lang_code(),
            "Platform": _WM_PLATFORM.get(platform, platform),
            "Crossplay": "true",
        }
        try:
            data = await self._fetch_json(
                f"{self.wm_base}/items/{quote(slug)}/statistics",
                ttl=TTL_WM_STATS,
                headers=hdr,
                cache_key=f"wmstats:{slug}|{platform}",
                wm_rate_limit=True,
                validator=self._validate_wm_statistics,
            )
            self._validate_wm_statistics(data)
        except _WMStatisticsFieldError as exc:
            if not for_trend:
                raise
            # 折线按字段显示有效值与缺点；损坏的响应已在缓存发布前被拒绝。
            closed = exc.closed
        else:
            closed = data["payload"]["statistics_closed"]

        def norm(rows: list[dict]) -> list[dict]:
            out = []
            for r in rows or []:
                vol = r.get("volume")
                rank = r.get("mod_rank")
                out.append(
                    {
                        "t": r.get("datetime") or "",
                        "volume": vol if for_trend else (vol or 0),
                        "median": r.get("median") or 0,
                        "avg": r.get("avg_price") or 0,
                        "min": r.get("min_price") or 0,
                        "max": r.get("max_price") or 0,
                        "rank": rank if for_trend else (rank or 0),
                    }
                )
            return out

        return {"h48": norm(closed.get("48hours")), "d90": norm(closed.get("90days"))}

    @staticmethod
    def summarize_stats(stats: dict) -> dict:
        """把统计原始行汇总成「热度 + 价格」指标。"""
        h48, d90 = stats.get("h48") or [], stats.get("d90") or []
        vol48 = sum(r["volume"] or 0 for r in h48)
        vol90 = sum(r["volume"] or 0 for r in d90)
        med_all = [r["median"] for r in d90 if r["median"]] or [
            r["median"] for r in h48 if r["median"]
        ]
        med48 = [r["median"] for r in h48 if r["median"]]
        avg90 = [r["avg"] for r in d90 if r["avg"]]
        recent = med48[-1] if med48 else (med_all[-1] if med_all else 0)
        early = med48[0] if med48 else recent
        prev = med_all[: max(1, len(med_all) // 3)]
        base = (sum(prev) / len(prev)) if prev else recent
        return {
            "vol48": vol48,
            "vol90": vol90,
            "median": round(sum(med_all) / len(med_all), 1) if med_all else 0,
            "median48": round(sum(med48) / len(med48), 1) if med48 else 0,
            "avg90": round(sum(avg90) / len(avg90), 1) if avg90 else 0,
            "last": recent,
            "first": early,
            # 变化率以区间前段均价为基线，将该均价一并传给卡面。
            "base": round(base, 1) if base else 0,
            "base_span": "90 天" if d90 and any(r["median"] for r in d90) else "48 小时",
            # 按卡面显示精度计算变化率，确保可用卡面两个数复算。
            "change": round((recent - round(base, 1)) / round(base, 1) * 100, 1)
            if base and round(base, 1)
            else 0.0,
        }

    # 排行分类 -> (必须包含的标签, 必须排除的标签)
    RANK_CATEGORIES: dict[str, tuple[set, set]] = {
        "甲": ({"warframe", "prime"}, {"mod"}),
        "卡": ({"mod"}, set()),
        "部件": ({"component"}, set()),
        "赋能": ({"arcane_enhancement"}, set()),
        "主武": ({"weapon", "primary"}, {"mod"}),
        "副武": ({"weapon", "secondary"}, {"mod"}),
        "近战": ({"weapon", "melee"}, {"mod"}),
        "遗物": ({"relic"}, set()),
    }

    # ------------------------------------------------------------------
    # Warframe.Market v1：拍卖（紫卡/玄骸，v2 尚未开放）
    # ------------------------------------------------------------------
    @staticmethod
    def normalize_riven_stats(stats: Iterable[str], riven_type: str = "") -> list[str]:
        """把插件标准词条 id 转成 WM v1 拍卖数据的 url_name（含合并名）。"""
        from ..parser import RIVEN_URL_COMPAT

        return list(dict.fromkeys(RIVEN_URL_COMPAT.get(s, s) for s in stats))

    @staticmethod
    def riven_buyout_summary(auctions: list[dict]) -> dict:
        """仅统计已返回挂单，不读历史榜；未知可见/关闭状态和无有效买断的条目不计。"""
        import math

        prices, online = [], []
        for auction in auctions:
            if (
                not isinstance(auction, dict)
                or auction.get("visible") is not True
                or auction.get("closed") is not False
            ):
                continue
            value = auction.get("buyout_price")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                continue
            try:
                if not math.isfinite(value):
                    continue
            except OverflowError:
                continue
            prices.append(value)
            owner = auction.get("owner")
            if isinstance(owner, dict) and owner.get("status") in ("online", "ingame"):
                online.append(value)
        prices.sort()
        sample = prices[:RIVEN_RT_TOP_PRICES]
        count = len(sample)
        median = None
        if count:
            median = sample[count // 2]
            if count % 2 == 0:
                lower, upper = sample[count // 2 - 1], sample[count // 2]
                median = lower + (upper - lower) / 2
        return {
            "low": prices[0] if prices else None,
            "online_low": min(online) if online else None,
            "median": median,
            "sample_count": count,
            "sample_limit": RIVEN_RT_TOP_PRICES,
            "returned_count": len(auctions),
            "valid_count": len(prices),
        }

    async def riven_price_reference(self, weapon_url_name: str, platform: str = "pc") -> dict:
        """单武器低价参考：一次 price_asc 查询，不触发历史榜或后台全量爬取。

        slug/platform 沿用已规范化的 WM 拍卖入参。low/online_low 取本次返回的
        有效一口价；median 只取最低20条。returned_count 是拍卖入口按id去重后的
        返回条数，均不是全市场数量。无有效样本时价格为None；请求错误原样上抛。
        fetched 是本次查询完成的Unix秒，可命中现有90秒缓存，不能作为原始挂单
        更新时间；前端宜标「查询于」，并保留一口价样本非成交价的说明。
        """
        auctions = await self.wm_riven_auctions(
            weapon_url_name, platform, sorts=("price_asc",), retries=0
        )
        return {
            **self.riven_buyout_summary(auctions),
            "weapon_url_name": weapon_url_name,
            "platform": platform,
            "fetched": time.time(),
            "cache_ttl_seconds": TTL_WM_AUCTIONS,
            "source": "warframe.market v1 拍卖查询（price_asc）",
            "scope": (
                "查询返回样本中的可见、未关闭一口价；非成交价，不代表全市场；"
                f"中位数取最低{RIVEN_RT_TOP_PRICES}条有效样本。"
            ),
        }

    async def wm_riven_auctions(
        self,
        weapon_url_name: str,
        platform: str = "pc",
        *,
        positives: Iterable[str] = (),
        negatives: Iterable[str] = (),
        polarity: Optional[str] = None,
        max_price: Optional[int] = None,
        min_price: Optional[int] = None,
        max_rerolls: Optional[int] = None,
        min_rerolls: Optional[int] = None,
        rank_range: Optional[tuple[int, int]] = None,
        require_negative: bool = False,
        sorts: tuple = ("price_asc", "price_desc"),
        retries: int = 2,
        allow_attribute_fallback: bool = True,
        timeout: Optional[float] = None,
    ) -> list[dict]:
        """WM v1 紫卡拍卖搜索（2026-10-01 双向排序合并 + 逗号 AND + require_negative）。

        ``sorts`` / ``retries``（2026-10-24）：紫卡实时排行爬取只要最低价一侧（``("price_asc",)``）、
        且自己在爬取层退避（``retries=0``）—— 拍卖搜索比别的 WM 接口限得严（实测约 90 s 窗口 8 次，
        见 `RIVEN_RT_GAP_S` 注释），双向 + 1.2 s 快速重试只会更快撞 429。

        去词条兼容回退仅适用于首方向带词条过滤时的明确 HTTP 400；调用方可设
        ``allow_attribute_fallback=False`` 禁用。原请求与回退均沿用 ``retries`` / ``timeout``。

        ⚠ 服务端行为**三坑**（2026-10-01 实测，weapon_url_name=ocucor/burston）：
          1. **词条参数必须拼逗号**：`positive_stats=a,b,c` = **AND**（服务端就筛好）；
             httpx 把 list 序列化成**重复参数** `a&b&c` = **OR**（含任一命中即返回）
             → 500 条截断 → 在线好单被挤掉。`negative_stats` 同理。
             （2026-09-11 注释「positive_stats=a&positive_stats=b」已过时——那是 OR。）
          2. 该端点固定最多返回 **500 条**，且 `page` / `price_min` / `buyout_price_*` /
             `status` 全被忽略 ⇒ `price_max`/`price_min` 传了也白传，
             真正过滤靠 `_auction_match` 本地判断。
          3. **唯一有效的是 `sort_by` 的方向**（穷举：`time_asc`/`time_desc`/`re_rolls_asc`
             均 400 Bad Request）。
          ⇒ `price_asc` + `price_desc` 各查一次 → 按挂单 id 合并去重
          （双查合并保留为「结果集 > 500」时的兜底；逗号 AND 后结果集通常很小）。
          `_fetch_json` 的 TTL 缓存以 params 为 key，两方向互不覆盖（TTL 90s）。
          限速 3 req/s（`wm_rate_limit=True` 自己排队）。
          `price_desc` 失败**降级为单方向结果**（不抛异常打挂指令）。
          `require_negative=True` → 拼 `negative_stats=has`（服务端筛出「带负词条」的挂单）。
        """
        base_params: dict[str, Any] = {
            "type": "riven",
            "weapon_url_name": weapon_url_name,
            "platform": platform,
            # 上游查询不预筛价格类型，公开卡片在消费端筛选可直接购买的挂单。
        }
        pos = list(dict.fromkeys(positives))
        neg = list(dict.fromkeys(negatives))
        if pos:
            # ★ 逗号 = 服务端 AND（实测 46 条精确 / 重复参数 = OR 触顶 500）；
            #   本地 pos_set ⊆ urls 二次筛保留（防御 + 兼容服务端行为变化）
            base_params["positive_stats"] = ",".join(pos)
        if neg:
            base_params["negative_stats"] = ",".join(neg)
        if require_negative:
            # 「任意负」：不指定具体词条，只要求带 ≥1 条负面
            # （与 negative_stats=具体词条互斥——服务端 only accepts one form）
            if "negative_stats" not in base_params:
                base_params["negative_stats"] = "has"
        if polarity:
            base_params["polarity"] = polarity
        if max_price is not None:
            base_params["price_max"] = max_price
        if min_price is not None:
            base_params["price_min"] = min_price
        if max_rerolls is not None:
            base_params["re_rolls_max"] = max_rerolls
        if min_rerolls is not None:
            base_params["re_rolls_min"] = min_rerolls
        if rank_range:
            base_params["mastery_rank_min"], base_params["mastery_rank_max"] = rank_range

        merged: dict[str, dict] = {}
        for sort in sorts:
            params = dict(base_params)
            params["sort_by"] = sort
            data = None
            try:
                data = await self._fetch_json(
                    f"{self.wm_base}/auctions/search",
                    ttl=TTL_WM_AUCTIONS,
                    params=params,
                    wm_rate_limit=True,
                    retries=retries,
                    timeout=timeout,
                    validator=self._validate_wm_auctions,
                )
                self._validate_wm_auctions(data)
            except _WMV1ContentError:
                if sort == "price_asc":
                    raise
                # 第二方向结构异常仍可使用第一方向；去词条不能修复坏信封。
                continue
            except WarframeAPIError as exc:
                if sort != "price_asc":
                    # 次方向失败保留升序结果，不额外发起去词条查询。
                    continue
                cause = exc.__cause__
                if not (
                    allow_attribute_fallback
                    and ("positive_stats" in params or "negative_stats" in params)
                    and isinstance(cause, httpx.HTTPStatusError)
                    and cause.response is not None
                    and cause.response.status_code == 400
                ):
                    raise
                # 明确400且有词条过滤：兼容服务端词条拒绝，交给本地二次筛。
                params.pop("positive_stats", None)
                params.pop("negative_stats", None)
                try:
                    data = await self._fetch_json(
                        f"{self.wm_base}/auctions/search",
                        ttl=TTL_WM_AUCTIONS,
                        params=params,
                        wm_rate_limit=True,
                        retries=retries,
                        timeout=timeout,
                        validator=self._validate_wm_auctions,
                    )
                    self._validate_wm_auctions(data)
                except WarframeAPIError:
                    if sort == "price_asc":
                        raise
                    continue
            for a in (data or {}).get("payload", {}).get("auctions", []) or []:
                aid = a.get("id")
                if aid and aid not in merged:
                    merged[aid] = a
        # 合并后顺序无所谓：渲染层 fmt_wr_auctions 按「在线优先 → 价格升序」重排
        return list(merged.values())

    async def wm_lich_auctions(
        self,
        weapon_url_name: str,
        platform: str = "pc",
        *,
        lich_type: str = "lich",
        element: Optional[str] = None,
        damage_max: Optional[int] = None,
    ) -> list[dict]:
        """玄骸拍卖挂单。

        ★ 2026-09-18 容错（玩家反馈「信条铁晶磁轨炮搜不出来」时暴露）：
        WM **不是每把玄骸武器都有拍卖类目** —— 实测部分近战 Tenet 武器与
        全部 Coda 武器都会返回 **400 Bad Request**（不是网络故障，是「没有
        这个类目」）。原来会把 400 当异常抛到上层变成「内部错误」，用户只看到
        「出错了」。现在：400 → 返回空列表并记入 ``_lich_unsupported``，
        由调用方给出「WM 暂无该武器挂单类目」的准确提示；429 单独提示限速。
        """
        params: dict[str, Any] = {
            "type": lich_type,
            "weapon_url_name": weapon_url_name,
            "platform": platform,
            "sort_by": "price_asc",
        }
        if element:
            params["element"] = element
        if damage_max:
            params["having_damage_max"] = damage_max
        try:
            data = await self._fetch_json(
                f"{self.wm_base}/auctions/search",
                ttl=TTL_WM_AUCTIONS,
                params=params,
                wm_rate_limit=True,
                validator=self._validate_wm_auctions,
            )
            self._validate_wm_auctions(data)
        except WarframeAPIError as exc:
            msg = str(exc)
            if "400" in msg:
                self._lich_unsupported.pop(weapon_url_name, None)
                self._lich_unsupported[weapon_url_name] = None
                if len(self._lich_unsupported) > self.LICH_CATEGORY_LIMIT:
                    del self._lich_unsupported[next(iter(self._lich_unsupported))]
                logger.info("WM 无该玄骸武器的挂单类目：%s（type=%s）", weapon_url_name, lich_type)
                return []
            if "429" in msg or "限速" in msg:
                # WM 侧 `_fetch_json` 已直接抛可执行提示（见 WM_RATE_LIMIT_HINT）；这里统一口径，
                # 免得玄骸这条路再吐「HTTP 429」这种用户看不懂的措辞。
                raise WarframeAPIError(self.WM_RATE_LIMIT_HINT) from exc
            raise
        self._lich_unsupported.pop(weapon_url_name, None)
        return (data or {}).get("payload", {}).get("auctions", [])

    def lich_unsupported(self, weapon_url_name: str) -> bool:
        """该武器是否已被确认「WM 没有挂单类目」（避免重复请求同一把）。"""
        return weapon_url_name in getattr(self, "_lich_unsupported", ())

    # ★ 2026-10-23：WM 现行 slug 无括号（`pistol_riven_mod_veiled`）；旧写法 `…_(veiled)` 在 v1 返回 301，
    #   只靠 httpx 跟随跳转才能用，跳转一撤「紫卡排行 未开」就整张表空掉。8 个已逐个实测 200。
    _VEILED_SLUGS = {
        "Melee": "melee_riven_mod_veiled",
        "Rifle": "rifle_riven_mod_veiled",
        "Shotgun": "shotgun_riven_mod_veiled",
        "Pistol": "pistol_riven_mod_veiled",
        "Archgun": "archgun_riven_mod_veiled",
        "Kitgun": "kitgun_riven_mod_veiled",
        "Zaw": "zaw_riven_mod_veiled",
        "Robotic": "companion_weapon_riven_mod_veiled",
    }

    async def wm_veiled_stats(self, platform: str = "pc") -> dict:
        """未开紫卡的 WM 实时成交价（各武器类别一条）。

        DE 周报里的「未开」是周报口径（一周一条、明显滞后且偏高——
        组合枪/Zaw 报 590-600p，WM 实时只有个位数 P），所以未开视图
        直接用 WM 的 veiled 条目 48h 成交统计（统计走既有 TTL 缓存）。
        """
        out: dict[str, dict] = {}
        for tkey, slug in self._VEILED_SLUGS.items():
            try:
                st = await self.wm_statistics(slug, platform)
            except Exception:  # noqa: BLE001 - 单类失败不拖垮整张表
                continue
            h48 = list(st.get("h48") or [])
            med = [r["median"] for r in h48 if r.get("median")]
            if not med:
                continue
            mins = [r["min"] for r in h48 if r.get("min")]
            maxs = [r["max"] for r in h48 if r.get("max")]
            out[tkey] = {
                "median": round(sum(med) / len(med), 1),
                "min": min(mins) if mins else 0,
                "max": max(maxs) if maxs else 0,
                "vol": sum(r.get("volume") or 0 for r in h48),
            }
        return out
