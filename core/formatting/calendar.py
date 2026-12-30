"""1999 年历与奖励。"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Optional

from .. import i18n
from ..game_terms import language_term
from ..ui_messages import ui
from ..card_document import DisplayRows

from .common import _HAS_CJK, _left, countdown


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
    display = DisplayRows("calendar", intro=list(lines))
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
        date_text = f"{shown}　{date_label}　{label}"
        lines.append(f"◆ {date_text}")
        for e in events:
            name = _cal_name(e.get("name", "?"))
            kind = e.get("type")
            detail = (
                _cal_objective(e)
                if kind == "CHALLENGE"
                else (e.get("desc") or "").strip()
                if kind == "UPGRADE"
                else ""
            )
            display.items.append(dict(date=date_text, name=name, details=detail or ""))
            lines.append(f"· {name}　{detail}" if detail else f"· {name}")
    end = len(lines)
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
    display.notes = lines[end:]
    return (title, display.attach(lines) if display.items else lines)
