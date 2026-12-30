"""平原昼夜、时效总览与缺失状态。"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from .. import display_time, i18n
from ..card_document import DisplayRows
from ..de_worldstate import DUVIRI_STATES_CN, faction_name
from ..display_time import parse_iso
from ..display_values import _ended
from ..game_terms import language_term
from ..ui_messages import ui

from .common import _cycle_durations, _in_en, _left, _left_en, countdown


def _state_cn(state: str) -> str:
    """周期状态显示名。

    昼夜/温度这类通用词用中文；而 Fass / Vome / Sorrow / Fear / Joy /
    Anger / Envy 这些**派系与情绪状态词 DE 官方简中一律不翻译**，
    直接沿用英文原文，与游戏内客户端一致（「法斯 / 沃姆」是国服叫法，已弃用）。
    """
    if i18n.uses_tc_pack():
        return cycle_state(state)
    if i18n.is_en():
        return {
            "day": "Day",
            "night": "Night",
            "warm": "Warm",
            "cold": "Cold",
            "fass": "Fass (Day)",
            "vome": "Vome (Night)",
        }.get(state, (state or "").capitalize())
    return {
        "day": "白天",
        "night": "夜晚",
        "warm": "温暖",
        "cold": "寒冷",
        "fass": "Fass（白天）",
        "vome": "Vome（夜晚）",
    }.get(state, (state or "").capitalize())


# 地球平原的「日夜材料」轮换：同一株植物分日光/月光两个变体，随地球昼夜更替。
# 官方简中名取自 DE 本地化 /Lotus/Language/Game/{Day,Night}{Common,UnCommon,Rare}Plant。
EARTH_PLANTS = {
    "day": ("日光龙百合", "日光去壳毬果", "日光玉叶"),
    "night": ("月光龙百合", "月光去壳毬果", "月光玉叶"),
}

# 英文名取自 DE languages_en（Day/Night{Common,UnCommon,Rare}Plant）
_EARTH_PLANTS_EN = {
    "day": ("Sunlight Dragonlily", "Sunlight Threshcone", "Sunlight Jadeleaf"),
    "night": ("Moonlight Dragonlily", "Moonlight Threshcone", "Moonlight Jadeleaf"),
}

# 扎里曼号派系：官方简中**不翻译**派系名，与游戏内客户端一致。
ZARIMAN_CN = {"grineer": "Grineer", "corpus": "Corpus", "unknown": "未知（DE 未下发周期种子）"}

_ZARIMAN_EN = {
    "grineer": "Grineer",
    "corpus": "Corpus",
    "unknown": "Unknown (no cycle seed from DE)",
}

_CYCLE_LOCATION_KEYS = {
    "cetus": "Locations/EidolonPlains",
    "vallis": "Locations/VenusLandscape",
    "cambion": "InfestedMicroplanet/SolarMapDeimosLandscapeName",
    "earth": "Locations/Earth",
    "duviri": "Locations/Duviri",
    "zariman": "Zariman/ZarimanRegionName",
}

_CYCLE_STATE_KEYS = {
    "day": "Game/TimeOfDay_Day",
    "night": "Game/TimeOfDay_Night",
    "warm": "Game/TimeOfDay_Warm",
    "cold": "Game/TimeOfDay_Cold",
    "fass": "Mods/ImmortalSixModName",
    "vome": "Mods/ImmortalFourModName",
    "anger": "Duviri/AngryMoodTitleShort",
    "joy": "Duviri/HappyMoodTitleShort",
    "envy": "Duviri/JealousMoodTitleShort",
    "sorrow": "Duviri/SadMoodTitleShort",
    "fear": "Duviri/ScaredMoodTitleShort",
}


def cycle_location(name: str) -> str:
    key = _CYCLE_LOCATION_KEYS.get(name)
    return language_term(f"/Lotus/Language/{key}").text if key else ui("cycles.unknown_name")


def cycle_state(state: str) -> str:
    state = (state or "").casefold()
    if state in ("grineer", "corpus"):
        return faction_name(f"FC_{state.upper()}")
    key = _CYCLE_STATE_KEYS.get(state)
    return language_term(f"/Lotus/Language/{key}").text if key else ui("cycles.state_missing")


_TC_DUVIRI_MOODS = {
    "anger": "憤怒",
    "joy": "喜樂",
    "envy": "嫉妒",
    "sorrow": "哀傷",
    "fear": "懼怕",
}


def _cycle_display_state(key: str, cycle: dict) -> str:
    phase = (cycle.get("state") or "").casefold()
    if phase in ("", "unknown"):
        return ui("cycles.state_missing")
    if i18n.uses_tc_pack():
        if key == "duviri":
            return _TC_DUVIRI_MOODS.get(phase, ui("cycles.state_missing"))
        state = cycle_state(phase)
        if key == "cambion" and phase in {"fass", "vome"}:
            daylight = cycle_state("day") if phase == "fass" else ui("cycles.cambion_night")
            return ui("cycles.phase", phase=state, state=daylight)
        return state
    if key == "duviri":
        state = cycle["state"]
        if i18n.is_en():
            return state
        return DUVIRI_STATES_CN.get(phase.capitalize()) or cycle.get("stateCn") or state
    if key == "zariman":
        return (_ZARIMAN_EN if i18n.is_en() else ZARIMAN_CN).get(phase, phase)
    return _state_cn(phase)


def _cycle_deadline(data, name=""):
    """Keep the upstream instant for interactive clocks. Never parse a rounded label."""
    if not data:
        return {"phase": "missing"}
    if data.get("_unavailable"):
        return {"phase": "failed"}
    start = parse_iso(data.get("activation"))
    end = parse_iso(data.get("expiry"))
    if start is not None and start > display_time.utc_now():
        phase = "arrival" if name == "虚空奸商" else "starts"
        return {"phase": phase, "at": int(start.timestamp() * 1000)}
    if end is not None:
        return {"phase": "ends", "at": int(end.timestamp() * 1000)}
    return {"phase": "missing"}


def fmt_cetus(*cycles: Optional[dict], ticks=None) -> tuple[str, list[str]]:
    """夜灵/平原时间：地球平原、金星山谷、魔胎之境、地球、双衍王境、扎里曼号全部周期。"""
    names = (
        {}
        if i18n.uses_tc_pack()
        else {
            "cetus": "Plains of Eidolon" if i18n.is_en() else "夜灵平野",
            "vallis": "Orb Vallis" if i18n.is_en() else "奥布山谷",
            "cambion": "Cambion Drift" if i18n.is_en() else "魔胎之境",
            "earth": "Earth" if i18n.is_en() else "地球",
            "duviri": "Duviri" if i18n.is_en() else "双衍王境",
            "zariman": "Zariman" if i18n.is_en() else "扎里曼号",
        }
    )
    S = "　"
    rows: list[str] = []
    display = DisplayRows("cetus")
    by_row = {}
    soon: Optional[tuple[datetime, str]] = None  # 最先换轮的一项：(到期, 卡首摘要)
    for c in cycles:
        if not c:
            continue
        key = c.get("_name", "")
        name = (
            cycle_location(key)
            if i18n.uses_tc_pack()
            else names.get(key, key or ui("cycles.unknown_name"))
        )
        state = _cycle_display_state(key, c)
        left, extra = _cycle_durations(c.get("expiry", ""), local_row=True)
        remaining = _left(left)
        row_remaining = remaining
        if extra and i18n.current_lang() == "zh":
            row_remaining = _left(extra)
        elif extra:
            row_remaining += f" ({extra})" if i18n.locale_spec().id == "en" else f"（{extra}）"
        end = parse_iso(c.get("expiry", ""))
        if end is not None and left != _ended() and (soon is None or end < soon[0]):
            soon = (
                end,
                ui(
                    "cycles.next_entry",
                    name=f"{name}",
                    state=f"{state}",
                    value_4=row_remaining if i18n.uses_tc_pack() else remaining,
                ),
            )
        by_row[len(rows)] = _cycle_deadline(c)
        display.items.append(dict(name=name, phase=state, remaining=row_remaining, materials=""))
        rows.append(
            ui("cycles.row", place=name, state=state, remaining=row_remaining)
            if i18n.is_en()
            else f"· {name}{S}{state}{S}{row_remaining}"
        )
        if key == "earth" and isinstance(c.get("isDay"), bool):
            plants = (EARTH_PLANTS if not i18n.is_en() else _EARTH_PLANTS_EN).get(
                "day" if c.get("isDay") else "night", ()
            )
            if plants:
                if i18n.uses_tc_pack():
                    phase = "Day" if c.get("isDay") else "Night"
                    plants = tuple(
                        language_term(f"/Lotus/Language/Game/{phase}{rarity}Plant").text
                        for rarity in ("Common", "UnCommon", "Rare")
                    )
                # 从属行（缩进续行）：材料随地球昼夜更替
                rows.append(ui("cycles.materials") + " · ".join(plants))
                display.items[-1]["materials"] = rows[-1].strip()
    title = ui("cycles.title")
    if not rows:
        return (title, [ui("cycles.empty")])
    lines = []
    if soon is not None:
        lines.append(ui("cycles.next") + soon[1])
    lines.append(ui("cycles.section"))
    if ticks is not None:
        ticks.update({len(lines) + i: t for i, t in by_row.items()})
    display.intro = lines[:-1]
    lines += rows
    return (title, display.attach(lines))


# 时效总览：每一项是什么（避免只给倒计时看不懂）
#
# ★ 2026-10-11 第二步改版：按「开放世界 / 每日 / 每周 / 其它周期」分四段，
#   每行三列「名称　轮换内容　计时」（计时由渲染层右对齐成琥珀列）；
#   同一刻重置的周常合并成**一行 + 一个计时**，成员名列在下一条缩进行。
#   键 = 调用方传入的名称；值 = (分段, 显示名, 轮换内容, 周常短名)。
_TIMER_DESC = {
    "夜灵平野": ("世界", "夜灵平野", "昼夜交替", ""),
    "奥布山谷": ("世界", "奥布山谷", "温度周期", ""),
    "魔胎之境": ("世界", "魔胎之境", "Fass / Vome", ""),
    "双衍王境": ("世界", "双衍王境", "情绪轮换", ""),
    "扎里曼派系": ("世界", "扎里曼号", "Corpus / Grineer", ""),
    "每日突击": ("每日", "每日突击", "重置", ""),
    "钢铁侵蚀": ("每日", "钢铁之路", "侵袭 · 每日重置", ""),
    "仲裁": ("每日", "仲裁", "每小时轮换", ""),
    "执刑官猎杀": ("周", "执刑官猎杀", "周常重置", "执刑官"),
    "深层科研": ("周", "深层科研", "周常重置", "深层科研"),
    "时光科研": ("周", "时光科研", "周常重置", "时光科研"),
    "沉沦之地": ("周", "沉沦之地", "周常 21 层", "沉沦之地"),
    "钢铁回廊灵化": ("周", "钢铁回廊灵化", "周常轮换", "钢铁回廊灵化"),
    "1999日历": ("周", "1999 日历", "季末重置", "1999 日历"),
    "周常重置": ("周", "本周重置", "周一 00:00 UTC", ""),
    "信条元素加成": ("其它", "信条武器", "每 4 天", ""),
    "终幕换批": ("其它", "终幕武器", "每 4 天", ""),
    "虚空奸商": ("其它", "虚空商人", "抵达", ""),
    "午夜电波": ("其它", "午夜电波", "赛季结束", ""),
}

# 「后开始」的措辞例外：虚空商人是「抵达」
_TIMER_START_WORD = {"虚空奸商": "抵达"}

_TIMER_MISSING = "暂无数据"

_TIMER_SECTIONS = (
    ("世界", "◆ 开放世界"),
    ("每日", "◆ 每日"),
    ("周", "◆ 每周（周一 00:00 UTC 统一重置）"),
    ("其它", "◆ 其它周期"),
)

# 英文版：键与 _TIMER_DESC 一致，值同为 (分段, 显示名, 轮换内容, 周常短名)
_TIMER_DESC_EN = {
    "夜灵平野": ("世界", "Plains of Eidolon", "Day / Night", ""),
    "奥布山谷": ("世界", "Orb Vallis", "Warm / Cold", ""),
    "魔胎之境": ("世界", "Cambion Drift", "Fass / Vome", ""),
    "双衍王境": ("世界", "Duviri", "Mood rotation", ""),
    "扎里曼派系": ("世界", "Zariman", "Corpus / Grineer", ""),
    "每日突击": ("每日", "Sortie", "Reset", ""),
    "钢铁侵蚀": ("每日", "Steel Path", "Incursions · daily reset", ""),
    "仲裁": ("每日", "Arbitration", "Hourly rotation", ""),
    "执刑官猎杀": ("周", "Archon Hunt", "Weekly reset", "Archon Hunt"),
    "深层科研": ("周", "Deep Archimedea", "Weekly reset", "Deep Archimedea"),
    "时光科研": ("周", "Temporal Archimedea", "Weekly reset", "Temporal Archimedea"),
    "沉沦之地": ("周", "Descendia", "21 floors weekly", "Descendia"),
    "钢铁回廊灵化": ("周", "Circuit Incarnon", "Weekly rotation", "Circuit Incarnon"),
    "1999日历": ("周", "1999 Calendar", "Season-end reset", "1999 Calendar"),
    "周常重置": ("周", "Weekly Reset", "Mon 00:00 UTC", ""),
    "信条元素加成": ("其它", "Tenet Weapons", "Every 4 days", ""),
    "终幕换批": ("其它", "Coda Weapons", "Every 4 days", ""),
    "虚空奸商": ("其它", "Void Trader", "Arrival", ""),
    "午夜电波": ("其它", "Nightwave", "Season ends", ""),
}

_TIMER_SECTIONS_EN = (
    ("世界", "◆ Open World"),
    ("每日", "◆ Daily"),
    ("周", "◆ Weekly (all reset Mon 00:00 UTC)"),
    ("其它", "◆ Other Cycles"),
)

_TC_TIMER_SECTIONS = (
    ("世界", "timers.section_open_world"),
    ("每日", "timers.section_daily"),
    ("周", "timers.section_weekly"),
    ("其它", "timers.section_other"),
)

_TIMER_CYCLES = {
    "夜灵平野": "cetus",
    "奥布山谷": "vallis",
    "魔胎之境": "cambion",
    "双衍王境": "duviri",
    "扎里曼派系": "zariman",
}

_TC_TIMER_ENTRIES = (
    ("夜灵平野", "plains", "Locations/EidolonPlains"),
    ("奥布山谷", "vallis", "Locations/VenusLandscape"),
    ("魔胎之境", "cambion", "InfestedMicroplanet/SolarMapDeimosLandscapeName"),
    ("双衍王境", "duviri", "Locations/Duviri"),
    ("扎里曼派系", "zariman", "Zariman/ZarimanRegionName"),
    ("每日突击", "sortie", "Menu/SortieMissionName"),
    ("钢铁侵蚀", "steel", "Labels/HardModeShort"),
    ("仲裁", "arbitration", "Menu/AlertHardMode"),
    ("执刑官猎杀", "archon", "WorldStateWindow/LiteSortieMissionName"),
    ("深层科研", "deep", "Entrati/ConquestSetup_Title"),
    ("时光科研", "temporal", "1999/ConquestSetup_Title"),
    ("沉沦之地", "descendia", "CircleOfHell/CoHTitleCard_Title"),
    ("钢铁回廊灵化", "incarnon", "Inbox/IncarnonGenesisTitle"),
    ("1999日历", "calendar", "1999/CalendarHeader"),
    ("周常重置", "weekly", ""),
    ("信条元素加成", "tenet", ""),
    ("终幕换批", "coda", ""),
    ("虚空奸商", "baro", ""),
    ("午夜电波", "nightwave", "Locations/Nightwave"),
)


def _tc_timer_desc():
    rows = {}
    for name, key, source in _TC_TIMER_ENTRIES:
        section, _, _, short = _TIMER_DESC[name]
        if key == "calendar":
            display = ui("calendar.title")
        else:
            display = (
                language_term("/Lotus/Language/" + source).text
                if source
                else ui("timers.name_" + key)
            )
        rows[name] = (section, display, ui("timers.rotation_" + key), display if short else "")
    return rows


def _timer_desc() -> dict:
    return _TIMER_DESC_EN if i18n.is_en() else _TIMER_DESC


def _timer_missing() -> str:
    return ui("timers.no_data")


def _timer_when(name: str, cd: str) -> str:
    """「X 后抵达/开始」：中文沿用旧写法，英文 ``in 5m``。"""
    if i18n.uses_tc_pack() and name == "虚空奸商":
        return cd if cd == _ended() else ui("time.arrives_in", duration=cd)
    return _in_en(cd) if i18n.is_en() else f"{cd} 后{_TIMER_START_WORD.get(name, '开始')}"


def _timer_text(name: str, data: Optional[dict]) -> tuple[str, str]:
    """一项时效的计时文案 → ``(文案, 倒计时串)``；取不到数据时文案为「暂无数据」、倒计时串为空。

    ★ 2026-10-11：``activation`` 在未来的条目（虚空商人未到）优先显示
    「X 后抵达/开始」—— 旧实现先看 ``expiry``，把**离开时间**当成剩余时间。
    """
    now = display_time.utc_now()
    act = parse_iso((data or {}).get("activation", "")) if data else None
    if act is not None and act > now:
        cd = countdown(data["activation"])
        return _timer_when(name, cd), cd
    if data and "expiry" in data:
        cd = countdown(data["expiry"])
        return _left(cd), cd
    if data and "activation" in data:
        cd = countdown(data["activation"])
        return _timer_when(name, cd), cd
    return _timer_missing(), ""


def fmt_timers(timers: list[tuple[str, dict]], *, ticks=None, failures=()) -> tuple[str, list[str]]:
    """时效：所有周期/限时任务的最近截止时间汇总（每行注明是什么的时效）。

    ★ 铁律：**不允许静默吞行**（2026-09-25 立规）。取不到数据（源未下发、
    接口恒抛、字段缺失）时显式打「暂无数据」（解释放卡尾注脚）——旧写法
    ``if not data: continue`` 让「仲裁」「钢铁侵蚀」两行自 10o.io 停摆后
    从卡面里静默消失，用户以为看全了其实没有。合并只发生在**同一倒计时**
    的周常成员之间，且成员名仍逐个列在从属行里，不丢项。
    """
    S = "　"
    desc_tbl = _timer_desc()
    sections = _TIMER_SECTIONS_EN if i18n.is_en() else _TIMER_SECTIONS
    if i18n.uses_tc_pack():
        desc_tbl = _tc_timer_desc()
        sections = tuple((section, ui(message)) for section, message in _TC_TIMER_SECTIONS)
    display = DisplayRows("timers")
    section_names = dict(sections)
    rows: dict[str, list[tuple[str, str, str, str, str]]] = {k: [] for k, _ in sections}
    deadlines = {}
    for name, data in timers:
        deadlines[name] = {"phase": "failed"} if name in failures else _cycle_deadline(data, name)
        sec, head, desc, short = desc_tbl.get(name, ("其它", name, "", ""))
        txt, cd = _timer_text(name, data)
        if name in _TIMER_CYCLES and data and data.get("state") not in (None, "", "unknown"):
            desc = _cycle_display_state(_TIMER_CYCLES[name], data)
        rows[sec].append((name, head, desc, txt, cd))
        # 文字版可合并同一周常截止时刻。结构化消费者需要每个成员各自的记录。
        display.items.append(
            dict(
                key=name,
                section=section_names.get(sec, sec),
                name=head,
                phase=desc,
                remaining=txt,
                expires_at=deadlines[name].get("at"),
                state=deadlines[name]["phase"],
            )
        )
    missing = any(r[3] == _timer_missing() for items in rows.values() for r in items)
    lines: list[str] = []
    for sec, title in sections:
        items = rows[sec]
        if not items:
            continue
        lines.append(title)
        skip: set[str] = set()
        if sec == "周":
            # 以「周常重置」的倒计时为基准，合并同一刻重置的成员（成员名列在从属行）
            base = next((cd for n, _h, _d, _t, cd in items if n == "周常重置" and cd), "")
            if base and deadlines["周常重置"].get("at"):
                members = [
                    desc_tbl[n][3]
                    for n, _h, _d, _t, cd in items
                    if n != "周常重置"
                    and deadlines[n] == deadlines["周常重置"]
                    and desc_tbl.get(n, ("",) * 4)[3]
                ]
                skip = {
                    n
                    for n, _h, _d, _t, cd in items
                    if n != "周常重置" and deadlines[n] == deadlines["周常重置"]
                }
                deep, temporal = desc_tbl["深层科研"][3], desc_tbl["时光科研"][3]
                if deep in members and temporal in members:
                    members[members.index(deep)] = ui("timers.archimedea_combined")
                    members.remove(temporal)
                if ticks is not None:
                    ticks[len(lines)] = deadlines["周常重置"]
                lines.append(
                    ui(
                        "timers.weekly_reset",
                        remaining="剩余 " + f"{base}" if not i18n.is_en() else f"{_left_en(base)}",
                    )
                )
                if members:
                    lines.append(f"{S}" + " · ".join(members))
                skip.add("周常重置")
        for n, head, desc, txt, _cd in items:
            if n in skip:
                continue
            if ticks is not None:
                ticks[len(lines)] = deadlines[n]
            lines.append(f"· {head}{S}{desc}{S}{txt}" if desc else f"· {head}{S}{txt}")
    title = ui("timers.title")
    if not lines:
        return (title, [ui("timers.empty")])
    note = ui("timers.missing_note" if missing else "timers.note")
    lines.append(note)
    display.notes.append(note)
    return (title, display.attach(lines))
