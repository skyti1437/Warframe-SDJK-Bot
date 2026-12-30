"""行情图的价格折线、成交量和时间轴共用横坐标。颜色在绘制时读取当前主题。"""

from __future__ import annotations

import math

from ..layout_rules import chart_bounds
from .. import render as R
from ..render import chart_volume_label, SS, ui

VOLUME_H = 96
AXIS_GAP = 12


def chart_height(chart: dict) -> int:
    """Old cards without aligned volumes keep their original geometry."""
    return R.CHART_H + (VOLUME_H + AXIS_GAP if chart.get("volumes") else 0)


def _draw_volumes(d, counts, x, top, base, font):
    peak = max((v for v in counts if v is not None), default=0)
    left, right = x(0), x(len(counts) - 1)
    color = R._mix(R.PANEL_ALT, R.CYAN, 0.83)
    width = min(18 * SS, (x(1) - left) * 0.70)
    label_x = left - 12 * SS
    d.text(
        (label_x, (top + base) / 2),
        chart_volume_label(),
        font=font,
        anchor="rm",
        fill=R.INK_DIM,
    )
    d.text((label_x, base), "0", font=font, anchor="rm", fill=R.INK_DIM)
    d.line([(left, base), (right, base)], fill=R.PANEL_LINE, width=SS)
    if peak:
        d.line([(left, top), (right, top)], fill=R.PANEL_LINE, width=SS)
        peak_label = str(peak) if peak < 100000 else f"{peak:.1g}"
        d.text((label_x, top), peak_label, font=font, anchor="rm", fill=R.INK_DIM)
    for i, count in enumerate(counts):
        if count is None:
            continue
        cx = x(i)
        start, end = cx - width / 2, cx + width / 2
        if count == 0:
            d.line([(start, base), (end, base)], fill=color, width=2 * SS)
            continue
        height = max(SS, (base - top) * count / peak)
        d.rounded_rectangle(
            (start, base - height, end, base), radius=min(2 * SS, height / 3, width / 3), fill=color
        )


def _chart_label_rect(
    d,
    cx: float,
    cy: float,
    lines: list[str],
    font,
    side: str,
    box: tuple[float, float, float, float],
) -> tuple[float, float, float, float] | None:
    """算关键点标注小片的外接框 —— **纯几何、不落笔**；放不下返回 None。

    ``side`` = ``"up"`` / ``"down"``：放在关键点的上方还是下方。横向不按锚点放，
    先按「点上方居中」定位再整体收进画区（``box``）—— 序列末点贴着右缘时，
    任何右锚标注都会越界（2026-10-23 实测：48h 图的「最新」标注因此消失）。

    ★ 必须与落笔分离：调用方要拿框先去重（撞上已放的标注就翻面重算）。
    先画后判会在画布上留下被否决的残片（同日实测：48h 图出现两个「最新」小片）。
    """
    lh = font.size + 4 * SS
    th = lh * len(lines) + 2 * 4 * SS
    tw = max((d.textlength(s, font=font) for s in lines), default=0.0)
    w = tw + 2 * 8 * SS
    if w > box[2] - box[0]:
        return None
    bx = min(max(cx - w / 2, box[0]), box[2] - w)
    if side == "up":
        by = cy - R.CHART_DOT_R * SS - 5 * SS - th
    else:
        by = cy + R.CHART_DOT_R * SS + 5 * SS
    rect = (bx, by, bx + w, by + th)
    if rect[1] < box[1] or rect[3] > box[3]:
        return None
    return rect


