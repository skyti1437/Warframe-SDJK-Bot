"""市场排行闲时重建，与交互查询共用限速器。"""

from __future__ import annotations

import asyncio
from datetime import datetime

from .runtime import RANKS_NAME, core_paths, BEIJING_TZ, logger, parse_iso, TaskState


def _read_ranking(client) -> dict:
    """每次读取重新选择运行期副本，不保留回退路径，也不阻塞事件循环。"""
    result = client._load_json_file(core_paths.read_path(RANKS_NAME))
    return result if isinstance(result, dict) else {}


class RankingTasks(TaskState):
    # 价格榜单全量抓取只在**闲时**跑。2026-09-14 玩家反馈「bot 回话间隔很久」：
    # 全量抓取实测远超 18 分钟（约 3200 项、实测 1 项/4 秒，跑好几个小时），
    # 期间持续占用 WM 全局限速器，用户的 wm/wr 查询得排在爬虫后面等。
    RANK_CRAWL_IDLE_HOURS = (2, 3, 4, 5, 6)
    # 每晚最多抓多少项（约 4 秒/项 → 900 项 ≈ 1 小时，凌晨窗口内可完成）
    RANK_CRAWL_MAX_PER_RUN = 900
    RANK_TTL_HOURS = 44  # 名义「约两天一刷」，见 _rank_autoloop 里的到期点说明

    async def _rank_autoloop(self):
        """每半小时检查一次，榜单超过 44 小时后在北京时间 02:00–06:59 重建。

        44 小时的阈值让重建通常落在隔天的闲时窗口。异常在 10 分钟后重试。
        """
        while True:
            try:
                self._note_background("rank", "running")
                data = await asyncio.to_thread(_read_ranking, self.client)
                stamp = parse_iso(data.get("ts"))
                now = datetime.now(BEIJING_TZ)
                age = (now - stamp).total_seconds() if stamp else float("inf")
                if age > self.RANK_TTL_HOURS * 3600:
                    # 以北京时间判断闲时，避免 UTC 宿主在玩家白天爬取。
                    bj_hour = now.hour
                    if bj_hour not in self.RANK_CRAWL_IDLE_HOURS:
                        logger.info(
                            "价格榜单已过期，但非闲时（北京时间 %02d 点），凌晨 %d-%d 点再爬",
                            bj_hour,
                            self.RANK_CRAWL_IDLE_HOURS[0],
                            self.RANK_CRAWL_IDLE_HOURS[-1],
                        )
                        self._note_background("rank", "skipped", "等待北京时间凌晨闲时")
                        await self._background_sleep("rank", 1800)
                        continue
                    logger.info("价格榜单缺失或超 %d 小时，开始自动重建", self.RANK_TTL_HOURS)
                    n = await self.client.crawl_wm_ranks(limit=self.RANK_CRAWL_MAX_PER_RUN)
                    logger.info("价格榜单本轮抓取结束（累计 %d 项）", n)
                    snap = await asyncio.to_thread(_read_ranking, self.client)
                    write_failed = getattr(self.client, "_rank_save_failed", False)
                    source_empty = getattr(self.client, "_rank_source_empty", False)
                    pending = bool(
                        snap.get("retry")
                        or snap.get("round_failed")
                        or write_failed
                        or source_empty
                    )
                    self._note_background(
                        "rank",
                        "degraded" if pending else "ok",
                        "OSError（排行落盘失败）"
                        if write_failed
                        else "WM 物品表为空，本轮未抓取"
                        if source_empty
                        else ("仍有待补抓条目" if pending else "本轮抓取结束，整榜时效见数据页"),
                    )
                else:
                    self._note_background("rank", "ok", "本地榜单仍有效")
                await self._background_sleep("rank", 1800)
            except asyncio.CancelledError:
                self._note_background("rank", "cancelled")
                raise
            except Exception as e:  # noqa: BLE001
                logger.warning("价格榜单自动刷新失败，10 分钟后重试：%s", type(e).__name__)
                self._note_background("rank", "error", type(e).__name__)
                await self._background_sleep("rank", 600)
