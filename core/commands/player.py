# -*- coding: utf-8 -*-
"""玩家工具与遗物远征规划指令域（掉落/MOD检索、远征、清单、今日、缺件、精通）。

以文字、卡片语义和后续动作描述结果，由宿主选择显示方式。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

from .. import formatters as fmt
from .. import i18n
from ..api_client import WarframeAPIError
from ..expedition.catalog import Catalog, Invalid
from ..expedition.chat import Request as ExpRequest
from ..expedition.chat import parse_chat, percent
from ..expedition.language import Language, english_part
from ..expedition.planner import plan as exp_plan
from ..player_tools import PlayerTools
from ..card_document import CardPage, CardSemantics
from . import directory
from .base import Reply, err_card

_EXP_CATALOG_PATH = Path(__file__).resolve().parent.parent / "expedition" / "catalog.json"
_EXP_CATALOG: Catalog | None = None


def _expedition_catalog() -> Catalog:
    global _EXP_CATALOG
    if _EXP_CATALOG is None:
        _EXP_CATALOG = Catalog()
    return _EXP_CATALOG


def _expedition_reply(
    catalog: Catalog, opts, result: dict, extra: dict, lang: Language, platform: str
) -> Reply:
    """按查询结果组织远征摘要、表格与注脚。"""
    it = catalog.items[opts.target]
    target_title = lang.target(it)
    if lang.code == "tc":
        target_title = fmt.official_item_display(it["en"], official_en=it["en"])
    card_title = lang(
        f"远征规划 · {target_title}",
        f"Expedition Plan · {target_title}",
        f"遠征規劃 · {target_title}",
    )
    card = CardPage("wfplan", "expedition", "EXPEDITION PLAN")
    lines: list[str] = []
    status = result["status"]
    if status == "complete":
        card.summary(
            lines,
            lang(
                "所选部件种类已集齐，请另核对合成数量。",
                "All selected part types collected. Check crafting quantities.",
                "所選部件種類已集齊，請另核對合成數量。",
            ),
        )
        return Reply(
            card_title,
            lines,
            footer=fmt.fmt_platform_footer(platform, "DE / WFCD"),
            semantic=CardSemantics((card,)),
        )

    stock = opts.stock is not None
    squad, rounds, traces = opts.squad, opts.rounds, opts.traces
    mode_note = (
        lang("仅库存", "Stock only", "僅庫存")
        if stock
        else lang("假设可刷遗物充足", "Assume farmable relics available", "假設可刷遺物充足")
    )
    card.summary(
        lines,
        lang(
            f"{squad}人同开 · {rounds}轮 · {traces}光体 · {mode_note}",
            f"Squad {squad} · {rounds} rounds · {traces} traces · {mode_note}",
            f"{squad}人同開 · {rounds}輪 · {traces}光體 · {mode_note}",
        ),
    )

    if status == "ready" and result["route"]:
        step0 = result["route"][0]
        finish = percent(result["finish"])
        added = f"{result['expected']:.2f}"
        card.section(
            lines,
            lang(
                f"未命中续刷路线（动态重算预计 +{added} 种 · 集齐 {finish}）",
                f"If-Missed Route (Dynamic Replan: Exp. +{added} · Finish {finish})",
                f"未命中續刷路線（動態重算預計 +{added} 種 · 集齊 {finish}）",
            ),
        )
        table = card.table(
            lines,
            ("value", "name", "value", "value", "value"),
            (
                lang("轮次", "Round", "輪次"),
                lang("遗物", "Relic", "遺物"),
                lang("精炼", "Grade", "精煉"),
                lang("光体", "Traces", "光體"),
                lang("本轮命中", "Hit Rate", "本輪命中"),
            ),
        )
        for idx, step in enumerate(result["route"][:8], 1):
            table.append(
                lines,
                (
                    f"#{idx}",
                    lang.relic(step["relic"]),
                    lang.grade(step["grade"]),
                    str(step["cost"]),
                    percent(step["hit"]),
                ),
            )
        card.section(lines, lang("首轮指引", "Next Round Guide", "首輪指引"))
        lines.append(
            "· " + lang("优先选择", "Priority", "優先選擇") + "　" + lang.priority(it, step0, " > ")
        )
        if places := catalog.sources.get(step0["relic"]):
            location, prob = places[0]
            source = lang.location(catalog, location)
            if lang.code == "tc":
                from .. import drops

                fields = source.split(" · ")
                if len(fields) >= 3 and not fields[2].startswith("Rot."):
                    place = drops.parse_relic_place(
                        location, region=fields[0], node=fields[1], mission=fields[2]
                    )
                    source = drops.place_tc(place)
            lines.append(
                "· " + lang("主要来源", "Top Source", "主要來源") + f"　{source}（{prob:g}%）"
            )
        if world_line := extra.get("world"):
            lines.append("· " + lang("当前裂隙", "Live Fissure", "目前裂縫") + "　" + world_line)
        if market_line := extra.get("market"):
            lines.append("· " + lang("参考卖价", "Market Ask", "參考賣價") + "　" + market_line)

    if result["unavailable"]:
        card.section(
            lines,
            lang(
                "缺少常规来源的部件（可补填库存）",
                "Parts Without Regular Relics (Add Stock)",
                "缺少常規來源的部件（可補填庫存）",
            ),
        )
        for part in result["unavailable"]:
            candidates = [
                label for label, slots in it["relics"].items() if any(i == part for i, _ in slots)
            ]
            candidates.sort(key=lambda label: label not in catalog.sources)
            lines.append(f"· {lang.part(it, part)}　{' / '.join(map(lang.relic, candidates[:3]))}")

    lines.append(
        "※ "
        + lang(
            "按完整遗物起算，每轮最多选 1 件；表中为连续未命中路径，任一轮出货后请加「已有=部件」重新规划以达到预计集齐率。",
            "From Intact relics, 1 reward/round. Table shows the miss path; after any drop, re-run with owned=<part> to achieve the quoted finish rate.",
            "依完整遺物起算，每輪最多選 1 件；表中為連續未命中路徑，任一輪出貨後請加「已有=部件」重新規劃以達到預計集齊率。",
        )
    )
    return Reply(
        card_title,
        lines,
        footer=fmt.fmt_platform_footer(platform, "DE / WFCD"),
        semantic=CardSemantics((card,)),
    )


class PlayerCommands:
    """Mixin：掉落/MOD检索、远征、清单、今日、缺件、精通（挂载于 main.WarframeSDJK）。"""

    def _player_tools(self) -> PlayerTools:
        tools = getattr(self, "_player_tools_inst", None)
        if tools is None:
            tools = PlayerTools(self)
            self._player_tools_inst = tools
        return tools

    async def _h_drops(self, parsed, event, platform) -> Reply:
        return await self._player_tools().drops(parsed, event, platform)

    async def _h_checklist(self, parsed, event, platform) -> Reply:
        return await self._player_tools().tasks(parsed, event, platform)

    async def _h_today(self, parsed, event, platform) -> Reply:
        return await self._player_tools().summary(parsed, event, platform)

    async def _h_foundry(self, parsed, event, platform) -> Reply:
        return await self._player_tools().collect(parsed, event, platform)

    async def _h_mastery(self, parsed, event, platform) -> Reply:
        return await self._player_tools().collect(parsed, event, platform)

    async def _wfplan_live_extra(
        self,
        catalog: Catalog,
        opts,
        step: dict,
        flags: set[str],
        lang: Language,
        platform: str,
        event=None,
    ) -> dict[str, str]:
        extra: dict[str, str] = {}
        client = getattr(self, "client", None)
        if client is None:
            return extra
        blocked = set(directory.disabled_for(self, event)) if event is not None else set()
        config = getattr(self, "cfg", {})
        if config.get("enable_fissures", True) is not True:
            blocked.add("fissures")
            if "裂隙" in flags:
                extra["world"] = lang(
                    "按需查裂隙未开启", "Fissure lookup is disabled", "未啟用裂縫查詢"
                )
        if config.get("enable_prices", True) is not True:
            blocked.add("wm")
            if "查价" in flags:
                extra["market"] = lang("按需查价未开启", "Price lookup is disabled", "未啟用查價")

        it = catalog.items[opts.target]
        if "裂隙" in flags and "fissures" not in blocked:
            tier_zh = step["relic"][:2]
            tier_map = {
                "古纪": "Lith",
                "前纪": "Meso",
                "中纪": "Neo",
                "后纪": "Axi",
                "安魂": "Requiem",
                "全能": "Omnia",
            }
            want_tier = tier_map.get(tier_zh, "")
            tier_label = (
                lang.tier(tier_zh)
                if tier_zh in ("古纪", "前纪", "中纪", "后纪", "全能")
                else (want_tier if lang.code == "en" else tier_zh)
            )

            def _fissure_active(row: dict) -> bool:
                if row.get("expired"):
                    return False
                exp_raw = row.get("expiry")
                if not isinstance(exp_raw, str) or not exp_raw.strip():
                    return False
                try:
                    exp_dt = datetime.fromisoformat(exp_raw.strip().replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    if exp_dt <= now_utc:
                        return False
                except ValueError:
                    return False
                act_raw = row.get("activation")
                if isinstance(act_raw, str) and act_raw.strip():
                    try:
                        act_dt = datetime.fromisoformat(act_raw.strip().replace("Z", "+00:00"))
                        if act_dt.tzinfo is None:
                            act_dt = act_dt.replace(tzinfo=timezone.utc)
                        if act_dt > now_utc:
                            return False
                    except ValueError:
                        return False
                return True

            try:
                fissures = await client.worldstate(platform, "fissures")
                now_utc = datetime.now(timezone.utc)
                hits = [
                    f
                    for f in (fissures or [])
                    if isinstance(f, dict)
                    and _fissure_active(f)
                    and (f.get("tier") or "") == want_tier
                ]
                if hits:
                    f0 = hits[0]
                    node = f0.get("node") or "?"
                    mtype = f0.get("missionType") or ""
                    sp = lang("钢铁 ", "SP ", "鋼韌 ") if f0.get("isHard") else ""
                    extra["world"] = f"{sp}{tier_label} {mtype} · {node}".strip()
                else:
                    extra["world"] = lang(
                        f"当前暂无 {tier_label} 裂隙",
                        f"No active {tier_label} fissures",
                        f"目前暫無 {tier_label} 裂縫",
                    )
            except (WarframeAPIError, OSError, asyncio.TimeoutError):
                extra["world"] = lang(
                    "实时裂隙暂不可用", "Fissures unavailable", "即時裂縫暫不可用"
                )
        if "查价" in flags and "wm" not in blocked:
            part_idx = step["order"][0]
            slug = (
                (it.get("slugs") or [None])[part_idx]
                if part_idx < len(it.get("slugs") or ())
                else ""
            )
            part_en = (
                f"{it['en']} {english_part(slug)}"
                if slug and "_prime_" in slug
                else lang.part(it, part_idx)
            )
            try:
                url_name = slug
                if not url_name:
                    item = await client.resolve_wm_item(part_en)
                    url_name = (
                        item["url_name"] if isinstance(item, dict) and item.get("url_name") else ""
                    )
                if url_name:
                    orders, _ = await client.wm_orders(url_name, platform)
                    sells = [
                        o
                        for o in (orders or [])
                        if isinstance(o, dict)
                        and o.get("order_type") == "sell"
                        and o.get("visible", True)
                        and (o.get("user") or {}).get("status") in ("ingame", "online")
                        and isinstance(o.get("platinum"), int)
                    ]
                    if sells:
                        sells.sort(
                            key=lambda o: (
                                0 if (o.get("user") or {}).get("status") == "ingame" else 1,
                                o["platinum"],
                            )
                        )
                        low = sells[0]
                        st = (
                            lang("游戏在线", "in-game", "遊戲中")
                            if (low.get("user") or {}).get("status") == "ingame"
                            else lang("网页在线", "online", "線上")
                        )
                        extra["market"] = lang(
                            f"{lang.part(it, part_idx)} 最低 {low['platinum']}p（{st}，共 {len(sells)} 单）",
                            f"{part_en} lowest {low['platinum']}p ({st}, {len(sells)} asks)",
                            f"{lang.part(it, part_idx)} 最低 {low['platinum']}p（{st}，共 {len(sells)} 單）",
                        )
                    else:
                        extra["market"] = lang("暂无在线卖单", "No online asks", "暫無線上賣單")
                else:
                    extra["market"] = lang(
                        "未匹配到市场条目", "Item not found on market", "未匹配到市場條目"
                    )
            except (WarframeAPIError, OSError, asyncio.TimeoutError):
                extra["market"] = lang(
                    "市场查价暂不可用", "Price lookup unavailable", "市場查價暫不可用"
                )
        return extra

    async def _h_wfplan(self, parsed, event, platform) -> Reply:
        lang_code = i18n.current_lang()
        lang = Language(lang_code)
        try:
            catalog = await asyncio.to_thread(_expedition_catalog)
        except (OSError, ValueError, KeyError):
            return err_card(
                lang("远征遗物目录不可用", "Expedition catalog unavailable", "遠征遺物目錄不可用"),
                lang(
                    "请检查插件数据文件完整性。",
                    "Check bundled data files.",
                    "請檢查插件資料檔完整性。",
                ),
                title=lang("远征规划", "Expedition Plan", "遠征規劃"),
            )
        incoming = ExpRequest(
            lang, tuple(parsed.content or ()), "auto", len(parsed.content_str or "") > 240
        )
        try:
            opts, flags = parse_chat(catalog, incoming)
        except Invalid as exc:
            return err_card(
                exc.explain(lang, ""),
                lang(
                    "例：远征 伏特P 4人 4轮 300光体｜末尾可加 已有=蓝图 / 集齐 / 裂隙 / 查价",
                    "e.g. wfplan Volt Prime 4p 4r 300t (optional: owned=blueprint / finish / fissures / price)",
                    "例：遠征 Volt Prime 4人 4輪 300光體｜末尾可加 已有=藍圖 / 集齊 / 裂隙 / 查價",
                ),
                title=lang("远征规划", "Expedition Plan", "遠征規劃"),
            )
        if opts is None:
            card = CardPage("wfplan", "help", "EXPEDITION PLAN")
            lines = [
                "◆ " + lang("用法", "Usage", "用法"),
                "· "
                + lang(
                    "远征 <Prime 名称> [N人] [N轮] [N光体] [已有=部件] [只看=部件] [库存=遗物*数] [集齐] [裂隙] [查价]",
                    "wfplan <Prime item> [Np] [Nr] [Nt] [owned=part] [focus=part] [stock=Relic*N] [finish] [fissures] [price]",
                    "遠征 <Prime 名稱> [N人] [N輪] [N光體] [已有=部件] [只看=部件] [庫存=遺物*數] [集齊] [裂隙] [查價]",
                ),
                "◆ " + lang("示例", "Examples", "範例"),
                "· "
                + lang(
                    "远征 伏特P 4人 4轮 300光体",
                    "wfplan Volt Prime 4p 4r 300t",
                    "遠征 Volt Prime 4人 4輪 300光體",
                ),
                "· "
                + lang(
                    "远征 伏特P 已有=蓝图,系统 集齐",
                    "wfplan Volt Prime owned=blueprint,systems finish",
                    "遠征 Volt Prime 已有=藍圖,系統 集齊",
                ),
                "· "
                + lang(
                    "远征 伏特P 裂隙 查价",
                    "wfplan Volt Prime fissures price",
                    "遠征 Volt Prime 裂隙 查價",
                ),
            ]
            return Reply(
                lang("远征规划 · 用法", "Expedition Plan · Help", "遠征規劃 · 用法"),
                lines,
                footer=fmt.fmt_platform_footer(platform, "DE / WFCD"),
                semantic=CardSemantics((card,)),
            )
        result = await asyncio.to_thread(exp_plan, catalog, opts)
        extra: dict[str, str] = {}
        if result.get("route") and flags:
            extra = await self._wfplan_live_extra(
                catalog, opts, result["route"][0], flags, lang, platform, event=event
            )
        return _expedition_reply(catalog, opts, result, extra, lang, platform)
