"""卡片渲染入口。解析、量宽、换行、分组、绘制和编码按顺序执行。"""

from __future__ import annotations

import random

from .. import render as R
from . import context, frame, layout, measure, paint, panels, rows


def render(
    renderer: R.ImageRenderer,
    title: str,
    lines: list[str],
    footer: str,
    *,
    semantic=None,
    fonts=None,
    classic=False,
) -> str | None:
    palette = renderer.lab_card_layout
    if palette not in R.card_palette.LAYOUTS:
        palette = "atlas"
    renderer._select_palette(palette)
    # A large card may need the compact geometry. Keep the chosen colours.
    atlas = not classic and palette in ("atlas", "void", "prism")
    card = context.describe(renderer, title, lines, footer, semantic, fonts, atlas)
    if card is None:
        return None
    stats = measure.collect(card, lines)
    grid = measure.columns(card, stats)
    body = None
    if atlas and palette == "prism":
        from ..lab_cards.prism import prepare

        planned = prepare(card, lines, grid)
        if planned is not None:
            grid, body = planned
    if body is None:
        body = layout.prepare(card, stats, grid, rows.expand(card, stats, grid))
    flow = layout.arrange(body.rows, bounty=renderer._bounty_mode, atlas=atlas)
    head = getattr(body.deck, "head", 184) if atlas else 128
    height = 2 * context.OUTER + 30 + head + flow.height + 26 + 70
    if grid.width * height * R.SS**2 > R.MAX_CANVAS_PIXELS:
        if atlas:
            return render(
                renderer, title, lines, footer, semantic=semantic, fonts=fonts, classic=True
            )
        R._LOGGER.warning(
            "卡片排版后画布 %dx%d 超过像素预算，已降级文字",
            grid.width * R.SS,
            height * R.SS,
        )
        return None

    canvas = frame.background(card, grid, height, head)
    frame.header(card, grid, body, canvas)
    align = panels.paint(card, grid, body, flow, canvas)
    paint.paint(card, stats, grid, body, flow, canvas, align)
    frame.footer(card, grid, flow, canvas)
    img = canvas.image
    # 在缩小图片前释放画笔对大画布的引用。
    del canvas
    if R.SS == 2:
        # 2× BOX 先横后纵各做一次带舍入的两像素均值。横向完成即可释放原画布。
        img = img.reduce((2, 1))
        final = img.reduce((1, 2))
    else:
        final = img.resize((grid.width, height), R.Image.Resampling.BOX)
    img = None
    out = renderer.cache_dir / f"card_{random.randrange(1 << 40):010x}.png"
    R._save_flat_png(final, out, custom_background=R._THEME["bg_image"] is not None)
    final = None
    # 正式回复由 main 的交付/取消路径清理，预览由面板读取后删除。
    # 不能按数量抢删：图片组件只持有路径，前一回复可能还没完成上传。
    R._malloc_trim()
    return str(out)
