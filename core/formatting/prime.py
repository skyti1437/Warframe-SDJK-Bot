"""Prime 宝库与轮换。"""

from __future__ import annotations

import re
from typing import Optional

from .. import drops, i18n
from ..card_document import CardPage
from ..game_terms import language_term
from ..ui_messages import ui
from ..worldstate.tiers import ERA_NAMES as _RELIC_TIER_EN2CN

from .bounty_pool import _pool_name_en
from .common import _in_en, _left, countdown, page_window
from .items import official_item_display
from .relics import _RELIC_CN_TIERS, _relic_sort_key, relic_cn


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
