"""通用分页、倒计时与术语。"""

from __future__ import annotations

import re

from .. import de_worldstate, display_time, i18n
from ..display_time import parse_iso
from ..display_values import _ended, format_countdown
from ..parser import MISSION_CN, PLATFORM_DISPLAY
from ..ui_messages import ui


# 是否含中日韩字符（用于判断官方简中是否真的存在）
_HAS_CJK = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]")


def page_window(requested: int, count: int, size: int) -> tuple[int, int]:
    """按实际结果集裁切页码。"""
    pages = max(1, (count + size - 1) // size)
    return min(max(requested or 1, 1), pages), pages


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


def countdown(expiry: object, precision: str = "body") -> str:
    end = parse_iso(expiry)
    return (
        format_countdown((end - display_time.utc_now()).total_seconds(), precision) if end else "?"
    )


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
        from ..game_terms import term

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


# ---------------------------------------------------------------------------
# 周期类
# ---------------------------------------------------------------------------


def _left_pair(expiry: str) -> tuple[str, str]:
    """保留源格式接口，供既有调用者取得正文和短时间。"""
    return _cycle_durations(expiry, local_row=False)


def _cycle_durations(expiry: str, *, local_row: bool) -> tuple[str, str]:
    """摘要和列表从同一时刻计算，简中行合并分钟与秒数。"""
    end = parse_iso(expiry)
    if end is None:
        return "?", ""
    secs = (end - display_time.utc_now()).total_seconds()
    if i18n.locale_spec().id == "zh":
        secs = int(secs)  # 保留简中周期在最后一秒的显示边界
    if secs <= 0:
        return _ended(), ""
    body = format_countdown(secs)
    if local_row and i18n.current_lang() == "zh":
        minutes, seconds = divmod(int(secs), 60)
        if minutes < 60 and seconds:
            detail = (
                ui("cycles.minutes_seconds", minutes=minutes, seconds=seconds)
                if minutes
                else ui("cycles.seconds", seconds=seconds)
            )
            return body, detail
        return body, body
    return body, format_countdown(secs, "seconds")


_SORTIE_RARITY_EN = {"普通": "Common", "罕见": "Uncommon", "稀有": "Rare", "传说": "Legendary"}


def fmt_platform_footer(platform: str, extra: str = "") -> str:
    name = ui("platform.international") if platform in PLATFORM_DISPLAY else platform.upper()
    txt = ui("platform.footer", platform=name)
    if extra:
        txt += f" · {extra}"
    return txt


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

# 遗物槽位稀有度 / 纪元的英文写法（数据层给的是中文键）
_RARITY_EN = {"稀有": "Rare", "罕见": "Uncommon", "常见": "Common"}


def _rarity_display(rarity: str) -> str:
    english = _RARITY_EN.get(rarity, _SORTIE_RARITY_EN.get(rarity, rarity))
    if i18n.uses_tc_pack() and english in {"Common", "Uncommon", "Rare", "Legendary"}:
        return ui("relic.rarity_" + english.lower())
    return english if i18n.is_en() else rarity
