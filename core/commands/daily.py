# -*- coding: utf-8 -*-
"""日常世界状态类指令（D1 自 main.py 迁入，方法体逐字未改）。

覆盖路由键 20 项：cetus / timers / fissures / sortie / archon / voidtrader /
dailydeals / alerts / invasions / nightwave / news / synthtargets /
construction / voidstorms / events / conclave / primevault / clanrewards /
flashsales。子包纪律：不 import astrbot（事件对象鸭子类型）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .. import arbi as _arbi
from .. import baro, fissure_snapshot
from ..inline_session import supports_view
from .. import formatters as fmt
from .. import paths as core_paths
from .. import i18n, wiki_intro
from ..parser import fissure_tier_hint, locale_filter, parse_fissure_filter
from ..card_document import CardPage, CardSemantics
from ..ui_messages import ui
from .base import Reply


_BARO_PREDICT_TC = frozenset({"預測", "预測", "預测"})


@dataclass
class ClockReply(Reply):
    """Original transition times keyed by the matching reply line."""

    ticks: dict[int, dict] = field(default_factory=dict)
    platform: str = ""
    source_unavailable: bool = False


class DailyCommands:
    """Mixin：日常世界状态 handler（挂载于 main.WarframeSDJK）。"""

    @staticmethod
    def _worldstate_source(data) -> str:
        if isinstance(data, dict):
            return data.get("_source", "")
        return getattr(data, "source", "")

    async def _h_cetus(self, parsed, event, platform) -> Reply:
        names = ("cetus", "vallis", "cambion", "earth", "duviri", "zariman")
        res = await self._gather([self.client.cycle(platform, n) for n in names])
        cycles = [
            dict(r, _name=n)
            if isinstance(r, dict)
            else {"_name": n, "_unavailable": isinstance(r, Exception)}
            for n, r in zip(names, res, strict=True)
        ]
        ticks = {}
        title, lines = fmt.fmt_cetus(*cycles, ticks=ticks)
        sources = dict.fromkeys(filter(None, map(self._worldstate_source, cycles)))
        return ClockReply(
            title,
            lines,
            ticks=ticks,
            platform=platform,
            source_unavailable=not any(t.get("at") for t in ticks.values()),
            footer=fmt.fmt_platform_footer(platform, ui("common.section_separator").join(sources)),
        )

    @staticmethod
    def _rotation_expiry(data: dict, hours: int = 96) -> str:
        """轮换表（信条 / 终幕等）的下一次重置时间（ISO）。"""
        return fmt.rotation_window(data, hours)[1] or ""

    @staticmethod
    def _weekly_reset() -> str:
        """每周重置锚点（周一 00:00 UTC）—— 灵化回廊 / 言录使等周常的到期点。"""
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        base = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        if base <= now:
            base += timedelta(days=7)
        return base.isoformat()

    async def _h_timers(self, parsed, event, platform) -> Reply:
        # worldState 是整包缓存的，这里多取几个键几乎不加延迟
        # 将每行的显示名与请求绑定。仲裁按本地整点推算，钢铁侵蚀来自排期表。
        requests = (
            ("夜灵平野", self.client.cycle(platform, "cetus")),
            ("奥布山谷", self.client.cycle(platform, "vallis")),
            ("魔胎之境", self.client.cycle(platform, "cambion")),
            ("双衍王境", self.client.cycle(platform, "duviri")),
            ("扎里曼派系", self.client.cycle(platform, "zariman")),
            ("仲裁", self._arb_timer()),
            ("每日突击", self.client.sortie(platform)),
            ("虚空奸商", self.client.void_trader(platform)),
            ("执刑官猎杀", self.client.archon_hunt(platform)),
            ("钢铁侵蚀", self.client.steel_path_incursions(platform)),
            ("午夜电波", self.client.nightwave(platform)),
            ("1999日历", self.client.calendar(platform, resolve_rewards=False)),
            ("深层科研", self.client.deep_archimedea(platform)),
            ("时光科研", self.client.temporal_archimedea(platform)),
            ("沉沦之地", self.client.descendia(platform)),
        )
        res = await self._gather([call for _, call in requests])
        # 失败与空值都保留行位，只有异常计入来源故障。
        timers = []
        failures = set()
        for (name, _), value in zip(requests, res, strict=True):
            timers.append((name, value if isinstance(value, dict) else None))
            if isinstance(value, Exception):
                failures.add(name)
        no_worldstate = not any(
            row and (row.get("expiry") or row.get("activation"))
            for name, row in timers
            if name not in {"仲裁", "钢铁侵蚀"}
        )
        # 本地可推算的确定性轮换（不占网络请求）
        # ★ 数据源三层（2026-09-28 裁定）：① 运行期副本 plugin_data/<插件>/rotations.json
        #   （自动刷新回写的新数据）→ ② 包内种子 core/data/rotations.json（read_path 内置回退）
        #   → ③ 异常时退回空 dict（下面的 except）。旧实现直接读包内常量 ⇒
        #   运行期刷新**到不了卡面**、换批只能靠发版。
        rot = {}
        try:
            rot = json.loads(core_paths.read_path("rotations.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            rot = {}
        for key, name in (
            ("incarnon", "钢铁回廊灵化"),
            ("tenet", "信条元素加成"),
            ("coda", "终幕换批"),
        ):
            exp = (
                self._rotation_expiry(rot.get(key), 168 if key == "incarnon" else 96)
                if isinstance(rot, dict)
                else ""
            )
            timers.append((name, {"expiry": exp} if exp else None))
        timers.append(("周常重置", {"expiry": self._weekly_reset()}))
        ticks = {}
        title, lines = fmt.fmt_timers(timers, ticks=ticks, failures=failures)
        sources = list(dict.fromkeys(source for r in res if (source := self._worldstate_source(r))))
        return ClockReply(
            title,
            lines,
            ticks=ticks,
            platform=platform,
            source_unavailable=no_worldstate,
            display_rows=getattr(lines, "display_rows", None),
            footer=fmt.fmt_platform_footer(platform, ui("common.section_separator").join(sources)),
        )

    @staticmethod
    async def _arb_timer() -> dict:
        """仲裁换场时刻：每小时整点（core/arbi.next_switch，不联网）。"""
        from datetime import datetime, timezone

        return {"expiry": datetime.fromtimestamp(_arbi.next_switch(), tz=timezone.utc).isoformat()}

    async def _h_fissures(self, parsed, event, platform) -> Reply:
        content = parsed.content_str
        _shown = " ".join(x for x in (parsed.preset, content) if x)
        if parsed.preset:
            content = (
                (getattr(parsed, "preset_id", None) or parsed.preset) + " " + content
            ).strip()
        flt = parse_fissure_filter(content) if content else None
        # ★ 2026-10-03：查询侧与「蹲」共用同一解析器（有意支持 T1–T6），
        #   档位写法越界同样当场提示（不静默）。
        _t_hint = fissure_tier_hint(content) if content else ""
        page_hint = (parsed.page or 1) > 1
        data = await self.client.fissures(platform)
        snapshot = None
        if supports_view(event) and not (parsed.force_text or parsed.force_image):
            snapshot = fissure_snapshot.FissureSnapshot.capture(data, platform, content)
        semantic = CardPage("fissures", "fissure", "VOID FISSURES")
        title, lines = fmt.fmt_fissures(
            data,
            flt=flt.match if flt else None,
            page=parsed.page,
            page_size=self.page_size,
            all_rows=True,
            reserved_lines=bool(_t_hint) + page_hint,
            semantic=semantic,
        )
        display = getattr(lines, "display_rows", None)
        base_count = len(lines)
        if _t_hint:
            lines.append(ui("fissure.tier_range_hint"))
        if flt and semantic.total == 0:
            lines.append(ui("fissure.filter_help"))
        if page_hint:
            # ★ 2026-10-11：裂隙是整表一张卡（all_rows），-N 翻页无效 —— 明说，不静默
            lines.append(ui("fissure.single_card_note"))
        extra = (
            ui(
                "fissure.filter_footer",
                filter=flt.describe() if not i18n.is_en() else _shown,
            )
            if flt
            else ""
        )
        if display is not None:
            display.notes.extend(lines[base_count:])
        card = dict(
            display_rows=display,
            title=title,
            lines=lines,
            footer=fmt.fmt_platform_footer(
                platform, "｜".join(filter(None, (extra, self._worldstate_source(data))))
            ),
            semantic=CardSemantics((semantic,)),
        )
        if snapshot is not None:
            return fissure_snapshot.FissureReply(**card, fissure_view=snapshot)
        return Reply(**card)

    async def _h_sortie(self, parsed, event, platform) -> Reply:
        data = await self.client.sortie(platform)
        title, lines = fmt.fmt_sortie(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_archon(self, parsed, event, platform) -> Reply:
        data = await self.client.archon_hunt(platform)
        title, lines = fmt.fmt_archon(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_voidtrader(self, parsed, event, platform) -> Reply:
        """虚空商人（Baro Ki'Teer）：当前库存 / 下期预测。

        「奸商 预测」给出**基于 wiki 历史到访记录的候选排序**（统计推测，
        非官方 —— DE 不公布下期库存），口径写在卡面上。
        """
        toks = [str(t).lower() for t in (parsed.content or [])]
        if any(
            t in {"预测", "predict"}
            or t in _BARO_PREDICT_TC
            or locale_filter("voidtrader", "operation", t) == "predict"
            for t in toks
        ):
            # ★ 2026-10-11：下次到访优先用 worldstate 的 Activation（DE 官方排期）；
            #   静默次数按快照后已发生的到访数同步（baro.missed_visits）。
            try:
                trader = await self.client.void_trader(platform)
            except Exception:  # noqa: BLE001 - 取不到实时排期就退回周期推算
                trader = {}
            missed = baro.missed_visits()
            rows = baro.predict(8, extra_silent=missed)
            title, lines = fmt.fmt_baro_predict(
                rows,
                baro.next_visit_est(activation=(trader or {}).get("activation") or "") or "",
                len(baro.visits()),
                baro.last_visit() or "",
                names_zh=baro.names_zh(),
                snapshot=baro.snapshot_date(),
                missed=missed,
            )
            return Reply(
                title,
                lines,
                footer=fmt.fmt_platform_footer(platform, ui("baro.history_source")),
            )
        data = await self.client.void_trader(platform)
        semantic = CardPage("voidtrader", "baro", "VOID TRADER")
        title, lines = fmt.fmt_void_trader(data, semantic=semantic)
        if baro.visits():
            lines.append(ui("baro.forecast_hint.tc_command", value_1=f"{len(baro.visits())}"))
            if display := getattr(lines, "display_rows", None):
                display.notes.append(lines[-1])
        return Reply(
            title,
            lines,
            semantic=CardSemantics((semantic,)),
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data)),
        )

    async def _h_dailydeals(self, parsed, event, platform) -> Reply:
        data = await self.client.daily_deals(platform)
        title, lines = fmt.fmt_daily_deals(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_alerts(self, parsed, event, platform) -> Reply:
        data = await self.client.alerts(platform)
        title, lines = fmt.fmt_alerts(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_invasions(self, parsed, event, platform) -> Reply:
        inv = await self.client.invasions(platform)
        semantic = CardPage("invasions", "invasion", "INVASIONS")
        title, lines = fmt.fmt_invasions(inv, page=parsed.page, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(inv)),
            semantic=CardSemantics((semantic,)),
            page_position=semantic.page_position,
        )

    async def _h_nightwave(self, parsed, event, platform) -> Reply:
        data = await self.client.nightwave(platform)
        title, lines = fmt.fmt_nightwave(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_news(self, parsed, event, platform) -> Reply:
        data = await self.client.news(platform)
        semantic = CardPage("news", "news", "") if i18n.uses_tc_pack() else None
        title, lines = fmt.fmt_news(data, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data)),
            semantic=CardSemantics((semantic,)) if semantic else None,
        )

    async def _h_synth(self, parsed, event, platform) -> Reply:
        data = await self.client.synth_targets(platform)
        semantic = CardPage("synthtargets", "synthesis", "SIMARIS TARGETS")
        title, lines = fmt.fmt_synth_targets(data, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform),
            semantic=CardSemantics((semantic,)),
        )

    async def _h_construction(self, parsed, event, platform) -> Reply:
        data = await self.client.construction(platform)
        title, lines = fmt.fmt_construction(data)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(
                platform,
                self._worldstate_source(data) or ui("construction.source"),
            ),
        )

    # ------------------------------------------------------------------
    # 新增世界状态：九重天 / 活动 / 武形秘仪 / 阿耶兑换 / 氏族奖励 / 商城折扣
    # ------------------------------------------------------------------
    async def _h_voidstorms(self, parsed, event, platform) -> Reply:
        data = await self.client.void_storms(platform)
        title, lines = fmt.fmt_void_storms(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_events(self, parsed, event, platform) -> Reply:
        data = await self.client.events(platform)
        semantic = CardPage("events", "events", "") if i18n.uses_tc_pack() else None
        title, lines = fmt.fmt_events(data, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data)),
            semantic=CardSemantics((semantic,)) if semantic else None,
        )

    async def _h_conclave(self, parsed, event, platform) -> Reply:
        data = await self.client.conclave(platform)
        title, lines = fmt.fmt_conclave(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_primevault(self, parsed, event, platform) -> Reply:
        """「出库」与「阿耶」共用本 handler，按**用户实际发出的词**分流。

        · 出库 / 御品            → 按 战甲 / 武器 / 守护 分组，只列整套名
        · 阿耶 / 御品阿耶 / 阿耶兑换 → 带价格的完整兑换表（可翻页）

        此前两者输出完全相同，维护者 2026-09-17 反馈「出库和阿耶为什么
        是一样的」，故按 ``command_raw`` 拆开。
        """
        vault = await self.client.prime_vault(platform)
        trigger = (parsed.command_raw or "").strip()
        semantic = CardPage("primevault", "redemption", "PRIME VAULT")
        if trigger in ("出库", "御品") or (i18n.is_en() and trigger.lower() == "primevault"):
            # ★ 2026-10-16（维护者要求）：本期出库遗物连同全部部件一起列（参考 warframe.market 重生页）
            from ..drops import varzia_item_key

            relics = {
                key: wiki_intro.relic_rewards(key)
                for it in (vault or {}).get("items") or []
                if it.get("kind") == "relic" and (key := varzia_item_key(it))
            }
            # 部件按杜卡德价值上色，价格与「遗物」卡同源（WM 杜卡德榜单，有缓存）；不可用时不染色
            prices: dict = {}
            if relics:
                try:
                    prices = await self.client.ducats_price_map()
                except Exception:  # noqa: BLE001
                    prices = {}
            semantic.variant = "relic_parts"
            title, lines = fmt.fmt_prime_vault_list(
                vault, relic_parts=relics, prices=prices, semantic=semantic
            )
        else:
            title, lines = fmt.fmt_prime_vault(vault, page=parsed.page, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(vault)),
            semantic=CardSemantics((semantic,)),
            page_position=semantic.page_position,
        )

    async def _h_clanrewards(self, parsed, event, platform) -> Reply:
        data = await self.client.clan_rewards(platform)
        title, lines = fmt.fmt_clan_rewards(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_flashsales(self, parsed, event, platform) -> Reply:
        sales = await self.client.flash_sales(platform)
        theme = "DAILY DEALS" if i18n.locale_spec().id == "en" else "WARFRAME.MARKET"
        semantic = CardPage("flashsales", "bundles", theme)
        title, lines = fmt.fmt_flash_sales(sales, page=parsed.page, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(sales)),
            semantic=CardSemantics((semantic,)) if semantic.page_position else None,
            page_position=semantic.page_position,
        )
