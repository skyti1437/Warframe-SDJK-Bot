"""世界状态任务、奖励解析、平原赏金和 Oracle 地区补充。"""

from __future__ import annotations

import time
from typing import Optional

from .. import de_worldstate, i18n

from .bounties import ORACLE_REGIONS, bounty_expiry
from .catalog import store_item_zh, store_items_path_variants
from .endpoints import DEFAULT_ORACLE_BASE, TTL_WORLDSTATE_MID, _ORACLE_HEADERS
from .errors import WarframeAPIError, _EXTERNAL_ONLY
from .http import _wait_with_timeout


class MissionSource:
    async def fissures(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "fissures", ttl=45)
        return data if data is not None else []

    async def sortie(self, platform: str) -> dict:
        return await self.worldstate(platform, "sortie", ttl=TTL_WORLDSTATE_MID) or {}

    async def archon_hunt(self, platform: str) -> dict:
        return await self.worldstate(platform, "archonHunt", ttl=TTL_WORLDSTATE_MID) or {}

    async def void_trader(self, platform: str) -> dict:
        return await self.worldstate(platform, "voidTrader", ttl=TTL_WORLDSTATE_MID) or {}

    async def daily_deals(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "dailyDeals", ttl=TTL_WORLDSTATE_MID)
        return data if data is not None else []

    async def nightwave(self, platform: str) -> dict:
        return await self.worldstate(platform, "nightwave", ttl=TTL_WORLDSTATE_MID) or {}

    async def arbitration(self, platform: str) -> dict:
        # 仲裁实时源（10o.io）已停摆；当前词条由 _h_arbitration 的锚点推算接管
        raise WarframeAPIError(_EXTERNAL_ONLY["arbitration"])

    async def alerts(self, platform: str) -> list[dict]:
        """警报：解析后把奖励物品**路径**经 WM gameRef 索引换成中文名（C3）。

        模式与 `_resolve_calendar_rewards` 同源（同用 WM v2 物品的 game_ref）。
        """
        data = await self.worldstate(platform, "alerts", ttl=60)
        if data is None:
            return []
        return await self._resolve_alert_items(data) if data else data

    async def _resolve_alert_items(self, data: list) -> list:
        """警报奖励路径 → 中文名（三级回落：官方导出反查表 → WM gameRef → 未收录）。

        2026-10-04 新增第一级 `de/storeitems_zh.json`：WM 物品表是**可交易品**，
        装饰品（ShipDecos）不在其中，此前只能回落 `_prettify` 出 "Plushy2021 QTCC"
        这类怪名（用户实测报的「警报奖励没翻译」）。三级都未命中时**不造名字**：
        显示「路径末段（未收录）」。
        """
        if i18n.uses_tc_pack():
            for alert in data:
                reward = (alert.get("mission") or {}).get("reward") or {}
                names = de_worldstate.tc_alert_rewards(reward) or reward.get("item_names") or []
                reward["item_names"] = names
                reward["item"] = names[0] if names else None
            return data
        # 本地已能显示的奖励不需要下载整份可交易物品目录。
        by_ref = None
        locale = i18n.current_lang()
        for a in data or []:
            rw = (a.get("mission") or {}).get("reward") or {}
            names, unknown = [], []
            paths = rw.get("items") or []
            if not paths:
                continue
            counts = list(rw.get("counts") or []) + [1] * len(paths)
            for p, cnt in zip(paths, counts):
                # 四级：装饰品反查表 → 官方词表（name_zh + WFCD i18n 补充，2026-10-16 加）
                #   → WM gameRef → 未收录（不造名字）。数量 >1 时追加「 ×N」（同入侵段写法）。
                nm = (
                    (store_item_zh(p) if locale == "zh" else "")
                    or de_worldstate.official_item_zh(p)
                    or de_worldstate.warframe_blueprint(p)
                    or ""
                )
                if not nm and p.lower() in (
                    "/lotus/types/gameplay/events/roadtotauevent/roadtotaueventresource",
                    "/lotus/storeitems/types/gameplay/events/roadtotauevent/roadtotaueventresource",
                ):
                    nm = de_worldstate.language_text_zh(
                        "/Lotus/Language/TauPrologue/RoadToTauEventResourceName"
                    )
                if not nm:
                    nm = de_worldstate._credits_asset(p, alert=True)
                if not nm:
                    if by_ref is None:
                        by_ref = await self._reward_names(locale)
                    nm = next(
                        (by_ref[k] for k in store_items_path_variants(p) if by_ref.get(k)), ""
                    )
                suffix = f" ×{cnt}" if isinstance(cnt, int) and cnt > 1 else ""
                if nm:
                    names.append(nm + suffix)
                else:
                    unknown.append((p.rsplit("/", 1)[-1], suffix))
            if names:
                rw["item_names"] = names
                rw["item"] = names[0]  # 中文名优先于 prettify 兜底
                if unknown:
                    rw["item_unknown"] = [t for t, _ in unknown]
            elif unknown:
                rw["item_names"] = []
                rw["item"] = (", " if i18n.is_en() else "、").join(
                    t + (" (unlisted)" if i18n.is_en() else "（未收录）") + sfx
                    for t, sfx in unknown
                )
        return data

    async def invasions(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "invasions", ttl=120)
        return data if data is not None else []

    async def news(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "news", ttl=300)
        return data if data is not None else []

    async def goals(self, platform: str) -> list[dict]:
        """限时活动（含 GracePeriod 宽限期内已结束的条目）。"""
        return await self.worldstate(platform, "goals", ttl=300) or []

    async def steel_path(self, platform: str) -> dict:
        return await self.worldstate(platform, "steelPath", ttl=600) or {}

    async def descendia(self, platform: str) -> dict:
        """沉沦之地（炼狱塔）：DE ``Descents``，每周 21 层。"""
        return await self.worldstate(platform, "descendia", ttl=900) or {}

    async def steel_path_incursions(self, platform: str) -> dict:
        """钢铁之路侵袭（每日 6 个钢路节点）。

        ⚠️ DE worldState **不下发**侵袭。社区（browse.wf，与仲裁排期同一作者）
        维护一张纯文本排期表 ``sp-incursions.txt``，每行
        ``<当日UTC零点的epoch秒>;<节点key,节点key,…>``，按今天的 UTC 零点取行即可，
        与 browse.wf/live 的「Steel Path Incursions」同源。取不到就返回空 dict。
        """
        day = int(time.time() // 86400) * 86400
        while True:
            result = await self.cache.get_or_fetch(
                f"steel-incursions:{day}",
                day + 86400 - time.time(),
                lambda: self._fetch_incursions(day),
                cache_if=bool,
            )
            today = int(time.time() // 86400) * 86400
            if day == today:
                return result
            day = today

    async def _fetch_incursions(self, day: int) -> dict:
        url = "https://browse.wf/sp-incursions.txt"

        async def download():
            text = await self._source_text(url, timeout=15.0)
            rows = {}
            for line in text.splitlines():
                key, sep, values = line.partition(";")
                key = key.strip()
                if sep and key.isdecimal():
                    nodes = [n.strip() for n in values.split(",") if n.strip()]
                    if nodes:
                        rows.setdefault(key, nodes)
            return rows

        def validate(rows):
            if not isinstance(rows, dict) or not all(
                isinstance(parts, list) and all(isinstance(node, str) and node for node in parts)
                for parts in rows.values()
            ):
                raise ValueError("钢铁侵袭排期格式错误")

        try:
            cache = getattr(self, "reference_tables", None)
            rows = (
                await cache.get(
                    "incursions",
                    86400,
                    download,
                    validate,
                    usable=lambda data, now: bool(data.get(str(int(now // 86400) * 86400))),
                )
                if cache
                else await download()
            )
            nodes = rows.get(str(day))
        except Exception:  # 取不到当日排期就降级为空
            return {}
        if not nodes:
            return {}
        expiry = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(day + 86400))
        return {"expiry": expiry, "nodes": nodes}

    # ---- 以下 6 个取数，DE 源的 parse_worldstate 已直接产出对应键 ----
    async def void_storms(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "voidStorms", ttl=60)
        return data if data is not None else []

    async def events(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "goals", ttl=TTL_WORLDSTATE_MID)
        return data if data is not None else []

    async def conclave(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "conclaveChallenges", ttl=TTL_WORLDSTATE_MID)
        return data if data is not None else []

    async def prime_vault(self, platform: str) -> dict:
        return await self.worldstate(platform, "primeVault", ttl=TTL_WORLDSTATE_MID) or {}

    async def clan_rewards(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "clanRewards", ttl=600)
        return data if data is not None else []

    async def flash_sales(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "flashSales", ttl=TTL_WORLDSTATE_MID)
        return data if data is not None else []

    async def construction(self, platform: str) -> dict:
        return await self.worldstate(platform, "constructionProgress", ttl=300) or {}

    async def synth_targets(self, platform: str) -> list[dict]:
        return await self.worldstate(platform, "synthTargets", ttl=600) or []

    async def syndicate_missions(self, platform: str) -> list[dict]:
        data = await self.worldstate(platform, "syndicateMissions", ttl=300)
        return data if data is not None else []

    async def bounty_cycle(self) -> dict:
        """browse.wf oracle 的赏金轮换表。

        返回 ``{"expiry", "rot", "vaultRot", "zarimanFaction", "bounties": {...}}``：
        其中 ``bounties`` 按 SyndicateMissions 的 Tag 给出本轮**节点（SolNode###）
        与挑战（/Lotus/Types/Challenges/…）**。

        为什么需要它：地球 / 金星 / 火卫二 的赏金 DE 会下发 Jobs，但
        **扎里曼（ZarimanSyndicate）/ 解剖圣所（EntratiLabSyndicate）/
        1999（HexSyndicate）的 Jobs 恒为空**，只有 oracle 才有「本轮是哪几个节点、
        每个节点的挑战是什么」，赏金卡才能补上任务名与任务目标。

        失败（网络/403/结构变化）时返回 ``{}``，调用方降级为只列等级。

        成功包最多缓存 15 分钟，到本轮 expiry 提前失效。请求限时 3.5 秒。
        """

        def validate_groups(data):
            if not isinstance(data.get("rot", ""), str):
                raise WarframeAPIError("赏金轮换标记必须为字符串")
            groups = data.get("bounties")
            if not isinstance(groups, dict) or not any(
                groups.get(tag) for _, tag, _ in ORACLE_REGIONS
            ):
                raise WarframeAPIError("赏金轮次缺少有效地区任务")
            for region, rows in groups.items():
                if not isinstance(region, str) or not region.strip() or not isinstance(rows, list):
                    raise WarframeAPIError("赏金地区任务表结构异常")
                for row in rows:
                    if not isinstance(row, dict) or not all(
                        isinstance(row.get(k), str) and row[k].strip()
                        for k in ("node", "challenge")
                    ):
                        raise WarframeAPIError("赏金任务缺少节点或挑战")

        return await self._oracle_bounties("bounty-cycle", validate_groups)

    async def location_bounties(self) -> dict:
        """browse.wf oracle 的当前点位赏金，按地区键和点位标签给出链资产路径。"""

        def validate_groups(data):
            cetus = data.get("CetusSyndicate")
            if not isinstance(cetus, dict) or not any(cetus.get(f"Tent{tag}") for tag in "ABC"):
                raise WarframeAPIError("点位赏金缺少希图斯任务")
            for tag, locations in data.items():
                if not tag.endswith("Syndicate"):
                    continue
                if not isinstance(locations, dict) or not locations:
                    raise WarframeAPIError("点位赏金地区结构异常")
                for job_paths in locations.values():
                    if (
                        not isinstance(job_paths, list)
                        or not job_paths
                        or not all(
                            isinstance(path, str) and path.startswith("/Lotus/")
                            for path in job_paths
                        )
                    ):
                        raise WarframeAPIError("点位赏金链路径无效")

        return await self._oracle_bounties("location-bounties", validate_groups)

    async def _oracle_bounties(self, endpoint: str, validate_groups) -> dict:

        def remaining_seconds(data):
            expiry = bounty_expiry(data.get("expiry")) if isinstance(data, dict) else None
            return expiry.timestamp() - time.time() if expiry else None

        def lifetime(data):
            return min(900, remaining_seconds(data) or 0)

        def validate(data):
            remaining = remaining_seconds(data)
            if remaining is None or remaining <= 0:
                raise WarframeAPIError("赏金轮次到期时间无效或已过期")
            validate_groups(data)

        try:
            data = await _wait_with_timeout(
                self._fetch_json(
                    f"{DEFAULT_ORACLE_BASE}/{endpoint}",
                    ttl=lifetime,
                    validator=validate,
                    headers=_ORACLE_HEADERS,
                    cache_key=f"oracle:{endpoint}",
                ),
                timeout=3.5,
            )
        except Exception:  # noqa: BLE001 —— 赏金的附加信息，拿不到不影响主流程
            return {}
        return data if isinstance(data, dict) else {}

    async def deep_archimedea(
        self, platform: str, *, raise_on_error: bool = False
    ) -> Optional[dict]:
        try:
            return await self.worldstate(platform, "deepArchimedea", ttl=600)
        except WarframeAPIError:
            if raise_on_error:
                raise
            return None

    async def temporal_archimedea(
        self, platform: str, *, raise_on_error: bool = False
    ) -> Optional[dict]:
        try:
            return await self.worldstate(platform, "temporalArchimedea", ttl=600)
        except WarframeAPIError:
            if raise_on_error:
                raise
            return None

    async def calendar(
        self, platform: str, *, raise_on_error: bool = False, resolve_rewards: bool = True
    ) -> Optional[dict]:
        try:
            data = await self.worldstate(platform, "calendar", ttl=600)
        except WarframeAPIError:
            if raise_on_error:
                raise
            return None
        if resolve_rewards and isinstance(data, dict):
            data = await self._resolve_calendar_rewards(data)
        return data

    async def _reward_names(self, locale: str) -> dict[str, str]:
        try:
            items = await self.wm_items()
        except WarframeAPIError:
            return {}
        by_ref = {}
        for item in items:
            if (ref := item.get("game_ref")) and (name := item.get(locale)):
                by_ref.setdefault(ref, name)
        return by_ref

    async def _resolve_calendar_rewards(self, data: dict) -> dict:
        missing = [
            ev
            for day in data.get("days") or []
            for ev in day.get("events") or []
            if ev.get("ref") and not ev.get("name")
        ]
        if missing:
            by_ref = await self._reward_names("zh")
            for ev in missing:
                if name := by_ref.get(ev["ref"]):
                    ev["name"] = name
        return data
