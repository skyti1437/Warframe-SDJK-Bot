"""Today's public rotations and a separate view of the player's visible tasks."""

from __future__ import annotations

import asyncio
import time
from collections import Counter

from . import de_worldstate, display_time, source_status
from .api_client import WarframeAPIError, _CommunitySnapshotTimeError
from .commands import directory
from .drop_terms import pool_name
from .formatters import _cycle_display_state
from .player_cards import ToolReply, localized
from .card_document import CardPage, CardSemantics
from .de_worldstate import duviri_mood_cn

CYCLES = {
    "cetus": ("夜灵平野", "Plains of Eidolon", "夜靈平野"),
    "vallis": ("奥布山谷", "Orb Vallis", "奧布山谷"),
    "cambion": ("魔胎之境", "Cambion Drift", "魔裔禁地"),
    "duviri": ("双衍王境", "Duviri", "渡域"),
    "zariman": ("扎里曼号", "Zariman", "扎日曼"),
}
PHASES = {
    "cetus": {"day", "night"},
    "vallis": {"cold", "warm"},
    "cambion": {"fass", "vome"},
    "duviri": {"anger", "joy", "fear", "sorrow", "envy"},
    "zariman": {"grineer", "corpus"},
}
COMMANDS = {"cetus", "voidtrader", "fissures", "archon", "sortie"}
MAX_AGE = source_status.WORLD_TTL


def _stamp(raw):
    if isinstance(raw, bool):
        return 0
    try:
        n = (de_worldstate._ms(raw) or 0) // 1000
        return n if 0 < n < 4102444800 else 0
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def _local(n):
    return display_time.local_datetime(n).strftime("%m-%d %H:%M") if n else ""


def _world(state, now, source="", stamp=0):
    return {
        "state": state,
        "source": source,
        "time": stamp,
        "date": _local(stamp),
        "checked": now,
        "validUntil": stamp + MAX_AGE if stamp else 0,
        "events": [],
        "fissures": [],
        "partial": False,
    }


def _active(row, now):
    if not isinstance(row, dict):
        return False
    start = _stamp(row.get("activation"))
    return start <= now < _stamp(row.get("expiry")) and (start or not row.get("activation"))


def summarize(bundle, blocked, now, lang):
    # Never return the upstream response or its error text to an iframe.
    t = localized(lang)
    source = t("社区", "Community", "社群") if "_source" in bundle else "DE"
    stamp = _stamp(bundle.get("timestamp"))
    if not stamp or stamp > now + source_status.WORLD_FUTURE or now - stamp >= MAX_AGE:
        return _world("stale" if stamp else "unknown", now, source, stamp)
    result = _world("ok", now, source, stamp)
    failed = set(bundle.get("_failed") or ())

    def section(key):
        if key in failed or key not in bundle:
            result["partial"] = True
            return None
        return bundle[key]

    def event(cmd, label, value, end):
        result["events"].append(
            {"command": cmd, "label": label, "value": value, "until": end, "time": _local(end)}
        )

    if "cetus" not in blocked:
        for name, labels in CYCLES.items():
            cycle = section(name + "Cycle")
            if not _active(cycle, now):
                result["partial"] = True
                continue
            phase = cycle.get("state")
            if not isinstance(phase, str) or phase.lower() not in PHASES[name]:
                result["partial"] = True
                continue
            state = {"state": phase.lower()}
            if name == "duviri":
                mood = phase.capitalize()
                state = {"state": mood, "stateCn": duviri_mood_cn(mood)}
            event(
                "cetus",
                t(*labels),
                _cycle_display_state(name, state),
                _stamp(cycle["expiry"]),
            )
    if "voidtrader" not in blocked:
        trader = section("voidTrader")
        if isinstance(trader, dict) and trader:
            start = _stamp(trader.get("activation"))
            end = _stamp(trader.get("expiry"))
            if (now < start and (not end or end > start)) or _active(trader, now):
                phase = t("抵达", "Arrives", "抵達") if start > now else t("离开", "Leaves", "離開")
                event(
                    "voidtrader",
                    t("虚空商人", "Void Trader", "虛空商人"),
                    phase,
                    start if start > now else end,
                )
    for command, key, labels in (
        ("archon", "archonHunt", ("执刑官", "Archon hunt", "執政官")),
        ("sortie", "sortie", ("突击", "Sortie", "突擊")),
    ):
        if command in blocked:
            continue
        data = section(key)
        if _active(data, now):
            detail = t("进行中", "Active", "進行中")
            if command == "archon":
                code = data.get("bossCode")
                if code in ("Amar", "Boreal", "Nira"):
                    detail = (
                        pool_name(f"Archon {code}", "", lang).removeprefix(t(*labels))
                        if lang == "tc"
                        else code
                    )
            if command == "sortie" and isinstance(data.get("variants"), list) and data["variants"]:
                n = len(data["variants"])
                detail = t(f"{n} 阶段", f"{n} stages", f"{n} 階段")
            event(command, t(*labels), detail, _stamp(data["expiry"]))
    result["events"].sort(key=lambda r: r["until"])
    if "fissures" not in blocked:
        fissures = section("fissures")
        if isinstance(fissures, list):
            for row in fissures:
                if not isinstance(row, dict) or not _stamp(row.get("expiry")):
                    result["partial"] = True
                    continue
                if not _active(row, now):
                    continue
                mode = "rail" if row.get("isStorm") else "steel" if row.get("isHard") else "normal"
                result["fissures"].append([mode, _stamp(row["expiry"])])
                if len(result["fissures"]) >= 256:
                    result.update(partial=True, fissures=[])
                    break
            else:
                result["hasFissures"] = True
        else:
            result["partial"] = True
    return result


