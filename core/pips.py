# -*- coding: utf-8 -*-
"""MOD 卡片「豆子」像素检测 —— 识卡等级的**第二信号**。

为什么需要它
------------
等级原来只靠卡片右上角的容量数字反推：

    drain = base_drain + rank              （极性不匹配）
    drain = ceil((base_drain + rank) / 2)  （极性匹配，消耗减半）
    drain = round((base_drain + rank) * 1.25)  （极性不合）

**这个方程经常有多解**。实测案例：私法补给（base=4 / max_rank=5）读到容量 5 时，
1 级·白 / 5 级·绿 / 0 级·红 三种都成立 —— 单看数字无法区分，
而代码原策略「取最高」会误判成满级（用户实测遇到的 bug）。
**卡片底部的「豆子」（菱形等级刻度）能唯一定出答案：亮豆数 = 当前等级。**

为什么不让模型数
----------------
实测 glm-4v-flash / Qwen3-VL-30B-A3B / Qwen3-VL-8B 三个视觉模型数豆准确率
12% / 19% / 13% —— 它们倾向把右上角的容量数字**原样抄成**豆数。故改由程序数像素。

判定依据（2026-09-20 用 7 张真实截图实测确立）
--------------------------------------------
- 卡片底部有一条**与卡片等宽的亮蓝装饰细线**（厚 1~2px）
- 细线上串着**亮蓝色菱形豆**（厚 6~8px、间距 12px、亮豆 RGB ≈ (143,191,229)）
- 豆子在卡片内**水平居中**；**亮豆数 = 该卡等级**；0 级卡豆子全暗
- 装备区列中心 = `712 + 245×i`（4 列，与卡片宽 152 成比例）
- ★ 上下两排**共用同一套列位置**，合并各排的细线段才能定出完整网格
- ★ 仓库区（下半部分、一行 7 格）会被识别并跳过

能力边界：截图宽 ≥1280 可用（±1 颗）；≤854（豆子只剩 5px）会失准 →
上层应退回「容量反推 + 标 `?`」。部分截图可用（裁剪不改变内容尺寸）。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from io import BytesIO
from itertools import product
from pathlib import Path
from typing import Optional

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

# ---- 判据（相对 pitch，不写死像素；括号内为 1920×1080 实测值）----
MASK_B_MIN = 140  # 蓝通道下限
MASK_BR_GAP = 30  # 蓝 - 红 的差值下限
MASK_G_MIN = 85  # 绿通道下限
THICK_MIN = 5  # 列亮像素数下限（细线 1~2px 会被滤掉，豆 6~8px 通过）
ROW_FRAC = 0.12  # 行带判定阈值 = 全图行密度峰值 × 该比例
ROW_MIN_H = 2  # 行带最小高度（★ 不能是 3：装备区行带常只 2px 高）
BEAN_PITCH_RATIO = 0.079  # 豆间距 / 卡片宽（实测 12/152）
CARD_W_OF_W = 0.0792  # 卡片宽 / **图宽**（实测 152/1920；低分辨率同比例缩放）
CARD_W_REF = 152  # ★ **基准尺度**的卡片宽：所有实测常量都是在它下面量的，
#   检测前会把图归一到这个尺度（见 detect_pips）
COL_PITCH_RATIO = 1.61  # 列间距 / 卡片宽（实测 245/152）
CARD_COLS = 4  # 游戏 UI：装备区一行最多 4 格
INV_BF = 0.62  # 仓库区 y 位置下限（相对图高）
INV_MIN_COLS = 5  # 仓库区一行格数下限
MIN_WIDTH_FOR_PIPS = 1000  # 低于此宽度不检测（豆子太小，直接放弃）
# ★ 满级卡有一条**横贯全卡**的亮线（维护者 2026-09-20 实测指出）；非满级没有。
#   实测（1920×1080，8 张卡）：满级卡的「有墨列占比」0.78~0.91、细线列占比 0.27~0.77；
#   非满级 0.43 / 0.05 / 0（牺牲斩铁 7/10、北风 1/5、长时苦难 0/5）。
INKED_MIN = 0.70  # 卡宽内「有任何亮像素」的列占比下限
LINE_MIN = 0.20  # 其中「1~2px 细线」的列占比下限


def _median(xs):
    if not xs:
        return 0
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def lit_mask(im: Image.Image) -> Image.Image:
    """亮蓝像素掩码（PIL 通道运算，比 Python 逐像素快两个数量级）。"""
    r, g, b = im.split()
    m_br = ImageChops.subtract(b, r).point(lambda v: 255 if v > MASK_BR_GAP else 0)
    m_b = b.point(lambda v: 255 if v > MASK_B_MIN else 0)
    m_g = g.point(lambda v: 255 if v > MASK_G_MIN else 0)
    return ImageChops.multiply(ImageChops.multiply(m_br, m_b), m_g)


def warm_mask(im: Image.Image) -> Image.Image:
    """**暖色**（琥珀/橙）掩码 —— 只为「整图都没有蓝豆」的极端界面留一条退路。

    ★ 现状（2026-09-20 用户给的 wiki `Mod/Assets` 素材 + 8 张实机截图复盘后）：
      - 实机逐颗采样豆子颜色：**51 格全是蓝色系**（135~177, 186~218, 214~245），
        **包括金框（稀有）卡**，所以主掩码（蓝）才是正路；
      - 素材里 `RankSlotActive.png`（白蓝）就是豆子本体、`RankCompleteLine.png`
        （alt 文本 "Mod Rank Line"）就是满级线 —— 与我们的三信号模型一致；
      - 素材里各种边框的强调色确实不同（银=白蓝、金=琥珀、传说=青、裂罅=紫、
        青铜=橙、镀层=白），但那是**边框/装饰**的颜色，不等于豆子颜色。
    ⇒ 这个掩码**只在 `detect_pips` 里「蓝掩码整图扫不出装备区」时**整图重扫一次，
      **绝不用在单格上**（曾把金框卡的卡面美术当成豆，造成线上误判）。
    """
    r, g, b = im.split()
    m_rb = ImageChops.subtract(r, b).point(lambda v: 255 if v > 30 else 0)
    m_r = r.point(lambda v: 255 if v > 170 else 0)
    m_g = g.point(lambda v: 255 if v > 140 else 0)
    return ImageChops.multiply(ImageChops.multiply(m_rb, m_r), m_g)


def _find_bands(rowcount, min_h=ROW_MIN_H, frac=ROW_FRAC):
    peaks = [c for c in rowcount if c > 0]
    if not peaks:
        return []
    thresh = max(4, max(peaks) * frac)
    bands, cur = [], []
    for y, c in enumerate(rowcount):
        if c >= thresh:
            cur.append(y)
        else:
            if len(cur) >= min_h:
                bands.append((cur[0], cur[-1]))
            cur = []
    if len(cur) >= min_h:
        bands.append((cur[0], cur[-1]))
    merged = []
    for a, b in bands:
        if merged and a - merged[-1][1] <= 4:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def _rank_bands(rowcount, width):
    """去除顶边标题栏，再以剩余像素的峰值判定等级线。"""
    bands = _find_bands(rowcount)
    if bands == [(0, len(rowcount) - 1)]:
        return []
    excluded = [
        (top, bottom)
        for top, bottom in bands
        if (top + bottom) / 2 < len(rowcount) * 0.08
        and (
            bottom - top + 1 > 14 * width / 1920
            or (top <= 2 and max(rowcount[top : bottom + 1]) > width * 0.4)
        )
    ]
    if not excluded:
        return bands
    for top, bottom in excluded:
        rowcount[top : bottom + 1] = [0] * (bottom - top + 1)
    return _find_bands(rowcount)


def _col_thickness(mask, y0, y1):
    W = mask.width
    bb = mask.crop((0, y0, W, y1)).tobytes()
    return [bb[x::W].count(255) for x in range(W)]


def _contig(xs, gap, min_w):
    xs = sorted(xs)
    if not xs:
        return []
    out, cur = [], [xs[0], xs[0]]
    for x in xs[1:]:
        if x - cur[1] <= gap:
            cur[1] = x
        else:
            if cur[1] - cur[0] + 1 >= min_w:
                out.append(tuple(cur))
            cur = [x, x]
    if cur[1] - cur[0] + 1 >= min_w:
        out.append(tuple(cur))
    return out


def _centered_pips(runs, width):
    if len(runs) != 8:
        return None
    centers = [(left + right) / 2 for left, right in runs]
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    pitch = (centers[-1] - centers[0]) / len(gaps)
    if (
        abs(_median(centers) - (width - 1) / 2) <= width * 0.08
        and 5 <= pitch <= width * 0.092
        and all(abs(gap - pitch) <= max(1.2, pitch * 0.15) for gap in gaps)
        and all(2 <= right - left + 1 <= round(0.8 * pitch) for left, right in runs)
    ):
        return pitch
    return None


def _full_rank_pip_row(outline, red, green, blue):
    # 满级发光横线会连起刻度。八个亮芯需在邻近的两条扫描行上对齐。
    blue_cores = ImageChops.multiply(
        outline,
        ImageChops.multiply(
            green.point(lambda v: 255 if v >= 205 else 0),
            blue.point(lambda v: 255 if v >= 230 else 0),
        ),
    )
    pale_cores = ImageChops.multiply(
        ImageChops.subtract(blue, red).point(lambda v: 255 if v >= 5 else 0),
        ImageChops.multiply(
            green.point(lambda v: 255 if v >= 200 else 0),
            blue.point(lambda v: 255 if v >= 225 else 0),
        ),
    )
    bright = ImageChops.lighter(blue_cores, pale_cores)
    width, height = bright.size
    pixels = bright.tobytes()
    matches = []
    for y in range(round(height * 0.20), height):
        row = pixels[y * width : (y + 1) * width]
        runs = _contig((x for x, v in enumerate(row) if v), gap=1, min_w=2)
        if match := _centered_bright_cores(runs, width):
            matches.append((y, *match))
    agreeing = [
        (y, pitch)
        for (y, pitch, centers), (next_y, _, next_centers) in zip(matches, matches[1:])
        if 0 < next_y - y <= max(2, pitch / 3)
        and all(abs(a - b) < pitch * 0.2 for a, b in zip(centers, next_centers))
    ]
    return bool(agreeing and agreeing[-1][0] - agreeing[0][0] <= max(4, agreeing[0][1] * 0.65))


def _centered_bright_cores(runs, width):
    # 保留小亮芯；发光细线留下窄反光时，再用同一行较宽的亮芯确认。
    for candidates in (runs, [(left, right) for left, right in runs if right - left >= 2]):
        centers = [(left + right) / 2 for left, right in candidates]
        for start in range(len(candidates) - 7):
            end = start + 8
            if not (pitch := _centered_pips(candidates[start:end], width)):
                continue
            # 两张邻卡的刻度若恰好接成一行，不能取中间八颗当作一张卡。
            if (start and abs(centers[start] - centers[start - 1] - pitch) <= pitch * 0.15) or (
                end < len(candidates)
                and abs(centers[end] - centers[end - 1] - pitch) <= pitch * 0.15
            ):
                continue
            return pitch, centers[start:end]
    return None


_POLARITY_ICON_DIR = Path(__file__).parent / "data" / "icons" / "polarity"
_POLARITY_NAMES = ("madurai", "naramon", "vazarin")
_DRAIN_ROW = re.compile(r"(?:(?:drain|capacity|容量|消耗)\s*[:：]?\s*)?[0-9]{1,2}", re.I)
_POLARITY_SCORE = 0.72
_POLARITY_MARGIN = 0.12
_POLARITY_NEIGHBORS = tuple((dx, dy) for dx, dy in product((-1, 0, 1), repeat=2) if dx or dy)


def _normalized_polarity(mask):
    return mask.resize((24, 24), Image.Resampling.BILINEAR).tobytes()


@lru_cache(maxsize=1)
def _polarity_templates():
    templates = {}
    for name in _POLARITY_NAMES:
        with Image.open(_POLARITY_ICON_DIR / f"{name}.png") as icon:
            mask = icon.convert("RGBA").getchannel("A").point(lambda value: 255 * (value >= 128))
        bounds = mask.getbbox()
        if bounds is None:
            raise ValueError("空的极性模板")
        mask = mask.crop(bounds)
        templates[name] = (mask.width / mask.height, _normalized_polarity(mask))
    return templates


def _polarity_search_regions(size, observed):
    width, height = size
    raw = observed.get("raw") or {}
    scale_x = width / (raw.get("width") or width)
    scale_y = height / (raw.get("height") or height)
    region = (observed.get("candidate") or {}).get("region")
    left, top, right, bottom = (0, 0, width, height)
    if region:
        x0, y0, x1, y1 = region
        left, top, right, bottom = x0 * scale_x, y0 * scale_y, x1 * scale_x, y1 * scale_y
    card_width = right - left
    # 本地候选框包围标题和词条，容量徽标可能在候选框上方。
    search = (
        left + 0.50 * card_width,
        max(0, top - 0.70 * card_width),
        min(width, right + 0.12 * card_width),
        top + 0.30 * (bottom - top),
    )
    anchors = []
    for row in raw.get("rows", ()):
        quad = row.get("quad")
        if not quad or not _DRAIN_ROW.fullmatch(str(row.get("text", "")).strip()):
            continue
        xs, ys = zip(*quad, strict=True)
        x0, x1 = min(xs) * scale_x, max(xs) * scale_x
        y0, y1 = min(ys) * scale_y, max(ys) * scale_y
        span = y1 - y0
        if (
            search[0] <= x1 <= search[2]
            and search[1] <= (y0 + y1) / 2 <= search[3]
            and 5 <= span <= 0.14 * height
            and 0 < x1 - x0 <= 3 * span
        ):
            anchors.append(
                ((x1 - 0.14 * span, y0 - 0.35 * span, x1 + 1.75 * span, y1 + 0.35 * span), span)
            )
    return anchors or [(search, None)]


def _polarity_components(mask):
    width = mask.width
    pending = {(i % width, i // width) for i, value in enumerate(mask.tobytes()) if value}
    while pending:
        component = [pending.pop()]
        for x, y in component:
            for dx, dy in _POLARITY_NEIGHBORS:
                neighbor = x + dx, y + dy
                if neighbor in pending:
                    pending.remove(neighbor)
                    component.append(neighbor)
        xs, ys = zip(*component)
        yield min(xs), min(ys), max(xs) + 1, max(ys) + 1


def _has_drain_neighbor(box, components):
    left, top, _, bottom = box
    height = bottom - top
    return any(
        0 <= left - x1 <= 1.2 * height
        and 0.65 * height <= y1 - y0 <= 2.8 * height
        and 0.19 * (y1 - y0) <= x1 - x0 <= 1.3 * (y1 - y0)
        and abs(y0 + y1 - top - bottom) <= 0.70 * height
        for x0, y0, x1, y1 in components
    )


def _sharp_polarity(crop, mask):
    core = mask.filter(ImageFilter.MinFilter(3))
    inner_edge = ImageChops.subtract(mask, core)
    outer_edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(3)), mask)
    ink = ImageStat.Stat(crop, mask).mean[0]
    background = ImageStat.Stat(crop, ImageOps.invert(mask)).median[0]
    edge_jump = ImageStat.Stat(crop, inner_edge).mean[0] - ImageStat.Stat(crop, outer_edge).mean[0]
    contrast = ink - background
    # 模糊图的阈值轮廓也可能相似，要求边缘保留足够的亮度跃变。
    return contrast >= 55 and edge_jump >= max(22, 0.36 * contrast)


def _polarity_scores(brightness, digit_height, templates, scores):
    # 多个亮度层分离徽标底色。连通前景紧裁后统一尺度，保留原始纵横比参与匹配。
    for threshold in (90, 130, 170, 210, 235):
        mask = brightness.point(lambda value: 255 * (value >= threshold))
        components = list(_polarity_components(mask))
        for left, top, right, bottom in components:
            width, height = right - left, bottom - top
            if not (
                0 < left < right < mask.width
                and 0 < top < bottom < mask.height
                and min(width, height) >= 6
                and 0.42 <= width / height <= 2.8
            ):
                continue
            if digit_height is not None:
                if not 0.35 * digit_height <= height <= 1.5 * digit_height:
                    continue
            elif max(width, height) > 0.27 * mask.width or not _has_drain_neighbor(
                (left, top, right, bottom), components
            ):
                continue
            shape = _normalized_polarity(mask.crop((left, top, right, bottom)))
            shape_sum = sum(shape)
            matches = {}
            for name, (aspect, template) in templates.items():
                ratio = width / height / aspect
                intersection = sum(min(a, b) for a, b in zip(shape, template, strict=True))
                union = shape_sum + sum(template) - intersection
                matches[name] = intersection / union * min(ratio, 1 / ratio) ** 0.45
            if max(matches.values()) < _POLARITY_SCORE - _POLARITY_MARGIN:
                continue
            bounds = (left - 2, top - 2, right + 2, bottom + 2)
            if _sharp_polarity(brightness.crop(bounds), mask.crop(bounds)):
                for name, score in matches.items():
                    scores[name] = max(scores[name], score)


def detect_single_card_polarity(image_bytes: bytes, observed: dict | None = None) -> str | None:
    """用单张紫卡容量徽标旁的图案判定极性，证据不足时留空。"""
    try:
        templates = _polarity_templates()
        with Image.open(BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source)
        scores = dict.fromkeys(templates, 0.0)
        for bounds, digit_height in _polarity_search_regions(image.size, observed or {}):
            x0, y0, x1, y1 = map(round, bounds)
            crop = image.crop((max(x0, 0), max(y0, 0), min(x1, image.width), min(y1, image.height)))
            if min(crop.size) < 8:
                continue
            scale = min(1, 360 / max(crop.size))
            crop.thumbnail((360, 360), Image.Resampling.LANCZOS)
            brightness = crop.convert("HSV").getchannel("V")
            _polarity_scores(
                brightness, digit_height * scale if digit_height else None, templates, scores
            )
    except (AttributeError, OSError, TypeError, ValueError, Image.DecompressionBombError):
        return None
    (name, best), (_, runner_up), _ = sorted(scores.items(), key=lambda pair: -pair[1])
    return name if best >= _POLARITY_SCORE and best - runner_up >= _POLARITY_MARGIN else None


def detect_single_card_pips(image: Image.Image) -> int | None:
    """单卡底部仅在完整八颗刻度都可定位时返回亮点数。"""
    if min(image.size) < 100:
        return None
    footer = image.crop((0, round(image.height * 0.65), image.width, image.height)).convert("RGB")
    footer.thumbnail((1000, 800))
    r, g, b = footer.split()
    # 暗点也须保留轮廓，用独立的亮蓝掩码判断是否点亮。
    outline = ImageChops.multiply(
        ImageChops.subtract(g, r).point(lambda v: 255 if v >= 12 else 0),
        ImageChops.subtract(b, g).point(lambda v: 255 if v >= 8 else 0),
    )
    outline = ImageChops.multiply(outline, b.point(lambda v: 255 if v >= 65 else 0))
    lit = lit_mask(footer)
    width, height = footer.size
    pixels = outline.tobytes()
    row_counts = [pixels[y * width : (y + 1) * width].count(255) for y in range(height)]
    candidates = []
    for top, bottom in _find_bands(row_counts, frac=0.08):
        height_of_band = bottom - top + 1
        if not 5 <= height_of_band <= width * 0.08:
            continue
        thick = _col_thickness(outline, top, bottom + 1)
        runs = _contig([i for i, n in enumerate(thick) if n >= 3], gap=1, min_w=3)
        if not (pitch := _centered_pips(runs, width)):
            continue
        if not height_of_band * 0.9 <= pitch <= height_of_band * 2.4 or any(
            not height_of_band * 0.4 <= right - left + 1 <= height_of_band * 1.3
            or left == 0
            or right == width - 1
            for left, right in runs
        ):
            continue
        bright = _col_thickness(lit, top, bottom + 1)
        strength = [max(bright[left : right + 1]) for left, right in runs]
        rank = sum(n >= height_of_band * 0.65 for n in strength)
        if all(n >= height_of_band * 0.65 for n in strength[:rank]) and all(
            n <= height_of_band * 0.3 for n in strength[rank:]
        ):
            candidates.append(rank)
    full_rank = _full_rank_pip_row(outline, r, g, b)
    if len(candidates) == 1 and (not full_rank or candidates[0] == 8):
        return candidates[0]
    return 8 if full_rank and not candidates else None


def _count_in_cell(thick, cx, card_w, W):
    """在 [cx-card_w/2, cx+card_w/2] 这个格子内数亮豆。

    ★ 判据全部**相对卡片宽**（尺度无关）—— 实测 1920×1080：
      豆厚 6~8px（= 卡宽×0.04~0.05）、豆宽 ≈8px、豆间距 12px（= 卡宽×0.079）、
      底部装饰细线厚 1~2px 且**横贯全卡**。

    ★★ 为什么重写（2026-09-20 用户 4K 报障）：旧实现的阈值是**数据自适应**的
      （取格子内非零厚度的 20 分位当"线厚"，再加常数） —— 换分辨率/换卡面后
      这个分位会跳到豆子上，于是一路的回填把**贯穿线**当墨、把 3 颗豆数成 5 颗、
      5 颗数成 13 颗（4K 实测）→ 对齐无解 → 豆子信号全废 → 退回容量反推
      （用户看到「北风 1 级被判 3 级」）。
      现在：① 豆/线分界 = `card_w × 0.03`（相对，任何分辨率下线都被排除）；
      ② 回填阈值 = 分界的 0.6 倍；③ 加**计数上限**（`card_w×0.9 / pitch`）
      兜住任何残余的跑飞。
    """
    lo = max(0, int(round(cx - card_w / 2)))
    hi = min(W, int(round(cx + card_w / 2)) + 1)
    if hi - lo < 4:
        return 0, []
    sig = thick[lo:hi]
    if not any(sig):
        return 0, []
    bean_pitch = card_w * BEAN_PITCH_RATIO
    t_bean = max(3, round(card_w * 0.030))  # 豆/线分界（相对卡宽）
    # 刻度只占卡宽中央区域，首颗定位和后续回填都须避开边框。
    inset = max(2, round(card_w * 0.07))
    lo_w = max(lo, round(cx - card_w / 2) + inset)
    hi_w = min(hi - 1, round(cx + card_w / 2) - inset)
    xs = [x for x in range(lo_w, hi_w + 1) if thick[x] >= t_bean]
    if not xs:
        return 0, []
    grp = _contig(xs, max(2, round(card_w * 0.013)), 1)
    seeds = [(a + b) // 2 for a, b in grp]
    # ★ 回填门槛**由实测豆厚决定**（不是绝对常数，也不是格子内分位数）：
    #   1920 下豆厚 7~8px、线厚 1~2px；1280 下豆厚 4px、线厚 1~2px —— 用
    #   「实测豆厚 × 0.7」才能在任何尺度下把线排除掉。用绝对下限（如 2）会在
    #   低分辨率失效（线正好 2px）→ 一路回填到上限（实测 1280 跑成 11 颗）。
    # 光晕会把多颗豆连成宽簇，簇内最高点可能来自中部徽饰。
    # 用豆像素厚度的中位数估计亮度，避免单个高点抬高整列回填门槛。
    seed_t = _median([thick[x] for x in xs]) or t_bean
    t_walk = max(2, round(seed_t * 0.7))
    if len(seeds) >= 2:
        gaps = [seeds[i + 1] - seeds[i] for i in range(len(seeds) - 1)]
        # 弱豆缺失会让相邻种子跨过一颗豆；只用接近单颗间距的观测校准，
        # 不把两颗/三颗间距当作新步长，否则满级十颗会被数成五颗或七颗。
        good = [g for g in gaps if bean_pitch * 0.75 <= g <= bean_pitch * 1.3]
        pitch = _median(good) if good else bean_pitch
    else:
        pitch = bean_pitch
    if pitch < card_w * 0.03:
        pitch = bean_pitch
    win = max(2, round(pitch * 0.33))
    # ★ 回填范围向内收 7% 卡宽：豆子水平居中、最多铺到 ±0.4 卡宽，
    #   而卡片**边框/光晕**正好在格子边缘 —— 不收的话会把边框算成一颗豆
    #   （实测 4K：满级 5 颗被数成 6 颗）。
    filled = [seeds[0]]
    for direction in (1, -1):
        i, miss = 1, 0
        while miss < 2:
            pos = seeds[0] + direction * i * pitch
            if pos > hi_w or pos < lo_w:
                break
            a, b = max(lo_w, int(pos - win)), min(hi_w, int(pos + win)) + 1
            if b > a and max(thick[a:b]) >= t_walk:
                filled.append(pos)
                miss = 0
            else:
                miss += 1
            i += 1
    # ★ 上限保护：豆最多铺满卡片可用宽度 —— 实测 10 颗豆（最高等级）只占 0.76 卡宽，
    #   取 0.82 留一点余量；跑飞的残余（把边框/线当豆）会被这一步截住。
    cap = max(1, int(round(card_w * 0.82 / pitch)))
    if len(filled) > cap:
        filled = filled[:cap]
    return len(filled), sorted(filled)


def _cell_ink(thick, cx, card_w, W):
    """格子的「墨量」统计 → 判断是否满级（满级卡有一条横贯全卡的亮线）。

    返回 (inked_frac, line_frac, maxed)：
      · inked_frac = 有任何亮像素的列 / 格子宽
      · line_frac  = 其中「细线」（厚 1~2px）的列 / 格子宽
      · maxed      = inked_frac ≥ INKED_MIN 且 line_frac ≥ LINE_MIN
    """
    lo = max(0, int(round(cx - card_w / 2)))
    hi = min(W, int(round(cx + card_w / 2)) + 1)
    if hi - lo < 4:
        return 0.0, 0.0, False
    sig = thick[lo:hi]
    inked = sum(1 for v in sig if v > 0)
    line = sum(1 for v in sig if 1 <= v <= 2)
    i_f, l_f = inked / len(sig), line / len(sig)
    return i_f, l_f, (i_f >= INKED_MIN and l_f >= LINE_MIN)


def _scan(img):
    """扫描「豆子行带 + 每行的卡片段」（只用于估计尺度；正式检测走另一遍）。

    返回 [{"band": (y0, y1), "known": [列中心…], "widths": [...]}, ...]
    """
    W, H = img.size
    mask = lit_mask(img)
    mb = mask.tobytes()
    rowcount = [mb[y * W : (y + 1) * W].count(255) for y in range(H)]
    out = []
    for ra, rb in _rank_bands(rowcount, W):
        pad = max(4, rb - ra)
        y0, y1 = max(0, ra - pad), min(H, rb + pad)
        thick = _col_thickness(mask, y0, y1)
        nz = [x for x in range(W) if thick[x] > 0]
        if len(nz) < 8:
            continue
        segs = _contig(nz, gap=3, min_w=max(30, W * 0.02))
        if not segs:
            segs = _contig(nz, gap=6, min_w=max(6, W * 0.004))
        if not segs:
            continue
        out.append(
            {
                "band": (ra, rb),
                "known": [round((a + b) / 2) for a, b in segs],
                "widths": [b - a + 1 for a, b in segs],
            }
        )
    return out


def _card_w_hint(rows, W):
    """由「够宽」的段估计卡片宽（面板进度条/徽章那类杂散段会被门槛滤掉）。

    返回 0 = 量不出来（整图没有满级线，全是窄豆簇）。
    """
    exp = W * CARD_W_OF_W
    wide = [w for r in rows for w in r["widths"] if w >= exp * 0.5]
    return _median(wide)


def _rows_from_mask(img, mask, W, H):
    """按给定掩码扫描装备区行（行带 → 卡片段 → 列位置/宽度 → 是否装备区）。"""
    exp_w = W * CARD_W_OF_W
    mb = mask.tobytes()
    rowcount = [mb[y * W : (y + 1) * W].count(255) for y in range(H)]
    rows = []
    for ra, rb in _rank_bands(rowcount, W):
        pad = max(4, rb - ra)
        y0, y1 = max(0, ra - pad), min(H, rb + pad)
        thick = _col_thickness(mask, y0, y1)
        nz = [x for x in range(W) if thick[x] > 0]
        if len(nz) < 8:
            continue
        segs = _contig(nz, gap=3, min_w=max(30, W * 0.02))
        if not segs:
            # ★ 兜底（2026-09-20）：整行**没有一张满级卡**（没有贯穿线）、
            #   豆子又少（每张 1~2 颗）时，卡片段会窄于 min_w → **整行丢失**。
            #   放宽到「一颗豆的宽度」再试；豆子水平居中，簇心就是卡片中心，
            #   因此这一遍拿到的列位置仍然可用（卡片宽稍后由列距反推）。
            segs = _contig(nz, gap=6, min_w=max(6, W * 0.004))
        if not segs:
            continue
        known = [round((a + b) / 2) for a, b in segs]
        widths = [b - a + 1 for a, b in segs]
        bf = (ra + rb) / 2 / H
        # ★ 该行是否含**真卡片宽**的段：左侧属性面板的进度条、状态/连击徽章之类
        #   也会产生窄段并被当成一行，它们没有真卡片宽 → 用来把这类杂散行剔掉
        #   （实测 shot4：y415 是右上角连击徽章、y832 是仓库区图标，宽度只有 39~47）。
        has_wide = any(w >= exp_w * 0.5 for w in widths)
        # 装备区判定：① 上半部分 ② 列数 ≤4 且最左列靠右（救「只截装备区」的部分截图）
        is_eq = (bf < INV_BF) or (len(known) <= CARD_COLS and min(known) > W * 0.25)
        rows.append(
            {
                "band": (ra, rb),
                "bf": bf,
                "thick": thick,
                "known": known,
                "widths": widths,
                "card_w": _median(widths),
                "has_wide": has_wide,
                "is_eq": is_eq and has_wide,
            }
        )
    return rows


def detect_pips(img: Image.Image) -> list[dict]:
    """检测装备区每一行的豆数。

    返回（按 y 从小到大，即游戏里从上到下）：
        [{"row": 1, "counts": [c1, c2, c3, c4], "is_inventory": False}, ...]
    `counts[i]` 是该行第 i+1 列的亮豆数（= 该卡等级；0 = 0 级）。
    空列表 = 未能检测（图太小 / 不是配卡界面）。
    """
    source_image_size = list(img.size)
    if img.width < MIN_WIDTH_FOR_PIPS:
        return []
    img = img.convert("RGB")
    # ★★ 尺度归一（2026-09-20 用户 4K 报障后加）：本文件所有数字常量
    #    （豆间距 12、豆厚 ≥5、卡片宽 152、列距 245…）都是 **1920×1080** 实测值。
    #    4K（3840 宽）会让它们整体失效 —— 实测豆数从 [5,7,3,1] 变 [13,7,8,1]：
    #    细线在 4K 下也变厚，被当成豆子 → 计数崩 → 对齐无解 → 豆子信号全废
    #    （用户看到「北风 1 级被判 3 级」）。低分辨率（1280/854）则是反向同理。
    #    ⇒ 量出卡片宽后，把工作图缩放到卡片宽 = CARD_W_REF(152) 的基准尺度。
    #    ★ 只**降采样**（卡片比基准大时）—— 放大救不了已经丢掉的细节，反而会把
    #      1px 的装饰线插值成 2px、越过"豆/线"阈值（实测 1280 放大后会跑飞）。
    cw0 = _card_w_hint(_scan(img), img.width)
    if cw0 > CARD_W_REF * 1.05:
        k = CARD_W_REF / cw0
        img = img.resize(
            (max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS
        )
    W, H = img.size
    rows = _rows_from_mask(img, lit_mask(img), W, H)
    if not any(r["is_eq"] for r in rows):
        # ★ 主掩码（蓝）整图都扫不出装备区 → 换**暖色**掩码整图重扫一次。
        #   ★★ 这是**唯一**允许用暖色掩码的地方（2026-09-20 事故后收紧）：
        #   逐格用暖色兜底会把金框卡的**卡面美术**当成豆（实测 0 级卡被数成 2 颗
        #   → 整图对齐失败 → 7 张卡的豆子信号全废）。实机 51 格豆色采样全是蓝的，
        #   所以只在"蓝掩码完全无效"这种极端界面才退到暖色。详见 `warm_mask`。
        warm_rows = _rows_from_mask(img, warm_mask(img), W, H)
        if any(r["is_eq"] for r in warm_rows):
            rows = warm_rows
    if not rows:
        return []
    exp_w = W * CARD_W_OF_W

    eq_rows = [r for r in rows if r["is_eq"]]
    if not eq_rows:
        # 兜底：整张图**一张满级卡都没有**（没有任何宽段）→ 退回原始判定并
        # 把结果写回标记，否则「全是窄豆簇」的界面会被整张丢掉。
        alt = [
            r
            for r in rows
            if (r["bf"] < INV_BF)
            or (r["known"] and len(r["known"]) <= CARD_COLS and min(r["known"]) > W * 0.25)
        ]
        if alt:
            eq_rows = alt
            for r in alt:
                r["is_eq"] = True
    if not eq_rows:
        # 最后兜底：只用来算网格，**不改 is_inventory 标记**（否则仓库区会被
        # 当成装备区，把网格锚点带偏）。
        eq_rows = rows
    all_known = [k for r in eq_rows for k in r["known"]]
    if not all_known:
        return []

    # ★ 卡片宽基准 = 段宽的**中位**，但只用「够宽」的段：
    #   杂散段宽度远小于卡片（实测 39~47 vs 152），必须剔掉，否则下面的锚点
    #   会被它们带偏（实测：网格整体左移 84px → 每一行的豆数全错）。
    all_widths = [w for r in eq_rows for w in r["widths"]]
    wide = [w for w in all_widths if w >= exp_w * 0.5]
    cw_ref = _median(wide)
    pitch_col = cw_ref * COL_PITCH_RATIO if cw_ref else 0.0

    # ★ 合并所有装备区行的列位置 → 完整列网格（上下两排共用同一套列位置）
    ks = sorted(all_known)
    merge_tol = (pitch_col * 0.45) if pitch_col else max(20, (ks[-1] - ks[0]) * 0.05)
    merged, cur = [], [ks[0]]
    for v in ks[1:]:
        if v - cur[-1] <= merge_tol:
            cur.append(v)
        else:
            merged.append(sum(cur) / len(cur))
            cur = [v]
    merged.append(sum(cur) / len(cur))
    if not cw_ref and len(merged) >= 2:
        # 整图都没有满级线（全是窄豆簇）→ 卡片宽只能反过来由列距推
        gaps0 = [merged[i + 1] - merged[i] for i in range(len(merged) - 1)]
        gmin = min(gaps0)
        pitch_col = _median([g for g in gaps0 if g <= gmin * 1.5])
    if pitch_col > 0 and len(merged) >= 2:
        # 用列距精修：间距应是 pitch 的**整数倍**（缺列时 2×、3×），
        # 与实测基准差太多的（杂散列造成的伪间距）直接丢弃。
        est = []
        for i in range(len(merged) - 1):
            g = merged[i + 1] - merged[i]
            k = max(1, round(g / pitch_col))
            if abs(g - k * pitch_col) <= pitch_col * 0.3:
                est.append(g / k)
        if est:
            pitch_col = _median(est)
    if pitch_col <= 0:
        return []  # 定不出网格 → 放弃（上层安全回退）
    if not cw_ref:
        cw_ref = pitch_col / COL_PITCH_RATIO

    # ★ 锚点**投票**而不是取最左：杂散列（面板进度条）可能比真卡片更靠左。
    #   落在候选网格上的列越多，这个锚点越可信。
    def _hits(a):
        return sum(
            1
            for k in all_known
            if 0 <= round((k - a) / pitch_col) < CARD_COLS
            and abs((k - a) / pitch_col - round((k - a) / pitch_col)) < 0.25
        )

    anchor = max(merged, key=lambda a: (_hits(a), -a))
    grid = [int(round(anchor + i * pitch_col)) for i in range(CARD_COLS)]

    out = []
    for idx, r in enumerate(rows, 1):
        # 辅助槽可独占一行且位于普通四列网格右侧。保留它实际观测到的
        # 卡底中心，不用普通第四列的豆数替代。没有蓝色卡底就不补槽。
        extra = [
            round(cx)
            for cx, span in zip(r["known"], r["widths"])
            if r["is_eq"]
            and cx > grid[-1] + cw_ref * 0.65
            and cw_ref * 0.65 <= span <= cw_ref * 1.35
        ]
        row_grid = list(grid) + sorted(set(extra))
        cells = [_count_in_cell(r["thick"], cx, cw_ref, W) for cx in row_grid]
        # ★ 这里**刻意不做**「逐格暖色兜底」（2026-09-20 用户給的 wiki 素材推翻了这个设计）：
        #   曾经的假设是「执刑官那类边框的豆子是琥珀色」（据一张卡片样板的底部采样），
        #   于是蓝掩码为 0 的格子会用暖色掩码重数一遍 —— 结果它把**金框卡的卡面美术
        #   （本身就是暖色）当成豆子**，实测「结霜侵蚀」（0 级）那格数出 2 颗（真值 0），
        #   触发整图对齐失败、7 张卡的豆子信号全部作废（线上事故）。
        #   后来用 8 张真实截图逐颗采样豆子颜色：**51 颗/格全是蓝色系**
        #   （135~177, 186~218, 214~245），**包括金框（稀有）卡** ——
        #   当初那个「琥珀」来自样板卡的装饰/文字，不是豆子本体。
        #   同时卡片样板上也确认：**豆子 = wiki 的 ``RankSlotActive.png``**（白蓝底），
        #   满级线 = ``RankCompleteLine.png``（alt 文本 "Mod Rank Line"）。
        #   ⇒ 只在**整图蓝掩码都扫不出装备区**时，才整图换暖色重扫（见上方 detect_pips
        #     开头的回退），绝不在单格上凭空造豆。若将来真出现琥珀豆的实机截图，
        #     表现会是「该卡豆数 0 → 与容量候选不符 → 卡面标 ?」，据此再开这条路。
        inks = [_cell_ink(r["thick"], cx, cw_ref, W) for cx in row_grid]
        out.append(
            {
                "row": idx,
                "source_image_size": source_image_size,
                "image_size": [W, H],
                "band": r["band"],
                "counts": [c[0] for c in cells],
                "pos": [c[1] for c in cells],  # 每列豆的 x 坐标（调试/可视化用）
                # ★ 满级线（第三信号）：该格是否有一条横贯全卡的亮线
                "maxed": [k[2] for k in inks],
                "is_inventory": not r["is_eq"],
                "grid": row_grid,  # 普通列及独立观测到的右侧辅助槽中心
                "card_w": round(cw_ref),
                "pitch_col": round(pitch_col),
            }
        )
    return out


def expected_min_cards(rows: list[dict]) -> int:
    """像素网格给出的「这张图**至少**有多少张卡」的下界。

    ★ 依据：有豆 ⇒ 该卡等级 > 0 ⇒ 该格必然装了卡（0 级卡只会 0 颗豆）。
      所以「有豆的格数」是卡数的**硬下界** —— 模型读到的卡数低于它，
      就一定是**漏读**（2026-09-20 实测：glm-4v-flash 只读了上排 3 张、
      漏掉下排 4 张，却因为「面板校验少错 1 项」而被选中，最终卡面只有 3 张卡）。
    """
    return sum(
        1 for r in rows if not r.get("is_inventory") for c in (r.get("counts") or []) if c > 0
    )


def underread_penalty(rows: list[dict], n_mods: int, weight: int = 3) -> int:
    """按「疑似漏读」给校验失败数加罚（0 = 没漏读）。"""
    low = expected_min_cards(rows)
    return (low - n_mods) * weight if low and n_mods < low else 0


def align_rows(
    cands_list: list[list[int]], row_counts: list[list[int]]
) -> Optional[list[tuple[int, int]]]:
    """把模型的**卡序列**与像素的**行列**做整体一致性对齐。

    ★ 为什么不用模型报的 row/col：实测（2026-09-20 端到端）在**完整提示词**下
      模型给的 row/col 很不可靠 —— 暮斩那张图里「北风 / 长时苦难 / 肢解」
      三张卡的 row 全报错，于是取到了别行的豆数，反而把原本对的判成错。
      但模型的**卡顺序**（从上到下、从左到右）是稳的 ⇒
      改用「顺序 + 容量候选集约束」反推位置：只有当所有卡都能在像素网格里
      找到「自己候选集里的那个豆数」时，才认定对齐成功。

    `cands_list`：每张卡的候选等级集（顺序 = 模型读卡顺序）
    `row_counts`：每行各格的豆数
    返回 `[(row_idx, col_idx), ...]`（与 cands_list 等长）；**无可行解返回 None**
    （宁可不用豆子，也不能拿错位的数字去覆盖本来正确的等级）。
    """
    from itertools import combinations

    total, R = len(cands_list), len(row_counts)
    if not total or not R:
        return None
    W = max(len(c) for c in row_counts)

    def row_fit(r: int, k: int, start: int):
        """给第 r 行的 k 张卡（cands_list[start:start+k]）选位置。

        返回 `[(位置列表, 该位置上不满足约束的卡数), ...]`。

        ★ 候选集**为空**的卡（姿态卡这类 ``base_drain < 0`` 的卡、库外卡）
          当作**通配**：豆数对不上不代表错位，它们只是没有可校验的候选集。
          实测（2026-09-20 暮斩）：姿态卡「狂风压境」候选集为空，旧实现要求它
          必须落在「该行全 0」的格子 → 整张图**无解** → 豆子全部作废
          （北风 1 级 / 长时苦难 0 级因此被容量反推判成 3 / 4 级）。

        ★★ 也不再把「不满足」当**否决**（2026-09-20 4K 报障后改）：
          旧实现要求**每一张**卡都满足约束，于是**单格噪声就能让整图无解** ——
          实测 4K 那次「结霜侵蚀」那一格被暖色兜底误数成 2 颗（真值 0），
          结果 7 张卡全部退回容量反推。现在只**统计**不满足数，
          由上层按「最优拟合 + 容忍度」决定采纳与否。
        """
        row = row_counts[r]
        opts = []
        for pos in combinations(range(len(row)), k):
            unsat = 0
            for i, p in enumerate(pos):
                cand, v = cands_list[start + i], row[p]
                if cand and v not in cand:  # 有候选集 → 豆数应落在里面
                    unsat += 1
            opts.append((list(pos), unsat))
        return opts

    best: dict = {"score": (-1, -1), "map": None, "unsat": 0}

    def rec(r: int, idx: int, chosen: list, ok_cnt: int, mixed: int, unsat: int) -> None:
        if r == R:
            if idx == total:
                sc = (ok_cnt, -mixed)
                if sc > best["score"]:
                    best["score"], best["map"], best["unsat"] = sc, list(chosen), unsat
            return
        remain = total - idx
        min_here = max(0, remain - (R - r - 1) * W)
        max_here = min(W, remain)
        for k in range(min_here, max_here + 1):
            if k == 0:
                rec(r + 1, idx, chosen, ok_cnt, mixed, unsat)
                continue
            for picks, u in row_fit(r, k, idx):
                seg = cands_list[idx : idx + k]
                row = row_counts[r]
                # 「满足」= 有候选集 **且** 该格豆数落在候选集里（互相印证）
                st = ok_cnt + sum(1 for i, p in enumerate(picks) if seg[i] and row[p] in seg[i])
                n_wild = sum(1 for c in seg if not c)
                # 次级判据：**专用槽位的卡（通配）应与普通卡分行** ——
                # 姿态这类卡在 UI 里独占一格，不会与普通卡同排。
                # 主判据相同时用它破平，避免「姿态卡占掉第 1 排的某一格、
                # 把后面全部挤错」这种同为满分的错解。
                mx = mixed + (1 if (n_wild and n_wild < k) else 0)
                rec(r + 1, idx + k, chosen + [(r, p) for p in picks], st, mx, unsat + u)

    rec(0, 0, [], 0, 0, 0)
    if best["map"] is None:
        return None
    # ★ 采纳条件（2026-09-20 从「全有或全无」改成**最优拟合**）：
    #   ① 至少有 `max(1, min(2, 有候选集的卡数))` 张卡是靠候选集**互相印证**
    #      定下来的 —— 否则对齐没有信息量。
    #      ★ 分母必须是「**有候选集**的卡数」而不是总卡数：紫卡（裂罅）、姿态卡
    #        这类**通配卡永远无法算"满足"**（它们没有约束）。用总卡数当分母会
    #        导致「带紫卡的小配卡（紫卡 + 1 张普通卡）永远对齐失败 → 豆子信号
    #        全部用不上」（实测：紫卡那格的等级读不出来就是被这一条挡的）。
    #      全部都是通配卡时 need=1 而满足数必为 0 → 自动拒绝（没有信息就不猜）。
    #   ② 「不满足约束」的卡不超过容忍度 `max(1, total // 6)`
    #      （7 张容 1 张、12 张容 2 张）。个别格的检测噪声不该让整图作废；
    #      但也不能放太宽，否则「模型漏读/读串导致的错位」会被误采信。
    #   不满足的那张卡由上层 `_pips_rank` 的候选集校验挡下 → 退回容量反推 + 标 `?`。
    n_cand = sum(1 for c in cands_list if c)
    need = max(1, min(2, n_cand))
    if best["unsat"] > max(1, total // 6) or best["score"][0] < need:
        return None
    return best["map"]


def pick_rank(
    counts: list[int],
    col: Optional[int],
    candidates: list[int],
    maxed: Optional[list] = None,
    max_rank: Optional[int] = None,
) -> tuple[Optional[int], str]:
    """从一行的豆数里，为某个位置的卡选出等级。

    优先级：
      ① 该卡所在列，且该豆数**落在候选等级集里**（两条独立路径互相印证）
      ② **满级线**：该格有一条横贯全卡的亮线（= 满级），且库中 max_rank 落在
         候选集里 → 采信满级。用于「豆子被线吃掉一颗」的少数情况
         （实测：一击必杀满级 5 曾数成 4）。
      ③ 该行任意列的豆数落在候选集里，且**唯一**（姿态卡位置常与网格不一致，
         实测模型报 col1 而实际落在网格 col2 → 靠这一步纠正）
      ④ 该行**只有一个非零豆数** → 只能是它（位置无关；0 级卡不产生非零）
      ⑤ 候选集为空但该卡列上确有豆 → 采信该列

    返回 (等级 或 None, 判定来源)。返回 None 表示**不敢下结论**，
    上层应保持原策略（容量反推 + 标 `?`），而不是拿一个没印证的数字。
    """
    cand = set(candidates or [])
    if not counts:
        return None, "no-pips"
    nonzero = [(i + 1, n) for i, n in enumerate(counts) if n > 0]
    # ① 本列豆数 + 与候选集互相印证
    if col and 1 <= col <= len(counts):
        n = counts[col - 1]
        if cand and n in cand:
            return n, "本列豆数"
    # ② 满级线（第三信号）：见 docstring
    if maxed and max_rank is not None and int(max_rank) in cand:
        at_col = bool(maxed[col - 1]) if (col and 1 <= col <= len(maxed)) else any(maxed)
        if at_col:
            return int(max_rank), "满级线"
    # ③ 全行唯一匹配候选集
    if cand:
        hit = {n for _, n in nonzero if n in cand}
        if len(hit) == 1:
            return hit.pop(), "行内唯一匹配"
        if col and 1 <= col <= len(counts) and counts[col - 1] > 0:
            return None, "ambiguous"  # 本列有豆但对不上候选 → 不硬猜
    # ④ 候选集为空时：
    if not cand:
        if col and 1 <= col <= len(counts) and counts[col - 1] > 0:
            return counts[col - 1], "本列豆数（无候选）"
        if len(nonzero) == 1:
            return nonzero[0][1], "行内唯一豆数"
    return None, "ambiguous"


def _merge_slot_evidence(slots: list[dict]) -> list[dict]:
    """仅归并相互唯一的同槽框线证据，保留原观察及估计外延强度。"""
    import copy
    from collections import Counter

    frames = [
        s
        for s in slots
        if "closed_rectangle_edges" in s.get("evidence", [])
        and s.get("kind") in {"regular_candidate", "special_candidate"}
        and s.get("zone") == "equipment_candidate"
    ]
    lines = [
        s
        for s in slots
        if s.get("extent") == "estimated_from_rank_line"
        and s.get("kind") in {"regular_candidate", "special_candidate"}
        and s.get("zone") == "equipment_candidate"
    ]
    pairs = []
    for frame in frames:
        left, top, right, bottom = frame["box"]
        fw, fh = right - left, bottom - top
        if min(left, top, 1 - right, 1 - bottom) < 0.015:
            continue
        for line in lines:
            anchor = line.get("line_box")
            if not anchor or line["kind"] != frame["kind"]:
                continue
            a, b, c, d = anchor
            center = (a + c) / 2
            # 等级线应横跨卡内下部；不是任意框重叠，也不外推跨边线段。
            if (
                left - fw * 0.035 <= a < c <= right + fw * 0.035
                and 0.60 <= (c - a) / fw <= 1.07
                and abs(center - (left + right) / 2) <= fw * 0.08
                and top + fh * 0.65 <= b <= d <= top + fh * 0.95
                and d - b <= fh * 0.08
            ):
                pairs.append((frame, line))
    frame_counts = Counter(id(f) for f, _ in pairs)
    line_counts = Counter(id(l) for _, l in pairs)
    unique = [(f, l) for f, l in pairs if frame_counts[id(f)] == 1 and line_counts[id(l)] == 1]
    replacements = {}
    removed = set()
    for frame, line in unique:
        combined = copy.deepcopy(frame)
        combined["source_slots"] = copy.deepcopy([frame, line])
        combined["line_box"] = list(line["line_box"])
        combined["anchor_box"] = list(line["anchor_box"])
        combined["extent"] = "estimated_from_rank_line"
        combined["content_state"] = "rank_marks_observed"
        combined["evidence"] = list(
            dict.fromkeys(
                frame["evidence"] + line["evidence"] + ["mutually_unique_frame_rank_line"]
            )
        )
        replacements[id(frame)] = combined
        removed.add(id(line))
    return [replacements.get(id(s), s) for s in slots if id(s) not in removed]


def detect_layout(img: Image.Image, pips_rows: Optional[list] = None) -> dict:
    """观测配卡图像中的封闭框及等级标记，**不证明配卡布局完整**。

    坐标为原图的 0..1 相对坐标。空框只是候选：没有亮豆也可能是零级卡。
    不使用模型 row/col；既有 pips_rows 的坐标可能属于内部缩放图，因此不拿它
    生成几何框。库存/装备/特殊槽都是几何候选，不能成为计算许可。
    """
    from PIL import ImageFilter

    original_w, original_h = img.size
    result = {
        "schema_version": 1,
        "source": "pixel_geometry",
        "image_size": [original_w, original_h],
        "coordinate_space": "relative_0_1",
        "coverage": {
            "status": "unknown",
            "equipment": "unknown",
            "inventory": "unknown",
            "special_slots": "unknown",
            "reasons": ["screen_boundary_unverified", "special_slot_coverage_unverified"],
        },
        "regions": {"equipment_candidate": None, "inventory_candidate": None},
        "slots": [],
        "layout_complete": False,
        "pips_rows_supplied": pips_rows is not None,
        "rank_lines": [],
    }
    if min(original_w, original_h) < 80:
        result["coverage"]["reasons"].append("image_too_small")
        return result
    # 限制计算量；缩放只用于几何扫描，最终坐标仍归一到原图。
    scale = min(1.0, 1280 / original_w, 1280 / original_h)
    im = img.convert("RGB").resize(
        (max(1, round(original_w * scale)), max(1, round(original_h * scale))),
        Image.Resampling.LANCZOS,
    )
    width, height = im.size
    edge = im.convert("L").filter(ImageFilter.FIND_EDGES)
    pixels = edge.load()
    min_width, max_width = max(18, round(width * 0.045)), round(width * 0.25)
    horizontal = []
    # 边缘连续性只说明矩形，不读取文字、颜色类别或任何具体卡片答案。
    for y in range(2, height - 2):
        active = [x for x in range(2, width - 2) if pixels[x, y] >= 38]
        for left, right in _contig(active, gap=2, min_w=min_width):
            span = right - left + 1
            if span <= max_width:
                density = sum(pixels[x, y] >= 38 for x in range(left, right + 1)) / span
                if density >= 0.78:
                    horizontal.append((left, y, right))
                    # 纹理/条纹可产生大量边缘，不能让配对变成无界二次工作。
                    if len(horizontal) > 1024:
                        result["coverage"]["reasons"].append("horizontal_edge_budget_exceeded")
                        return result
    frames = []
    for left, top, right in horizontal:
        span = right - left + 1
        tolerance = max(2, round(span * 0.035))
        for lower_left, bottom, lower_right in horizontal:
            if not span * 0.25 <= bottom - top <= span * 1.35:
                continue
            if abs(lower_left - left) > tolerance or abs(lower_right - right) > tolerance:
                continue
            support = []
            for x in (left, right):
                support.append(
                    sum(
                        any(
                            pixels[xx, y] >= 38
                            for xx in range(max(1, x - 2), min(width - 1, x + 3))
                        )
                        for y in range(top, bottom + 1)
                    )
                    / (bottom - top + 1)
                )
            if min(support) < 0.65:
                continue
            box = (left, top, right, bottom)
            if any(
                abs(left - a) <= tolerance
                and abs(right - c) <= tolerance
                and abs(top - b) <= tolerance
                and abs(bottom - d) <= tolerance
                for a, b, c, d in frames
            ):
                continue
            frames.append(box)
            if len(frames) > 256:
                result["coverage"]["reasons"].append("frame_candidate_budget_exceeded")
                return result
    # 重复装饰边框只保留包围面积较大的一个；互不重叠的槽框保留。
    frames.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
    kept = []
    for box in frames:
        if any(
            a <= box[0] + 3 and b <= box[1] + 3 and c >= box[2] - 3 and d >= box[3] - 3
            for a, b, c, d in kept
        ):
            continue
        kept.append(box)
    # 直接扫描当前工作图的可见等级线，绝不把细线外推成整张卡框。
    # 无细线的零级/非满级卡仍可能存在，因此这些观测只是下界。
    for row_index, row in enumerate(_scan(im)):
        broad = [
            (x, w)
            for x, w in zip(row["known"], row["widths"])
            if width * 0.035 <= w <= width * 0.20
        ]
        inventory = len(broad) >= INV_MIN_COLS and row["band"][0] / height > 0.55
        equipment = (
            2 <= len(broad) <= CARD_COLS and min((x for x, _ in broad), default=0) > width * 0.25
        )
        zone = (
            "inventory_candidate"
            if inventory
            else "equipment_candidate"
            if equipment
            else "unknown"
        )
        for column_index, (center, span) in enumerate(broad):
            result["rank_lines"].append(
                {
                    "id": f"rank-line-{row_index}-{column_index}",
                    "box": [
                        max(0, center - span / 2) / width,
                        row["band"][0] / height,
                        min(width, center + span / 2) / width,
                        row["band"][1] / height,
                    ],
                    "zone": zone,
                    "evidence": ["horizontal_blue_rank_line_candidate"],
                }
            )
    mask = lit_mask(im)
    for index, (left, top, right, bottom) in enumerate(sorted(kept, key=lambda b: (b[1], b[0]))):
        peers = [b for b in kept if abs(b[1] - top) <= max(3, (bottom - top) * 0.12)]
        inventory = len(peers) >= INV_MIN_COLS and top / height > 0.55
        regular = 2 <= len(peers) <= CARD_COLS and not inventory
        area = mask.crop((left, round(top + (bottom - top) * 0.65), right + 1, bottom + 1))
        marks = area.tobytes().count(255) >= max(5, (right - left) * 0.08)
        result["slots"].append(
            {
                "id": f"frame-{index}",
                "box": [left / width, top / height, right / width, bottom / height],
                "zone": "inventory_candidate"
                if inventory
                else "equipment_candidate"
                if regular
                else "unknown",
                "kind": "regular_candidate" if regular else "unknown",
                "content_state": "rank_marks_observed" if marks else "empty_frame_candidate",
                "evidence": [
                    "closed_rectangle_edges",
                    "lower_blue_pixels" if marks else "no_lower_blue_pixels",
                ],
            }
        )
    # 等级线只锚定卡底局部：候选框按可见线跨度估计，明确区别于四边实测。
    for line in result["rank_lines"]:
        left, top, right, bottom = line["box"]
        span = right - left
        card_width = span * 1.5
        center = (left + right) / 2
        result["slots"].append(
            {
                "id": line["id"].replace("rank-line", "rank-slot"),
                "box": [
                    max(0, center - card_width / 2),
                    max(0, top - span * width / height * 0.8),
                    min(1, center + card_width / 2),
                    min(1, bottom + span * width / height * 0.12),
                ],
                "anchor_box": list(line["box"]),
                "line_box": list(line["box"]),
                "extent": "estimated_from_rank_line",
                "zone": line["zone"],
                "kind": "regular_candidate" if line["zone"] == "equipment_candidate" else "unknown",
                "content_state": "rank_marks_observed",
                "evidence": list(line["evidence"]),
            }
        )
    equipment_lines = [
        line for line in result["rank_lines"] if line["zone"] == "equipment_candidate"
    ]
    if equipment_lines:
        span = _median([(b["box"][2] - b["box"][0]) * width for b in equipment_lines])
        right_grid = max(b["box"][2] * width for b in equipment_lines)
        top_grid = min(b["box"][1] * height for b in equipment_lines)
        bottom_grid = max(b["box"][3] * height for b in equipment_lines)
        left_grid = min(b["box"][0] * width for b in equipment_lines)
        for slot in result["slots"]:
            if slot.get("extent") != "estimated_from_rank_line" or slot["zone"] != "unknown":
                continue
            anchor = slot["anchor_box"]
            center = (anchor[0] + anchor[2]) * width / 2
            if left_grid <= center <= right_grid and 0 < top_grid - anchor[3] * height < span * 1.5:
                slot["zone"] = "equipment_candidate"
                slot["kind"] = "special_candidate"
                slot["evidence"].append("rank_line_above_regular_grid")
        # 普通网格上方的稀疏特殊槽线可能被全图库存峰值压成单行。
        # 只在既有网格锚定的局部ROI重算峰值，不降低全图阈值或补造空槽。
        # 以下比例仅限定候选搜索窗口，不是已普遍验证的精确UI槽位尺度。
        upper = max(0, round(top_grid - span * 1.8))
        lower = min(height, round(top_grid - span * 0.55))
        roi_left = max(0, round(left_grid - span * 0.3))
        roi_right = min(width, round(right_grid + span * 0.3))
        blue_data = mask.tobytes()
        local_density = [
            blue_data[y * width + roi_left : y * width + roi_right].count(255)
            for y in range(upper, lower)
        ]
        for local_top, local_bottom in _find_bands(local_density):
            top, bottom = upper + local_top, upper + local_bottom
            if bottom - top > span * 0.15:
                continue
            thickness = _col_thickness(mask, max(0, top - 2), min(height, bottom + 3))
            segments = _contig(
                [x for x in range(roi_left, roi_right) if thickness[x]],
                gap=3,
                min_w=max(8, span * 0.6),
            )
            for left, right in segments:
                observed_span = right - left + 1
                if not span * 0.6 <= observed_span <= span * 1.4:
                    continue
                center = (left + right) / 2
                box = [
                    (center - observed_span * 0.75) / width,
                    (top - observed_span * 0.8) / height,
                    (center + observed_span * 0.75) / width,
                    (bottom + observed_span * 0.12) / height,
                ]
                # 截到图边的候选不可凭剩余细线补成完整卡片范围。
                if min(box) <= 0 or max(box) >= 1:
                    continue
                if any(
                    s["kind"] == "special_candidate"
                    and s["box"][0] <= center / width <= s["box"][2]
                    and s["box"][1] <= (top + bottom) / 2 / height <= s["box"][3]
                    for s in result["slots"]
                ):
                    continue
                anchor = [left / width, top / height, right / width, bottom / height]
                result["slots"].append(
                    {
                        "id": f"upper-rank-slot-{top}-{left}",
                        "box": box,
                        "anchor_box": anchor,
                        "line_box": list(anchor),
                        "extent": "estimated_from_rank_line",
                        "zone": "equipment_candidate",
                        "kind": "special_candidate",
                        "content_state": "rank_marks_observed",
                        "evidence": ["upper_roi_local_blue_band"],
                    }
                )
        warm = warm_mask(im)
        data = warm.tobytes()
        densities = [data[y * width : (y + 1) * width].count(255) for y in range(height)]
        for y0, y1 in _find_bands(densities):
            if not top_grid - span <= y0 <= bottom_grid:
                continue
            thickness = _col_thickness(warm, max(0, y0 - 2), min(height, y1 + 3))
            segments = _contig(
                [x for x, n in enumerate(thickness) if n and x > right_grid], 3, max(8, span * 0.2)
            )
            for (a, b), (c, d) in zip(segments, segments[1:]):
                if not span * 0.9 <= d - a <= span * 1.8 or c - b < span * 0.2:
                    continue
                result["slots"].append(
                    {
                        "id": f"side-frame-{y0}-{a}",
                        "box": [
                            a / width,
                            max(0, y0 - span * 0.7) / height,
                            d / width,
                            min(height, y1 + span * 0.15) / height,
                        ],
                        "anchor_box": [a / width, y0 / height, d / width, y1 / height],
                        "extent": "estimated_from_warm_edge_pair",
                        "zone": "equipment_candidate",
                        "kind": "special_candidate",
                        "content_state": "unknown",
                        "evidence": ["paired_warm_edges_right_of_regular_grid"],
                    }
                )
    result["slots"] = _merge_slot_evidence(result["slots"])
    for zone in ("equipment_candidate", "inventory_candidate"):
        boxes = [s["box"] for s in result["slots"] + result["rank_lines"] if s["zone"] == zone]
        if boxes:
            result["regions"][zone] = [
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            ]
    if not result["slots"]:
        result["coverage"]["reasons"].append("no_closed_frames_observed")
    if any(
        min(s["box"][0], s["box"][1], 1 - s["box"][2], 1 - s["box"][3]) < 0.015
        for s in result["slots"]
    ):
        result["coverage"]["reasons"].append("frame_near_image_edge")
    return result


def upgrade_slots(image: Image.Image, rows: list, layout: dict, *, melee: bool) -> list[dict]:
    """用两排独立的原图等级线定位升级槽，返回候选裁图及各槽自己的像素观察。"""
    equipment = [row for row in rows if not row.get("is_inventory")]
    regular = [
        (index, row)
        for index, row in enumerate(equipment)
        if len(row.get("grid") or []) >= CARD_COLS
        and sum(n > 0 for n in row.get("counts", [])[:CARD_COLS]) >= 2
    ]
    if len(regular) != 2 or any(
        reason.endswith("_budget_exceeded")
        for reason in layout.get("coverage", {}).get("reasons", [])
    ):
        return []
    (upper_i, upper), (lower_i, lower) = regular
    width, height = upper["image_size"]
    grid = upper["grid"][:CARD_COLS]
    pitch = upper["pitch_col"]
    row_step = (sum(lower["band"]) - sum(upper["band"])) / 2
    if (
        (width, height) != tuple(lower["image_size"])
        or pitch <= 0
        or any(abs(x - y) > pitch * 0.10 for x, y in zip(grid, lower["grid"]))
        or not 0.40 <= row_step / pitch <= 0.70
    ):
        return []
    upper_y, lower_y = (sum(row["band"]) / 2 for row in (upper, lower))
    candidates = []

    def add(slot_id, kind, cx, cy, *, extents=(-0.49, -0.45, 0.49, 0.065), rank_position=None):
        x0, y0, x1, y1 = extents
        box = [
            (cx + x0 * pitch) / width,
            (cy + y0 * pitch) / height,
            (cx + x1 * pitch) / width,
            (cy + y1 * pitch) / height,
        ]
        if min(box) <= 0 or max(box) >= 1:
            return
        candidates.append(
            {
                "id": slot_id,
                "kind": kind,
                "box": box,
                "zone": "equipment_candidate",
                "extent": "upgrade_grid_crop",
                "pips_position": rank_position,
                "rank_center": [cx, cy],
            }
        )

    for index, y in ((upper_i, upper_y), (lower_i, lower_y)):
        row_number = 1 if index == upper_i else 2
        for column, x in enumerate(grid, 1):
            add(f"mod-{row_number}-{column}", "regular", x, y, rank_position=[index, column - 1])

    side_x = grid[-1] + pitch
    if melee:
        special_y = upper_y - row_step
        add("stance", "stance", grid[1], special_y)
        add("exilus", "exilus", grid[2], special_y)
        add("arcane", "arcane", side_x, special_y, extents=(-0.43, -0.48, 0.50, 0.12))
    else:
        add("exilus", "exilus", side_x, (upper_y + lower_y) / 2)
        add("arcane", "arcane", side_x, upper_y, extents=(-0.44, -0.68, 0.44, -0.17))

    # 架势、扩展槽可能独占一排。从原图中的该槽局部重新找等级线，
    # 避免用普通四列的豆数替代，也避开全图行峰值对小图单槽的压制。
    rgb = image.convert("RGB")
    mask = lit_mask(rgb.resize((width, height), Image.Resampling.LANCZOS))
    hsv = rgb.convert("HSV")
    gray = rgb.convert("L")
    for slot in candidates:
        bounds = [round(n * size) for n, size in zip(slot["box"], image.size * 2)]
        slot["source_bounds"] = bounds
        slot["source_size"] = image.size
        if slot["kind"] == "arcane":
            slot.pop("rank_center")
            if _has_padlock(gray.crop(bounds), "arcane"):
                slot["visual_mark"] = "padlock"
            continue
        slot["capacity_badge"] = _slot_capacity_badge(hsv, slot["box"])
        cx, cy = slot.pop("rank_center")
        position = slot["pips_position"]
        if position:
            row = equipment[position[0]]
            col = position[1]
            slot["rank_observation"] = {"count": row["counts"][col], "maxed": row["maxed"][col]}
            if (
                not row["counts"][col]
                and not row["maxed"][col]
                and not slot["capacity_badge"]["color"]
            ):
                if _has_empty_badge(gray.crop(slot["capacity_badge"]["bounds"])):
                    slot["visual_mark"] = "empty_frame"
            continue
        left, right = round(cx - pitch * 0.46), round(cx + pitch * 0.46)
        crop = mask.crop((left, round(cy - pitch * 0.09), right, round(cy + pitch * 0.08)))
        cw, ch = crop.size
        pixels = crop.tobytes()
        signals = []
        for top, bottom in _find_bands(
            [pixels[y * cw : (y + 1) * cw].count(255) for y in range(ch)]
        ):
            thick = _col_thickness(crop, top, min(ch, bottom + 1))
            span = upper["card_w"]
            count, _ = _count_in_cell(thick, cw / 2, span, cw)
            ink, _, full = _cell_ink(thick, cw / 2, span, cw)
            if count > 0 and (full or ink >= 0.18):
                signals.append({"count": count, "maxed": full})
        if len(signals) == 1:
            slot["rank_observation"] = signals[0]
        elif slot["kind"] == "exilus" and not slot["capacity_badge"]["color"]:
            if _has_padlock(gray.crop(bounds), "exilus"):
                slot["visual_mark"] = "padlock"
    return candidates


def _has_empty_badge(badge: Image.Image) -> bool:
    """有边框和右侧极性图形，数字窗口无可见笔画。无图标的暗块留未知。"""
    if min(badge.size) < 9:
        return False
    px = badge.resize((30, 24), Image.Resampling.BILINEAR).load()

    def peak(x0, y0, x1, y1):
        return max(px[x, y] for x in range(x0, x1) for y in range(y0, y1))

    number = peak(12, 7, 20, 16)
    return (
        number <= 84
        and peak(22, 5, 29, 13) >= number + 38
        and peak(4, 8, 10, 16) >= number + 16
        and peak(13, 1, 26, 5) >= number + 20
    )


@lru_cache(maxsize=1)
def _padlock_mask():
    from PIL import ImageDraw

    icon = Image.new("L", (64, 64))
    d = ImageDraw.Draw(icon)
    d.rounded_rectangle((16, 3, 48, 35), radius=15, fill=255)
    d.rounded_rectangle((22, 9, 42, 32), radius=10, fill=0)
    d.rounded_rectangle((10, 26, 54, 59), radius=10, fill=255)
    d.ellipse((26, 34, 38, 46), fill=0)
    d.rectangle((29, 43, 35, 51), fill=0)
    mask = icon.resize((26, 32), Image.Resampling.LANCZOS).get_flattened_data()
    ink = tuple(i for i, v in enumerate(mask) if v >= 235)
    background = tuple(i for i, v in enumerate(mask) if v <= 20)
    shackle = tuple(i for i in background if 8 <= i // 26 <= 12 and 11 <= i % 26 <= 14)
    keyhole = tuple(i for i in background if 20 <= i // 26 <= 24 and 11 <= i % 26 <= 14)
    return ink, background, shackle, keyhole


def _has_padlock(tile: Image.Image, kind: str) -> bool:
    """以锁身、锁梁孔和钥匙孔的局部对比确认锁标，位置随槽型变化。"""
    if tile.height < 45:
        return False
    height = 105
    width = round(tile.width * height / tile.height)
    tile = tile.resize((width, height), Image.Resampling.LANCZOS)
    if kind == "exilus":
        positions = product(range(5, 15, 1), range(7, 21, 2), (6, 7, 8, 9, 10, 11))
    else:
        positions = product(range(38, 57, 2), range(11, 33, 2), (8, 10, 12, 14, 16, 18))
    ink, background, shackle, keyhole = _padlock_mask()
    for px, py, scale in positions:
        x, y = round(width * px / 100), round(height * py / 100)
        w = round(width * scale / 100)
        h = round(w * 1.12)
        pixels = (
            tile.crop((x, y, x + w, y + h))
            .resize((26, 32), Image.Resampling.BILINEAR)
            .get_flattened_data()
        )
        foreground = sum(pixels[i] for i in ink) / len(ink)
        edge = foreground - sum(pixels[i] for i in background) / len(background)
        if edge < 16:
            continue
        if any(
            foreground - sum(pixels[i] for i in hole) / len(hole) < 17
            for hole in (shackle, keyhole)
        ):
            continue
        mean = sum(pixels) / len(pixels)
        spread = (sum((p - mean) ** 2 for p in pixels) / len(pixels)) ** 0.5
        if edge >= 1.15 * spread:
            return True
    return False


def _slot_capacity_badge(hsv: Image.Image, box: list[float]) -> dict:
    """读卡框内右上角的数字区。铜色和白色同属未调整容量的底色。"""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    bounds = [
        round((x0 + w * 0.77) * hsv.width),
        round((y0 + h * 0.10) * hsv.height),
        round((x0 + w * 0.89) * hsv.width),
        round((y0 + h * 0.36) * hsv.height),
    ]
    counts: Counter = Counter()
    crop = hsv.crop(bounds)
    for hue, saturation, value in crop.getdata():
        if (hue <= 8 or hue >= 248) and saturation >= 150 and value >= 115:
            counts["红"] += 1
        elif 40 <= hue <= 115 and saturation >= 100 and value >= 150:
            counts["绿"] += 1
        elif (saturation <= 55 and value >= 205) or (
            9 <= hue <= 25 and 65 <= saturation <= 150 and value >= 155
        ):
            counts["白"] += 1
    color, n = max(counts.items(), key=lambda item: item[1], default=(None, 0))
    if counts["绿"] >= max(5, counts["红"] * 2, counts["白"] * 0.3):
        return {"color": "绿", "counts": dict(counts), "bounds": bounds}
    if counts["红"] >= max(5, counts["绿"] * 2, counts["白"] * 0.3):
        return {"color": "红", "counts": dict(counts), "bounds": bounds}
    if n < max(5, crop.width * crop.height * 0.025) or n < (sum(counts.values()) - n) * 1.15:
        color = None
    return {"color": color, "counts": dict(counts), "bounds": bounds}


def count_arcane_rank(image: Image.Image, name_box: dict, *, slot_box=None) -> dict:
    """在名称框下或已核对的赋能槽下部读取五个菱形，轮廓不算点亮。"""
    result = {"source": "arcane_diamond_pixels", "rank": None, "reason": "unresolved"}
    width, height = image.size
    if not width or not height:
        return result
    try:
        if name_box:
            x, y, h, w = [float(name_box[k]) / 1000 for k in ("x", "y", "h", "w")]
            if not (0 < x < 1 and 0 < y < 1 and 0 < h < 0.2 and 0 < w < 0.3):
                return result
            text_height = h * height
            half_width = max(w * 0.85, 4 * text_height / width)
            region = (x - half_width, y + h * 0.45, x + half_width, y + h * 2.85)
        if slot_box is not None:
            left, top, right, bottom = map(float, slot_box)
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                return result
            if name_box:
                if not (left <= x <= right and top <= y <= bottom):
                    return result
                x0, y0, x1, y1 = region
                region = (max(left, x0), max(top, y0), min(right, x1), min(bottom, y1))
            else:
                # 用已定位的槽底刻度区，排除名称上方的大图标。
                span = bottom - top
                text_height = span * 0.19 * height
                region = (left, top + span * 0.55, right, bottom)
            result["anchor"] = "verified_arcane_slot"
        elif not name_box:
            return result
    except (KeyError, TypeError, ValueError):
        return result
    x0, y0, x1, y1 = region
    bounds = (
        max(0, int(x0 * width)),
        max(0, int(y0 * height)),
        min(width, math.ceil(x1 * width)),
        min(height, math.ceil(y1 * height)),
    )
    if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
        return result
    crop = image.crop(bounds).convert("RGB")
    cw, ch = crop.size
    background = _median(crop.convert("L").get_flattened_data())

    def warm(pixel):
        r, g, b = pixel
        return r > g * 0.9 and (
            (r > 70 and g > 60 and r > b * 1.08 and g > b * 1.02)
            or (r - b >= 4 and g >= b - 2 and (r + 2 * g + b) / 4 >= background + 12)
        )

    mask = Image.new("L", crop.size)
    mask.putdata([255 if warm(pixel) else 0 for pixel in crop.getdata()])
    # 保留相邻刻度之间的窄缝，闭合滤波会把靠得近的菱形粘成同一连通块。
    todo = {(xx, yy) for yy in range(ch) for xx in range(cw) if mask.getpixel((xx, yy))}
    boxes = []
    while todo:
        seed = todo.pop()
        stack, component = [seed], [seed]
        while stack:
            xx, yy = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    point = (xx + dx, yy + dy)
                    if point in todo:
                        todo.remove(point)
                        component.append(point)
                        stack.append(point)
        xs, ys = zip(*component)
        left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
        bw, bh = right - left + 1, bottom - top + 1
        if (
            min(bw, bh) < max(5, text_height * 0.35)
            or not (0.6 <= bw / bh <= 1.4)
            or bh > text_height * 1.1
            or left == 0
            or top == 0
            or right == cw - 1
            or bottom == ch - 1
            or any(
                mask.getpixel((xx, yy))
                for xx in (left + round(bw * 0.12), right - round(bw * 0.12))
                for yy in (top + round(bh * 0.12), bottom - round(bh * 0.12))
            )
        ):
            continue
        center = [
            crop.getpixel((xx, yy))
            for yy in range(top + round(bh * 0.35), top + round(bh * 0.65) + 1)
            for xx in range(left + round(bw * 0.35), left + round(bw * 0.65) + 1)
        ]
        ratio = sum(warm(pixel) for pixel in center) / len(center)
        boxes.append({"box": [left, top, bw, bh], "center_fill": ratio})
    # 中心亮块可能与轮廓断开；同一菱形内的子块不是另一颗刻度。
    boxes = [
        item
        for item in boxes
        if not any(
            outer is not item
            and outer["box"][0] <= item["box"][0]
            and outer["box"][1] <= item["box"][1]
            and outer["box"][0] + outer["box"][2] >= item["box"][0] + item["box"][2]
            and outer["box"][1] + outer["box"][3] >= item["box"][1] + item["box"][3]
            and outer["box"][2] * outer["box"][3] > item["box"][2] * item["box"][3]
            for outer in boxes
        )
    ]
    boxes.sort(key=lambda item: item["box"][0])
    result.update(bounds=list(bounds), diamonds=boxes)
    if len(boxes) != 5:
        result["reason"] = "five_diamonds_not_resolved"
        return result
    centers = [(b["box"][0] + b["box"][2] / 2, b["box"][1] + b["box"][3] / 2) for b in boxes]
    heights = [b["box"][3] for b in boxes]
    pitch = _median([b[0] - a[0] for a, b in zip(centers, centers[1:])])
    median_height = _median(heights)
    if (
        max(c[1] for c in centers) - min(c[1] for c in centers) > median_height * 0.38
        or any(abs(h - median_height) > median_height * 0.23 for h in heights)
        or not median_height * 0.9 < pitch < median_height * 1.8
        or any(abs(b[0] - a[0] - pitch) > pitch * 0.2 for a, b in zip(centers, centers[1:]))
    ):
        result["reason"] = "nonuniform_diamond_row"
        return result
    fills = [b["center_fill"] for b in boxes]
    if any(0.2 < value < 0.65 for value in fills):
        result["reason"] = "diamond_center_ambiguous"
        return result
    # 低像素菱形的空心轮廓可能挤进中心取样区。保留观察，等待更清晰的原图。
    if min(heights) < 12:
        result["reason"] = "diamonds_too_small"
        return result
    rank = sum(value >= 0.65 for value in fills)
    if [value >= 0.65 for value in fills] != [index < rank for index in range(5)]:
        result["reason"] = "diamond_fill_sequence"
        return result
    result.update(rank=rank, reason="resolved")
    return result


def equipment_tiles(
    image: Image.Image,
    rows: list,
    layout: dict,
    *,
    melee: Optional[bool] = None,
    badges=False,
    slot_ids=None,
) -> tuple:
    """由实际等级网格/侧槽生成独立裁图；不读取卡名、容量或测试答案。"""
    if melee is not None:
        candidates = upgrade_slots(image, rows, layout, melee=melee)
        if slot_ids is not None:
            candidates = [slot for slot in candidates if slot["id"] in slot_ids]
        return _render_slot_tiles(image, candidates, badges=badges)

    candidates = []
    for ri, row in enumerate(r for r in rows if not r.get("is_inventory")):
        size, band, grid = row.get("image_size"), row.get("band"), row.get("grid")
        if not size or not band or not grid or not row.get("card_w"):
            continue
        width, height = size
        span = row["card_w"]
        counts = row.get("counts") or []
        active = sum(n > 0 for n in counts)
        for ci, cx in enumerate(grid):
            if ci >= len(counts) or (active < 3 and counts[ci] == 0):
                continue
            box = [
                max(0, (cx - span * 0.78) / width),
                max(0, (band[0] - span * 0.84) / height),
                min(1, (cx + span * 0.78) / width),
                min(1, (band[1] + span * 0.14) / height),
            ]
            candidates.append(
                {
                    "box": box,
                    "pips_position": [ri, ci],
                    "extent": "estimated_from_pixel_grid",
                    "kind": "regular_candidate",
                }
            )
    for slot in layout.get("slots", []):
        if slot.get("zone") != "equipment_candidate" or slot.get("kind") != "special_candidate":
            continue
        box = slot["box"]
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if any(
            b["box"][0] <= cx <= b["box"][2] and b["box"][1] <= cy <= b["box"][3]
            for b in candidates
        ):
            continue
        candidates.append(
            {
                "box": list(box),
                "extent": slot.get("extent", "observed_edges"),
                "kind": "special_candidate",
            }
        )
    candidates.sort(key=lambda c: (round(c["box"][1], 2), c["box"][0]))
    return _render_slot_tiles(image, candidates)


def _render_slot_tiles(image: Image.Image, candidates: list[dict], *, badges=False) -> tuple:
    from PIL import ImageDraw, ImageFont

    if not candidates or len(candidates) > 16:
        return None, []
    cell_w, cell_h = (185, 142) if badges else (470, 248)
    header, columns = 32, 3
    sheet = Image.new(
        "RGB",
        (
            columns * cell_w,
            ((len(candidates) + columns - 1) // columns) * cell_h,
        ),
        (12, 12, 12),
    )
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=24)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    rgb = image.convert("RGB")
    width, height = rgb.size
    for index, tile in enumerate(candidates):
        tile.update(
            id=tile.get("id", f"tile-{index + 1}"),
            label=f"T{index + 1}",
            zone="equipment_candidate",
            content_state="crop_observation",
            evidence=["isolated_pixel_grid_crop"],
        )
        left, top, right, bottom = tile["box"]
        bounds = [
            round(left * width),
            round(top * height),
            round(right * width),
            round(bottom * height),
        ]
        badge = tile.get("capacity_badge", {})
        ranks = tile.get("rank_observation", {})
        digit_crop = bool(badges and badge and (badge.get("color") or ranks.get("count")))
        source = badge["bounds"] if digit_crop else bounds
        crop = rgb.crop(source)
        # 放大小图只提升可读性，不生成新文字。统一缩放，每个模型收到同一张拼图。
        scale = min((cell_w - 42) / crop.width, (cell_h - 42) / crop.height)
        crop = crop.resize(
            (round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS
        )
        x, y = (index % columns) * cell_w, (index // columns) * cell_h
        draw.text((x + 18, y + 3), tile["label"], font=font, fill="white")
        x, y = x + (cell_w - crop.width) // 2, y + header
        sheet.paste(crop, (x, y))
        tile["source_bounds"] = bounds
        tile["observation_bounds"] = source
        tile["source_size"] = image.size
        tile["sheet_size"] = sheet.size
        tile["sheet_box"] = [x, y, x + crop.width, y + crop.height]
        tile["digit_crop"] = digit_crop
    return sheet, candidates
