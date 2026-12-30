"""整理赏金分组、对齐键值和独立计算行高。"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from .. import render as R, workshop
from .context import Card
from .measure import Grid, Measurements


@dataclass(frozen=True, slots=True)
class Body:
    rows: list[dict]
    tiers: list[tuple[dict, dict]]
    level_width: float
    deck: Any


def prepare(card: Card, stats: Measurements, grid: Grid, rows: list[dict]) -> Body:
    # —— 等级徽章统一宽度 ——
    # 徽章按「宽的那个」统一宽度，"75-80级 / 95-100级 / 115-120级" 三个才能
    # 左缘也齐（只右对齐的话左缘参差，玩家反馈「等级做的有些不美观」）。
    lv_box_w = (
        max(
            (R._tlen(card.measure, card.fonts.timer, r["level"]) for r in rows if r.get("level")),
            default=0.0,
        )
        + 34 * R.SS
    )

    tiers = _group_bounties(card, rows)
    bounty = getattr(card.renderer, "_bounty_mode", False)
    plain = card.renderer._plain_body
    if card.semantic and card.semantic.key_values:
        for row in rows:
            if not row.get("cont") and (value := card.semantic.key_values.get(row.get("li"))):
                lab, sep, val = value
                padding = card.semantic.key_value_image_padding.get(row["li"])
                if padding is None:
                    lab += sep
                row.update(kind="kv", kv=(lab, val), kv_padding=padding or "")
    R._classify_rows(rows, bounty=bounty, plain=plain)
    if card.news:
        for i, row in enumerate(rows):
            if row["kind"] == "normal" and row["text"].startswith("· ") and not row.get("cont"):
                row["news_title"] = True
                if i and rows[i - 1]["kind"] == "normal":
                    rows[i - 1]["_extra_h"] = 9

    frames = [(rows[start], rows[end]) for start, end in tiers]
    rows = _wrap_fields(card, grid, rows)
    deck = None
    if card.atlas:
        from ..lab_cards import Atlas

        design = Atlas
        from ..resources import current

        spec = current()
        if (
            spec.components["fissures"] == "routes"
            if spec
            else R._THEME["layout"] in ("void", "prism")
        ):
            from ..lab_cards.void import VoidDeck

            design = VoidDeck
        deck = design(
            card.renderer,
            card.fonts.family,
            grid.width,
            card.slug,
            card.accent,
            card.semantic,
            card.measure,
        )
        rows = deck.arrange(rows, stats.lines)
    return Body(rows, frames, lv_box_w, deck)


def _group_bounties(card: Card, rows: list[dict]) -> list[tuple[int, int]]:
    # 档位头 = 我们的 `bounty_head` 行（格式层 `_BOUNTY_HEAD_PREFIX` 的「▸」判定）；
    # 其后的「任务：/奖励」行归入同组，直到下一档位头、◆ 地区横幅或 ※ 注脚。
    tier_frames: list[tuple[int, int]] = []
    if getattr(card.renderer, "_bounty_mode", False) and not card.renderer._plain_body:
        _gi = None
        for _i, _r in enumerate(rows):
            if _r["kind"] == "bounty_head":
                if _gi is not None:
                    tier_frames.append((_gi, _i - 1))
                _gi = _i
                _r["_tier_head"] = True
            elif _gi is not None and _r["kind"] in ("section", "note", "tents"):
                tier_frames.append((_gi, _i - 1))
                _gi = None
        if _gi is not None:
            tier_frames.append((_gi, len(rows) - 1))
        # 组尾距：本组末行（组与组/组与注脚/卡尾之间留出框间空隙）；
        # 组前一行若是横幅或轮换行也加尾距，避免框顶贴住其文字。
        for _s, _e in tier_frames:
            rows[_e]["_tier_tail"] = R._TIER_TAIL + (10 if card.atlas else 0)
            if _s > 0 and "_tier_tail" not in rows[_s - 1]:
                rows[_s - 1]["_tier_tail"] = R._TIER_TAIL + (10 if card.atlas else 0)

    return tier_frames


def _wrap_fields(card: Card, grid: Grid, rows: list[dict]) -> list[dict]:
    kv_cols = {}
    _xk = grid.left + 4 * R.SS
    _xr = grid.right - 6 * R.SS
    kv_x_max = (_xr - _xk) * R._KEY_COL_SHARE
    for r in rows:
        if r.get("kv") and r["kv"][1]:
            group = r.get("kv_group")
            width = R._tlen(card.measure, card.fonts.key, r["kv"][0] + r.get("kv_padding", "："))
            if card.english or group is not None or width <= 300 * R.SS:
                kv_cols[group] = max(kv_cols.get(group, 0), width)

    _new = []
    for r in rows:
        if r["kind"] == "section":
            heading = r["text"].removeprefix("◆").strip()
            if card.calendar:
                parts = heading.split("　", 2)
                if len(parts) == 3 and parts[0].isdigit():
                    heading = f"⟦k⟧{parts[0]}　{parts[1]}⟦/k⟧　{parts[2]}"
            if card.semantic and (timer := card.semantic.section_timers.get(r.get("li"))):
                heading = heading.removesuffix(timer).rstrip() + "　" + timer
            parts = card.renderer._wrap_cached(
                heading, card.fonts.section, grid.section_w - 3, strict=True
            )
            for j, part in enumerate(parts):
                row = r if j == 0 else dict(r, cont=True, _tier_tail=0)
                row.update(text=part, section_last=j == len(parts) - 1)
                _new.append(row)
            if len(parts) > 1 and r.get("_tier_tail"):
                _new[-1]["_tier_tail"] = r.pop("_tier_tail")
        elif r.get("kv") and r["kv"][1]:
            lab, val = r["kv"]
            lw = R._tlen(card.measure, card.fonts.key, lab + r.get("kv_padding", "："))
            kv_col = kv_cols.get(r.get("kv_group"), 0)
            xv_rel = min(kv_x_max, kv_col + 18 * R.SS if lw <= kv_col else lw + 10 * R.SS)
            r["kv_x"] = xv_rel
            labels = card.renderer._wrap_cached(
                lab,
                card.fonts.key,
                xv_rel / R.SS - 10,
                strict=True,
                trim_edges=r.get("kv_padding") != "",
            )
            budget = int((_xr - _xk - xv_rel) / R.SS)
            if r.get("timer"):
                budget -= int(R._tlen(card.measure, card.fonts.timer, r["timer"]) / R.SS) + 40
            if (
                "[" in val and "]" in val
            ):  # 芯片底框外扩（同普通行的 -64 口径），防「]」被折到下一行
                budget -= 64
            # 「a｜b｜c」值优先在「｜」处折行，免得「稀有度稀有」「回收金属」被劈开
            segs = card.renderer._wrap_kv_value(
                val, card.fonts.body, budget - 4, card.measure, strict="kv_group" in r
            )
            for j, pair in enumerate(zip_longest(labels, segs, fillvalue="")):
                row = r if j == 0 else dict(r, cont=True, timer="", level="", icon=False)
                row["kv"] = pair
                _new.append(row)
        elif r.get("kv"):
            lab, _ = r["kv"]
            parts = card.renderer._wrap_cached(
                lab,
                card.fonts.key,
                (_xr - _xk) / R.SS - 3,
                strict=True,
                trim_edges=r.get("kv_padding") != "",
            )
            r["kv"] = (parts[0], "")
            _new.append(r)
            for part in parts[1:]:
                _new.append(dict(r, kv=(part, ""), cont=True, timer="", level=""))
        else:
            _new.append(r)

    return _new


@dataclass(frozen=True, slots=True)
class Layout:
    # A placement contains the row, offset, text height, full height and panel index.
    placements: list[tuple[dict, int, int, int, int]]
    blocks: list
    height: int


def arrange(rows: list[dict], *, bounty: bool, atlas: bool) -> Layout:
    """按连续内容合并面板。高度使用最终像素，只有绘制阶段才做超采样。"""
    _dense = workshop.current().compression(len(rows))
    RH = {
        "normal": R.RH_ROW - _dense,
        "numbered": R.RH_ROW + 2,
        "bounty_head": R.RH_ROW,
        "kv": R.RH_ROW + 4,
        "section": R.RH_SEC,
        "note": R.RH_NOTE,
        "tents": 0,
        "chart": 0,
    }

    def _base_h(r):
        if r["kind"] == "mod":
            return r["height"]
        if atlas:
            if r["kind"] == "atlas":
                return r["height"]
            if r["kind"] == "section":
                return 65 - _dense
            if r["kind"] == "bounty_head":
                return R.RH_ROW + 12
            if r["kind"] == "note":
                return R.RH_NOTE + 2
            if r["kind"] == "normal" and not r.get("cont") and not bounty:
                return R.RH_ROW + 8 - _dense
        if r["kind"] == "note":
            return R.RH_NOTE
        if r.get("cont"):
            return R.RH_CONT - _dense // 2
        if r["kind"] == "section":
            return R.RH_SEC - _dense
        return RH[r["kind"]]

    PADB, GAP = workshop.current().gaps
    layout = []  # (row, y, h_text, h_total, block_idx)
    blocks = []  # [kind, y0, y1]
    yy = 0
    cur = None

    def _close():
        nonlocal yy, cur
        if cur is not None:
            yy += PADB
            cur[2] = yy
            blocks.append(cur)
            yy += GAP
            cur = None

    for r in rows:
        k = r["kind"]
        bh = _base_h(r)
        tot = bh + r.get("_tier_tail", 0) + r.get("_extra_h", 0)
        if k in {"section", "atlas", "mod"}:
            _close()
            layout.append((r, yy, bh, tot, -1))
            yy += tot
            continue
        want = "body"
        if k == "note":
            want = "warn" if r.get("warn") else "note"
        if bounty and k != "note":
            want = "none"
        if cur is None or cur[0] != want:
            _close()
            cur = [want, yy, 0]
            yy += PADB
        layout.append((r, yy, bh, tot, len(blocks)))
        yy += tot
    _close()

    return Layout(layout, blocks, max(0, yy - GAP))
