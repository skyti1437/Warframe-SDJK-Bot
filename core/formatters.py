# -*- coding: utf-8 -*-
"""世界状态数据的中文文本格式化层。

输入为 api_client 返回的原始 JSON，输出 (标题, 行列表)，
供文本卡片与图片卡片两种渲染通道共用。
"""

from __future__ import annotations

import json
import re
import sys
import threading
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional

from . import de_worldstate, drops, i18n, riven_analysis, riven_quotes
from . import tents as _tents
from .de_worldstate import (
    DESCENT_GOAL_CAVEAT as _DESCENT_GOAL_CAVEAT,
)
from .de_worldstate import (
    DESCENT_TYPE_NO_KEY as _DT_NO_KEY,
)
from .de_worldstate import (
    descent_goal_zh,
    descent_type_zh,
    faction_name,
    mission_type_zh_by_name,
)
from .display_time import format_time, local_datetime
from .game_terms import game_label, language_term, tc_name_matches, term
from .logging_compat import logger
from .market_contacts import (
    ListingContact,
    auction_contact,
    item_text,
    public_name,
    whisper_target,
)
from .render import MAX_BODY_LINES, CardPage, chart_volume
from .ui_messages import ui
from .parser import MISSION_CN, PLATFORM_DISPLAY, TIER_CN

# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


# 是否含中日韩字符（用于判断官方简中是否真的存在）
_HAS_CJK = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]")


def parse_iso(value: object) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def bounty_expiry(value: object) -> Optional[datetime]:
    """赏金 Oracle 返回 UTC ISO 时间或 Unix 秒、毫秒。"""
    if isinstance(value, str):
        value = value.strip()
        if not value.isdecimal():
            return parse_iso(value)
    elif type(value) not in (int, float):
        return None
    try:
        milliseconds = de_worldstate._ms(value)
        if milliseconds is not None and milliseconds > 0:
            return datetime.fromtimestamp(milliseconds / 1000, timezone.utc)
    except (ValueError, OSError, OverflowError):
        pass
    return None


def page_window(requested: int, count: int, size: int) -> tuple[int, int]:
    """按实际结果集裁切页码。"""
    pages = max(1, (count + size - 1) // size)
    return min(max(requested or 1, 1), pages), pages


def _ended() -> str:
    return ui("time.ended")


def _left_en(cd: str) -> str:
    """英文「剩余」：``3h 12m left``；已结束写 ``Ended``。"""
    if i18n.uses_tc_pack():
        return cd if cd == _ended() else ui("time.remaining", duration=cd)
    return cd if cd == "Ended" else f"{cd} left"


def _left(cd: str, zh_prefix: str = "剩余 ") -> str:
    """倒计时串 → 行文：中文 ``<前缀><时长>``，英文 ``3h 12m left`` / ``Ended``。"""
    return _left_en(cd) if i18n.is_en() else f"{zh_prefix}{cd}"


def _in_en(cd: str) -> str:
    """英文「N 后开始」：``in 5m``；已结束写 ``Ended``。"""
    if i18n.uses_tc_pack():
        return cd if cd == _ended() else ui("time.starts_in", duration=cd)
    return cd if cd == "Ended" else f"in {cd}"


def format_countdown(seconds: float, precision: str = "body") -> str:
    """倒计时一律向下取整。周期括注保留秒，源数据沿用 timeLeft 口径。"""
    if seconds <= 0:
        return _ended()
    spec = i18n.locale_spec()
    localized = spec.formatting.countdown == "localized"
    en = i18n.is_en()
    hours, rest = divmod(int(seconds), 3600)
    mins, secs = divmod(rest, 60)
    if precision == "source" or (precision == "seconds" and not (localized or en)):
        if hours:
            return f"{hours}h {mins}m"
        return f"{mins}m {secs}s" if mins else f"{secs}s"
    if precision == "seconds":
        values = (hours, mins, secs)
        return " ".join(f"{n}{u}" for n, u in zip(values, ("h", "m", "s")) if n) or "0s"
    if precision not in {"body", "compact"}:
        raise ValueError(precision)
    days, hour = divmod(hours, 24)
    keep_zero = not (localized or en)
    if days:
        if hour or keep_zero:
            return ui("time.days_and_hours", days=days, hours=hour)
        return ui("time.days", days=days)
    if hours:
        if localized and precision == "compact":
            if mins:
                return ui("time.compact_hours_and_minutes", hours=hours, minutes=mins)
            return ui("time.compact_hours", hours=hours)
        if mins or keep_zero:
            return ui("time.hours_and_minutes", hours=hours, minutes=mins)
        return ui("time.hours", hours=hours)
    if localized and precision == "compact" and mins:
        return ui("time.compact_minutes", minutes=mins)
    return ui("time.minutes", minutes=mins) if mins else ui("time.under_minute")


def countdown(expiry: object, precision: str = "body") -> str:
    end = parse_iso(expiry)
    return format_countdown((end - _now()).total_seconds(), precision) if end else "?"


def mission_cn(mission_type: str) -> str:
    if i18n.uses_tc_pack() and mission_type:
        return de_worldstate.mission_type_display(mission_type)
    if i18n.is_en():
        # 英文模式：世界状态里已是 DE 官方英文名，原样返回（全小写的才规整成 Title Case）
        mt = mission_type or ""
        return mt.title() if mt and mt.islower() else mt
    key = (mission_type or "").lower()
    return MISSION_CN.get(key, MISSION_CN.get(key.replace(" ", ""), mission_type))


def fissure_mission_name(row: dict) -> str:
    reported = row.get("missionType") or ""
    code = row.get("missionCode") or ""
    if i18n.uses_tc_pack():
        return de_worldstate.fissure_mission(
            row.get("nodeKey") or "",
            code,
            row.get("missionKey"),
            reported,
        )[0]
    if i18n.locale_view() and code.startswith("MT_"):
        from .game_terms import term

        localized = term(code, "name")
        if localized.resolved_locale == i18n.current_lang():
            return localized.text
    if not row.get("isStorm") and not code:
        return mission_cn(reported)
    name, _ = de_worldstate.fissure_mission(
        row.get("nodeKey") or "",
        row.get("missionKey"),
        code,
        reported,
    )
    if row.get("isStorm"):
        railjack = _RAILJACK_TYPE_EN if i18n.is_en() else _RAILJACK_TYPE_CN
        return railjack.get(name.casefold()) or mission_cn(name)
    return mission_cn(name)


def tier_cn(tier: str) -> str:
    if i18n.uses_tc_pack() and tier:
        code = _RELIC_TIER_CN2EN.get(tier, tier)
        code = "OMNI" if code.casefold() == "omnia" else code.upper()
        return language_term(f"/Lotus/Language/Relics/Era_{code}").display()
    if i18n.is_en():
        return tier
    return TIER_CN.get(tier, tier)


# 紫卡 riven_type slug → 中文武器类别（2026-09-23，倾向卡不再漏英文）
RIVEN_TYPE_CN = {
    "rifle": "步枪",
    "shotgun": "霰弹枪",
    "pistol": "手枪",
    "melee": "近战",
    "archgun": "曲翼枪械",
    "archmelee": "曲翼近战",
}

# WM 的 rivenType 只记「MOD 适用类别」——曲翼枪械（翠雀 Larkspur 等）在 WM
# 数据里 rivenType 也是 rifle，更具体的武器类别在 group 字段
# （archgun / sentinel / kitgun / zaw）。显示时 group 命中这些值优先。
RIVEN_GROUP_CN = {
    "archgun": "曲翼枪械",
    "archmelee": "曲翼近战",
    "sentinel": "守护武器",
    "kitgun": "组合枪",
    "zaw": "Zaw 近战",
}


_RIVEN_TYPE_EN = {
    "rifle": "Rifle",
    "shotgun": "Shotgun",
    "pistol": "Pistol",
    "melee": "Melee",
    "archgun": "Archgun",
    "archmelee": "Arch-Melee",
}
_RIVEN_GROUP_EN = {
    "archgun": "Archgun",
    "archmelee": "Arch-Melee",
    "sentinel": "Companion Weapon",
    "kitgun": "Kitgun",
    "zaw": "Zaw",
}


def riven_type_cn(riven_type: str, group: str = "") -> str:
    """riven_type/group → 中文类别；未知值原样返回。

    ★ 2026-09-24 玩家报障「翠雀应该是曲翼枪械」：WM 把曲翼枪械的 rivenType
    也标成 ``rifle``，只看 rivenType 会显示成「步枪」。改为 group 命中更具体
    类别时优先（archgun→曲翼枪械、sentinel→守护武器），否则回落 rivenType。
    """
    g = (group or "").strip().lower()
    if i18n.is_en():
        if g in _RIVEN_GROUP_EN:
            return _RIVEN_GROUP_EN[g]
        key = (riven_type or "").strip().lower()
        if not key:
            return ""
        return _RIVEN_TYPE_EN.get(key, riven_type)
    if g in RIVEN_GROUP_CN:
        return RIVEN_GROUP_CN[g]
    key = (riven_type or "").strip().lower()
    if not key:
        return ""
    return RIVEN_TYPE_CN.get(key, riven_type)


def _state_cn(state: str) -> str:
    if i18n.uses_tc_pack():
        return cycle_state(state)
    """周期状态显示名。

    昼夜/温度这类通用词用中文；而 Fass / Vome / Sorrow / Fear / Joy /
    Anger / Envy 这些**派系与情绪状态词 DE 官方简中一律不翻译**，
    直接沿用英文原文，与游戏内客户端一致（「法斯 / 沃姆」是国服叫法，已弃用）。
    """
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


# ---------------------------------------------------------------------------
# 周期类
# ---------------------------------------------------------------------------


def _left_pair(expiry: str) -> tuple[str, str]:
    """正文和秒级括注共用同一个时刻。"""
    end = parse_iso(expiry)
    if end is None:
        return "?", ""
    secs = (end - _now()).total_seconds()
    if i18n.locale_spec().id == "zh":
        secs = int(secs)  # 保留简中周期在最后一秒的显示边界
    if secs <= 0:
        return _ended(), ""
    return format_countdown(secs), format_countdown(secs, "seconds")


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
        state_en = cycle.get("state") or ""
        state_cn = cycle.get("stateCn") or _state_cn(state_en)
        if i18n.is_en():
            return state_en or state_cn
        return f"{state_cn}（{state_en}）" if state_cn and state_en else state_cn
    if key == "zariman":
        return (_ZARIMAN_EN if i18n.is_en() else ZARIMAN_CN).get(phase, phase)
    return _state_cn(phase)


def fmt_cetus(*cycles: Optional[dict]) -> tuple[str, list[str]]:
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
        # 倒计时统一走 _left_pair：中文 + 紧凑两份同源同刻，行格式各周期完全一致
        # （双衍曾因只写中文秒级、缺「（Xh Ym）」而与其它行格式不一）。
        left, extra = _left_pair(c.get("expiry", ""))
        remaining = _left(left)
        row_remaining = remaining
        if extra:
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
    title = ui("cycles.title")
    if not rows:
        return (title, [ui("cycles.empty")])
    lines = []
    if soon is not None:
        lines.append(ui("cycles.next") + soon[1])
    lines.append(ui("cycles.section"))
    lines += rows
    return (title, lines)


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
    now = _now()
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


def fmt_timers(timers: list[tuple[str, dict]]) -> tuple[str, list[str]]:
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
    rows: dict[str, list[tuple[str, str, str, str, str]]] = {k: [] for k, _ in sections}
    for name, data in timers:
        sec, head, desc, short = desc_tbl.get(name, ("其它", name, "", ""))
        txt, cd = _timer_text(name, data)
        if name in _TIMER_CYCLES and data and data.get("state") not in (None, "", "unknown"):
            desc = _cycle_display_state(_TIMER_CYCLES[name], data)
        rows[sec].append((name, head, desc, txt, cd))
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
            if base:
                members = [
                    desc_tbl[n][3]
                    for n, _h, _d, _t, cd in items
                    if n != "周常重置" and cd == base and desc_tbl.get(n, ("",) * 4)[3]
                ]
                skip = {n for n, _h, _d, _t, cd in items if n != "周常重置" and cd == base}
                deep, temporal = desc_tbl["深层科研"][3], desc_tbl["时光科研"][3]
                if deep in members and temporal in members:
                    members[members.index(deep)] = ui("timers.archimedea_combined")
                    members.remove(temporal)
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
            lines.append(f"· {head}{S}{desc}{S}{txt}" if desc else f"· {head}{S}{txt}")
    title = ui("timers.title")
    if not lines:
        return (title, [ui("timers.empty")])
    if missing:
        lines.append(ui("timers.missing_note"))
    else:
        lines.append(ui("timers.note"))
    return (title, lines)


# ---------------------------------------------------------------------------
# 裂隙 / 突击 / 执刑官
# ---------------------------------------------------------------------------


# 遗物纪元的展示顺序（DE 的 VoidT1..T6），用于裂隙列表排序
_TIER_ORDER = {"Lith": 0, "Meso": 1, "Neo": 2, "Axi": 3, "Requiem": 4, "Omnia": 5, "Vanguard": 6}


# 裂隙/开核桃节点的敌对派系：取 DE ``solNodes`` 的 ``enemy``
# （Grineer / Corpus / Infested / Sentient / Orokin / The Murmur …）。
# 国际服官方简中**不翻译派系名**（Grineer / Corpus / Infested / Sentient /
# Corrupted 保留英文，与游戏内客户端一致）；有官方中文译名的是
# 奥罗金 / 低语者 / 合一众 / 炽蛇军 / 科腐者（均为 DE 游戏内官方文本）。
# Tenno / Duviri 不显示；Crossfire 按游戏内「多方交战」展示。
_FACTION_ZH = {
    "Orokin": "奥罗金",
    "The Murmur": "低语者",
    "Infestation": "Infested",
    "Narmer": "合一众",
    "Scaldra": "炽蛇军",
    "Techrot": "科腐者",
    "Fornax Drowners": "熔城溺亡党",
    "FORNAX DROWNERS": "熔城溺亡党",
    "Sump Dazannah": "污沼派达扎纳",
}
_FACTION_HIDE = {"", "?", "Tenno", "Duviri", "Anarch"}


def _fissure_faction(f: dict) -> str:
    """裂隙行的派系显示名（无数据/非敌对派系或未收录节点键泄露时返回空串）。"""
    raw = (f.get("enemy") or "").strip()
    if raw in _FACTION_HIDE or de_worldstate._NODE_KEY_RE.fullmatch(raw):
        return ""
    if raw.casefold() == "crossfire":
        return faction_name(raw)
    if i18n.uses_tc_pack():
        return faction_name(f.get("factionCode") or raw)
    if i18n.is_en():
        return "Infested" if raw == "Infestation" else raw
    return _FACTION_ZH.get(raw, raw)


def fmt_fissures(
    fissures: Iterable[dict],
    flt=None,
    page: int = 1,
    page_size: int = 12,
    all_rows: bool = False,
    *,
    reserved_lines: int = 0,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """虚空裂隙列表：按「纪元 → 剩余时间」排序，标题行给出排序口径。

    旧实现有两个问题：① 每行尾部跟一串 ``★``（``tierNum`` 直接当星数），
    这个「星级」既非游戏内概念也无任何含义；② 只按 activation 排序，
    玩家看不出规律。现在改成显式的「古纪→前纪→中纪→后纪→安魂→全能」，
    同纪元内按剩余时间升序（快结束的排前面）。

    ``all_rows=True``：**不翻页**，一次把全部裂隙放进同一张卡（维护者要求
    「别做翻页了，直接那几页内容都放一张截图上」）。实测同时在册约 34 条，
    远低于渲染层 90 行上限；万一超过，也只截到上限并显式说明，不静默丢内容。
    """
    flt = flt or (lambda f: True)
    now_ms = int(_now().timestamp() * 1000)
    act = [
        f
        for f in fissures
        if f.get("expiry")
        and de_worldstate._in_window(f, now_ms, "activation", "expiry")
        and flt(f)
    ]
    act.sort(key=lambda f: (_TIER_ORDER.get(f.get("tier", ""), 99), de_worldstate._ms(f["expiry"])))
    total = len(act)
    card = semantic or CardPage("fissures", "fissure", "VOID FISSURES")
    card.total = total
    S = "　"
    if all_rows:
        head = ui("fissure.title", count=total)
    else:
        pages = max(1, (total + page_size - 1) // page_size)
        page = max(1, min(page, pages))
        head = ui("fissure.paged", page=page, pages=pages, count=total)
    if not total:
        return head, [ui("fissure.empty")]
    n_hard = sum(1 for f in act if f.get("isHard"))
    n_storm = sum(1 for f in act if f.get("isStorm"))
    summ = ui("fissure.active_count", v1=total)
    if n_hard or n_storm:
        _parts = " · ".join(
            x
            for x in (
                ui("fissure.hard_count", v1=n_hard) if n_hard else "",
                ui("fissure.storm_count", v1=n_storm) if n_storm else "",
            )
            if x
        )
        summ += ui("fissure.summary_parens", parts=_parts)
    nxt = act[0]
    for f in act:
        if f.get("expiry", "") < nxt.get("expiry", ""):
            nxt = f
    nxt_mt = fissure_mission_name(nxt)
    lines = []
    sep = ui("common.label_separator")
    # 简英裂隙卡原本用全角冒号的字宽对齐数值列，图片中省略冒号。
    image_padding = "：" if i18n.current_lang() in i18n.LANGS else None
    card.kv(lines, ui("fissure.active"), summ, sep, image_padding=image_padding)
    card.kv(
        lines,
        ui("fissure.next"),
        f"{nxt.get('node') or '?'} {'' if nxt_mt == '?' else nxt_mt}{S}"
        + _left(countdown(nxt["expiry"])),
        sep,
        image_padding=image_padding,
    )
    card.section(lines, ui("fissure.list"))
    table = card.table(
        lines,
        ("chip", "mission", "node", "faction", "chip", "timer"),
        [ui(f"fissure.{key}") for key in ("tier", "mission", "node", "faction", "tags")],
    )
    notes = [ui("fissure.sort_note")]
    if all_rows:
        capacity = MAX_BODY_LINES - len(lines) - len(notes) - reserved_lines
        if total > capacity:
            capacity = max(0, capacity - 1)  # 截断说明也占一行
            notes.append(ui("fissure.limit_note", v1=total, v2=capacity))
        chunk = act[:capacity]
    else:
        chunk = act[(page - 1) * page_size : page * page_size]
    for f in chunk:
        # ★ 2026-10-11 第二步改版：单张对齐表「纪元　类型　节点　派系　标记　剩余」——
        #   纪元走芯片，派系灰字，「钢铁 / 九重天」由渲染层画成小号标记；
        #   不再用序号（序号列把折行孤字顶到序号下方），也不再用「 · 」串联。
        #   某列没有值就留空格，保证各行的列位一致。
        tier = f.get("tier", "")
        chip = f"[{tier_cn(tier)}]" if tier and tier != "?" else ""
        mtype = fissure_mission_name(f)
        if mtype == "?":
            mtype = ""
        tags = " ".join(
            t
            for t in (
                ui("fissure.hard_tag") if f.get("isHard") else "",
                ui("fissure.storm_tag") if f.get("isStorm") else "",
            )
            if t
        )
        table.append(
            lines,
            (
                chip,
                mtype,
                f.get("node") or "",
                _fissure_faction(f),
                tags,
                _left(countdown(f["expiry"])),
            ),
        )
        card.records.append(
            {
                "node": f.get("nodeKey") or f.get("node"),
                "mission": f.get("missionKey") or f.get("missionCode"),
                "tier": tier,
                "expiry": f["expiry"],
                "hard": bool(f.get("isHard")),
                "storm": bool(f.get("isStorm")),
            }
        )
    lines.extend(notes)
    return (head, lines)


_MODIFIER_CN: dict[str, str] = {}


def _sortie_modifier_cn(name: str) -> str:
    """突击/执刑官限制条件中文名（覆盖 DE sortieData 全部 30 种 modifierTypes）。

    英文模式原样返回 DE 官方英文名。
    """
    if i18n.is_en():
        return name
    if not _MODIFIER_CN:
        _MODIFIER_CN.update(
            {
                # —— 敌人强化 ——
                "Energy Reduction": "能量上限降低",
                "Augmented Enemy Armor": "敌人护甲强化",
                "Enhanced Enemy Shields": "敌人护盾强化",
                "Enhanced Enemy Health": "敌人生命提升",
                "Enhanced Enemy Armor": "敌人护甲提升",
                "Enemy Shield Drain": "敌人护盾衰减",
                "Increased Enemy Damage": "敌人伤害提升",
                "Eximus Stronghold": "卓越者据点",
                "Eximus Strongholds": "卓越者据点",
                "Enemy Physical Enhancement: Impact": "敌人物理强化：冲击",
                "Enemy Physical Enhancement: Slash": "敌人物理强化：切割",
                "Enemy Physical Enhancement: Puncture": "敌人物理强化：穿刺",
                "Enemy Elemental Enhancement: Magnetic": "敌人元素强化：磁力",
                "Enemy Elemental Enhancement: Corrosive": "敌人元素强化：腐蚀",
                "Enemy Elemental Enhancement: Viral": "敌人元素强化：病毒",
                "Enemy Elemental Enhancement: Electricity": "敌人元素强化：电击",
                "Enemy Elemental Enhancement: Radiation": "敌人元素强化：辐射",
                "Enemy Elemental Enhancement: Gas": "敌人元素强化：毒气",
                "Enemy Elemental Enhancement: Heat": "敌人元素强化：火焰",
                "Enemy Elemental Enhancement: Blast": "敌人元素强化：爆炸",
                "Enemy Elemental Enhancement: Cold": "敌人元素强化：冰冻",
                "Enemy Elemental Enhancement: Toxin": "敌人元素强化：毒素",
                # —— 武器限制 ——
                "Weapon Restriction: Pistol Only": "武器限制：仅限手枪",
                "Weapon Restriction: Shotgun Only": "武器限制：仅限霰弹枪",
                "Weapon Restriction: Sniper Only": "武器限制：仅限狙击枪",
                "Weapon Restriction: Assault Rifle Only": "武器限制：仅限突击步枪",
                "Weapon Restriction: Melee Only": "武器限制：仅限近战",
                "Weapon Restriction: Bow Only": "武器限制：仅限弓",
                # —— 环境危害 ——
                "Environmental Hazard: Radiation Pockets": "环境危害：辐射区",
                "Environmental Hazard: Electromagnetic Anomalies": "环境危害：电磁异常区",
                "Environmental Hazard: Dense Fog": "环境危害：浓雾",
                "Environmental Hazard: Fire": "环境危害：火焰",
                "Environmental Effect: Cryogenic Leakage": "环境效应：低温泄漏",
                "Environmental Effect: Extreme Cold": "环境效应：极寒",
                # —— 旧版 / 别名 ——
                "Reduced Enemy Accuracy": "敌人命中率降低",
                "Void Electricity": "虚空电击",
                "Toxic Rain": "毒素之雨",
                "Magnetic Field": "磁场",
                "Corrosive Warfare": "腐蚀战",
                "Energy Overload": "能量过载",
                "Elemental Enhancement": "元素强化",
                "Weather Control": "天气控制",
                "Night Mode": "黑暗模式",
                "Kill Steal": "击杀窃取",
                "Machine Enemies": "机械敌人",
                "Bullet Attractor": "子弹吸引",
                "Viral Storms": "病毒风暴",
                "Overcharged Defenses": "防御过载",
                "Dense Atmosphere": "稠密大气",
                "Weapon Sharing": "武器共享",
                "Permanent Double Damage": "永久双倍伤害",
                "Low Gravity": "低重力",
                "High Voltage": "高压",
            }
        )
    return _MODIFIER_CN.get(name, name)


_SORTIE_REWARD_CACHE: Optional[dict] = None


def sortie_rewards() -> dict:
    """突击奖励表（tier -> 奖励项列表），来源 core/data/de/sortie_rewards.json。"""
    global _SORTIE_REWARD_CACHE
    if _SORTIE_REWARD_CACHE is None:
        try:
            p = Path(__file__).resolve().parent / "data" / "de" / "sortie_rewards.json"
            _SORTIE_REWARD_CACHE = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _SORTIE_REWARD_CACHE = {}
    return _SORTIE_REWARD_CACHE


# DE 语言表里没给中文的通用奖励名（加成类 Store Item）
# DE Store Item 英文名 -> 官方简中名。
# 命名全部取自 DE 官方导出（ExportSortieRewards_zh / ExportResources_zh），
# 例如官方是「3 天经验值加成」而不是「经验值加成（3 天）」。
# 注意顺序：长串在前，避免短串先替换掉长串的前缀。
_REWARD_NAME_CN = {
    "Resource Drop Chance Booster Store Item": "3 天资源掉落几率加成",
    "Mod Drop Chance Booster Store Item": "3 天 Mod 掉落几率加成",
    "Resource Booster Store Item": "3 天资源数量加成",
    "Affinity Booster Store Item": "3 天经验值加成",
    "Credit Booster Store Item": "3 天现金加成",
    "Forma Blueprint": "Forma 蓝图",
    "Orokin Catalyst Blueprint": "奥罗金催化剂蓝图",
    "Orokin Reactor Blueprint": "奥罗金反应堆蓝图",
}

# 执刑官 code -> (碎片颜色, 官方物品名)。
# 官方叫**源力石**（``archoncrystalamar`` → 深红执刑官源力石）。
# ★ 2026-10-11：键是 DE 的执刑官 **code**（``SORTIE_BOSS_NIRA`` -> ``Nira``，由
#   de_worldstate.archon_code 产出、存 ``bossCode``），按 code 精确匹配 ——
#   卡面首领名已改官方简中（执刑官混沌蛇主），不再含英文名可供子串匹配。
_ARCHON_SHARD = {
    "Amar": ("红", "深红执刑官源力石"),
    "Nira": ("黄", "琥珀执刑官源力石"),
    "Boreal": ("蓝", "蔚蓝执刑官源力石"),
}
_ARCHON_SHARD_EN = {
    "Amar": ("Red", "Crimson Archon Shard"),
    "Nira": ("Yellow", "Amber Archon Shard"),
    "Boreal": ("Blue", "Azure Archon Shard"),
}


# 英文模式：Store Item 术语 -> 游戏内英文名
_REWARD_NAME_EN = {
    "Resource Drop Chance Booster Store Item": "3 Day Resource Drop Chance Booster",
    "Mod Drop Chance Booster Store Item": "3 Day Mod Drop Chance Booster",
    "Resource Booster Store Item": "3 Day Resource Booster",
    "Affinity Booster Store Item": "3 Day Affinity Booster",
    "Credit Booster Store Item": "3 Day Credit Booster",
}


def _reward_cn(name: str) -> str:
    """把奖励名里的英文 Store Item 术语替换成中文（英文模式换成游戏内英文名）。"""
    if not name:
        return name
    for en, cn in (_REWARD_NAME_EN if i18n.is_en() else _REWARD_NAME_CN).items():
        if en in name:
            return name.replace(en, cn)
    # 「2000 x Kuva」这类 WM 风格的写法也归一化一下
    m = re.match(r"^([\d,]+)\s*x\s*(.+)$", name.strip())
    if m:
        return f"{m.group(2)} ×{m.group(1)}"
    return name


# 用于突击/执刑官奖励行的中文数字（「6000 x Kuva」-> 「赤毒 ×6000」）
_RES_ALIAS = {"Kuva": "赤毒", "Endo": "内融核心", "Credits": "现金"}


# 突击奖励池（core/data/de/sortie_rewards.json 只有简中名）的英文名，键为该表的中文名
_SORTIE_REWARD_EN = {
    "阿耶檀识 Anasa 塑像": "Ayatan Anasa Sculpture",
    "内融核心捆包": "Endo",
    "赤毒": "Kuva",
    "近战裂罅 Mod": "Melee Riven Mod",
    "步枪裂罅 Mod": "Rifle Riven Mod",
    "手枪裂罅 Mod": "Pistol Riven Mod",
    "3 天经验值加成": "3 Day Affinity Booster",
    "3 天资源掉落几率加成": "3 Day Resource Drop Chance Booster",
    "3 天 Mod 掉落几率加成": "3 Day Mod Drop Chance Booster",
    "Forma": "Forma",
    "战甲特殊功能槽连接器": "Exilus Warframe Adapter",
    "奥罗金反应堆蓝图": "Orokin Reactor Blueprint",
    "奥罗金催化剂蓝图": "Orokin Catalyst Blueprint",
    "霰弹枪裂罅 Mod": "Shotgun Riven Mod",
    "Zaw 裂罅 Mod": "Zaw Riven Mod",
    "组合枪裂罅 Mod": "Kitgun Riven Mod",
    "传说核心": "Legendary Core",
}
_SORTIE_RARITY_EN = {"普通": "Common", "罕见": "Uncommon", "稀有": "Rare", "传说": "Legendary"}


def _res_name_cn(s: str) -> str:
    if i18n.is_en():
        return _reward_cn(_SORTIE_REWARD_EN.get(s, s))
    out = _reward_cn(s)
    for en, cn in _RES_ALIAS.items():
        out = out.replace(en, cn)
    return out


_SORTIE_REWARD_TC_KEYS = {
    "阿耶檀识 Anasa 塑像": "/Lotus/Language/Items/FusionTreasureFName",
    "内融核心捆包": "/Lotus/Language/Game/Marker_FusionBundle",
    "赤毒": "/Lotus/Language/Items/Kuva",
    "近战裂罅 Mod": "/Lotus/Language/Omega/OmegaMeleeMod",
    "步枪裂罅 Mod": "/Lotus/Language/Omega/OmegaRifleMod",
    "手枪裂罅 Mod": "/Lotus/Language/Omega/OmegaPistolMod",
    "3 天经验值加成": "/Lotus/Language/Items/AffinityBoosterThreeDayName",
    "3 天资源掉落几率加成": "/Lotus/Language/Items/ResourceDropChanceBoosterThreeDayName",
}


def _sortie_reward_lines(limit: int = 8) -> tuple[list[str], list[str]]:
    """突击奖励池（完成 3 个阶段后抽 1 件）→ ``(表格行, 注脚行)``。"""
    data = sortie_rewards()
    tiers = data.get("tiers") or {}
    rows = tiers.get("0") or next(iter(tiers.values()), [])
    if not rows:
        return [], []
    S = "　"
    out = [
        ui("sortie.reward_section"),
        ui("sortie.reward_columns"),
    ]
    for r in rows[:limit]:
        cnt = r.get("count") or 1
        rarity = r.get("rarity", "")
        if i18n.uses_tc_pack():
            key = _SORTIE_REWARD_TC_KEYS.get(r["name"])
            name = (
                language_term(key).text
                if key
                else official_item_display(_SORTIE_REWARD_EN.get(r["name"], ""), r["name"])
            )
            if r["name"] == "内融核心捆包":
                name = f"{cnt * 80:,} {name}"
            elif cnt > 1:
                name += f" ×{cnt}"
        else:
            name = _res_name_cn(r["name"]) + (f" ×{cnt}" if cnt and cnt > 1 else "")
            if i18n.is_en() and r["name"] == "内融核心捆包":
                # 官方英文无此捆包名；wiki Sortie 奖励表写总量「4,000 Endo」（50 包 × 每包 80）
                name = f"{cnt * 80:,} Endo"
        rarity = _rarity_display(rarity)
        out.append(f"· {name}{S}{rarity}{S}{r.get('chance', '')}%")
    notes = []
    if len(rows) > limit:
        notes.append(ui("sortie.reward_more", v1=len(rows) - limit))
    return out, notes


def fmt_sortie(sortie: Optional[dict]) -> tuple[str, list[str]]:
    """每日突击：首领 / 三阶段任务表 / 奖励池（2026-10-11 第二步改版：答案先行 + 对齐表）。"""
    title = game_label("/Lotus/Language/Menu/SortieMissionName", "每日突击", "Sortie")
    if not sortie:
        return (title, [ui("common.data_unavailable")])
    S = "　"
    lines = [
        ui("sortie.boss")
        + f"{sortie.get('boss', '?')}{S}"
        + _left(countdown(sortie.get("expiry", "")))
    ]
    rows = []
    for i, v in enumerate(sortie.get("variants", []) or [], 1):
        lim = _sortie_modifier_cn(v.get("modifier", ""))
        # 「武器限制：仅限霰弹枪」本身已带类别前缀，避免再套一层「限制：限制：」
        if i18n.is_en():
            lim = re.sub(
                r"^(?:Weapon Restriction|Enemy (?:Physical |Elemental )?Enhancement): ", "", lim
            )
        else:
            lim = re.sub(r"^(?:武器限制|敌人(?:物理|元素)?强化)：", "", lim)
        rows.append(
            f"· {i}{S}{v.get('node', '?')}{S}{mission_cn(v.get('missionType', ''))}{S}"
            f"{lim or ui('common.none')}"
        )
    if rows:
        lines += [
            ui("sortie.stages"),
            ui("sortie.columns"),
            *rows,
        ]
    rw, notes = _sortie_reward_lines()
    return (title, lines + rw + notes)


def fmt_archon(archon: Optional[dict]) -> tuple[str, list[str]]:
    """执刑官猎杀：3 阶段节点 + 敌人等级 + 限制条件 + 源力石奖励。

    ★ 2026-10-11：阶段等级取 wiki `Archon Hunt` 固定档位（130-135 / 135-140 / 145-150，
    见 de_worldstate.ARCHON_STAGE_LEVELS），不再套用节点自身的星图等级。
    第二步改版：本周首领与奖励先行，三阶段做成「阶段 / 节点 / 类型 / 等级」表。
    """
    title = game_label(
        "/Lotus/Language/WorldStateWindow/LiteSortieMissionName", "执刑官猎杀", "Archon Hunt"
    )
    if not archon:
        return (title, [ui("common.data_unavailable")])
    S = "　"
    boss = archon.get("boss", "?")
    code = archon.get("bossCode") or ""
    if i18n.uses_tc_pack():
        color_key = {"Amar": "red", "Nira": "yellow", "Boreal": "blue"}.get(code)
        color = ui(f"archon.color_{color_key}") if color_key else "?"
        shard_key = f"ArchonCrystal{code}NameNoIcon" if color_key else "ArchonCrystalName"
        shard = language_term(f"/Lotus/Language/Narmer/{shard_key}").text
    else:
        color, shard = (_ARCHON_SHARD_EN if i18n.is_en() else _ARCHON_SHARD).get(
            code, ("?", ("Archon Shard" if i18n.is_en() else "执刑官源力石"))
        )
    lines = [
        ui("archon.weekly_boss") + f"{boss}{S}" + _left(countdown(archon.get("expiry", ""))),
        ui("archon.stage_reward", shard=f"{shard}", color=f"{color}"),
    ]
    rows = []
    has_lv = any(v.get("level") for v in archon.get("variants") or [])
    has_lim = False
    for i, v in enumerate(archon.get("variants", []) or [], 1):
        lim = _sortie_modifier_cn(v.get("modifier", ""))
        has_lim = has_lim or bool(lim)
        cells = [str(i), v.get("node", "?"), mission_cn(v.get("missionType", ""))]
        if has_lv:
            cells.append(v.get("level") or "—")
        if lim:
            cells.append(ui("archon.modifier", lim=f"{lim}"))
        rows.append("· " + S.join(cells))
    if rows:
        columns = ("stage", "node", "type", "level") if has_lv else ("stage", "node", "type")
        head = [ui(f"archon.column_{column}") for column in columns]
        lines += [ui("sortie.stages"), S + S.join(head), *rows]
    lines.append(ui("archon.weekly_note"))
    if has_lv:
        lines.append(ui("archon.level_note"))
    if i18n.uses_tc_pack():
        shard_name = language_term("/Lotus/Language/Narmer/ArchonCrystalName").text
        upgraded = language_term("/Lotus/Language/Narmer/ArchonCrystalMythicName").text
        lines.append(ui("archon.upgrade_note", shard=shard_name, upgrade=upgraded))
    else:
        lines.append(
            (
                "※ Shards can be upgraded to Tau versions, used to buy Archon mods and Arcanes"
                if i18n.is_en()
                else "※ 源力石有几率升级为 Tau 强化版，用于兑换执刑官 MOD 与赋能"
            )
        )
    return (title, lines)


# ---------------------------------------------------------------------------
# 商人与兑换
# ---------------------------------------------------------------------------


def format_currency(kind: str, amount, style: str = "full") -> str:
    """正文用完整币名，窄列按语言和币种缩短单位。"""
    if style not in {"compact", "full", "alert"}:
        raise ValueError(style)
    if kind == "ducats":
        if style == "full":
            if i18n.uses_tc_pack():
                return f"{amount} {language_term('/Lotus/Language/Items/PrimeBucks').text}"
            return ui("baro.predict_ducats", amount=amount)
        return ui("currency.ducats_compact", amount=amount)
    if kind != "credits":
        raise ValueError(kind)
    try:
        credits = int(amount)
    except (TypeError, ValueError):
        return ui("baro.credits_unknown")
    if style == "full":
        return ui("reward.credits", amount=f"{credits:,}")
    spec = i18n.locale_spec()
    if spec.formatting.currency == "compact-wan":
        if credits >= 10000:
            value = f"{credits / 10000:.1f}".rstrip("0").rstrip(".")
            return ui(
                "currency.alert_wan" if style == "alert" else "currency.credits_wan_compact",
                amount=value,
            )
        return ui("reward.credits", amount=credits)
    if i18n.locale_view():
        return ui("reward.credits", amount=f"{credits:,}")
    if i18n.is_en() and credits >= 1000:
        value = f"{credits / 1000:.1f}".rstrip("0").rstrip(".")
        return ui("currency.alert_k" if style == "alert" else "currency.credits_k", amount=value)
    if credits >= 10000:
        value = f"{credits / 10000:.1f}".rstrip("0").rstrip(".")
        return ui("baro.credits_wan", value=value)
    return ui("baro.credits_exact", value=credits)


def _baro_cash(credits) -> str:
    return format_currency("credits", credits, "compact")


_BARO_GROUP_EN = {
    "武器": "Weapons",
    "MOD": "Mods",
    "外观": "Cosmetics",
    "装饰": "Decor",
    "遗物": "Relics",
    "消耗品": "Consumables",
    "礼包": "Bundles",
    "其他": "Other",
}


def _baro_group(g: str) -> str:
    """商品类别显示名（baro.py 的类别键是中文；英文模式换成英文）。"""
    if i18n.uses_tc_pack():
        category = dict(
            zip(
                _BARO_GROUP_EN,
                (
                    "weapon",
                    "mod",
                    "cosmetic",
                    "decoration",
                    "relic",
                    "consumable",
                    "bundle",
                    "other",
                ),
            )
        )
        return ui("baro.category_" + category.get(g, "other"))
    return _BARO_GROUP_EN.get(g, g) if i18n.is_en() else g


def fmt_void_trader(
    trader: Optional[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """虚空商人（当期在售）。

    排版（2026-09-18 维护者要求「借鉴别人家的设计」）：**两列**。
    每行左右各一个商品，共 6 列（名称 / 杜卡德 / 现金 ×2），交给渲染层的
    表格列对齐（_table_mode）统一列位。杜卡德用「N杜」缩写、现金用「N万现金」。

    ★ 2026-10-11 第二步改版：开头先给答案（状态 / 地点 / 离开或抵达倒计时 / 件数），
    货单加表头；颜色：名称暖白（默认）、杜卡德金色、现金青色（render 的 token 规则）。

    ★ 2026-10-16 第三版：按商品类别分组（武器 / MOD / 外观 / 装饰 / 遗物 / 消耗品 / 礼包 / 其他），
    每行两件同组商品、行首彩色类别芯片；类别由 DE 商品路径判定（core/baro.py::group_of_store）。
    """
    title = ui("baro.title")
    card = semantic or CardPage("voidtrader", "baro", "VOID TRADER")
    if not trader:
        return (title, [ui("common.data_unavailable")])
    active = trader.get("active", False)
    loc = trader.get("location", "?")
    lines = []
    if active:
        trader_name = trader.get("character", "Baro Ki'Teer")
        card.summary(lines, ui("baro.arrived", trader_name=trader_name, loc=loc))
        card.summary(lines, ui("baro.departs") + _left(countdown(trader.get("expiry", ""))))
        inv = trader.get("inventory") or []
        if not inv:
            card.summary(lines, ui("baro.stock_syncing"))
            return (title, lines)
        # ★ 2026-10-16 维护者要求「同种类的商品放一块，用异色标记，像赏金那样」：
        #   按 DE 商品路径分组（baro.group_of_store），固定组序；每组先一行彩色类别芯片
        #   （render 的 GROUP_CHIP_COLOR），下面每行两件**同组**商品，奇数组末行单件，绝不跨组拼行。
        #   ⚠ 芯片**单独占一行**、不做成每行行首的一列：实测加一列后 55 件货单表宽超过渲染层安全阀
        #   （1322），列对齐被整体放弃、长名折行；单格的芯片行只占第一列，而第一列本来就被商品名撑宽。
        from .baro import STORE_GROUP_ORDER, group_of_store

        groups: dict[str, list] = {g: [] for g in STORE_GROUP_ORDER}
        for it in inv:
            groups.setdefault(group_of_store(it.get("store") or ""), []).append(it)
        counts = " · ".join(f"{_baro_group(g)} {len(v)}" for g, v in groups.items() if v)
        card.summary(lines, ui("baro.stock_count", count=len(inv), counts=counts))

        def cells(it: dict) -> tuple[str, str, str]:
            return (
                it.get("item") or "?",
                format_currency("ducats", it.get("ducats", "?"), "compact"),
                _baro_cash(it.get("credits")),
            )

        card.section(lines, ui("baro.inventory"))
        copies = 2 if len(inv) > 1 else 1
        headers = [ui(key) for key in ("baro.product", "relic.ducats", "baro.credits")]
        table = card.table(
            lines,
            ("product", "value", "value") * copies,
            headers * copies,
            split=3 if copies == 2 else 0,
        )
        for g, items in groups.items():
            if items:
                lines.append(f"· [{_baro_group(g)}]")
            for i in range(0, len(items), 2):
                chunk = items[i : i + 2]
                table.append(lines, tuple(value for it in chunk for value in cells(it)))
                card.records.extend(
                    {
                        "item": it.get("store") or it.get("item"),
                        "group": g,
                        "ducats": it.get("ducats"),
                        "credits": it.get("credits"),
                    }
                    for it in chunk
                )
        lines.append(ui("baro.color_legend"))
    else:
        for summary in (
            ui("baro.not_arrived"),
            ui("baro.arrival_location", loc=f"{loc}"),
            ui("baro.arrives")
            + (
                _in_en(countdown(trader.get("activation", "")))
                if i18n.is_en()
                else f"剩余 {countdown(trader.get('activation', ''))}"
            ),
        ):
            card.summary(lines, summary)
    return (title, lines)


def fmt_baro_predict(
    rows: list[dict],
    next_est: str = "",
    visits: int = 0,
    last: str = "",
    names_zh: Optional[dict] = None,
    snapshot: str = "",
    missed: int = 0,
) -> tuple[str, list[str]]:
    """奸商下期库存「预测」（**统计推测，非官方**）。

    ★ 2026-10-11：卡面注明**历史快照日期**与快照后未入库的到访次数（静默次数已同步加上）。
    ★ 2026-10-11 第二步改版：开头先给「下次 / 上次到访 + 样本」，候选做成
    「[大类] 名称　杜卡德」+ 缩进依据行（成对并入同一条斑马纹），注脚压到 2 条。

    汉化：物品名走 DE 官方双语词表（`core/data/baro_names_zh.json`），
    词表里确实没有的才回落英文原名；大类（MOD/武器/装饰…）全中文，渲染层做成配色芯片。

    口径（卡上也写）：`回归度 = 已静默次数 ÷ 该物品历史平均上架间隔`，
    越接近 1 越「该回来了」；静默超过历史最大间隔 2 倍的已剔除（那多半是停售）。
    """
    if not rows:
        return (
            ui("baro.predict_title"),
            [
                ui("baro.predict_unavailable"),
                ui("baro.predict_refresh_hint"),
            ],
        )
    zh = names_zh or {}
    S = "　"

    def nm(r: dict) -> str:
        if i18n.uses_tc_pack():
            english = r["name"]
            return official_item_display(
                english, zh.get(english) or r.get("name_cn") or "", official_en=english
            )
        if i18n.is_en():
            return r["name"]
        return zh.get(r["name"]) or r.get("name_cn") or r["name"]

    lines: list[str] = []
    if next_est:
        lines.append(ui("baro.predict_next_visit", date=next_est))
    head = []
    if last:
        head.append(ui("baro.predict_last", date=last))
    if visits:
        head.append(ui("baro.predict_sample", visits=visits))
    if head:
        lines.append(ui("baro.predict_history", summary=" ｜ ".join(head)))
    lines.append(ui("baro.predict_candidates"))
    for r in rows:
        grp = _baro_group(r.get("group") or "其他")
        cost = format_currency("ducats", r["ducats"]) if r.get("ducats") else "—"
        lines.append(f"· [{grp}]{S}⟦w⟧{nm(r)}⟦/w⟧{S}{cost}")
        lines.append(
            ui(
                "baro.predict_row_compact",
                last=r["last"],
                silent=r["silent"],
                gap=r["gap"],
                score=r["score"],
            )
        )
    lines.append(ui("baro.predict_compact_note"))
    if snapshot:
        tail = ui("baro.predict_missed_tail", missed=missed) if missed else ""
        lines.append(ui("baro.predict_snapshot", snapshot=snapshot, tail=tail))
    return (ui("baro.predict_title_est"), lines)


def _deal_stock(d: dict) -> str:
    """每日特惠库存：剩余量 / 总量（DE 下发 AmountTotal 与 AmountSold）。

    ★ 2026-10-11：旧写法只印总量「库存200」，看不出还剩多少（已售字段一直有，没用上）。
    """
    total, sold = d.get("total"), d.get("sold")
    try:
        return ui(
            "deals.stock", value_1=f"{max(0, int(total) - int(sold or 0))}", value_2=f"{int(total)}"
        )
    except (TypeError, ValueError):
        return ui("deals.stock_total", value_1=f"{(total if total is not None else '?')}")


def fmt_daily_deals(deals: Iterable[dict]) -> tuple[str, list[str]]:
    """每日特惠：答案先行（件数）+ 「商品 / 折后 / 原价 / 余量」表，倒计时右对齐。"""
    ds = list(deals or [])
    title = ui("deals.title")
    if not ds:
        return (title, [ui("deals.empty")])
    lines = [
        ui("deals.count", count=f"{len(ds)}"),
        ui("deals.section"),
        ui("deals.columns"),
    ]
    for d in ds:
        lines.append(
            ui(
                "deals.row",
                item=f"{d.get('item', '?')}",
                sale_price=f"{d.get('salePrice', '?')}",
                original_price=f"{d.get('originalPrice', '?')}",
                value_4=f"{_deal_stock(d)}",
            )
            + _left(countdown(d.get("expiry", ""), "compact"))
        )
    return (title, lines)


def fmt_morning_digest(data: dict, day: str, now: datetime) -> tuple[str, list[str]]:
    """复用常用卡片的摘要，单项异常留在注脚。"""
    lines = []
    missing = []
    deadlines = []

    def section_failed(title, exc):
        logger.warning("[warframe] 群早报栏目 %s 格式化失败：%s", title, exc)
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
            due.append((end, title, expiry))
    if due:
        lines.append(ui("digest.due_soon"))
        lines.extend(
            f"· {title}　{_left(countdown(expiry))} ({format_time(expiry)})"
            for _, title, expiry in sorted(due)[:12]
        )
    if missing:
        lines.append(ui("digest.unavailable") + " / ".join(missing))
    return ui("digest.title", day=f"{day}"), lines


def fmt_steel_path(sp: Optional[dict]) -> tuple[str, list[str]]:
    if not sp:
        return (
            ui("steel_path.title"),
            [
                ui("steel_path.unavailable"),
                ui("steel_path.fissure_tip"),
            ],
        )
    lines = []
    if sp.get("currentReward"):
        lines.append(
            ui(
                "steel_path.reward_line",
                reward=sp["currentReward"],
                remaining=sp.get("remaining", "?"),
            )
        )
    inc = sp.get("incursions") or []
    for i, it in enumerate(inc[:8], 1):
        lines.append(f"{i}. {it.get('node', '?')} · {mission_cn(it.get('missionType', ''))}")
    return (
        ui("steel_path.rotation_title"),
        lines or [ui("steel_path.no_incursions")],
    )


# ---------------------------------------------------------------------------
# 警报 / 入侵 / 仲裁 / 赤毒 / 新闻 / 电波
# ---------------------------------------------------------------------------


_STEEL_SHOP_CACHE: Optional[dict] = None
_PALLADINO_SHOP_CACHE: Optional[dict] = None


def steel_shop() -> dict:
    """钢铁精华兑换表（core/data/de/steel_shop.json）。"""
    global _STEEL_SHOP_CACHE
    if _STEEL_SHOP_CACHE is None:
        try:
            p = Path(__file__).resolve().parent / "data" / "de" / "steel_shop.json"
            _STEEL_SHOP_CACHE = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _STEEL_SHOP_CACHE = {}
    return _STEEL_SHOP_CACHE


def palladino_shop() -> dict:
    """Palladino 裂罅碎块兑换表（core/data/de/palladino_shop.json）。"""
    global _PALLADINO_SHOP_CACHE
    if _PALLADINO_SHOP_CACHE is None:
        try:
            p = Path(__file__).resolve().parent / "data" / "de" / "palladino_shop.json"
            _PALLADINO_SHOP_CACHE = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _PALLADINO_SHOP_CACHE = {}
    return _PALLADINO_SHOP_CACHE


def utc_today() -> str:
    """今天的 UTC 日期（YYYY-MM-DD）——日历推送与卡面同钟（formatters._now）。"""
    return _now().astimezone(timezone.utc).date().isoformat()


def rotation_window(data: dict, default_hours: int = 168) -> tuple[int, Optional[str]]:
    """轮换数据（rotations.json 单项）的**窗口序号**与下次换轮 ISO。

    ★ C4（2026-10-03）：push 的换轮点检测与卡面（rotations.py::_rotation_lines）
    同一套锚点算法 —— epoch 起算 floor((now-epoch)/period)。返回
    (passed, next_iso)；数据缺失 (0, None)。内容映射（anchor_week/anchor_idx
    取模）由调用方按各自模式做。
    """
    try:
        epoch = datetime.fromisoformat(data.get("epoch") or "")
        hours = data.get("period_hours", default_hours)
        if isinstance(hours, bool) or not isinstance(hours, (str, int)) or int(hours) <= 0:
            return 0, None
        period = timedelta(hours=int(hours))
        passed = (_now() - epoch) // period
        nxt = (epoch + (passed + 1) * period).isoformat()
    except (AttributeError, TypeError, ValueError, OverflowError):
        return 0, None
    return passed, nxt


def weekly_reset_info(data: dict) -> tuple[int, Optional[str]]:
    """通用「周一 00:00 UTC」周周期号与下次重置 ISO；数据缺失 (0, None)。

    ★ 2026-10-03（A3）：碎银兑换（Palladino）用 —— 其库存常驻、**无轮换**，
    只有每周限购在周一重置；卡面倒计时与「蹲 碎银兑换」换周检测**同源此处**。
    """
    return rotation_window(data.get("rotation") if isinstance(data, dict) else {})


def steel_rotation_index(data: dict) -> tuple[int, Optional[str]]:
    """钢精兑换当前轮换序号（0 基）与下次轮换时间 ISO；数据缺失 (0, None)。

    ★ 2026-10-03（A2）：push 的「换轮点检测」与卡面推算**同源此处** ——
    别再写第二份推算。轮换锚点见 data["rotation"]（每周一 00:00 UTC）。
    """
    weekly = data.get("weekly") or []
    if not weekly:
        return 0, None
    rot = data.get("rotation") or {}
    try:
        epoch = datetime.fromisoformat(rot.get("epoch") or data.get("weekly_epoch", ""))
        hours = int(rot.get("period_hours") or data.get("weekly_period_hours") or 168)
        base = int(rot.get("index_at_epoch", 0))
        # 用 floor 除法保证 epoch 之前/之后都能得到非负的周期数
        n = int((_now() - epoch).total_seconds() // 3600 // max(1, hours))
        idx = (base + n) % len(weekly)
        nxt_reset = (epoch + timedelta(hours=(n + 1) * hours)).isoformat()
    except Exception:  # noqa: BLE001
        return 0, None
    return idx, nxt_reset


# 钢精 / 碎银兑换表（core/data/de/*.json）只有简中名；英文模式按中文原名查此表，
# 查不到就原样显示（不猜）。英文名取自 DE languages_en 与 wiki。
_SHOP_NAME_EN = {
    "裂罅破解器（每周限购 1）": "Veiled Riven Cipher (1 per week)",
    "主武器赋能适配器": "Primary Arcane Adapter",
    "副武器赋能适配器": "Secondary Arcane Adapter",
    "架式 Forma 蓝图": "Stance Forma Blueprint",
    "10,000 赤毒（每周限购 25）": "10,000 Kuva (25 per week)",
    "遗物组合包 · 3 个随机遗物（每周限购 25）": "Relic Pack (3x Void Relics) (25 per week)",
    "比沙莫护肩套装（Bishamo Pauldrons）": "Bishamo Pauldrons Blueprint Set",
    "比沙莫胸甲套装（Bishamo Cuirass）": "Bishamo Cuirass Blueprint Set",
    "比沙莫头盔套装（Bishamo Helmet）": "Bishamo Helmet Blueprint Set",
    "比沙莫护胫套装（Bishamo Greaves）": "Bishamo Greaves Blueprint Set",
    "三轨幻纹": "Trio Orbit Ephemera",
    "颅骨幻纹（Crania Ephemera）": "Crania Ephemera",
    "制衡": "Counterbalance",
    "Teshin 摇头娃娃": "Noggle Statue - Teshin",
    "奥罗金茶具": "Orokin Tea Set",
    "Gauss 战斗姿态浮印": "Gauss in Action Glyph",
    "Grendel 战斗姿态浮印": "Grendel in Action Glyph",
    "Protea 战斗姿态浮印": "Protea In Action Glyph",
    "Xaku 战斗姿态浮印": "Xaku in Action Glyph",
    "《老师》地球场景": "The Teacher Earth Scene",
    "《老师》道场场景": "The Teacher Dojo Scene",
    "《老师》反应堆场景": "The Teacher Reactor Scene",
    "《老师》飞船场景": "The Teacher Ship Scene",
    "《老师》曲目": "The Teacher",  # /Lotus/Language/OldPeace/TheTeacherSongName
    "Umbra Forma 蓝图": "Umbra Forma Blueprint",
    "50,000 赤毒": "50,000 Kuva",
    "组合枪裂罅 Mod": "Kitgun Riven Mod",
    "3 × Forma": "3 × Forma",
    "Zaw 裂罅 Mod": "Zaw Riven Mod",
    "30,000 内融核心": "30,000 Endo",
    "步枪裂罅 Mod": "Rifle Riven Mod",
    "霰弹枪裂罅 Mod": "Shotgun Riven Mod",
    "150,000 现金": "150,000 Credits",
    "6,000 内融核心": "6,000 Endo",
    "35,000 赤毒": "35,000 Kuva",
    "安魂遗物 I": "Requiem I Relic",
    "安魂遗物 II": "Requiem II Relic",
    "安魂遗物 III": "Requiem III Relic",
    "安魂遗物 IV": "Requiem IV Relic",
    "安魂通牒": "Requiem Ultimatum",
    "裂罅 Mod": "Riven Mod",
    "裂罅转化器": "Riven Transmuter",
    "裂罅破解器": "Veiled Riven Cipher",
    "钢铁守望场景": "Iron Wake Scene",
    "Rell 的 Donda": "Rell's Donda",
    "Rell 的愤怒表情卡牌": "Rell's Anger Emotile",
    "Rell 的焦虑表情卡牌": "Rell's Anxiety Emotile",
    "Rell 的无聊表情卡牌": "Rell's Boredom Emotile",
    "Rell 的困惑表情卡牌": "Rell's Confusion Emotile",
    "Rell 的厌恶表情卡牌": "Rell's Disgust Emotile",
    "Rell 的尴尬表情卡牌": "Rell's Embarrassment Emotile",
    "Rell 的兴奋表情卡牌": "Rell's Excitement Emotile",
    "Rell 的疲惫表情卡牌": "Rell's Fatigue Emotile",
    "Rell 的恐惧表情卡牌": "Rell's Fear Emotile",
    "Rell 的快乐表情卡牌": "Rell's Happiness Emotile",
    "Rell 的饥饿表情卡牌": "Rell's Hunger Emotile",
    "Rell 的任性表情卡牌": "Rell's Petulance Emotile",
    "Rell 的自豪表情卡牌": "Rell's Pride Emotile",
    "Rell 的悲伤表情卡牌": "Rell's Sadness Emotile",
    "Rell 的害羞表情卡牌": "Rell's Shyness Emotile",
    "Rell 的惊讶表情卡牌": "Rell's Surprise Emotile",
}

_STEEL_GROUP_EN = {
    "强化与资源": "Upgrades & Resources",
    "护甲与幻纹": "Armor & Ephemera",
    "模组与装饰": "Mods & Decor",
    "战甲战斗姿态浮印": "Warframe Action Glyphs",
    "《老师》摄影棚系列": "The Teacher Photobooth Series",
}


_STEEL_GROUP_IDS = {
    "Upgrades & Resources": "upgrades",
    "Armor & Ephemera": "armor",
    "Mods & Decor": "decor",
    "Warframe Action Glyphs": "glyphs",
    "The Teacher Photobooth Series": "capture",
}


def _shop_name(name: str) -> str:
    english = _SHOP_NAME_EN.get(name, name)
    if not i18n.uses_tc_pack():
        return english if i18n.is_en() else name
    match = re.search(r" \((\d+) per week\)$", english)
    base = english[: match.start()] if match else english
    amount = re.match(r"^([\d,]+) (Kuva|Endo|Credits)$", base)
    if match_relic := re.fullmatch(r"Requiem ([IV]+) Relic", base):
        label = relic_asset_name("Requiem", match_relic[1])
    elif amount:
        key = {
            "Endo": "/Lotus/Language/Game/Marker_FusionBundle",
            "Kuva": "/Lotus/Language/Items/Kuva",
            "Credits": "/Lotus/Language/CompanionApp/Credits",
        }[amount[2]]
        label = f"{amount[1]} {language_term(key, official_en=amount[2]).display()}"
    elif base == "Counterbalance":
        label = language_term(
            "/Lotus/Language/Mods/WeaponRecoilShotgunMod", official_en=base
        ).display()
    else:
        official_en = base if name in _SHOP_NAME_EN else ""
        label = term(
            "asset:shop/item/" + base.casefold(), "name", official_en=official_en
        ).display()
    if base == "The Teacher":
        label = ui("steel_shop.teacher_track", name=label)
    if match:
        label += ui("steel_shop.item_limit", count=match[1])
    return label


def _steel_rotation(data: dict) -> tuple[list[str], Optional[str], int]:
    """推算本周/下周轮换商品。

    轮换锚点写在 data["rotation"]：epoch 时刻生效的是 index_at_epoch 号条目，
    之后每 period_hours 小时整体前移一格（官方「左移」顺序）。
    返回 (预览行列表, 下次轮换时间 ISO, 轮次序号 1..N)。

    Args:
        data: steel_shop.json 内容。

    Returns:
        (lines, next_reset_iso, cycle_no)；数据缺失时 lines 为空。
    """
    weekly = data.get("weekly") or []
    if not weekly:
        return [], None, 0
    idx, nxt_reset = steel_rotation_index(data)
    cur = weekly[idx]
    nxt = weekly[(idx + 1) % len(weekly)]
    if i18n.uses_tc_pack():
        lines = [
            ui(
                "steel_shop.current",
                name=_shop_name(cur["name"]),
                cost=cur["cost"],
                week=idx + 1,
                weeks=len(weekly),
            ),
            ui("steel_shop.next", name=_shop_name(nxt["name"]), cost=nxt["cost"]),
        ]
        if nxt_reset:
            lines[1] += ui("steel_shop.rotation", remaining=_in_en(countdown(nxt_reset)))
        return lines, nxt_reset, idx + 1
    lines = [
        (
            f"◆ This week's rotation: {_shop_name(cur['name'])} ({cur['cost']} Essence)"
            f" ｜ Week {idx + 1}/{len(weekly)} · limit 1 per week"
            if i18n.is_en()
            else f"◆ 本周轮换：{cur['name']}（{cur['cost']} 精华）｜第 {idx + 1}/{len(weekly)} 周 · 每周限购 1 次"
        ),
    ]
    if nxt_reset:
        lines.append(
            (
                f"◆ Next week's rotation: {_shop_name(nxt['name'])} ({nxt['cost']} Essence)"
                f" ｜ Rotation {_in_en(countdown(nxt_reset))}"
                if i18n.is_en()
                else f"◆ 下周轮换：{nxt['name']}（{nxt['cost']} 精华）｜距轮换 剩余 {countdown(nxt_reset)}"
            )
        )
    else:
        lines.append(
            (
                f"◆ Next week's rotation: {_shop_name(nxt['name'])} ({nxt['cost']} Essence)"
                if i18n.is_en()
                else f"◆ 下周轮换：{nxt['name']}（{nxt['cost']} 精华）"
            )
        )
    return lines, nxt_reset, idx + 1


def fmt_steel_essence_shop() -> tuple[str, list[str]]:
    """钢铁之路 → 钢铁精华兑换（Teshin 荣誉商店）。

    常驻商品按 json 里的 `group` 字段分组展示；每周轮换按官方 8 周循环推算，
    轮换时刻与执刑官猎杀同步（周一 00:00 UTC）。

    Returns:
        (标题, 正文行列表)。
    """
    data = steel_shop()
    if not data:
        return (
            ui("steel_shop.title"),
            [ui("steel_shop.missing")],
        )
    weekly = data.get("weekly") or []
    evergreen = data.get("evergreen") or []

    lines: list[str] = []
    rot_lines, _, _ = _steel_rotation(data)
    lines.extend(rot_lines)

    lines.append(ui("steel_shop.stock", v1=len(evergreen)))
    last_group = None
    for it in evergreen:
        grp = it.get("group")
        # 分组标题只在切换分组时输出，避免同一分类反复出现
        if grp and grp != last_group:
            english = _STEEL_GROUP_EN.get(grp, grp)
            code = _STEEL_GROUP_IDS.get(english)
            group_label = (
                ui("steel_shop.group_" + code)
                if i18n.uses_tc_pack() and code
                else english
                if i18n.is_en()
                else grp
            )
            lines.append(f"◆ {group_label}")
            last_group = grp
        elif last_group is None and not any(ln.startswith("· ") for ln in lines[-1:]):
            lines.append(ui("steel_shop.items"))
            last_group = ""
        lines.append(
            (
                f"· {_shop_name(it['name'])}　{it['cost']} Essence"
                if i18n.is_en()
                else f"· {it['name']}　{it['cost']} 精华"
            )
            if not i18n.uses_tc_pack()
            else ui("steel_shop.item", name=_shop_name(it["name"]), cost=it["cost"])
        )

    total_all = sum(int(i.get("cost", 0)) for i in evergreen) + sum(
        int(w.get("cost", 0)) for w in weekly
    )
    lines.append(ui("steel_shop.source_note"))
    lines.append(ui("steel_shop.total", v1=total_all))
    return (ui("steel_shop.title"), lines)


def fmt_sliver_shop() -> tuple[str, list[str]]:
    """碎银兑换 = Palladino 裂罅碎块商店（地球「钢铁守望」）。

    ★ 2026-10-03 取证：全表**常驻、无轮换库存**；每项有每周限购，
    **周一 00:00 UTC 重置**（wiki 原文 Purchase limits reset on Monday
    00:00 UTC）。数据 core/data/de/palladino_shop.json，中文名 DE 官方。
    """
    data = palladino_shop()
    if not data:
        return (
            ui("sliver_shop.title"),
            [ui("sliver_shop.missing")],
        )
    items = data.get("evergreen") or []
    _n, nxt = weekly_reset_info(data)
    S = "　"
    lines: list[str] = []
    if nxt:
        lines.append(
            ui("sliver_shop.reset", remaining=_in_en(countdown(nxt)))
            if i18n.uses_tc_pack()
            else (
                f"◆ Limits reset: Mon 00:00 UTC ｜ Reset {_in_en(countdown(nxt))}"
                if i18n.is_en()
                else f"◆ 限购重置：周一 00:00 UTC｜距重置 剩余 {countdown(nxt)}"
            )
        )
    lines.append(ui("sliver_shop.stock", v1=len(items)))
    lines += [
        ui("sliver_shop.list"),
        ui("sliver_shop.columns"),
    ]
    for it in items:
        lim = it.get("limit")
        lines.append(
            ui("sliver_shop.item", name=_shop_name(it["name"]), cost=it["cost"], limit=lim or "—")
            if i18n.uses_tc_pack()
            else (
                f"· {_shop_name(it['name'])}{S}{it['cost']} Slivers{S}{lim if lim else '—'}"
                if i18n.is_en()
                else f"· {it['name']}{S}{it['cost']} 碎块{S}{lim if lim else '—'}"
            )
        )
    lines.append(ui("sliver_shop.source_note"))
    return (
        ui("sliver_shop.title"),
        lines,
    )


def alert_reward_labels(reward: dict) -> list[str]:
    names = (
        reward.get("item_names")
        or (de_worldstate.tc_alert_rewards(reward) if i18n.uses_tc_pack() else [])
        or ([reward["item"]] if reward.get("item") else [])
    )
    amount = reward.get("credits")
    if not amount:
        return names
    return [*names, format_currency("credits", amount, "alert")]


def fmt_alerts(alerts: Iterable[dict]) -> tuple[str, list[str]]:
    """警报卡（★ C3 2026-10-03：奖励不再「?」——解析补全 + 路径换中文名）。

    ★ 2026-10-11 第二步改版：开头给数量与最近到期；列表是「节点 / 类型 / 等级 / 奖励」表，
    倒计时右对齐；各条的警报名完全相同时（如全是「Tenno 联合警报」）不再每行重复，
    挪进摘要。
    """
    S = "　"
    recs = []
    for a in alerts or []:
        if not a.get("active", True):
            continue
        mission = a.get("mission", {}) or {}
        rewards = mission.get("reward", {}) or {}
        items = ui("common.list_separator").join(alert_reward_labels(rewards))
        lv = (
            ui("alerts.level_range", v1=mission["min_level"], v2=mission["max_level"])
            if mission.get("min_level") and mission.get("max_level")
            else ""
        )
        recs.append(
            (
                mission.get("desc") or "",
                mission.get("node", "?"),
                mission_cn(mission.get("type", "")),
                lv,
                items or "?",
                a.get("expiry", ""),
            )
        )
    title = ui("alerts.title")
    if not recs:
        return (
            title,
            [ui("alerts.empty")],
        )
    descs = {r[0] for r in recs}
    same_desc = len(descs) == 1 and next(iter(descs)) != ""
    summ = ui("alerts.count", count=f"{len(recs)}") + (
        ui("alerts.summary_detail", value_1=f"{next(iter(descs))}") if same_desc else ""
    )
    soon = min(recs, key=lambda r: r[5] or "9999")
    lines = [
        ui("alerts.active", summ=f"{summ}"),
        ui("alerts.next") + f"{soon[1]}{S}" + _left(countdown(soon[5])),
        ui("alerts.list"),
    ]
    head = [
        ui(key)
        for key in ("fissure.node", "fissure.mission", "alerts.level_column", "relic.reward")
    ]
    if not same_desc:
        head.insert(0, ui("alerts.kind_column"))
    lines.append(S + S.join(head))
    for desc, node, mt, lv, items, exp in recs:
        cells = ([desc] if not same_desc else []) + [node, mt, lv, items]
        lines.append("· " + S.join(cells) + S + _left(countdown(exp)))
    return (title, lines)


def _fac(side: dict) -> str:
    """派系显示名：有原始代码时回落到官方英文名。

    ★ 2026-10-11：Infestation 统一显示为 **Infested**（与裂隙 `_FACTION_ZH`、
    仲裁 `arbi._FACTION_FIX` 同一口径；官方 Faction 表的 Infestation 只在这里换显示词，
    `faction_name()` 的返回值不动）。
    """
    code = side.get("faction_code") or ""
    if i18n.uses_tc_pack():
        return faction_name(code or side.get("faction", ""))
    name = faction_name(code) if code else side.get("faction", "?")
    return "Infested" if name == "Infestation" else name


def fmt_invasions(
    invasions: Iterable[dict],
    page: int = 1,
    page_size: int = 6,
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """入侵：节点 + 双方阵营/奖励 + 双方占比，支持翻页。

    占比与游戏内一致：``攻击方 = (Goal + Count) / (2·Goal)``，防御方为补数；
    Infested 入侵另算（起点 100%，见 de_worldstate._parse_invasions）。
    旧实现只给 ``Count/Goal``，负数被夹成 0%，于是「48% vs 52%」显示成
    「攻击方 0%（被反推 4%）」，与客户端对不上。

    Args:
        invasions: 解析后的入侵列表。
        page: 页码，从 1 开始。
        page_size: 每页场数（一场占 3~4 行，默认 6 场）。
    """
    live = [i for i in (invasions or []) if not i.get("completed")]
    total = len(live)
    title = ui("invasions.title")
    if not total:
        return (title, [ui("invasions.empty")])
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
        if pages > 1:
            semantic.page_line = 0
    chunk = live[(page - 1) * page_size : page * page_size]
    lines = [
        ui("invasions.count", total=f"{total}")
        + (
            ui("invasions.pagination", page=f"{page}", pages=f"{pages}", count=f"{len(chunk)}")
            if pages > 1
            else ""
        )
    ]
    if semantic:
        semantic.summary(lines, lines.pop())
    for inv in chunk:
        at = inv.get("attacker", {}) or {}
        vs = inv.get("defender", {}) or {}
        at_fac = _fac(at)
        vs_fac = _fac(vs)
        at_pct = inv.get("attacker_pct", inv.get("completion"))
        lines.append(
            ui(
                "invasions.matchup",
                node=f"{inv.get('node', '?')}",
                at_fac=f"{at_fac}",
                vs_fac=f"{vs_fac}",
            )
        )
        if at_pct is not None:
            vs_pct = inv.get("defender_pct", 100 - at_pct)
            if at_pct == vs_pct:
                lines.append(f"· {at_fac} {at_pct:.0f}% = {vs_pct:.0f}% {vs_fac}")
            else:
                lines.append(
                    ui(
                        "invasions.progress",
                        at_fac=at_fac,
                        at_pct=f"{at_pct:.0f}",
                        vs_pct=f"{vs_pct:.0f}",
                        vs_fac=vs_fac,
                        lead=at_fac if at_pct > vs_pct else vs_fac,
                    )
                )
        at_items = at.get("items") or []
        vs_items = vs.get("items") or []
        if at_items:
            lines.append(
                ui(
                    "invasions.assist",
                    faction=at_fac,
                    rewards=ui("common.list_separator").join(at_items),
                )
            )
        if vs_items:
            lines.append(
                ui(
                    "invasions.assist",
                    faction=vs_fac,
                    rewards=ui("common.list_separator").join(vs_items),
                )
            )
        if not at_items and not vs_items:
            lines.append(ui("invasions.no_rewards"))
    lines.append(ui("invasions.progress_note"))
    if any(i.get("vsInfestation") for i in chunk):
        lines.append(
            ui(
                "invasions.infestation_note",
                faction=faction_name("FC_INFESTATION") if i18n.uses_tc_pack() else "Infested",
            )
        )
    synth = sorted({n for inv in chunk for n in (inv.get("synthetic") or [])})
    if synth:
        # 「官方没有的写法 ≠ 不存在的东西」：DE 只给基名（没有「…Blueprint」词条）时
        # 按官方基名 + 「蓝图」合成，但必须自曝，不能冒充游戏内原文。
        lines.append(ui("invasions.synth_note", names=ui("common.list_separator").join(synth)))
    return (title, lines)


_DT_TAG = re.compile(r"<DT_[A-Z]+>")


def _nw_desc(desc: str, required) -> str:
    """电波任务描述：替换 |COUNT| 占位符 + 去掉 <DT_XXX> 标记。

    DE 语言表里描述是模板串，例：
      「使用<DT_FIRE>火焰伤害击杀 |COUNT| 名敌人」-> 「使用火焰伤害击杀 150 名敌人」
    """
    if not desc:
        return ""
    out = _DT_TAG.sub("", desc).strip()
    if "|COUNT|" in out:
        out = out.replace("|COUNT|", str(required) if required else "N")
    return out


def fmt_nightwave(nw: Optional[dict]) -> tuple[str, list[str]]:
    """午夜电波：本季摘要 + 每日 / 每周挑战（挑战行 + 缩进的任务描述并成一条）。

    ★ 2026-10-11 第二步改版：不再每行重复「[每日]」标签（分区标题已写明）；
    精英挑战用「精英」芯片；声望、倒计时分列。
    """
    title = game_label("/Lotus/Language/Locations/Nightwave", "午夜电波", "Nightwave")
    if not nw:
        return (title, [ui("common.data_unavailable")])
    S = "　"
    season = nw.get("season")
    lines: list[str] = []
    daily = [c for c in (nw.get("activeChallenges") or []) if c.get("isDaily")]
    weekly = [c for c in (nw.get("activeChallenges") or []) if not c.get("isDaily")]
    if season:
        lines.append(
            ui("nightwave.season", season=f"{season}")
            + (S + _left(countdown(nw.get("expiry", ""))) if nw.get("expiry") else "")
        )
    notes = []
    for group, tag in ((daily, ui("nightwave.daily")), (weekly, ui("nightwave.weekly"))):
        if not group:
            continue
        lines.append(ui("nightwave.challenge_count", tag=f"{tag}", count=f"{len(group)}"))
        for ch in group[:8]:
            ch_title = ch.get("title", "") or ui("nightwave.challenge", tag=f"{tag}")
            standing = ch.get("standing")
            st = ui("nightwave.standing", standing=f"{standing}") if standing else ""
            elite = ui("nightwave.elite") if ch.get("isElite") else ""
            lines.append(
                f"· {ch_title}{S}{st}{S}{elite}{S}" + _left(countdown(ch.get("expiry", "")))
            )
            desc = _nw_desc(ch.get("desc") or "", ch.get("required"))
            if desc:
                lines.append(f"{S}{desc}")
        if len(group) > 8:
            notes.append(ui("nightwave.more", tag=f"{tag}", value_2=f"{len(group) - 8}"))
    if not daily and not weekly:
        lines.append(ui("nightwave.empty"))
    lines += notes
    lines.append(ui("nightwave.standing_note"))
    return (title, lines)


def _clean_url(url: str) -> str:
    """去掉 utm 追踪参数，缩短新闻链接。"""
    return re.sub(r"[?&]utm_[a-z]+=[^&]*", "", url or "").rstrip("?&")


def _source_language_line(lang: str) -> str:
    language = ui("language.name.en") if lang == "en" else ui("news.unknown_language")
    return ui("news.source_language", language=language)


def fmt_news(
    news: Iterable[dict], limit: int = 6, *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """最近新闻。优先官方公告（community=False），社区贴只占补充位。

    中文来源：DE 在 Events.Messages 里直接下发 ``zh`` 全句，所以这里已经是官方简中，
    不再走英文兜底（旧实现取 ``en``，于是西语/波兰语的论坛贴也被当成新闻）。
    ★ 2026-10-11 第二步改版：标题一行、链接缩进成从属行（并入同一条斑马纹）。
    """
    items = [n for n in (news or []) if (n.get("message") or "").strip()]
    official = [n for n in items if not n.get("community")]
    community = [n for n in items if n.get("community")]
    picked = (official + community)[:limit]
    title = ui("news.title")
    if not picked:
        return (title, [ui("news.empty")])
    lines = [
        ui("news.count", count=len(picked)),
        ui("news.list"),
    ]
    for n in picked:
        msg = (n.get("message") or "").strip()
        link = _clean_url(n.get("link", ""))
        tag = "" if not n.get("community") else ui("news.community")
        lines.append(f"· ⟦w⟧{tag}{msg}⟦/w⟧")
        if i18n.uses_tc_pack():
            language = n.get("message_language") or "unknown"
            if language != "tc":
                lines.append(_source_language_line(language))
            if semantic is not None:
                semantic.records.append(
                    {
                        "field": "message",
                        "text": msg,
                        "source": n.get("message_source"),
                        "language": language,
                        "url": link,
                        "date": n.get("date"),
                    }
                )
        if link:
            lines.append(f"　⟦u⟧{re.sub(r'^https?://', '', link)}⟦/u⟧")
    return (title, lines)


# ---------------------------------------------------------------------------
# 赏金 / 结合目标 / 建造进度 / 深层科研
# ---------------------------------------------------------------------------

SYNDICATE_BOUNTY = {
    "Ostrons": "希图斯（地球）",
    "Solaris United": "奥布山谷（金星）",
    "Entrati": "英择谛（魔胎之境）",
    "The Hex": "六人组（1999）",
    "EntratiLab": "解剖圣所（实验室）",
    "HexCity": "霍瓦尼亚（1999）",
    "Holdfasts": "羽化之穹（扎里曼）",
    "TauFornax": "熔城（熔城联盟）",
}

_SYNDICATE_BOUNTY_EN = {
    "Ostrons": "Cetus (Earth)",
    "Solaris United": "Fortuna (Venus)",
    "Entrati": "Necralisk (Cambion Drift)",
    "The Hex": "The Hex (1999)",
    "EntratiLab": "Sanctum Anatomica (Lab)",
    "HexCity": "Höllvania (1999)",
    "Holdfasts": "Chrysalith (Zariman)",
    "TauFornax": "Fornax (Fornax Alliance)",
}


_BOUNTY_LOCATIONS = {
    "Ostrons": ("/Lotus/Language/Locations/CetusHub", "/Lotus/Language/Locations/Earth"),
    "Solaris United": (
        "/Lotus/Language/Locations/SolarisUnitedHub",
        "/Lotus/Language/Locations/Venus",
    ),
    "Entrati": (
        "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosHubName",
        "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosName",
    ),
    "The Hex": (
        "/Lotus/Language/1999/MessengerHexName",
        "/Lotus/Language/1999/HexSyndicateCategoryName",
    ),
    "EntratiLab": (
        "/Lotus/Language/Entrati/SolarMapEntratiLabsShortcut",
        "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosName",
    ),
    "HexCity": (
        "/Lotus/Language/1999/1999MapName",
        "/Lotus/Language/1999/HexSyndicateCategoryName",
    ),
    "Holdfasts": (
        "/Lotus/Language/Zariman/ZarimanHubName",
        "/Lotus/Language/Zariman/ZarimanRegionName",
    ),
    "TauFornax": (
        "/Lotus/Language/TauMafia/FornaxTitle",
        "/Lotus/Language/TauFornaxSyndicate/TauFornaxSyndicateName",
    ),
}


def _synd_title(key: str) -> str:
    """赏金地区显示名（SYNDICATE_BOUNTY 的双语取值）。"""
    if i18n.uses_tc_pack():
        location, region = _BOUNTY_LOCATIONS.get(key, ("", ""))
        if key == "TauFornax" and any(
            language_term(k).resolved_locale != "tc" for k in (location, region)
        ):
            return ui("bounty.fornax")
        if location and region:
            return ui(
                "bounty.location",
                location=language_term(location).text,
                region=language_term(region).text,
            )
    return (_SYNDICATE_BOUNTY_EN if i18n.is_en() else SYNDICATE_BOUNTY).get(key, key)


# 赏金里写死的中文标签 / 池键 → 英文（只在英文模式用；池键见 core/data/bounty_pools.json）
_BOUNTY_LABEL_EN = {
    "合一众": "Narmer",
    "钢铁之路": "Steel Path",
    "社区观测": "Community-observed",
    "隔离库1阶": "Isolation Vault Tier 1",
    "隔离库2阶": "Isolation Vault Tier 2",
    "隔离库3阶": "Isolation Vault Tier 3",
}


def _bl(text: str) -> str:
    """赏金标签双语：英文模式按 `` · `` 分段逐段换成英文，查不到的原样保留。"""
    if not text:
        return text
    if i18n.uses_tc_pack():
        labels = {
            "钢铁之路": lambda: language_term("/Lotus/Language/Labels/HardModeShort").text,
            "合一众": lambda: faction_name("FC_NARMER"),
            "社区观测": lambda: ui("bounty.community_observed"),
        }
        return " · ".join(
            labels[label]() if label in labels else _vault_tier_name(label)
            for label in text.split(" · ")
        )
    if not i18n.is_en():
        return text
    return " · ".join(_BOUNTY_LABEL_EN.get(t, t) for t in text.split(" · "))


_POOL_EN_REV: Optional[dict] = None
_POOL_EN_LOCK = threading.Lock()
# DE 英文掉落表原文（https://www.warframe.com/droptables）。旧奖励池使用的别名、
# 省略的蓝图部件字段不能仅凭语言键精确命中；这里保留官方掉落行的名称。
_POOL_FIXED_EN = {
    "内融核心": "Endo",
    "现金匣": "Credits Cache",
    "Orokin定向矩阵装置": "Orokin Orientation Matrix",
    "Orokin弹道矩阵装置": "Orokin Ballistics Matrix",
    "Orokin战意矩阵装置": "Orokin Animus Matrix",
    "侦察者蓝图": "Reconifex Blueprint",
    "加密的日记碎片": "Encrypted Journal Fragment",
    "史度巴蓝图": "Stubba Blueprint",
    "告达环形装置": "Calda Toroid",
    "夜灵晶体蓝图": "Eidolon Lens Blueprint",
    "夜语者77蓝图": "Vesper 77 Blueprint",
    "夸塔克蓝图": "Quartakk Blueprint",
    "威震武扇蓝图": "Quassus Blueprint",
    "孢丝感染枪蓝图": "Sporothrix Blueprint",
    "弗拉克斯亡魂蓝图": "Furax Wraith Blueprint",
    "提帕瘤": "Tepa Nodule",
    "暮斩蓝图": "Hespar Blueprint",
    "电幻步枪蓝图": "Alternox Blueprint",
    "疆南星刺蓝图": "Arum Spinosa Blueprint",
    "索拉环形装置": "Sola Toroid",
    "维加环形装置": "Vega Toroid",
    "蕈菇枪托蓝图": "Arbucep Stock Blueprint",
    "蕈菇枪机蓝图": "Arbucep Receiver Blueprint",
    "蕈菇枪管蓝图": "Arbucep Barrel Blueprint",
    "蕈菇蓝图": "Arbucep Blueprint",
    "蝰首骨妖蓝图": "Verdilac Blueprint",
    "赤炎流星蓝图": "Nepheri Blueprint",
    "辐光弩炮蓝图": "Mandonel Blueprint",
    "雷霆暴君蓝图": "Korumm Blueprint",
    "风鸣蓝图": "Aeolak Blueprint",
    "通用羊水": "Universal Amniotika",
    "液压流体": "Hydraulystic Fluid",
    "终绽图章": "Lastbloom Signet",
    "熔城联盟 J 牌": "Fornax Alliance Jack Card",
    "熔城联盟 Q 牌": "Fornax Alliance Queen Card",
    "熔城联盟 K 牌": "Fornax Alliance King Card",
    "熔城联盟 A 牌": "Fornax Alliance Ace Card",
    "嵌合蒸馏液": "Chimeric Distillate",
    "筹码": "Chips",
    "阿耶檀识 Ayr 塑像": "Ayatan Ayr Sculpture",
    "阿耶檀识 Piv 塑像": "Ayatan Piv Sculpture",
    "阿耶檀识 Orta 塑像": "Ayatan Orta Sculpture",
    "Brysko系统蓝图": "Brysko Systems Blueprint",
    "Brysko机体蓝图": "Brysko Chassis Blueprint",
    "Brysko头部神经光元蓝图": "Brysko Neuroptics Blueprint",
}
_POOL_RELIC_TIER_EN = {"古纪": "Lith", "前纪": "Meso", "中纪": "Neo", "后纪": "Axi"}


def _pool_name_key(name: str) -> str:
    return re.sub(r"[\s·・]", "", name).casefold()


def _pool_en_rev() -> dict:
    """按同一官方键取英文名；兼容奖励池省略空格和间隔号的写法。"""
    global _POOL_EN_REV
    if _POOL_EN_REV is None:
        with _POOL_EN_LOCK:
            if _POOL_EN_REV is None:
                _POOL_EN_REV = _build_pool_en_rev()
    return _POOL_EN_REV


def _build_pool_en_rev(load_table=None) -> dict:
    if load_table is None:
        load_table = de_worldstate._load_file
    names = {}
    for zh_file, en_file in (
        ("name_zh.json", "name_en.json"),
        ("languages_zh.json", "languages_en.json"),
    ):
        en_table = load_table(en_file)
        for key, zh_name in load_table(zh_file).items():
            en_name = en_table.get(key)
            if isinstance(zh_name, str) and isinstance(en_name, str) and en_name:
                norm = _pool_name_key(zh_name)
                if names.setdefault(norm, en_name) != en_name:
                    names[norm] = None  # 歧义一旦出现，后续同名项不能恢复它
    for norm in [norm for norm, english in names.items() if english is None]:
        del names[norm]
    return names


def _pool_name_en(name: str, *, reverse=None) -> str:
    """赏金奖励池的单个中文名 → 英文；表里查不到的原样保留（不猜）。"""
    name = name.strip()
    if name in _POOL_FIXED_EN:
        return _POOL_FIXED_EN[name]
    m = re.match(r"^(古纪|前纪|中纪|后纪)\s+(\S+)\s+遗物(（光辉）)?$", name)
    if m:
        return f"{_POOL_RELIC_TIER_EN[m.group(1)]} {m.group(2)} Relic" + (
            " (Radiant)" if m.group(3) else ""
        )
    if reverse is None:
        reverse = _pool_en_rev()
    return reverse.get(_pool_name_key(name), name)


_BOUNTY_TC_EN_HINT = {
    "“混乱”残留物": "Fass Residue",
    "提帕瘤": "Tepa Nodule",
    "Nokko蓝图": "Nokko Blueprint",
    "Nokko头部神经光元蓝图": "Nokko Neuroptics Blueprint",
    "Nokko机体蓝图": "Nokko Chassis Blueprint",
    "Nokko系统蓝图": "Nokko Systems Blueprint",
}


def _tc_exact_by_english(english: str) -> str:
    """在当前 TC 语言包中按精确官方英文名查唯一官方繁中译名。"""
    view = i18n.locale_view("tc")
    if not view or not view.term_values or not english:
        return ""
    want = english.casefold().strip()
    hits = {tc for _, tc, en in tc_name_matches(english) if en.casefold() == want and tc}
    if len(hits) == 1:
        return next(iter(hits))
    # 资产表未绑定时再按官方语言值表精确反查唯一译名（如 Orokin 矩阵、环形装置、残留物）
    val_hits = {
        row[0]
        for row in view.term_values.values()
        if isinstance(row[0], str)
        and row[0]
        and isinstance(row[2], str)
        and row[2].casefold() == want
    }
    return next(iter(val_hits)) if len(val_hits) == 1 else ""


def _bounty_reward_tc(name: str) -> str:
    if name == "内融核心":
        return language_term("/Lotus/Language/Game/Marker_FusionBundle").text
    if match := re.fullmatch(r"([\d,]+) 现金匣", name):
        amount = match[1].replace(",", "")
        for key in (
            "/Lotus/Language/Items/" + amount + "CreditsName",
            "/Lotus/Language/Currency/" + amount + "Credits",
        ):
            res = language_term(key)
            if res.resolved_locale:
                return res.text
        return ui("term.missing")
    if match := re.fullmatch(r"(古纪|前纪|中纪|后纪)\s+(\S+)\s+遗物(（光辉）)?", name):
        display = tier_cn(_POOL_RELIC_TIER_EN[match[1]]) + " " + match[2]
        return ui("bounty.radiant_relic", relic=display) if match[3] else display
    identity = drops.legacy_bounty_id(name)
    for key, field in (("language_key", "text"), ("asset", "name")):
        if (entity := identity.get(key)) and (result := term(entity, field)).resolved_locale:
            return result.text
    english = identity.get("official_en") or _BOUNTY_TC_EN_HINT.get(name) or _pool_name_en(name)
    if english and english != name:
        res = term("asset:bounty/reward/" + english.casefold(), "name")
        if res.resolved_locale:
            return res.text
        if tc_exact := _tc_exact_by_english(english):
            return tc_exact
        if english.endswith(" Blueprint"):
            base_en = english[:-10].strip()
            if tc_base := _tc_exact_by_english(base_en):
                bp = language_term(
                    "/Lotus/Language/Items/BlueprintAndItem",
                    parameters={"ITEM": tc_base},
                )
                if bp.resolved_locale:
                    return bp.text
    return ui("term.missing")


def _bounty_reward_name(name):
    if not i18n.is_en():
        return name
    if i18n.uses_tc_pack():
        return _bounty_reward_tc(name)
    legacy = _pool_name_en(name)
    identity = drops.legacy_bounty_id(name)
    if i18n.locale_view():
        for key, field in (("language_key", "text"), ("asset", "name")):
            entity = identity.get(key)
            if entity and (result := term(entity, field)).resolved_locale == i18n.current_lang():
                return result.text
    return identity.get("official_en") or legacy


def _compact_pool_qty(qty_text: str) -> str:
    try:
        amount = int(qty_text.replace(",", ""))
    except ValueError:
        return qty_text
    if amount < 10000:
        return qty_text
    if i18n.locale_spec().formatting.currency == "compact-wan" or not i18n.is_en():
        value = f"{amount / 10000:.1f}".rstrip("0").rstrip(".")
        return ui("currency.qty_wan", amount=value)
    value = f"{amount / 1000:.1f}".rstrip("0").rstrip(".")
    return ui("currency.qty_k", amount=value)


def _pool_token_en(tok: str) -> str:
    mark = tok[0] if tok[:1] in ("★", "▣") else ""
    body = tok[len(mark) :].strip()
    if m := re.match(r"^([\d,]+)\s*[×x]\s*(.+)$", body):
        return f"{mark}{_compact_pool_qty(m[1])} × {_bounty_reward_name(m[2])}"
    if m := re.match(r"^([\d,]+)\s+(\S+?)(\s*×\d+)?$", body):
        if i18n.uses_tc_pack() and m[2] == "现金匣":
            return mark + _bounty_reward_tc(f"{m[1]} {m[2]}")
        return f"{mark}{m[1]} {_bounty_reward_name(m[2])}{m[3] or ''}"
    return mark + _bounty_reward_name(body)


def _pool_token_disp(tok: str) -> str:
    if i18n.is_en():
        return _pool_token_en(tok)
    mark = tok[0] if tok[:1] in ("★", "▣") else ""
    body = tok[len(mark) :].strip()
    if m := re.match(r"^([\d,]+)\s*[×x]\s*(.+)$", body):
        return f"{mark}{_compact_pool_qty(m[1])} × {m[2]}"
    return tok


def _disp_items(joined: str) -> str:
    sep = ui("common.list_separator") if i18n.is_en() else "、"
    return sep.join(_pool_token_disp(t) for t in joined.split("、") if t)


def _render_pool_rewards(items):
    rows = _pool_items(items)
    sep = ui("common.list_separator") if i18n.is_en() else "、"
    return sep.join(_pool_token_disp(row) for row in rows)


def _pool_key_en(key: str) -> str:
    """奖励池档位键 → 英文显示（等级50-55 → Lv 50-55；阶段N → Tier N）。"""
    if key.startswith("等级"):
        return "Lv " + key.replace("等级", "")
    m = re.match(r"^阶段(\d+)$", key)
    if m:
        return f"Tier {m.group(1)}"
    return _BOUNTY_LABEL_EN.get(key, key)


_MOD_NAMES: Optional[set] = None
_RECIPE_NAMES: Optional[set] = None


def _de_names(filename: str) -> set:
    """读取 build_de_data.py 生成的官方名集合（MOD / 可制造物）。"""
    try:
        return set(
            json.loads(
                (Path(__file__).parent / "data" / "de" / filename).read_text(encoding="utf-8")
            )
        )
    except Exception:  # noqa: BLE001
        return set()


def _pool_items(items: list) -> list[str]:
    """赏金奖励：合并同名（数量取最高，不累加），部件蓝图 / MOD 分别着色。

    着色标记交给 render.py 的 _draw_tokens 解析：
      ▣ 战甲武器部件、蓝图 -> 橙金
      ★ MOD                -> 亮金

    判定优先用 DE 官方名集合（``mod_names_zh.json`` / ``recipe_names_zh.json``，
    由 ExportUpgrades / ExportRecipes + 官方简中词表生成），关键词表只作兜底 ——
    旧实现纯靠关键词，「混沌蛇主之苦」「欺谋狼主之恨」这类 MOD 就不带标记。
    """
    global _MOD_NAMES, _RECIPE_NAMES
    if _MOD_NAMES is None:
        _MOD_NAMES = _de_names("mod_names_zh.json")
    if _RECIPE_NAMES is None:
        _RECIPE_NAMES = _de_names("recipe_names_zh.json")
    _num_re = re.compile(r"^([\d,]+)\s*[×x]\s*(.+)$")
    merged: dict[str, str] = {}
    order: list[str] = []
    for raw in items:
        raw = raw.strip().lstrip("★▣")  # 去掉可能已带的着色标记，保证幂等
        m = _num_re.match(raw)
        if m:
            qty, name = m.group(1), m.group(2).strip()
        else:
            qty, name = "", raw
        key = name.replace(" ", "").lower()
        if key in merged:
            old_q = (
                merged[key].split("×")[0].strip().replace(",", "") if "×" in merged[key] else "0"
            )
            try:
                if int(qty.replace(",", "") or 0) > int(old_q or 0):
                    merged[key] = raw
            except ValueError:
                pass
        else:
            merged[key] = raw
            order.append(key)
    out = []
    mod_kw = (
        "预言",
        "角斗士",
        "私法",
        "技法",
        "合成",
        "机甲",
        "预见",
        "通灵",
        "电涌",
        "狂暴化",
        "致残突击",
        "得到救赎",
        "生长之力",
        "反抗军",
        "快枪手",
        "失效",
        "震惊",
        "蛇主",
        "狼主",
        "枭主",
    )
    # 注意不含单字“刃”：否则“尖刃弹头”这类 MOD 会被误判成武器部件。
    part_kw = (
        "蓝图",
        "枪管",
        "枪机",
        "枪托",
        "机体",
        "头部",
        "系统",
        "握柄",
        "刀刃",
        "弓弦",
        "星体",
        "护手",
        "刀身",
        "剑柄",
    )
    for key in order:
        raw = merged[key]
        base = re.sub(r"\s*蓝图$", "", raw).strip()
        is_mod = raw in _MOD_NAMES or any(k in raw for k in mod_kw)
        is_part = base in _RECIPE_NAMES or raw in _RECIPE_NAMES or any(k in raw for k in part_kw)
        if is_mod and not is_part:
            out.append(f"★{raw}")
        elif is_part:
            out.append(f"▣{raw}")
        else:
            out.append(raw)
    return out


def _fmt_pool_items(items: list) -> str:
    return "、".join(_pool_items(items))


try:
    from pathlib import Path as _P

    _BOUNTY_POOLS = json.loads(
        (_P(__file__).parent / "data" / "bounty_pools.json").read_text(encoding="utf-8")
    )
except Exception:  # noqa: BLE001
    _BOUNTY_POOLS = {}


# DE 奖励池表名里的 Tier -> bounty_pools 的通用档位键（TierA..E 即 1..5 阶）
_TIER_POOL_KEY = {
    "TierA": "阶段1",
    "TierB": "阶段2",
    "TierC": "阶段3",
    "TierD": "阶段4",
    "TierE": "阶段5",
}

# 但部分 syndicate 的 Tier 字母并不按等级升序，必须按 syndicate 覆盖：
# 火卫二实测 TierA=5-15、TierC=15-25、TierB=25-30、TierD=30-40、TierE=40-60，
# 若沿用字母顺序会把「阶段2(蛮暴之力)」与「阶段3(露天开采)」整体互换。
_TIER_POOL_KEY_BY_SYNDICATE = {
    "Entrati": {
        "TierA": "阶段1",
        "TierC": "阶段2",
        "TierB": "阶段3",
        "TierD": "阶段4",
        "TierE": "阶段5",
    },
}

# 非 TierA-E 的特殊池：按 syndicate + rewards 表名特征定位
_SPECIAL_POOL_KEY = {
    # 合一众（Narmer）赏金：地球与金星共用同一张 NarmerTableXRewards，
    # 池内容也一致，故两边都指向唯一的「合一众」键。
    # （旧实现把地球的指到 `尸鬼净化`、金星的指到 `合一众·阶段6`，两处内容都是错的）
    "Ostrons": {"Narmer": "合一众"},
    "Solaris United": {
        "Narmer": "合一众",
        # 深矿钢铁档 → 钢铁版奖励池（`NokkoColonyRewardsSteel*` 三张表合并，
        # 普通版另有「深矿·企业重组」池）
        "NokkoColonyRewardsSteel": "深矿·企业重组·钢铁",
    },
    # 隔离库三档在 DE 侧各有独立奖励表：VaultBountyTierA/B/C
    # 分别对应 30-40 / 40-50 / 50-60 级，旧实现把三者并成一个「隔离库」池，
    # 导致三档奖励完全一样。
    "Entrati": {
        "VaultBountyTierA": "隔离库1阶",
        "VaultBountyTierB": "隔离库2阶",
        "VaultBountyTierC": "隔离库3阶",
    },
}
_SPECIAL_TAG = {
    "Narmer": "合一众",
    # 深矿（NokkoColony）钢铁之路档：**社区观测**登记（见 de_worldstate
    # SOLARIS_SUPPLEMENT_JOBS）—— 卡面标签同时标「钢铁之路」与「社区观测」，
    # 让读者知道这一档既不来自 DE 接口、也属于钢铁之路难度；
    # 奖励走**钢铁版**池（`NokkoColonyRewardsSteel*`，列 A/B/C 全部轮次）。
    "NokkoColonyRewardsSteel": "钢铁之路 · 社区观测",
    "VaultBountyTierA": "隔离库1阶",
    "VaultBountyTierB": "隔离库2阶",
    "VaultBountyTierC": "隔离库3阶",
}

_CONTINENT_TARGET = {
    # —— 英文写法（按小写子串匹配）——
    "earth": "Ostrons",
    "cetus": "Ostrons",
    "plains": "Ostrons",
    "venus": "Solaris United",
    "vallis": "Solaris United",
    "fortuna": "Solaris United",
    "nokko": "Solaris United",
    "deep mine": "Solaris United",
    "heist": "Solaris United",
    "deimos": "Entrati",
    "cambion": "Entrati",
    "necralisk": "Entrati",
    "vault": "Entrati",
    "zariman": "Holdfasts",
    "chrysalith": "Holdfasts",
    "sanctum": "EntratiLab",
    "anatomica": "EntratiLab",
    "hex": "HexCity",
    "hollvania": "HexCity",
    "höllvania": "HexCity",
    "fornax alliance": "TauFornax",
    "fornax": "TauFornax",
    "tau": "TauFornax",
    "manifold": "TauFornax",
    "rustgarden": "TauFornax",
    "lastbloom": "TauFornax",
    "地球": "Ostrons",
    "夜灵": "Ostrons",
    "希图斯": "Ostrons",
    "尸鬼": "Ostrons",
    "金星": "Solaris United",
    "山谷": "Solaris United",
    "奥布": "Solaris United",
    "索拉里": "Solaris United",
    "福尔图娜": "Solaris United",
    "深矿": "Solaris United",
    "抢劫": "Solaris United",
    "火卫二": "Entrati",
    "魔胎": "Entrati",
    "英择谛": "Entrati",
    "隔离库": "Entrati",
    "六人组": "HexCity",
    "1999": "HexCity",
    "霍瓦尼亚": "HexCity",
    "实验室": "EntratiLab",
    "解剖": "EntratiLab",
    "圣所": "EntratiLab",
    "扎里曼": "Holdfasts",
    "羽化": "Holdfasts",
    "虚空天使": "Holdfasts",
    "熔城联盟": "TauFornax",
    "熔城": "TauFornax",
    "万生巢": "TauFornax",
    "长者锈园": "TauFornax",
    "终绽休息室": "TauFornax",
    "焚市聯盟": "TauFornax",
    "焚市联盟": "TauFornax",
    "焚市": "TauFornax",
    "生成場": "TauFornax",
    "長老鏽苑": "TauFornax",
    "末花貴賓室": "TauFornax",
}


def _resolve_bounty_pool(syndicate: str, job: dict) -> tuple[dict, str, str]:
    """按 DE 下发的 rewards 表名定位奖励池，返回 (池内容, 语义标签, 当前轮次)。

    为何不按“第几个 job -> 阶段N”推断：Entrati 的 job 顺序与 Tier 并不对应
    （job2 是 TierC、job3 是 TierB），按位置索引会整体错位；且 100-100 档的
    Tier 与 40-60 档相同，旧实现把它硬套到钢铁之路池，于是两档奖励完全重复。
    以 DE 的 rewards 表名（VenusTierETableARewards / NarmerTableARewards …）
    为准才可靠。

    表名末段的 TableA/B/C 即该赏金**当前生效的轮次**（如
    VaultBountyTierATableBRewards -> B 轮），直接取自 DE，无需自己推算。
    """
    pools = _BOUNTY_POOLS.get(syndicate or "", {})
    table = job.get("rewardTable") or ""
    tag, key = "", ""
    for mark, t in _SPECIAL_TAG.items():
        if mark in table:
            k = _SPECIAL_POOL_KEY.get(syndicate, {}).get(mark, "")
            if k:  # 该 syndicate 未配置此特殊池时不打标签，回落 Tier 匹配
                tag, key = t, k
            break
    if not key:
        m = re.search(r"Tier([A-E])", table)
        if m:
            tbl = _TIER_POOL_KEY_BY_SYNDICATE.get(syndicate, _TIER_POOL_KEY)
            key = tbl.get("Tier" + m.group(1), "")
    lv = job.get("enemyLevels") or []
    if not tag and len(lv) >= 2 and lv[0] == lv[1] == 100:
        tag = "钢铁之路"  # 100-100 的常规赏金即钢铁之路变体
    rm = re.search(r"Table([ABC])Rewards", table)
    return (pools.get(key) or {}), tag, (rm.group(1) if rm else "")


# ---------------------------------------------------------------------------
# 赏金：高价值奖励过滤 + 地区轮换汇总
# ---------------------------------------------------------------------------

# 用户关心的只有这几类：MOD（★）/ 部件·蓝图（▣）/ 债券 / 遗物 / 各地区特色资源。
# 现金匣、内融核心、聚魂晶体、赤毒、各种鱼和矿石每档都一样，列出来只会淹掉重点。
_HV_KEEP_KW = (
    "债券",
    "遗物",
    "绒翎",
    "音魂",
    "浆质",
    "阿耶檀识琥珀星",
    "赋能槽连接器",
    "熔城联盟",
    "塑像",
)
# ▣ 是渲染层按关键词猜的，个别资源会被误标成「部件」——这里再摘掉。
_HV_DROP_KW = ("神经元", "奥罗金电池")


def _is_high_value(token: str) -> bool:
    """★MOD / ▣部件·蓝图 无条件保留，另保留债券、遗物与地区特色资源。"""
    t = token.strip()
    if any(k in t for k in _HV_DROP_KW):
        return False
    return t.startswith(("★", "▣")) or any(k in t for k in _HV_KEEP_KW)


def _fmt_high_value(items: Iterable[str]) -> str:
    """只保留高价值奖励：MOD（★）/ 部件·蓝图（▣）/ 债券 / 遗物 / 特色资源。

    先交给 :func:`_fmt_pool_items` 合并同名并打上 ★/▣ 标记，再按标记与关键词
    筛选 —— 顺序不能反，否则「Nokko机体蓝图」这种表里没带标记的部件
    无法与货币区分开。
    """
    merged = _fmt_pool_items(list(items))
    return "、".join(t for t in merged.split("、") if t and _is_high_value(t))


def _ordered_tier_keys(pool: dict) -> list[str]:
    """档位键排序：具名档（阶段N / 隔离库N阶）保持文件顺序，等级档按等级升序。"""

    def _lv_num(key: str) -> int:
        m = re.search(r"\d+", key)
        return int(m.group()) if m else 0

    named = [k for k in pool if not k.startswith("等级")]
    lv = [k for k in pool if k.startswith("等级")]
    lv.sort(key=_lv_num)
    return named + lv


def _region_tier_keys(pool: dict) -> list[str]:
    """地区级轮换只统计真正的赏金档位。

    抢劫 / 深矿 / 尸鬼净化是**另一套活动**的奖励池（抢劫有 27 条、深矿 3 板），
    混进来会把「陀螺磁抵系统、维加环形装置…」也算成本地区赏金该给的东西。
    """
    keep = [
        k
        for k in pool
        if k.startswith("阶段")
        or k.startswith("等级")
        or k == "合一众"
        or k.startswith("隔离库")
        or k.startswith(("万生巢 ", "长者锈园 ", "终绽休息室 "))
    ]
    return _ordered_tier_keys({k: pool[k] for k in keep})


def _pool_at_rot(pool: dict, rot: str) -> list:
    """取某档在当前轮次下的奖励；该轮次缺内容时回落为 A/B/C 合并。"""
    if rot and pool.get(rot):
        return list(pool[rot])
    out: list = []
    for r in ("A", "B", "C"):
        out.extend(pool.get(r) or [])
    return out


# ---------------------------------------------------------------------------
# 赏金：任务名 / 任务目标 的数据来源
# ---------------------------------------------------------------------------
#   · 地球 / 金星 / 火卫二：DE 的 worldState 直接下发 Jobs（含 jobType）
#     → 任务名查 core/data/bounty_job_names.json
#   · 扎里曼 / 解剖圣所 / 1999：DE 侧 Jobs **恒为空**，只有 browse.wf 的 oracle
#     给出本轮节点（SolNode###）与挑战（/Lotus/Types/Challenges/…）
#     → 节点名查 nodes_zh.json、挑战名与目标查 challenges_zh.json
_ORACLE_REGIONS: tuple[tuple[str, str, str], ...] = (
    # (bounty_pools 键, oracle 的 SyndicateMissions Tag, 显示名)
    ("Holdfasts", "ZarimanSyndicate", "羽化之穹（扎里曼）"),
    ("EntratiLab", "EntratiLabSyndicate", "解剖圣所（实验室）"),
    ("HexCity", "HexSyndicate", "霍瓦尼亚（1999）"),
    ("TauFornax", "TauFornaxSyndicate", "熔城（熔城联盟）"),
)
# ★ C2（2026-10-03）：公开别名供 push 的「蹲 赏金」复用（同源一处）。
ORACLE_REGIONS = _ORACLE_REGIONS


def de_zh(table: str) -> dict:
    """DE 简中表访问器（nodes_zh / challenges_zh …）——卡面与推送共用同源。"""
    return _de_zh(table)


# pool 键 → oracle 的 SyndicateMissions Tag（DE 地区不进这张表）
_ORACLE_TAGS: dict[str, str] = {k: t for k, t, _ in _ORACLE_REGIONS}

# 赏金地区的**剧情推进顺序**（从最早的夜灵平野到最新的 1999）。
# DE 的 SyndicateMissions 数组顺序**不保证**（实测会把火卫二排在金星前面），
# 所以一览与详情都按这张显式表排列，不再依赖数据源顺序。
_BOUNTY_REGION_ORDER: tuple[str, ...] = (
    "Ostrons",  # 夜灵平野（地球，2017）
    "Solaris United",  # 奥布山谷（金星，2018）
    "Entrati",  # 魔胎之境（火卫二，2020）
    "Holdfasts",  # 羽化之穹（扎里曼，2022）
    "EntratiLab",  # 解剖圣所（实验室，2023）
    "HexCity",  # 霍瓦尼亚（1999，2024）
    "TauFornax",  # 熔城（熔城联盟，2026）
)

_DE_ZH_CACHE: dict[str, dict] = {}

# 隔离库三档在 DE 侧 jobType 为空，任务名只能按奖励池标签回填。
# 官方简中文案（languages_zh 的 NecraloidStanding*ItemDesc）里叫「等级 1 / 2 / 3 隔离库赏金」，
# 直接用池键「隔离库1阶」当任务名玩家对不上。
_VAULT_TIER_NAME = {
    "隔离库1阶": "1 级隔离库赏金",
    "隔离库2阶": "2 级隔离库赏金",
    "隔离库3阶": "3 级隔离库赏金",
}


_VAULT_TIER_UI = {
    "隔离库1阶": "bounty.vault_tier_1",
    "隔离库2阶": "bounty.vault_tier_2",
    "隔离库3阶": "bounty.vault_tier_3",
}


def _vault_tier_name(tag: str) -> str:
    key = _VAULT_TIER_UI.get(tag)
    if key:
        return ui(key)
    return _BOUNTY_LABEL_EN.get(tag, tag) if i18n.is_en() else _VAULT_TIER_NAME.get(tag, tag)


# 赏金末阶段遭遇战（ExportBounties.stages[-1]）-> 显示用任务类型。
#
# 为什么拿「末阶段」当任务类型：DE 下发的 job 只有 ``jobType`` 资产路径与
# 奖励表，**不带节点**，所以开放世界赏金没有节点级 missionType 可查；
# ExportBounties 的 stages 末项就是这条赏金的收官任务，实测与官方赏金名
# 一一吻合（核心样本→挖掘、粉碎邪教→歼灭、猎人杀手→歼灭、尘土部队→资源回收）。
# 名字尽量取官方 MT 译名（歼灭/刺杀/捕获/挖掘/防御/破坏/救援/间谍/劫持），
# 官方没有对应 MT 的（伏击 / 资源回收 / 物资回收 / 净化）沿用赏金里的叫法。
_BOUNTY_ENC_EN = {
    "DynamicExterminate": "Exterminate",
    "DynamicCaveExterminate": "Exterminate",
    "DynamicExterminateDrones": "Exterminate",
    "DynamicExterminateMoas": "Exterminate",
    "DynamicAssassinate": "Assassinate",
    "DynamicCapture": "Capture",
    "DynamicExcavation": "Excavation",
    "DynamicExcavationEndless": "Excavation",
    "DynamicDefend": "Defense",
    "DynamicAreaDefense": "Defense",
    "DynamicDroneDefense": "Defense",
    "DynamicSabotage": "Sabotage",
    "DynamicRescue": "Rescue",
    "DynamicBaseSpy": "Spy",
    "DynamicCaches": "Sabotage",
    "DynamicCachesAirDrop": "Sabotage",
    "HiddenResourceCaches": "Sabotage",
    "HiddenResourceCachesCave": "Sabotage",
    "DynamicCorpusSurvivors": "Survival",
    "DynamicGrineerSurvivors": "Survival",
    "DynamicHijack": "Hijack",
    "DynamicRecovery": "Recovery",
    "DynamicResourceCapture": "Resource Recovery",
    "DynamicResourceTheft": "Resource Recovery",
    "DynamicKeyPieces": "Supply Recovery",
    "DynamicPurify": "Purify",
    "DynamicAmbush": "Ambush",
}
_BOUNTY_ENC_ZH = {
    "DynamicExterminate": "歼灭",
    "DynamicCaveExterminate": "歼灭",
    "DynamicExterminateDrones": "歼灭",
    "DynamicExterminateMoas": "歼灭",
    "DynamicAssassinate": "刺杀",
    "DynamicCapture": "捕获",
    "DynamicExcavation": "挖掘",
    "DynamicExcavationEndless": "挖掘",
    "DynamicDefend": "防御",
    "DynamicAreaDefense": "防御",
    "DynamicDroneDefense": "防御",
    "DynamicSabotage": "破坏",
    "DynamicRescue": "救援",
    "DynamicBaseSpy": "间谍",
    "DynamicCaches": "破坏",
    "DynamicCachesAirDrop": "破坏",
    "HiddenResourceCaches": "破坏",
    "HiddenResourceCachesCave": "破坏",
    "DynamicCorpusSurvivors": "生存",
    "DynamicGrineerSurvivors": "生存",
    "DynamicHijack": "劫持",
    "DynamicRecovery": "回收",
    "DynamicResourceCapture": "资源回收",
    "DynamicResourceTheft": "资源回收",
    "DynamicKeyPieces": "物资回收",
    "DynamicPurify": "净化",
    "DynamicAmbush": "伏击",
}


_BOUNTY_ENC_TC_KEY = {
    "Purify": "/Lotus/Language/InfestedMicroplanet/PurifyName",
    "Ambush": "/Lotus/Language/SolarisJobs/EncounterAmbushTitle",
    "Recovery": "/Lotus/Language/InfestedMicroplanet/DeimosBountyKeysName",
    "Resource Recovery": "/Lotus/Language/SolarisJobs/EncounterResourceCaptureTitle",
    "Supply Recovery": "/Lotus/Language/EidolonPlains/CachesName",
}


def _bounty_type(job: dict) -> str:
    """DE 侧赏金的任务类型（来自末阶段遭遇战；拿不到就返回空串）。

    ``NarmerDynamicXxx`` 先剥掉 ``Narmer`` 前缀再查表；末阶段若是多选
    （无尽赏金会有 4 种可能），取第一个——那个才是这一档实际的收官任务。
    """
    codes = job.get("_jobFinal") or []
    if isinstance(codes, str):
        codes = [codes]
    for code in codes:
        key = code[len("Narmer") :] if code.startswith("Narmer") else code
        zh = (_BOUNTY_ENC_EN if i18n.is_en() else _BOUNTY_ENC_ZH).get(key) or (
            _BOUNTY_ENC_EN if i18n.is_en() else _BOUNTY_ENC_ZH
        ).get(code)
        if zh:
            if i18n.uses_tc_pack():
                if lang_key := _BOUNTY_ENC_TC_KEY.get(zh):
                    return language_term(lang_key).text
                return de_worldstate.mission_type_display(zh)
            return zh
    return ""


def _tier_of(job: dict) -> tuple[int, int]:
    """档位排序键：敌人等级区间下限（无数据排最后）。"""
    lv = job.get("enemyLevels") or []
    lo = lv[0] if len(lv) >= 1 and isinstance(lv[0], int) else -1
    hi = lv[1] if len(lv) >= 2 and isinstance(lv[1], int) else lo
    return (lo, hi)


def _top_tiers(jobs: list[dict], n: int) -> list[dict]:
    """一览/详情用的「等级最高的 N 档」，返回时按等级升序。

    ⚠️ 不能用 ``jobs[-N:]``：DE 下发的顺序里，火卫二的 3 个隔离库档是**追加在
    末尾**的（等级只有 30-60），直接取末尾会把高等级档挤掉；参考版式选的是
    「核心样本 40-60 + 蛮暴之力 100-100」这类高等级档。按等级取前 N 再升序排列，
    地球 / 金星 / 火卫二三处的结果都与参考版式一致。
    """
    if not jobs:
        return []
    picked = sorted(jobs, key=_tier_of, reverse=True)[:n]
    return sorted(picked, key=_tier_of)


_DE_EN_FILE = {"nodes_zh.json": "nodes_en.json", "challenges_zh.json": "challenges_en.json"}


def _de_zh(filename: str) -> dict:
    """惰性读取 core/data/de 下的官方简中表（nodes_zh / challenges_zh …）；英文模式换成同名 _en 表。"""
    if i18n.is_en() and filename in _DE_EN_FILE:
        filename = _DE_EN_FILE[filename]
    if filename not in _DE_ZH_CACHE:
        try:
            _DE_ZH_CACHE[filename] = json.loads(
                (Path(__file__).parent / "data" / "de" / filename).read_text(encoding="utf-8")
            )
        except Exception:  # noqa: BLE001
            _DE_ZH_CACHE[filename] = {}
    return _DE_ZH_CACHE[filename]


# DE 挑战文案里的富文本标记：|COUNT| 要换成实际数量，|OPEN_COLOR| 之类直接去掉。
def _clean_challenge_desc(desc: str, count) -> str:
    txt = desc or ""
    if i18n.uses_tc_pack():
        txt = re.sub(r"^\|OPEN_COLOR\|.*?\|CLOSE_COLOR\|\s*", "", txt)
    txt = txt.replace("|COUNT|", str(count) if count not in (None, "") else "N")
    txt = re.sub(r"\|[A-Z_]+\|", "", txt)
    txt = re.sub(r"^[^。\s　]*赏金任务[\s　]*", "", txt)  # 「…的赏金任务」前缀
    return re.sub(r"\s+", " ", txt).strip()


def oracle_bounty_facts(row):
    """同一赏金轮次的节点、任务类型和挑战原始参数，供详情与推送消费。"""
    node_key = row.get("node") or ""
    path = row.get("challenge") or ""
    node = _de_zh("nodes_zh.json").get(node_key) or {}
    challenge = _de_zh("challenges_zh.json").get(path) or {}
    params = de_worldstate._script_parameters(row)
    if challenge.get("count") is not None:
        params.setdefault("COUNT", challenge["count"])
    if row.get("ally"):
        params.setdefault("ALLY", row["ally"])

    name = (challenge.get("name") or "").strip()
    desc = challenge.get("desc") or ""
    node_name = node.get("name") or de_worldstate._node_name(node_key) or node_key
    mission = (node.get("type") or "").strip()
    if i18n.locale_view():
        en_node = _de_zh("nodes_en.json").get(node_key) or {}
        if node_key and i18n.uses_tc_pack():
            localized_node = term(f"node:{node_key}", "name", official_en=en_node.get("name") or "")
            if localized_node.resolved_locale:
                node_name = localized_node.text
        if node.get("mt"):
            mission = (
                term(node["mt"], "name", official_en=en_node.get("type") or "").text or mission
            )
        if path:
            english = _de_zh("challenges_en.json").get(path) or {}
            bound = {
                "OPEN_COLOR": "|OPEN_COLOR|",
                "CLOSE_COLOR": "|CLOSE_COLOR|",
                "ALLY": "",
                **params,
            }
            title = term(
                f"challenge:{path}", "name", parameters=bound, official_en=english.get("name") or ""
            )
            body = term(
                f"challenge:{path}", "desc", parameters=bound, official_en=english.get("desc") or ""
            )
            if title.resolved_locale:
                name = title.text
            if body.resolved_locale:
                desc = body.text
    if not params.get("ALLY") and i18n.current_lang() != "zh":
        desc = re.sub(r"^\|OPEN_COLOR\|.*?\|CLOSE_COLOR\|\s*", "", desc)
    elif params.get("ALLY"):
        desc = desc.replace("|ALLY|", str(params["ALLY"]))
        desc = desc.replace("|OPEN_COLOR|", "").replace("|CLOSE_COLOR|", " · ")
    return {
        "node": node_name,
        "node_key": node_key,
        "node_known": bool(node.get("name")),
        "mission": mission,
        "mission_key": node.get("mt") or "",
        "name": name,
        "filter_name": (challenge.get("name") or "").strip(),
        "desc": _clean_challenge_desc(desc, params.get("COUNT")),
        "title_source": "client" if name else "",
        "desc_source": "client" if desc else "",
        **de_worldstate._event_identity(
            row.get("source") or "oracle", path, f"challenge:{path}" if path else "", params
        ),
    }


# 赏金「档位行」的行首块标记（★ 2026-09-27）：渲染层据此在**块与块之间**画分隔线。
# 为什么用**显式标记**而不是内容启发式：同一张卡上「档位行 / 奖励行（　　）/ 点位行
# （　点位：…）」混排，靠内容猜（如「含 ｜N-M级」）会漏掉 oracle 与退路两条路径；
# 显式标记让**新增地区自动生效**（这正是审核 §1.3 选方案 A 的理由）。
# ⚠️ 行首那个全角空格是原有缩进（渲染层按 `raw` 数它算 indent_lv），别去掉。
# 发射点共 5 处（跨 3 个函数）：`_bounty_head`（覆盖 DE 地区详情 + 一览）、
# `_oracle_summary` 两处、`_oracle_region_block` 两处 —— 改这里请**全部**同步。
_BOUNTY_HEAD_PREFIX = "　▸ "


def _bounty_rows(jobs: list[dict], syndicate: str, lines=None, semantic=None) -> list[str]:
    """DE 下发 jobs 的地区：每档两行「任务名｜N-M级｜标签」+ 该档完整奖励。

    等级留在行内、由渲染层 :data:`core.render._LV_RE` 抽成右对齐等级列；
    奖励**列全部**（含现金匣 / 内融核心），这是「赏金 地球」这类详情页的
    既定形态（v1.1 起就是这样，别过滤，过滤掉会让用户以为奖励丢了）。

    ``任务类型`` 前缀来自赏金末阶段（``_bounty_type``），隔离库三档 DE 侧
    jobType 为空、拿不到类型，此时不写前缀（宁可少写，别编）。
    """
    out = [] if lines is None else lines
    for j in jobs:
        lv = j.get("enemyLevels") or []
        lv_txt = _bounty_lv_txt(lv)
        pool, tag, rot = _resolve_bounty_pool(syndicate, j)
        name = j.get("_jobName") or ""
        if not name and tag:
            # 无任务名（如隔离库）时用池标签充当名称，避免等级顶到名称位
            name, tag = _vault_tier_name(tag), ""
        # 只列 DE 当前生效的那一轮；池里没有该轮次（或本就只有一轮）时合并去重
        filled = [r for r in ("A", "B", "C") if pool.get(r)]
        if j.get("source") == "community":
            # 社区观测档（DE 完全不下发 → 当前轮次**无从得知**）：列 A/B/C 全部轮次，
            # 完全相同的条目只留一次（「10,000 现金匣」与「3 × 5,000 现金匣」这类
            # 数值不同的条目**都保留** —— 数量口径按池数据原样呈现，不合并数值）。
            items, seen = [], set()
            for r in ("A", "B", "C"):
                for t in pool.get(r) or []:
                    if t not in seen:
                        seen.add(t)
                        items.append(t)
        elif rot and len(filled) > 1 and pool.get(rot):
            items = list(pool[rot])
        else:
            items = []
            for r in ("A", "B", "C"):
                items.extend(pool.get(r) or [])
        _append_bounty_head(out, semantic, name, _bounty_type(j), lv_txt, _bl(tag))
        if items:
            out.append("　　" + _render_pool_rewards(items))
    return out


def _bounty_lv_txt(lv: list) -> str:
    """赏金等级文案：上下限相同写单值「100级」（渲染层 _LV_RE 认两种形态），否则「40-60级」。"""
    if len(lv) < 2:
        return "?"
    if lv[0] == lv[1]:
        return ui("bounty.level_single", level=lv[0])
    return ui("bounty.level_range", low=lv[0], high=lv[1])


def _bounty_head(name: str, mtype: str, lv_txt: str, tag: str) -> str:
    """档位行：``　▸ 任务类型 任务名｜N-M级｜标签``（缺失的段落自动省略）。

    任务类型放在**行首**（与参考版式「挖掘 核心样本」「歼灭 带他们回家 合一众」
    一致）：玩家扫一眼就知道这档是什么任务，而后面的等级会被渲染层抽成右对齐列。

    赏金名里已经含类型词的（官方名「刺杀指挥官」「物资回收」「破坏 Grineer 的
    补给线」「伏击信使」）不再重复加前缀，否则会出现「物资回收 物资回收」。
    """
    if mtype and name and mtype in name:
        mtype = ""
    if tag and name:
        # ★ 2026-10-11：标签里已在名字中出现的段去掉（深矿档名「深矿（钢铁之路）」+
        #   标签「钢铁之路 · 社区观测」⇒ 卡面「钢铁之路」出现两次）
        tag = " · ".join(t for t in tag.split(" · ") if t and t not in name)
    body = " ".join(x for x in (mtype, name) if x) or lv_txt
    if body == lv_txt:
        return f"{_BOUNTY_HEAD_PREFIX}{lv_txt}" + (f"｜{tag}" if tag else "")
    head = f"{_BOUNTY_HEAD_PREFIX}{body}｜{lv_txt}"
    if tag:
        head += f"｜{tag}"
    return head


def _append_bounty_head(lines, semantic, name, mission, level, tag):
    line = _bounty_head(name, mission, level, tag)
    if semantic and mission and line.removeprefix(_BOUNTY_HEAD_PREFIX).startswith(mission):
        semantic.mission_prefixes[len(lines)] = mission
    lines.append(line)


def _bounty_region(lines, semantic, title, expiry, region):
    timer = _left(countdown(expiry)) if expiry else ""
    if semantic:
        semantic.section(lines, title, role="bounty_region", timer=timer)
        semantic.records.append({"region": region})
    else:
        lines.append(f"◆ {title}" + (f"　{timer}" if timer else ""))


def _region_block(syndicate, title, jobs, expiry, lines=None, semantic=None):
    """DE 下发 jobs 的地区（详情）：地区横幅 + 各档任务名与完整奖励。"""
    lines = [] if lines is None else lines
    _bounty_region(lines, semantic, title, expiry, syndicate)
    return _bounty_rows(jobs, syndicate, lines, semantic)


# 一览每地区列几个档位：取**等级最高的 3 档**（`_top_tiers`）。
# 不能用「DE 下发顺序的末尾 N 个」——火卫二的 3 个隔离库档（30-60 级）追加在
# 末尾，会把 100-100 的「蛮暴之力」挤掉；参考版式选的正是最高等级那几档
# （地球 = 40-60 刺杀指挥官 / 50-70 带他们回家 / 100-100 取回被偷的器物）。
_OVERVIEW_N = 3


def _region_rot_map(syndicate: str, jobs: list[dict]) -> dict[str, str]:
    """档位池键 -> 该档**自己** rewardTable 的轮次（A/B/C）。

    ★ 2026-10-11：旧实现只看第一个 job 的轮次套给全地区。火卫二 2026-10-11 实测
    ``TierATableB / TierCTableB / TierBTableA / TierDTableA / TierETableA / VaultBountyTier*TableA``
    —— 各档轮次不同，一览的「MOD 轮换（B）」把 A 轮档位的 MOD 也按 B 轮列了。
    """
    out: dict[str, str] = {}
    pool_all = _BOUNTY_POOLS.get(syndicate) or {}
    for j in jobs or []:
        if j.get("source") == "community":
            continue
        pool, _tag, rot = _resolve_bounty_pool(syndicate, j)
        if not rot:
            continue
        key = next((k for k, v in pool_all.items() if v is pool), "")
        if key and key not in out:
            out[key] = rot
    return out


def _rot_lines(region_pool: dict, rot, limit: int = 6) -> list[str]:
    """一览的「轮换」行：每地区**只出一行**、最多 ``limit`` 项、**不写省略号**。

    参考版式的地球「MOD 奖励轮换」、金星「债券轮换」、火卫二「隔离库轮换」
    就是这一行。旧实现把 A/B/C 与全部档位合并后逐类铺开（地球 16 项 MOD +
    10 项部件 + 「…等 N 项」），又长又杂（玩家反馈「搞得太多了」）。

    现在：跨档位合并 → 按 债券 > MOD > 部件 选一类 → 只列前 ``limit`` 项。
    想看某个档位的完整奖励，用「赏金 <地区>」详情页。

    ``rot`` 可以是单个轮次字母（oracle 地区：整区同轮次），也可以是
    ``{档位键: 轮次}``（DE 地区：按每档自己的 rewardTable，见 :func:`_region_rot_map`）；
    映射里没有的档位（本轮 DE 未下发）不计入。
    """
    items: list = []
    per_key = rot if isinstance(rot, dict) else None
    for key in _region_tier_keys(region_pool):
        if per_key is not None:
            if key not in per_key:
                continue
            items.extend(_pool_at_rot(region_pool.get(key) or {}, per_key[key]))
        else:
            items.extend(_pool_at_rot(region_pool.get(key) or {}, rot))
    if per_key is not None:
        rots = sorted(set(per_key.values()))
        rot = (
            rots[0]
            if len(rots) == 1
            else (ui("bounty.rounds_prefix") + "/".join(rots) if rots else "")
        )
    merged = [t for t in _pool_items(list(items)) if t and _is_high_value(t)]
    if not merged:
        return []
    bonds = [t for t in merged if "债券" in t]
    mods = [t for t in merged if t.startswith("★")]
    parts = [t for t in merged if t.startswith("▣") and t not in bonds]
    name, lst = ui("bounty.rot_current"), merged
    if bonds:
        name, lst = ui("bounty.rot_bond"), bonds
    elif mods:
        name, lst = ui("bounty.rot_mod"), mods
    elif parts:
        name, lst = ui("bounty.rot_parts"), parts
    head = _disp_items("、".join(lst[:limit]))
    return [
        ui("bounty.rot_line_with_rot", name=name, rot=rot, head=head)
        if rot
        else ui("bounty.rot_line", name=name, head=head)
    ]


def _bounty_entry_line(syndicate: str, job: dict) -> str:
    lines = []
    _append_bounty_entry(lines, None, syndicate, job)
    return lines[0]


def _append_bounty_entry(lines, semantic, syndicate, job):
    level = _bounty_lv_txt(job.get("enemyLevels") or [])
    _, tag, _ = _resolve_bounty_pool(syndicate, job)
    name = job.get("_jobName") or ""
    if not name and tag:
        name, tag = _vault_tier_name(tag), ""
    _append_bounty_head(lines, semantic, name, _bounty_type(job), level, _bl(tag))


def _region_summary(syndicate, title, jobs, expiry, lines=None, semantic=None):
    """一览（DE 地区）：地区横幅 + 轮换行 + 等级最高的若干档。"""
    lines = [] if lines is None else lines
    region_pool = _BOUNTY_POOLS.get(syndicate) or {}
    _bounty_region(lines, semantic, title, expiry, syndicate)
    lines.extend(_rot_lines(region_pool, _region_rot_map(syndicate, jobs)))
    for job in _top_tiers(jobs or [], _OVERVIEW_N):
        _append_bounty_entry(lines, semantic, syndicate, job)
    return lines


def _one_word(text: str) -> str:
    """把内部 ASCII 空格换成 NBSP（U+00A0）。

    渲染层靠空格把「任务：**类型** **挑战名** 目标」切成三段分别上色，
    所以前两段必须是**单个词**；挑战名里确实可能带空格（「任务完成 X」这类），
    换 NBSP 后仍是同一个词、视觉上仍是空格，不会串色。
    """
    return (text or "").replace(" ", "\u00a0")


# oracle 三地区详情卡的档位行形态（2026-10-02 用户逐地区指定）：
#   · 圣所 / 扎里曼：地图（节点）名与「任务：」前缀都去掉，
#     档位行 = 「类型 挑战名」，等级挂行尾由渲染层抽成右对齐徽章
#   · 1999（HexCity）：节点名保留，挑战名并入档位行（⟦c⟧ 标记，渲染层染蓝）
# 一览卡仍走 `_oracle_task_lines` 的「任务：类型 挑战名」行（紧凑不变）。


def _oracle_task_lines(
    node_key: str, ch_path: str, lines=None, semantic=None, *, facts=None
) -> list[str]:
    """**一览卡** oracle 地区的「任务：」行 —— ``任务：类型 挑战名``。

    * **任务类型**取该节点的官方 ``missionName``（``nodes_zh[key]['type']``，
      如 哈拉科防线→歼灭、翠径→移动防御）。这是唯一权威来源：oracle 只给
      节点 key + 挑战路径，DE 又不给这三个地区的 jobs，所以没有别的路。
    * **挑战名**是这条赏金的挑战标题（能量超载 / 终结好戏 / 致命低语…）。
      2026-09-12 为了对齐参考版式曾把它去掉，用户随即反馈「这些任务名字怎么没了」，
      现已恢复。
    * ★ **目标描述已整段移除**（2026-10-02 玩家反馈「任务描述没任何作用」）；
      DE 三地区的纯描述行随之整体下线。
    * ★ 详情卡 2026-10-02 起**不再出独立任务行**：类型+挑战名并入档位行
      （圣所/扎里曼无地图名；1999 挑战名 ⟦c⟧ 并入节点名后染蓝），见
      ``_oracle_region_block``。
    """
    facts = facts or oracle_bounty_facts({"node": node_key, "challenge": ch_path})
    mtype, cname = _one_word(facts["mission"]), _one_word(facts["name"])
    lines = [] if lines is None else lines
    if mtype or cname:
        label, sep = ui("bounty.task_label"), ui("common.label_separator")
        if semantic:
            semantic.task(lines, label, sep, mtype, cname)
        else:
            lines.append(f"　　{label}{sep}" + " ".join(filter(None, (mtype, cname))))
    return lines


def fornax_hub_label(hub, route=None):
    meta = _tents.FORNAX_HUB_META.get(hub)
    if not meta:
        return hub
    label = ui("bounty." + hub)
    if i18n.uses_tc_pack():
        term_result = language_term(meta[0])
        if term_result.resolved_locale == "tc":
            label = term_result.text
    suffix = {1: "bounty.direct", 2: "bounty.via", "both": "bounty.both"}.get(route)
    return f"{label} · {ui(suffix)}" if suffix else label


def _oracle_summary(
    pool_key: str,
    tag: str,
    title: str,
    bounties: list[dict],
    rot: str = "",
    expiry: str = "",
    lines=None,
    semantic=None,
) -> list[str]:
    """一览（oracle 地区）：地区横幅（含轮换倒计时）+ 轮换行 + 最高若干档。

    ★ C2（2026-10-03 复核修复）：横幅倒计时取 oracle bounty-cycle 的
    ``expiry``（与 DE 地区用 Syndicates[].Expiry 同口径）——此前 oracle
    三地区一览只有「◆ 地区」没有「剩X」（cycle 的 expiry 没被传进来）。
    """
    region_pool = _BOUNTY_POOLS.get(pool_key) or {}
    if not region_pool:
        return []
    tiers = _ordered_tier_keys(region_pool)

    def _lv_txt(key: str) -> str:
        if " " in key and re.search(r"\d+-\d+$", key):
            key = "等级" + key.rsplit(" ", 1)[-1]
        if i18n.uses_tc_pack():
            if key.startswith("等级"):
                body = key.removeprefix("等级")
                if "-" in body:
                    low, high = body.split("-", 1)
                    return ui("bounty.level_range", low=low, high=high)
                return ui("bounty.level_single", level=body)
            return _vault_tier_name(key)
        if i18n.is_en():
            return _pool_key_en(key)
        return key.replace("等级", "") + "级" if key.startswith("等级") else key

    lines = [] if lines is None else lines
    _bounty_region(lines, semantic, title, expiry, tag)
    lines.extend(_rot_lines(region_pool, rot))
    if not bounties:
        if pool_key == "TauFornax":
            for hub_id in ("docks", "junkyard", "casino"):
                lines.append(
                    f"{_BOUNTY_HEAD_PREFIX}{fornax_hub_label(hub_id)}｜{_lv_txt('等级100-105')}"
                )
            return lines
        for lv in tiers[-_OVERVIEW_N:]:
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{_lv_txt(lv)}")
        return lines
    if pool_key == "TauFornax":
        # 按据点及进入路线分别取最高档。
        picked = []
        seen_hubs: set[tuple] = set()
        for b in reversed(bounties):
            hub = b.get("hub") or ""
            group = (hub, b.get("route"))
            if hub and group not in seen_hubs:
                seen_hubs.add(group)
                picked.append(b)
        picked.reverse()
        for b in picked or bounties[-_OVERVIEW_N:]:
            lv = b.get("pool_tier") or (tiers[-1] if tiers else "")
            facts = oracle_bounty_facts(b)
            hub_label = fornax_hub_label(b.get("hub") or "", b.get("route"))
            mtype = _one_word(facts["mission"])
            cname = _one_word(facts["name"])
            detail = " ".join(filter(None, (mtype, cname)))
            head = " · ".join(filter(None, (hub_label, detail))) or ui("term.missing")
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{head}｜{_lv_txt(lv)}")
        return lines
    # oracle 的节点列表本来就是等级升序，取末尾 N 个即「等级最高的 N 档」
    for i, b in list(enumerate(bounties))[-_OVERVIEW_N:]:
        lv = tiers[i] if i < len(tiers) else (tiers[-1] if tiers else "")
        node_key = b.get("node") or ""
        facts = oracle_bounty_facts(b)
        node = facts["node"] or de_worldstate._node_name(node_key) or ui("term.missing")
        mtype = facts["mission"]
        if mtype and node.startswith(mtype):
            # ★ 2026-10-11：1999 的节点名本身就是任务类型（「传承种收割」「歼灭：炽蛇军」），
            #   旧版再出一行「任务：传承种收割 噪音污染」⇒ 同一词连写两遍。改为把挑战名
            #   并进档位行（与详情卡同形），不再单出任务行。
            cname = _one_word(facts["name"])
            head = f"{node} {cname}" if cname else node
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{head}｜{_lv_txt(lv)}")
            continue
        lines.append(f"{_BOUNTY_HEAD_PREFIX}{node}｜{_lv_txt(lv)}")
        _oracle_task_lines(node_key, b.get("challenge") or "", lines, semantic, facts=facts)
    return lines


def _oracle_region_block(
    pool_key: str,
    tag: str,
    title: str,
    bounties: list[dict],
    rot: str = "",
    expiry: str = "",
    lines=None,
    semantic=None,
) -> list[str]:
    """扎里曼 / 解剖圣所 / 1999（详情）：节点 + 挑战来自 browse.wf oracle。

    oracle 给出的节点顺序与奖励池的等级档升序一一对应（实测扎里曼
    SolNode233 奥金工场 = 90-95 档、SolNode231 哈拉科防线 = 110-115 档，
    与兔子卡面完全一致），所以按位置 zip 即可，不必另找等级映射表。
    奖励与 DE 地区同样**列全部**；oracle 不可达时退回「按等级档列奖励」。
    """
    region_pool = _BOUNTY_POOLS.get(pool_key) or {}
    if not region_pool:
        return []
    tiers = _ordered_tier_keys(region_pool)

    def _lv_txt(key: str) -> str:
        if " " in key and re.search(r"\d+-\d+$", key):
            key = "等级" + key.rsplit(" ", 1)[-1]
        if i18n.uses_tc_pack():
            if key.startswith("等级"):
                body = key.removeprefix("等级")
                if "-" in body:
                    low, high = body.split("-", 1)
                    return ui("bounty.level_range", low=low, high=high)
                return ui("bounty.level_single", level=body)
            return _vault_tier_name(key)
        if i18n.is_en():
            return _pool_key_en(key)
        return key.replace("等级", "") + "级" if key.startswith("等级") else key

    lines = [] if lines is None else lines
    start = len(lines)
    if not (pool_key == "TauFornax" and bounties and any(b.get("hub") for b in bounties)):
        _bounty_region(lines, semantic, title, expiry, tag)
    if not bounties:
        # oracle 拿不到 → 按等级档列全部奖励（rot="" 时 _pool_at_rot 合并 A/B/C）
        for lv in tiers:
            items = _pool_at_rot(region_pool.get(lv) or {}, "")
            if items:
                lines.append(f"{_BOUNTY_HEAD_PREFIX}{_lv_txt(lv)}")
                lines.append("　　" + _render_pool_rewards(items))
        if len(lines) == start + 1:
            lines.pop()
            if semantic:
                semantic.sections.pop(start)
                semantic.section_timers.pop(start, None)
                semantic.records.pop()
        return lines

    current_hub = None
    for i, b in enumerate(bounties):
        hub_id = b.get("hub") or ""
        if pool_key == "TauFornax" and hub_id and (hub_id, b.get("route")) != current_hub:
            hub_label = fornax_hub_label(hub_id, b.get("route"))
            if current_hub is None:
                _bounty_region(lines, semantic, f"{title} · {hub_label}", expiry, tag)
            else:
                _bounty_region(lines, semantic, hub_label, "", tag)
            current_hub = (hub_id, b.get("route"))
        lv = b.get("pool_tier") or (tiers[i] if i < len(tiers) else (tiers[-1] if tiers else ""))
        node_key = b.get("node") or ""
        facts = oracle_bounty_facts(b)
        node_name = facts["node"]
        lv_txt = _lv_txt(lv)
        cname = _one_word(facts["name"])
        goal = facts["desc"]
        # 档位行三段染色（2026-10-02 维护者定色）：段1 = 类型（圣所/扎里曼，
        # 渲染层行首类型色青）/ 节点名（1999，⟦c⟧ 整段蓝 —— 节点名里的派系词
        # 「炽蛇军」必须跟整体同色，不能被派系词表单独染橙）；
        # 段2 = 挑战名（⟦v⟧ 紫，沿用早期三段切分的挑战名配色）；
        # 段3 = 目标（⟦w⟧ 白）。段2/段3 打标记由渲染层直绘，不走语义 token。
        segs: list[str] = []
        mtype = ""
        if pool_key == "HexCity" or not facts["node_known"]:
            label = node_name or de_worldstate._node_name(node_key) or ui("term.missing")
            segs.append(f"⟦c⟧{label}⟦/c⟧")
        if pool_key != "HexCity":
            mtype = _one_word(facts["mission"])
            if mtype:
                segs.append(mtype)
        if cname:
            segs.append(f"⟦v⟧{cname}⟦/v⟧")
        if goal:
            segs.append(f"⟦w⟧{goal}⟦/w⟧")
        head = " ".join(segs)
        if head:
            if semantic and mtype:
                semantic.mission_prefixes[len(lines)] = mtype
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{head}｜{lv_txt}")
        else:
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{lv_txt}")
        items = _pool_at_rot(region_pool.get(lv) or {}, rot)
        if items:
            lines.append("　　" + _render_pool_rewards(items))
    if pool_key == "TauFornax" and any(b.get("route") for b in bounties):
        lines.append(ui("bounty.route_note"))
    return lines


# 各地区点位块的来源注脚（口径随地区不同，别用同一句）
_TENT_NOTE_EN = {
    "Ostrons": "※ Small tents = the current bounties at the three Plains camps (derived from the DE world seed, matches the game); blue text = fast tasks",
    "Solaris United": "※ Current bounties at the seven Orb Vallis locations (derived from the DE world seed, matches the game)",
}
_TENT_NOTE = {
    # 「蓝字」对应 render._TENT_BLUE_TASKS（攻略推荐的四个快速任务）；文字输出由 render 换成「（快速）」标注。
    "Ostrons": "※ 小帐篷 = 平野三处营地的当前赏金（按 DE 世界种子推算，与游戏内一致）；"
    "蓝字 = 快速任务",
    "Solaris United": "※ 以上为金星七处赏金点位的当前赏金（按 DE 世界种子推算，与游戏内一致）；"
    "「未定名」= 官方简中尚未翻译该点位",
}


def _tent_lines(
    syndicates, region: str = "Ostrons", location_bounties: Optional[dict] = None
) -> list[str]:
    """某地区的**点位级**当前赏金（详情卡专用；推算见 core/tents.py）。

    2026-09-24 双向对拍一致后才上卡：地球 W4 与沃沃截图 9/9 格、W5 与
    oracle.browse.wf 独立实现 15/15 点位（含金星 7 / 火卫二 5）。**当前只出地球**：
    金星点位不展示（卡面改列深矿钢铁档奖励）、火卫二缺官方译名。
    种子缺失时使用 Oracle 当前轮次的数据。

    ★ 地区由调用方传 **syndicate 键**（`tents.REGIONS` 的键），凡在 REGIONS 里登记
    的地区都会自动出块 —— 新增地区只需往 `tents.REGIONS` 加一项（见该文件注释）。
    """
    seed = _tents.seed_of(syndicates)
    rows = _tents.region_locations(region, seed, location_bounties)
    if not rows:
        return []
    # ★ 2026-10-02 改版（维护者要求）：纵列改**底部横向三块**——每点位
    # 「标题｜任务…」用 ⟦tents⟧ 分隔串成一行机器行，渲染层拆块画框 +
    # 蓝色高亮指定任务；文本模式由 render.text_card 展开回纵列。
    # ⚠️ 机器行内不要再出现全角空格 —— 渲染层 _split_cells 按它切列。
    out = ["⟦tents⟧" + "⟦tents⟧".join(f"{label}｜{'｜'.join(names)}" for label, names in rows)]
    if seed is None:
        out.append(
            ui("bounty.oracle_note_ostrons" if region == "Ostrons" else "bounty.oracle_note")
        )
        return out
    out.append(
        ui("bounty.tents_" + region.lower().replace(" ", "_"))
        if i18n.uses_tc_pack() and region in _TENT_NOTE
        else (_TENT_NOTE_EN if i18n.is_en() else _TENT_NOTE).get(region)
        or ui("bounty.tents_default_note")
    )
    return out


def _heist_block(title: str) -> list[str]:
    """「赏金 抢劫」：金星抢劫奖励池（DE 不下发抢劫轮换，列官方导出池）。"""
    pool = (_BOUNTY_POOLS.get("Solaris United") or {}).get("抢劫") or {}
    rots = [r for r in ("A", "B", "C") if pool.get(r)]
    if not rots:
        return [
            ui("bounty.heist_section", v1=title),
            ui("bounty.heist_unavailable"),
        ]
    same = all(pool[r] == pool[rots[0]] for r in rots)
    items: list = []
    for r in rots[:1] if same else rots:
        for t in pool[r]:
            if t not in items:
                items.append(t)
    return [
        ui("bounty.heist_section", v1=title),
        "　　" + _render_pool_rewards(items),
        ui("bounty.heist_note_same" if same else "bounty.heist_note_merged"),
    ]


def fmt_bounties(
    syndicates: Iterable[dict],
    keyword: str = "",
    cycle: Optional[dict] = None,
    *,
    location_bounties: Optional[dict] = None,
    semantic: CardPage | None = None,
    region_id: str | None = None,
) -> tuple[str, list[str]]:
    """赏金：裸指令 = 一览（地区分组 + 轮换行 + 高等级档），带地区词 = 详情。

    **一览（无参）**：每地区「◆ 地区　剩X」+「MOD/债券/部件 轮换」行 +
    该地区末尾几个档（DE 下发顺序里钢铁之路 / 合一众 / 隔离库排在最后，
    正是玩家关心的）；扎里曼 / 实验室 / 1999 另给「任务：挑战 · 目标」。
    一览**不列每档奖励**，也**不联网取 oracle**（拿不到轮次就按 A/B/C 合并）。

    **详情（「赏金 地球」等）**：地区横幅 + 每档「任务名｜N-M级｜标签」
    + 该档**完整奖励**（含现金匣 / 内融核心，不过滤——过滤会让人以为漏了）。

    奖励着色标记：▣ 部件/蓝图（橙金）、★ MOD（亮金）。

    **关键词无法识别时明确报错**，而不是把全部板倒出来
    （旧行为：用户随便发个词就拿到一整屏所有地区的池子，看起来像乱码）。

    关键词表只收 DE 数据里**确实存在**的地区/活动名：「深坑」这类查不到来源的
    别名已于 2026-09-12 删除（维护者要求），发了会落到「未识别地区」提示。
    """
    cycle = cycle or {}
    oracle = cycle.get("bounties") or {}

    target = "Solaris United" if region_id in {"deep_mines", "heist"} else region_id
    tc_focus_id = region_id if region_id in {"deep_mines", "heist"} else ""
    btitle = ui("bounty.title")
    _kl = (keyword or "").lower()
    if keyword and not target:
        from .parser import tc_filter, tc_filter_tokens

        hit = tc_filter("bounty", "region", keyword)
        if not hit:
            for tok, rid in sorted(
                tc_filter_tokens("bounty", "region").items(),
                key=lambda kv: len(kv[0]),
                reverse=True,
            ):
                if tok in keyword:
                    hit = rid
                    break
        if hit in {"deep_mines", "heist"}:
            target = "Solaris United"
            tc_focus_id = hit
        elif hit:
            target = hit
    if keyword and not target:
        for k, v in _CONTINENT_TARGET.items():
            if k in keyword or (k.isascii() and k in _kl):
                target = v
                break
        if target is None:
            return (
                btitle,
                [
                    ui("bounty.unknown_region", v1=keyword),
                    ui("bounty.region_examples"),
                ],
            )

    lines: list[str] = []
    boards: set = set()
    detailed = target is not None
    # ★ 2026-10-11：「深矿」「抢劫」聚焦到对应档位（旧行为：等同「赏金 金星」整板）
    focus = (
        ("深矿" if tc_focus_id == "deep_mines" else "抢劫" if tc_focus_id == "heist" else "")
        or next((w for w in ("深矿", "抢劫") if w in keyword), "")
        or ("深矿" if ("nokko" in _kl or "deep mine" in _kl) else "")
        or ("抢劫" if "heist" in _kl else "")
        if target == "Solaris United"
        else ""
    )
    rot = cycle.get("rot", "")
    rot = rot.strip() if isinstance(rot, str) else ""
    expiry = bounty_expiry(cycle.get("expiry"))
    cyc_expiry = expiry.isoformat() if expiry else ""
    community_shown = False  # 本卡是否真的画了社区观测档（注脚按此出现）

    # DE 下发的地区先建索引，便于按剧情顺序取用
    de_by_synd: dict[str, dict] = {}
    for s in syndicates or []:
        synd = de_worldstate._syndicate_display(s.get("syndicateKey")) or s.get("syndicate")
        if synd in _BOUNTY_POOLS:
            boards.add(synd)
            de_by_synd[synd] = s

    # 熔城（TauFornaxSyndicate）：DE 下发世界种子，本地确定性推算三据点 12 档赏金。
    fornax_seed, fornax_expiry = _tents.fornax_seed_of(syndicates)
    fornax_list = oracle.get("TauFornaxSyndicate") or (
        _tents.fornax_bounties(fornax_seed) if fornax_seed is not None else []
    )

    for pool_key in _BOUNTY_REGION_ORDER:
        boards.add(pool_key)
        if target and pool_key != target:
            continue
        title = _synd_title(pool_key)
        tag = _ORACLE_TAGS.get(pool_key)
        if tag is not None:
            # ② DE 不下发 Jobs、靠 oracle 或世界种子推算节点与挑战的地区
            bounty_list = fornax_list if pool_key == "TauFornax" else (oracle.get(tag) or [])
            region_expiry = (fornax_expiry or cyc_expiry) if pool_key == "TauFornax" else cyc_expiry
            if detailed:
                _oracle_region_block(
                    pool_key, tag, title, bounty_list, rot, region_expiry, lines, semantic
                )
            else:
                _oracle_summary(
                    pool_key, tag, title, bounty_list, rot, region_expiry, lines, semantic
                )
            continue
        # ① DE 直接下发 Jobs 的地区：地球 / 金星 / 火卫二
        s = de_by_synd.get(pool_key)
        jobs = (s or {}).get("jobs") or []
        if not jobs:
            continue
        if detailed and focus == "抢劫":
            lines.extend(_heist_block(title))
            continue
        if detailed and focus == "深矿":
            jobs = [j for j in jobs if "NokkoColony" in (j.get("rewardTable") or "")]
            if not jobs:
                lines.append(ui("bounty.no_deep_mines", v1=title))
                continue
        if detailed:
            _region_block(pool_key, title, jobs, (s or {}).get("expiry", ""), lines, semantic)
            if any(j.get("source") == "community" for j in jobs):
                community_shown = True
            if focus:
                continue
            if pool_key in _tents.REGIONS and _tents.on_card(pool_key):
                lines.extend(_tent_lines(syndicates, pool_key, location_bounties))
        else:
            _region_summary(pool_key, title, jobs, (s or {}).get("expiry", ""), lines, semantic)

    if not lines:
        have = [_synd_title(x) for x in sorted(boards)]
        return (
            btitle,
            [
                ui(
                    "bounty.region_not_found",
                    boards=ui("common.list_separator").join(have) or ui("common.none"),
                ),
                ui("bounty.unreported_rotation"),
            ],
        )
    if detailed:
        lines.append(ui("bounty.reward_note"))
        if community_shown:
            # 社区观测档的轮次无从得知（DE 不下发该档）→ 卡面直接说明列的是全轮次；
            # 深矿档另有两件必须说清的事（都是 2026-09-26 实测/官方导出对拍结论）：
            #   ① 任务名在三个任务间轮换（沃沃 10:51 显示「解放小动物」，用户 10:5x 是
            #      「企业重组」）⇒ 档名不写死任务，这里说明轮换集合；
            #   ② 社区版（沃沃）该档另含金星资源 ×20，而**官方钢铁表不含资源项**
            #      （实测：普通 A/B/C 各带一种资源，Steel/SteelB/SteelC 一个都没有）。
            lines.append(ui("bounty.community_observed_note"))
    else:
        lines.append(ui("bounty.overview_legend"))
        lines.append(ui("bounty.overview_detail_tip"))
    return (btitle, lines)


# 结合仪式目标的官方简中名（静态表，**39/39 全覆盖**）。
#
# 译名是 **DE 游戏内官方文本**（Simaris 商店 / 图鉴里显示的简中名词），
# 本表为人工转录的事实清单：远古干扰者=Ancient Disruptor、行刑者=Hellion、
# 恶徒=Trooper、禁卫军=Guardsman、痈裂者=Boiler…（英文侧来自 DE 公开导出
# 与结合仪式目标池；DE 导出里没有成套的单位名表，故手工整理）。
# 目标清单本身是静态的（39 种），不会过期。
_SYNTH_ZH = {
    "Ancient Disruptor": "远古干扰者",
    "Ancient Healer": "远古治愈者",
    "Boiler": "痈裂者",
    "Brood Mother": "病变虫母",
    "Charger": "疾冲者",
    "Crawler": "爬行者",
    "Leaper": "奔跳者",
    "Runner": "狂奔者",
    "Swarm-Mutalist MOA": "异融胞群恐鸟",
    "Anti MOA": "逆进恐鸟",
    "Crewman": "船员",
    "Elite Crewman": "精英船员",
    "Nullifier Crewman": "虚能船员",
    "MOA": "恐鸟",
    "Fusion MOA": "熔岩恐鸟",
    "Arid Eviscerator": "沙漠开膛者",
    "Ballista": "弩炮",
    "Bombard": "轰击者",
    "Butcher": "屠夫",
    "Commander": "指挥官",
    "Drahk Master": "爪喀驯兽师",
    "Eviscerator": "开膛者",
    "Guardsman": "禁卫军",
    "Heavy Gunner": "重型机枪手",
    "Hellion": "行刑者",
    "Lancer": "枪兵",
    "Napalm": "火焰轰击者",
    "Scorch": "怒焚者",
    "Scorpion": "天蝎",
    "Seeker / Frontier Seeker": "追踪者/前线追踪者",
    "Shield Lancer": "盾枪兵",
    "Trooper": "骑兵",
    "Corrupted Ancient": "远古堕落者",  # INTL
    "Corrupted Bombard": "堕落轰击者",  # INTL
    "Corrupted Butcher": "堕落屠夫",  # INTL
    "Corrupted Crewman": "堕落船员",  # INTL
    "Corrupted Heavy Gunner": "堕落重型机枪手",  # INTL
    "Corrupted Lancer": "堕落枪兵",  # INTL
    "Corrupted Nullifier": "堕落虚能者",  # INTL
}


def fmt_synth_targets(
    targets: Iterable[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """结合仪式目标。

    Args:
        targets: ``_parse_synth`` 的产物。
    """
    lines = []
    for t in targets or []:
        if not t.get("active"):
            continue
        place = t.get("node") or t.get("mission", "")
        mtype = mission_cn(t.get("type") or t.get("mission", ""))
        fac = t.get("faction", "")
        name = (t.get("name") or "?").strip()
        zh = None if i18n.is_en() else _SYNTH_ZH.get(name)
        if not zh and not i18n.is_en():
            # 「XXX [Research]」是 Simaris 结合扫描器里的**研究变体**标记，
            # 静态库里存的是基底名（Anti MOA / Lancer / Crewman …），
            # 所以剥掉后缀再查一次、并把标记译作「研究版」。
            # 不这样处理时这 7 条会整条回落成英文（维护者 2026-09-17 反馈
            # 「汉化缺失」的根因）。
            _m = re.match(r"^(?P<base>.+?)\s*\[Research\]$", name)
            if _m:
                _base_zh = _SYNTH_ZH.get(_m.group("base").strip())
                if _base_zh:
                    zh = f"{_base_zh}·研究版"
        # 中文优先，英文名留着便于对照（结合扫描器里看到的标记还是英文）
        shown = f"{zh}（{name}）" if zh else name  # 英文模式 zh 恒为空，直接显示官方英文名
        # ★ 2026-09-27 列对齐：第二格原来把「节点·类型（派系）」整块当一列 ⇒
        #   节点列左边界随名称长短抖动（用户截图实证）。拆成
        #   「名称 / 节点 / 类型（派系）」三列，进渲染层的列对齐。
        if i18n.uses_tc_pack():
            base = name.removesuffix(" [Research]")
            shown = ui("common.list_separator").join(
                term("asset:synthesis/" + member.casefold(), "name", official_en=member).display()
                for member in base.split(" / ")
            )
            if base != name:
                shown += ui("synthesis.research")
        tail = ui("synthesis.mission_faction", mission=mtype, faction=fac) if fac else mtype
        lines.append((shown, place, tail))
    title = ui("synthesis.title")
    if not lines:
        return (title, [ui("synthesis.empty")])
    card = semantic or CardPage("synthtargets", "synthesis", "SIMARIS TARGETS")
    out = []
    card.summary(out, ui("synthesis.count", v1=len(lines)))
    card.heading(out, ui("synthesis.list"))
    table = card.table(
        out, ("name", "node", "mission_faction"), ui("synthesis.columns").lstrip("　").split("　")
    )
    for cells in lines:
        table.append(out, cells)
    return title, out


_CONSTRUCTION_KEYS = {
    "Balor Fomorian": (
        "/Lotus/Language/G1Quests/FomorianRevengeBattleName",
        "/Lotus/Language/Menu/Profile_SabotageEvent",
    ),
    "Razorback Armada": (
        "/Lotus/Language/Menu/CorpusRazorbackProject",
        "/Lotus/Language/Menu/CorpusRazorbackProject",
    ),
}


def fmt_construction(data: Optional[dict]) -> tuple[str, list[str]]:
    """舰队建造进度 + 当前态势。

    只说百分比没有意义 —— 需要交代「这意味着什么、到 100% 会发生什么、现在有没有在打」。

    Args:
        data: ``_parse_construction`` 的产物。
    """
    title = ui("construction.title")
    if not data:
        return (title, [ui("construction.unavailable")])
    projects = data.get("projects") or []
    assaults = data.get("assaults") or []
    S = "　"
    lines: list[str] = []
    notes: list[str] = []

    if assaults:
        lines.append(ui("construction.active", v1=len(assaults)))
        for a in assaults:
            extra = []
            if a.get("health") is not None:
                extra.append(ui("construction.health", v1=f"{a['health'] * 100:.0f}"))
            if a.get("expiry"):
                extra.append(_left(countdown(a["expiry"])))
            assault_name = a["name"]
            if i18n.uses_tc_pack():
                project_key = _CONSTRUCTION_KEYS.get(a.get("en"), ())
                if project_key:
                    assault_name = language_term(project_key[0]).text
            notes.append(
                ui(
                    "construction.assault_line",
                    name=assault_name,
                    victim=a["victim"] or ui("construction.relay_fallback"),
                )
                + ("｜" + "｜".join(extra) if extra else "")
            )
    elif data.get("assaults_unknown"):
        lines.append(ui("construction.status_unknown"))
    else:
        lines.append(ui("construction.inactive"))

    if projects:
        lines += [
            ui("construction.projects"),
            ui("construction.columns"),
        ]
    for p in projects:
        fac = faction_name(
            {"Grineer": "FC_GRINEER", "Corpus": "FC_CORPUS"}.get(p["faction"], p["faction"])
        )
        if i18n.uses_tc_pack():
            project_key = _CONSTRUCTION_KEYS.get(p.get("en"), ())
            name, event = (
                (language_term(key).text for key in project_key)
                if project_key
                else (p["name"], p["event"])
            )
            lines.append(
                ui(
                    "construction.project",
                    name=name,
                    faction=fac,
                    progress=f"{p['pct']:.0f}",
                    event=event,
                )
            )
        else:
            lines.append(
                (
                    f'· {p["en"] or p["name"]}{S}{fac}{S}{p["pct"]:.0f}%{S}"{p["event"]}" Tactical Alert'
                    if i18n.is_en()
                    else f"· {p['name']}（{p['en']}）{S}{fac}{S}{p['pct']:.0f}%{S}「{p['event']}」战术警报"
                )
            )

    if (
        any(p.get("source") == "de" and not p["en"] for p in projects)
        and i18n.current_lang() != "zh"
    ):
        lines.append(ui("construction.unnamed_source"))
    if not projects and not assaults:
        lines.append(ui("construction.zero"))

    lines += notes
    lines.append(
        ui("construction.progress_note")
        if i18n.uses_tc_pack()
        else (
            "※ Progress is server-wide: supporting Grineer in invasions builds the Balor Fomorian, "
            "supporting Corpus builds the Razorback Armada; during the Tactical Alert that faction "
            "attacks a relay and it ends when hull integrity reaches 0%, then progress resets and accumulates again"
            if i18n.is_en()
            else "※ 建造进度为全服累计：入侵任务中支持 Grineer 计入巴罗尔巨人战舰、"
            "支持 Corpus 计入利刃豺狼舰队；战术警报期间该阵营攻击一座中继站，把舰体完整度打到 0% "
            "即结束，进度归零重新累积"
        )
    )
    return (title, lines)


_ACRITHIS_EN = {
    "Kuva": "Kuva",
    "FormaBlueprint": "Forma Blueprint",
    "RawMeleeRandomMod": "Melee Riven Mod",
    "RawPistolRandomMod": "Pistol Riven Mod",
    "RawRifleRandomMod": "Rifle Riven Mod",
    "RawShotgunRandomMod": "Shotgun Riven Mod",
    "RawSentinelWeaponRandomMod": "Companion Weapon Riven Mod",
    "WeaponPrimaryArcaneUnlocker": "Primary Arcane Adapter",
    "WeaponSecondaryArcaneUnlocker": "Secondary Arcane Adapter",
    "UtilityUnlocker": "Exilus Warframe Adapter",
    "WeaponUtilityUnlocker": "Exilus Weapon Adapter",
    "OrokinCatalystBlueprint": "Orokin Catalyst Blueprint",
    "OrokinReactorBlueprint": "Orokin Reactor Blueprint",
}

# 言录使周常池的官方简中名（bin 2，13 件；与参考卡一致：
# 主要武器赋能槽连接器 / Forma 蓝图 / 赤毒 / 手枪裂罅 MOD…）
_ACRITHIS_ZH = {
    "Kuva": "赤毒",
    "FormaBlueprint": "Forma 蓝图",
    "RawMeleeRandomMod": "近战裂罅 MOD",
    "RawPistolRandomMod": "手枪裂罅 MOD",
    "RawRifleRandomMod": "步枪裂罅 MOD",
    "RawShotgunRandomMod": "霰弹枪裂罅 MOD",
    "RawSentinelWeaponRandomMod": "守护武器裂罅 MOD",
    "WeaponPrimaryArcaneUnlocker": "主要武器赋能槽连接器",
    "WeaponSecondaryArcaneUnlocker": "次要武器赋能槽连接器",
    "UtilityUnlocker": "战甲特殊功能槽连接器",
    "WeaponUtilityUnlocker": "武器特殊功能槽连接器",
    "OrokinCatalystBlueprint": "奥罗金催化剂蓝图",
    "OrokinReactorBlueprint": "奥罗金反应堆蓝图",
}


def fmt_acrichis_week(data: dict) -> tuple[str, list[str]]:
    """言录使**本周货单**（社区维护快照，含价格）。

    重置规则见 ``core/data/rotations.json`` 的 ``acrichis.reset_*``：
    wiki《Acrithis》**实时**页面写的是「Resets every **Monday** 0:00 UTC」，
    与其它周常同点（Update 32.3 起统一到周一）。实际刷新时刻按显示时区格式化。
    """
    S = "　"
    items = data.get("items") or []
    rows = []
    for it in items:
        nm = it.get("name") or "?"
        if i18n.uses_tc_pack():
            english = it.get("official_en") or ""
            nm = (
                term(it["path"], "name", official_en=english).display()
                if it.get("path")
                else official_item_display(nm, official_en=english)
            )
        qty = f" ×{it['qty']}" if int(it.get("qty", 1) or 1) != 1 else ""
        # 结算货币是 Pathos Clamp，官方简中为**「苦栓」**
        # （/Lotus/Language/Duviri/DuviriDragonDropItemName），
        # 2026-09-17 维护者指正；此前误写成「精华」。
        rows.append(
            (
                f"· {nm}{qty}{S}{it.get('price', '?')} Pathos Clamps"
                if i18n.is_en()
                else f"· {nm}{qty}{S}{it.get('price', '?')} 苦栓"
            )
            if not i18n.uses_tc_pack()
            else ui(
                "acrichis.item",
                name=nm + qty,
                price=it.get("price", "?"),
                currency=language_term(
                    "/Lotus/Language/Duviri/DuviriDragonDropItemName", official_en="Pathos Clamps"
                ).display(),
            )
        )
    nxt = data.get("next_reset") or data.get("expiry")
    head = ui("acrichis.count", v1=len(items))
    if nxt:
        head += ui("acrichis.refresh", remaining=_left(countdown(nxt)))
        when = format_time(nxt)
        if when:
            head += ui("acrichis.when_parens", when=when)
    lines = [head]
    if rows:
        lines += [
            ui("acrichis.inventory"),
            ui("acrichis.columns"),
            *rows,
        ]
    if data.get("_price_note"):
        lines.append("※ " + data["_price_note"])
    lines.append(ui("acrichis.snapshot_note"))
    vendor = _acrichis_vendor_name()
    return (ui("acrichis.week_title", vendor=vendor), lines)


def _acrichis_vendor_name() -> str:
    if i18n.uses_tc_pack():
        return language_term("/Lotus/Language/Labels/MapLegend_Archivist").text
    return "Acrithis" if i18n.is_en() else "言录使（Acrithis）"


_ACRITHIS_TC_KEYS: dict[str, tuple[str, ...]] = {
    "Kuva": ("/Lotus/Language/Items/Kuva",),
    "FormaBlueprint": (
        "/Lotus/Language/Items/Forma",
        "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    ),
    "RawMeleeRandomMod": ("/Lotus/Language/Omega/OmegaMeleeMod",),
    "RawPistolRandomMod": ("/Lotus/Language/Omega/OmegaPistolMod",),
    "RawRifleRandomMod": ("/Lotus/Language/Omega/OmegaRifleMod",),
    "RawShotgunRandomMod": ("/Lotus/Language/Omega/OmegaShotgunMod",),
    "RawSentinelWeaponRandomMod": ("/Lotus/Language/Omega/OmegaRifleMod_Sentinel",),
    "WeaponPrimaryArcaneUnlocker": ("/Lotus/Language/Weapons/WeaponPrimaryArcaneUnlockerName",),
    "WeaponSecondaryArcaneUnlocker": ("/Lotus/Language/Weapons/WeaponsecondaryArcaneUnlockerName",),
    "UtilityUnlocker": ("/Lotus/Language/Items/UtilityUnlocker",),
    "WeaponUtilityUnlocker": ("/Lotus/Language/Items/WeaponUtilityUnlocker",),
    "OrokinCatalystBlueprint": (
        "/Lotus/Language/Items/OrokinCatalyst",
        "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    ),
    "OrokinReactorBlueprint": (
        "/Lotus/Language/Items/OrokinReactor",
        "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    ),
}


def fmt_acrichis(
    data: Optional[dict], stale: bool = False, pending: bool = False
) -> tuple[str, list[str]]:
    """言录使（Acrithis）商品**池**。

    ⚠️ DE 不下发每周实际卖哪 5 件（``AcrithisVendorManifest`` 只有池子 + 权重，
    ``numRandomItemPrices`` 说明价格也是每周期随机 roll）。所以这里给的是
    「周常槽会出什么、权重多少」—— 参考机器人那张「本周 5 件」是它自己维护的
    快照，我们不做没有来源的数据。

    ``stale=True`` 表示本周货单快照已过期（此时展示的是候选池），
    必须**明确说出来**，不能让人误以为这就是本周实际在卖的 5 件。
    """
    if pending:
        title, lines = fmt_acrichis(data, stale=False)
        return title + ui("acrichis.pending_suffix"), [
            ui("acrichis.pending_status"),
            *lines,
        ]
    bins = (data or {}).get("bins") or {}
    weekly = bins.get("2") or []
    _stale_sfx = ui("acrichis.stale_suffix")
    vendor = _acrichis_vendor_name()
    if not weekly:
        lines = [ui("acrichis.pool_empty")]
        # ★ 过期提示不能因为「池子也没数据」就被吞掉 —— 那正是最容易让人
        #   以为「查到了」的场景
        if stale:
            lines.append(ui("acrichis.stale_check_ingame"))
        return (ui("acrichis.vendor_title", vendor=vendor) + (_stale_sfx if stale else ""), lines)
    S = "　"
    n_daily = sum(len(bins.get(b) or []) for b in ("0", "1", "3"))
    lines = [
        ui("acrichis.status_stale" if stale else "acrichis.status_pool"),
        ui("acrichis.daily_slots", count=n_daily),
        ui("acrichis.weekly_pool"),
        ui("acrichis.pool_columns"),
    ]
    for it in weekly:
        if i18n.uses_tc_pack():
            en_key = it.get("en") or ""
            keys = _ACRITHIS_TC_KEYS.get(en_key)
            if keys:
                nm = " ".join(language_term(k).text for k in keys)
            else:
                nm = official_item_display(
                    _ACRITHIS_EN.get(en_key, en_key), it.get("name") or en_key or "?"
                )
        elif i18n.is_en():
            nm = _ACRITHIS_EN.get(it.get("en") or "", it.get("en") or it.get("name") or "?")
        else:
            nm = _ACRITHIS_ZH.get(it.get("en") or "", it.get("name") or it.get("en") or "?")
        qty = f" ×{it['qty']}" if int(it.get("qty", 1) or 1) != 1 else ""
        lines.append(f"· {nm}{qty}{S}{it.get('pct', 0)}%")
    if stale:
        lines.append(ui("acrichis.stale_pool_note"))
    else:
        lines.append(ui("acrichis.random_price_note"))
    return (
        ui("acrichis.pool_title", vendor=vendor) + (_stale_sfx if stale else ""),
        lines,
    )


# 渡域材料有语言键，但部分没有物品资产绑定。
_NATAHGASA_RESOURCE_KEYS = {
    "Chips": "TauFornaxResourceChipsName",
    "Hive-Drowned Core": "TauFornaxResourceHiveDrownedCoreName",
    "Sentient Vitalizer": "TauFornaxResourceSentientVitalizerName",
    "Distilled Lashali": "TauPeritaResourceUncommonName",
    "Hydraulystic Fluid": "TauFornaxResourceHydraulysticFluidName",
    "Lastbloom Signet": "TauFornaxResourceLastbloomSignetName",
    "Universal Amniotika": "TauFornaxResourceUniversalAmniotikaName",
    "Chimeric Distillate": "TauFornaxResourceChimericDistillateName",
}


def _natahgasa_vendor_name() -> str:
    if i18n.uses_tc_pack():
        name = language_term("/Lotus/Language/TauMafia/NatahgasaName")
        if name.resolved_locale == "tc":
            return name.display()
    return ui("natahgasa.vendor")


def fmt_natahgasa_week(
    data: dict, *, stale: bool = False, next_reset: str = ""
) -> tuple[str, list[str]]:
    """娜塔喀萨（Natahgasa）周常商店货单（当周或明确标明的上期过期缓存）。

    输出商品、每包数量、各项材料及消耗、更新时间、下次刷新；
    角标份数（badge_count）、周限购（weekly_limit）与个人剩余（personal_remaining）分开，未知留空。
    """
    from .api_client import natahgasa_items_ok

    S = "　"
    items = data.get("items")
    if not isinstance(items, list):
        return fmt_natahgasa_pending(next_reset=next_reset)
    rows: list[str] = []
    for it in items:
        if not natahgasa_items_ok([it])[0]:
            continue
        en = str(it.get("en") or "")
        zh = str(it.get("name") or en or "?")
        if i18n.uses_tc_pack():
            nm = official_item_display(en, official_en=en or zh)
        elif i18n.is_en():
            nm = en or zh
        else:
            nm = zh
        pack_qty = it.get("pack_qty")
        qty_s = (
            f" ×{pack_qty:,}"
            if isinstance(pack_qty, int) and not isinstance(pack_qty, bool) and pack_qty > 0
            else ""
        )
        badge = it.get("badge_count")
        badge_s = (
            f" [{badge}]"
            if isinstance(badge, int) and not isinstance(badge, bool) and badge > 0
            else ""
        )
        limit = it.get("weekly_limit")
        limit_s = (
            ui("natahgasa.weekly_limit", limit=limit)
            if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0
            else ""
        )
        rem = it.get("personal_remaining")
        rem_s = (
            ui("natahgasa.personal_remaining", remaining=rem)
            if isinstance(rem, int) and not isinstance(rem, bool) and rem >= 0
            else ""
        )
        cost_parts: list[str] = []
        for c in it["costs"]:
            c_en = str(c.get("en") or "")
            c_zh = str(c.get("name") or c_en or "?")
            if i18n.uses_tc_pack():
                key = _NATAHGASA_RESOURCE_KEYS.get(c_en)
                c_nm = (
                    language_term(f"/Lotus/Language/TauMafia/{key}", official_en=c_en).display()
                    if key
                    else official_item_display(c_en, official_en=c_en or c_zh)
                )
            elif i18n.is_en():
                c_nm = c_en or c_zh
            else:
                c_nm = c_zh
            c_qty = c.get("qty")
            q_txt = (
                f"{c_qty:,}"
                if isinstance(c_qty, int) and not isinstance(c_qty, bool)
                else str(c_qty)
            )
            cost_parts.append(f"{c_nm} ×{q_txt}")
        rows.append(f"· {nm}{qty_s}{badge_s}{limit_s}{rem_s}{S}{' + '.join(cost_parts)}")
    if not rows:
        return fmt_natahgasa_pending(next_reset=next_reset)

    head = ui("natahgasa.stale_count" if stale else "natahgasa.count", v1=len(rows))
    obs = str(data.get("observed") or "").strip()
    if obs:
        head += ui("natahgasa.updated", when=obs)
    nxt = next_reset or ("" if stale else (data.get("next_reset") or data.get("expiry") or ""))
    if nxt:
        head += ui("natahgasa.refresh", remaining=_left(countdown(nxt)))
        when = format_time(nxt)
        if when:
            head += ui("natahgasa.when_parens", when=when)
    lines = [head]
    if rows:
        lines += [
            ui("natahgasa.stale_inventory" if stale else "natahgasa.inventory"),
            ui("natahgasa.columns"),
            *rows,
        ]
    lines.append(ui("natahgasa.stale_note" if stale else "natahgasa.snapshot_note"))
    vendor = _natahgasa_vendor_name()
    title = ui("natahgasa.week_title", vendor=vendor) + (
        ui("natahgasa.stale_suffix") if stale else ""
    )
    return (title, lines)


def fmt_natahgasa_pending(next_reset: str = "") -> tuple[str, list[str]]:
    """娜塔喀萨周商店等待更新（尚无本地缓存或未获取到本周有效快照）。"""
    head = ui("natahgasa.pending_status")
    if next_reset:
        head += ui("natahgasa.refresh", remaining=_left(countdown(next_reset)))
        when = format_time(next_reset)
        if when:
            head += ui("natahgasa.when_parens", when=when)
    vendor = _natahgasa_vendor_name()
    return (
        ui("natahgasa.week_title", vendor=vendor) + ui("natahgasa.pending_suffix"),
        [head, ui("natahgasa.pending_note")],
    )


def fmt_incursions(data: Optional[dict]) -> tuple[str, list[str]]:
    """钢铁之路侵袭（每日 6 个钢路节点，重置后换一批）。

    节点等级 = 原节点等级 + 100（钢路规则）；任务类型用节点的官方简中
    ``nodes_zh[key]["type"]``（ExportRegions 直出）。行按「类型/派系/等级/地点」
    四格用全角空格分开，渲染层开列对齐（_table_mode）。
    """
    nodes = (data or {}).get("nodes") or []
    title = game_label(
        "/Lotus/Language/Labels/SteelPathDailies", "钢铁之路侵袭", "Steel Path Incursions"
    )
    if not nodes:
        return (
            title,
            [ui("incursions.empty")],
        )
    nz = _de_zh("nodes_zh.json")
    sol = _de_zh("solNodes.json")
    lines = []
    for key in nodes:
        info = nz.get(key) or {}
        s = sol.get(key) or {}
        mtype = info.get("type") or mission_cn(s.get("type") or "")
        fac = _enemy_display(s.get("enemy") or "") or "—"
        lv = _steel_level(str(info.get("level") or ""))
        place = f"{info.get('system', '?')}-{info.get('name', key)}"
        if i18n.uses_tc_pack():
            mtype = de_worldstate.fissure_mission(key, s.get("type") or "")[0]
            fac = faction_name(s.get("enemy") or "") or "—"
            place = de_worldstate._node_name(key)
        lines.append(f"· {mtype}　{fac}　{lv}　{place}")
    _cd = countdown(data.get("expiry") or "")
    lines = [
        ui(
            "incursions.summary",
            count=f"{len(nodes)}",
            remaining=_left(_cd),
        ),
        ui("incursions.section"),
        ui("incursions.columns"),
        *lines,
        ui(
            "incursions.note",
            currency=game_label(
                "/Lotus/Language/Resources/SteelEssence", "钢铁精华", "Steel Essence"
            ),
        ),
    ]
    return (title, lines)


def _steel_level(level: str) -> str:
    """「5-7」→「105-107」；单个数字也兼容。"""
    parts = level.replace("级", "").split("-")
    try:
        nums = [int(p) for p in parts if p.strip()]
    except ValueError:
        return level
    if not nums:
        return level
    if len(nums) == 1:
        return ui("bounty.level_single", level=nums[0] + 100)
    return ui("bounty.level_range", low=nums[0] + 100, high=nums[-1] + 100)


def _enemy_display(enemy: str) -> str:
    """solNodes 的 enemy 字段 -> 展示名（与裂隙卡同一套规则）。"""
    e = (enemy or "").strip()
    if not e or e in ("Tenno", "Duviri"):
        return ""
    if e.casefold() == "crossfire":
        return faction_name(e)
    if i18n.is_en():
        return e
    return _FACTION_ZH.get(e, e)


# 沉沦之地（炼狱塔）任务类型的中文叫法 —— **兜底表**（主路径查官方键）。
# 主路径：`core.de_worldstate.descent_type_zh()` 按 DT_* 代码推 CircleOfHell 官方键；
# 本表只在「语言表缺失 / 官方将来改了键名」时兜底，**表内每条都必须与官方值逐字一致**
# （`tests/test_de_worldstate.py` 会复算，不一致即红）。
# 唯一的例外是 `DT_PROTOFRAME` / `DT_DEFENSE_PROTECT`：实测官方无键、且参考卡逐层
# 对过，按老注释保留手译（见 `_DESCENT_TYPE_KEEP_CN`）。
_DESCENT_ZH = {
    "DT_INFESTED_SALVAGE": "净化",
    "DT_CAPTURE": "传承种捕获",
    "DT_PRESURE_GAUGE": "压力锅",
    "DT_SABOTAGE_HIVE": "清巢",
    "DT_LOOT_CREATURES": "贪囤断肢劫掠",  # 2026-09-27 订正：贪「困」-> 贪「囤」（官方 CoHCreaturesLoot）
    "DT_ALCHEMY": "元素转换",
    "DT_PROTOFRAME": "战甲祈运",
    "DT_SHRINE_DEFENSE": "祈运坛防御",
    "DT_MOVING_INTERCEPTION": "移动拦截",
    "DT_TIME_TRIAL": "时间试炼",
    "DT_DEFENSE_PROTECT": "保护人物",
    "DT_COLLECTION": "收集",
    "DT_BREAK_TARGETS": "摧毁全息球",
    "DT_DEFENSE": "防御",
    "DT_EXTERMINATE": "歼灭",
    "DT_LOOT": "掠夺",
    "DT_RACE": "时间试炼",
}

# 官方无键、但**参考卡实机对过**因而保留的手译（其余手译条目必须与官方一致）。
# ★ 2026-09-29：`DT_PROTOFRAME` 的自编名「战甲祈运」**卡面已弃用**——
#   7/14/21 层走 `_PROTOFRAME_FLOOR` 特例（主标=官方圣所名 + 机制标注）；
#   本表条目仅当**未知 Protoframe 代码**出现时兜底（不再与官方
#   `CoHGamemodeShrineDefense`=「祈运坛防御」在卡面撞词）。
# ★ `DT_DEFENSE_PROTECT`（「保护人物」）为**自编**：2026-09-29 实测 payload
#   9 个候选文件零命中（属预埋代码）；待实际出现时按官方定名后再替换。
_DESCENT_TYPE_KEEP_CN = frozenset({"DT_PROTOFRAME", "DT_DEFENSE_PROTECT"})

# 沉沦 7/14/21 层（DT_PROTOFRAME，检查点）的机制标注：
#   Challenge 代码 -> 右侧机制文案（主标取官方圣所名，见 fmt_descendia）。
#   依据英文 Wiki《The Descendia》Blessings 段：
#   「hosting Marie's Sanctuary and Lyon's Sanctuary respectively. They each offer
#    **one of two selectable buffs**, with Lyon's having **an additional debuff**」
#   ⇒ 祝福为玩家**二选一**（非随机）；21 层为终局，打败罗瑟。
_PROTOFRAME_FLOOR = {
    "Wisp": "祝福二选一",
    "Harrow": "祝福二选一·附代价",
    "Devil": "击败罗瑟",
}
_PROTOFRAME_FLOOR_EN = {
    "Wisp": "Blessing: pick 1 of 2",
    "Harrow": "Blessing: pick 1 of 2 · with a cost",
    "Devil": "Defeat the final boss",
}


# 沉沦之地（炼狱塔）「目标」列 —— **兜底表**（主路径查官方键）。
#
# 旧版说「DE 只给内部代码、不给显示文案」是**错的**：`/Lotus/Language/CircleOfHell/`
# 官方有 268 键（含 68 个 `CoHChallenge*`）。主路径改走
# `core.de_worldstate.descent_goal_zh()` 的 8 级官方键解析；本表降级为兜底，
# 且**表内每条都必须与官方值逐字一致**（测试复算）。
#
# 2026-09-27 按官方值订正 13 条（原手译与官方不符）：
#   HardShell 硬壳→冰封卓越者军团 ｜ PowerHouse 强力增幅→力量贪婪卓越者军团
#   JumpSmash 跌头者→跺头者 ｜ SpicyKnife 折弹→拆弹
#   BasicLootCreatures 阻止贪困断肢→贪囤断肢劫掠 ｜ JadeGuardian 翡翠守护者卓越者军团→翠玉卓越者军团
#   GiantRealm 巨大化→巨人症 ｜ Sentients 陶之复仇→Tau 的复仇
#   HordeWeakpoints 弱点群体→弱点敌群 ｜ UnseenFoes 隐藏威胁→潜在威胁
#   FieryTrail 火焰轨迹→防火道 ｜ HorseCombatOnly 只能骑乘战斗→绝灵骥战斗
#   BasicLoot/BasicRace/BasicMimics 搜寻资源/穿过闸门赛跑/拟态→掠夺/时间试炼/打开容器
# 另：`VoidAberration` 一族（含 `NC_` 变体）官方**确实无键**，已从本表删除 ——
#    照 9-27 裁定「官方没有的写法 ≠ 不存在的东西，但也不许硬编」，卡面留英文 + 注脚。
_DESCENT_GOAL_ZH = {
    "VeryToxic": "毒蛭吸血卓越者军团",
    "GrenadesOnly": "易受元素瓶攻击的敌人",
    "SlipAndSlide": "无摩擦",
    "RangedArcadiaOnly": "泡泡枪",
    "BasicLootCreatures": "贪囤断肢劫掠",
    "Sunlight": "太阳神之怒",
    "HeadShotsOnly": "只有弱点才会受到伤害",
    "GlassMaker": "玻璃匠中枢人",
    "Manics": "躁狂症",
    "BasicRace": "时间试炼",
    "FreezeInShoot": "冰封之光卓越者军团",
    "NC_SecuritySpin": "激光炼狱",
    "BasicBreakTargets": "摧毁全息球",
    "SpicyKnife": "拆弹",
    "JumpSmash": "跺头者",
    "HeavyWeaponsOnly": "易受曲翼枪械攻击的敌人",
    "BasicLoot": "掠夺",
    "Devil": "罗瑟的遗忘",
    "Harrow": "里昂的圣所",
    "ArchonBoreal": "执刑官诡文枭主",
    "HorseCombatOnly": "绝灵骥战斗",
    "FireAndIce": "冰火卓越者军团",
    "ShockingLeech": "电击吸血卓越者军团",
    "JadeGuardian": "翠玉卓越者军团",
    "GiantRealm": "巨人症",
    "Sentients": "Tau 的复仇",
    "HordeWeakpoints": "弱点敌群",
    "UnseenFoes": "潜在威胁",
    "FieryTrail": "防火道",
    "HardShell": "冰封卓越者军团",
    "BasicMimics": "打开容器",
    "PowerHouse": "力量贪婪卓越者军团",
}


def _pretty_code(code: str) -> str:
    """把 DE 的驼峰内部代码拆成可读英文（``FireAndIce`` → ``Fire And Ice``）。

    复杂化每周换新，表不可能覆盖全部；回落时至少别把 ``HorseCombatOnly``
    这种一坨驼峰直接甩给用户。
    """
    if not code:
        return ""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", code)


def descent_type_label(code: str, eng: str = "") -> tuple[str, bool]:
    """任务类型列 -> ``(卡面文本, 是否官方中文)``。

    优先级：CircleOfHell 官方键 → **官方任务类型表**（`missionTypes.json` →
    `mission_types_zh.json`，如 `Assassination` = 刺杀）→ 手译兜底表 →
    `DT_UNIQUE`（官方无键、wiki 未收录）留英文原文。
    """
    zh = descent_type_zh(code)
    if zh:
        return zh, True
    if code in _DT_NO_KEY:
        return (eng or code), False
    return (
        (None if i18n.is_en() else _DESCENT_ZH.get(code))
        or mission_type_zh_by_name(eng)
        or mission_cn(eng or code)
        or code
    ), True


def descent_goal_label(code: str) -> tuple[str, bool]:
    """目标列 -> ``(卡面文本, 是否官方中文)``。

    官方键优先（含不在 CircleOfHell 命名空间的少数几个）→ 手译兜底表 →
    可读英文（``FireAndIce`` -> ``Fire And Ice``；显示时剥 DE 的内部变体标记 ``NC_``）。
    """
    zh = descent_goal_zh(code)
    if zh:
        return zh, True
    fallback = None if i18n.is_en() else _DESCENT_GOAL_ZH.get(code)
    if fallback:
        return fallback, True
    if i18n.is_en():
        return code, False
    shown = code[3:] if code.upper().startswith("NC_") else code
    return _pretty_code(shown), False


def fmt_descendia(
    data: Optional[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """沉沦之地（炼狱塔）：每周 21 层，每层一个任务类型 + 一个目标（复杂化）。

    * **任务类型**：DE 的 ``Type`` 代码（``DT_*``）→ CircleOfHell 官方简中
      （``CoHGamemode*``），无键者留英文（见 :func:`descent_type_label`）。
    * **目标**：DE 的 ``Challenge`` 代码 → 官方简中（8 级解析，见
      :func:`core.de_worldstate.descent_goal_zh`），无键者留可读英文 + 注脚。
    * **7/14/21 层特例（2026-09-29 口径）**：这三层是检查点、走
      ``DT_PROTOFRAME``；主标改用官方圣所名（``CoHProtoframe{Wisp,Harrow,Devil}``
      键值），右侧标机制（祝福二选一／附代价／击败罗瑟）——**弃用自编「战甲祈运」**
      （与官方 ``CoHGamemodeShrineDefense``=「祈运坛防御」撞词，属另一个模式）。
    * 行用全角空格分格，渲染层按列对齐并给类型上色。
    """
    chs = (data or {}).get("challenges") or []
    title = game_label(
        "/Lotus/Language/CircleOfHell/CoHTitleCard_Title", "沉沦之地 · 炼狱塔", "Descendia"
    )
    if not chs:
        return (title, [ui("descendia.unavailable")])
    card = semantic or CardPage("descendia", "descendia", "DESCENDIA")
    lines = []
    card.summary(lines, ui("descendia.this_week") + _left(countdown(data.get("expiry") or "")))
    heading = ui("descendia.floor_count", v1=len(chs))
    if i18n.locale_spec().id == "zh":
        card.heading(lines, heading)
    else:
        card.summary(lines, heading)
    no_key: list[str] = []
    caveat: list[str] = []
    for c in chs:
        code = c.get("Type") or ""
        _goal_code = c.get("code") or ""
        label, type_ok = descent_type_label(code, c.get("type") or "")
        goal, goal_ok = descent_goal_label(_goal_code)
        mech = (_PROTOFRAME_FLOOR_EN if i18n.is_en() else _PROTOFRAME_FLOOR).get(_goal_code)
        if i18n.uses_tc_pack() and mech:
            mech = ui(
                "descendia.checkpoint_"
                + _goal_code.lower().removeprefix("nc_").removeprefix("protoframe")
            )
        if code == "DT_PROTOFRAME" and mech and goal_ok and goal:
            # 检查点层：主标 = 官方圣所名，右侧 = 机制（不再出类型列）
            lines.append(ui("descendia.floor") + f" [{c.get('index')}]　{goal}　{mech}")
            continue
        if not type_ok:
            no_key.append(code)
        if not goal_ok:
            no_key.append(_goal_code)
        idx = c.get("index")
        if goal_ok and _goal_code in _DESCENT_GOAL_CAVEAT:
            caveat.append(ui("descendia.floor_goal", v1=idx, v2=goal))
        lines.append((ui("descendia.floor") + f" [{idx}]　{label}　{goal}").rstrip())
    lines.append(ui("descendia.rotation_note"))
    if no_key:
        codes = ui("common.list_separator").join(dict.fromkeys(no_key) if i18n.is_en() else no_key)
        lines.append(ui("descendia.no_key_note", codes=codes))
    if caveat:
        if i18n.uses_tc_pack():
            lines.append(ui("descendia.caveat", names=ui("common.list_separator").join(caveat)))
        else:
            # 「来源存疑就标明来源」：这些目标的官方键**不在沉沦之地命名空间**，
            # 是跨族借用的（见 de_worldstate._DESCENT_GOAL_EXTERNAL 的说明）。
            lines.append(
                (
                    "※ The names below come from official Archimedea risk keys (not the Descendia namespace); "
                    "they match the wiki's floor challenge names, pending in-game confirmation: "
                    + ", ".join(caveat)
                    if i18n.is_en()
                    else "※ 以下译名取自官方「科研风险」键（非沉沦之地命名空间），"
                    "与 wiki 该层挑战名对应，待实机确认：" + "、".join(caveat)
                )
            )
    return (title, lines)


def fmt_archimedea(data: Optional[dict], title: str) -> tuple[str, list[str]]:
    """深层科研 / 时光科研。

    结构（来自 DE 的 ``Conquests``）：3 个任务 × 「普通 / 硬化」两档，
    每档各有一个**偏差**（deviation）和若干**风险**（risks），
    另有 4 个**可选个人减益**（Variables）。
    """
    if not data:
        return (
            title,
            [ui("archimedea.unavailable")],
        )
    S = "　"
    lines = []
    _hard_tags = ("硬化", "Elite", ui("archimedea.difficulty_hard"))
    _sep = ui("common.list_separator")
    if data.get("expiry"):
        lines.append(ui("archimedea.week") + _left(countdown(data["expiry"])))
    missions = data.get("missions") or []
    if not missions:
        return (title, lines + [ui("archimedea.empty")])
    # 三个任务 × 普通/硬化：一行一个任务，「偏差 / 风险 / 硬化额外风险」分列
    # （2026-10-11 第二步改版；旧版每条风险占一行、共 10 余行缩进文字）
    lines += [
        ui("archimedea.missions"),
        ui("archimedea.columns"),
    ]
    for m in missions:
        mt = mission_cn(m.get("missionType", ""))
        diffs = m.get("difficulties") or []
        if not diffs:
            # 旧 Descents 结构：只有一串风险名
            dev, risks, extra = "—", _sep.join(m.get("risks") or []) or "—", "—"
        else:
            shown_hard = any(d.get("tag") in _hard_tags for d in diffs)
            dev = next((d["deviation"] for d in diffs if d.get("deviation")), "—")
            # 普通/硬化的偏差与普通风险相同，只列硬化的额外风险即可，避免整段重复
            risks = _sep.join(diffs[0].get("risks") or []) or "—"
            hard = next((d for d in diffs if d.get("tag") in _hard_tags), None)
            base = set(diffs[0].get("risks") or [])
            extra_l = (
                [r for r in (hard.get("risks") or []) if r not in base]
                if hard and shown_hard
                else []
            )
            extra = _sep.join(extra_l) or "—"
        lines.append(f"· {mt}{S}{m.get('faction') or '—'}{S}{dev}{S}{risks}{S}{extra}")
    if data.get("variables"):
        # 可选个人减益**带说明**：玩家要据此决定这周选哪几个减益换奖励
        # （玩家反馈「可选减益没有详细说明」—— 之前只列了名字）。名称一行、说明缩进成从属行。
        lines.append(ui("archimedea.debuffs"))
        for v in data["variables"]:
            nm = (v.get("name") or "").strip()
            if not nm:
                continue
            desc = (v.get("description") or "").strip().replace("\n", " ")
            desc = re.sub(r"<[^<>]{0,40}>", "", desc).strip()
            lines.append(f"· {nm}")
            if desc:
                lines.append(f"{S}{desc}")
    if data.get("risks"):
        lines.append(ui("archimedea.risks"))
        for r in data["risks"][:12]:
            desc = (r.get("description") or "").strip().replace("\n", " ")
            desc = re.sub(r"<[^<>]{0,40}>", "", desc)
            lines.append(f"· {r.get('name')}")
            if desc:
                lines.append(f"{S}{desc}")
    source = str(data.get("_source") or "").casefold()
    lines.append(
        ui("archimedea.community_source")
        if any(label in source for label in ("社区", "community", "warframestat"))
        else ui("archimedea.official_source")
    )
    return (title, lines)


SEASON_CN = {"CST_SPRING": "春", "CST_SUMMER": "夏", "CST_FALL": "秋", "CST_WINTER": "冬"}
_SEASON_EN = {
    "CST_SPRING": "Spring",
    "CST_SUMMER": "Summer",
    "CST_FALL": "Fall",
    "CST_WINTER": "Winter",
}


def calendar_season_name(season: str) -> str:
    if i18n.uses_tc_pack():
        code = _SEASON_EN.get(season, season)
        if code in ("Spring", "Summer", "Fall", "Autumn", "Winter"):
            return language_term(
                "/Lotus/Language/1999/CalendarSeason" + ("Autumn" if code == "Fall" else code)
            ).text
        return ui("term.missing")
    return _SEASON_EN.get(season, season) if i18n.is_en() else SEASON_CN.get(season, season)


_MONTH_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# 1999 日历奖励名：DE 语言表未收录的英文条目
_CAL_REWARD_CN = {
    "Arcane Enhancements: Double Pack": "赋能强化（双份）",
    "Arcane Enhancements": "赋能强化",
    # 官方：weaponprimaryarcaneunlocker -> 主要武器赋能槽连接器
    # （不要用社区/国服叫法，见 tests/test_translation_locale.py）
    "Weapon Primary Arcane Unlocker": "主要武器赋能槽连接器",
    "Weapon Secondary Arcane Unlocker": "次要武器赋能槽连接器",
    # 官方：Exilus -> 特殊功能槽
    "Exilus Weapon Adapter Blueprint": "武器特殊功能槽连接器蓝图",
    "Exilus Weapon Adapter": "武器特殊功能槽连接器",
    "Exilus Adapter Blueprint": "战甲特殊功能槽连接器蓝图",
    "Exilus Adapter": "战甲特殊功能槽连接器",
    # 官方：archoncrystal* -> 执刑官源力石
    "Emerald Archon Shard": "翡翠执刑官源力石",
    "Crimson Archon Shard": "深红执刑官源力石",
    "Azure Archon Shard": "蔚蓝执刑官源力石",
    "Amber Archon Shard": "琥珀执刑官源力石",
    "Violet Archon Shard": "紫罗兰执刑官源力石",
    "Topaz Archon Shard": "黄玉执刑官源力石",
    # 官方：orokincatalyst / orokinreactor -> 奥罗金催化剂 / 奥罗金反应堆
    "Orokin Catalyst Blueprint": "奥罗金催化剂蓝图",
    "Orokin Reactor Blueprint": "奥罗金反应堆蓝图",
    "Forma Blueprint": "Forma 蓝图",
    "Kuva": "赤毒",
    "Endo": "内融核心",
    "Riven Mod": "裂罅 Mod",  # 官方写法是「Mod」而非「MOD」（见 name_zh.json）
    "Riven Transmuter": "裂罅转换器",
    # 官方导出未收录此项，沿用社区通用名并与 sortie_rewards.json 保持一致
    "Legendary Core": "传说核心",
}


def _cal_name(name: str) -> str:
    """1999 日历条目名兜底汉化（**仅对英文兜底值**生效）。

    ★ 官方简中已取到时**原样返回**：下面的英文替换与「N × 名称」重排只针对
    英文兜底值，否则会把官方的「3 天经验值加成」误拆成「天经验值加成 ×3」、
    把「6000 内融核心」拆成「内融核心 ×6000」。
    """
    if not name:
        return name
    s = name.strip()
    if _HAS_CJK.search(s):
        return s
    if i18n.is_en():
        if s == "PRIMARY ARCANE ADAPTER":
            return "Primary Arcane Adapter"
        # 英文模式：名称本来就是官方英文；只把「2000 x Kuva」「6,000 Endo」规整成「Kuva ×2000」
        m = re.match(r"^([\d,]+)\s*x\s+(.+)$", s) or re.match(
            r"^(\d{1,3}(?:,\d{3})+|\d{4,})\s+(.+)$", s
        )
        return f"{m.group(2).strip()} ×{m.group(1)}" if m else s
    for en, cn in _CAL_REWARD_CN.items():
        s = s.replace(en, cn)
    # 「2000 x Kuva」/「6000 x Kuva」/「6,000 Endo」统一成「赤毒 ×N」
    m = re.match(r"^([\d,]+)\s*x?\s*(.+)$", s)
    if m and m.group(2).strip():
        s = f"{m.group(2).strip()} ×{m.group(1)}"
    return s


def _cal_objective(ev: dict) -> str:
    """挑战目标文案：把 |COUNT| 换成实际数量并剥掉富文本标记。"""
    desc = ev.get("desc") or ""
    if not desc:
        return ""
    desc = re.sub(r"<[^<>]{0,40}>", "", desc).strip()
    cnt = ev.get("count")
    if "|COUNT|" in desc:
        desc = desc.replace("|COUNT|", f"{cnt:,}" if isinstance(cnt, int) else "N")
    return desc


def fmt_calendar(data: Optional[dict]) -> tuple[str, list[str]]:
    """1999 日历：整季日程按日期分块。

    每块 = `◆ N　MM月DD日　段标签`（待办清单 / 选择奖励 / 增益覆写），
    内容行 `· 名　描述`（挑战带目标、覆写带效果、奖励列物品；渲染层按列对齐）。
    子模式（奖励/清单/覆写）2026-09-29 已下线——裸「日历」即全量。

    事件名的中文都来自 DE 官方简中：挑战走 ExportChallenges + 官方词表，
    奖励走 4 个命名空间 × 尾段变形，覆写走 `/Lotus/Language/1999/<尾段>Name/Desc`。
    词表未覆盖的条目显示已取得的名称，卡底说明回退。
    """
    title = ui("calendar.title")
    if not data or not data.get("days"):
        return (title, [ui("calendar.unavailable")])
    season = calendar_season_name(str(data.get("season") or "")) or "?"
    year = data.get("yearIteration")
    season_line = (
        ui("calendar.season", v1=year, v2=season)
        if year is not None
        else ui("calendar.season_only", season=season)
    )
    lines = [
        season_line
        + (
            ui("calendar.ends", remaining=_left(countdown(data["expiry"])))
            if data.get("expiry")
            else ""
        )
    ]
    section_cn = {
        kind: ui("calendar.section_" + kind.lower()) for kind in ("CHALLENGE", "REWARD", "UPGRADE")
    }
    _cnt = Counter((d["events"][0].get("type") or "") for d in data["days"] if d.get("events"))
    _sum = " · ".join(f"{section_cn[k]} {_cnt[k]}" for k in section_cn if _cnt.get(k))
    if _sum:
        lines.append(ui("calendar.schedule", v1=sum(_cnt.values()), v2=_sum))
    shown = 0
    for day in data["days"]:
        events = day.get("events") or []
        if not events:
            continue
        shown += 1
        label = section_cn.get(events[0].get("type"), "")
        try:
            date = datetime.fromisoformat(day.get("date") or "")
        except (TypeError, ValueError):
            date_label = "—"
        else:
            month = (
                _MONTH_EN[date.month - 1]
                if i18n.is_en() and not i18n.uses_tc_pack()
                else f"{date.month:02d}"
            )
            date_label = ui("calendar.month_day", month=month, day=f"{date.day:02d}")
        lines.append(f"◆ {shown}　{date_label}　{label}")
        for e in events:
            name = _cal_name(e.get("name", "?"))
            kind = e.get("type")
            if kind == "CHALLENGE":
                obj = _cal_objective(e)
                lines.append(f"· {name}　{obj}" if obj else f"· {name}")
            elif kind == "UPGRADE":
                desc = (e.get("desc") or "").strip()
                lines.append(f"· {name}　{desc}" if desc else f"· {name}")
            else:
                lines.append(f"· {name}")
    if shown == 0:
        lines.append(ui("calendar.no_events"))
    synth = data.get("synthesized") or []
    nokey = data.get("noKey") or []
    if synth:
        # 「官方没有的写法 ≠ 不存在的东西」：官方只给基名/英文数量时按同族格式合成，
        # 但必须自曝 —— 否则用户会以为是游戏内原文。
        lines.append(ui("calendar.synth_note", names=ui("common.list_separator").join(synth)))
    if nokey:
        lines.append(ui("calendar.nokey_note", names=ui("common.list_separator").join(nokey)))
    return (title, lines)


def fmt_platform_footer(platform: str, extra: str = "") -> str:
    name = ui("platform.international") if platform in PLATFORM_DISPLAY else platform.upper()
    txt = ui("platform.footer", platform=name)
    if extra:
        txt += f" · {extra}"
    return txt


# ---------------------------------------------------------------------------
# 市场输出
# ---------------------------------------------------------------------------


# 在线状态排序权重：游戏在线 > 网页在线 > 离线
_ONLINE_RANK = {"ingame": 0, "online": 1, "offline": 2}
_ONLINE_STATUSES = ("ingame", "online")
_REP_RANK = {"ingame": 0, "online": 0, "offline": 1}


def market_int(value) -> Optional[int]:
    """市场非负整数字段，兼容十进制串并保留零。"""
    if isinstance(value, str) and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            return None
    return value if type(value) is int and value >= 0 else None


def market_auctions(rows, *, riven: bool) -> list[dict]:
    """把有效报价统一为整数；缺价或词条结构损坏的挂单不能参与筛选和密语。"""
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        buyout = market_int(row.get("buyout_price"))
        start = market_int(row.get("starting_price"))
        if (row.get("buyout_price") is not None and not buyout) or not (buyout or start):
            continue
        item, owner = row.get("item"), row.get("owner") or {}
        if not isinstance(item, dict) or not isinstance(owner, dict):
            continue
        if not isinstance(owner.get("status", ""), str):
            continue
        if riven:
            attrs = item.get("attributes") or []
            if not isinstance(attrs, list) or any(
                not isinstance(a, dict)
                or not isinstance(a.get("url_name"), str)
                or type(a.get("positive")) is not bool
                or type(a.get("value")) not in (int, float)
                or not -sys.float_info.max <= a["value"] <= sys.float_info.max
                for a in attrs
            ):
                continue
        else:
            raw_el = item.get("element")
            item = {
                **item,
                "element": raw_el if isinstance(raw_el, str) else "",
                "damage": market_int(item.get("damage")),
                "having_ephemera": item.get("having_ephemera") is True,
            }
        result.append(
            {**row, "item": item, "owner": owner, "buyout_price": buyout, "starting_price": start}
        )
    return result


def active_auctions(rows: list[dict]) -> list[dict]:
    """仅保留可见、未关闭且可直接买断的一口价挂单（排除纯竞价与起拍单）。"""
    return [
        r
        for r in rows
        if r.get("visible") is not False
        and r.get("closed") is not True
        and market_int(r.get("buyout_price"))
    ]


def _listing_summary(pool, kind, *, total=None):
    """以最立即可交易档位作主答案；网页在线或离线档位标明仅参考。"""
    auction = kind == "auction"
    participant = "owner" if auction else "user"
    prices = {status: [] for status in _ONLINE_RANK}
    counts = dict.fromkeys(_ONLINE_RANK, 0)
    for row in pool:
        status = (row.get(participant) or {}).get("status")
        if status not in counts:
            status = "offline"
        counts[status] += 1
        value = market_int(row.get("buyout_price") if auction else row.get("platinum"))
        if value:
            prices[status].append(value)
    tier = next((s for s in _ONLINE_RANK if counts[s]), "offline")
    quotes = sorted(prices[tier])
    status = _status_names()[tier]
    lang = i18n.current_lang()
    label, median, reference = {
        "zh": (
            {"buy": "最高价", "sell": "最低价", "auction": "最低一口价"},
            "中位",
            "仅参考",
        ),
        "tc": (
            {"buy": "最高價", "sell": "最低價", "auction": "最低直購價"},
            "中位",
            "僅供參考",
        ),
    }.get(
        lang,
        (
            {"buy": "Highest price", "sell": "Lowest price", "auction": "Lowest buyout"},
            "Median",
            "reference only",
        ),
    )
    title = status
    if quotes:
        title = f"{label[kind]} ({status})" if lang == "en" else status + label[kind]
        value = f"{quotes[-1] if kind == 'buy' else quotes[0]}p"
    else:
        value = "—"
    if tier != "ingame":
        value += f" ({reference})" if lang == "en" else f"（{reference}）"
    if quotes and not auction and tier != "offline":
        mid = (quotes[(len(quotes) - 1) // 2] + quotes[len(quotes) // 2]) / 2
        value += f"｜{median} {mid:g}p"
    n, size = counts["ingame"], total if total is not None else len(pool)
    if lang == "en":
        count = f"{n} in game ({size} total)"
    elif lang == "tc":
        count = f"遊戲內 {n}／{size} 筆"
    else:
        count = f"游戏内 {n}/{size} {'条' if auction else '单'}"
    return f"◆ {title}" + ui("common.label_separator") + f"{value}｜{count}"


def _rep_txt(rep) -> str:
    """WM 信誉值展示：``信46``。"""
    try:
        return ui("market.orders.reputation", count=int(rep or 0))
    except (TypeError, ValueError, OverflowError):
        return ""


def wm_best_price(orders: list[dict], kind: str) -> Optional[int]:
    """取与单件查询**展示口径完全一致**的最优价。

    排序规则同 ``fmt_wm_orders``：在线档位优先（ingame > online > offline），
    同档在售取最低 / 收购取最高——即单独搜部件时列表第一行的那个价格
    （2026-09-14 玩家反馈套装部件参考价与单件查询对不上：之前取全量绝对
    最值，2p/10p 的离线陈年老单把数字拉低）。
    """
    pool = [o for o in orders if o.get("order_type") == kind and o.get("visible", True)]
    if not pool:
        return None
    if kind == "buy":
        pool.sort(
            key=lambda o: (
                _ONLINE_RANK.get((o.get("user") or {}).get("status", ""), 3),
                -o["platinum"],
            )
        )
    else:
        pool.sort(
            key=lambda o: (
                _ONLINE_RANK.get((o.get("user") or {}).get("status", ""), 3),
                o["platinum"],
            )
        )
    return pool[0]["platinum"]


def _strip_common_prefix(names: list[str]) -> list[str]:
    """去掉一组名称的公共前缀词（「圣英 Prime 枪管 / 圣英 Prime 刀刃」→「枪管 / 刀刃」）。

    按空格分词、逐词取最长公共前缀；至少保留每个名字的最后一个词；少于 2 个名字不剥。
    """
    toks = [n.split(" ") for n in names]
    if len(toks) < 2:
        return list(names)
    k = 0
    while all(len(t) > k + 1 for t in toks) and len({t[k] for t in toks}) == 1:
        k += 1
    return [" ".join(t[k:]) for t in toks]


def dps_removal_label(full, without, *, decimals: int = 0) -> str:
    """格式化同一工况下拆掉单张 MOD 后的 DPS 和相对变化。"""
    if without is None:
        return "⟦n⟧—⟦/n⟧"
    dps = f"{without:,.{decimals}f}"
    if not full:
        return dps
    change = round((without / full - 1) * 100, 1)
    if not change:
        return f"{dps} · ⟦n⟧0.0%⟦/n⟧"
    color = "m" if change < 0 else "y"
    return f"{dps} · ⟦{color}⟧{change:+.1f}%⟦/{color}⟧"


def dps_removal_columns(full, without, *, settled=True) -> tuple[str, str]:
    dps, _, change = dps_removal_label(full, without).partition(" · ")
    if without is not None and not settled:
        change = ui("riven.analysis.within_variation")
    return dps, change or "—"


def limit_notes(lines: list[str], limit: int = 3) -> list[str]:
    """把卡内所有「※ 注脚」收口到卡尾，且最多 ``limit`` 行（多出的并进最后一行，用「；」连接）。

    ``※ ⚠`` 警示行不参与合并（它是需要用户行动的判定，单独成行、排在注脚之后）。
    """
    body = [x for x in lines if not x.startswith("※")]
    notes = [x for x in lines if x.startswith("※") and not x.startswith("※ ⚠")]
    warns = [x for x in lines if x.startswith("※ ⚠")]
    if len(notes) > limit:
        tail = "；".join(x[1:].strip() for x in notes[limit - 1 :])
        notes = [*notes[: limit - 1], "※ " + tail]
    return [*body, *notes, *warns]


def fmt_wm_set_parts(
    rows: list[dict], *, semantic: CardPage | None = None, lines=None
) -> list[str]:
    """套装查询附带的「部件参考价」表（2026-09-14 维护者要求：查套装默认输出
    套装单的同时把分件价一起给；单独查「wm 席瓦蓝图」再走单件查询）。

    口径：每件部件取 ``wm_best_price``（在线档位优先、同档价格最优），
    **与单独搜该部件时列表第一行的价格完全一致**；不标注在线状态
    （同日玩家反馈「不用特地标记在不在线」）。

    排版（2026-10-11 卡片改版）：「部件｜在售｜收购」三列表，部件名去掉套装公共前缀
    （「圣英 Prime 枪管」→「枪管」）；没有的价格写「—」，两边都没有挂单的整行写「暂无挂单」。
    """
    lines = [] if lines is None else lines
    if not rows:
        return lines
    card = semantic or CardPage("wm", "market", "WARFRAME.MARKET")
    names = _strip_common_prefix([r.get("name") or "?" for r in rows])
    card.section(lines, ui("market.parts"))
    table = card.table(
        lines,
        ("product", "value", "value"),
        [ui(f"market.{key}") for key in ("part", "sell", "buy")],
    )
    for r, name in zip(rows, names):
        card.records.append(dict(r))
        if r.get("sell") is None and r.get("buy") is None:
            table.append(lines, (name, ui("market.no_orders")))
            continue
        sell = f"{r['sell']}p" if r.get("sell") is not None else "—"
        buy = f"{r['buy']}p" if r.get("buy") is not None else "—"
        table.append(lines, (name, sell, buy))
    lines.append(ui("market.single_part"))
    return lines


# 遗物精炼档（WM 订单的 subtype）与墨染标签——2026-09-25
_RELIC_SUBTYPE_CN = {"intact": "完整", "exceptional": "优良", "flawless": "无瑕", "radiant": "光辉"}
_RELIC_SUBTYPE_EN = {
    "intact": "Intact",
    "exceptional": "Exceptional",
    "flawless": "Flawless",
    "radiant": "Radiant",
}
_MORAN_SUBTYPE = "atragraph"  # 墨染 Mod（Foil/Atragraph）


def _status_names() -> dict:
    """普通挂单、紫卡和玄骸共用的 Warframe Market 状态名称。"""
    return {status: ui("market.status." + status) for status in ("ingame", "online", "offline")}


def fmt_wm_orders(
    item_name: str,
    orders: list[dict],
    *,
    buy: bool = False,
    page: int = 1,
    page_size: int = 10,
    quantity: Optional[int] = None,
    rank: Optional[int] = None,
    refinement: Optional[str] = None,
    moran: bool = False,
    notes: Optional[list] = None,
    whisper_item: str = "",
    semantic: CardPage | None = None,
) -> tuple[str, list[str], Optional[dict], list[dict]]:
    """整理 WM 订单：在线优先、价格其次，并标注卖家信誉与在线状态。

    排序口径（玩家反馈「做了价格排序但没做在线排序」）：
      先按「在线状态」分档（游戏在线 > 网页在线 > 离线），档内再按价格升序
      （收购单为降序）。这样最上面永远是能立刻交易的人。

    过滤口径：
      · ``rank``：MOD/赋能的品级（0~maxRank；赋能满级是 5 不是 10）
      · ``refinement``：遗物精炼档（WM subtype：intact/exceptional/flawless/radiant）
      · ``moran``：只列墨染 Mod（subtype=atragraph）
      · ``notes``：调用方给卡面的补充说明（如「该物品没有精炼等级，已忽略」）

    Returns:
        ``(标题, 行, 最低价订单, 订单池)``——第三项用于 ``-r`` 密语生成；
        第四项是排序/filter 后的完整订单池（在线优先同展示顺序），2026-09-14
        维护者要求 ``-r`` 给前 5 个卖家各生成一条密语，不只第一个。
    """
    kind = "buy" if buy else "sell"
    pool = [o for o in orders if o.get("order_type") == kind and o.get("visible", True)]
    if rank is not None and rank >= 0:
        pool = [o for o in pool if market_int(o.get("mod_rank")) == rank]
    if quantity:
        pool = [o for o in pool if (market_int(o.get("quantity", 1)) or 0) >= quantity]
    if refinement:
        pool = [o for o in pool if str(o.get("subtype") or "") == refinement]
    if moran:
        pool = [o for o in pool if str(o.get("subtype") or "") == _MORAN_SUBTYPE]
    pool.sort(
        key=lambda o: (
            _ONLINE_RANK.get(o.get("user", {}).get("status", ""), 3),
            -o["platinum"] if buy else o["platinum"],
        )
    )
    status_cn = _status_names()
    total = len(pool)
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
    chunk = pool[(page - 1) * page_size : page * page_size]
    title = ui("market.orders.title." + kind, item=item_name, page=page, pages=pages, total=total)
    direction = ui("market.sort.descending" if buy else "market.sort.ascending")
    sort_note = ui("market.orders.sort_note", direction=direction)
    side = ui("market.orders.buyer" if buy else "market.orders.seller")
    if not pool:
        # 空结果：原因 + 怎么改（卡片化的「查不到」，见 AGENTS 行文法）
        lines = [ui("market.orders.empty." + kind)]
        lines += [f"※ {n}" for n in (notes or [])]
        lines.append(ui("market.orders.adjust_filters"))
        return (title, lines, None, pool)

    lines = []
    card = semantic or CardPage("wm", "market", "WARFRAME.MARKET")
    card.summary(lines, _listing_summary(pool, kind))

    # —— 明细表：整页全相同的列不写（相同的值并进区块标题）——
    def _tags(o: dict) -> tuple:
        sub = str(o.get("subtype") or "")
        tag = (_RELIC_SUBTYPE_EN if i18n.is_en() else _RELIC_SUBTYPE_CN).get(sub) or (
            ui("market.atragraph_tag") if sub == _MORAN_SUBTYPE else ""
        )
        if i18n.uses_tc_pack() and sub in _RELIC_SUBTYPE_EN:
            from .game_terms import language_term

            quality = dict(
                zip(_RELIC_SUBTYPE_EN, ("Bronze", "Silver", "Gold", "Platinum"), strict=True)
            )
            tag = language_term(f"/Lotus/Language/Relics/VoidProjectionQuality_{quality[sub]}").text
        rk = (
            ui("market.orders.rank_value", rank=o["mod_rank"])
            if o.get("mod_rank") is not None
            else ""
        )
        return (
            f"×{o['quantity']}" if (market_int(o.get("quantity")) or 0) > 1 else "",
            rk,
            tag,
            status_cn.get((o.get("user") or {}).get("status", ""), status_cn["offline"]),
        )

    rows_t = [_tags(o) for o in chunk]
    shared: list[str] = []  # 整页相同的等级 / 档位：并进区块标题
    cols: list[int] = []  # 要写的可变列：0 数量 / 1 等级 / 2 档位 / 3 状态
    for ci in range(4):
        vals = {r[ci] for r in rows_t}
        if ci == 0:
            if vals != {""}:  # 数量：任一行 >1 才出列
                cols.append(0)
        elif len(vals) > 1:
            cols.append(ci)
        elif ci != 3 and next(iter(vals)):
            shared.append(next(iter(vals)))
    state = "" if 3 in cols else rows_t[0][3]  # 整页同一状态：写进标题（「游戏在线卖单」）
    detail = "".join(f" · {value}" for value in shared)
    if i18n.uses_tc_pack():
        sec = ui("market.orders.section." + kind, state=state, detail=detail)
        sec += (
            ui("market.orders.details.price", direction=direction)
            if state
            else f"（遊戲中優先，價格{direction}）"
        )
    elif i18n.is_en():
        sec = f"◆ {state + ' ' if state else ''}{'Buy Orders' if buy else 'Sell Orders'}"
        sec += detail
        _dir = direction
        sec += f" (price {_dir})" if state else f" (in-game first, price {_dir})"
    else:
        sec = f"◆ {state}{'收购单' if buy else '卖单'}" + detail
        sec += (
            f"（{'价格降序' if buy else '价格升序'}）"
            if state
            else (f"（游戏在线优先，价格{'降序' if buy else '升序'}）")
        )
    card.heading(lines, sec)
    names = {
        0: ui("market.orders.quantity"),
        1: ui("market.orders.rank"),
        2: ui("market.orders.refine"),
        3: ui("market.orders.status"),
    }
    header = len(lines)
    lines.append(
        ui("market.orders.price_header")
        + "".join(f"　{names[c]}" for c in cols)
        + ui("market.orders.seller_header", side=side)
    )
    for o, r in zip(chunk, rows_t):
        user = o.get("user", {}) or {}
        cells = [f"{o['platinum']}p", *[r[c] for c in cols], public_name(user) or "—"]
        cells.append(_rep_txt(user.get("reputation")))
        card.listings[len(lines)] = ListingContact(
            user.get("status") == "ingame",
            build_whisper(o, whisper_item or item_name, sell=buy),
            buyer=buy,
        )
        lines.append("· " + "　".join(cells).rstrip("　"))
    card.table_from_lines(
        lines, ("value", *("value" for _ in cols), "name", "value"), header, len(lines)
    )
    lines.append(sort_note)
    for note in notes or []:
        lines.append(f"※ {note}")
    best = pool[0] if pool else None
    return (title, lines, best, pool)


WM_WHISPER_BUY = '/w {name} Hi! I want to buy: "{item}" for {plat} platinum. (warframe.market)'
WM_WHISPER_SELL = '/w {name} Hi! I want to sell: "{item}" for {plat} platinum. (warframe.market)'


def build_whisper(order: dict, item_name: str, *, sell: bool = False) -> str:
    """生成快捷交易密语。

    尾部括号标注**数据来源站**：这些价格/在线状态来自 warframe.market，
    不是 warframe.com 官网（旧模板错写成 warframe.com，会被卖家当成骗子）。
    """
    name = public_name(order.get("user"))
    item = item_text(item_name)
    if not name or not item:
        return ""
    tmpl = WM_WHISPER_SELL if sell else WM_WHISPER_BUY
    return tmpl.format(
        name=whisper_target(name),
        item=item,
        plat=order.get("platinum", "?"),
    )


def _is_melee_weapon(riven_type: str = "", group: str = "") -> bool:
    """WM 的 rivenType/group 是否为近战（含 Zaw）。"""
    from . import riven_analysis as RA

    return RA.weapon_class(riven_type, group) == "melee"


# 紫卡词条标准 id → 游戏内英文名（英文模式用；与 parser.RIVEN_STAT_ZH 同一套 id）。
# 有 Omega 独立属性键的词条优先查官方词表。
_RIVEN_STAT_EN = {
    "gas_damage": "Gas",
    "corrosive_damage": "Corrosive",
    "viral_damage": "Viral",
    "radiation_damage": "Radiation",
    "blast_damage": "Blast",
    "magnetic_damage": "Magnetic",
    "damage_vs_orokin": "Damage vs Orokin",
    "damage_vs_scaldra": "Damage vs Scaldra",
    "damage_vs_techrot": "Damage vs Techrot",
    "weakpoint_damage": "Weak Point Damage",
    "weakpoint_crit_chance": "Weak Point Critical Chance",
    "status_damage": "Status Damage",
    "ammo_efficiency": "Ammo Efficiency",
    "reload_holstered": "Magazine Reload While Holstered",
    "melee_heavy_attack_damage": "Heavy Attack Damage",
    "melee_heavy_attack_charge": "Heavy Attack Windup Speed",
    "melee_parry_angle": "Parry Angle",
    "melee_slam_damage": "Slam Damage",
    "melee_damage": "Melee Damage",
    "damage": "Damage",
    "crit_chance": "Critical Chance",
    "crit_damage": "Critical Damage",
    "multishot": "Multishot",
    "attack_speed": "Attack Speed",
    "fire_rate": "Fire Rate",
    "status_chance": "Status Chance",
    "status_duration": "Status Duration",
    "range": "Range",
    "initial_combo": "Initial Combo",
    "combo_duration": "Combo Duration",
    "heavy_attack_efficiency": "Heavy Attack Efficiency",
    "finisher_damage": "Finisher Damage",
    "slide_crit": "Critical Chance for Slide Attack",
    "slash_damage": "Slash",
    "impact_damage": "Impact",
    "puncture_damage": "Puncture",
    "heat_damage": "Heat",
    "cold_damage": "Cold",
    "toxin_damage": "Toxin",
    "electric_damage": "Electricity",
    "damage_vs_grineer": "Damage to Grineer",
    "damage_vs_corpus": "Damage to Corpus",
    "damage_vs_infested": "Damage to Infested",
    "magazine_capacity": "Magazine Capacity",
    "ammo_max": "Ammo Maximum",
    "projectile_speed": "Projectile Speed",
    "punch_through": "Punch Through",
    "reload_speed": "Reload Speed",
    "recoil": "Weapon Recoil",
    "zoom": "Zoom",
    "extra_combo_count": "Additional Combo Count Chance",
    "combo_gain_chance": "Chance to Gain Combo Count",
}


def _riven_stat_sid(url_name: str, riven_type: str = "", group: str = "") -> str:
    """拍卖词条 url_name → 标准词条 id（合并名按武器类别消歧射速 / 攻速）。"""
    from .parser import RIVEN_URL_COMPAT

    to_canon = {v: k for k, v in RIVEN_URL_COMPAT.items()}
    canon = to_canon.get(url_name, url_name)
    if canon == "fire_rate" and _is_melee_weapon(riven_type, group):
        canon = "attack_speed"
    return canon


def _riven_stat_en(sid: str, fallback: str = "", riven_type: str = "", group: str = "") -> str:
    """标准词条 id → 独立英文属性名；未知词条保留来源标识。"""
    from .parser import RIVEN_STAT_OMEGA_EN

    if sid == "melee_damage" and fallback == "base_damage_/_melee_damage":
        # WM 合并 slug：枪械是 Damage，近战是 Melee Damage
        return "Melee Damage" if _is_melee_weapon(riven_type, group) else "Damage"
    if key := RIVEN_STAT_OMEGA_EN.get(sid):
        if name := de_worldstate.text_cn(f"/Lotus/Language/Omega/VerboseTrait_{key}"):
            return name
    return _RIVEN_STAT_EN.get(sid, fallback or sid)


_RIVEN_STAT_TC_KEYS: dict[str, tuple[str, dict[str, str] | None]] = {
    "damage": ("/Lotus/Language/Labels/WEAPON_DAMAGE_AMOUNT", None),
    "base_damage": ("/Lotus/Language/Labels/WEAPON_DAMAGE_AMOUNT", None),
    "melee_damage": ("/Lotus/Language/Labels/WEAPON_MELEE_DAMAGE", None),
    "crit_chance": ("/Lotus/Language/Labels/WEAPON_CRIT_CHANCE", None),
    "crit_damage": ("/Lotus/Language/Labels/WEAPON_CRIT_DAMAGE", None),
    "multishot": ("/Lotus/Language/Labels/WEAPON_FIRE_ITERATIONS", None),
    "attack_speed": ("/Lotus/Language/Labels/WEAPON_MELEE_FIRE_RATE", None),
    "fire_rate": ("/Lotus/Language/Labels/WEAPON_FIRE_RATE", None),
    "status_chance": ("/Lotus/Language/Labels/WEAPON_PROC_CHANCE", None),
    "status_duration": ("/Lotus/Language/Labels/WEAPON_PROC_TIME", None),
    "status_damage": ("/Lotus/Language/Labels/WEAPON_PROC_DAMAGE", None),
    "range": ("/Lotus/Language/Labels/WEAPON_RANGE", None),
    "initial_combo": ("/Lotus/Language/Upgrades/ComboInitialBonusModDesc", {"val": ""}),
    "combo_duration": ("/Lotus/Language/Labels/AVATAR_COMBO_DURATION", None),
    "heavy_attack_efficiency": ("/Lotus/Language/Labels/AVATAR_COMBO_EFFICIENCY", None),
    "melee_heavy_attack_damage": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMeleeHeavyAttackDamageMod",
        None,
    ),
    "melee_heavy_attack_charge": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMeleeHeavyAttackChargeMod",
        None,
    ),
    "melee_parry_angle": ("/Lotus/Language/Labels/WEAPON_PARRY_ANGLE", None),
    "melee_slam_damage": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMeleeSlamDamageMod",
        None,
    ),
    "finisher_damage": ("/Lotus/Language/Labels/WEAPON_MELEE_FINISHER_DAMAGE", None),
    "slide_crit": ("/Lotus/Language/Upgrades/SlideAttackCritChanceModDesc", {"STAT1": ""}),
    "slash_damage": ("/Lotus/Language/Game/DT_SLASH_NoIcon", None),
    "impact_damage": ("/Lotus/Language/Game/DT_IMPACT_NoIcon", None),
    "puncture_damage": ("/Lotus/Language/Game/DT_PUNCTURE_NoIcon", None),
    "heat_damage": ("/Lotus/Language/Game/DT_FIRE_NoIcon", None),
    "cold_damage": ("/Lotus/Language/Game/DT_FREEZE_NoIcon", None),
    "toxin_damage": ("/Lotus/Language/Game/DT_POISON_NoIcon", None),
    "electric_damage": ("/Lotus/Language/Game/DT_ELECTRICITY_NoIcon", None),
    "gas_damage": ("/Lotus/Language/Game/DT_GAS_NoIcon", None),
    "corrosive_damage": ("/Lotus/Language/Game/DT_CORROSIVE_NoIcon", None),
    "viral_damage": ("/Lotus/Language/Game/DT_VIRAL_NoIcon", None),
    "radiation_damage": ("/Lotus/Language/Game/DT_RADIATION_NoIcon", None),
    "blast_damage": ("/Lotus/Language/Game/DT_EXPLOSION_NoIcon", None),
    "magnetic_damage": ("/Lotus/Language/Game/DT_MAGNETIC_NoIcon", None),
    "damage_vs_grineer": ("/Lotus/Language/Upgrades/DamageTo_Grineer", None),
    "damage_vs_corpus": ("/Lotus/Language/Upgrades/DamageTo_Corpus", None),
    "damage_vs_infested": (
        "/Lotus/Language/Upgrades/WeaponFactionDamageInfestedDesc",
        {"val": ""},
    ),
    "damage_vs_orokin": ("/Lotus/Language/Omega/VerboseTrait_WeaponFactionDamageOrokin", None),
    "damage_vs_scaldra": ("/Lotus/Language/Omega/VerboseTrait_WeaponFactionDamageScaldra", None),
    "damage_vs_techrot": ("/Lotus/Language/Omega/VerboseTrait_WeaponFactionDamageTechrot", None),
    "weakpoint_damage": ("/Lotus/Language/Labels/WEAPON_WEAKPOINT_MULTIPLIER", None),
    "weakpoint_crit_chance": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponWeakpointCriticalChance",
        None,
    ),
    "ammo_efficiency": ("/Lotus/Language/Labels/WEAPON_AMMO_CONSUME_RATE", None),
    "reload_holstered": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMagazineReloadHolstered",
        None,
    ),
    "magazine_capacity": ("/Lotus/Language/Labels/WEAPON_CLIP_MAX", None),
    "ammo_max": ("/Lotus/Language/Labels/WEAPON_AMMO_MAX", None),
    "projectile_speed": ("/Lotus/Language/Upgrades/WeaponProjectileSpeedModDesc", {"val": ""}),
    "punch_through": ("/Lotus/Language/Labels/WEAPON_PUNCTURE_DEPTH", None),
    "reload_speed": ("/Lotus/Language/Labels/WEAPON_RELOAD_SPEED", None),
    "recoil": ("/Lotus/Language/Labels/WEAPON_RECOIL", None),
    "zoom": ("/Lotus/Language/Labels/WEAPON_ZOOM", None),
    "extra_combo_count": ("/Lotus/Language/Upgrades/ComboPointsGainOnHitMod", {"val": ""}),
    "combo_gain_chance": ("/Lotus/Language/Upgrades/ComboPointsMissOnHitMod", {"val": ""}),
}


def _tc_riven_stat_name(
    canon: str, riven_type: str = "", group: str = "", *, locale=None, missing=None
) -> str:
    """按规范词条 ID 从官方繁中键表取词条显示名。"""
    from .parser import RIVEN_STAT_OMEGA_EN, RIVEN_STAT_TC

    lookup_id = canon
    if canon == "melee_damage" and not _is_melee_weapon(riven_type, group):
        lookup_id = "damage"
    view = i18n.locale_view(locale)
    if view and view.pack_id == "riven-tc" and lookup_id in RIVEN_STAT_TC:
        return RIVEN_STAT_TC[lookup_id]
    if spec := _RIVEN_STAT_TC_KEYS.get(lookup_id):
        key, params = spec
        val = language_term(key, locale, parameters=params)
        if val.resolved_locale:
            text = re.sub(r"\s+", " ", val.text.replace("%", " ")).strip()
            if text:
                return text
    if omega := RIVEN_STAT_OMEGA_EN.get(lookup_id):
        val = language_term(f"/Lotus/Language/Omega/VerboseTrait_{omega}", locale)
        if val.resolved_locale:
            return val.text
    return ui("term.missing", locale) if missing is None else missing


def _riven_stat_cn(url_name: str, riven_type: str = "", group: str = "") -> str:
    """拍卖词条 url_name -> 中文名（合并名/标准名都处理）。

    ⚠️ WM 把**射速**和**攻速**合成同一个 slug `fire_rate_/_attack_speed`
    （官网中文也写成「射速/攻击速度」），光看 slug 分不出近战还是枪械，
    必须用武器类别消歧：近战 → 攻速，其余 → 射速。
    2026-09-14 玩家报障：「翁（Okina，匕首）紫卡里怎么会有射速」。
    """
    from .parser import RIVEN_STAT_ZH

    canon = _riven_stat_sid(url_name, riven_type, group)
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(canon, riven_type, group)
    if i18n.is_en():
        return _riven_stat_en(canon, url_name, riven_type, group)
    return RIVEN_STAT_ZH.get(canon, url_name.replace("_", " "))


def _riven_rolls(a: dict) -> Optional[int]:
    """WM v1 拍卖的洗数字段是 re_rolls（不是 rerolls）——取错会导致全显示 0 洗。"""
    item = a.get("item", {}) or {}
    v = item.get("re_rolls")
    if v is None:
        v = item.get("rerolls")
    return market_int(v)


def wr_sorted_auctions(
    auctions: list[dict], *, presorted: bool = False, exact_ids: Optional[set] = None
) -> list[dict]:
    """挂单和密语共用排序：仅保留可直接买断的一口价，按游戏在线、恰好命中、价格升序。"""
    auctions = active_auctions(auctions)
    if presorted:
        return auctions
    return sorted(
        auctions,
        key=lambda a: (
            _ONLINE_RANK.get((a.get("owner") or {}).get("status") or "offline", 3),
            0 if (exact_ids and a.get("id") in exact_ids) else 1,
            int(a["buyout_price"]),
        ),
    )


def fmt_wr_auctions(
    weapon: str,
    auctions: list[dict],
    page: int = 1,
    page_size: int = 8,
    riven_type: str = "",
    group: str = "",
    *,
    presorted: bool = False,
    exact_ids: Optional[set] = None,
    approximate: bool = False,
    dual: bool = False,
    whisper_item: str = "",
    semantic: CardPage | None = None,
) -> tuple[str, list[str], Optional[dict]]:
    """紫卡一口价挂单列表。"""

    def age_of(a: dict) -> str:
        """挂单上架时长（WM `created`）→ 分/时/天；解析失败返回空串。"""
        t = parse_iso(a.get("created"))
        if t is None:
            return ""
        secs = max(0.0, (datetime.now(timezone.utc) - t).total_seconds())
        if secs < 60:
            return f"{int(secs)}s"
        if secs < 3600:
            return f"{int(secs // 60)}m"
        hours = secs / 3600
        return f">{int(hours // 100) * 100}h" if hours >= 100 else f"{int(hours)}h"

    pool = wr_sorted_auctions(auctions, presorted=presorted, exact_ids=exact_ids)
    rank_max = 8  # 紫卡满级 8 级
    total = len(pool)
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
    chunk = pool[(page - 1) * page_size : page * page_size]
    title = riven_quotes.title(weapon, page, pages, total)
    if not pool:
        return (
            title,
            [
                ui("riven.auctions_empty"),
                ui("riven.auctions_retry"),
            ],
            None,
        )
    status_name = _status_names()
    card = semantic or CardPage("wr", "auctions", "RIVEN LISTINGS")
    lines = []
    card.summary(lines, _listing_summary(pool, "auction"))

    # —— 明细行：整页全相同的列不写（相同的值并进区块标题）——
    recs = []
    for a in chunk:
        item = a.get("item", {}) or {}
        owner = a.get("owner", {}) or {}
        attrs = []
        for at in item.get("attributes") or []:
            mark = "▲" if at.get("positive") else "▼"
            if i18n.is_en():
                from . import riven_analysis as _RA

                _sid = _riven_stat_sid(at.get("url_name", ""), riven_type, group)
                _val = at.get("value", 0) or 0
                _plus = bool(at.get("positive")) != bool(_RA.is_inverted(_sid))
                attrs.append(
                    f"{mark}{_riven_stat_cn(at.get('url_name', ''), riven_type, group)} "
                    f"{'+' if _plus else '-'}{_RA.fmt_value(_sid, abs(_val))}"
                )
                continue
            attrs.append(
                f"{mark}"
                f"{_riven_stat_cn(at.get('url_name', ''), riven_type, group)}"
                f"{abs(at.get('value', 0)):g}"
            )
        rank = item.get("mod_rank")
        rolls = _riven_rolls(a)
        recs.append(
            {
                "price": f"{int(a['buyout_price'])}p",
                "state": status_name.get(owner.get("status"), ui("market.offline")),
                "source": "RM" if dual and a.get("_source") == "rm" else "WM",
                "who": public_name(owner) or "—",
                "roll": ui(
                    "riven.roll_count",
                    count=rolls,
                    plural="s" if i18n.current_lang() == "en" and rolls != 1 else "",
                )
                if rolls is not None
                else "—",
                "lv": ui("riven.rank_ratio", rank=f"{rank}", rank_max=f"{rank_max}")
                if rank is not None
                else "",
                "rep": "—"
                if dual and a.get("_source") == "rm"
                else _rep_txt(owner.get("reputation")),
                "age": age_of(a),
                "attrs": attrs,
            }
        )
    shared: list[str] = []
    cols: list[str] = []
    for key in ("state", "roll", "lv"):
        vals = {r[key] for r in recs}
        if len(vals) > 1:
            cols.append(key)
        elif key in ("roll", "lv") and next(iter(vals)):
            shared.append(next(iter(vals)))
    state = "" if "state" in cols else recs[0]["state"]
    state_label = f"{state} " if state and i18n.current_lang() == "en" else state
    sec = ui("riven.listings", state=state_label, shared="".join(f" · {x}" for x in shared))
    exact = ui("riven.sort_exact") if exact_ids else ""
    sec += riven_quotes.order_note(exact, approximate=approximate, same_status=bool(state))
    card.heading(lines, sec)
    if dual:
        cols.insert(0, "source")
    hdr = {
        "source": riven_quotes.source_column(),
        "state": ui("market.status"),
        "roll": ui("riven.rerolls"),
        "lv": ui("market.rank"),
    }
    headers = (
        ui("riven.buyout_column")
        + "".join(f"　{hdr[c]}" for c in cols)
        + ui("riven.seller_columns")
    )
    table = card.table(
        lines,
        ("value", *("value" for _ in cols), "name", "value", "timer"),
        headers.lstrip("　").split("　"),
    )
    for a, r in zip(chunk, recs, strict=True):
        name = (a.get("item") or {}).get("name") or whisper_item or weapon
        if (
            whisper_item
            and isinstance(name, str)
            and name
            and a.get("_source") != "rm"
            and not name.casefold().startswith(whisper_item.casefold())
        ):
            name = f"{whisper_item} {name}"
        card.listings[len(lines)] = auction_contact(a, name, dual=dual)
        cells = [r["price"], *[r[c] for c in cols], r["who"], r["rep"]]
        row = "· " + "　".join(cells).rstrip("　")
        age = ui("riven.listed_age", value_1=r["age"]) if r["age"] else ""
        table.members.append((len(lines), (*cells, age.lstrip("　")), False))
        row += age
        lines.append(row)
        if r["attrs"]:
            lines.append("　" + "　".join(r["attrs"][:6]))
    lines.append(ui("riven.stats_legend"))
    best = pool[0] if pool else None
    return (title, lines, best)


_DUCAT_TIER = {
    "金": {"name": "金垃圾（稀有部件 100 杜卡德）", "values": (100,)},
    "银": {"name": "银垃圾（非稀有部件 45-65 杜卡德）", "values": (45, 65)},
    "铜": {"name": "铜垃圾（常见部件 15-25 杜卡德）", "values": (15, 25)},
}


_DUCAT_TIER_NAME_EN = {
    "金": "Gold Parts (Rare parts, 100 Ducats)",
    "银": "Silver Parts (non-Rare parts, 45-65 Ducats)",
    "铜": "Bronze Parts (Common parts, 15-25 Ducats)",
}


def fmt_ducat_junk(
    tier: str,
    rows: list[dict],
    page: int = 1,
    pages: int = 1,
    total: int = 0,
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """杜卡德垃圾榜：列出「杜卡德/白金」最高的部件。

    ★ 2026-10-11 第二步改版：开头一行给榜单规模与翻页，榜单做成
    「序 / 部件 / 杜卡德 / 白金 / 杜/p」表（杜/p 的加权值并入同一格），注脚压成 1 条。

    Args:
        tier: ``金`` / ``银`` / ``铜``。
        rows: ``[{"name", "ducats", "dpp", "dpp_wa", "plat", "volume"}]``。
        page: 当前页码。
        pages: 总页数。
        total: 榜单总件数（0 = 不显示）。

    Returns:
        ``(标题, 行列表)``。
    """
    if i18n.uses_tc_pack() and tier in _DUCAT_TIER:
        name = ui("ducats.tier_" + {"金": "gold", "银": "silver", "铜": "bronze"}[tier])
    elif i18n.is_en():
        name = _DUCAT_TIER_NAME_EN.get(tier, f"{tier} Parts (Ducats)")
    else:
        name = _DUCAT_TIER.get(tier, {}).get("name", f"{tier}垃圾")
    if not rows:
        return (
            name,
            [ui("ducats.unavailable")],
        )
    head = ui("ducats.count", v1=total or len(rows))
    if pages > 1:
        head += ui("ducats.page", v1=page, v2=pages)
    card = semantic or CardPage("ducats", "ducats", "DUCAT DIRECTORY")
    lines = []
    card.summary(lines, head)
    card.heading(lines, ui("ducats.ratio_title"))
    table = card.table(
        lines,
        ("value", "name", "ducats", "value", "value"),
        ui("ducats.columns").lstrip("　").split("　"),
    )
    offset = total - len(rows) if total and page == pages else (page - 1) * len(rows)
    for i, r in enumerate(rows, offset + 1):
        ratio = f"{r['dpp']:.1f}"
        if r.get("dpp_wa"):
            ratio += ui("ducats.weighted", v1=f"{r['dpp_wa']:.1f}")
        table.append(
            lines,
            (
                str(i),
                _item_name(r) if i18n.uses_tc_pack() else r["name"],
                format_currency("ducats", r["ducats"], "compact"),
                f"{r['plat']:.0f}p",
                ratio,
            ),
        )
    lines.append(ui("ducats.ratio_note"))
    return (name, lines)


# ---------------------------------------------------------------------------
# 九重天 / 活动 / 武形秘仪 / 阿耶兑换 / 氏族奖励 / 商城折扣
# ---------------------------------------------------------------------------

_RAILJACK_TYPE_CN = {
    "skirmish": "前哨战",
    "volatile": "爆发",
    "spy": "间谍",
    "survival": "生存",
    "extermination": "歼灭",
    "exterminate": "歼灭",
    "defense": "防御",
    "sabotage": "破坏",
    "assassinate": "刺杀",
    "orphix": "奥影母艇",
    "hijack": "劫持",
}


_RAILJACK_TYPE_EN = {
    "skirmish": "Skirmish",
    "volatile": "Volatile",
    "spy": "Spy",
    "survival": "Survival",
    "extermination": "Exterminate",  # 与 DE 官方任务类型表一致
    "defense": "Defense",
    "sabotage": "Sabotage",
    "assassinate": "Assassination",
    "orphix": "Orphix",
    "hijack": "Hijack",
}


def fmt_void_storms(storms: Iterable[dict]) -> tuple[str, list[str]]:
    """九重天（航道星舰）虚空风暴。

    按纪元分组、每处一行并带「任务类型 + 剩余时间」，比原来一整列同构长短句
    更好扫读（旧版每行只有 ``节点｜类型｜T1｜剩0s``，12 行完全一样看不出重点）。
    """
    storms = list(storms or [])
    title = ui("storm.title")
    if not storms:
        return (title, [ui("storm.empty")])
    groups: dict[str, list] = {}
    for s in storms:
        groups.setdefault(s.get("tier") or "?", []).append(s)
    # ★ 2026-09-27 列对齐：这行原来把「※ 说明」用全角空格接在同一行 —— 渲染层的
    #   列宽是**按全角空格切列**算的（`_split_cells`），一条 normal 行挂一段长说明
    #   会把第二列整体撑宽。拆成两行规避（※ 行不参与切列）。
    S = "　"
    rows: list[tuple[str, str]] = []  # (expiry 排序键, 行)
    for tier in sorted(
        groups,
        key=lambda t: _TIER_ORDER.get(
            {"T1": "Lith", "T2": "Meso", "T3": "Neo", "T4": "Axi"}.get(t, t), 99
        ),
    ):
        cn = tier_cn({"T1": "Lith", "T2": "Meso", "T3": "Neo", "T4": "Axi"}.get(tier, tier))
        for s in groups[tier]:
            node = s.get("nodeCn") or "?"
            mt = fissure_mission_name(dict(s, isStorm=True)) or "?"
            # ★ 2026-10-11：渲染时按 expiry **现算**（旧写法用解析时算好的 timeLeft 字符串，
            #   缓存 N 分钟后卡面仍是解析那一刻的剩余；格式也与全卡「X小时X分」不统一）
            left = (
                countdown(s.get("expiry") or "") if s.get("expiry") else (s.get("timeLeft") or "?")
            )
            # 第二步改版：纪元走芯片列，不再按 T1..T4 分四个小区块（每块 2～4 行、各自一套列宽）
            rows.append((s.get("expiry") or "", f"· [{cn}]{S}{node}{S}{mt}{S}{_left(left)}"))
    soonest = min((r for r in storms if r.get("expiry")), key=lambda r: r["expiry"], default=None)
    lines = [ui("storm.active", v1=len(storms))]
    if soonest is not None:
        lines.append(
            ui("storm.next")
            + f"{soonest.get('nodeCn') or '?'}{S}"
            + _left(countdown(soonest["expiry"]))
        )
    lines += [
        ui("storm.list"),
        ui("storm.columns"),
    ]
    lines += [ln for _k, ln in rows]
    lines.append(ui("storm.note"))
    return (title, lines)


def fmt_events(
    events: Iterable[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """限时活动（社区目标）。

    DE 的 Goal 带 ``GracePeriod``：活动本体到期后仍在宽限期内下发。这类条目
    会照常展示但标记「已结束」，避免用户以为漏了活动（如刚收官的三伏天）。
    """
    events = list(events or [])
    if not events:
        return (
            ui("events.title"),
            [ui("events.empty")],
        )
    lines = [ui("events.count", count=f"{len(events)}")]

    def source_note(event, field):
        language = event.get(f"{field}_language")
        if i18n.uses_tc_pack() and language:
            if language != "tc":
                lines.append(_source_language_line(language))
            if semantic is not None:
                semantic.records.append(
                    {
                        "field": field,
                        "text": event[field],
                        "source": event.get("source"),
                        "language": language,
                        "expiry": event.get("expiry"),
                    }
                )

    for e in events:
        lines.append(f"◆ {e.get('name')}")
        source_note(e, "name")
        if e.get("node"):
            lines.append(ui("events.location", value_1=f"{e['node']}"))
        if e.get("ended"):
            lines.append(ui("events.grace_period"))
        else:
            # ★ 2026-10-11：按 expiry 现算（旧：解析时的 timeLeft「254h 56m」）
            left = countdown(e.get("expiry") or "") if e.get("expiry") else e.get("timeLeft")
            lines.append(ui("events.time_limit") + _left(str(left)))
        if e.get("count") is not None and e.get("goal"):
            try:
                pct = int(e["count"]) / max(1, int(e["goal"])) * 100
                lines.append(
                    ui(
                        "events.progress_count",
                        value_1=f"{e['count']}",
                        value_2=f"{e['goal']}",
                        pct=f"{pct:.0f}",
                    )
                )
            except (TypeError, ValueError, ZeroDivisionError):
                lines.append(ui("events.progress") + f"{e.get('count')}/{e.get('goal')}")
        if e.get("desc") and (i18n.is_en() or _HAS_CJK.search(e["desc"])):
            lines.append(ui("events.info") + f"{e['desc']}")
            source_note(e, "desc")
        if e.get("rewards"):
            lines.append(ui("events.rewards") + ui("common.list_separator").join(e["rewards"][:8]))
    return (ui("events.active_title"), lines)


# 武形秘仪（Conclave）声望来源（wiki.warframe.com/w/Conclave）：
#   每周三项（赢得 6 场 / 完成 20 场 / 完成 10 项每日挑战）全部完成 -> 50,000 声望
#   + 10 个稀有资源 + 一个架式 MOD + 100,000 现金（Teshin 站内信）
#   每日挑战最多 8 项（每个模式 2 项），单项目 500 / 1,500 / 3,000 声望，
#   带「Focused」前缀的高级挑战为 6,000 声望
PVP_STANDING_NOTE = (
    "※ 声望：每周三项全完成得 50,000（另附站内信奖励）；"
    "每日挑战 500/1,500/3,000 声望，高级(Focused) 6,000"
)
_PVP_STANDING_NOTE_EN = (
    "※ Standing: completing all three weekly challenges gives 50,000 (plus inbox rewards); "
    "daily challenges give 500/1,500/3,000, Focused challenges 6,000"
)


def fmt_conclave(challenges: Iterable[dict]) -> tuple[str, list[str]]:
    """武形秘仪（Conclave）每日/每周挑战 + 声望来源说明。"""
    challenges = list(challenges or [])
    if not challenges:
        return (
            ui("conclave.short_title"),
            [ui("conclave.empty")],
        )
    lines = []
    cur = None
    for c in challenges:
        if c.get("cat") != cur:
            cur = c.get("cat")
            lines.append(ui("conclave.section", v1=cur))
            lines.append(ui("conclave.columns"))
        val = f" ×{c['value']}" if c.get("value") else ""
        lines.append(f"· {str(c.get('mode')).replace('　', ' ')}　{c.get('text')}{val}")
    lines.append(ui("conclave.standing_note"))
    return (ui("conclave.title"), lines)


def _vault_left(data: dict) -> str:
    """Prime 重生本期剩余：按 expiry 现算（「X天X小时」），无 expiry 才用解析时的字符串。"""
    exp = data.get("expiry") or ""
    return countdown(exp) if exp else (data.get("timeLeft") or "?")


def _vault_unnamed_note(data: dict) -> list[str]:
    """词表未收录的条目（显示为路径美化名 +「（未收录）」）的计数注脚。"""
    n = len(data.get("unnamed") or [])
    if not n:
        return []
    return [ui("resurgence.unnamed_note", count=n)]


def _vault_currency(it: dict) -> str:
    """阿耶商店的兑换货币名：御品阿耶 / 阿耶精华（英文 Regal Aya / Aya）。"""
    if i18n.uses_tc_pack():
        key = (
            "/Lotus/Language/PrimeStore/Store_PrimeTokens"
            if it.get("prime_currency", True)
            else "/Lotus/Language/Consumables/SchismKeysName"
        )
        english = "Regal Aya" if it.get("prime_currency", True) else "Aya"
        return language_term(key, official_en=english).display()
    if it.get("prime_currency", True):
        return "Regal Aya" if i18n.is_en() else "御品阿耶"
    return "Aya" if i18n.is_en() else "阿耶精华"


def _vault_head(data: dict, card: CardPage, *, with_empty_hint: bool = False) -> list[str]:
    """出库 / 阿耶两张卡共用的卡首：本期剩余 + 下一期（均为「◆ 标签：值」答案行）。"""
    _left_v = _vault_left(data)
    lines = []
    card.summary(lines, ui("resurgence.rotation", remaining=_left(_left_v)))
    if data.get("next"):
        _cd = countdown(data.get("next_expiry", ""))
        _when = _in_en(_cd) if i18n.is_en() else ui("resurgence.opens_in", duration=_cd)
        card.summary(lines, ui("resurgence.next", name=data["next"], when=_when))
    elif data.get("next_unannounced"):
        # DE 给了下一轮的时间点、但没公布内容（FeaturedItem 为空串）
        _cd = countdown(data.get("next_open", ""))
        _when = _in_en(_cd) if i18n.is_en() else ui("resurgence.opens_in", duration=_cd)
        card.summary(lines, ui("resurgence.next_unannounced", when=_when))
    elif with_empty_hint:
        # 排期表里没有更多数据时明说，别留空标题让用户以为插件坏了
        card.summary(lines, ui("resurgence.next_unknown"))
    if data.get("evergreen_unavailable"):
        lines.append(ui("resurgence.community_source"))
    return lines


def fmt_prime_vault(
    data: Optional[dict],
    page: int = 1,
    page_size: int = 12,
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """御品阿耶精华 / Prime 重生（Varzia），支持翻页。

    Args:
        data: ``prime_vault`` 的产物。
        page: 页码，从 1 开始。
        page_size: 每页可兑换条目数（本期 + 常驻合并成一列翻页）。

    Returns:
        ``(标题含页码, 行列表)``。
    """
    if not data or not (data.get("items") or data.get("evergreen")):
        return (
            ui("resurgence.title"),
            [ui("resurgence.data_unavailable")],
        )
    card = semantic or CardPage("primevault", "redemption", "PRIME VAULT")
    lines = _vault_head(data, card, with_empty_hint=True)

    S = "　"

    def _cells(tag: str, it: dict) -> tuple[str, str, str]:
        cur = _vault_currency(it)
        return f"[{tag}]", it["name"], f"{it.get('prime', 1)} {cur}"

    rows = [_cells(ui("resurgence.current"), it) for it in (data.get("items") or [])] + [
        _cells(ui("resurgence.permanent"), it) for it in (data.get("evergreen") or [])
    ]
    if rows:
        total = len(rows)
        page, pages = page_window(page, total, page_size)
        card.page_position = (page, pages)
        if data.get("evergreen_unavailable") or pages > 1:
            card.page_line = len(lines)
        if data.get("evergreen_unavailable"):
            card.summary(
                lines,
                ui("resurgence.current_count", total=f"{total}", page=f"{page}", pages=f"{pages}"),
            )
        else:
            count = ui(
                "resurgence.count",
                current=len(data.get("items") or []),
                evergreen=len(data.get("evergreen") or []),
                total=total,
            )
            card.summary(
                lines,
                count + (ui("resurgence.page_hint", page=page, pages=pages) if pages > 1 else ""),
            )
        card.heading(lines, ui("resurgence.table"))
        table = card.table(
            lines, ("chip", "name", "value"), ui("resurgence.columns").lstrip(S).split(S)
        )
        for cells in rows[(page - 1) * page_size : page * page_size]:
            table.append(lines, cells)
    lines += _vault_unnamed_note(data)
    return (
        ui("resurgence.title")
        if i18n.uses_tc_pack()
        else ("Prime Resurgence (Varzia)" if i18n.is_en() else "御品阿耶精华 / Prime 重生"),
        lines,
    )


# ★ 2026-10-16 部件按**杜卡德价值**金 / 银 / 铜三色（渲染层 render._SPAN_COLORS 的 g / s / b）：
#   100 = 金、45 / 65 = 银、15 / 25 = 铜；查不到价值（Forma 蓝图等、或价格源不可用）不染色。
#   ⚠ 不按遗物槽位稀有度 —— 100 金币的部件也会出现在罕见 / 常见槽位（维护者 10-16 指出）。
#   价格与「遗物」卡同源（WM 杜卡德榜单，api_client.ducats_price_map）。


def ducats_of(prices: Optional[dict], name: str) -> int:
    """部件名 → 杜卡德价值（查不到返回 0）。键与 fmt_relic_rewards 同口径（原名或去空格名）。"""
    return _ducat_value(_reward_price(prices or {}, name)) or 0


def _reward_price(prices: dict, name: str, identity=None) -> dict:
    if identity and (by_id := getattr(prices, "identities", None)) is not None:
        keys = (identity.get("asset"), identity.get("language_key"))
        return next((by_id[key] for key in keys if key and key in by_id), {})
    compact = re.sub(r"\s+", "", name or "")
    return prices.get(name) or prices.get(compact) or prices.get(compact.casefold()) or {}


def _ducat_value(p: dict) -> Optional[int]:
    try:
        value = p.get("ducats")
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def ducat_span(ducats: int, text: str) -> str:
    """按杜卡德价值给文本包染段标记：100 金 / 45·65 银 / 15·25 铜；0 原样返回。"""
    c = "g" if ducats >= 100 else "s" if ducats >= 45 else "b" if ducats > 0 else ""
    return f"⟦{c}⟧{text}⟦/{c}⟧" if c and text else text


def _vault_relic_order(name: str) -> tuple:
    """出库遗物排序：古纪 → 前纪 → 中纪 → 后纪（→ 安魂 / 全能），同档按代号自然序。"""
    era, _, category = drops.relic_lookup_key(name).partition(" ")
    tier = _RELIC_TIER_EN2CN.get(era.title())
    rank = _RELIC_CN_TIERS.index(tier) if tier else 99
    return (rank, _relic_sort_key(category.upper()) if category else (9, name, 0))


# 「出库」清单的分组顺序与标题（kind 值见 de_worldstate._vault_kind）
_VAULT_GROUPS: tuple[tuple[str, str], ...] = (
    ("frame", "Prime 战甲"),
    ("weapon", "Prime 武器"),
    ("sentinel", "Prime 守护与守护武器"),
)
_VAULT_GROUPS_EN = {
    "frame": "Prime Warframes",
    "weapon": "Prime Weapons",
    "sentinel": "Prime Companions & Companion Weapons",
}


# DE 名称表中的装备分类及源力石图标。市场部件名使用去掉图标的文本。
_REWARD_PREFIX = re.compile(
    r"^(?:<(?:ARCHWING|SHARD_(?:RED|BLUE|GREEN|YELLOW|ORANGE|VIOLET)_SIMPLE)>\s*)+"
)


def relic_reward_name(zh: str) -> str:
    """用同一遗物奖励身份查目标语，最后使用已核对的英文奖励原文。"""
    if not zh or not i18n.is_en():
        return zh
    row = drops.legacy_reward_id(zh)
    name = drops.relic_reward_term(row)
    if not name:
        legacy = _REWARD_PREFIX.sub("", _pool_name_en(zh))
        english = legacy if legacy.isascii() else ""
        if i18n.uses_tc_pack():
            return official_item_display(english, official_en=english)
        return english or ui("term.missing")
    return f"{row['quantity']}X {name}" if row.get("quantity") else name


def fmt_prime_vault_list(
    data: Optional[dict],
    relic_parts: Optional[dict] = None,
    prices: Optional[dict] = None,
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """出库清单：整套名按战甲、武器、守护分组，遗物另列各档奖励。

    与 :func:`fmt_prime_vault` 的分工（2026-09-17 维护者要求拆开）：
      · ``阿耶`` = 御品阿耶兑换表（带价格，含装饰与组合包，可翻页）
      · ``出库`` = 本清单：只看**这一期能从宝库刷到哪些整套 Prime 道具**

    此前两者输出完全一样，玩家反馈「出库指令和阿耶指令为什么是一样的」。
    """

    def priced_part(part) -> str:
        name = relic_reward_name(str(part))
        identity = drops.legacy_reward_id(str(part))
        value = _ducat_value(_reward_price(prices if prices is not None else {}, name, identity))
        return ducat_span(value or 0, name)

    if not data:
        return (
            ui("resurgence.vault_list_title"),
            [ui("resurgence.data_unavailable")],
        )
    items = list(data.get("items") or [])
    card = semantic or CardPage("primevault", "relic_parts", "PRIME VAULT")
    lines = _vault_head(data, card)

    known = {k for k, _ in _VAULT_GROUPS}
    _group_keys = {
        "warframe": "resurgence.group_warframe",
        "weapon": "resurgence.group_weapon",
        "companion": "resurgence.group_companion",
    }
    for kind, label in _VAULT_GROUPS:
        group = [it for it in items if it.get("kind") == kind]
        if not group:
            continue
        g_label = ui(_group_keys[kind]) if kind in _group_keys else label
        card.heading(lines, ui("resurgence.group_heading", label=g_label, count=len(group)))
        lines += [f"· {it['name']}" for it in group]

    # ★ 2026-10-16：本期出库遗物 + 每个遗物的全部部件（稀有 → 罕见 → 常见，对应金 / 银 / 铜）。
    #   旧实现把遗物也算进下面「装饰 / 组合包（不能用遗物刷取）」注脚，等于把遗物说成了装饰品。
    relics = sorted(
        (it for it in items if it.get("kind") == "relic"),
        key=lambda it: _vault_relic_order(drops.varzia_item_key(it) or it["name"]),
    )
    if relics:
        card.heading(lines, ui("resurgence.vaulted_relics_heading", count=len(relics)))
        for it in relics:
            cur = _vault_currency(it)
            key = drops.varzia_item_key(it)
            name = relic_cn(key.title()) if key and it.get("quality", True) else it["name"]
            card.section(lines, f"{name}　{it.get('prime', 1)} {cur}")
            index = relic_parts or {}
            rw = index.get(key) or index.get(it["name"]) or {}
            rows = [
                (tag, tag_en, rw.get(tag) or [])
                for tag, tag_en in (("稀有", "Rare"), ("罕见", "Uncommon"), ("常见", "Common"))
            ]
            rows = [(tag, tag_en, parts) for tag, tag_en, parts in rows if parts]
            if rows:
                lines += [
                    f"· {language_term(f'/Lotus/Language/Labels/{tag_en.upper()}').text if i18n.uses_tc_pack() else (tag_en if i18n.is_en() else tag)}　"
                    + ui("common.list_separator").join(map(priced_part, parts))
                    for tag, tag_en, parts in rows
                ]
            else:
                lines.append(ui("resurgence.relic_parts_unlisted"))
    other = [
        it
        for it in items
        if it.get("kind") not in known and it.get("kind") not in {"relic", "unknown"}
    ]
    if other:
        names = ui("common.list_separator").join(it["name"] for it in other[:3])
        more = ui("resurgence.other_more", count=len(other)) if len(other) > 3 else ""
        lines.append(ui("resurgence.other_note", names=names, more=more))
    if not items:
        lines.append(ui("resurgence.vault_empty"))
    lines.append(ui("resurgence.vault_note_relics" if relics else "resurgence.vault_note_sets"))
    lines += _vault_unnamed_note(
        {
            "unnamed": [
                it["name"]
                for it in items
                if it["name"] == ui("term.missing")
                or "（未收录）" in it["name"]
                or "(unlisted)" in it["name"]
                or ui("resurgence.unlisted", name="") in it["name"]
            ]
        }
    )
    return (ui("resurgence.vault_list_current"), lines)


def fmt_clan_rewards(rewards: Iterable[dict]) -> tuple[str, list[str]]:
    """每周氏族组队奖励。"""
    rewards = list(rewards or [])
    if not rewards:
        return (
            ui("clan.empty_title"),
            [ui("clan.empty")],
        )
    lines = []
    for w in rewards:
        lines.append(ui("clan.week", region=f"{w.get('region')}", week=f"{w.get('week')}"))
        lines.append(ui("clan.columns"))
        for r in w.get("rewards") or []:
            cnt = f" ×{r['count']}" if r.get("count") else ""
            lines.append(
                ui(
                    "clan.reward",
                    points=f"{r.get('points')}",
                    value_2=str(r.get("name")).replace("　", " "),
                    cnt=f"{cnt}",
                )
            )
    if any(w.get("next_unavailable") for w in rewards):
        lines.append(ui("clan.community_source"))
    return (ui("clan.weekly_title"), lines)


def fmt_flash_sales(
    sales: Iterable[dict],
    page: int = 1,
    page_size: int = 15,
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """游戏内商店在售礼包，支持翻页。

    Args:
        sales: 礼包列表。
        page: 页码，从 1 开始。
        page_size: 每页条数。

    Returns:
        ``(标题含页码, 行列表)``。
    """
    sales = list(sales or [])
    if not sales:
        return (
            ui("flashsales.short_title"),
            [ui("flashsales.empty")],
        )
    total = len(sales)
    page, pages = page_window(page, total, page_size)
    card = semantic or CardPage("flashsales", "bundles", "DAILY DEALS")
    card.page_position = (page, pages)
    chunk = sales[(page - 1) * page_size : page * page_size]
    n_long = sum(1 for s in sales if (s.get("end") or "")[:10] >= "2029")
    lines = []
    card.summary(
        lines,
        ui("flashsales.count", total=f"{total}", n_long=f"{n_long}", value_3=f"{total - n_long}"),
    )
    card.heading(lines, ui("flashsales.bundles"))
    table = card.table(lines, ("name", "prose"), ui("flashsales.columns").lstrip("　").split("　"))
    for s in chunk:
        end = (s.get("end") or "")[:10]
        long_run = end >= "2029"  # DE 用 2030 表示「长期在售」
        tag = (
            ui("flashsales.ongoing")
            if long_run
            else (ui("flashsales.until", end=f"{end}") if end else "—")
        )
        table.append(lines, (str(s.get("name")).replace("　", " "), tag))
    if pages > 1:
        card.page_line = len(lines)
        lines.append(
            ui("flashsales.pagination", page=f"{page}", pages=f"{pages}", total=f"{total}")
        )
    lines.append(ui("flashsales.name_source"))
    return (ui("flashsales.title"), lines)


# ---------------------------------------------------------------------------
# 市场排行 / 趋势
# ---------------------------------------------------------------------------


def official_item_display(english: str, legacy: str = "", *, official_en="") -> str:
    """消费已登记的旧奖励名，或定位唯一的官方资产身份。"""
    from .game_terms import tc_name_matches

    if legacy and (name := drops.relic_reward_term(drops.legacy_reward_id(legacy))):
        return name
    matches = tc_name_matches(english)
    identities = {row[0] for row in matches if row[2].casefold() == english.casefold()}
    if len(identities) == 1:
        return term(next(iter(identities)), "name", official_en=official_en).display()
    if len(identities) > 1:
        resolved = {
            res.text
            for ident in identities
            if (res := term(ident, "name")).resolved_locale and res.text
        }
        if len(resolved) == 1:
            return next(iter(resolved))
    return official_en or ui("term.missing")


def _item_name(r: dict) -> str:
    """排行行的物品名：中文模式 zh 优先，英文模式 en 优先。"""
    if i18n.uses_tc_pack():
        english = r.get("en") or r.get("official_en") or ""
        ref = r.get("game_ref") or r.get("gameRef")
        if not ref and "mod" in (r.get("tags") or ()):
            from .damage_calc import find_mod_exact

            mod = find_mod_exact(r.get("en") or r.get("zh") or "") or {}
            ref = mod.get("_source_unique_name")
        if ref:
            result = term(ref, "name", official_en=english)
            if result.resolved_locale:
                return result.text
        label = r.get("name") or ""
        legacy = r.get("zh") or label
        if not english and label and not _HAS_CJK.search(label):
            english = label
        return official_item_display(english, legacy, official_en=english)
    if i18n.is_en():
        return r.get("en") or r.get("zh") or r.get("slug") or "?"
    return r.get("zh") or r.get("en") or r["slug"]


# 排行分类键（用户输入口径，别改）→ 英文分类名
_RANK_CAT_EN = {
    "甲": "Warframe",
    "武器": "Weapon",
    "卡": "MOD",
    "部件": "Parts",
    "赋能": "Arcane",
    "主武": "Primary",
    "副武": "Secondary",
    "近战": "Melee",
    "遗物": "Relic",
}


def _short_t(t: str, hourly: bool) -> str:
    """把统计时间戳压短：日线只留 MM-DD，小时线留 MM-DD HH时。

    ``hourly`` 由**调用方按序列口径**给（不能按序列长度猜：48 小时线有 48 个点，
    比 90 天日线的点数还多，长度启发式会把小时线判成日线 —— 2026-10-23 修）。
    """
    s = t.strip() if isinstance(t, str) else ""
    dt = parse_iso(s)
    if dt is None:
        return s
    if not hourly:
        return dt.strftime("%m-%d")
    try:
        local = local_datetime(dt)
    except (ValueError, OSError, OverflowError):
        return ""
    if local.minute:
        return local.strftime("%m-%d %H:%M")
    return local.strftime(ui("trend.hour"))


# 图表行协议（见 core/render.py「图表行（§CHART）」一节）：格式层只产出**机器行**，
# 画图模式画真实折线图、文本模式展开回方块字 + 「最高/最低/最新」一行。
# JSON 一律 ASCII（ensure_ascii）—— 机器行不参与折行与列宽判定，含全角字符会撑爆卡宽。
def _timeline(rows: list[dict], *, hourly: bool) -> list[dict]:
    """仅在观测起止点之间补齐缺省时段，绝不凭空构造价格。"""
    if len(rows) < 2:
        return rows
    unit = timedelta(hours=1) if hourly else timedelta(days=1)
    max_steps = 48 if hourly else 90
    positions = []
    for row in rows:
        dt = parse_iso(row.get("t"))
        if dt is None:
            return rows
        try:
            pos = dt.astimezone(timezone.utc) if hourly else dt.date()
        except (ValueError, OverflowError):
            return rows
        if positions and (pos <= positions[-1] or (pos - positions[-1]) % unit):
            return rows
        positions.append(pos)
    if positions[-1] - positions[0] > unit * max_steps:
        return rows
    indexed = dict(zip(positions, rows, strict=True))
    timeline = []
    for index in range((positions[-1] - positions[0]) // unit + 1):
        slot = positions[0] + index * unit
        timeline.append(indexed.get(slot) or {"t": slot.isoformat(), "median": None})
    return timeline


def _chart_line(title: str, rows: list[dict], *, hourly: bool, unit: str = "p") -> str:
    """把统计行（``t`` / ``median`` / ``volume``）编成一条 §CHART 机器行。

    缺失或无效的中位价记作 ``null``，渲染时断开实线并以虚线提示中间无报价。
    """
    rows = _timeline(rows, hourly=hourly)
    labels = [_short_t(r.get("t") or "", hourly) for r in rows]
    values = [(r.get("median") or None) for r in rows]
    volumes = [chart_volume(r.get("volume")) for r in rows]
    data = {"title": title, "unit": unit, "labels": labels, "values": values}
    if any(v is not None for v in volumes):
        data["volumes"] = volumes
    return "§CHART" + json.dumps(data, ensure_ascii=True, separators=(",", ":"))


def _fmt_p(v) -> str:
    """价格显示：整数不带小数、小数留 1 位（118.667 → 118.7；空值 → —）。"""
    if not v:
        return "—"
    return f"{v:.1f}".rstrip("0").rstrip(".") + "p"


# 排行分类 → 标签判定（与 api_client.RANK_CATEGORIES 同口径，落盘行上直接过滤）
_RANK_TAG_PRED = {
    # 甲：WM 已下架整件 Prime 甲，实际交易物是套装
    "甲": lambda t: "warframe" in t and "set" in t and "mod" not in t,
    # 武器：整件（暮斩这类非 Prime 整件）+ 套装，排除蓝图/部件
    "武器": lambda t: (
        "weapon" in t and "mod" not in t and "blueprint" not in t and "component" not in t
    ),
    "卡": lambda t: "mod" in t,
    "部件": lambda t: "component" in t,
    "赋能": lambda t: "arcane_enhancement" in t,
    "主武": lambda t: "weapon" in t and "primary" in t and "mod" not in t,
    "副武": lambda t: "weapon" in t and "secondary" in t and "mod" not in t,
    "近战": lambda t: "weapon" in t and "melee" in t and "mod" not in t,
    "遗物": lambda t: "relic" in t,
}


def _rank_sort_key(r: dict) -> float:
    """排序价：只看当前价（48h 成交中位）—— 维护者明确要求按当前价格排序。"""
    return r.get("median48") or 0


# 价格排行入榜的最低 48h 成交笔数（2026-10-25 维护者定：MOD 榜首「均衡点 (Steam Pinnacle Pack)」1600p
# 只有零星成交，疑似 RMT 过账价）—— 冷门物品一两笔离谱成交不代表行情，不进榜
RANK_MIN_VOL48 = 3
RANK_MIN_VOL_NOTE = (
    f"※ 48 小时成交不足 {RANK_MIN_VOL48} 笔的物品不进榜（防冷门物品的刷单 / RMT 过账价把榜单带偏）"
)
_RANK_MIN_VOL_NOTE_EN = (
    f"※ Items with fewer than {RANK_MIN_VOL48} trades in 48h are left out "
    "(keeps wash trades / RMT prices on obscure items from skewing the rankings)"
)


def _rank_has_price(r: dict) -> bool:
    """无当前价（48h）的行不进榜（落盘层已滤，这里兜底）；成交笔数不足的也不进榜。"""
    if not r.get("median48"):
        return False
    vol = r.get("vol48")
    return vol is None or vol >= RANK_MIN_VOL48


def fmt_rank_overview(rows: list[dict]) -> tuple[str, list[str]]:
    """裸「排行」：甲 / 武器 / MOD卡 三组各前五（当前成交中位价降序）。

    卡组在落盘时已只保留 0 级成交（维护者要求「全部可交易的 0 级卡片」）。
    """
    groups = [
        ("甲", ui("rank.warframe")),
        ("武器", ui("rank.weapon")),
        ("卡", ui("rank.mod")),
    ]
    lines: list[str] = []
    tops: list[str] = []  # 卡首答案：各榜榜首
    empty = True
    for cat, title in groups:
        pred = _RANK_TAG_PRED[cat]
        sel = sorted(
            [r for r in rows if pred(set(r.get("tags") or [])) and _rank_has_price(r)],
            key=_rank_sort_key,
            reverse=True,
        )[:5]
        if not sel:
            continue
        empty = False
        # ◆ 行是 section（整行绘制、不参与列对齐），表头必须独立成行才能与
        # 数据列对齐
        lines.append(f"◆ {title}")
        lines.append(ui("rank.columns"))
        _tl = {
            "甲": ui("rank.warframes"),
            "武器": ui("rank.weapons"),
            "卡": ui("rank.mods"),
        }[cat]
        tops.append(f"{_tl} {_item_name(sel[0])} {_fmt_p(sel[0].get('median48'))}")
        for r in sel:
            name = _item_name(r)
            lines.append(
                "· "
                + "　".join(
                    [
                        name,
                        _fmt_p(r.get("median48")),
                        _fmt_p(r.get("min48")),
                        _fmt_p(r.get("max48")),
                        _fmt_p(r.get("median_prev")),
                    ]
                )
            )
    if empty:
        return (
            ui("rank.title"),
            [ui("rank.no_snapshot")],
        )
    # ★ 2026-10-03 口径注脚（选 A）：数据源 = statistics_closed 真实成交，
    #   不是 statistics_live 挂单价（第三方「加权平均价」实为后者，实测高 13~15%）。
    lines.insert(0, ui("rank.leaders") + "｜".join(tops))
    lines.append(ui("rank.overview_price_note"))
    lines.append(ui("rank.categories_note"))
    lines.append(ui("rank.trade_threshold", count=RANK_MIN_VOL48))
    return (ui("rank.overview_title"), lines)


def fmt_rank_table(category: str, rows: list[dict]) -> tuple[str, list[str]]:
    """分类价格榜：取 20 种按当前成交中位价降序。"""
    pred = _RANK_TAG_PRED.get(category)
    cat_title = (
        ui("rank.tc_category", category=ui("rank.category_" + _RANK_CAT_EN[category].lower()))
        if i18n.uses_tc_pack() and category in _RANK_CAT_EN
        else (
            f"{_RANK_CAT_EN.get(category, category)} Price Rankings"
            if i18n.is_en()
            else f"{category}价格排行"
        )
    )
    if not pred:
        return (cat_title, [ui("rank.unknown_category", v1=category)])
    sel = sorted(
        [r for r in rows if pred(set(r.get("tags") or [])) and _rank_has_price(r)],
        key=_rank_sort_key,
        reverse=True,
    )[:20]
    if not sel:
        return (
            cat_title,
            [ui("rank.no_trades")],
        )
    _top = sel[0]
    lines = [
        ui("rank.compact_leader", v1=_item_name(_top), v2=_fmt_p(_top.get("median48"))),
        ui("rank.compact_list_heading", v1=len(sel)),
        ui("rank.columns"),
    ]
    for r in sel:
        name = _item_name(r)
        lines.append(
            "· "
            + "　".join(
                [
                    name,
                    _fmt_p(r.get("median48")),
                    _fmt_p(r.get("min48")),
                    _fmt_p(r.get("max48")),
                    _fmt_p(r.get("median_prev")),
                ]
            )
        )
    # ★ 2026-10-03 口径注脚（同上）：真实成交↔挂单价 必须写明，防与挂单站对比误判。
    lines.append(ui("rank.list_price_note"))
    lines.append(ui("rank.trade_threshold", count=RANK_MIN_VOL48))
    return (cat_title, lines)


# DE 周报 itemType → 中文分类（「主武」= 步枪+霰弹枪合并，「副武」= 手枪）
_RIVEN_ITEM_TYPE = {
    "近战": ("Melee Riven Mod",),
    "步枪": ("Rifle Riven Mod",),
    "霰弹枪": ("Shotgun Riven Mod",),
    "手枪": ("Pistol Riven Mod",),
    "空战": ("Archgun Riven Mod",),
    "Zaw": ("Zaw Riven Mod",),
    "组合枪": ("Kitgun Riven Mod",),
    "主武": ("Rifle Riven Mod", "Shotgun Riven Mod"),
    "副武": ("Pistol Riven Mod",),
}


def _riven_pair(entries: list[dict], itypes: tuple, veiled: bool = False) -> dict:
    """把周报条目按武器聚合：{compat: {"m0","p0","m1","p1","pop"}}。

    compatibility 为 null 的条目是**未开紫卡** —— 每个武器类别各有一条
    （步枪未开/手枪未开/…）。必须按 itemType 分键，否则会互相覆盖只剩一条
    （上一版就因为都挤进 None 键，五组里只显示出一行 590p）；
    且武器组聚合时要把它们排除（veiled=False），不然「未开·步枪」会混进
    步枪武器榜里。
    """
    itypes = set(itypes)
    out: dict[str, dict] = {}

    def add(e: dict):
        c = e.get("compatibility")
        if c is None:
            if not veiled:
                return
            c = "未开·" + e["itemType"]
        d = out.setdefault(c, {"m0": None, "p0": None, "m1": None, "p1": None})
        if e.get("rerolled"):
            d["m1"], d["p1"] = e.get("median"), e.get("pop")
        else:
            d["m0"], d["p0"] = e.get("median"), e.get("pop")

    for e in entries:
        if e.get("itemType") in itypes:
            add(e)
    return out


# 官方物品名「<类别> Riven Mod」（DE 词表），未开状态按 WM 的写法加 (Veiled)
_VEILED_TYPE_EN = {
    "Melee": "Melee Riven Mod (Veiled)",
    "Rifle": "Rifle Riven Mod (Veiled)",
    "Shotgun": "Shotgun Riven Mod (Veiled)",
    "Pistol": "Pistol Riven Mod (Veiled)",
    "Archgun": "Archgun Riven Mod (Veiled)",
    "Zaw": "Zaw Riven Mod (Veiled)",
    "Kitgun": "Kitgun Riven Mod (Veiled)",
    "Robotic": "Companion Weapon Riven Mod (Veiled)",
    "Amalgam": "Amalgam Riven Mod (Veiled)",
}
_RIVEN_CAT_EN = {
    "近战": "Melee",
    "步枪": "Rifle",
    "霰弹枪": "Shotgun",
    "手枪": "Pistol",
    "空战": "Archgun",
    "Zaw": "Zaw",
    "组合枪": "Kitgun",
    "主武": "Primary",
    "副武": "Secondary",
    "未开": "Unrevealed",
}


_VEILED_TYPE_UI_KEYS = {
    "Melee": "riven.veiled_type_melee",
    "Rifle": "riven.veiled_type_rifle",
    "Shotgun": "riven.veiled_type_shotgun",
    "Pistol": "riven.veiled_type_pistol",
    "Archgun": "riven.veiled_type_archgun",
    "Zaw": "riven.veiled_type_zaw",
    "Kitgun": "riven.veiled_type_kitgun",
    "Robotic": "riven.veiled_type_robotic",
    "Amalgam": "riven.veiled_type_amalgam",
}


def _veiled_name(key: str) -> str:
    """未开紫卡类别名（键为 DE 的 Melee / Rifle / … 英文类别）。"""
    ui_key = _VEILED_TYPE_UI_KEYS.get(key)
    if ui_key:
        return ui(ui_key)
    return ui("riven.veiled_type_fallback", key=key)


_VEILED_TYPE_ZH = {
    "Melee": "近战未开紫卡",
    "Rifle": "步枪未开紫卡",
    "Shotgun": "霰弹枪未开紫卡",
    "Pistol": "手枪未开紫卡",
    "Archgun": "空战未开紫卡",
    "Zaw": "Zaw 未开紫卡",
    "Kitgun": "组合枪未开紫卡",
    "Robotic": "守护未开紫卡",
    "Amalgam": "融合未开紫卡",
}

# 「wr 未开」不带类别时用的固定展示顺序（与 _VEILED_SLUGS 的键一致）
_VEILED_ORDER = ("Melee", "Rifle", "Shotgun", "Pistol", "Archgun", "Kitgun", "Zaw", "Robotic")


def fmt_wm_veiled_summary(stats: dict) -> tuple[str, list[str]]:
    """「wr 未开」不带类别：列 8 个类别当前中位/最低/最高（数据源 `wm_veiled_stats`）。

    ★ 2026-10-23 加：玩家报「wr 手枪未开 搜不到」，顺手给无类别时一个总览入口。
    """
    if not stats:
        return (
            ui("riven.veiled_wm_title"),
            [ui("riven.veiled_wm_empty")],
        )
    lines = [
        ui("riven.veiled_wm_heading"),
        ui("riven.veiled_wm_columns"),
    ]
    for key in _VEILED_ORDER:
        d = stats.get(key)
        if not d:
            continue
        lines.append(
            "· "
            + "　".join(
                [
                    _veiled_name(key),
                    _fmt_p(d.get("median")),
                    _fmt_p(d.get("min")),
                    _fmt_p(d.get("max")),
                ]
            )
        )
    lines.append(ui("riven.veiled_wm_tip"))
    return (ui("riven.veiled_prices_title"), lines)


# 「WM挂单 vs 周报参考价」的变化：相对偏离不足此值记「≈」（挂单价≠成交价，只看大幅偏离）
_RIVEN_NOW_FLAT = 0.15


def _riven_delta(ref, now) -> str:
    """周报参考价 → WM 挂单中位的变化：``▲133%`` / ``▼19%`` / ``≈`` / ``—``（缺数）。"""
    if not ref or not now:
        return "—"
    r = float(now) / float(ref) - 1
    if abs(r) < _RIVEN_NOW_FLAT:
        return "≈"
    return f"{'▲' if r > 0 else '▼'}{abs(r) * 100:.0f}%"


def _riven_row(
    name: str, d: dict, veiled: bool = False, *, now: Optional[dict] = None, with_now: bool = False
) -> str:
    """紫卡榜一行：武器　0洗中位　0洗热度　已洗中位　已洗热度　参考价［　WM挂单　变化］。

    ``with_now``（2026-10-25）：管理员手动拉过 WM 现价时追加两列；``now`` = 该武器的快照行
    （``median`` = 挂单最低 20 条中位），没抓到的武器两列写「—」。
    """
    if veiled:  # 未开卡只有一张「中位 + 热度」，放进 0 洗列
        d = {"m0": d.get("m0"), "p0": d.get("p0"), "m1": None, "p1": None}
    ref = min([x for x in (d.get("m0"), d.get("m1")) if x], default=None)
    cells = [
        name,
        _fmt_p(d.get("m0")),
        f"{d['p0']}%" if d.get("p0") is not None else "—",
        _fmt_p(d.get("m1")),
        f"{d['p1']}%" if d.get("p1") is not None else "—",
        _fmt_p(ref),
    ]
    if with_now:
        med = (now or {}).get("median")
        cells += [_fmt_p(med) if med else "—", _riven_delta(ref, med)]
    return "· " + "　".join(cells)


_RIVEN_HEAD = "　武器　0洗中位　0洗热度　已洗中位　已洗热度　参考价"
_RIVEN_HEAD_EN = "　Weapon　Unrolled Median　Unrolled Pop　Rerolled Median　Rerolled Pop　Ref Price"


def _riven_head(with_now: bool = False) -> str:
    """紫卡热度榜表头；with_now 时追加「WM挂单 / 变化」两列。"""
    return ui("riven.trends_columns") + (ui("riven.trends_columns_now") if with_now else "")


def _riven_now_note(now_ts: str) -> str:
    """WM 现价两列的注脚；没拉过现价时提示管理员可拉。"""
    if not now_ts:
        return ui("riven.trends_now_prompt")
    when = format_time(now_ts, "%Y-%m-%d %H:%M")
    pulled = ui("riven.trends_pulled_at", when=when) if when else ""
    return ui("riven.trends_now_note", pulled=pulled, flat=f"{_RIVEN_NOW_FLAT * 100:.0f}")


def _riven_weapon_name(c, zhmap: dict) -> str:
    """周报条目的武器名：中文模式取 zhmap 译名，英文模式直接用英文原名。"""
    if i18n.is_en():
        return c or "Unrevealed Riven"
    return zhmap.get((c or "").lower()) or c or "未开紫卡"


def fmt_riven_weekly(
    snap: dict, zhmap: dict, *, now: Optional[dict] = None, now_ts: str = ""
) -> tuple[str, list[str]]:
    """裸「紫卡排行」：近战/手枪/步枪/霰弹枪/未开 五组各前五（按周销量热度）。

    ``now`` / ``now_ts``（2026-10-25）：管理员手动拉的 WM 现价（键 = 武器英文名小写），
    有就每行追加「WM挂单 / 变化」两列。
    """
    entries = snap.get("entries") or []
    with_now = bool(now)
    lines: list[str] = []
    for label, itype in (
        (ui("riven.cat_melee"), ("Melee Riven Mod",)),
        (ui("riven.cat_pistol"), ("Pistol Riven Mod",)),
        (ui("riven.cat_rifle"), ("Rifle Riven Mod",)),
        (ui("riven.cat_shotgun"), ("Shotgun Riven Mod",)),
        (ui("riven.cat_archgun"), ("Archgun Riven Mod",)),
    ):
        pool = _riven_pair(entries, itype)
        ranked = sorted(pool, key=lambda c: -(pool[c]["p0"] or 0))[:5]
        if not ranked:
            continue
        lines.append(f"◆ {label}")
        lines.append(_riven_head(with_now))
        for c in ranked:
            name = _riven_weapon_name(c, zhmap)
            lines.append(
                _riven_row(name, pool[c], now=(now or {}).get((c or "").lower()), with_now=with_now)
            )
    when = format_time(snap.get("fetched"))
    lines.append(ui("riven.weekly_sort_note"))
    lines.append(ui("riven.weekly_full_list_tip"))
    lines.append(_riven_now_note(now_ts if with_now else ""))
    lines.append(ui("riven.weekly_fetched_note", when=when or ui("riven.time_unknown")))
    return (ui("riven.trends_title"), lines)


def _riven_page_note(cat: str, page: int, pages: int, veiled: bool = False) -> str:
    """紫卡热度榜的翻页注脚（veiled=True 为「未开」视图，命令词固定为「未开」）。"""
    zh_cat = "未开" if veiled else cat
    en_cat = "unrevealed" if veiled else _RIVEN_CAT_EN.get(cat, cat).lower()
    cat_key = {
        "近战": "riven.cat_melee",
        "手枪": "riven.cat_pistol",
        "步枪": "riven.cat_rifle",
        "霰弹枪": "riven.cat_shotgun",
        "空战": "riven.cat_archgun",
        "组合枪": "riven.cat_kitgun",
        "Zaw": "riven.cat_zaw",
        "未开": "riven.cat_veiled",
        "主武": "riven.cat_primary",
        "副武": "riven.cat_secondary",
    }.get(zh_cat)
    shown_cat = (
        ui(cat_key) if i18n.uses_tc_pack() and cat_key else (en_cat if i18n.is_en() else zh_cat)
    )
    if page < pages:
        return ui(
            "riven.trends_page_next", page=page, pages=pages, cat=shown_cat, next_page=page + 1
        )
    return ui("riven.trends_page_last", page=page, pages=pages)


def fmt_riven_type(
    cat: str,
    snap: dict,
    zhmap: dict,
    page: int = 1,
    page_size: int = 10,
    veiled_wm: Optional[dict] = None,
    now: Optional[dict] = None,
    now_ts: str = "",
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """「紫卡排行 类型」：按首要排序 0洗热度降序、次要已洗热度降序；参考价=较低中位。

    ``now`` / ``now_ts``：同 `fmt_riven_weekly`（未开视图不加）。

    ``veiled_wm``：未开紫卡的 WM 实时成交价（``wm_veiled_stats`` 产物）。
    DE 周报的未开条目是一周口径且明显偏高（组合枪/Zaw 报 590-600p，WM 实时
    个位数 P），有 WM 数据时未开视图一律用它。
    """
    if cat == "未开" and veiled_wm:
        rows = sorted(veiled_wm.items(), key=lambda kv: -(kv[1].get("median") or 0))
    elif cat == "未开":
        # 未开紫卡 = compatibility 为 null 的条目，按武器类别各有一条
        # （键形如「未开·Melee Riven Mod」，翻译成中文类别名）。
        # ⚠️ 必须先把条目过滤到只剩未开，否则 itemType 过滤会把该类别
        # 的所有武器都带进来（上一版就因此列出 419 "种"）。
        veiled_entries = [e for e in (snap.get("entries") or []) if not e.get("compatibility")]
        pool = _riven_pair(
            veiled_entries, tuple(e["itemType"] for e in veiled_entries), veiled=True
        )
        rows = sorted(pool.items(), key=lambda kv: -(kv[1]["p0"] or 0))
    else:
        itypes = _RIVEN_ITEM_TYPE.get(cat)
        if not itypes:
            return (
                ui("riven.trends_cat_title", cat=cat),
                [ui("riven.trends_unknown_cat", cat=cat)],
            )
        pool = _riven_pair(snap.get("entries") or [], itypes)
        # 首要排序：0洗热度；次要：已洗热度（均降序）
        rows = sorted(pool.items(), key=lambda kv: (-(kv[1]["p0"] or 0), -(kv[1]["p1"] or 0)))
    _cat_key = {
        "近战": "riven.cat_melee",
        "手枪": "riven.cat_pistol",
        "步枪": "riven.cat_rifle",
        "霰弹枪": "riven.cat_shotgun",
        "空战": "riven.cat_archgun",
        "组合枪": "riven.cat_kitgun",
        "Zaw": "riven.cat_zaw",
        "未开": "riven.cat_veiled",
        "主武": "riven.cat_primary",
        "副武": "riven.cat_secondary",
    }.get(cat)
    cat_disp = ui(_cat_key) if _cat_key else (_RIVEN_CAT_EN.get(cat, cat) if i18n.is_en() else cat)
    cat_title = ui("riven.trends_cat_title", cat=cat_disp)
    if not rows:
        return (
            cat_title,
            [ui("riven.trends_no_records")],
        )
    total = len(rows)
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
    chunk = rows[(page - 1) * page_size : page * page_size]
    if cat == "未开" and veiled_wm:
        lines = [ui("riven.veiled_wm_heading_median"), ui("riven.veiled_wm_columns")]
        for tkey, d in chunk:
            name = _veiled_name(tkey)
            lines.append(
                "· "
                + "　".join(
                    [name, _fmt_p(d.get("median")), _fmt_p(d.get("min")), _fmt_p(d.get("max"))]
                )
            )
        if semantic:
            semantic.table_from_lines(lines, ("name", "value", "value", "value"), 1, len(lines))
        lines.append(ui("riven.veiled_wm_source_note"))
        if semantic:
            semantic.page_line = len(lines)
        lines.append(_riven_page_note(cat, page, pages, veiled=True))
        return (cat_title, lines)
    lines = [ui("riven.trends_total_header", total=total)]
    with_now = bool(now) and cat != "未开"
    if cat == "未开":
        lines.append(ui("riven.trends_veiled_columns"))
    else:
        lines.append(_riven_head(with_now))
    for c, d in chunk:
        if cat == "未开":
            base_t = (c or "").replace("未开·", "").replace(" Riven Mod", "")
            name = _veiled_name(base_t)
            ref = d.get("m0") or d.get("m1")
            lines.append(
                "· "
                + "　".join(
                    [
                        name,
                        _fmt_p(d.get("m0")),
                        f"{d['p0']}%" if d.get("p0") is not None else "—",
                        _fmt_p(ref),
                    ]
                )
            )
            continue
        name = _riven_weapon_name(c, zhmap)
        lines.append(_riven_row(name, d, now=(now or {}).get((c or "").lower()), with_now=with_now))
    if semantic:
        values = 3 if cat == "未开" else 7 if with_now else 5
        roles = ("name",) + ("value",) * values
        semantic.table_from_lines(lines, roles, 1, len(lines))
    if cat != "未开":
        lines.append(_riven_now_note(now_ts if with_now else ""))
    if semantic:
        semantic.page_line = len(lines)
    lines.append(_riven_page_note(cat, page, pages))
    return (cat_title, lines)


_DISP_DOTS = {5: "●●●●●", 4: "●●●●○", 3: "●●●○○", 2: "●●○○○", 1: "●○○○○"}


def _disp_dots(disposition: float) -> str:
    """倾向值 → 五档圆点（与 wiki「倾向」星级同口径）。"""
    stars = next(
        (v for lo, v in ((1.31, 5), (1.11, 4), (0.9, 3), (0.7, 2), (0.5, 1)) if disposition >= lo),
        1,
    )
    return _DISP_DOTS.get(stars, "?")


def _range_txt(RA, sid: str, lo: float, hi: float) -> str:
    """区间「96.2~117.6%」：单位只写一次（在上限后面）。"""
    a, b = RA.fmt_value(sid, lo), RA.fmt_value(sid, hi)
    unit = b[len(b.rstrip("%ms")) :]
    if unit and a.endswith(unit):
        a = a[: -len(unit)]
    return f"{a}~{b}"


def _riven_range_text(RA, sid: str, lo: float, hi: float, *, negative: bool) -> str:
    """一条词条的卡面区间文本（符号 + 单位只写一次）。

    · **派系伤害**（对 G/C/I/O/S/T）按**乘数**显示（基值 45% ⇒ ×1.45~1.56）；
    · 反转词条（后坐力，`RA.INVERTED_STATS`）的卡面符号与收益方向相反 ——
      负面表里写「+」（+95% 后坐力才是负面）；
    · 其余按 `_range_txt` 的既有写法（单位只写在上限后面）。
    """
    # 百分数保留一位小数，避免四列表格最宽的格子折行。派系乘数保留两位。
    if not sid.startswith("damage_vs_"):
        lo, hi = round(lo + 1e-9, 1), round(hi + 1e-9, 1)
    if sid.startswith("damage_vs_"):
        # 负面派系词条会降低伤害，乘数小于 1。
        if negative:
            return f"×{1 - hi / 100:.2f}~{1 - lo / 100:.2f}"
        return f"×{1 + lo / 100:.2f}~{1 + hi / 100:.2f}"
    # 卡面符号：正面「+」、负面「−」；反转词条（后坐力）反过来 —— 正面是「−后坐力」、负面是「+后坐力」
    plus = (not negative) != bool(RA.is_inverted(sid))
    if plus:
        return "+" + _range_txt(RA, sid, lo, hi)
    # 负号区间两头都带符号、绝对值大的在前（「−89.1~−72.9%」），避免读成「−89.1 到 +72.9」
    a, b = _range_txt(RA, sid, hi, lo).split("~", 1)
    return f"−{a}~−{b}"


def _combo_label(c: tuple[int, int], locale=None) -> str:
    """组合标签：中文「3正1负」/ 英文「3 Pos 1 Neg」。"""
    if c == (2, 0):
        return ui("riven.ranges.combo_two_positive", locale)
    if c == (2, 1):
        return ui("riven.ranges.combo_two_positive_negative", locale)
    if c == (3, 0):
        return ui("riven.ranges.combo_three_positive", locale)
    if c == (3, 1):
        return ui("riven.ranges.combo_three_positive_negative", locale)
    return ""


_RIVEN_COMBO_ZH = {combo: _combo_label(combo, "zh") for combo in ((2, 0), (2, 1), (3, 0), (3, 1))}


def _stat_name(sid: str, cls: str = "") -> str:
    """标准词条 id → 展示名（中文取 RIVEN_STAT_ZH，英文取游戏内英文名）。

    cls 为基值列名（rifle / melee …）：英文卡面上基伤枪械写 Damage、近战写 Melee Damage。
    """
    from .parser import RIVEN_STAT_ZH

    sid = riven_analysis.stat_id_for_class(sid, cls)
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(sid, cls)
    if sid == "melee_damage" and cls:
        if i18n.is_en():
            return "Melee Damage" if cls == "melee" else "Damage"
        return "近战伤害" if cls == "melee" else "基伤"
    if i18n.is_en():
        if sid in {"fire_rate", "attack_speed"}:
            return _RIVEN_STAT_EN[sid]
        return _riven_stat_en(sid, sid)
    return RIVEN_STAT_ZH.get(sid, sid)


_RIVEN_COMBO_HINT = {(2, 0): "2+", (2, 1): "2+1-", (3, 0): "3+", (3, 1): "3+1-"}


# 「词条范围」的四种组合（**列顺序 = 卡面默认顺序**）；用户指定哪个就提到首列并高亮
_RIVEN_COMBO_COLS = ((3, 1), (3, 0), (2, 1), (2, 0))

# 组合 → 染段字母（见 core/render.py 的 _SPAN_COLORS / _SPAN_DIM）。
# ★ 颜色跟**组合**走、不跟列位置走：指定组合提到首列后颜色不变；渲染层再按
#   「是否指定列」选全饱和（a/m/y/t）或与 INK_DIM 各半的次列变体（d/e/f/h）。
#   暖冷分组 = 有没有负词条槽：带负用暖色（AMBER / MAGENTA）、无负用冷色（CYAN / STEEL）。
_RIVEN_COMBO_SPAN = {(3, 1): "a", (2, 1): "m", (3, 0): "y", (2, 0): "t"}


def fmt_riven_ranges(
    weapon: str,
    cls: str,
    combo: tuple[int, int],
    pos: list[str],
    spliced: list[str],
    neg: list[str],
    unconfirmed: set,
    *,
    only: Optional[list[str]] = None,
    dropped: Optional[list[str]] = None,
    survey: Optional[dict] = None,
    negative_unconfirmed: Optional[set[str]] = None,
    stat_multipliers: Optional[dict] = None,
) -> tuple[str, list[str]]:
    """「词条范围」卡：按武器列出紫卡每条词条在**四种组合**下的卡面取值区间。

    只显示当前统一倾向（`RA.UNIFIED_DISPOSITION` = 1.2，2026-10 起 DE 取消旧倾向）。

    版面：三段（正面 / 融合词条·正面 / 负面），每段一张**五列表**——
    ``词条 | 3正1负 | 3正 | 2正1负 | 2正``。用户指定了组合就把那一列提到首列并**高亮**
    （渲染层用金色染段标记；纯文字模式取不到颜色，改成只出那一列 + 一行提示）。
    负面段只有 ``3正1负`` / ``2正1负`` 两列有值（``3+`` / ``2+`` 没有负词条槽）⇒ 只出这两列。

    数据经 `§RANGES{json}` 机器行交给渲染层（见 core/render.py 的「词条范围」一节）——
    与 `§CHART` / `⟦tents⟧` 同一套做法：格式层只产出机器行，文本模式展开回单列。

    Args:
        weapon: 展示用武器名。
        cls: 基值列名（rifle / shotgun / pistol / archgun / melee）。
        combo: 用户指定（或默认）的 ``(正词条数, 负词条数)``。
        pos / spliced / neg: 三段各自的词条 id（已按武器过滤）。
        unconfirmed: 物理「未确认」词条 id（卡上标「?」）。
        negative_unconfirmed: 负面单独的未确认集合，省略时沿用 unconfirmed。
        only: 用户显式点名的词条（非空时卡上注明已过滤）。
        dropped: 用户点名了、但该武器刷不出（或被过滤掉）的词条展示名。
    """
    from . import riven_analysis as RA

    disp = RA.UNIFIED_DISPOSITION
    # 列顺序：指定组合提到首列（仍出全部四列）
    cols = list(_RIVEN_COMBO_COLS)
    if combo in cols:
        cols.remove(combo)
        cols.insert(0, combo)

    def _cell(sid: str, c: tuple[int, int], *, negative: bool) -> str:
        lo, hi = RA.stat_range(
            sid, cls, disp, c[0], c[1], negative=negative, stat_multipliers=stat_multipliers
        )
        if lo is None:
            return "—"
        return _riven_range_text(RA, sid, lo, hi, negative=negative)

    neg_unc = unconfirmed if negative_unconfirmed is None else negative_unconfirmed
    lines: list[str] = []
    for label, sids, is_neg in (
        (ui("riven.ranges.positive"), pos, False),
        (ui("riven.ranges.spliced_stats_positive"), spliced, False),
        (ui("riven.ranges.negative"), neg, True),
    ):
        # 负面段只出「带负词条槽」的组合（3+ / 2+ 整列都会是「—」，留着只是噪声）
        sec = [c for c in cols if c[1] > 0] if is_neg else list(cols)
        if not sec or not sids:
            continue
        rows = []
        for sid in sids:
            lo, _hi = RA.stat_range(
                sid,
                cls,
                disp,
                sec[0][0],
                sec[0][1],
                negative=is_neg,
                stat_multipliers=stat_multipliers,
            )
            if lo is None:
                continue
            # 未确认的物理词条：名字照普通色，只把「?」压暗（⟦n⟧ = INK_DIM）
            zh = _stat_name(sid, cls) + (
                "⟦n⟧?⟦/n⟧" if sid in (neg_unc if is_neg else unconfirmed) else ""
            )
            rows.append([zh] + [_cell(sid, c, negative=is_neg) for c in sec])
        if not rows:
            continue
        # 名字列配色：普通词条 INK（w）、融合词条 VIOLET（v）—— 渲染层据此包显式染段
        _name_span = "v" if sids is spliced else "w"
        payload = {
            "cols": [_combo_label(c) for c in sec],
            "spans": [_RIVEN_COMBO_SPAN.get(c, "") for c in sec],
            "name_span": _name_span,
            "primary": sec.index(combo) if combo in sec else 0,
            "rows": rows,
            "text_hint": (
                ui("riven.ranges.other_combos_rivenranges", weapon=weapon)
                + " / ".join(v for k, v in _RIVEN_COMBO_HINT.items() if k != combo)
            ),
        }
        _title_txt = f"⟦v⟧{label}⟦/v⟧" if _name_span == "v" else label
        lines.append(
            (
                ui("riven.ranges.group_single", label=_title_txt, count=len(rows))
                if len(rows) == 1
                else ui("riven.ranges.group_multiple", label=_title_txt, count=len(rows))
            )
        )
        lines.append("§RANGES" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    if not lines:
        lines.append(ui("riven.ranges.reason_no_stats_can_be_listed_for"))

    if only:
        lines.append(ui("riven.ranges.filtered_to_the_stat_s_you_named", count=len(only)))
    if dropped:
        lines.append(
            ui(
                "riven.ranges.this_weapon_cannot_roll_these_stats_omitted",
                stats=ui("common.list_separator").join(dropped),
            )
        )
    if spliced:
        lines.append(ui("riven.ranges.a_riven_can_have_at_most_1", splicer=riven_splicer_name()))
    shown_unc = (unconfirmed & (set(pos) | set(spliced))) | (neg_unc & set(neg))
    _unseen = set((survey or {}).get("unseen") or ()) & shown_unc
    if shown_unc - _unseen:
        lines.append(ui("riven.ranges.physical_damage_stats_marked_have_limited_evidence"))
    if _unseen:
        # 缺少挂单样本的词条仍列出，以问号和样本时间标示。
        _names = " / ".join(_stat_name(x, cls) for x in sorted(_unseen))
        lines.append(
            ui(
                "riven.ranges.stats_marked_not_seen_in_the_warframe",
                stats=_names,
                sample_count=survey.get("n") or "?",
                survey_time=(survey.get("surveyed") or ui("riven.ranges.unknown_survey_time")),
            )
        )
    # 图例（一行，替代原来的「切换组合」长句）：四种组合都在表里，不必再点名；
    # 每个组合名染各自组合色（与表头/数据格同一套字母）。
    lines.append(
        ui("riven.ranges.columns")
        + " / ".join(
            f"⟦{_RIVEN_COMBO_SPAN[c]}⟧{_combo_label(c)}⟦/{_RIVEN_COMBO_SPAN[c]}⟧" for c in cols
        )
        + ui("riven.ranges.max_rank_card_unified_disposition_random_factor", disp=disp)
    )
    return (
        ui("riven.ranges.riven_stat_ranges_detail", weapon=weapon, combo=_combo_label(combo)),
        lines,
    )


def fmt_riven_analysis(
    name: str,
    disposition: float,
    cls: str,
    stats_pos: list,
    stats_neg: list,
    *,
    verdict: str = "",
    warns: Optional[list] = None,
    infos: Optional[list] = None,
    counts: Optional[tuple] = None,
    hidden: int = 0,
    splice: Optional[dict] = None,
    price: Optional[dict] = None,
    splice_limit: Optional[int] = None,
    stat_multipliers: Optional[dict] = None,
) -> tuple[str, list[str]]:
    """紫卡分析：逐词条给出 DE 机制下的取值区间与卷度。

    区间 = wiki「Riven Mods」页公式：基值 × 倾向 × 词条数系数 × 随机 ±10%。
    距中 = (数值-区间中值)/中值，正为高卷、负为低卷；负词条按幅度比较
    （幅度越接近上限=负得越多=对武器越友好）。

    排版（2026-10-11 卡片改版）：卡首 KV「武器 / 判定」→ ⚠ 警示（需要用户行动的判定）→
    「词条｜区间｜距中｜区间位」表（▲ 正词条青绿 / ▼ 负词条红）→ 注脚 ≤3 行。
    ``verdict`` 是短结论（空 = 数值与本体倾向无冲突，不写「判定」行）；``warns`` 进 ⚠ 警示；
    ``infos`` 合并成一条注脚。
    ``counts`` = (正, 负) 词条数（决定系数；None = 按 stats 条数）；``hidden`` = 融合未选定的
    「？？？」词条数（2026-10-24）：只计入词条数、单列一行不给区间。
    ``splice`` = 后端 ``Reply.riven_splice``（融合建议，前端只排版不重算）；``price`` = 同词条
    一口价参考（``None`` = 未查询，整段不出）。两段都排在词条表之后、注脚之前。
    ``splice_limit`` = 融合建议本页最多列几条（``None`` = 全列）；超出部分由
    ``fmt_riven_splice_more`` 出续页，本页注脚写明「其余 N 条见续页」。
    """
    from . import riven_analysis as RA

    def stat_name(sid):
        return _stat_name(sid, cls)

    if stat_multipliers:
        infos = list(infos or []) + [
            ui("riven.analysis.weapon_mechanics")
            + ui("common.list_separator").join(
                f"{stat_name(sid)} ×{factor:g}" for sid, factor in stat_multipliers.items()
            )
            + ui("riven.analysis.ranges_use_the_card_multipliers_raw_readings")
        ]
    lines = [
        ui(
            "riven.analysis.weapon_disposition",
            name=name,
            disposition=f"{disposition:g}",
            dots=_disp_dots(disposition),
        )
    ]
    if verdict:
        lines.append(ui("riven.analysis.verdict", verdict=verdict))
    for w in warns or []:
        lines.append("※ ⚠ " + str(w).lstrip("⚠\ufe0f "))
    n_pos, n_neg = counts or (len(stats_pos), len(stats_neg))
    counts_label = ui("riven.analysis.stats_positive", positive=n_pos)
    if n_neg:
        counts_label += ui("riven.analysis.stats_negative", negative=n_neg)
    counts_label += (
        ui("riven.analysis.stats_hidden", hidden=hidden)
        if hidden
        else ")"
        if i18n.locale_spec().id == "en"
        else "）"
    )
    lines.append(counts_label)
    lines.append(ui("riven.analysis.stat_range_vs_mid_position"))
    for sid0, v in stats_pos:
        sid = RA.stat_id_for_class(sid0, cls)
        lo, hi = RA.stat_range(
            sid, cls, disposition, n_pos, n_neg, stat_multipliers=stat_multipliers
        )
        # ★ 2026-10-02：反转词条（后坐力）**保留卡面符号**显示 —— 卡面
        #   「-20% 后坐力」是正面效果，就写「-20% 后坐（卡面-号·正面）」；
        #   其余正词条照旧 +（显示符号必须与卡面一致，极性用标注传达）。
        _inv = RA.is_inverted(sid)
        _head = (
            f"▲{stat_name(sid)} -{RA.fmt_value(sid, v)}" + ui("riven.analysis.card_shows_positive")
            if _inv
            else f"▲{stat_name(sid)} +{RA.fmt_value(sid, v)}"
        )
        if lo is None:
            lines.append(ui("riven.analysis.no_official_base_value_not_on_the", stat_value=_head))
            continue
        dev = RA.deviation_pct(v, lo, hi)
        pos_pct = RA.range_position(v, lo, hi)
        lines.append(
            "· " + "　".join([_head, _range_txt(RA, sid, lo, hi), f"{dev:+.1f}%", f"{pos_pct}%"])
        )
    for sid0, v in stats_neg:
        sid = RA.stat_id_for_class(sid0, cls)
        lo, hi = RA.stat_range(
            sid, cls, disposition, n_pos, n_neg, negative=True, stat_multipliers=stat_multipliers
        )
        # ★ 2026-10-02：反转词条在负词组里同样**保留卡面符号** —— 卡面
        #   「+95.4% 武器后坐力」是负面（增加后坐力），写「+95.4% 后坐
        #   （卡面+号·负面）」；区间仍按**负面档**系数计算（分组不变）。
        _inv = RA.is_inverted(sid)
        _head = (
            f"▼{stat_name(sid)} +{RA.fmt_value(sid, v)}" + ui("riven.analysis.card_shows_negative")
            if _inv
            else f"▼{stat_name(sid)} -{RA.fmt_value(sid, v)}"
        )
        if lo is None:
            lines.append(ui("riven.analysis.no_official_base_value_not_on_the", stat_value=_head))
            continue
        dev = RA.deviation_pct(v, lo, hi)
        position = f"{RA.range_position(v, lo, hi)}%"
        # 负词条的区间和数值在这里均为幅度。距中、区间位沿用同一方向。
        deviation = f"{dev:+.1f}%" if dev else "0.0%"
        lines.append("· " + "　".join([_head, _range_txt(RA, sid, lo, hi), deviation, position]))
    for _ in range(hidden):
        lines.append(ui("riven.analysis.unrevealed_analyzed_after_splicing"))
    notes = []
    if splice:
        lines += _riven_splice_lines(RA, splice, cls, notes, limit=splice_limit)
    if price is not None:
        lines += _riven_price_lines(price, cls, notes)
    if infos:
        lines.append(
            "※ "
            + ui("common.detail_separator").join(
                str(x)[1:-1] if str(x).startswith("（") and str(x).endswith("）") else str(x)
                for x in infos
            )
        )
    if hidden:
        lines.append(ui("riven.analysis.stats_have_unknown_polarity_and_only_count"))
    # 注脚压到每类一行（手机上整段注释曾占 5–6 行）；详细机制在「紫卡融合」卡与帮助里
    lines.append(ui("riven.analysis.positive_vs_mid_high_roll_for_negative"))
    lines += notes
    return ui("riven.analysis.riven_analysis"), lines


# 融合建议阻断原因 → 卡面短句（键与 RA.splice_preview 的 reasons 一致）
_SPLICE_REASONS = frozenset(
    {
        "hidden_stats",
        "incomplete_stats",
        "legacy_values",
        "non_current_disposition",
        "unknown_weapon_class",
        "unverified_values",
        "unverified_weapon_traits",
        "duplicate_stat",
        "unknown_stat",
        "out_of_range",
        "invalid_value",
        "stat_not_allowed",
        "counts_mismatch",
        "invalid_counts",
        "pool_unavailable",
        "missing_base",
        "unsupported_class",
        "no_matching_recipe",
        "invalid_stats",
        "invalid_disposition",
    }
)
# 融合建议首屏最多列几条（直接可融合在前）；其余进续页，不用通用配方表代替当前卡的预测
SPLICE_FIRST_ROWS = 6


def _game_stat_text(zh, en, sid):
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(sid)
    return en if i18n.is_en() else zh


def _splice_value(RA, sid: str, v: float) -> str:
    """融合结果数值：派系是增伤百分数，按净倍率显示（与词条区间同一口径）。"""
    if sid.startswith("damage_vs_"):
        return f"×{1 + v / 100:.2f}"
    return "+" + RA.fmt_value(sid, round(v + 1e-9, 1))  # 单位 / 数字与语言无关


def _splice_num(v: float) -> str:
    """距中数字：1 位小数，整数不写「.0」（后端 5 ⇒「+5%」），−0 归 0。"""
    v = round(v, 1) + 0.0
    return f"{v:.1f}".rstrip("0").rstrip(".") if v % 1 else f"{v:.0f}"


def _splice_dev(v: float) -> str:
    return ("+" if round(v, 1) >= 0 else "") + _splice_num(v)


def _splice_rows(RA, splice: dict, cls: str) -> list[tuple[str, str]]:
    """当前卡融合预测 → [(表格行, 消耗续行)]；**每种融合结果只留数值最高的方案**。

    四列与上方词条表同构：融合词条 + 数值｜理论区间｜距中｜区间位。
    · 直接融合：「约 +101.2%」，距中 / 区间位读后端点估计 ``deviation_pct`` / ``position_pct``；
    · 差一条：「+253.1%起」，距中 / 区间位写后端给的条件上下界（点估计是 null，不当 0）；
    · 续行「消耗 ▲基伤、缺多重（正负皆可）」——单独一行，手机上不挤成第五列。
    距中 +5% 与区间位 75% 是两个量（同上方词条表），都只读后端字段，前端不重算。

    去重（同一 ``output``）：比后端原始数值——直接融合用 ``value``，差一条用「起」对应的
    ``value_min``（不用理论上限 ``value_max``）。最高值并列时优先直接融合；同类并列且四列显示
    完全相同则把消耗用「或」合并，否则只留第一条。所选行的数值 / 距中 / 区间位 / 缺项都取自
    同一个方案。顺序：直接融合在前，再按「起」值降序。
    """
    cands = []
    for i, r in enumerate(list(splice.get("direct") or []) + list(splice.get("missing_one") or [])):
        pred = r.get("prediction") or {}
        out = r.get("output", "")
        conditional = bool(r.get("missing")) or pred.get("value") is None
        score = pred.get("value_min") if conditional else pred.get("value")
        cands.append(
            dict(
                out=out,
                conditional=conditional,
                score=float("-inf") if score is None else score,
                cells=_splice_cells(RA, r, pred, out, cls, conditional),
                present=ui("common.list_separator").join(
                    ("▼" if p.get("negative") else "▲") + _stat_name(p.get("stat_id", ""), cls)
                    for p in r.get("present") or []
                ),
                lack=ui("common.list_separator").join(
                    _stat_name(x, cls) for x in r.get("missing") or []
                ),
                pol=_splice_pol(r.get("missing_polarities")) if r.get("missing") else "",
                order=i,
            )
        )
    best: dict[str, list[dict]] = {}
    for c in cands:
        group = best.setdefault(c["out"], [])
        if not group:
            group.append(c)
            continue
        top = group[0]
        rank = (c["score"], not c["conditional"])
        top_rank = (top["score"], not top["conditional"])
        if abs(c["score"] - top["score"]) < 1e-9:
            rank, top_rank = (0, rank[1]), (0, top_rank[1])
        if rank > top_rank:
            best[c["out"]] = [c]
        elif rank == top_rank and c["cells"] == top["cells"]:
            group.append(c)  # 同值同显示：消耗合并成「或」
    picked = sorted(
        best.values(), key=lambda g: (g[0]["conditional"], -g[0]["score"], g[0]["order"])
    )
    rows = []
    for group in picked:
        rows.append(
            ("· " + "　".join(group[0]["cells"]), ui("riven.splice.uses") + _splice_used(group))
        )
    return rows


def _splice_pol(pols) -> str:
    pols = set(pols or [])
    if pols >= {"positive", "negative"}:
        return ui("riven.splice.either_polarity")
    return (
        ui("riven.splice.needs_negative")
        if "negative" in pols
        else ui("riven.splice.needs_positive")
    )


def _splice_used(group: list[dict]) -> str:
    """消耗续行；并列方案用「或」：保留同一条、缺项正负说明相同时只合并缺项（缺变焦或多重）。"""

    def one(c: dict, lack: str) -> str:
        if not lack:
            return c["present"]
        return (c["present"] + ui("common.list_separator") if c["present"] else "") + ui(
            "riven.splice.missing", lack=lack, direction=c["pol"]
        )

    head = group[0]
    if len(group) > 1 and all(
        c["lack"] and c["present"] == head["present"] and c["pol"] == head["pol"] for c in group
    ):
        return one(head, ui("riven.splice.or").join(dict.fromkeys(c["lack"] for c in group)))
    return ui("subscription.rule.or").join(dict.fromkeys(one(c, c["lack"]) for c in group))


def _splice_cells(RA, r: dict, pred: dict, out: str, cls: str, conditional: bool) -> list[str]:
    """一条方案的四列显示（融合词条 + 数值｜理论区间｜距中｜区间位）。"""
    rng = _riven_range_text(
        RA, out, pred.get("range_min", 0), pred.get("range_max", 0), negative=False
    )
    # 融合词条用卡面全称（短名「异常伤」「弱点暴」不好认；消耗沿用上方词条表的短名）
    out_zh = (
        _splice_damage_name("melee" if cls == "melee" else "gun")
        if out == "melee_damage"
        else _splice_full(out, cls) or _stat_name(out, cls)
    )
    head = f"⟦v⟧{out_zh}⟦/v⟧ "
    # 点估计（value / deviation_pct / position_pct）只有直接融合才有；缺字段写「—」，不当 0
    if conditional:
        v_lo = pred.get("value_min")
        head += (
            "—"
            if v_lo is None
            else ui("riven.splice.from_amount", amount=_splice_value(RA, out, v_lo))
        )
        d_lo, d_hi = pred.get("deviation_min_pct"), pred.get("deviation_max_pct")
        p_lo, p_hi = pred.get("position_min_pct"), pred.get("position_max_pct")
        if d_lo is None or d_hi is None:
            dev = "—"
        elif round(d_lo, 1) >= 0:
            # 同号只在前面写一次（同理论区间「+91.1~111.4%」）；下界为负时两头都带号
            dev = f"+{_splice_num(d_lo)}~{_splice_num(d_hi)}%"
        else:
            dev = f"{_splice_dev(d_lo)}~{_splice_dev(d_hi)}%"
        pos = "—" if p_lo is None or p_hi is None else f"{round(p_lo)}~{round(p_hi)}%"
    else:
        head += ui("riven.splice.approximate_prefix") + _splice_value(RA, out, pred["value"])
        d, pp = pred.get("deviation_pct"), pred.get("position_pct")
        dev = "—" if d is None else _splice_dev(d) + "%"
        pos = "—" if pp is None else f"{round(pp)}%"  # 与上方词条表同为整数
    return [head, rng, dev, pos]


def _riven_splice_lines(
    RA, splice: dict, cls: str, notes: list, *, limit: Optional[int] = None
) -> list[str]:
    """「◆ 融合建议」段：消费 ``RA.splice_preview`` 的结果，不重算任何数值。

    ``limit`` = 本页最多列几条，其余由 ``fmt_riven_splice_more`` 出续页。
    阻断状态只给一句原因，不列配方。
    """
    status = splice.get("status")
    if status == "already_spliced":
        names = ui("common.list_separator").join(
            _stat_name(s, cls) for s in splice.get("existing_spliced") or []
        )
        return [
            (
                ui("riven.splice.already_spliced_named", names=names)
                if names
                else ui("riven.splice.already_spliced")
            )
        ]
    if status != "ready":
        why = [
            ui(f"riven.splice.reason_{reason}")
            for reason in splice.get("reasons") or []
            if reason in _SPLICE_REASONS
        ]
        why = ui("common.list_separator").join(w for w in why if w) or ui(
            "riven.splice.insufficient_conditions"
        )
        return [ui("riven.splice.splice_suggestions_not_assessed", why=why)]
    rows = _splice_rows(RA, splice, cls)
    if not rows:
        return [ui("riven.splice.splice_suggestions_current_stats_form_no_recipe")]
    shown = rows if limit is None else rows[:limit]
    title = (
        ui("riven.splice.splice_suggestions_projected")
        if len(shown) == len(rows)
        else ui("riven.splice.splice_suggestions_projected_total", count=len(rows))
    )
    out_lines = [title, ui("riven.splice.header")]
    for row, used in shown:
        out_lines += [row, used]
    if len(shown) < len(rows):
        notes.append(
            ui(
                "riven.splice.more_splice_suggestions_on_the_next_page",
                remaining=len(rows) - len(shown),
            )
        )
    notes.append(ui("riven.splice.note"))
    return out_lines


def fmt_riven_splice_more(
    name: str, cls: str, splice: Optional[dict], *, skip: int = SPLICE_FIRST_ROWS
) -> Optional[tuple[str, list[str]]]:
    """融合建议续页：首屏之后的**当前卡**剩余预测（同一组数值、缺项与条件上下界）。

    没有剩余（或不是 ready）时返回 ``None``。续页单独带武器行，转发 / 单看时也知道是哪张卡。
    """
    from . import riven_analysis as RA

    if not splice or splice.get("status") != "ready":
        return None
    rows = _splice_rows(RA, splice, cls)
    if len(rows) <= skip:
        return None
    lines = [
        ui("riven.splice.weapon", name=name),
        ui("riven.splice.splice_suggestions_projected_of", start=skip + 1, total=len(rows)),
        ui("riven.splice.header"),
    ]
    for row, used in rows[skip:]:
        lines += [row, used]
    lines.append(ui("riven.splice.note"))
    return (ui("riven.splice.riven_analysis_splice_suggestions_cont"), lines)


def _riven_price_lines(price: dict, cls: str, notes: list) -> list[str]:
    """「◆ 同词条挂单」段：warframe.market 当前一口价（非成交价）。

    ``price`` 键：low / online_low / median / sample_count（同 ``riven_buyout_summary``）、
    pos / neg（完整匹配词条 id）、match_mode（正负名称与条数全同）、error（查询失败）。
    """
    cond = " ".join(
        [f"▲{_stat_name(s, cls)}" for s in price.get("pos") or []]
        + [f"▼{_stat_name(s, cls)}" for s in price.get("neg") or []]
    )

    if price.get("error"):
        return [
            ui("riven.analysis.same_stat_listings_warframe_market_is_unreachable"),
            ui("riven.analysis.matched_stats", cond=cond),
        ]

    def _p(v):
        return f"{v:g}p" if v is not None else "—"

    out = [
        ui("riven.analysis.same_stat_listings_buyout"),
        ui("riven.analysis.matched_stats_lowest_lowest_online_median"),
    ]
    n = price.get("sample_count") or 0
    if n:
        out.append(
            f"· {cond}　{_p(price.get('low'))}　{_p(price.get('online_low'))}"
            f"　{_p(price.get('median'))}" + ui("riven.analysis.listings", n=n)
        )
    else:
        out.append(ui("riven.analysis.no_exact_same_stat_samples_found_this", cond=cond))
    notes.append(ui("riven.analysis.same_stat_listings_positive_negative_stat_names"))
    return out


_SPLICE_CLASS_ZH = {
    "rifle": "步枪",
    "shotgun": "霰弹枪",
    "pistol": "手枪",
    "archgun": "空战",
    "melee": "近战",
}


# 「紫卡融合」卡用**卡面全称**（官方国际服简中模板，取自游戏数据包 Upgrade 模板；2026-10-25
# 用户：短名「基伤」把枪的「伤害」与近战的「近战伤害」混成一个，看着像漏了「近战伤害」）。
_SPLICE_FULL_ZH = {
    "status_chance": "触发几率",
    "crit_chance": "暴击几率",
    "zoom": "变焦",
    "multishot": "多重射击",
    "magazine_capacity": "弹匣容量",
    "reload_speed": "装填速度",
    "recoil": "武器后坐力",
    "ammo_max": "弹药最大值",
    "toxin_damage": "毒素伤害",
    "heat_damage": "火焰伤害",
    "cold_damage": "冰冻伤害",
    "electric_damage": "电击伤害",
    "damage_vs_grineer": "对 Grineer 的伤害",
    "damage_vs_corpus": "对 Corpus 的伤害",
    "damage_vs_infested": "对 Infested 的伤害",
    "heavy_attack_efficiency": "重击效率",
    "extra_combo_count": "额外连击数几率",
    "combo_duration": "连击持续时间",
    "attack_speed": "攻击速度",
    "range": "攻击范围",
    "gas_damage": "毒气伤害",
    "corrosive_damage": "腐蚀伤害",
    "viral_damage": "病毒伤害",
    "radiation_damage": "辐射伤害",
    "blast_damage": "爆炸伤害",
    "magnetic_damage": "磁力伤害",
    "damage_vs_orokin": "对奥罗金的伤害",
    "damage_vs_scaldra": "对炽蛇军的伤害",
    "damage_vs_techrot": "对科腐者的伤害",
    "status_damage": "异常状态伤害",
    "ammo_efficiency": "弹药效率",
    "reload_holstered": "收起武器时弹匣每秒自动装填",
    "weakpoint_crit_chance": "弱点暴击几率",
    "weakpoint_damage": "弱点伤害",
    "melee_heavy_attack_damage": "在重击时的近战伤害",
    "melee_heavy_attack_charge": "重击准备速度",
    "melee_parry_angle": "招架角度",
    "melee_slam_damage": "震地攻击伤害",
}
# 「伤害」是同一个词条 id：枪械卡面写「伤害」、近战写「近战伤害」
_SPLICE_DAMAGE_ZH = {"gun": "伤害", "melee": "近战伤害", "any": "伤害 / 近战伤害"}
_SPLICE_DAMAGE_EN = {"gun": "Damage", "melee": "Melee Damage", "any": "Damage / Melee Damage"}


def _splice_damage_name(kind: str) -> str:
    if i18n.uses_tc_pack():
        if kind == "any":
            return " / ".join(_splice_damage_name(k) for k in ("gun", "melee"))
        return _tc_riven_stat_name("melee_damage", "melee" if kind == "melee" else "")
    return (_SPLICE_DAMAGE_EN if i18n.is_en() else _SPLICE_DAMAGE_ZH)[kind]


def tc_riven_stat_aliases() -> dict[str, str]:
    """反查固定词源，歧义词只在原有规范中解析。"""
    from .parser import RIVEN_STAT_ZH

    matches = {}
    for sid in RIVEN_STAT_ZH:
        for category in ("", "melee") if sid == "melee_damage" else ("",):
            name = _tc_riven_stat_name(sid, category, locale="tc", missing="")
            if name:
                matches.setdefault(name, set()).add(sid)
    return {name: next(iter(ids)) for name, ids in matches.items() if len(ids) == 1}


_SPLICE_CLASS_KEYS = {
    "rifle": "RifleCategoryName",
    "shotgun": "ShotgunCategoryName",
    "pistol": "PistolCategoryName",
    "archgun": "ArchwingGun",
    "melee": "MeleeCategoryName",
}


def splice_class_name(cls, *, locale=None):
    key = _SPLICE_CLASS_KEYS.get(cls)
    if locale == "tc" or i18n.uses_tc_pack():
        if key:
            return language_term(f"/Lotus/Language/Items/{key}", locale).text
        return ui("term.missing", locale)
    return cls.capitalize() if i18n.is_en() else _SPLICE_CLASS_ZH.get(cls, cls)


def tc_splice_class(token):
    for cls, key in _SPLICE_CLASS_KEYS.items():
        result = language_term(f"/Lotus/Language/Items/{key}", "tc")
        if result.resolved_locale == "tc" and token.casefold() == result.text.casefold():
            return cls
    return None


def riven_splicer_name(zh="Riven Splicer"):
    return game_label("/Lotus/Language/Iceblade/RivenSplicer", zh, "Riven Splicer")


def _splice_full(sid: str, cls: str = "") -> str:
    """融合词条的卡面全称：中文取 _SPLICE_FULL_ZH（没有返回空串），英文取游戏内英文名。"""
    if cls and sid in {"fire_rate", "attack_speed"}:
        return _stat_name(sid, cls)
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(sid, cls)
    if i18n.is_en():
        return _riven_stat_en(sid, sid)
    return _SPLICE_FULL_ZH.get(sid, "")


def fmt_riven_splice(
    recipes: list, *, scope: str = "", stat_zh: str = "", cls: Optional[str] = None
) -> tuple[str, list[str]]:
    """「紫卡融合 / 紫卡拼接」：Riven Splicer 每个融合词条由哪两条原词条拼成（2026-10-24）。

    三段：通用（所有武器）/ 枪械 / 近战；表三列「融合词条　原词条一　原词条二」。融合词条名
    染紫 ``⟦v⟧``（与「词条范围」融合段同色），原词条名包 ``⟦w⟧``（绕开元素语义词表单独染色）。
    ``scope`` = 已按武器 / 武器类过滤时的说明；``stat_zh`` = 已按词条过滤时的词条名；
    ``cls`` = 已按武器类过滤时的类别（决定通用段「伤害」写成「伤害」还是「近战伤害」）。
    """
    from .parser import RIVEN_STAT_ZH

    def zh(sid: str, kind: str) -> str:
        if sid == "melee_damage":
            if cls:
                kind = "melee" if cls == "melee" else "gun"
            return _splice_damage_name(kind)
        return _splice_full(sid, cls or "") or RIVEN_STAT_ZH.get(sid, sid)

    groups = (
        (
            ui("riven.splice.universal_all_weapons"),
            "any",
            lambda r: "melee" in r[3] and "rifle" in r[3],
        ),
        (
            ui(
                "riven.splice.guns",
                classes=" / ".join(
                    splice_class_name(cls) for cls in ("rifle", "shotgun", "pistol", "archgun")
                )
                if i18n.uses_tc_pack()
                else (
                    "Rifle / Shotgun / Pistol / Archgun"
                    if i18n.is_en()
                    else "步枪 / 霰弹枪 / 手枪 / 空战"
                ),
            ),
            "gun",
            lambda r: "melee" not in r[3],
        ),
        (splice_class_name("melee"), "melee", lambda r: r[3] == ("melee",)),
    )
    lines: list[str] = []
    if scope:
        lines.append(ui("riven.splice.applies_to", scope=scope))
    for label, kind, pick in groups:
        rows = [r for r in recipes if pick(r)]
        if not rows:
            continue
        lines.append(
            ui("riven.splice.recipe_group_count", label=label, count=len({r[2] for r in rows}))
        )
        lines.append(ui("riven.splice.spliced_stat_stat_1_stat_2"))
        for a, b, out, _cls in rows:
            lines.append(f"· ⟦v⟧{zh(out, kind)}⟦/v⟧　⟦w⟧{zh(a, kind)}⟦/w⟧　⟦w⟧{zh(b, kind)}⟦/w⟧")
    if not lines or (scope and len(lines) == 1):
        lines.append(
            (
                ui("riven.splice.no_recipe_stat", stat=stat_zh)
                if stat_zh
                else ui("riven.splice.no_recipe")
            )
        )
    if any(r[2] == "reload_holstered" for r in recipes):
        lines.append(
            ui(
                "riven.splice.weapons_cannot_splice_it",
                stat=_game_stat_text(
                    "收起武器时弹匣每秒自动装填",
                    "Magazine Reloaded/s when Holstered",
                    "reload_holstered",
                ),
                archgun=splice_class_name("archgun"),
            )
        )
    lines.append(ui("riven.splice.both_source_stats_are_consumed_the_spliced"))
    lines.append(ui("riven.splice.the_spliced_stat_inherits_the_higher_random"))
    lines.append(
        ui(
            "riven.splice.source_english_wiki_riven_mods_splicing",
            splicer=riven_splicer_name("融合器 Riven Splicer"),
        )
    )
    title = (
        ui("riven.splice.recipe_title_stat", stat=stat_zh)
        if stat_zh
        else ui("riven.splice.recipe_title")
    )
    return (title, lines)


def normalize_trend_stats(stats: dict) -> dict:
    """同一组成交样本供摘要和折线使用。失效价格按既有协议记为缺点。"""

    def price(value):
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                return 0
        return value if type(value) in (int, float) and 0 < value <= sys.float_info.max else 0

    return {
        period: [
            {
                **row,
                "volume": chart_volume(row.get("volume")),
                **{field: price(row.get(field)) for field in ("median", "avg", "min", "max")},
            }
            for row in stats.get(period) or ()
            if isinstance(row, dict)
        ]
        for period in ("h48", "d90")
    }


def fmt_trend(name: str, stats: dict, summary: dict) -> tuple[str, list[str]]:
    """单个物品的价格趋势（v1 统计 48h + 90d）。"""
    h48 = stats.get("h48") or []
    d90 = stats.get("d90") or []
    title = ui("trend.title", name=f"{name}")
    if not h48 and not d90:
        return (
            title,
            [
                ui("trend.empty"),
                ui("trend.retry"),
            ],
        )
    lines = []
    s = summary
    count = s["vol48"] if not h48 or any(r.get("volume") is not None for r in h48) else "—"
    if s["median48"]:
        headline = ui("trend.trades_48h", value_1=f"{count}", value_2=f"{s['median48']}")
    elif i18n.uses_tc_pack():
        headline = f"◆ 近 48 小時：{count} 筆成交｜暫無有效中位價"
    elif i18n.is_en():
        headline = f"◆ Last 48h: {count} trades｜No valid median"
    else:
        headline = f"◆ 近 48 小时：{count} 笔成交｜暂无有效中位价"
    lines.append(
        headline + (ui("trend.average_90d", value_1=f"{s['avg90']}") if s.get("avg90") else "")
    )
    if s.get("change"):
        arrow = "▲" if s["change"] > 0 else "▼"
        span = s.get("base_span") or ui("trend.range")
        span_id = {"90 天": "trend.period_days", "48 小时": "trend.period_hours"}.get(span)
        if span_id:
            span = ui(span_id)
        values = {"arrow": arrow, "change": abs(s["change"]), "latest": s["last"]}
        if s.get("base"):
            lines.append(ui("trend.change_base", **values, period=span, base=s["base"]))
        else:
            lines.append(ui("trend.change_first", **values, base=s["first"]))
    charts = []
    if sum(1 for r in h48 if r["median"]) >= 2:
        charts.append(_chart_line(ui("trend.chart_48h"), h48, hourly=True))
    if sum(1 for r in d90 if r["median"]) >= 2:
        charts.append(_chart_line(ui("trend.chart_90d"), d90, hourly=False))
    if charts:
        lines.append(ui("trend.chart"))
        lines += charts
    rows = []
    best = [r for r in (d90 or h48) if r["volume"]]
    if best:
        peak = max(best, key=lambda r: r["volume"])
        rows.append(
            ui(
                "trend.peak",
                value_1=f"{_short_t(peak['t'], not d90)}",
                value_2=f"{peak['volume']}",
                value_3=f"{peak['median']}" if peak["median"] else "—",
            )
        )
    lo = min((r for r in h48 if r["min"]), key=lambda r: r["min"], default=None)
    if lo:
        rows.append(
            ui("trend.minimum", value_1=f"{lo['min']}", value_2=f"{_short_t(lo['t'], True)}")
        )
    if rows:
        lines.append(ui("trend.highlights"))
        lines += rows
    if not (s.get("median48") or s.get("avg90")):
        lines.append(ui("trend.source"))
    elif i18n.uses_tc_pack():
        lines.append(
            "※ warframe.market 成交統計｜48 小時取每小時中位價的平均值，90 天取每日均價的平均值。缺值不計。"
        )
    elif i18n.is_en():
        lines.append(
            "※ warframe.market trades · 48h averages hourly medians. "
            "90d averages daily means. Missing prices are excluded."
        )
    else:
        lines.append(
            "※ warframe.market 成交统计｜48 小时取每小时中位价的平均值，90 天取每日均价的平均值。缺值不计。"
        )
    return (title, lines)


_RELIC_TITLE_EN = {
    "遗物列表": "Relic List",
    "遗物入库": "Relics Entering the Vault",
    "遗物出库": "Relics Leaving the Vault",
}


def _relic_title(title: str) -> str:
    """遗物列表卡标题：英文模式把常用中文标题换成英文（「遗物列表：先锋（12 把）」带后缀的同理）。"""
    if not i18n.is_en():
        return title
    for zh_t, en_t in _RELIC_TITLE_EN.items():
        if title.startswith(zh_t):
            rest = title[len(zh_t) :]
            rest = re.sub(r"[：:]\s*", ": ", rest, count=1)
            rest = re.sub(
                r"\s*[（(](\d+) 把[)）]",
                lambda m: f" ({m.group(1)} relic{'' if m.group(1) == '1' else 's'})",
                rest,
            )
            return en_t + rest
    return title


# 遗物槽位稀有度 / 纪元的英文写法（数据层给的是中文键）
_RARITY_EN = {"稀有": "Rare", "罕见": "Uncommon", "常见": "Common"}


def _tier_key(t: str) -> str:
    """纪元归一成中文键（分组 / 排序用）：Lith → 古纪，其余原样。"""
    return _RELIC_TIER_EN2CN.get(t, t)


def _tier_disp(t: str) -> str:
    """纪元展示名与排序键分开，繁中取客户端的纪元语言键。"""
    if i18n.uses_tc_pack():
        return ui("relic.other_tier") if t == "其他" else tier_cn(t)
    if not i18n.is_en():
        return t
    if t == "其他":
        return "Other"
    return _RELIC_TIER_CN2EN.get(t, t).title() if t in _RELIC_TIER_CN2EN else t


def fmt_prime_relics(
    rows: list[dict], title: str = "遗物列表", page: int = 1, page_size: int = 10
) -> tuple[str, list[str]]:
    """遗物列表 / 出入库状态，带翻页与掉落位置。

    语义（沿用社区习惯，与游戏内「入库/出库」一致）：
      · **出库** = 已从金库放出，**当前可以掉落**（unvaulted）
      · **入库** = 已收回金库，**当前不能刷取**（vaulted）

    Args:
        rows: ``[{"cn", "tier", "unvaulted", "sources"}]``。
        title: 卡片标题。
        page: 页码，从 1 开始。
        page_size: 每页条数。

    Returns:
        ``(标题含页码, 行列表)``。
    """
    title = _relic_title(title)
    if not rows:
        return (title, [ui("relic_list.empty")])
    total = len(rows)
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    chunk = rows[(page - 1) * page_size : page * page_size]

    lines: list[str] = []
    for i, r in enumerate(chunk, (page - 1) * page_size + 1):
        drop = bool(r.get("unvaulted"))
        tag = ui("relic_list.tag_droppable" if drop else "relic_list.tag_vaulted")
        lines.append(f"{i}. [{tag}] {r.get('cn', '?')}　{r.get('tier', '')}".rstrip())
        src = r.get("sources") or []
        if src:
            more = r.get("source_total", len(src)) - len(src)
            tail = ui("relic_list.sources_total", total=r["source_total"]) if more > 0 else ""
            lines.append(
                ui(
                    "relic_list.drops_line",
                    sources=ui("common.section_separator").join(src),
                    tail=tail,
                )
            )
        elif not drop:
            lines.append(ui("relic_list.drops_vaulted"))
    lines.append(ui("relic_list.page_footer", page=page, pages=pages, total=total))
    lines.append(ui("relic_list.vault_legend"))
    return (
        ui("relic_list.page", title=title, page=page, pages=pages, total=total),
        lines,
    )


# 遗物纪元的固定展示顺序（DE 的 5 个常规纪元 + 特殊）。
# ⚠️ 命名务必与上面裂隙用的 `_TIER_ORDER`（英文纪元 → 序号字典）区分开：
#    2026-09-17 这里曾误用同名 `_TIER_ORDER`，把上面那个字典**覆盖**成元组，
#    导致 fmt_fissures 运行时 `'tuple' object has no attribute 'get'` 崩溃
#    （裂隙指令线上报错）。同模块内不要给不同结构复用同一个模块级名字。
_RELIC_TIER_ORDER = ("古纪", "前纪", "中纪", "后纪", "安魂", "全能")
# 每行并排几个遗物名。**实测得出，不要凭感觉改**：
# 正文 30px（NotoSansCJK）下「古纪 A12」实测 119px、最长「前纪 N11」123px，
# 列对齐模型的总宽 = Σ列宽 + 24×(列数-1)，9 列 = 1245px，刚好落在列对齐
# 安全阀的可用宽度（W - 178 = 1322，W 上限 1500）之内；10 列 = 1377px 会
# 触发安全阀整体放弃对齐。要改列数请先跑 scripts/bench_relic_grid.py 重测。
_TIER_PER_LINE = 12
# 遗物中文名：DE 官方简中写作「古纪 S1 遗物」（name_zh.json），卡面按
# 「古纪 S1」显示 —— 去掉「遗物」后缀但**保留纪元中文**：玩家口语就是
# 「古纪A1」，只留代号会看不出是哪个纪元（维护者 2026-09-17 反馈
# 「遗物中文缺失」：列表里当时显示的是「Lith A12」这类英文）。
_RELIC_TIER_EN2CN = {
    "Lith": "古纪",
    "Meso": "前纪",
    "Neo": "中纪",
    "Axi": "后纪",
    "Requiem": "安魂",
    "Omnia": "全能",
    "Vanguard": "先锋",
}
_RELIC_CN_TIERS = tuple(_RELIC_TIER_EN2CN.values())
_RELIC_TIER_CN2EN = {cn: en.lower() for en, cn in _RELIC_TIER_EN2CN.items()}
_RELIC_CODE_RE = re.compile(r"^([A-Za-z])(\d{1,2})$")
# 遗物名后缀：DE 官方给的是「古纪 S1 遗物」，英文 wiki/掉落表给的是
# 「Axi S20 Relic」—— 两种后缀都要能剥掉，否则代号里混进「Relic」
# 会匹配不上（relic_en_key 会直接返回空串）。
_REL_SUFFIX_RE = re.compile(r"\s*(?:遗物|relics?)\s*$", re.I)
_RELIC_TIGHT_RE = re.compile(r"^(古纪|前纪|中纪|后纪|安魂|全能|先锋)\s*([A-Za-z]\d{1,2})$")


def relic_cn(name: str) -> str:
    """把各种写法的遗物名统一成「古纪 A1」形式（官方简中口径）。

    必须吃得下这些历史写法（各处来源不一）：
      ``古纪 Lith A1``  —— ``relic_index.json`` / ``relic_inverse.json`` 的键
      ``Lith A1``       —— 掉落表键、外部来源
      ``古纪 S1 遗物``  —— DE ``name_zh.json`` 的官方写法
      ``后纪A2``        —— 用户输入（无空格）
    认不出来的原样返回，**不猜**。
    """
    raw = (name or "").strip()
    if not raw:
        return raw
    s = _REL_SUFFIX_RE.sub("", raw).strip()
    m = _RELIC_TIGHT_RE.match(s)  # 「后纪A2」这种没有空格的
    if m:
        return f"{_tier_disp(m.group(1))} {m.group(2).upper()}"
    toks = s.split()
    tier = ""
    if toks and toks[0] in _RELIC_CN_TIERS:
        tier = toks.pop(0)
    if toks and toks[0] in _RELIC_TIER_EN2CN:
        tier = _RELIC_TIER_EN2CN[toks.pop(0)]
    if not tier:
        return raw
    code = " ".join(toks).strip().upper()
    return f"{_tier_disp(tier)} {code}".strip()


def _relic_sort_key(name: str):
    """遗物名的自然序：A1 < A2 < … < A10（直接按字符串排会得到 A1/A10/A11/A2）。"""
    m = _RELIC_CODE_RE.match(name.split()[-1]) if name else None
    if m:
        return (1, m.group(1), int(m.group(2)))
    return (0, name, 0)


_TC_RELIC_SUFFIX = "遺物"
_TC_RELIC_TIERS = {
    "古紀": "古纪",
    "前紀": "前纪",
    "中紀": "中纪",
    "後紀": "后纪",
    "鎮魂": "安魂",
    "全紀": "全能",
    "先鋒": "先锋",
}
# /Lotus/Language/Relics/Category_Omni 在客户端对应 Eterna，冻结包未收录该参数。
_TC_RELIC_ETERNA = "永恆"


def relic_asset_name(era: str, category: str) -> str:
    """由 DE 遗物身份绑定官方纪元与遗物模板。"""
    key = "/Lotus/Language/Relics/VoidProjectionName"
    english = " ".join((era, category, "Relic"))
    locale = i18n.current_lang()
    tier = _RELIC_TIER_EN2CN.get(era, era) if locale == "zh" else tier_cn(era)
    code = category
    if era == "Requiem" and category == "Eterna":
        code = {"zh": "永恒", "tc": _TC_RELIC_ETERNA}.get(locale, category)
    result = language_term(key, parameters={"ERA": tier, "CATEGORY": code})
    if result.resolved_locale == locale:
        return result.text
    if locale == "zh":
        return " ".join((tier, code, "遗物"))
    return language_term(
        key, "en", parameters={"ERA": era, "CATEGORY": category}, official_en=english
    ).display()


def relic_en_key(name: str) -> str:
    """遗物名 → 掉落库/AH 口径的键前缀（``后纪 Axi A12`` / ``古纪 A12`` / ``Axi A12`` → ``axi a12``）。

    掉落表（``drops.json`` 的 ``relic_drops``）与阿耶商店接口给的键都是
    「英文纪元小写 + 代号小写」这种形式（``lith a12``）。卡面用的是中文
    「古纪 A12」，两边要能对上，否则状态判定全错 —— 这里统一转一次。

    常规代号为字母加一至两位数字，安魂另有 I–IV 和 Eterna。未知代号返回空串。
    """
    raw = unicodedata.normalize("NFKC", name or "").strip().removesuffix(_TC_RELIC_SUFFIX)
    raw = _REL_SUFFIX_RE.sub("", raw).strip().title()
    for tc, zh in _TC_RELIC_TIERS.items():
        if raw.startswith(tc):
            raw = zh + raw[len(tc) :]
            break
    requiem = re.fullmatch(
        rf"(?:安魂\s*(?:Requiem\s*)?|Requiem\s*)(I{{1,3}}|IV|Eterna|永恒|{_TC_RELIC_ETERNA})",
        raw,
        re.I,
    )
    if requiem:
        code = "eterna" if requiem[1] in {"永恒", _TC_RELIC_ETERNA} else requiem[1].lower()
        return f"requiem {code}"
    compact = re.fullmatch(r"([A-Za-z]+)([A-Za-z]\d{1,2})", raw)
    toks = [compact[1].title(), compact[2]] if compact else raw.split()
    if not toks:
        return ""
    tight = _RELIC_TIGHT_RE.match(" ".join(toks))  # 「后纪A2」没有空格的写法
    if tight:
        return f"{_RELIC_TIER_CN2EN[tight.group(1)]} {tight.group(2).lower()}"
    tier = ""
    if toks[0] in _RELIC_TIER_EN2CN:  # 英文纪元在前：Axi A20
        tier = _RELIC_TIER_EN2CN[toks.pop(0)]
    elif toks[0] in _RELIC_CN_TIERS:  # 中文纪元在前：古纪 A12
        tier = toks.pop(0)
        if toks and toks[0] in _RELIC_TIER_EN2CN:
            # 「古纪 Lith A12」（relic_inverse 存的写法）再吃掉一段英文纪元
            tier = _RELIC_TIER_EN2CN[toks.pop(0)]
    code = " ".join(toks).strip()
    if not tier or not _RELIC_CODE_RE.fullmatch(code):
        return ""
    return f"{_RELIC_TIER_CN2EN.get(tier, tier.lower())} {code.lower()}"


# 推荐刷取行能容纳的显示宽度（以「全角字符」为单位）。
# 实测：25px 注脚下可用宽度 1366px ≈ 55 个全角字符；19 个推荐点里最长的一行
# （后纪）是 53.5 个 —— 卡在临界值上会折行、尾行只剩几个字。
# 留 4 个字符余量，放不下就少放一个点（宁可少推荐也不让注释折行）。
_HINT_MAX_CELLS = 51


def _hint_cells(s: str) -> int:
    """字符串的显示宽度（全角记 1，半角记 0.5），用于估算是否放得下一行。"""
    import unicodedata

    return sum(2 if unicodedata.east_asian_width(c) in ("F", "W") else 1 for c in s)


def _fit_hints(hints: list[str], prefix: str = "※ 推荐刷取：") -> list[str]:
    """按显示宽度裁剪推荐刷取点，保证注脚行不折行。

    Args:
        hints: 候选推荐点。
        prefix: ``※`` 行前缀 —— 宽度要算进去（部件反查卡的前缀带纪元名，
            比出库卡的长，用同一个常量会放多一个点然后折行）。
    """
    if i18n.is_en():
        from .drops import place_en

        hints = [place_en(hint) for hint in hints]
    out: list[str] = []
    used = _hint_cells(prefix)
    for h in hints:
        w = _hint_cells(h) + _hint_cells(" ｜ ")
        if out and used + w > _HINT_MAX_CELLS * 2:
            break
        out.append(h)
        used += w
    return out or hints[:1]


def fmt_relic_by_tier(
    rows: list[dict],
    title: str = "遗物列表",
    page: int = 1,
    page_size: int = 90,
    farm_hints: Optional[dict[str, list[str]]] = None,
    specials: Optional[dict[str, str]] = None,
    *,
    semantic: CardPage | None = None,
    status: str = "",
) -> tuple[str, list[str]]:
    """遗物按**纪元**分组展示（2026-09-17 维护者要求）。

    与 :func:`fmt_prime_relics` 的分工：
      · 后者逐条列「掉落位置」，适合单查某个遗物；
      · 本函数用于**批量列表**，不再输出掉落位置 —— 那会把同一批星球/节点
        重复贴几十遍（用户：「列出一大堆重复星系没啥用阿」），
        改为同一纪元的遗物名并排紧凑排布，一屏看清「这个纪元有哪些遗物」。

    Args:
        rows: ``[{"cn": "古纪 Lith A1", "tier_cn": "古纪"}]``（``tier_cn``
            缺省时从 ``cn`` 首个 token 推断）；``cn`` 会经 :func:`relic_cn`
            统一成「古纪 A1」。
        page: 页码，从 1 开始。
        page_size: 每页遗物数（默认 90 ≈ 10 行 9 列）。
        farm_hints: ``{纪元: ["虚空 · Taranis · 防御", …]}`` 推荐刷取点，
            来自 :func:`core.drops.relic_farm_hints`（数据驱动）。只在出库卡传。
        specials: ``{遗物名: "仅阿耶兑换"}`` 这类**特殊获取渠道**说明，会在该
            纪元下单独起一行标出（维护者要求：「有一部分遗物只要指定位置能获取，
            那种单独去标记」）。
    """
    if semantic is None:
        title = _relic_title(title)
    card = semantic or CardPage("relic", "relic_list", "VOID RELICS")
    lines: list[str] = []
    if status:
        card.section(lines, status, role="relic_status")
    if not rows:
        lines.append(ui("relic_list.empty"))
        return title, lines

    unknown_names = {relic_cn(r["cn"]) for r in rows if r.get("state") == "unknown"}
    groups: dict[str, list[str]] = {}
    for r in rows:
        cn = relic_cn(r.get("cn") or "?")
        tier = _tier_key((r.get("tier_cn") or "").strip()) or (
            _tier_key(cn.split()[0]) if " " in cn else "其他"
        )
        groups.setdefault(tier, []).append(cn)

    order = [t for t in _RELIC_TIER_ORDER if t in groups] + [
        t for t in groups if t not in _RELIC_TIER_ORDER
    ]

    # 平铺成 (纪元, 显示名) 后分页；显示名 = 完整中文名（含纪元），
    # 自然序排列（A1 < A2 < … < A10，直接字符串排会得到 A1/A10/A11/A2）。
    flat: list[tuple[str, str]] = []
    for t in order:
        for cn in sorted(groups[t], key=_relic_sort_key):
            flat.append((t, cn))

    total = len(flat)
    page, pages = page_window(page, total, page_size)
    card.page_position = (page, pages)
    chunk = flat[(page - 1) * page_size : page * page_size]
    if semantic:
        semantic.records.extend(
            {
                "tier": TIER_CN.get(t, t).casefold(),
                "relic": relic_en_key(relic),
                "unknown": relic in unknown_names,
            }
            for t, relic in chunk
        )

    if semantic:
        semantic.total = total
    summary = " · ".join(f"{_tier_disp(t)} {len(groups[t])}" for t in order)
    lines.append(
        ui(
            "relic_list.summary_one" if total == 1 else "relic_list.summary_many",
            total=total,
            summary=summary,
        )
    )
    cur, buf = None, []

    def _flush_buf():
        if buf:
            card.grid(lines, buf)
            buf.clear()

    # 该纪元的两个补充行（只在出库卡传参时出现）。
    # ★ 2026-10-11 第二步改版：作为该纪元面板里的「从属行」（行首缩进、不带 ※）——
    #   旧版每个纪元都插两条 ※ 注脚，注脚散落在卡中间。
    # ★ 注意：这里刻意**不用全角空格**分隔 —— 全角空格会参与渲染层的
    #   列宽计算，混进去会把表格宽度算爆、触发安全阀放弃列对齐。
    def _tier_notes(t: str):
        if specials:
            hits = [(n, specials[n]) for n in groups.get(t, []) if n in specials]
            if hits:
                # 按原因分组：同一原因（如「仅阿耶兑换」）只写一次，
                # 否则「后纪 H5 仅阿耶兑换；…；后纪 A12 仅阿耶兑换」会把
                # 这一行撑到两行（实测 1829px，可用只有 1352px）。
                by_reason: dict[str, list[str]] = {}
                for n, why in hits:
                    if i18n.is_en() and not i18n.uses_tc_pack():
                        from .drops import place_en

                        why = place_en(why)
                    by_reason.setdefault(why, []).append(n)
                shown = ui("common.section_separator").join(
                    ui(
                        "relic_list.special_item",
                        names=ui("common.list_separator").join(ns),
                        reason=why,
                    )
                    for why, ns in by_reason.items()
                )
                lines.append(ui("relic_list.special_channels", items=shown))
        _fh = (farm_hints or {}).get(t) or (farm_hints or {}).get(_tier_disp(t))
        if _fh:
            _pre = ui("relic_list.suggested_farming")
            lines.append(_pre + " ｜ ".join(_fit_hints(_fh, prefix=_pre)))

    # 每行放几个：整段都在本页时**按行数均分**，不要出现「9 个一行 + 1 个
    # 孤零零」（10 个条目排成 9+1 时右半边空一大片，玩家说「浪费空间」）。
    def _per_line(count: int) -> int:
        if count <= _TIER_PER_LINE:
            return max(1, count)
        rows = (count + _TIER_PER_LINE - 1) // _TIER_PER_LINE
        return (count + rows - 1) // rows

    def _short(t: str, name: str) -> str:
        # 面板标题已写明纪元：格内只写代号（A1），不再每格重复「古纪」（全行相同的列不写）
        _td = _tier_disp(t)
        return name[len(_td) :].strip() if name.startswith(_td + " ") else name

    chunk_counts = Counter(t for t, _ in chunk)
    per_line = _TIER_PER_LINE
    for t, short in chunk:
        if t != cur:
            if cur is not None:
                _flush_buf()
                _tier_notes(cur)
            cur = t
            card.section(
                lines,
                ui("relic_list.group", tier=_tier_disp(t), count=len(groups[t])),
                role="relic_tier",
            )
            per_line = _per_line(chunk_counts[t])
        buf.append(_short(t, short) + ("?" if short in unknown_names else ""))
        if len(buf) >= per_line:
            _flush_buf()
    _flush_buf()
    if cur is not None:
        _tier_notes(cur)

    card.page_line = len(lines)
    lines.append(ui("relic_list.tier_page_footer", page=page, pages=pages))
    return (
        ui("relic_list.page", title=title, page=page, pages=pages, total=total),
        lines,
    )


# 部件反查卡最多列几把遗物（Forma 蓝图那种一张卡涉及 500+ 把，必须截断）
_PIECE_MAX_ROWS = 12
# 状态 → 卡面用词。★ 用词要和「遗物 出库/入库」两张卡的语义一致：
# 出库=现在能拿到，入库=收进金库、任务里刷不到。
_PIECE_STATE_TEXT = {
    "drop": "可掉落",
    "varzia": "仅阿耶兑换",
    "unknown": "阿耶在售状态待确认",
    "vaulted": "已入库",
}
_PIECE_STATE_TEXT_EN = {
    "drop": "Droppable",
    "varzia": "Varzia only",
    "unknown": "Varzia availability unconfirmed",
    "vaulted": "Vaulted",
}
# 排序优先级：能拿到的排最前（用户查部件最先想知道的就是「现在能不能刷」）
_PIECE_STATE_ORDER = {"drop": 0, "varzia": 1, "unknown": 2, "vaulted": 3}


# ---------------------------------------------------------------------------
# 玄骸拍卖（Kuva / Tenet / Coda）
# ---------------------------------------------------------------------------
# 玄骸武器的元素只有这几种（WM 的 item.element 取值）。卡面显示中文，
# 用户输入中英文都认（维护者 2026-09-18：「只有伤害加成，没有元素」——
# 其实是显示成了英文 radiation/toxin，中文玩家对不上）。
LICH_ELEM_CN = {
    "magnetic": "磁力",
    "electricity": "电击",
    "toxin": "毒素",
    "heat": "火焰",
    "cold": "冰冻",
    "impact": "冲击",
    "slash": "切割",
    "radiation": "辐射",
}
LICH_ELEM_EN = {v: k for k, v in LICH_ELEM_CN.items()}
# 玩家可能写单字或英文
LICH_ELEM_ALT = {
    "电": "电击",
    "毒": "毒素",
    "火": "火焰",
    "冰": "冰冻",
    "辐": "辐射",
    "磁": "磁力",
    "冲": "冲击",
    "切": "切割",
    "electric": "电击",
    "toxic": "毒素",
    "fire": "火焰",
    "ice": "冰冻",
    "rad": "辐射",
    "mag": "磁力",
}
_LICH_ELEM_DISP_EN = {k: k.capitalize() for k in LICH_ELEM_CN}


_LICH_ELEMENT_KEYS = {
    "impact": "IMPACT",
    "puncture": "PUNCTURE",
    "slash": "SLASH",
    "heat": "FIRE",
    "cold": "FREEZE",
    "electricity": "ELECTRICITY",
    "toxin": "POISON",
    "magnetic": "MAGNETIC",
    "radiation": "RADIATION",
}


def lich_element_name(element: str) -> str:
    if not i18n.uses_tc_pack():
        table = _LICH_ELEM_DISP_EN if i18n.is_en() else LICH_ELEM_CN
        return table.get(element, element or "?")
    if not element:
        return "?"
    key = _LICH_ELEMENT_KEYS.get(element)
    return (
        language_term(f"/Lotus/Language/Game/DT_{key}_NoIcon").text if key else ui("term.missing")
    )


def fmt_lich_cells(auction: dict) -> list[str]:
    """玄骸拍卖的一行拆成列：[价格, 元素, 伤害, 状态, 信用, 幻纹]（缺字段用「?」/空串占位）。

    2026-09-18 维护者要求补三样：**元素（中文）**、**在线情况**、**信用等级**，
    这些数据本来就在 WM 返回的 item/owner 里，原实现只取了价格与伤害。
    """
    it = auction.get("item") or {}
    ow = auction.get("owner") or {}
    price = auction.get("buyout_price") or auction.get("starting_price") or 0
    raw_elem = str(it.get("element") or "")
    elem = lich_element_name(raw_elem)
    dmg = it.get("damage")
    dmg_s = f"{int(dmg)}%" if isinstance(dmg, (int, float)) else "?"
    status = _status_names().get(ow.get("status"), ui("lich.status_offline"))
    rep = market_int(ow.get("reputation"))
    rep_s = ui("lich.rep_amount", count=rep) if rep is not None else ""
    eph = ui("lich.ephemera_present") if it.get("having_ephemera") else ""
    return [f"{price}p", elem, dmg_s, status, rep_s, eph]


def fmt_lich_row(i: int, auction: dict) -> str:
    """玄骸拍卖的一行（单行写法，列用全角空格分隔；``i`` 仅为兼容旧签名）。"""
    return "· " + "　".join(c for c in fmt_lich_cells(auction) if c)


def fmt_lich_table(
    pool: list[dict],
    *,
    total: Optional[int] = None,
    page: int = 1,
    page_size: int = 12,
    whisper_item: str = "",
    semantic: CardPage | None = None,
) -> list[str]:
    """玄骸挂单卡正文：卡首答案 + 明细表（整页全相同的列不写，含卖家列）+ 注脚。"""
    card = semantic or CardPage("xh", "auctions", "LICH LISTINGS")
    pool = active_auctions(pool)
    if not pool:
        card.page_position = (1, 1)
        return [ui("lich.no_listings"), ui("lich.no_listings_fix")]
    page, pages = page_window(page, len(pool), page_size)
    card.page_position = (page, pages)
    lines = []
    card.summary(lines, _listing_summary(pool, "auction", total=total))
    chunk = pool[(page - 1) * page_size : page * page_size]
    rows = [fmt_lich_cells(a) for a in chunk]
    names = [
        ui("lich.price"),
        ui("lich.element"),
        ui("lich.damage"),
        ui("market.status"),
        ui("lich.reputation"),
        ui("lich.ephemera"),
    ]
    keep = [0, 1, 2]  # 价格 / 元素 / 伤害 恒写
    state = ""
    vals3 = {c[3] for c in rows}
    if len(vals3) > 1:
        keep.append(3)
    else:
        state = next(iter(vals3)) if vals3 else ""
    if any(c[4] for c in rows):
        keep.append(4)
    if any(c[5] for c in rows):
        keep.append(5)
    if i18n.uses_tc_pack():
        order = "（傷害遞減 → 價格遞增）" if state else "（遊戲中優先 → 傷害遞減 → 價格遞增）"
    elif i18n.is_en():
        order = (
            " (damage descending, price ascending)"
            if state
            else " (in-game first, damage descending, price ascending)"
        )
        if state:
            state += " "
    else:
        order = "（伤害降序 → 价格升序）" if state else "（游戏在线优先 → 伤害降序 → 价格升序）"
    card.heading(lines, ui("riven.listings", state=state, shared="") + order)
    table = card.table(
        lines,
        [*("value" for _ in keep), "name"],
        [*(names[k] for k in keep), ui("market.orders.seller")],
    )
    for a, row in zip(chunk, rows, strict=True):
        item = a.get("item") or {}
        parts = [whisper_item]
        if item.get("damage"):
            parts.append(f"{item['damage']}%")
        el_key = item.get("element")
        parts.append(_LICH_ELEM_DISP_EN.get(el_key, "") if isinstance(el_key, str) else "")
        if item.get("having_ephemera"):
            parts.append("with Ephemera")
        title = " ".join(filter(None, parts)) if whisper_item else ""
        card.listings[len(lines)] = auction_contact(a, title)
        table.append(lines, [*(row[k] for k in keep), public_name(a.get("owner")) or "—"])
    if i18n.uses_tc_pack():
        note = "信譽為賣家的交易信譽值。★ 代表附有幻紋。只列可直接購買的掛單。"
    elif i18n.is_en():
        note = "Rep is seller reputation. ★ indicates an ephemera. Only buyout listings are shown."
    else:
        note = "信用为卖家的交易信誉值。★ 表示带幻纹。只列可直接买断的挂单。"
    lines.append("※ " + note)
    return lines


def _piece_state_display(state: str) -> str:
    return ui("parts.state_" + state)


def _rarity_display(rarity: str) -> str:
    english = _RARITY_EN.get(rarity, _SORTIE_RARITY_EN.get(rarity, rarity))
    if i18n.uses_tc_pack() and english in {"Common", "Uncommon", "Rare", "Legendary"}:
        return ui("relic.rarity_" + english.lower())
    return english if i18n.is_en() else rarity


def fmt_relic_piece(
    piece: str,
    origins: list[dict],
    *,
    farm_hints: Optional[dict[str, list[str]]] = None,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """部件反查卡：这个部件出自哪些遗物、**现在还能不能拿到**、去哪刷。

    2026-09-18 玩家反馈：「没有写能不能获取，以及刚刚那种推荐位置也能加上」
    —— 旧版只列「遗物名 + 槽位」，用户看不出这把遗物是出库还是入库。
    实测 595 个部件里只有 128 个当前至少有一把遗物在掉落表里，
    「查了半天发现刷不到」是最需要提前说清楚的事，所以状态必须写在行内。

    Args:
        piece: 部件名（如「电幻步枪Prime蓝图」）。
        origins: ``[{"relic": "古纪 Lith A12", "rarity": "稀有",
            "state": "drop"}]``；``state`` 取
            ``drop``（在掉落表）/ ``varzia``（仅阿耶在售）/ ``vaulted``（已入库）。
        farm_hints: 纪元级推荐刷取点（``core.drops.farm_hints()``）。
            **只对「可掉落」的纪元给建议** —— 已入库的遗物刷不到，
            给了位置反而是误导；仅阿耶兑换的也不给任务点位。

    Returns:
        ``(标题, 行列表)``。
    """
    rows: list[dict] = []
    for o in origins:
        cn = relic_cn(o.get("relic") or "")
        state = (o.get("state") or "vaulted").strip()
        if state not in _PIECE_STATE_TEXT:
            state = "vaulted"
        rows.append(
            {
                "cn": cn,
                "rarity": (o.get("rarity") or "").strip(),
                "state": state,
                "tier": _tier_key(relic_en_key(o.get("relic") or "").split()[0].title())
                if i18n.uses_tc_pack() and relic_en_key(o.get("relic") or "")
                else _tier_key(cn.split()[0])
                if " " in cn
                else "其他",
            }
        )
    ptitle = ui("parts.title", v1=piece)
    if not rows:
        return (ptitle, [ui("parts.empty")])

    rows.sort(
        key=lambda r: (
            _PIECE_STATE_ORDER[r["state"]],
            _RELIC_TIER_ORDER.index(r["tier"])
            if r["tier"] in _RELIC_TIER_ORDER
            else len(_RELIC_TIER_ORDER),
            _relic_sort_key(r["cn"]),
        )
    )

    n_ok = sum(r["state"] in ("drop", "varzia") for r in rows)
    n_vaulted = sum(r["state"] == "vaulted" for r in rows)
    n_unknown = len(rows) - n_vaulted - n_ok
    card = semantic or CardPage("relic", "relic_piece", "VOID RELICS")
    lines = []
    card.summary(
        lines,
        ui("parts.summary", v1=n_ok, v2=n_vaulted)
        + (ui("parts.unconfirmed_count", v1=n_unknown) if n_unknown else ""),
    )
    card.heading(lines, ui("parts.relic_sources"))
    table = card.table(
        lines,
        ("name", "value", "prose"),
        [ui("parts.column_" + col) for col in ("relic", "slot", "status")],
    )
    for r in rows[:_PIECE_MAX_ROWS]:
        rarity = r["rarity"] or "?"
        table.append(
            lines,
            (
                r["cn"],
                ui("parts.rarity_slot", rarity=_rarity_display(rarity)),
                _piece_state_display(r["state"]),
            ),
        )
        card.records.append(dict(r, rarity=_RARITY_EN.get(rarity, rarity).casefold()))
    if len(rows) > _PIECE_MAX_ROWS:
        # ★ 「另有 N 把已入库」是当初按「可掉落排最前」想当然写的：Forma 蓝图
        #   有 30 把可掉落、545 把总数，截到 12 行后**隐藏的 533 把里还有 18 把
        #   是可掉落的** —— 这么说等于把能刷的藏起来了。这里按实际算。
        hidden = rows[_PIECE_MAX_ROWS:]
        hidden_ok = sum(r["state"] == "drop" for r in hidden)
        if hidden_ok:
            lines.append(ui("parts.more_droppable", v1=len(hidden), v2=hidden_ok))
        elif any(r["state"] != "vaulted" for r in hidden):
            lines.append(ui("parts.more", v1=len(hidden)))
        else:
            lines.append(ui("parts.more_vaulted", v1=len(hidden)))

    # ------------------------------------------------------------------
    # 推荐刷取：**永远只给「当前出库（可掉落）」的那几把所属纪元**。
    # 维护者 2026-09-18 明确：「出库的时候另外两个多半入库了，到时候下面还是
    # 一个推荐，保持底下永远是出库的那个推荐刷新位置就行」。
    #   · 已入库的遗物现在刷不到，给点位是误导；
    #   · 仅阿耶兑换的靠买不靠刷，同样不给任务点位；
    #   · 所以「一个部件三把遗物、只有一把出库」时，底下就只会有**一条**
    #     推荐行，且它一定对应那把能刷的 —— 这正是要的效果，别去凑数。
    # ------------------------------------------------------------------
    tiers: list[str] = []
    for r in rows:
        if r["state"] == "drop" and r["tier"] not in tiers:
            tiers.append(r["tier"])
    from . import drops as _drops

    hinted = 0
    for t in tiers:
        tier_drops = [r for r in rows if r["state"] == "drop" and r["tier"] == t]
        narrow_keys = [ek + " relic" for r in tier_drops if (ek := relic_en_key(r["cn"]))]
        hints: list[str] = []
        if narrow_keys and all(_drops.special_source(rk) for rk in narrow_keys):
            # 该纪元下所有可掉落遗物均属窄来源（如 Prime Legends 佩里塔或九重天储藏库）：
            # 改用这批遗物自己的真实刷取点，交给 _fit_hints 统一按语言与宽度裁剪。
            for rk in narrow_keys:
                best = _drops.relic_best_places(rk, top=2)
                cands = (
                    [head for head, _rot, _pct in best]
                    if best
                    else [
                        place.legacy for place in _drops.relic_source_places(rk)[:2] if place.legacy
                    ]
                )
                for loc in cands:
                    if loc and loc not in hints:
                        hints.append(loc)
        if not hints:
            hints = (farm_hints or {}).get(t) or (farm_hints or {}).get(_tier_disp(t)) or []
        if not hints:
            continue
        # 纪元名放在括号里：写成「古纪推荐刷取：」读着像机器话，
        # 且与出库卡那句「※ 推荐刷取：」保持同一个说法更好认。
        prefix = ui("parts.suggested_farming", tier=_tier_disp(t) if i18n.is_en() else t)
        picked = _fit_hints(hints, prefix=prefix)
        if picked:
            lines.append(prefix + " ｜ ".join(picked))
            hinted += 1

    n_drop = sum(1 for r in rows if r["state"] == "drop")
    if n_vaulted == len(rows):
        lines.append(ui("parts.vaulted_note"))
    elif n_drop and not hinted:
        # 有可掉落遗物却没算出推荐点（该纪元不在 farm_hints 里）—— 理论上
        # 不会发生（当前 34 把可掉落遗物都在古/前/中/后四纪元），但真发生了
        # 也必须说清是哪把，不能静默把「能刷」的信息吞掉。
        names = ui("common.list_separator").join(r["cn"] for r in rows if r["state"] == "drop")[:36]
        lines.append(ui("parts.drops_note", v1=names))
    elif n_ok and not n_drop:
        lines.append(ui("parts.shop_only"))
    return (ptitle, lines)


def fmt_relic_rewards(
    relic: str,
    slots: list[dict],
    prices: Optional[dict] = None,
    *,
    semantic: CardPage | None = None,
    status: str = "",
) -> tuple[str, list[str]]:
    """遗物三槽位奖励 + 每件奖励的杜卡德 / 白金 / 杜・白比值。

    Args:
        relic: 遗物名（如 ``后纪 A2``）。
        slots: ``[{"rarity", "name", "chance"}]``。
        prices: 名称 -> ``{"ducats", "plat", "dpp"}``（来自 WM 杜卡德榜单）。

    Returns:
        ``(标题, 行列表)``。
    """
    if i18n.uses_tc_pack():
        tier, _, code = relic_en_key(relic).removesuffix(" relic").partition(" ")
        relic = f"{tier_cn(tier.title())} {code.upper()}" if tier and code else ui("term.missing")
    else:
        relic = relic_cn(relic)  # 「古纪 Lith A1」→「古纪 A1」（英文模式 Lith A1）
    rtitle = ui("relic.title", relic=relic)
    prices = {} if prices is None else prices
    card = semantic or CardPage("relic", "relic_rewards", "VOID RELICS")
    chance_column = any(s.get("chance") is not None for s in slots)
    lines = []
    if status:
        card.summary(lines, f"◆ {ui('relic.status', status=status)}")
    if not slots:
        return rtitle, [*lines, ui("relic.empty")]
    card.section(lines, ui("relic.slots"))
    names = ["rarity", "reward", "ducats", "plat", "ratio"]
    roles = ["chip", "reward", "ducats", "value", "value"]
    if chance_column:
        names.append("chance")
        roles.append("value")
    table = card.table(lines, roles, [ui(f"relic.{key}") for key in names])
    for s in slots:
        name = s.get("name") or "?"
        if i18n.is_en():
            name = _REWARD_PREFIX.sub("", name)
        p = _reward_price(prices, name, s.get("identity"))
        ducats = _ducat_value(p)
        _rar = s.get("rarity", "?")
        rarity = _RARITY_EN.get(_rar, _rar)
        if i18n.uses_tc_pack():
            rarity_display = language_term(f"/Lotus/Language/Labels/{rarity.upper()}").text
        else:
            rarity_display = rarity if i18n.is_en() else _rar
        cells = [
            f"[{rarity_display}]",
            ducat_span(ducats or 0, name),
            ducat_span(ducats, format_currency("ducats", ducats, "compact"))
            if ducats is not None
            else "—",
            f"{p['plat']:.0f}p" if p.get("plat") is not None else "—",
            f"{p['dpp']:.1f}" if p.get("dpp") is not None else "—",
        ]
        if chance_column:
            chance = s.get("chance")
            cells.append(f"{chance}%" if chance is not None else "—")
        table.append(lines, cells)
        card.records.append(
            {
                "reward": s.get("identity"),
                "rarity": _RARITY_EN.get(_rar, _rar).casefold(),
                "ducats": ducats,
                "platinum": p.get("plat"),
                "ratio": p.get("dpp"),
                "chance": s.get("chance"),
            }
        )
    lines.append(ui("relic.valuation_legend"))
    return (rtitle, lines)


# ---------------------------------------------------------------------------
# 刷取规划卡（「刷 Wisp Prime」）
# ---------------------------------------------------------------------------
_FARM_FISSURE_CAP = 8
_FARM_STORM_CAP = 4


def fmt_farm_plan(
    item: str,
    plan: dict,
    fissures: list[dict],
    *,
    fissure_error: bool = False,
    part_label=None,
    item_name=None,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """刷取规划卡：部件 → 遗物 → 最少开哪几把 → 遗物去哪刷 → 现在能开的裂隙。

    Args:
        item: 物品显示名（已按语言换好）。
        plan: ``commands.relic._farm_plan`` 的结果。
        fissures: 建议纪元的当前裂隙 ``[{"tier", "type", "node", "hard", "storm", "quick", "expiry"}]``。
        fissure_error: 裂隙取不到（与「当前没有」分开说）。
        part_label: 部件键 → 卡面部件名；item_name: 中文物品名 → 当前语言写法。
    """
    from . import drops as _drops

    part_label = part_label or (lambda k: k)
    item_name = item_name or (lambda s: s)
    en = i18n.is_en()
    tc = i18n.uses_tc_pack()
    farm_relic = relic_cn if tc else str
    S = "　"
    parts = plan.get("parts") or []
    picks = plan.get("picks") or []
    n_drop = sum(1 for p in parts if p["state"] == "drop")
    n_varzia = sum(1 for p in parts if p["state"] == "varzia")
    n_vaulted = sum(p["state"] == "vaulted" for p in parts)
    n_unknown = len(parts) - n_drop - n_varzia - n_vaulted
    title = ui("farm.title", v1=item)

    card = semantic or CardPage("farm", "farming", "")
    lines = []
    card.summary(
        lines,
        ui(
            "farm.summary_one" if len(parts) == 1 else "farm.summary",
            total=len(parts),
            drop=n_drop,
            shop=n_varzia,
            vaulted=n_vaulted,
        )
        + (ui("farm.unconfirmed_count", v1=n_unknown) if n_unknown else ""),
    )
    if picks:
        names = ui("common.list_separator").join(farm_relic(p["relic"]) for p in picks)
        card.summary(
            lines,
            ui(
                "farm.crack_one" if len(picks) == 1 else "farm.crack",
                relics=names,
                count=len(picks),
            ),
        )

    card.heading(lines, ui("farm.parts"))
    table = card.table(
        lines,
        ("name", "name", "value", "prose"),
        ui("farm.parts_columns").lstrip(S).split(S),
        aligned=True,
    )
    for p in parts:
        rar = p["rarity"] or ""
        rar_txt = _rarity_display(rar) or "—"
        status = _piece_state_display(p["state"])
        if p["others"] > 0:
            status += ui("farm.more_relics", v1=p["others"])
        table.append(
            lines,
            (part_label(p["key"]), farm_relic(p["relic"]) if p["relic"] else "—", rar_txt, status),
        )

    if picks:
        card.heading(lines, ui("farm.relic_sources"))
        table = card.table(
            lines,
            ("name", "prose", "node", "value"),
            ui("farm.sources_columns").lstrip(S).split(S),
            aligned=True,
        )
        for pk in picks:
            got = ui("common.list_separator").join(part_label(k) for k in pk["keys"])
            if not pk["places"]:
                table.append(lines, (farm_relic(pk["relic"]), got, ui("farm.no_mission"), "—"))
                continue
            head, rot, pct = pk["places"][0]
            where = _drops.place_tc(head) if tc else _drops.place_en(head) if en else head
            rot_txt = ui("farm.rotation", v1=rot) if rot else ""
            table.append(lines, (farm_relic(pk["relic"]), got, where, f"{rot_txt}{pct:g}%"))
        lines.append(ui("farm.other_sources", relic=farm_relic(picks[0]["relic"])))

    tiers = list(plan.get("crack_tiers") or [])
    if tiers:
        tiers_txt = " / ".join(_tier_disp(t) for t in tiers)
        if fissure_error:
            card.summary(lines, ui("farm.fissures_unavailable", v1=tiers_txt))
        elif not fissures:
            card.summary(
                lines,
                ui(
                    "farm.no_open_fissures",
                    tiers=tiers_txt,
                    first_tier=_tier_disp(tiers[0]) if i18n.is_en() else tiers[0],
                ),
            )
        else:
            # 地面裂隙：同纪元 无尽 → 速刷 → 其它（与「开核桃」同一口径），同类里普通在钢铁前；
            # 九重天单独一节、单独排序（srank：地球 / 土星前哨战 → 其它格里尼尔 → Corpus 星域）。
            def _ti(r):
                return tiers.index(r["tier"]) if r["tier"] in tiers else 99

            ground = sorted(
                (r for r in fissures if not r["storm"]),
                key=lambda r: (_ti(r), not r.get("endless"), not r["quick"], r["hard"]),
            )
            storms = sorted(
                (r for r in fissures if r["storm"]),
                key=lambda r: (_ti(r), r.get("srank", 0)),
            )

            def _fis_line(r):
                marks = " ".join(
                    x
                    for x in (
                        ui("fissure.hard_tag") if r["hard"] else "",
                        ui("relic_open.endless") if r.get("endless") else "",
                        ui("relic_open.quick") if r["quick"] else "",
                    )
                    if x
                )
                return (
                    f"· [{_tier_disp(r['tier'])}]{S}{r['type'] or ''}{S}{r['node']}{S}{marks}{S}"
                    + _left(countdown(r["expiry"]))
                )

            head = ui("farm.fissure_columns")
            g_shown = ground[:_FARM_FISSURE_CAP]
            s_shown = storms[:_FARM_STORM_CAP]
            if g_shown:
                lines += [
                    ui("farm.active_fissures", v1=tiers_txt),
                    head,
                    *(_fis_line(r) for r in g_shown),
                ]
                if any(r.get("endless") for r in g_shown):
                    lines.append(ui("farm.endless_note"))
            if s_shown:
                lines += [
                    ui("farm.active_storms", v1=tiers_txt),
                    head,
                    *(_fis_line(r) for r in s_shown),
                    ui("farm.storm_note"),
                ]
            more = len(ground) - len(g_shown) + len(storms) - len(s_shown)
            if more:
                lines.append(ui("farm.more_fissures", v1=more))

    # 注释：只写和这张卡有关的
    if n_vaulted:
        sample = next(p["key"] for p in parts if p["state"] == "vaulted")
        lines.append(ui("farm.vaulted_parts_trade", v1=item_name(sample)))
    if parts and n_vaulted == len(parts):
        lines.append(ui("farm.set_vaulted"))
    if n_varzia:
        lines.append(ui("farm.shop_note"))
    if picks:
        lines.append(ui("farm.sources_note"))
    return title, lines


def _release_cached_data():
    global \
        _DE_ZH_CACHE, \
        _SORTIE_REWARD_CACHE, \
        _STEEL_SHOP_CACHE, \
        _PALLADINO_SHOP_CACHE, \
        _POOL_EN_REV, \
        _MOD_NAMES, \
        _RECIPE_NAMES
    _DE_ZH_CACHE = {}
    _SORTIE_REWARD_CACHE = _STEEL_SHOP_CACHE = _PALLADINO_SHOP_CACHE = _POOL_EN_REV = _MOD_NAMES = (
        _RECIPE_NAMES
    ) = None
