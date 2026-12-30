"""虚空商人、钢铁精华、裂罅碎片和每日特惠。"""

from __future__ import annotations

from .. import i18n
from ..formatters import (
    _shop_name,
    countdown,
    palladino_shop,
    steel_rotation_index,
    steel_shop,
    weekly_reset_info,
)
from ..game_terms import language_term
from ..ui_messages import ui

from .batch import EventBatch


async def _ev_trader(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    trader = await daemon.client.void_trader(platform)
    valid = isinstance(trader, dict) and isinstance(trader.get("active"), bool)
    if not valid:
        # 空响应或缺少合法 bool active（源失败/残缺）既不比对也不写基线，
        # 防止 True→{} / True→{"location": ...} 被当成「奸商已离开」误推。
        daemon.log.warning("trader_active 响应为空或缺少布尔 active，保留旧基线不更新")
        return
    active = trader["active"]
    if last.get("trader_active") is not None and last["trader_active"] != active:
        if active:
            out.append(
                (
                    "奸商",
                    f"in-{trader.get('activation', '')[:10]}",
                    (
                        (
                            ui(
                                "push.trader_arrived",
                                name=language_term("/Lotus/Language/G1Quests/VoidTraderName").text,
                                place=trader.get("location") or ui("term.missing"),
                                remaining=countdown(trader.get("expiry", "")),
                            )
                        )
                        if i18n.uses_tc_pack()
                        else (
                            f"🛒 Baro Ki'Teer has arrived at {trader.get('location', '?')}, "
                            f"leaving in {countdown(trader.get('expiry', ''))}"
                            if i18n.is_en()
                            else f"🛒 奸商已抵达 {trader.get('location', '?')}，"
                            f"{countdown(trader.get('expiry', ''))} 后离开"
                        )
                    ),
                )
            )
        else:
            out.append(
                (
                    "奸商",
                    f"out-{trader.get('expiry', '')[:10]}",
                    (
                        (
                            ui(
                                "push.trader_left",
                                name=language_term("/Lotus/Language/G1Quests/VoidTraderName").text,
                            )
                        )
                        if i18n.uses_tc_pack()
                        else (
                            "🛒 Baro Ki'Teer has left, see you next time"
                            if i18n.is_en()
                            else "🛒 奸商已离开，下次再见"
                        )
                    ),
                )
            )
    daemon._set_baseline(last, "trader_active", active, "bool")


async def _ev_steel(daemon, batch: EventBatch) -> None:
    last = batch.baseline
    out = batch.events
    # ★ A2（2026-10-03）：每周一 00:00 UTC 轮换（与执刑官猎杀同步）。
    #   数据与推算**同源** core/data/de/steel_shop.json::rotation
    #   （formatters.steel_rotation_index，勿另写第二份推算）。
    try:
        _ss = steel_shop() or {}
        idx, _nxt = steel_rotation_index(_ss)
        weekly = _ss.get("weekly") or []
    except Exception:  # noqa: BLE001 - 数据缺失降级不报错
        idx, weekly = 0, []
    if weekly:
        key = f"steel-rot-{idx}"
        if last.get("steel_rotation") is not None and last["steel_rotation"] != key:
            cur = weekly[idx]
            nxt = weekly[(idx + 1) % len(weekly)]
            out.append(
                (
                    "钢精兑换",
                    key,
                    ui(
                        "push.steel_rotated",
                        current=_shop_name(cur["name"]),
                        cost=cur["cost"],
                        next=_shop_name(nxt["name"]),
                    ),
                )
            )
        last["steel_rotation"] = key


async def _ev_sliver(daemon, batch: EventBatch) -> None:
    last = batch.baseline
    out = batch.events
    # ★ A3（2026-10-03）：Palladino 商店**无轮换库存**，事件语义 =
    #   每周限购重置（周一 00:00 UTC）。推算同源 palladino_shop.json
    #   （formatters.weekly_reset_info）。
    _n, expiry = weekly_reset_info(palladino_shop() or {})
    if not expiry:
        return
    key = f"sliver-wk-{_n}"
    if last.get("sliver_reset") is not None and last["sliver_reset"] != key:
        out.append(
            (
                "碎银兑换",
                key,
                ui("push.sliver_reset"),
            )
        )
    last["sliver_reset"] = key


async def _ev_deals(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    deals = await daemon.client.daily_deals(platform)
    # 空列表 = 源失败 / 降级：不推、不写基线（旧实现会推出只有一个标题的空消息）
    if not deals:
        daemon.log.warning("deal_key 响应为空，保留旧基线不更新")
        return
    lead = deals[0]
    dkey = lead.get("id") or f"{lead.get('item', '')}"
    if dkey and last.get("deal_key") and last["deal_key"] != dkey:
        lines = [
            ui(
                "push.deal_row",
                item=d.get("item", "?"),
                price=d.get("salePrice", "?"),
                stock=d.get("total", "?"),
            )
            for d in deals
        ]
        out.append(
            (
                "每日特惠",
                f"deal-{dkey}",
                ui("push.deal_message", rows="\n".join(lines)),
            )
        )
    daemon._set_baseline(last, "deal_key", dkey)
