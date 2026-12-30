"""警报、入侵、活动、新闻与午夜电波。"""

from __future__ import annotations

from .. import i18n
from ..formatters import _nw_desc, alert_reward_labels, mission_cn
from ..ui_messages import ui

from .batch import EventBatch


async def _ev_goals(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    goals = await daemon.client.goals(platform)
    live_ids = {g.get("tag") or g.get("name") for g in goals if not g.get("ended")}
    prev = set(last.get("goal_ids", []))
    for gid in (live_ids - prev) if "goal_ids" in last else set():
        g = next((x for x in goals if (x.get("tag") or x.get("name")) == gid), {})
        tail = ui("push.goal_left", left=g.get("timeLeft")) if g.get("timeLeft") else ""
        detail = ""
        if i18n.current_lang() != "zh":
            parts = [g.get("desc") or ""]
            if g.get("node"):
                parts.append(ui("events.location", value_1=g["node"]))
            if g.get("rewards"):
                parts.append(
                    ui("events.rewards") + ui("common.list_separator").join(g["rewards"][:8])
                )
            detail = "".join(f"\n{part}" for part in parts if part)
        out.append(
            (
                "活动",
                f"goal-{gid}",
                ui("push.goal_new", name=g.get("name", gid), tail=tail) + detail,
            )
        )
    daemon._set_baseline(last, "goal_ids", list(live_ids), "ids")


async def _ev_nightwave(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    _nw = await daemon.client.nightwave(platform)
    _chs = (_nw or {}).get("activeChallenges")
    if not isinstance(_chs, list):
        raise ValueError("电波快照缺少挑战列表")
    if _chs:
        _ids = {c.get("id") for c in _chs if c.get("id")}
        _prev_ids = set(last.get("nw_ids", []))
        _fresh = _ids - _prev_ids
        if last.get("nw_ids") is not None and _fresh:
            _new = [c for c in _chs if c.get("id") in _fresh]
            _names = ui("common.list_separator").join(
                (c.get("title") or "?")
                + (
                    ui("push.nightwave_daily")
                    if c.get("isDaily")
                    else ui("push.nightwave_elite")
                    if c.get("isElite")
                    else ui("push.nightwave_weekly")
                )
                for c in _new[:5]
            )
            _sig = ",".join(sorted(_fresh))[:60]
            summary = ui("push.nightwave_new", count=len(_new), names=_names)
            if i18n.current_lang() != "zh":
                details = []
                for challenge in _new[:5]:
                    objective = _nw_desc(challenge.get("desc") or "", challenge.get("required"))
                    standing = challenge.get("standing")
                    facts = (
                        objective,
                        ui("nightwave.standing", standing=standing) if standing else "",
                    )
                    if any(facts):
                        details.append(
                            ui(
                                "cycles.phase",
                                phase=challenge.get("title") or "?",
                                state=" · ".join(filter(None, facts)),
                            )
                        )
                summary = "\n".join([summary, *details])
            out.append(
                (
                    "电波",
                    f"nw-{_sig}",
                    summary,
                )
            )
        last["nw_ids"] = list(_ids)


async def _ev_alerts(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    alerts = await daemon.client.alerts(platform)
    ids = {a.get("id") for a in alerts if a.get("id") and a.get("active", True)}
    prev = set(last.get("alert_ids", []))
    for aid in (ids - prev) if "alert_ids" in last else ():
        a = next((x for x in alerts if x.get("id") == aid), {})
        mission = a.get("mission", {}) or {}
        reward = mission.get("reward", {}) or {}
        # ★ C3：解析已补全（节点/类型/等级/奖励中文名），推送照实给
        lv = (
            (
                (
                    ui(
                        "push.alert_level",
                        lower=mission["min_level"],
                        upper=mission["max_level"],
                    )
                )
                if i18n.uses_tc_pack()
                else (
                    f"Lv {mission['min_level']}-{mission['max_level']} "
                    if i18n.is_en()
                    else f"{mission['min_level']}-{mission['max_level']}级 "
                )
            )
            if mission.get("min_level")
            else ""
        )
        rw = ui("common.list_separator").join(alert_reward_labels(reward))
        head = (
            (
                (f"{mission.get('desc')}｜")
                if i18n.uses_tc_pack()
                else (f"{mission.get('desc')} | " if i18n.is_en() else f"{mission.get('desc')}｜")
            )
            if mission.get("desc")
            else ""
        )
        out.append(
            (
                "警报",
                aid,
                (
                    (
                        ui(
                            "push.alert",
                            name=head,
                            node=mission.get("node", "?"),
                            mission=mission_cn(mission.get("type", "")),
                            level=lv,
                            reward=rw or "?",
                        )
                    )
                    if i18n.uses_tc_pack()
                    else (
                        f"🔔 New Alert: {head}{mission.get('node', '?')} · "
                        f"{mission_cn(mission.get('type', ''))} {lv}"
                        f"Reward: {rw or '?'}"
                        if i18n.is_en()
                        else f"🔔 新警报：{head}{mission.get('node', '?')} · "
                        f"{mission_cn(mission.get('type', ''))} {lv}"
                        f"奖励：{rw or '?'}"
                    )
                ),
            )
        )
    last["alert_ids"] = list(ids)


async def _ev_invasions(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    invs = await daemon.client.invasions(platform)
    ids = {i.get("id") for i in invs if i.get("id") and not i.get("completed")}
    prev = set(last.get("invasion_ids", []))
    for iid in (ids - prev) if "invasion_ids" in last else ():
        inv = next((x for x in invs if x.get("id") == iid), {})
        detail = ""
        if i18n.current_lang() != "zh":
            for side in (inv.get("attacker") or {}, inv.get("defender") or {}):
                if side.get("items"):
                    detail += "\n" + ui(
                        "invasions.assist",
                        faction=side.get("faction") or "?",
                        rewards=ui("common.list_separator").join(side["items"]),
                    )
        out.append(
            (
                "入侵",
                iid,
                (
                    (
                        ui(
                            "push.invasion",
                            node=inv.get("node", "?"),
                            attacker=(inv.get("attacker") or {}).get("faction") or "?",
                            defender=(inv.get("defender") or {}).get("faction") or "?",
                        )
                    )
                    if i18n.uses_tc_pack()
                    else (
                        f"⚔️ New Invasion: {inv.get('node', '?')} ("
                        f"{(inv.get('attacker', {}) or {}).get('faction', '?')} vs "
                        f"{(inv.get('defender', {}) or {}).get('faction', '?')})"
                        if i18n.is_en()
                        else f"⚔️ 新入侵：{inv.get('node', '?')}（"
                        f"{(inv.get('attacker', {}) or {}).get('faction', '?')} vs "
                        f"{(inv.get('defender', {}) or {}).get('faction', '?')}）"
                    )
                )
                + detail,
            )
        )
    daemon._set_baseline(last, "invasion_ids", list(ids), "ids")


async def _ev_news(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    news = await daemon.client.news(platform)
    ids = {n.get("id") for n in news if n.get("id")}
    prev = set(last.get("news_ids", []))
    for nid in (ids - prev) if "news_ids" in last else ():
        n = next((x for x in news if x.get("id") == nid), {})
        msg = (n.get("message") or n.get("title") or "").strip()
        if msg:
            lang_note = ""
            if i18n.uses_tc_pack():
                src_lang = n.get("message_language") or n.get("language") or ""
                if src_lang and src_lang != "tc":
                    from .. import formatters as _fmt

                    lang_note = f"\n{_fmt._source_language_line(src_lang)}"
            out.append(
                (
                    "新闻",
                    nid,
                    f"📰 {msg}{lang_note}" + (f"\n{n.get('link')}" if n.get("link") else ""),
                )
            )
    daemon._set_baseline(last, "news_ids", list(ids), "ids")
