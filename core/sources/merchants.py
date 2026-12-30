"""言录使和娜塔喀萨的周商店。两个来源复用按镜像校验与落盘流程。"""

from __future__ import annotations

import asyncio
import json
from datetime import timezone

from .. import natahgasa, paths, weekly_shops
from ..logging_compat import logger
from ..rotation_refresh import FILES as ROTATION_FILES
from ..rotation_snapshots import (
    _parse_acrithis_observed,
    _parse_natahgasa_updated,
    community_acrithis_ok,
    community_natahgasa_ok,
)

from .endpoints import (
    ACRITHIS_CURRENT_URL,
    ACRITHIS_REVISION_API,
    ACRITHIS_WEEK_NAME,
    COMMUNITY_ACRITHIS_URLS,
    COMMUNITY_NATAHGASA_URLS,
    NATAHGASA_REVISION_API,
    NATAHGASA_WEEK_NAME,
    NATAHGASA_WIKI_URL,
)
from .errors import _CommunitySnapshotRejected


class WeeklyMerchants:
    async def acrithis_pool(self) -> dict:
        """言录使（Acrithis）商品池（静态，来自 ExportVendors）。"""
        return await asyncio.to_thread(self._load_acrithis_pool)

    def _load_acrithis_pool(self) -> dict:
        p = paths.PKG_DATA / "de" / "acrichis_pool.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _shop_reset(self, key: str, now=None) -> str:
        weekday, hour = weekly_shops.reset_schedule(key)
        if now is None:
            return self.next_weekly_reset(weekday=weekday, hour_utc=hour)
        now = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
        return self.next_weekly_reset(now=now, weekday=weekday, hour_utc=hour)

    def acrithis_next_reset(self) -> str:
        return self._shop_reset("acrichis")

    @staticmethod
    def _acrichis_runtime_ready() -> bool:
        return weekly_shops.runtime_ready("言录使")

    def _acrichis_snapshot(self) -> dict:
        return weekly_shops.snapshot(ACRITHIS_WEEK_NAME, self._load_json_file)

    def acrithis_week_expired(self) -> bool:
        """缺失、非法或过期的运行货单都需要自动获取。"""
        return not community_acrithis_ok(self._acrichis_snapshot())[0]

    async def acrithis_week(self) -> dict:
        """仅返回合法且未过期的运行货单；种子只提供静态目录。"""
        data = self._acrichis_snapshot()
        if not community_acrithis_ok(data)[0]:
            return {}
        data["next_reset"] = self.acrithis_next_reset()
        return data

    _expand_mw_current = staticmethod(weekly_shops.expand_mw_current)

    parse_acrichis_current = staticmethod(weekly_shops.parse_acrichis_current)

    async def _acrichis_page_revision(self):
        """言录使当期子页最近修订时间（UTC datetime）；失败返回 None（调用方降级按 observed 判定）。"""
        revs = await self._wiki_revisions(ACRITHIS_REVISION_API, "言录使")
        return next(iter(revs.values()), None)

    async def refresh_acrichis_week(self, community_only: bool = False, force: bool = False) -> str:
        self._ensure_open()
        generation = self._community_generation
        async with self._rotation_lock():
            self._ensure_open()
            if generation != self._community_generation:
                return "failed"
            if force:
                self._forget_rotation_http("acrichis")
            return await self._refresh_acrichis_week_locked(community_only, force)

    async def _refresh_acrichis_week_locked(
        self, community_only: bool = False, force: bool = False
    ) -> str:
        """言录使本周货单：过期后自动抓 wiki 当期上报子页刷新（2026-09-21 起）。

        DE 不下发每周实际 5 件；wiki《Acrithis/Current Offerings》是社区人工
        维护的当期上报（observed 日期随更）。纪律与效价刷新一致：

        - 每件英文名必须命中快照 ``_en_catalog``（15 件全池对照）才落盘，
          不认识的名字**绝不写半成品**；
        - ``observed`` 早于本周周一 00:00 UTC 视为「社区还没跟上」，不落盘
          （防止拿上周货单当本周的）。

        返回 "fresh"（未过期）/ "refreshed" / "not-updated" / "failed"。
        """
        if not self._acrichis_runtime_ready():
            return "failed"
        generation = self._community_generation
        expired = self.acrithis_week_expired()
        if not expired and not force:  # force：面板「从源头重抓」跳过这道门，其余闸门照旧
            self._note_comm("acrithis_week.json", "local_ok", "本周货单未到期")
            return "fresh"
        snap = self._acrichis_snapshot()
        catalog = snap.get("_en_catalog") or {}
        if not catalog:
            logger.warning("言录使快照缺 _en_catalog，无法自动刷新")
            return "failed"
        if community_only:
            # 显式社区模式：不请求 wiki HTTP 或 FlareSolverr
            return await self._community_acrithis_week(snap, expired)
        if self._rotation_observations().get("pages"):
            result = await self._check_rotation_revisions_locked()
            if generation != self._community_generation:
                return "failed"
            status = result["acrithis"]
            if status in {"fresh", "unchanged", "refreshed"}:
                return "fresh" if status == "unchanged" else status
            snap = self._acrichis_snapshot()
            fallback = await self._community_acrithis_week(snap, self.acrithis_week_expired())
            return "not-updated" if fallback == "failed" else fallback
        try:
            raw = await self.fetch_wiki_source(
                ACRITHIS_CURRENT_URL,
                ttl=0,
                validator=lambda source: self._validate_rotation_source("acrithis", source),
            )
        except Exception as e:  # noqa: BLE001 - 抓取失败走告警，不阻断
            if generation != self._community_generation:
                return "failed"
            logger.warning("言录使当期子页抓取失败：%s，尝试社区快照", e)
            return await self._community_acrithis_week(snap, expired)
        rev = await self._acrichis_page_revision()
        self._ensure_open()
        if generation != self._community_generation:
            return "failed"
        return self._adopt_acrichis_source(snap, raw, rev, expired)

    @staticmethod
    def _offering_values(items) -> list:
        """货单业务指纹：顺序、说明与动态 observed 日期不参与比较。"""
        return sorted(
            (str(it.get("name")), str(it.get("qty")), str(it.get("price")))
            for it in (items if isinstance(items, list) else [])
            if isinstance(it, dict) and isinstance(it.get("name"), str)
        )

    def _adopt_acrichis_source(self, snap, raw, rev, expired) -> str:
        from datetime import datetime, timedelta, timezone

        self._ensure_open()
        if not self._acrichis_runtime_ready():
            return "failed"
        catalog = snap.get("_en_catalog") or {}
        parsed = self.parse_acrichis_current(raw)
        if not parsed:
            logger.warning("言录使当期子页解析失败（模板结构变了？）")
            return "failed"
        observed = _parse_acrithis_observed(parsed.get("observed", ""))
        if observed is None:
            logger.warning("言录使当期上报日期无法解析：%r", parsed.get("observed"))
            return "failed"
        now = datetime.now(timezone.utc)
        monday = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        if not monday <= observed <= now:
            logger.info(
                "言录使上报日期不在本周已过时段（%s），本轮不落盘",
                parsed["observed"],
            )
            return "not-updated"
        # ★ 2026-10-05：wiki 把 observed 改成魔法词后它恒等于「今天」⇒ 上面的
        #   observed 闸门对新格式失效。补**页面修订时间戳**闸门（社区每周一编辑
        #   该页，实测 09-21 / 09-28 / 10-05 各有 "rotation updated"）；
        #   查询失败时降级为只按 observed 判定（记 WARN，不阻断刷新）。
        if not self._rotation_source_not_older("acrithis", rev):
            return "not-updated"
        if rev and (rev < monday or rev > now):
            logger.info(
                "言录使页面本周尚未修订（last rev %s < 本周一），本轮不落盘",
                rev.isoformat(),
            )
            return "not-updated"
        if len(set(parsed["items"])) != 5:
            return "failed"
        items: list[dict] = []
        for en in parsed["items"]:
            ent = catalog.get(en)
            if ent is None:
                # 子页名单与本地目录出现分歧（wiki 改了池子）→ 拒绝写半成品
                logger.error(
                    "言录使当期上报出现目录外物品 %r —— wiki 池子可能已"
                    "改动，需人工核对 _en_catalog 后重试",
                    en,
                )
                return "failed"
            it = {"name": ent["name"]}
            if ent.get("qty") is not None:
                it["qty"] = ent["qty"]
            it["price"] = ent["price"]
            items.append(it)
        # ★ 2026-10-18：observed / 页面修订两道闸门都可能被「本周有人编辑过页面、
        #   但货单还没改」骗过；每周 5 件不会与上周完全相同 ⇒ 与上周一致就当未更新。
        prev = self._offering_values(snap.get("items"))
        fingerprint = json.dumps(
            self._offering_values(items), ensure_ascii=False, separators=(",", ":")
        )
        if (
            self._processed_source_unchanged("acrithis", fingerprint)
            and self._offering_values(items) != prev
        ):
            return "not-updated" if expired else "unchanged"
        if prev and self._offering_values(items) == prev:
            if not expired:  # 强制重抓、本地货单还没到期：一样就是本地已是最新
                return "fresh"
            logger.info("言录使当期上报与上周货单完全相同（wiki 尚未更新），本轮不落盘")
            return "not-updated"
        out = {
            "expiry": self.acrithis_next_reset(),
            "channel": "wiki",
            "observed": parsed["observed"],
            "source": (
                f"wiki《Acrithis/Current Offerings》当期上报（observed "
                f"{parsed['observed']}）；插件自动抓取"
            ),
            "items": items,
            "_price_note": "价格来自静态候选目录，非本周实时核验；以游戏内为准",
            "_en_catalog": catalog,
            "_catalog_price_source": snap.get("_catalog_price_source", ""),
            "_reset_rule": snap.get("_reset_rule", ""),
            "_过期口径": snap.get("_过期口径", ""),
        }
        self._ensure_open()
        weekly_shops.save(ACRITHIS_WEEK_NAME, out)
        logger.info(
            "言录使本周货单已自动刷新（observed %s，%d 件）", parsed["observed"], len(items)
        )
        return "refreshed"

    async def _community_acrithis_week(self, snap: dict, expired: bool = True) -> str:
        """言录使兜底：读公开仓社区快照并落盘；校验不过返回 ``"failed"``。

        只替换动态字段（expiry/observed/items），本地 ``_en_catalog`` 等归档信息保留。
        """
        if not self._acrichis_runtime_ready():
            return "failed"
        prev = self._offering_values(snap.get("items"))
        prev_date = _parse_acrithis_observed(str(snap.get("observed") or ""))

        def accept(payload):
            ok, why = community_acrithis_ok(payload)
            stamp = str(payload.get("observed") or "")
            if not ok:
                raise _CommunitySnapshotRejected("stale", why, stamp)
            if not expired and prev_date:
                observed = _parse_acrithis_observed(stamp)
                if not observed or observed < prev_date:
                    raise _CommunitySnapshotRejected("stale", "比本地货单早", stamp)
            if prev and self._offering_values(payload["items"]) == prev:
                code = "stale" if expired else "fresh"
                raise _CommunitySnapshotRejected(code, "货单与本地相同", stamp)

        return await self._community_week(
            ROTATION_FILES["acrichis"],
            ACRITHIS_WEEK_NAME,
            COMMUNITY_ACRITHIS_URLS,
            snap,
            accept,
            weekly_shops.acrithis_document,
            "言录使",
        )

    async def _community_week(self, key, name, urls, snap, validate, build, label):
        """每个镜像取回后先验证。跨周或切换数据源的晚回包不得提交。"""
        generation = self._community_generation
        # 言录使本地历史文件为 acrichis_week.json，公开来源是 acrithis_week.json。
        # 诊断和缓存沿用公开文件名，运行副本必须继续使用旧目录名。
        payload = await self._community_json(urls, validator=validate)
        if generation != self._community_generation:
            return "failed"
        outcomes = {"stale": "not-updated", "fresh": "fresh"}
        if payload is None:
            return outcomes.get(self.community_log.get(key, {}).get("result"), "failed")
        try:
            validate(payload)
        except _CommunitySnapshotRejected as exc:
            self._note_comm(key, exc.result, str(exc), exc.stamp)
            return outcomes.get(exc.result, "failed")
        out = build(snap, payload)
        self._ensure_open()
        weekly_shops.save(name, out)
        logger.info(
            "%s本周货单已从社区快照刷新（observed %s，%d 件）",
            label,
            out["observed"],
            len(out["items"]),
        )
        self._note_comm(key, "adopted", "", payload.get("expiry"))
        return "refreshed"

    def natahgasa_next_reset(self, now=None) -> str:
        return self._shop_reset("natahgasa", now)

    @staticmethod
    def _natahgasa_runtime_ready() -> bool:
        return weekly_shops.runtime_ready("娜塔喀萨")

    def _natahgasa_snapshot(self) -> dict:
        return weekly_shops.snapshot(NATAHGASA_WEEK_NAME, self._load_json_file)

    def natahgasa_week_expired(self, now=None) -> bool:
        """缺失、非法或过期的运行货单都需要自动获取。"""
        return not community_natahgasa_ok(self._natahgasa_snapshot(), now=now)[0]

    async def natahgasa_week(self, now=None) -> dict:
        """仅返回合法且未过期的当周货单；过期不自动顺延，由上层标明上期或等待更新。"""
        data = self._natahgasa_snapshot()
        if not community_natahgasa_ok(data, now=now)[0]:
            return {}
        data["next_reset"] = self.natahgasa_next_reset(now=now)
        return data

    parse_natahgasa_wares = staticmethod(natahgasa.parse_natahgasa_wares)

    async def _natahgasa_page_revision(self):
        """娜塔喀萨 Wiki 页面最近修订时间（UTC datetime）；失败返回 None。"""
        revs = await self._wiki_revisions(NATAHGASA_REVISION_API, "娜塔喀萨")
        return next(iter(revs.values()), None)

    _natahgasa_values = staticmethod(natahgasa.wares_values)

    def _natahgasa_keep_local(self, snap, observed, items, *, expired, now):
        """有效本周数据禁止倒退；只让完整的历史货单参与跨周去重。"""
        local_obs = _parse_natahgasa_updated(snap.get("observed"), now=now)
        if local_obs is None or not community_natahgasa_ok(snap, now=local_obs)[0]:
            return None
        local_ok = community_natahgasa_ok(snap, now=now)[0]
        if local_ok and observed < local_obs:
            return "fresh"
        if self._natahgasa_values(snap["items"]) != self._natahgasa_values(items):
            return None
        if local_ok and observed == local_obs:
            return "fresh"
        if expired and local_obs.isocalendar()[:2] < observed.isocalendar()[:2]:
            return "not-updated"
        return None

    async def refresh_natahgasa_week(
        self, community_only: bool = False, force: bool = False
    ) -> str:
        self._ensure_open()
        generation = self._community_generation
        async with self._natahgasa_refresh_lock:
            self._ensure_open()
            if generation != self._community_generation:
                return "failed"
            if community_only and not force and not self.natahgasa_week_expired():
                force = self.rotation_refresh.due("natahgasa")
            if force:
                self._forget_rotation_http("natahgasa")
            result = await self._refresh_natahgasa_week_locked(community_only, force)
            if generation == self._community_generation and (
                result == "refreshed" or (force and result == "fresh")
            ):
                self.rotation_refresh.checked("natahgasa")
            return result

    async def _refresh_natahgasa_week_locked(
        self, community_only: bool = False, force: bool = False
    ) -> str:
        """娜塔喀萨本周货单刷新：优先读有效社区快照，直读 Wiki 与本地缓存沿用现有策略。"""
        if not self._natahgasa_runtime_ready():
            return "failed"
        generation = self._community_generation
        expired = self.natahgasa_week_expired()
        if not expired and not force:
            self._note_comm("natahgasa_week.json", "local_ok", "本周货单未到期")
            return "fresh"
        snap = self._natahgasa_snapshot()
        if community_only:
            return await self._community_natahgasa_week(snap, expired)
        # 优先读有效社区快照；已采用新快照直接返回，未更新或不可达再直读英文 Wiki
        comm_st = await self._community_natahgasa_week(snap, expired)
        if generation != self._community_generation:
            return "failed"
        if comm_st == "refreshed":
            return "refreshed"
        if comm_st == "fresh" and not force:
            return "fresh"
        try:
            raw = await self.fetch_wiki_source(NATAHGASA_WIKI_URL, ttl=0)
        except Exception as exc:  # noqa: BLE001 - 抓取失败保留本地缓存与社区状态
            if generation != self._community_generation:
                return "failed"
            logger.warning("娜塔喀萨 Wiki 页面抓取失败：%s", exc)
            return comm_st if comm_st in ("fresh", "not-updated") else "failed"
        rev = await self._natahgasa_page_revision()
        self._ensure_open()
        if generation != self._community_generation:
            return "failed"
        wiki_st = self._adopt_natahgasa_source(snap, raw, rev, expired)
        if wiki_st == "failed" and comm_st in ("fresh", "not-updated"):
            return comm_st
        return wiki_st

    def _adopt_natahgasa_source(self, snap: dict, raw: str, rev, expired: bool, now=None) -> str:
        from datetime import datetime, timedelta, timezone

        self._ensure_open()
        if not self._natahgasa_runtime_ready():
            return "failed"
        now = now or datetime.now(timezone.utc)
        parsed = self.parse_natahgasa_wares(raw, now=now)
        if not parsed:
            logger.warning("娜塔喀萨 Wiki 当期 Wares 解析失败（格式或价格异常）")
            return "failed"
        observed_dt = _parse_natahgasa_updated(parsed.get("observed", ""), now=now)
        if observed_dt is None:
            logger.warning("娜塔喀萨更新日期无法解析：%r", parsed.get("observed"))
            return "failed"
        monday = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        if not monday <= observed_dt <= now:
            logger.info(
                "娜塔喀萨货单更新日期不在本周已过时段（%s），本轮不落盘",
                parsed["observed"],
            )
            return "not-updated"
        if rev and (rev < monday or rev > now):
            logger.info(
                "娜塔喀萨 Wiki 本周尚未修订（last rev %s < 本周一），本轮不落盘",
                rev.isoformat(),
            )
            return "not-updated"
        item_cat = snap.get("_en_catalog") or {}
        res_cat = snap.get("_resource_catalog") or {}
        items: list[dict] = []
        for raw_it in parsed["items"]:
            en = raw_it["en"]
            ent = item_cat.get(en)
            zh_name = ent["name"] if isinstance(ent, dict) and ent.get("name") else en
            costs = []
            for c in raw_it["costs"]:
                c_en = c["en"]
                c_zh = res_cat.get(c_en) or c_en
                costs.append({"name": c_zh, "en": c_en, "qty": c["qty"]})
            items.append(
                {
                    "name": zh_name,
                    "en": en,
                    "pack_qty": raw_it["pack_qty"],
                    "badge_count": raw_it["badge_count"],
                    "weekly_limit": raw_it["weekly_limit"],
                    "personal_remaining": raw_it["personal_remaining"],
                    "costs": costs,
                }
            )
        keep = self._natahgasa_keep_local(snap, observed_dt, items, expired=expired, now=now)
        if keep:
            return keep
        out = {
            "expiry": self.natahgasa_next_reset(now=now),
            "channel": "wiki",
            "observed": parsed["observed"],
            "updated_label": parsed["updated_label"],
            "source": (
                f"wiki《Natahgasa》当期 Wares（observed {parsed['observed']}）；插件自动抓取"
            ),
            "items": items,
            "_en_catalog": item_cat,
            "_resource_catalog": res_cat,
            "_reset_rule": snap.get("_reset_rule", ""),
            "_source_note": snap.get("_source_note", ""),
            "_过期口径": snap.get("_过期口径", ""),
        }
        ok, why = community_natahgasa_ok(out, now=now)
        if not ok:
            logger.warning("娜塔喀萨构建结果未通过校验：%s", why)
            return "failed"
        self._ensure_open()
        weekly_shops.save(NATAHGASA_WEEK_NAME, out)
        logger.info(
            "娜塔喀萨本周货单已自动刷新（observed %s，%d 件）",
            parsed["observed"],
            len(items),
        )
        return "refreshed"

    async def _community_natahgasa_week(self, snap: dict, expired: bool = True, now=None) -> str:
        """娜塔喀萨社区快照通道：读公开仓 bot-data/natahgasa_week.json 并落盘。"""
        if not self._natahgasa_runtime_ready():
            return "failed"

        def _validate_natahgasa_payload(payload):
            ok, why = community_natahgasa_ok(payload, now=now)
            stamp = str(payload.get("observed") or "")
            if not ok:
                raise _CommunitySnapshotRejected("stale", why, stamp)
            observed = _parse_natahgasa_updated(stamp, now=now)
            # 同周改价时，旧镜像不能覆盖已核准的较新修订。无修订号的旧格式仍可换周。
            if community_natahgasa_ok(snap, now=now)[0]:
                previous = _parse_natahgasa_updated(snap.get("observed"), now=now)
                if observed < previous:
                    raise _CommunitySnapshotRejected("stale", "比本地观测日期早", stamp)
                conflict = natahgasa.correction_conflict(snap, payload)
                if conflict:
                    raise _CommunitySnapshotRejected("stale", conflict, stamp)
            keep = self._natahgasa_keep_local(
                snap, observed, payload["items"], expired=expired, now=now
            )
            if keep == "not-updated":
                raise _CommunitySnapshotRejected("stale", "货单与上期相同", stamp)
            if keep == "fresh":
                raise _CommunitySnapshotRejected("fresh", "远端货单不比本地新", stamp)

        return await self._community_week(
            ROTATION_FILES["natahgasa"],
            NATAHGASA_WEEK_NAME,
            COMMUNITY_NATAHGASA_URLS,
            snap,
            _validate_natahgasa_payload,
            weekly_shops.natahgasa_document,
            "娜塔喀萨",
        )
