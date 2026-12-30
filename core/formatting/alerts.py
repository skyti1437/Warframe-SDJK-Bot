"""警报、入侵、午夜电波与新闻。"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from .. import de_worldstate, i18n
from ..card_document import CardPage, DisplayRows
from ..de_worldstate import faction_name
from ..display_values import format_currency
from ..game_terms import game_label
from ..ui_messages import ui

from .common import _left, countdown, mission_cn, page_window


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
    display = DisplayRows("alerts")
    for desc, node, mt, lv, items, exp in recs:
        cells = ([desc] if not same_desc else []) + [node, mt, lv, items]
        remaining = _left(countdown(exp))
        lines.append("· " + S.join(cells) + S + remaining)
        display.items.append(
            dict(
                description=desc, node=node, mission=mt, level=lv, reward=items, remaining=remaining
            )
        )
    return (title, display.with_context(lines, 2, len(lines)))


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
    display = DisplayRows("invasions")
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
        matchup = lines[-1].removeprefix("◆ ")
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
        progress = lines[-1].removeprefix("· ") if at_pct is not None else ""
        reward_start = len(lines)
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
        display.items.append(
            dict(
                matchup=matchup,
                progress=progress,
                reward="  /  ".join(s.removeprefix("· ") for s in lines[reward_start:]),
            )
        )
    end = len(lines)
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
    return (title, display.with_context(lines, 1, end))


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
    display = DisplayRows("nightwave", intro=list(lines))
    for group, tag in ((daily, ui("nightwave.daily")), (weekly, ui("nightwave.weekly"))):
        if not group:
            continue
        lines.append(ui("nightwave.challenge_count", tag=f"{tag}", count=f"{len(group)}"))
        section = lines[-1].removeprefix("◆ ")
        for ch in group[:8]:
            ch_title = ch.get("title", "") or ui("nightwave.challenge", tag=f"{tag}")
            standing = ch.get("standing")
            st = ui("nightwave.standing", standing=f"{standing}") if standing else ""
            elite = ui("nightwave.elite") if ch.get("isElite") else ""
            remaining = _left(countdown(ch.get("expiry", "")))
            lines.append(f"· {ch_title}{S}{st}{S}{elite}{S}" + remaining)
            desc = _nw_desc(ch.get("desc") or "", ch.get("required"))
            display.items.append(
                dict(
                    section=section,
                    name=ch_title,
                    standing=st,
                    tags=elite,
                    remaining=remaining,
                    description=desc,
                )
            )
            if desc:
                lines.append(f"{S}{desc}")
        if len(group) > 8:
            notes.append(ui("nightwave.more", tag=f"{tag}", value_2=f"{len(group) - 8}"))
    if not daily and not weekly:
        lines.append(ui("nightwave.empty"))
    lines += notes
    lines.append(ui("nightwave.standing_note"))
    display.notes = [*notes, lines[-1]]
    return (title, display.attach(lines) if display.items else lines)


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
    display = DisplayRows("news", intro=lines[:1])
    for n in picked:
        msg = (n.get("message") or "").strip()
        link = _clean_url(n.get("link", ""))
        tag = "" if not n.get("community") else ui("news.community")
        language_note = ""
        lines.append(f"· ⟦w⟧{tag}{msg}⟦/w⟧")
        if i18n.uses_tc_pack():
            language = n.get("message_language") or "unknown"
            if language != "tc":
                language_note = _source_language_line(language)
                lines.append(language_note)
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
        address = re.sub(r"^https?://", "", link) if link else ""
        if link:
            lines.append(f"　⟦u⟧{address}⟦/u⟧")
        display.items.append(dict(name=tag + msg, language=language_note.strip(), link=address))
    return (title, display.attach(lines))
