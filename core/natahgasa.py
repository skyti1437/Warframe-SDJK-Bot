"""Offline parsing, comparison and bundle quantities for Natahgasa's weekly shop."""

from __future__ import annotations

import re

from .rotation_snapshots import _parse_natahgasa_updated, natahgasa_items_ok


def revision_id(snap: dict) -> int | None:
    """发布源保存的 Wiki 修订号。旧格式没有该字段，仍可按观测日期判定。"""
    text = str(snap.get("source") or "")
    match = re.search(
        r"https://wiki\.warframe\.com/w/Natahgasa\?oldid=([1-9]\d{0,14})(?:[）)]|$)", text
    )
    return int(match[1]) if match else None


def _quantity(raw: str) -> int | None:
    """Positive numbers from the English wiki, optionally comma-separated."""
    if not re.fullmatch(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})", raw.strip()):
        return None
    return int(raw.replace(",", "")) or None


def _bundle(display: str, base: str) -> tuple[int | None, int | None] | None:
    # "3 Day Affinity Booster" is the product name. A leading multiplier
    # counts packages, while a number before Kuva is the content of one.
    count = quantity = None
    rest = display
    match = re.fullmatch(r"([\d,]+)\s*[xX×]\s*(.*)", display)
    if match:
        count = _quantity(match[1])
        rest = match[2].strip()
        if not count or not rest:
            return None
    if rest.casefold() != base.casefold():
        qty = re.fullmatch(r"([\d,]+)\s+(.+)", rest)
        if qty and qty[2].strip().casefold() == base.casefold():
            quantity = _quantity(qty[1])
            if not quantity:
                return None
        elif count is not None:
            return None
    return count, quantity


def offer_label(name: str, row: dict) -> str:
    """Show the supplied amounts without inferring per-account ownership or limits."""
    count, qty = row.get("badge_count"), row.get("pack_qty")
    if type(qty) is int and qty > 0:
        name = f"{name} ×{qty:,}"
    if type(count) is int and count > 0 and name:
        return f"{count} × {name}"
    return name


