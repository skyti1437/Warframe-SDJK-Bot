"""DE 每周紫卡交易统计、跨平台映射和只读快照。"""

from __future__ import annotations

import asyncio
import json
import re
import time

from .endpoints import (
    DE_RIVEN_WEEKLY,
    RIVEN_WEEKLY_NAME,
    TTL_RIVEN_WEEKLY,
    _WEEKLY_FAILURE_SECONDS,
    _WEEKLY_REFRESH_SECONDS,
    _de_riven_platform,
)
from .errors import WarframeAPIError
from .market_names import _valid_optional_stat


def parse_de_riven_weekly(text: str) -> list[dict]:
    """DE 官方紫卡周报是 JS 对象字面量（裸键 + 单引号字符串），转标准 JSON 解析。

    DE 不给键名加引号、字符串用单引号；本站数据值均为武器名/数字，
    不含撇号，因此两条正则即可安全转换。
    """
    fixed = re.sub(r"([{,]\s*)([A-Za-z_]\w*)\s*:", r'\1"\2":', text)
    fixed = re.sub(r"'([^']*)'", r'"\1"', fixed)
    return json.loads(fixed)


class RivenReports:
    async def de_weekly_rivens(self, platform: str = "pc", force: bool = False) -> dict:
        """DE 官方每周紫卡交易数据（周销量/热度榜的权威来源）。

        官方文件为 JS 字面量，解析后落盘缓存 6 小时；``force=True``
        跳过缓存强制拉取（「紫卡排行 刷新」）。主机平台文件缺失回落 PC，
        返回副本带 fallback_from；不会把兜底结果记成主机平台缓存。
        """
        plat = _de_riven_platform(platform)
        self._ensure_open()
        name = RIVEN_WEEKLY_NAME if plat == "PC" else f"_cache/riven_weekly_{plat.lower()}.json"

        def valid_entries(rows):
            return (
                isinstance(rows, list)
                and bool(rows)
                and all(
                    isinstance(row, dict)
                    and (row.get("compatibility") or row.get("itemType"))
                    and (row.get("compatibility") is None or isinstance(row["compatibility"], str))
                    and ("itemType" not in row or isinstance(row["itemType"], str))
                    and _valid_optional_stat(row.get("median"))
                    and _valid_optional_stat(row.get("pop"))
                    for row in rows
                )
            )

        def cache_ok(snap):
            if not isinstance(snap, dict) or snap.get("platform") != plat:
                return False
            fetched, entries = snap.get("fetched"), snap.get("entries")
            now = time.time()
            return (
                isinstance(fetched, (int, float))
                and not isinstance(fetched, bool)
                and now - TTL_RIVEN_WEEKLY < fetched <= now
                and valid_entries(entries)
            )

        async with self._weekly_locks[plat]:
            task = self._weekly_tasks.get(plat)
            if task is None:
                if (
                    force
                    and (entry := self._weekly_cooldowns.get(plat))
                    and time.monotonic() < entry[0]
                ):
                    if entry[1] is None:
                        raise WarframeAPIError("DE 周报刷新暂时失败，请稍后再试")
                    return {**entry[1], "refresh_cached": True}
                if not force:
                    snap = await self._read_snapshot(name)
                    if cache_ok(snap):
                        return snap
                    if plat != "PC":
                        # 兼容旧版本写在共用文件中的主机快照；只复制匹配的平台，不动PC文件。
                        legacy = await self._read_snapshot(RIVEN_WEEKLY_NAME)
                        if cache_ok(legacy):
                            self._ensure_open()
                            await self._write_snapshot(name, legacy)
                            return legacy
                self._ensure_open()
                task = asyncio.create_task(self._refresh_weekly(plat, name, valid_entries))
                self._weekly_tasks[plat] = task
                task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
            if force:
                self._weekly_forced.add(plat)
        return await asyncio.shield(task)

    async def _refresh_weekly(self, plat, name, valid_entries):
        result = None
        try:
            result = await self._download_weekly(plat, name, valid_entries)
            return result
        finally:
            if plat in self._weekly_forced:
                self._weekly_forced.remove(plat)
                delay = (
                    _WEEKLY_REFRESH_SECONDS
                    if result and not result.get("fallback_from")
                    else _WEEKLY_FAILURE_SECONDS
                )
                self._weekly_cooldowns[plat] = (time.monotonic() + delay, result)
            self._weekly_tasks.pop(plat, None)

    async def _download_weekly(self, plat, name, valid_entries):
        try:
            self._ensure_open()
            raw = await self._source_text(DE_RIVEN_WEEKLY.format(plat=plat))
            entries = await asyncio.to_thread(parse_de_riven_weekly, raw)
            if not valid_entries(entries):
                raise ValueError("周报缺少有效的紫卡交易记录")
        except Exception as exc:
            if plat != "PC":
                fallback = await self.de_weekly_rivens("pc", force=plat in self._weekly_forced)
                return {**fallback, "fallback_from": plat}
            raise WarframeAPIError(f"DE 紫卡周报拉取失败：{exc}") from exc
        snap = {"fetched": time.time(), "platform": plat, "entries": entries}
        self._ensure_open()
        await self._write_snapshot(name, snap)
        return snap
