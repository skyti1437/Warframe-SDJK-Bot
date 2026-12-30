"""Warframe Market 的按需统计、抓取队列、失败退避和续跑。"""

from __future__ import annotations

import asyncio
import time
from typing import Optional

from .. import paths
from ..logging_compat import logger

from .endpoints import (
    DATA_DIR,
    RANKS_NAME,
    RANK_MIN_COVERAGE,
    RIVEN_RT_MANUAL_COOLDOWN,
    RIVEN_RT_NAME,
    RIVEN_RT_TOP_PRICES,
    TTL_WM_STATS,
)
from .errors import WarframeAPIError


def _rank_candidate(it: dict) -> bool:
    """价格榜爬取候选（决定抓取规模与榜单口径）。

    * 甲：**只有套装**（WM 已不再挂整件 Prime 甲，套装才是实际交易物）；
    * 武器：整件武器 + 套装（暮斩这类非 Prime 整件也在内），排除蓝图/部件；
    * 卡 / 赋能 / 部件 / 遗物全量。
    """
    tags = set(it.get("tags") or [])
    if "mod" in tags or "arcane_enhancement" in tags or "relic" in tags or "component" in tags:
        return True
    if "warframe" in tags:
        return "set" in tags
    if "weapon" in tags:
        return "blueprint" not in tags
    return False


# ★ 2026-10-23：紫卡实时排行（WM 拍卖）的目标武器集参数。
RIVEN_RT_TOP_N = 60  # 取 DE 周报热度前 N 把
RIVEN_RT_MAX_DISP = 0.7  # 原倾向（取消前旧值）≤ 此值：数值 ×1.7~2.4，1.2 热修后涨幅最大