def _draw_chart_label(img, d, rect, lines: list[str], font) -> None:
    """把已定好位的标注小片画出来：底色小片 + 居中两行（数值行 / 时间行）。

    底色用面板底色 —— 折线与网格穿字而过时读不清（维护者 2026-10-23 的原始诉求），
    压一层底再写字。
    """
    R._translucent_fill(img, rect, R.PANEL_BG, 0.86, 6 * SS)
    d.rectangle(list(rect), outline=R.PANEL_LINE, width=max(1, SS // 2))
    lh = font.size + 4 * SS
    cy = rect[1] + 4 * SS + lh / 2
    for i, s in enumerate(lines):
        d.text(((rect[0] + rect[2]) / 2, cy + i * lh), s, font=font, fill=R.INK, anchor="mm")


def draw_chart(
    img,
    d,
    chart: dict,
    x0: float,
    x1: float,
    y: float,
    h: float,
    accent,
    label_font,
    title_font,
) -> None:
    """价格趋势折线图（§CHART 行）：坐标轴 + 网格 + 折线 + 最高/最低/最新标注。

    坐标：``x0/x1`` 是横向可用区（光栅像素），``y`` 是行顶、``h`` 是行高。
    画法固定四层：底板 → 网格与刻度 → 折线 → 三个关键点标注。配色全部取
    主题槽位（底板 R.PANEL_ALT、网格 R.PANEL_LINE、刻度 R.INK_DIM、折线 accent），
    所以**亮暗主题都成立**（主题改的是这些槽位本身，不是写死的颜色）。
    无效中位价处实线断开，成交量独立绘制。两个图使用相同的首尾与时间刻度。
    """
    vals: list[float | None] = chart.get("values") or []
    labs: list[str] = chart.get("labels") or []
    unit = chart.get("unit") or ""
    n = len(vals)
    px0 = x0 + R.CHART_PAD_L * SS
    px1 = x1 - R.CHART_PAD_R * SS
    py0 = y + R.CHART_PAD_T * SS
    volumes = chart.get("volumes")
    baseline = y + h - (R.CHART_PAD_B + (AXIS_GAP if volumes else 0)) * SS
    py1 = baseline - (VOLUME_H * SS if volumes else 0)
    if n < 2 or px1 - px0 < 60 * SS or py1 - py0 < 40 * SS:
        return
    plot = (px0, py0, px1, py1)
    # —— 底板：整行一块圆角板，折线不会「浮」在背景图上 ——
    R._translucent_fill(img, (x0, y + 2 * SS, x1, y + h - 2 * SS), R.PANEL_ALT, 1.0, 10 * SS)
    d.rounded_rectangle(
        (x0, y + 2 * SS, x1, y + h - 2 * SS), radius=10 * SS, outline=R.PANEL_LINE, width=SS
    )
    # —— 标题带（超宽截断：标题来自机器行字段，长度不受本函数控制）——
    ttl = chart.get("title") or ""
    if unit:
        ttl = f"{ttl}（{unit}）"
    if ttl:
        ttl = R._fit_title(d, title_font, ttl, (x1 - 14 * SS) - (x0 + 14 * SS))
        d.text((x0 + 14 * SS, y + 5 * SS), ttl, font=title_font, fill=R.INK_DIM)
    # —— 纵轴值域：上下各留 8% 余量，全等序列也要有高度（否则除零）——
    lo, hi = chart_bounds(vals)

    def _xv(i: int) -> float:
        return px0 + (px1 - px0) * i / (n - 1)

    def _yv(v: float) -> float:
        return py1 - (py1 - py0) * (v - lo) / (hi - lo)

    # —— 网格 + 纵轴刻度（含顶/底）——
    for gi in range(R.CHART_AXIS_LINES):
        t = gi / (R.CHART_AXIS_LINES - 1)
        gy = py1 - (py1 - py0) * t
        d.line([(px0, gy), (px1, gy)], fill=R.PANEL_LINE, width=max(1, SS // 2))
        # 刻度标签纵向收进画区：顶/底那条网格线的标签居中画会探进标题带
        # 与横轴标签带（2026-10-23 实测「48h 中位走势」被 270p 压住）。
        _lh = label_font.size
        ly = min(max(gy, py0 + _lh / 2), py1 - _lh / 2)
        d.text(
            (px0 - 12 * SS, ly),
            f"{R._fmt_num(lo + (hi - lo) * t)}{unit}",
            font=label_font,
            fill=R.INK_DIM,
            anchor="rm",
        )
    if volumes:
        _draw_volumes(d, volumes, _xv, py1 + 22 * SS, baseline, label_font)
    # —— 横轴刻度：首/中/尾三点，避免 48 个小时标签糊成一片 ——
    # 首点左对齐、末点右对齐：居中画会有一半探进左侧价格沟里（与底部的
    # 纵轴刻度标签叠在一起）。
    for ti in sorted({0, n // 2, n - 1}):
        lab = labs[ti] if ti < len(labs) else ""
        if not lab:
            continue
        d.text(
            (_xv(ti), baseline + 6 * SS),
            lab,
            font=label_font,
            fill=R.INK_FAINT,
            anchor="la" if ti == 0 else ("ra" if ti == n - 1 else "ma"),
        )
    # 实线只连接连续成交点。缺口用浅色虚线示意跨度，两端标出实际观测。
    prev = None
    for i, v in enumerate(vals):
        if v is None:
            continue
        pt = (_xv(i), _yv(v))
        if prev is not None:
            index, start = prev
            if index == i - 1:
                d.line([start, pt], fill=accent, width=R.CHART_LINE_W * SS, joint="curve")
            else:
                dx, dy = pt[0] - start[0], pt[1] - start[1]
                count = max(2, round(math.hypot(dx, dy) / (10 * SS)))
                for j in range(count):
                    d.line(
                        [
                            (start[0] + dx * k / count, start[1] + dy * k / count)
                            for k in (j, j + 0.45)
                        ],
                        fill=R.INK_FAINT,
                        width=max(1, SS * 2),
                    )
                for x, y0 in (start, pt):
                    r = 3 * SS
                    d.ellipse((x - r, y0 - r, x + r, y0 + r), fill=accent)
        prev = i, pt
    # —— 三个关键点：最高 / 最低 / 最新，各自标数值 + 时间 ——
    idx = [i for i, v in enumerate(vals) if v is not None]
    hi_i = max(idx, key=lambda i: vals[i])
    lo_i = min(idx, key=lambda i: vals[i])
    last_i = idx[-1]
    # 同一索引可能身兼数职：单调上升的序列上「最高」就是「最新」，全程持平的序列
    # 「最高」就是「最低」。合成一条标注 —— 拆成两条会抢同一位置，去重逻辑只留先放的
    # 那条，用户就看不到「最新」了（2026-10-23 实测）。
    roles: dict[int, list[str]] = {}
    for _tag, _i in (("hi", hi_i), ("lo", lo_i), ("last", last_i)):
        roles.setdefault(_i, []).append(_tag)
    marks = []
    for _i, _tags in roles.items():  # dict 保序 = 最高 → 最低 → 最新（先放的占好位置）
        if "lo" in _tags and "hi" not in _tags:
            _col, _side = R.RED, ("down", "up")
        elif "hi" in _tags:
            _col, _side = R.GREEN, ("up", "down")
        else:
            _col, _side = R.GOLD_BRIGHT, ("up", "down")
        _names = {"hi": ui("chart.high"), "lo": ui("chart.low"), "last": ui("chart.latest")}
        marks.append((_i, _col, "·".join(_names[_t] for _t in _tags), _side))
    placed: list[tuple[float, float, float, float]] = []
    for mi, mcol, mtag, sides in marks:
        mv = vals[mi]
        cx, cy = _xv(mi), _yv(mv)
        d.ellipse(
            [
                cx - R.CHART_DOT_R * SS,
                cy - R.CHART_DOT_R * SS,
                cx + R.CHART_DOT_R * SS,
                cy + R.CHART_DOT_R * SS,
            ],
            fill=mcol,
            outline=R.PANEL_BG,
            width=SS,
        )
        lab = labs[mi] if mi < len(labs) else ""
        head = f"{mtag} {R._fmt_num(mv)}{unit}"
        # 两行小片（数值行 + 时间行）比一行窄近一半 —— 48 小时序列上「最高」与
        # 「最新」常常只隔几个点，一行装不下两个标注。
        variants = [[head, lab] if lab else [head], [head]]
        # 先按偏好面（最高朝上、最低朝下、最新朝上）放；放不下或撞上已放的标注就
        # 翻面，再不行丢掉时间行 —— 宁可少一行时间，也不把字压出画区或互相盖住。
        rect: tuple[float, float, float, float] | None = None
        chosen: list[str] = []
        for side in sides:
            for lines_ in variants:
                cand = _chart_label_rect(d, cx, cy, lines_, label_font, side, plot)
                if cand is not None and not any(
                    cand[0] < p[2] and cand[2] > p[0] and cand[1] < p[3] and cand[3] > p[1]
                    for p in placed
                ):
                    rect, chosen = cand, lines_
                    break
            if rect is not None:
                break
        if rect is not None:
            _draw_chart_label(img, d, rect, chosen, label_font)
            placed.append(rect)