async def fetch(plugin, platform, blocked, lang, *, extract=summarize, commands=COMMANDS):
    if not commands - blocked:
        return _world("disabled", int(time.time()))
    try:
        bundle = await asyncio.wait_for(plugin.client.today_bundle(platform), timeout=7)
        return extract(bundle, blocked, int(time.time()), lang)
    except _CommunitySnapshotTimeError:
        return _world("stale", int(time.time()))
    except (
        WarframeAPIError,
        asyncio.TimeoutError,
        OSError,
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
    ):
        return _world("unavailable", int(time.time()))


def combine(plugin, event, tasks, world, lang, platform, reason=""):
    blocked = directory.disabled_for(plugin, event)
    now = int(time.time())
    if "checklist" in blocked:
        tasks = None
        reason = "disabled"
    if not tasks:
        tasks = {
            "rows": [],
            "lang": lang,
            "zone": display_time.current_zone_label(),
            "asof": now,
            "scope": "all",
            "expired": False,
        }
    world = dict(world)
    if world["state"] == "ok" and now >= world["validUntil"]:
        world.update(state="stale", events=[], fissures=[], hasFissures=False)
    world["events"] = [
        dict(row, copy=directory.example_for(plugin, row["command"]))
        for row in world["events"]
        if row["command"] not in blocked and row["until"] > now
    ]
    if not COMMANDS - blocked:
        world = _world("disabled", now)
    if "fissures" in blocked:
        world.update(hasFissures=False, fissures=[])
    world.pop("copy", None)
    if world.get("hasFissures"):
        world["copy"] = directory.example_for(plugin, "fissures")
    return dict(
        tasks,
        kind="today",
        taskState=reason or "ok",
        world=world,
        platform=platform,
        rows=[r for r in tasks["rows"] if not r.get("hidden")],
    )


def reply(doc):
    t = localized(doc["lang"])
    card = CardPage("today", "today", "TODAY")
    lines = []
    world = doc["world"]
    if world["state"] == "ok":
        text = world["source"] + " · " + world["date"]
        if world["partial"]:
            text += t(" · 部分缺失", " · Partial", " · 部分缺失")
        card.summary(lines, text)
        if world["events"]:
            table = card.table(
                lines,
                ("name", "value"),
                (t("当前轮换", "Rotations", "目前輪換"), t("切换时间", "Changes at", "切換時間")),
            )
            for row in world["events"]:
                table.append(lines, (row["label"] + " · " + row["value"], row["time"]))
        if world.get("hasFissures"):
            counts = Counter(mode for mode, until in world["fissures"] if until > doc["asof"])
            lines.append(
                "· "
                + t("裂隙", "Fissures", "裂縫")
                + "   "
                + "  ·  ".join(
                    f"{label} {counts[k]}"
                    for k, label in (
                        ("normal", t("普通", "Normal", "一般")),
                        ("steel", t("钢铁", "Steel", "鋼韌")),
                        ("rail", t("九重天", "Railjack", "九重天")),
                    )
                )
            )
    elif world["state"] != "disabled":
        card.summary(
            lines,
            t(
                "世界状态已过期或时间待确认",
                "Outdated or unverified snapshot",
                "世界狀態已過期或時間待確認",
            )
            if world["state"] in ("unknown", "stale")
            else t("世界状态暂不可用", "World state unavailable", "世界狀態暫不可用"),
        )
    if doc["taskState"] == "ok":
        for period, label in (
            ("daily", t("日常", "Daily", "每日")),
            ("weekly", t("周常", "Weekly", "每週")),
        ):
            visible = [r for r in doc["rows"] if r["period"] == period]
            pending = [r for r in visible if not r["done"]]
            if visible:
                card.section(lines, f"{label}   {len(visible) - len(pending)}/{len(visible)}")
                for r in pending:
                    lines.append(f"· {r['n']:02}  {r['name']}")
                if not pending:
                    lines.append("· " + t("已全部完成", "All done", "已全部完成"))
        lines.append(
            "※ "
            + t(
                "清单 · 打勾和管理项目",
                "checklist · Edit tasks",
                "清單 · 勾選及管理項目",
            )
        )
    elif doc["taskState"] != "disabled":
        lines.append(
            "※ " + t("未能读取个人清单。", "Personal tasks unavailable.", "無法讀取個人清單。")
        )
    if not lines:
        lines.append("· " + t("可显示的项目已关闭", "No enabled sections", "可顯示的項目已關閉"))
    return ToolReply(
        t("今日摘要", "Today", "今日摘要"),
        lines,
        footer=doc["platform"].upper() + " · " + doc["zone"],
        semantic=CardSemantics((card,)),
        payload=doc,
    )