def riven_realtime_targets(
    weekly_entries: list,
    wm_weapons: list,
    dispositions: dict,
    families: dict | None = None,
    *,
    top_n: int = RIVEN_RT_TOP_N,
    max_disp: float = RIVEN_RT_MAX_DISP,
) -> list[str]:
    """紫卡实时排行的**目标武器集**（WM ``url_name`` 列表，已去重、家族只留主武器）。

    ★ 关键：DE 周报的 ``compatibility`` 是**内部名**（`1999InfShotgunWeapon` / `CrpBriefcaseLauncher`
    这类），**不是 WM 的 url_name** —— 必须经 ``wm_weapons``（WM 紫卡武器表，含 ``en``/``zh``/``url_name``）
    按英文名（小写）或中文名解析；解析不到的（内部/废弃条目）直接跳过。

    两路合并（2026-10-23 指令）：
      ① DE 周报**热度前 N** —— 按解析出的 ``url_name`` 聚合，热度 = 0 洗 + 已洗的 ``pop`` 之和；
      ② **原倾向 ≤ ``max_disp``**（取消前旧值，来自 ``dispositions_rivenmirror.json``）——
         这批紫卡数值 ×1.7~2.4，1.2 热修后涨幅最大，周报里反而可能排不上前 N。

    家族处理与 ``wr`` 同规则：变体折算到**母武器** ``url_name``（WM 紫卡拍卖按母武器挂）。
    **不抓全部 670 把**，只抓这批目标。
    """
    fam_groups = (families or {}).get("families") or {}
    # ★ 2026-10-25：家族表按名字查**不分大小写**（家族表写「MK1-Paris」、倾向表写「Mk1-Paris」，
    #   原来查不到 ⇒ mk1-paris 没折回 paris，WM 400 item_not_exist）
    fam_by_name = {str(k).lower(): v for k, v in ((families or {}).get("by_name") or {}).items()}

    by_name: dict[str, str] = {}
    name_of_url: dict[str, str] = {}
    # 只保留 WM 原始紫卡表中存在的 slug（合并表带 game_ref 的行）。
    # 倾向表补全的变体不一定能在拍卖接口查询，可能返回 400 item_not_exist。
    wm_real: set[str] = set()
    for w in wm_weapons or []:
        url = str(w.get("url_name") or "")
        if not url:
            continue
        if w.get("game_ref"):
            wm_real.add(url)
        for key in (w.get("en"), w.get("zh")):
            k = str(key or "").strip()
            if k:
                by_name.setdefault(k.lower(), url)
        nm = str(w.get("en") or w.get("zh") or "").strip()
        if nm:
            name_of_url.setdefault(url, nm)

    # ★ 变体（Prime/赤毒/…）在**原始** WM `/riven/weapons` 里常常缺席，是插件从
    #   `dispositions_rivenmirror.json` 静态补全进合并表的（该表**以英文名为键**，
    #   行内另有 `zh`/`url_name`）⇒ 名字来源**同时**取两边，家族折叠才不会因传了哪张表而失效。
    for en_name, row in (dispositions or {}).items():
        if not isinstance(row, dict):
            continue
        url = str(row.get("url_name") or "")
        if not url:
            continue
        for nm in (str(en_name or "").strip(), str(row.get("zh") or "").strip()):
            if nm:
                by_name.setdefault(nm.lower(), url)
        nm = str(en_name or row.get("zh") or "").strip()
        if nm:
            name_of_url.setdefault(url, nm)

    url_of_name = {v: k for k, v in name_of_url.items()}

    def main_of(url: str) -> str:
        """变体 → 母武器 url_name（家族表按**显示名**索引：url→名→家族→母武器）。

        成员按字母排序，首项可能是 Kuva Sobek 这样的变体。优先选 WM 原始表中
        存在且英文名最短的候选，缺原始表信息时退回旧规则。
        """
        name = name_of_url.get(url)
        key = fam_by_name.get(name.lower()) if name else None
        members = fam_groups.get(key) if key else None
        if not members:
            return url
        urls = [by_name.get(str(m).lower()) for m in members]
        real = [u for u in urls if u and u in wm_real]
        if real:
            return min(real, key=lambda u: (len(name_of_url.get(u, u)), u))
        main_name = str(members[0])
        return by_name.get(main_name.lower(), url_of_name.get(main_name, url))

    picked: dict[str, int] = {}

    hot: dict[str, int] = {}
    for e in weekly_entries or []:
        c = e.get("compatibility")
        if not c:
            continue
        url = by_name.get(str(c).strip().lower())
        if not url:
            continue
        hot[url] = hot.get(url, 0) + int(e.get("pop") or 0)
    for url, pop in sorted(hot.items(), key=lambda kv: -kv[1])[: max(0, top_n)]:
        picked[main_of(url)] = max(picked.get(main_of(url), 0), pop)

    for row in (dispositions or {}).values():
        if not isinstance(row, dict):
            continue
        url = str(row.get("url_name") or "")
        disp = row.get("disposition")
        if not url or not isinstance(disp, (int, float)):
            continue
        if float(disp) <= max_disp:
            picked.setdefault(main_of(url), 0)

    if wm_real:  # 兜底：WM 原始表里没有的 url 一律不抓（折不回母武器的孤儿变体）
        return sorted(u for u in picked if u in wm_real)
    return sorted(picked)


