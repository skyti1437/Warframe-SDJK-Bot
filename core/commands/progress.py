# -*- coding: utf-8 -*-
"""进度 / 科研 / 日历类指令（D2 自 main.py 迁入，方法体逐字未改）。

覆盖路由键 6 项：calendar / deeparchimedea / temporalarchimedea /
steelpath / descendia / incursions；另迁 _valence_note（效价快照说明行，
消费者 _rotation_lines 仍留 main.py，经 self 跨 Mixin 调用）。
子包纪律：不 import astrbot（事件对象鸭子类型）。
"""

from __future__ import annotations

from .. import formatters as fmt
from ..game_terms import game_label
from ..render import CardPage, CardSemantics
from ..ui_messages import ui
from .base import Reply


class ProgressCommands:
    """Mixin：进度 / 科研 / 日历 handler（挂载于 main.WarframeSDJK）。"""

    async def _h_calendar(self, parsed, event, platform) -> Reply:
        # 子模式（奖励/清单/覆写）2026-09-29 下线：裸「日历」= 沃沃式全量卡
        data = await self.client.calendar(platform, raise_on_error=True)
        title, lines = fmt.fmt_calendar(data)
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_deep(self, parsed, event, platform) -> Reply:
        data = await self.client.deep_archimedea(platform, raise_on_error=True)
        title, lines = fmt.fmt_archimedea(
            data,
            game_label(
                "/Lotus/Language/Entrati/ConquestSetup_Title", "深层科研", "Deep Archimedea"
            ),
        )
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_temporal(self, parsed, event, platform) -> Reply:
        data = await self.client.temporal_archimedea(platform, raise_on_error=True)
        title, lines = fmt.fmt_archimedea(
            data,
            game_label(
                "/Lotus/Language/1999/ConquestSetup_Title", "时光科研", "Temporal Archimedea"
            ),
        )
        return Reply(
            title, lines, footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data))
        )

    async def _h_steelpath(self, parsed, event, platform) -> Reply:
        """钢铁之路 = 钢铁精华兑换（Teshin 荣誉商店）。

        数据源是 warframe wiki 的 Steel Essence 页（常驻 24 件 + 每周轮换 8 件），
        中文名取自 DE 官方 language 表。warframestat 的 steelPath 端点、
        完整版 worldState 均已不可用（403 / 404），改用本地表 + 官方轮换锚点推算。
        """
        title, lines = fmt.fmt_steel_essence_shop()
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(
                platform,
                ui("steel_shop.source"),
            ),
        )

    async def _h_slivershop(self, parsed, event, platform) -> Reply:
        """碎银兑换 = Palladino 裂罅碎块商店（地球「钢铁守望」）。

        2026-10-03 取证：全表常驻、无轮换库存；每周限购周一 00:00 UTC 重置。
        数据 core/data/de/palladino_shop.json，中文名 DE 官方 language 表。
        """
        title, lines = fmt.fmt_sliver_shop()
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(
                platform,
                ui("sliver_shop.source"),
            ),
        )

    # 仲裁筛选关键词 -> arbi.wf.wiki 的 missionNameZh 规范值
    # （该站中文表把 Infested Salvage 写作「INFESTED 资源回收」，比对前需去前缀）
    @staticmethod
    def _valence_note(data: dict, window_start) -> str:
        """元素加成快照的说明行（快照落在上一轮时明确标「可能已变」）。"""
        from datetime import datetime, timedelta
        from ..api_client import WarframeClient

        raw = data.get("valence_snapshot") or ""
        _missing = ui("rotation.snapshot_unavailable")
        if not raw:
            return _missing
        try:
            snap = datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            return _missing
        if snap.tzinfo is None:
            return _missing
        stale = snap < window_start
        if snap >= window_start + timedelta(hours=int(data.get("period_hours", 96))):
            return _missing
        when = fmt.format_time(snap)
        flag = ui("rotation.snapshot_previous") if stale else ui("rotation.snapshot_current")
        try:
            same = WarframeClient.valence_values_stale(data, window_start)
        except Exception:  # noqa: BLE001 - epoch 缺失等：不加标注
            same = False
        if not stale and same:
            # 快照时刻在本轮、数值却与上一轮相同 ⇒ wiki 还没人更新（见 valence_values_stale）
            flag = ui("rotation.snapshot_stale")
        return ui("rotation.snapshot_note", v1=when, v2=flag)

    async def _h_descendia(self, parsed, event, platform) -> Reply:
        data = await self.client.descendia(platform)
        semantic = CardPage("descendia", "descendia", "DESCENDIA")
        title, lines = fmt.fmt_descendia(data, semantic=semantic)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, self._worldstate_source(data)),
            semantic=CardSemantics((semantic,)),
        )

    async def _h_incursions(self, parsed, event, platform) -> Reply:
        data = await self.client.steel_path_incursions(platform)
        title, lines = fmt.fmt_incursions(data)
        return Reply(title, lines, footer=fmt.fmt_platform_footer(platform))
