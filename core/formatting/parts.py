"""遗物部件和奖励。"""

from __future__ import annotations

from typing import Optional

from .. import i18n
from ..card_document import CardPage
from ..display_values import format_currency, tier_cn
from ..game_terms import language_term
from ..ui_messages import ui

from .common import _RARITY_EN, _rarity_display
from .prime import _REWARD_PREFIX, _ducat_value, _reward_price, ducat_span
from .relics import (
    _RELIC_TIER_ORDER,
    _fit_hints,
    _relic_sort_key,
    _tier_disp,
    _tier_key,
    relic_cn,
    relic_en_key,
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


def _piece_state_display(state: str) -> str:
    return ui("parts.state_" + state)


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
    from .. import drops as _drops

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