class MarketRankings:
    # WM /auctions/search 约每 90 秒允许 8 次请求。每项隔 15 秒，为 wr 查询留出余量，
    # 限流后退避 100 秒以跨过窗口。连续 4 次失败后保存进度，下次续跑。
    RIVEN_RT_GAP_S = 15.0

    RIVEN_RT_FAIL_BACKOFF_S = 100.0

    RIVEN_RT_MAX_FAIL_STREAK = 4

    @staticmethod
    def _rank_record(it: dict, stats: dict) -> Optional[dict]:
        """单个物品的统计 → 排行行。

        * MOD 卡只取 0 级成交（维护者要求「全部可交易的 0 级卡片」）；
        * **必须有 48h 成交**才入榜 —— 只有 90 天旧数据的物品没有
          「当前价」，排进榜里只会显示一排「—」（玩家反馈）。
        """
        h48 = list(stats.get("h48") or [])
        d90 = list(stats.get("d90") or [])
        tags = it.get("tags") or []
        if "mod" in tags:
            h48 = [r for r in h48 if not r.get("rank")]
            d90 = [r for r in d90 if not r.get("rank")]
        med48 = [r["median"] for r in h48 if r.get("median")]
        if not med48:
            return None
        mins = [r["min"] for r in h48 if r.get("min")]
        maxs = [r["max"] for r in h48 if r.get("max")]
        # 「上期中位」= 当前 48h 窗口之前的两天（d90 日线按时间升序，
        # 去掉最近两天的点后取最后两个），给用户一个价格走势参照
        prev = [r for r in d90[:-2] if r.get("median")][-2:]
        prev_med = round(sum(r["median"] for r in prev) / len(prev), 1) if prev else 0
        return {
            "zh": it.get("zh") or "",
            "en": it.get("en") or "",
            "game_ref": it.get("game_ref") or "",
            "tags": tags,
            "median48": round(sum(med48) / len(med48), 1),
            "min48": min(mins) if mins else 0,
            "max48": max(maxs) if maxs else 0,
            "median_prev": prev_med,
            "vol48": sum(r.get("volume") or 0 for r in h48),
            "vol90": sum(r.get("volume") or 0 for r in d90),
        }

    async def crawl_wm_ranks(self, limit: Optional[int] = None) -> int:
        """单飞包装：自动循环与手动「排行 刷新」/ 面板按钮同时触发时只跑一份（2026-10-24）。

        两路并发会各自读旧游标、各自落盘互相覆盖，还会双倍占用 WM 限速；后到的直接返回当前已入榜数。
        """
        self._ensure_open()
        lock = self._crawl_lock("_rank_crawl_lock")
        if lock.locked():
            self._note_manual_crawl("degraded", "已有价格榜抓取在进行，本轮未重复执行")
            return len((await self._read_snapshot(RANKS_NAME) or {}).get("rows") or {})
        async with lock:
            try:
                return await self._crawl_wm_ranks(limit)
            finally:
                self._rank_crawl_finished_at = time.time()

    def _crawl_lock(self, name: str) -> asyncio.Lock:
        lock = getattr(self, name, None)
        if lock is None:
            lock = asyncio.Lock()
            setattr(self, name, lock)
        return lock

    async def _crawl_wm_ranks(self, limit: Optional[int] = None) -> int:
        """抓取 WM 成交统计并落盘（约 3200 项，实测 1 项/4 秒）。

        2026-09-14 重做续跑逻辑：全量一轮要好几个小时，占用 WM 全局限速会
        拖慢用户的 wm/wr 查询，所以改成**游标续跑**——

        - 落盘记录 ``cursor``（下次从第几项继续）与 ``rows``（已抓结果）；
        - 每轮最多抓 ``limit`` 项，抓完就收工，下一轮（次日闲时）接着跑；
        - 跑满一轮（cursor 回到 0）**且成功率 ≥ RANK_MIN_COVERAGE** 才更新 ``ts``，整体刷新周期仍是 48h；
          失败项进 ``retry``，下次先补（2026-10-17）；不足 80% 记 ``low_coverage``、``ts`` 不动；
        - 每 50 项落一次盘，中断不丢已抓部分，排行查询始终能显示已完成部分。

        Args:
            limit: 本轮最多抓取项数；None = 不限（一次跑完）。

        Returns:
            当前已入榜的物品数。
        """
        self._ensure_open()
        self._rank_save_failed = False
        self._rank_source_empty = False
        items = [it for it in await self.wm_items() if _rank_candidate(it)]
        total = len(items)
        self._rank_source_empty = total == 0
        old = await self._read_snapshot(RANKS_NAME) or {}
        if total == 0:
            # 物品表取不到时 total=0，旧实现会「瞬间跑满一轮」并刷新 ts（一项没抓却标成新的）
            logger.warning("价格榜单抓取：WM 物品表为空（可能取不到），本轮跳过、不刷新时间")
            self._note_manual_crawl("degraded", "物品表为空，本轮未刷新榜单")
            return len(old.get("rows") or {})
        targets = [it.get("url_name") or "" for it in items]
        target_set = set(targets)
        rows: dict = {k: v for k, v in (old.get("rows") or {}).items() if k in target_set}
        cursor = int(old.get("cursor") or 0)
        if cursor >= total:  # 上一轮已跑满，从头开始新一轮
            cursor = 0
        # failed 记录本轮请求失败项，retry 记录上一轮待补项。
        # 仅在成功率达到 RANK_MIN_COVERAGE 时更新时间戳。覆盖不足时保留旧数据，
        # 由面板提示并在下个闲时窗口补抓。
        failed: set = set(old.get("round_failed") or []) & target_set
        retry: list = [s for s in dict.fromkeys(old.get("retry") or []) if s in target_set]
        low = bool(old.get("low_coverage"))
        ts = old.get("ts") or ""
        coverage = old.get("coverage")
        if old.get("cursor_targets") != targets:
            # 旧断点或目标序列变化：旧下标不能套在新列表上，完整重扫后才认证覆盖率。
            cursor, low, coverage = 0, False, None
        by_slug = {it.get("url_name"): it for it in items if it.get("url_name")}
        save_failed = False
        attempted: dict[str, bool] = {}

        def _now_iso() -> str:
            return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())

        async def _fetch(it: dict) -> bool:
            """抓一项；返回请求是否成功（成功但无 48h 成交 = 成功 + 出榜）。"""
            self._ensure_open()
            slug = it.get("url_name") or ""
            if slug in attempted:
                return attempted[slug]  # 补抓与主游标重叠时复用本次结果，不重复请求或重判成功。
            # ★ 2026-10-03 僵尸行修复（价格排行交办）：`rec is None` 必须与「请求失败」严格区分 ——
            #   请求失败（网络抖动）⇒ 保留旧行；_rank_record 返回 None = 确实无 48h 成交 ⇒ 出榜。
            try:
                stats = await self.wm_statistics(slug, "pc")
            except Exception:  # noqa: BLE001 - 单项请求失败不阻断整轮
                stats = None
            self._ensure_open()
            if stats is None:
                attempted[slug] = False
                return False
            rec = self._rank_record(it, stats)
            if rec:
                rec["at"] = _now_iso()  # 每行记自己的成功时间（整榜 ts 不代表每行都新）
                rows[slug] = rec
            else:
                rows.pop(slug, None)
            attempted[slug] = True
            return True

        async def _save(cur: int) -> None:
            nonlocal save_failed
            ok = await self._write_snapshot(
                RANKS_NAME,
                {
                    "ts": ts,
                    "cursor": cur,
                    "cursor_targets": targets,
                    "total": total,
                    "done": cur,
                    "rows": rows,
                    "round_failed": sorted(failed),
                    "retry": retry,
                    "coverage": coverage,
                    "low_coverage": low,
                },
            )
            if ok is False:
                save_failed = self._rank_save_failed = True

        done = 0
        # ① 先补上一轮失败的物品
        still: list = []
        for slug in retry:
            it = by_slug.get(slug)
            if it is None:  # 已不在候选里（下架 / 不再可交易）
                continue
            if limit is not None and done >= limit:
                still.append(slug)
                continue
            done += 1
            if not await _fetch(it):
                still.append(slug)
                failed.add(slug)
            else:
                failed.discard(slug)
        retry = still
        if low and (total - len(retry)) / total >= RANK_MIN_COVERAGE:
            ts, low = _now_iso(), False  # 上一轮靠补抓达标
            coverage = round((total - len(retry)) / total, 3)
        # ② 主游标续跑
        idx = cursor
        while idx < total:
            it = items[idx]
            slug = it.get("url_name") or ""
            already = slug in attempted
            if not already and limit is not None and done >= limit:
                break
            if slug:
                if await _fetch(it):
                    failed.discard(slug)
                    if slug in retry:
                        retry.remove(slug)
                else:
                    failed.add(slug)
            idx += 1
            if not already:
                done += 1
            if not already and done % 50 == 0:
                await _save(idx)
        finished = idx >= total
        if finished:
            cov = (total - len(failed)) / total
            coverage = round(cov, 3)
            if cov >= RANK_MIN_COVERAGE:
                ts, low = _now_iso(), False
            else:
                low = True  # ts 不动：下个闲时继续，先补失败项
            retry = sorted(set(retry) | failed)
            failed = set()
        await _save(0 if finished else idx)
        if save_failed:
            logger.warning("价格榜单落盘失败（磁盘满 / 无权限？），本轮结果可能未保存")
        logger.info(
            "价格榜单抓取：本轮 %d 项，累计 %d/%d%s；待补 %d 项",
            done,
            idx,
            total,
            (f"（本轮跑满，覆盖率 {coverage:.0%}" + ("，不足 80%，时间不刷新）" if low else "）"))
            if finished
            else "",
            len(retry),
        )
        if save_failed:
            self._note_manual_crawl("error", "本轮榜单保存失败")
        elif not finished or low or failed or retry:
            self._note_manual_crawl("degraded", "本轮存在未完成或失败项目，榜单尚待补抓")
        else:
            self._note_manual_crawl("ok", "本轮抓取完成")
        return len(rows)

    # ------------------------------------------------------------------
    # 紫卡实时排行（WM 拍卖快照）
    # ------------------------------------------------------------------
    async def crawl_riven_realtime(self, limit: Optional[int] = None) -> int:
        """单飞包装：凌晨自动重建与手动「紫卡排行 刷新」/ 面板按钮只跑一份（2026-10-24），理由同 `crawl_wm_ranks`。"""
        self._ensure_open()
        lock = self._crawl_lock("_riven_rt_lock")
        if lock.locked():
            self._note_manual_crawl("degraded", "已有紫卡现价抓取在进行，本轮未重复执行")
            return len((await asyncio.to_thread(self.riven_realtime_rows)).get("rows") or {})
        async with lock:
            try:
                return await self._crawl_riven_realtime(limit)
            finally:
                self._riven_rt_finished_at = time.time()

    async def _crawl_riven_realtime(self, limit: Optional[int] = None) -> int:
        """抓紫卡实时排行快照（WM 拍卖）并落盘；返回已入表武器数。

        2026-10-23（玩家报「紫卡排行用的 DE 周报时效差，1.2 热修后暴涨看不出」）：
        周报**每周一 00:00 UTC 才更新一次**，热修后那几周全是旧数；这里改用
        **WM 拍卖的实时挂单**做默认视图（周报保留作 `紫卡排行 周报` 子视图）。

        续跑逻辑与 `crawl_wm_ranks` 同套：
        - 目标集 = `riven_realtime_targets()`（周报热度前 N + 原倾向 ≤0.7，去重、折母武器）；
        - 落盘记 ``cursor`` / ``rows``，每轮最多 ``limit`` 项，**每 20 项落一次盘**，中断可续；
        - 跑满一轮**且成功率 ≥ RANK_MIN_COVERAGE** 才更新 ``ts``；失败项进 ``retry`` 下次先补；
        - 每把只查价格升序一次；节奏见 `RIVEN_RT_GAP_S` 等类常量（拍卖搜索限得严，2026-10-24）。
        """
        self._ensure_open()
        weekly = await self.de_weekly_rivens()
        weapons = await self.wm_riven_weapons()
        local = await asyncio.to_thread(paths.load_json, DATA_DIR / "dispositions_rivenmirror.json")
        disp = local.get("entries") or {} if isinstance(local, dict) else {}
        fam = await asyncio.to_thread(paths.load_table, "de/riven_families.json")
        targets = riven_realtime_targets(weekly.get("entries") or [], weapons, disp, fam)

        old = await self._read_snapshot(RIVEN_RT_NAME) or {}
        rows: dict = old.get("rows") or {}
        cursor = int(old.get("cursor") or 0)
        total = len(targets)
        if total == 0:
            logger.warning("紫卡 WM 现价：目标集为空（周报/武器表取不到？），本轮跳过")
            self._note_manual_crawl("degraded", "目标集为空，本轮未刷新现价")
            return len(rows)
        if cursor >= total:
            cursor = 0
        # 目标集变化后，旧目标的失败项会让覆盖率失真。
        failed: set = set(old.get("round_failed") or []) & set(targets)
        retry: list = list(dict.fromkeys(old.get("retry") or []))
        ts = old.get("ts") or ""
        coverage = old.get("coverage")
        save_failed = False

        def _now_iso() -> str:
            return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())

        last_err = ""
        # WM 返回 400 item_not_exist 的 slug 从目标集移除，不计连续失败和覆盖率。
        invalid: set = set(old.get("invalid") or []) & set(targets)
        targets = [t for t in targets if t not in invalid]
        total = len(targets)
        if total == 0:
            logger.warning("紫卡 WM 现价：目标集全被标为无效，本轮跳过")
            self._note_manual_crawl("degraded", "目标集均无效，本轮未刷新现价")
            return len(rows)
        if cursor >= total:
            cursor = 0
        # 游标只对保存时的有效目标序列成立。旧快照没有序列，或目标顺序/成员变化，
        # 保守从头重抓，不能把旧下标套在压缩后的列表上而漏掉尚未请求的武器。
        if old.get("cursor_targets") != targets:
            cursor = 0
            retry = []  # 主游标将覆盖整个有效序列，不再先补同一批条目。
        # 目标集随周报热度变化，移除已退出目标集的旧价格以保持计数一致。
        stale = [k for k in rows if k not in set(targets)]
        for k in stale:
            rows.pop(k, None)

        async def _one(slug: str):
            """取一把武器的挂单并算指标；返回 True（成功）/ False（失败，待补）/ None（WM 无此条目）。"""
            nonlocal last_err
            try:
                auctions = await self.wm_riven_auctions(slug, "pc", sorts=("price_asc",), retries=0)
            except Exception as exc:  # noqa: BLE001 - 单项失败不阻断整轮
                msg = str(exc) or type(exc).__name__
                if "400 Bad Request" in msg or "item_not_exist" in msg:
                    return None
                last_err = f"{slug}: {msg}"[:160]
                return False
            prices: list[int] = []
            online_low: Optional[int] = None
            for a in auctions or []:
                if a.get("closed") or a.get("visible") is False:
                    continue
                b = a.get("buyout_price")
                if b is None:
                    b = a.get("starting_price")
                if not b:
                    continue
                prices.append(int(b))
                owner = (a.get("owner") or {}).get("status")
                if owner in ("ingame", "online"):
                    online_low = int(b) if online_low is None else min(online_low, int(b))
            if not prices:
                rows.pop(slug, None)
                return True
            top = sorted(prices)[:RIVEN_RT_TOP_PRICES]
            mid = (
                top[len(top) // 2]
                if len(top) % 2
                else round((top[len(top) // 2 - 1] + top[len(top) // 2]) / 2, 1)
            )
            rows[slug] = {
                "online_low": online_low,
                "low": min(prices),
                "median": mid,
                "listings": len(prices),
                "at": _now_iso(),
            }
            return True

        async def _save(cur: int) -> bool:
            active = [t for t in targets if t not in invalid]
            # 本轮才发现的 400 也会在下次被过滤，保存时同步压缩已扫描前缀的游标。
            resume = sum(t not in invalid for t in targets[:cur])
            return (
                await self._write_snapshot(
                    RIVEN_RT_NAME,
                    {
                        "ts": ts,
                        "cursor": resume,
                        "cursor_targets": active,
                        "rows": rows,
                        "round_failed": sorted(failed),
                        "retry": sorted(failed),
                        "invalid": sorted(invalid),
                        "coverage": coverage,
                        "total": len(active),
                    },
                )
                is not False
            )

        # 补抓失败项与主游标分开，避免补抓计入进度而跳过当前轮目标。
        # 由爬取层统一限速和退避，达到连续失败上限后保存断点。
        n_done = 0
        streak = 0
        aborted = False

        async def _step(slug: str) -> None:
            nonlocal n_done, streak, aborted
            self._ensure_open()
            ok = await _one(slug)
            self._ensure_open()
            n_done += 1
            if ok is None:
                invalid.add(slug)
                failed.discard(slug)
                rows.pop(slug, None)
                logger.info("紫卡 WM 现价：%s 在 WM 不存在（400），移出目标集", slug)
                await asyncio.sleep(self.RIVEN_RT_GAP_S)
                return
            if ok:
                failed.discard(slug)
                streak = 0
                await asyncio.sleep(self.RIVEN_RT_GAP_S)
            else:
                failed.add(slug)
                streak += 1
                if streak >= self.RIVEN_RT_MAX_FAIL_STREAK:
                    aborted = True
                else:
                    await asyncio.sleep(self.RIVEN_RT_FAIL_BACKOFF_S)

        if stale:  # 裁剪结果立刻落盘，别让「已收录」在下一次存盘前继续溢出
            save_failed = (not await _save(cursor)) or save_failed
        target_set = set(targets)
        remaining = set(targets[cursor:])
        retry_todo = [s for s in retry if s in target_set and s not in remaining]
        # 分别记录补抓和续跑进度，便于区分长时间补抓与任务停滞。
        logger.info(
            "紫卡 WM 现价：先补 %d 项，再从第 %d/%d 项续跑（每项约 %.0f 秒）",
            len(retry_todo),
            cursor,
            total,
            self.RIVEN_RT_GAP_S,
        )
        for slug in retry_todo:
            if aborted or (limit is not None and n_done >= limit):
                break
            await _step(slug)
            if n_done % 20 == 0:
                save_failed = (not await _save(cursor)) or save_failed
        idx = cursor
        while not aborted and idx < total and (limit is None or n_done < limit):
            await _step(targets[idx])
            idx += 1
            if n_done % 20 == 0:
                save_failed = (not await _save(idx)) or save_failed
                logger.info("紫卡 WM 现价：进度 %d/%d，已收录 %d 把", idx, total, len(rows))
        round_done = idx >= total
        cursor = 0 if round_done else idx
        if round_done:  # 跑满一轮（本次新发现的无效项不进覆盖率分母）
            valid_n = total - len(invalid & set(targets))
            cov = (valid_n - len(failed)) / valid_n if valid_n else 0.0
            coverage = round(cov, 3)
            if cov >= RANK_MIN_COVERAGE:
                ts = _now_iso()
            else:
                logger.warning(
                    "紫卡 WM 现价本轮成功率 %.0f%% < %.0f%%，不刷新时间戳",
                    cov * 100,
                    RANK_MIN_COVERAGE * 100,
                )
        if failed:
            logger.warning(
                "紫卡 WM 现价：本次抓 %d 项，%d 项待补%s（最近一次失败：%s）",
                n_done,
                len(failed),
                "，连续失败已提前收工" if aborted else "",
                last_err or "未知",
            )
        if not save_failed:
            save_failed = not await _save(cursor)
        if save_failed:
            self._note_manual_crawl("error", "本轮紫卡现价保存失败")
        elif (
            aborted or failed or not round_done or coverage is None or coverage < RANK_MIN_COVERAGE
        ):
            self._note_manual_crawl("degraded", "本轮存在未完成或失败项目，现价尚待补抓")
        else:
            self._note_manual_crawl("ok", "本轮抓取完成")
        return len(rows)

    def riven_realtime_rows(self) -> dict:
        """落盘的紫卡实时排行快照（``{"ts":…, "rows":{slug: {…}}}``）。"""
        return self._load_snapshot(RIVEN_RT_NAME)

    @staticmethod
    def _note_manual_crawl(result: str, detail: str) -> None:
        """只更新正在执行的手动Task；自动循环不共享这一轮结果。"""
        task = asyncio.current_task()
        meta = getattr(task, "_wf_crawl_status", None)
        if isinstance(meta, dict):
            meta.update(result=result, detail=detail)

    def _start_manual_crawl(self, kind: str) -> asyncio.Task:
        meta = {"state": "running", "result": None, "last_attempt": time.time()}

        async def run():
            try:
                # 不改变公共crawl签名，兼容适配器与无参数测试替身。
                count = await (
                    self.crawl_wm_ranks() if kind == "rank" else self.crawl_riven_realtime()
                )
                if meta.get("result") is None:
                    meta.update(result="ok", detail="本轮抓取完成")
                meta["state"] = "failed" if meta["result"] == "error" else "completed"
                return count
            except asyncio.CancelledError:
                meta.update(state="cancelled", result=None, detail="已取消")
                raise
            except Exception as exc:
                meta.update(
                    state="failed",
                    result="error",
                    last_error=type(exc).__name__,
                    last_error_at=time.time(),
                    detail="本轮抓取异常退出",
                )
                raise
            finally:
                meta["last_finished"] = time.time()
                if meta.get("result") == "ok":
                    meta["last_success"] = meta["last_finished"]

        loop = asyncio.get_running_loop()
        coro = run()
        try:
            task = loop.create_task(coro)
        except BaseException:
            coro.close()
            raise
        # create_task尚未让出当前事件循环，协程开工前就绑定本轮结果。
        task._wf_crawl_status = meta

        def finished(done):
            if done.cancelled():
                # 尚未调度就取消时run的finally不会执行；仍补齐本任务结束状态。
                meta.update(state="cancelled", result=None, detail="已取消")
                meta.setdefault("last_finished", time.time())
                return
            exc = done.exception()
            if exc is not None:
                logger.warning("手动%s抓取异常退出：%s", kind, type(exc).__name__)

        task.add_done_callback(finished)
        return task

    def start_riven_rt_crawl(self, *, force: bool = False) -> tuple[str, int, int]:
        """手动重抓紫卡实时排行（不受凌晨闲时闸门；2026-10-24 维护者定：和价格排行一样能手动拉）。

        返回 ``(状态, 已收录把数, 目标总数)``，状态 = ``started`` / ``running`` / ``cooldown``。
        群里人人能发，所以距上次手动启动不足 ``RIVEN_RT_MANUAL_COOLDOWN`` 秒时不再开抓
        （从启动和结束分别计算）；``force`` 不跳过安全冷却。
        """
        self._ensure_open()
        data = self.riven_realtime_rows()
        n, total = len(data.get("rows") or {}), int(data.get("total") or 0)
        if total:  # 旧快照可能还留着退出目标集的行（抓取开始时才裁），展示别溢出
            n = min(n, total)
        task = getattr(self, "_riven_rt_crawl_task", None)
        if (task and not task.done()) or self._crawl_lock("_riven_rt_lock").locked():
            return "running", n, total
        now = time.time()
        meta = getattr(task, "_wf_crawl_status", {})
        finished = meta.get("last_finished", now if task and task.cancelled() else 0.0)
        anchor = max(
            getattr(self, "_riven_rt_manual_at", 0.0),
            finished,
            getattr(self, "_riven_rt_finished_at", 0.0),
        )
        if anchor and now - anchor < RIVEN_RT_MANUAL_COOLDOWN:
            return "cooldown", n, total
        self._riven_rt_crawl_task = self._start_manual_crawl("riven")
        self._riven_rt_manual_at = now
        return "started", n, total

    def start_rank_crawl(self) -> tuple[bool, int, int]:
        """启动后台全量抓取；返回 (是否新启动, 已完成项, 总项数)。"""
        self._ensure_open()
        data = self._load_snapshot(RANKS_NAME)
        task = getattr(self, "_rank_crawl_task", None)
        if (task and not task.done()) or self._crawl_lock("_rank_crawl_lock").locked():
            return False, int(data.get("done") or 0), int(data.get("total") or 0)
        meta = getattr(task, "_wf_crawl_status", {})
        anchor = max(
            meta.get("last_attempt", 0.0),
            meta.get("last_finished", 0.0),
            getattr(self, "_rank_crawl_finished_at", 0.0),
        )
        if task and task.cancelled() and not meta.get("last_finished"):
            anchor = time.time()
        if anchor and time.time() - anchor < TTL_WM_STATS:
            raise WarframeAPIError("价格排行刷新保护中，请在本轮结束 30 分钟后再试")
        self._rank_crawl_task = self._start_manual_crawl("rank")
        return True, int(data.get("done") or 0), int(data.get("total") or 0)

    def rank_rows(self) -> list[dict]:
        """落盘的排行行（含 slug，供 formatter 按分类过滤）。"""
        data = self._load_snapshot(RANKS_NAME)
        return [{"slug": k, **v} for k, v in (data.get("rows") or {}).items()]
