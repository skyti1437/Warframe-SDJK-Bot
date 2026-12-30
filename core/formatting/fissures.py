"""裂隙筛选结果与所属派系。"""

from __future__ import annotations

from typing import Iterable

from .. import de_worldstate, display_time, i18n
from ..card_document import CardPage, MAX_BODY_LINES, DisplayRows
from ..de_worldstate import faction_name
from ..display_values import tier_cn
from ..ui_messages import ui
from ..worldstate.tiers import ERA_ORDER as _TIER_ORDER

from .common import _left, countdown, fissure_mission_name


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
    raw = f.get("enemy")
    raw = raw.strip() if isinstance(raw, str) else ""
    if raw in _FACTION_HIDE or de_worldstate._NODE_KEY_RE.fullmatch(raw):
        return ""
    if raw.casefold() == "crossfire":
        return faction_name(raw)
    if i18n.uses_tc_pack():
        code = f.get("factionCode")
        return faction_name(code if isinstance(code, str) and code else raw)
    if i18n.is_en():
        return "Infested" if raw == "Infestation" else raw
    return _FACTION_ZH.get(raw, raw)


def mission_place(row: dict) -> tuple[str, str]:
    """从节点词条分别取名称和星区。无法拆分时保留上游提供的全名。"""
    from ..worldstate import nodes

    key = row.get("nodeKey")
    label = str(row.get("node") or "")
    if isinstance(key, str) and key:
        if i18n.is_en():
            name, system = nodes._localized_node_parts(key)
        else:
            detail = nodes.nodes_zh().get(key) or {}
            name, system = detail.get("name"), detail.get("system")
        if name and system:
            return name, system
    return label, str(row.get("planet") or row.get("system") or "")


def mission_fields(row: dict) -> dict:
    """裂隙行同时供快照和指令使用，保留派系与实际到期时刻。"""
    name, planet = mission_place(row)
    return dict(
        node=name or "—",
        planet=planet or "—",
        faction=_fissure_faction(row) or "—",
        mission=fissure_mission_name(row) or "—",
        era=tier_cn(row.get("tier") or "?"),
        tags=" · ".join(
            filter(
                None,
                (
                    ui("fissure.hard_tag") if row.get("isHard") else "",
                    ui("fissure.storm_tag") if row.get("isStorm") else "",
                ),
            )
        ),
        hard=bool(row.get("isHard")),
        storm=bool(row.get("isStorm")),
        expires_at=de_worldstate._ms(row["expiry"]),
        remaining=countdown(row["expiry"]),
    )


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
    now_ms = int(display_time.utc_now().timestamp() * 1000)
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
    next_label = ui("fissure.next")
    next_value = f"{nxt.get('node') or '?'} {'' if nxt_mt == '?' else nxt_mt}{S}" + _left(
        countdown(nxt["expiry"])
    )
    card.kv(lines, next_label, next_value, sep, image_padding=image_padding)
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
    display = DisplayRows("fissures")
    if total <= 256:
        display.summary = summ
        display.intro.append(next_label + sep + next_value)
        for index, row in enumerate(act if all_rows else chunk):
            display.items.append(
                dict(key=str(row.get("id") or f"f-{index}"), **mission_fields(row))
            )
    lines.extend(notes)
    return (head, display.attach(lines))
