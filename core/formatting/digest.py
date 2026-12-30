"""早报摘要。"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..display_time import parse_iso
from ..display_values import format_countdown
from ..game_terms import game_label
from ..logging_compat import logger
from ..ui_messages import ui

from .alerts import fmt_nightwave
from .common import _left
from .sorties import fmt_archon, fmt_sortie
from .steel import _shop_name, steel_rotation_index, steel_shop
from .vendors import fmt_daily_deals, fmt_void_trader


def fmt_morning_digest(data: dict, day: str, now: datetime) -> tuple[str, list[str]]:
    """复用常用卡片的摘要，单项异常留在注脚。"""
    lines = []
    missing = []
    deadlines = []

    def section_failed(title, exc):
        logger.warning("群早报栏目 %s 格式化失败：%s", title, exc)
        missing.append(title)

    for key, formatter, title, limit in (
        (
            "sortie",
            fmt_sortie,
            game_label("/Lotus/Language/Menu/SortieMissionName", "每日突击", "Sortie"),
            6,
        ),
        (
            "archon",
            fmt_archon,
            game_label(
                "/Lotus/Language/WorldStateWindow/LiteSortieMissionName",
                "执刑官猎杀",
                "Archon Hunt",
            ),
            2,
        ),
        (
            "nightwave",
            fmt_nightwave,
            game_label("/Lotus/Language/Locations/Nightwave", "午夜电波", "Nightwave"),
            1,
        ),
        ("trader", fmt_void_trader, ui("digest.trader"), 2),
        ("deals", fmt_daily_deals, ui("deals.title"), 8),
    ):
        value = data.get(key)
        if value is None or (not value and key != "deals"):
            missing.append(title)
            continue
        try:
            _, body = formatter(value)
            summary = [f"· {row[2:]}" if row.startswith("◆ ") else row for row in body[:limit]]
            if key == "archon":
                deadlines.append((title, value.get("expiry")))
            elif key == "nightwave":
                deadlines.extend(
                    [
                        (c.get("title"), c.get("expiry"))
                        for c in value.get("activeChallenges") or []
                        if not c.get("isDaily")
                    ]
                )
        except Exception as exc:  # noqa: BLE001
            section_failed(title, exc)
            continue
        lines.extend([f"◆ {title}", *summary])

    steel_title = ui("digest.steel_title")
    try:
        shop = steel_shop()
        weekly = shop.get("weekly") or []
        if weekly:
            idx, week_expiry = steel_rotation_index(shop)
            item = weekly[idx]
            lines += [
                ui("digest.steel_heading"),
                f"· {_shop_name(item['name'])}　{item['cost']} " + ui("digest.steel_currency"),
            ]
            deadlines.append((steel_title, week_expiry))
        else:
            missing.append(steel_title)
    except Exception as exc:  # noqa: BLE001
        section_failed(steel_title, exc)

    events_title = ui("digest.event_deadlines")
    events = data.get("events")
    if events is None:
        missing.append(events_title)
    else:
        try:
            deadlines += [(e.get("name"), e.get("expiry")) for e in events]
        except Exception as exc:  # noqa: BLE001
            section_failed(events_title, exc)
    due = []
    for title, expiry in deadlines:
        end = parse_iso(expiry)
        if isinstance(title, str) and title and end and now < end <= now + timedelta(days=1):
            due.append((end, title))
    if due:
        lines.append(ui("digest.due_soon"))
        lines.extend(
            f"· {title}　{_left(format_countdown((end - now).total_seconds()))}"
            for end, title in sorted(due)[:12]
        )
    if missing:
        lines.append(ui("digest.unavailable") + " / ".join(missing))
    return ui("digest.title", day=f"{day}"), lines
