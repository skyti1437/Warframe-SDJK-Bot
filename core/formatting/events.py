"""虚空风暴、活动、氏族与促销。"""

from __future__ import annotations

from typing import Iterable

from .. import i18n
from ..card_document import CardPage, DisplayRows
from ..display_values import tier_cn
from ..ui_messages import ui
from ..worldstate.tiers import STORM_TIERS, ERA_ORDER as _TIER_ORDER

from .alerts import _source_language_line
from .common import _HAS_CJK, _left, countdown, fissure_mission_name, page_window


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
    display = DisplayRows("voidstorms")
    for tier in sorted(
        groups,
        key=lambda t: _TIER_ORDER.get(STORM_TIERS.get(t, t), 99),
    ):
        cn = tier_cn(STORM_TIERS.get(tier, tier))
        for s in groups[tier]:
            node = s.get("nodeCn") or "?"
            mt = fissure_mission_name(dict(s, isStorm=True)) or "?"
            # ★ 2026-10-11：渲染时按 expiry **现算**（旧写法用解析时算好的 timeLeft 字符串，
            #   缓存 N 分钟后卡面仍是解析那一刻的剩余；格式也与全卡「X小时X分」不统一）
            left = (
                countdown(s.get("expiry") or "") if s.get("expiry") else (s.get("timeLeft") or "?")
            )
            # 第二步改版：纪元走芯片列，不再按 T1..T4 分四个小区块（每块 2～4 行、各自一套列宽）
            display.items.append(dict(era=cn, node=node, mission=mt, remaining=_left(left)))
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
    return (title, display.with_context(lines, len(lines) - len(rows) - 3, -1))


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

    display = DisplayRows("events", intro=list(lines))
    for e in events:
        lines.append(f"◆ {e.get('name')}")
        start = len(lines)
        source_note(e, "name")
        name = " · ".join([str(e.get("name")), *[s.strip() for s in lines[start:]]])
        if e.get("node"):
            lines.append(ui("events.location", value_1=f"{e['node']}"))
        if e.get("ended"):
            lines.append(ui("events.grace_period"))
        else:
            # ★ 2026-10-11：按 expiry 现算（旧：解析时的 timeLeft「254h 56m」）
            left = countdown(e.get("expiry") or "") if e.get("expiry") else e.get("timeLeft")
            lines.append(ui("events.time_limit") + _left(str(left)))
        remaining = lines[-1].removeprefix("· ")
        step = len(lines)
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
        progress = lines[-1].removeprefix("· ") if len(lines) > step else ""
        step = len(lines)
        if e.get("desc") and (i18n.is_en() or _HAS_CJK.search(e["desc"])):
            lines.append(ui("events.info") + f"{e['desc']}")
            source_note(e, "desc")
        description = " · ".join(s.removeprefix("· ").strip() for s in lines[step:])
        if e.get("rewards"):
            lines.append(ui("events.rewards") + ui("common.list_separator").join(e["rewards"][:8]))
        display.items.append(
            dict(
                name=name,
                node=str(e.get("node") or ""),
                remaining=remaining,
                progress=progress,
                description=description,
                reward=ui("common.list_separator").join((e.get("rewards") or [])[:8]),
            )
        )
    return (ui("events.active_title"), display.attach(lines))


# 武形秘仪（Conclave）声望来源（wiki.warframe.com/w/Conclave）：
#   每周三项（赢得 6 场 / 完成 20 场 / 完成 10 项每日挑战）全部完成 -> 50,000 声望
#   + 10 个稀有资源 + 一个架式 MOD + 100,000 现金（Teshin 站内信）
#   每日挑战最多 8 项（每个模式 2 项），单项目 500 / 1,500 / 3,000 声望，
#   带「Focused」前缀的高级挑战为 6,000 声望
PVP_STANDING_NOTE = (
    "※ 声望：每周三项全完成得 50,000（另附站内信奖励）；"
    "每日挑战 500/1,500/3,000 声望，高级挑战 6,000"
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
    display = DisplayRows("conclave")
    for c in challenges:
        if c.get("cat") != cur:
            cur = c.get("cat")
            lines.append(ui("conclave.section", v1=cur))
            lines.append(ui("conclave.columns"))
        val = f" ×{c['value']}" if c.get("value") else ""
        display.items.append(
            dict(
                section=str(cur or "—"),
                mode=str(c.get("mode")).replace("　", " "),
                objective=f"{c.get('text')}{val}",
            )
        )
        lines.append(f"· {str(c.get('mode')).replace('　', ' ')}　{c.get('text')}{val}")
    lines.append(ui("conclave.standing_note"))
    return (ui("conclave.title"), display.with_context(lines, 0, -1))


def fmt_clan_rewards(rewards: Iterable[dict]) -> tuple[str, list[str]]:
    """每周氏族组队奖励。"""
    rewards = list(rewards or [])
    if not rewards:
        return (
            ui("clan.empty_title"),
            [ui("clan.empty")],
        )
    lines = []
    display = DisplayRows("clanrewards")
    for w in rewards:
        lines.append(ui("clan.week", region=f"{w.get('region')}", week=f"{w.get('week')}"))
        region = lines[-1].removeprefix("◆ ").strip()
        lines.append(ui("clan.columns"))
        for r in w.get("rewards") or []:
            cnt = f" ×{r['count']}" if r.get("count") else ""
            display.items.append(
                dict(
                    section=region,
                    points=str(r.get("points")),
                    reward=str(r.get("name")).replace("　", " ") + cnt,
                )
            )
            lines.append(
                ui(
                    "clan.reward",
                    points=f"{r.get('points')}",
                    value_2=str(r.get("name")).replace("　", " "),
                    cnt=f"{cnt}",
                )
            )
    end = len(lines)
    if any(w.get("next_unavailable") for w in rewards):
        lines.append(ui("clan.community_source"))
    return (
        ui("clan.weekly_title"),
        display.with_context(lines, 0, end) if all(w.get("rewards") for w in rewards) else lines,
    )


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
