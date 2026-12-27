# -*- coding: utf-8 -*-
"""紫卡与玄骸挂单来源合并及三语文案辅助。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from . import i18n, paths
from .api_client import WarframeAPIError
from .riven_listings import MAX_ROWS, WINDOW_DAYS, Listings

SOURCE_ERRORS = (WarframeAPIError, OSError, asyncio.TimeoutError)


def _lang(zh, tc, en):
    return tc if i18n.uses_tc_pack() else en if i18n.is_en() else zh


def listing_title(*, lich=False):
    if lich:
        return _lang("玄骸挂单", "武器掛單", "Lich Listings")
    return _lang("紫卡挂单", "紫卡掛單", "Riven Listings")


def same_stat_listings():
    return _lang("同词条挂单", "同詞條掛單", "Same-Stat Listings")


def no_buyouts():
    return _lang(
        "◆ 本次查询没有可直接买断的挂单，请稍后再试。",
        "◆ 本次查詢沒有可直接買斷的掛單，請稍後再試。",
        "◆ No buyout listings in this result. Check back later.",
    )


def title(weapon, page, pages, total):
    label = listing_title()
    return _lang(
        f"{weapon} {label}（第{page}/{pages}页，共{total}条）",
        f"{weapon} {label}（第{page}/{pages}頁，共{total}筆）",
        f"{weapon} {label} (Page {page}/{pages}, {total} total)",
    )


def order_note(exact: str, *, approximate: bool, same_status: bool = False):
    if approximate:
        return _lang(
            "（游戏在线优先，同档按词条命中率）",
            "（遊戲中優先，同狀態按詞條符合度）",
            " (in-game first, then stat matches)",
        )
    if same_status:
        return _lang(
            f"（一口价{exact} → 价格升序）",
            f"（直購{exact} → 價格遞增）",
            f" (buyouts{exact} → price ascending)",
        )
    return _lang(
        f"（游戏在线优先{exact} → 价格升序）",
        f"（遊戲中優先{exact} → 價格遞增）",
        f" (in-game first{exact} → price ascending)",
    )


def source_column():
    return _lang("来源", "來源", "Source")


def unavailable():
    return _lang(
        "两个来源都未能取得紫卡报价",
        "兩個來源都未能取得紫卡報價",
        "Neither source returned a usable response",
    )


def retry_hint():
    return _lang(
        "请稍后重试，或在面板检查市场连通性",
        "請稍後再試，或在面板檢查市場連線",
        "Try again later or check market connectivity in the panel",
    )


def manual_hint():
    return _lang(
        "RM 未提供有效昵称的挂单，请到对应平台的武器页联系卖家",
        "RM 未提供有效暱稱的掛單，請到對應平台的武器頁聯絡賣家",
        "For RM listings without a valid alias, contact the seller on your platform’s weapon page",
    )


@dataclass(frozen=True)
class Quotes:
    wm: list | None
    rm: Listings | None

    @property
    def dual(self):
        return self.rm is not None

    @property
    def failed(self):
        return self.wm is None and not (self.rm and self.rm.valid)

    def complete(self, accepted):
        """任一来源失败或含异常行时，不得把空池定性为无一口价。"""
        if self.wm is None or getattr(self.wm, "partial", False):
            return False
        if self.rm and self.rm.state not in ("ok", "unsupported"):
            return False
        return accepted == len(self.wm) + (len(self.rm.rows) if self.rm else 0)

    def source_note(self, pool):
        if not self.rm:
            return ""
        if self.rm.state == "cooldown":
            return _lang("RM 请求冷却中", "RM 請求冷卻中", "RM request cooldown")
        if self.rm.state == "unsupported":
            return _lang(
                "RM 未收录该武器或平台",
                "RM 未收錄該武器或平台",
                "No RM mapping for this weapon or platform",
            )
        if not self.rm.valid:
            return _lang("RM 暂不可用", "RM 暫不可用", "RM unavailable")
        rm_count = sum(a.get("_source") == "rm" for a in pool)
        wm_count = len(pool) - rm_count
        parts = [
            _lang("WM 暂不可用", "WM 暫不可用", "WM unavailable")
            if self.wm is None
            else f"WM {wm_count}",
            f"RM {rm_count}",
        ]
        parts.append(
            _lang(
                f"RM 近 {WINDOW_DAYS} 天首页 · 最多 {MAX_ROWS} 条",
                f"RM 近 {WINDOW_DAYS} 天首頁 · 最多 {MAX_ROWS} 筆",
                f"RM first page · {WINDOW_DAYS} days · up to {MAX_ROWS} listings",
            )
        )
        if self.rm.state == "partial":
            parts.append(_lang("已忽略异常行", "已忽略異常列", "invalid rows skipped"))
        return " · ".join(parts)

    def footer(self):
        names = []
        if self.wm is not None:
            names.append("Warframe.Market")
        if self.rm and self.rm.valid:
            names.append("Riven.Market")
        return " + ".join(names)


async def fetch(client, slug, platform, *, dual, wm_available, **filters):
    async def wm():
        if not wm_available:
            return None
        try:
            return await client.wm_riven_auctions(slug, platform, **filters)
        except SOURCE_ERRORS:
            if not dual:
                raise
            return None

    async def rm():
        try:
            return await client.riven_market_listings(slug, platform)
        except SOURCE_ERRORS:
            return Listings(state="unavailable")

    if not dual:
        return Quotes(await wm(), None)
    primary, secondary = await asyncio.gather(wm(), rm())
    return Quotes(primary, secondary)


def local_weapon(client, query):
    """WM 武器词典暂不可用时，回退到随包倾向表解析武器与家族。"""
    data = paths.load_json(paths.PKG_DATA / "dispositions_rivenmirror.json") or {}
    entries, _ = client._riven_rows((), data.get("entries") or {})
    asked = client._resolve_riven_from_table(query, entries)
    if not asked:
        return None, entries
    weapons = paths.load_json(paths.PKG_DATA / "weapons_stats.json") or {}
    by_name = {row.get("name"): row.get("uniqueName") for row in weapons.values()}
    for entry in entries:
        entry["game_ref"] = by_name.get(entry["en"]) or ""
    return asked, entries