def parse_natahgasa_wares(raw: str, now=None) -> dict:
    """解析英文 Wiki《Natahgasa》页当期 ``Wares`` 区块。

    只取 ``{{PrettyCollapsible|Wares}}`` … ``{{PrettyCollapsible/End}}``（或 ``===Wares===``）
    内的 ``{{OfferingsBox|...}}``，绝不混入 ``Previously-Offered Wares``。
    强制解析货单本身的更新日期（如 ``;Weekly Rotation - Updated December, 21st``）；
    ``{{Countdown|...}}`` 为 2015 年起 7 天循环倒计时，**不作为本周已更新依据**。
    任意条目缺失材料/价格或金额非正整数即判解析失败，返回空 dict。
    """
    import html as _html

    text = _html.unescape(raw or "")
    # 仅截取当期 Wares 区块，排除 Previously-Offered Wares
    block_match = re.search(
        r"\{\{\s*PrettyCollapsible\s*\|\s*Wares\s*\}\}(.*?)\{\{\s*PrettyCollapsible/End\s*\}\}",
        text,
        flags=re.S | re.I,
    )
    if not block_match:
        sec_match = re.search(
            r"===\s*Wares\s*===(.*?)(?:===\s*|\{\{\s*PrettyCollapsible\s*\|\s*Previously|\Z)",
            text,
            flags=re.S | re.I,
        )
        if not sec_match:
            return {}
        block = sec_match.group(1)
    else:
        block = block_match.group(1)

    # 提取货单更新日期（忽略 {{Countdown|...}}）
    block_no_countdown = re.sub(r"\{\{\s*Countdown\b.*?\}\}", "", block, flags=re.S | re.I)
    upd_match = re.search(
        r"(?:Weekly\s+Rotation\s*[-–—]\s*)?Updated\s+([^\n<{}]+)",
        block_no_countdown,
        flags=re.I,
    )
    if not upd_match:
        return {}
    updated_label = upd_match.group(1).strip().rstrip(".")
    updated_dt = _parse_natahgasa_updated(updated_label, now=now)
    if updated_dt is None:
        return {}

    items: list[dict] = []
    for box in re.finditer(r"\{\{\s*OfferingsBox\s*\|(.*?)\}\}", block, flags=re.S | re.I):
        parts = [p.strip() for p in box.group(1).split("|")]
        pos: list[str] = []
        named: dict[str, str] = {}
        for p in parts:
            if "=" in p:
                k, v = p.split("=", 1)
                key = k.strip().lower()
                if re.match(r"^(currency|cost)[0-9]", key):
                    if key in named or not re.fullmatch(
                        r"(?:currency|cost)(?:[2-9]|[1-9][0-9])", key
                    ):
                        return {}
                named[key] = v.strip()
            else:
                pos.append(p)
        if len(pos) < 5:
            return {}
        base_en = pos[1]
        display = pos[2] or base_en
        if not base_en:
            return {}

        amounts = _bundle(display, base_en)
        if amounts is None:
            return {}
        badge_count, pack_qty = amounts

        # 解析所有材料及消耗（positional currency1/cost1 + named currency2/cost2 ...）
        raw_costs: list[tuple[str, str]] = [(pos[3], pos[4])]
        cost_indices = sorted(
            {
                int(m.group(1))
                for k in named
                if (m := re.fullmatch(r"(?:currency|cost)([0-9]{1,2})", k)) and int(m.group(1)) >= 2
            }
        )
        for idx in cost_indices:
            c_name = named.get(f"currency{idx}", "")
            c_qty = named.get(f"cost{idx}", "")
            if not c_name or not c_qty:
                return {}
            raw_costs.append((c_name, c_qty))

        costs: list[dict] = []
        for c_name, c_qty_raw in raw_costs:
            c_qty = _quantity(c_qty_raw)
            if not c_name or not c_qty:
                return {}
            costs.append({"en": c_name, "qty": c_qty})

        items.append(
            {
                "en": base_en,
                "display": display,
                "pack_qty": pack_qty,
                "badge_count": badge_count,
                "weekly_limit": None,
                "personal_remaining": None,
                "costs": costs,
            }
        )

    if not items:
        return {}
    return {
        "observed": updated_dt.strftime("%Y-%m-%d"),
        "updated_label": updated_label,
        "items": items,
    }


def wares_values(items) -> list:
    """娜塔喀萨货单业务指纹：用于识别跨周是否真有货单或材料变化。"""
    if not natahgasa_items_ok(items)[0]:
        return []

    # 只比较已验证的整型数量。缺值用 -1 保持同名商品可排序。
    def name(row):
        return str(row.get("en") or row["name"])

    fields = ("pack_qty", "badge_count", "weekly_limit", "personal_remaining")
    return sorted(
        (
            name(item),
            tuple(item[k] if item.get(k) is not None else -1 for k in fields),
            tuple(sorted((name(c), c["qty"]) for c in item["costs"])),
        )
        for item in items
    )


def correction_conflict(previous: dict, proposed: dict) -> str:
    """双方均为已校验的同周货单。保护已发布的完整修订，不接受局部页面。"""
    before, after = revision_id(previous), revision_id(proposed)
    if before and (not after or after < before):
        return "比本地修订旧或缺少修订号"
    if (
        before
        and after == before
        and wares_values(previous["items"]) != wares_values(proposed["items"])
    ):
        return "同一修订包含冲突价格"

    def groups(rows):
        counts: dict[str, list[int]] = {}
        for row in rows:
            counts.setdefault(row.get("en") or row["name"], []).append(len(row["costs"]))
        return {name: sorted(lengths, reverse=True) for name, lengths in counts.items()}

    if before:
        actual = groups(proposed["items"])
        for name, wanted in groups(previous["items"]).items():
            got = actual.get(name, [])
            if len(got) < len(wanted) or any(a < b for a, b in zip(got, wanted)):
                return "同周更正缺少已知商品或价格"
    return ""
