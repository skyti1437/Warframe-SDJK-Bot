"""Project the same budgeted itinerary into text, images and the interactive card."""

from __future__ import annotations

from . import display_time
from .activity_plan import FOCUS
from .card_document import CardPage, CardSemantics
from .commands.base import Action
from .player_cards import ToolReply, localized


def payload(plan, platform, lang):
    req = plan.request
    at = 0
    rows = []
    for step in plan.steps:
        rows.append(
            {
                "start": at,
                "minutes": step.minutes,
                "title": step.title,
                "why": step.reason,
                "command": step.command,
                "until": step.until,
                "endLabel": display_time.local_datetime(step.until).strftime("%m-%d %H:%M")
                if step.until
                else "",
            }
        )
        at += step.minutes
    t = localized(lang)
    return {
        "kind": "today",
        "rows": [],
        "asof": plan.asof,
        "platform": platform,
        "lang": lang,
        "plan": {
            "minutes": req.minutes,
            "focus": req.focus,
            "personal": req.personal,
            "items": rows,
            "choices": {name: t(*labels) for name, labels in FOCUS.items()},
            "notices": list(plan.notices),
            "left": req.minutes - at,
            "source": plan.source,
            "validUntil": plan.fresh_until,
            "zone": display_time.current_zone_label(),
        },
    }


def reply(plan, platform, lang):
    doc = payload(plan, platform, lang)
    t = localized(lang)
    data = doc["plan"]
    n = data["minutes"]
    used = n - data["left"]
    title = t(f"{n} 分钟作战计划", f"{n}-minute mission plan", f"{n} 分鐘作戰計畫")
    card = CardPage("today", "itinerary", "MISSION PLAN")
    lines = []
    left = data["left"]
    summary = t(
        f"预计 {used} 分钟 · 余 {left} 分钟",
        f"Est. {used} min · {left} min free",
        f"預計 {used} 分鐘 · 餘 {left} 分鐘",
    )
    card.summary(lines, data["choices"][data["focus"]] + " · " + summary)
    actions = []
    for i, row in enumerate(data["items"], 1):
        start = row["start"]
        period = f"{start:02}–{start + row['minutes']:02} " + t("分", "min", "分")
        card.section(lines, period + "　" + row["title"])
        lines.append("· " + row["why"])
        detail = row["command"]
        if row["until"] and row["until"] <= plan.asof + max(3600, n * 120):
            detail += "　" + t("截止 ", "Ends ", "截止 ") + row["endLabel"]
        lines.append("  → " + detail)
        actions.append(
            Action(
                t(f"第 {i} 步", f"Step {i}", f"第 {i} 步"),
                row["command"],
                mode="copy",
                row=(i - 1) // 3,
            )
        )
    if not data["items"]:
        lines.append(
            t(
                "暂无合适安排，可延长时长或稍后重试。",
                "No eligible activity fits. Try more time or refresh later.",
                "暫無合適安排，可延長時間或稍後重試。",
            )
        )
    lines.extend("※ " + note for note in data["notices"])
    foot = t(
        "时长为估算，进度手动记录", "Estimates only. Manual progress.", "時間為估算，手動記錄進度"
    )
    source = data["source"]
    return ToolReply(
        title=title,
        lines=lines,
        footer=" · ".join(v for v in (foot, source, data["zone"]) if v),
        semantic=CardSemantics((card,)),
        actions=actions,
        payload=doc,
    )
