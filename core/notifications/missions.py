"""裂隙、突击、仲裁、侵袭和执刑官猎杀。"""

from __future__ import annotations

import time

from .. import arbi, de_worldstate, i18n
from ..formatters import (
    _RAILJACK_TYPE_CN,
    _left_en,
    countdown,
    fissure_mission_name,
    mission_cn,
    parse_iso,
    tier_cn,
)
from ..game_terms import hard_mode_name, language_term
from ..ui_messages import ui

from .batch import EventBatch
from .rules import decoded_rule


_ARBI_TIER_RANGE_EN = "S≥800 / A+≥700 / A≥600 / A-≥450 / F＜450 (per hour)"


def _fissure_type_cn(f: dict) -> str:
    """裂隙任务类型中文名：九重天风暴用与「九重天」卡同一张译表（前哨战 / 爆发 / 奥影母艇…），
    其余走 mission_cn。"""
    if i18n.uses_tc_pack():
        return fissure_mission_name(f)
    mt = f.get("missionType", "")
    if f.get("isStorm") and not i18n.is_en():
        cn = _RAILJACK_TYPE_CN.get((mt or "").lower(), "")
        if cn:
            return cn
    return mission_cn(mt)


async def _ev_fissure(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    subs = batch.subscriptions
    last = batch.baseline
    out = batch.events
    matched = batch.matches
    fissures = await daemon.client.fissures(platform)
    now_ms = int(time.time() * 1000)
    live = {
        f["id"]: f
        for f in fissures
        if f.get("id")
        and f.get("expiry")
        and de_worldstate._in_window(f, now_ms, "activation", "expiry")
    }
    prev_ids = set(last.get("fissure_ids", []))
    # 首次（该类型尚无基线）只建基线、不把存量当新事件
    for fid, f in live.items() if "fissure_ids" in last else []:
        if fid in prev_ids:
            continue
        exp = parse_iso(f["expiry"])
        if exp is None:
            continue
        batch.metadata[("裂隙", fid)] = {"expires": exp.timestamp()}
        out.append(
            (
                "裂隙",
                fid,
                (
                    (
                        ui(
                            "push.fissure",
                            tier=tier_cn(f.get("tier", "")),
                            node=de_worldstate._node_name(f["nodeKey"])
                            if f.get("nodeKey")
                            else ui("term.missing"),
                            mission=fissure_mission_name(f),
                            mode=(" · " + hard_mode_name() if f.get("isHard") else "")
                            + (
                                " · "
                                + language_term(
                                    "/Lotus/Language/WorldStateWindow/VoidStormHeader"
                                ).text
                                if f.get("isStorm")
                                else ""
                            ),
                            remaining=_left_en(countdown(f["expiry"])),
                        )
                    )
                    if i18n.uses_tc_pack()
                    else (
                        f"⚡ New Fissure: [{tier_cn(f.get('tier', ''))}] "
                        f"{f.get('node', '?')} · {_fissure_type_cn(f)}"
                        + (" · Steel Path" if f.get("isHard") else "")
                        + (" · Void Storm" if f.get("isStorm") else "")
                        + f" · {_left_en(countdown(f['expiry']))}"
                        if i18n.is_en()
                        else f"⚡ 新裂隙：[{tier_cn(f.get('tier', ''))}] "
                        f"{f.get('node', '?')} · {_fissure_type_cn(f)}"
                        + (" · 钢铁" if f.get("isHard") else "")
                        + (" · 九重天" if f.get("isStorm") else "")
                        + f" · 剩余 {countdown(f['expiry'])}"
                    )
                ),
            )
        )
    # 只保留订阅规则命中的裂隙事件避免刷屏；命中的订阅 sid 一并
    # 记下，供 tick 派发时选中（而不是按存储顺序碰运气取第一条）。
    fissure_subs = [s for s in subs if s.platform == platform and s.event_id == "fissures"]
    kept = []
    for e in out:
        hit = {s.sid for s in fissure_subs if daemon.filter_for(s).match(live.get(e[1], {}))}
        if hit:
            kept.append(e)
            matched[e[1]] = hit
    out[:] = kept
    daemon._set_baseline(last, "fissure_ids", list(live.keys()), "ids")


async def _ev_sortie(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    sortie = await daemon.client.sortie(platform)
    sid = sortie.get("id")
    # 空响应（id 为空）不推、不写基线（_set_baseline 的有效性守卫）
    if sid and last.get("sortie_id") and last["sortie_id"] != sid:
        out.append(
            (
                "突击",
                f"sortie-{sid}",
                ui("push.sortie_refreshed"),
            )
        )
    daemon._set_baseline(last, "sortie_id", sid)


async def _ev_archon(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    archon = await daemon.client.archon_hunt(platform)
    aid = archon.get("id")
    if aid and last.get("archon_id") and last["archon_id"] != aid:
        out.append(
            (
                "执刑官",
                f"archon-{aid}",
                ui("push.archon_refreshed"),
            )
        )
    daemon._set_baseline(last, "archon_id", aid)


async def _ev_arbi(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    subs = batch.subscriptions
    last = batch.baseline
    out = batch.events
    matched = batch.matches
    # ★ 2026-09-19 修：原先调 client.arbitration()（10o.io 停摆后**恒抛**），
    #   又被 except 静默吞掉 → 「蹲 仲裁」永远不推。现改用与「仲裁」指令
    #   同一套 arbi.wf.wiki 推算（core.arbi），并**真正应用订阅筛选**
    #   （高效 = S/A+/A、传奇 = S、任务类型），筛选词以前是被忽略的。
    try:
        sl = await arbi.current(daemon.client)
        daemon._arbi_expired_logged = False
    except arbi.ScheduleExpired as exc:
        # ★ 2026-10-16（第十五批 A3）：排期表到期此前被下面的 except 静默吞掉 ⇒「蹲 仲裁」悄悄停推、
        #   日志无痕。单独记一次 WARNING（同一次过期只记一次，不每 45 秒刷屏）。
        if not getattr(daemon, "_arbi_expired_logged", False):
            daemon.log.warning("仲裁排期表已到期，「蹲 仲裁」暂停推送：%s", exc)
            daemon._arbi_expired_logged = True
        sl = None
    except Exception:  # noqa: BLE001 - 排期源不可用就跳过本轮
        sl = None
    if sl:
        prev_key = last.get("arbi_slot")
        if prev_key and prev_key != sl["key"]:
            subs_a = [s for s in subs if s.platform == platform and s.event_id == "arbitration"]
            hit = {s.sid for s in subs_a if arbi.match_rule(decoded_rule(s), sl)}
            if not subs_a or hit:
                tier = (
                    (ui("push.arbitration_rating", rating=sl["tier"]) if sl["tier"] else "")
                    if i18n.uses_tc_pack()
                    else (
                        (f" · Rating {sl['tier']}" if sl["tier"] else "")
                        if i18n.is_en()
                        else (f" · 评级 {sl['tier']}" if sl["tier"] else "")
                    )
                )
                if sl["tier"] and sl.get("low_sample"):
                    tier += (
                        (ui("push.arbitration_low_sample"))
                        if i18n.uses_tc_pack()
                        else (" (low sample)" if i18n.is_en() else "（样本少）")
                    )
                left_min = max(0, int((sl["end"] - time.time()) // 60))
                akey = f"arbi-{sl['key']}-{int(sl['start'])}"
                line_en = await daemon._arbi_line_en(sl) if i18n.is_en() else ""
                out.append(
                    (
                        "仲裁",
                        akey,
                        (
                            (
                                ui(
                                    "push.arbitration",
                                    name=language_term("/Lotus/Language/Menu/AlertHardMode").text,
                                    mission=line_en,
                                    rating=tier,
                                    minutes=left_min,
                                )
                                + (
                                    ui(
                                        "push.arbitration_note",
                                        ranges="S≥800 / A+≥700 / A≥600 / A-≥450 / F＜450",
                                    )
                                    if sl["tier"]
                                    else ""
                                )
                            )
                            if i18n.uses_tc_pack()
                            else (
                                f"⚖️ Arbitration rotated: {line_en}{tier} · {left_min}m left"
                                + (f"\n※ Score range {_ARBI_TIER_RANGE_EN}" if sl["tier"] else "")
                                if i18n.is_en()
                                else f"⚖️ 仲裁已轮换：{sl['line']}{tier} · 剩 {left_min} 分钟"
                                # 有评级时附评分范围（2026-10-16 维护者要求：凡出现评分都标范围）
                                + (f"\n※ 评分范围 {arbi.TIER_RANGE}" if sl["tier"] else "")
                            )
                        ),
                    )
                )
                matched[akey] = hit
        daemon._set_baseline(last, "arbi_slot", sl.get("key") or "")


async def _ev_sp(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    # ★ 2026-09-19 修：原用 client.steel_path()（DE 精简版 worldState
    #   不下发该表 → 恒抛 → except 静默吞掉 → 「蹲 钢路侵袭」永不推）。
    #   改用社区排期表（browse.wf/sp-incursions.txt，「侵袭」指令同源）。
    inc = await daemon.client.steel_path_incursions(platform)
    nodes_today = (inc or {}).get("nodes")
    if not nodes_today:
        raise ValueError("钢路侵袭排期缺少当日节点")
    sig = ",".join(sorted(nodes_today))
    if last.get("sp_incursions") and last["sp_incursions"] != sig:
        names = ui("common.list_separator").join(nodes_today[:6])
        out.append(
            (
                "钢路侵袭",
                f"sp-{sig[:60]}",
                ui("push.sp_incursions", count=len(nodes_today), names=names),
            )
        )
    last["sp_incursions"] = sig
