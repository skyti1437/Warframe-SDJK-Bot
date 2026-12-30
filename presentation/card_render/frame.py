"""背景、标题和页脚。各套布局共享同一个字形检查和像素预算。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .. import render as R, workshop
from .context import OUTER, Card
from .labels import category
from .layout import Body, Layout
from .measure import Grid


@dataclass(frozen=True, slots=True)
class Canvas:
    image: Any
    draw: Any
    height: int
    top: int
    text: int
    bullet: int
    number: int
    edge: int

    def baseline(self, font, yc):
        d = self.draw
        v = getattr(font, "_wf_midline", None)
        if v is None:
            bb = d.textbbox((0, 0), "国Ag", font=font, anchor="la")
            v = (bb[1] + bb[3]) / 2
            try:
                font._wf_midline = v
            except AttributeError:
                pass
        return yc - v


def background(card: Card, grid: Grid, height: int, head: int) -> Canvas:
    Wp, Hp = grid.width * R.SS, height * R.SS
    img = R._gradient_background(Wp, Hp)
    if R._THEME["bg_image"] is not None:
        img = workshop.backdrop(img, R._THEME) or R._with_bg_image(
            img,
            R._THEME["bg_image"],
            R._THEME["bg_dim"],
            R._THEME["bg_fit"],
            R._THEME["bg_pos"],
            R._THEME["bg_scale"],
            R._THEME["bg_focus"],
            R._THEME["bg_tail"],
        )
    d = (
        card.guarded_fonts.guard_draw(img)
        if card.guarded_fonts is not None
        else R.ImageDraw.Draw(img)
    )
    by = (OUTER + 30 + head) * R.SS
    x_text = grid.left + 28 * R.SS
    x_bullet = grid.left + 10 * R.SS
    x_num_text = grid.left + 50 * R.SS
    x_right = grid.right - 6 * R.SS

    return Canvas(img, d, height, by, x_text, x_bullet, x_num_text, x_right)


def header(card: Card, grid: Grid, body: Body, canvas: Canvas) -> None:
    d, img = canvas.draw, canvas.image
    if not body.deck:
        # —— 外框：Orokin 切角金框 + 四角金饰 ——
        box = (
            OUTER * R.SS,
            OUTER * R.SS,
            (grid.width - OUTER) * R.SS,
            (canvas.height - OUTER) * R.SS,
        )
        R._chamfer(d, box, 22 * R.SS, outline=R.GOLD_DIM, width=2 * R.SS)
        for cx, cy, sx, sy in (
            (box[0], box[1], 1, 1),
            (box[2], box[1], -1, 1),
            (box[0], box[3], 1, -1),
            (box[2], box[3], -1, -1),
        ):
            L = 30 * R.SS
            d.line([(cx, cy + sy * L), (cx + sx * L, cy)], fill=R.GOLD_BRIGHT, width=3 * R.SS)
    title = card.title
    if body.deck:
        body.deck.header(img, d, title, card.page_chip)
    else:
        # —— 头部：栏目名+ 标题 + 页码胶囊 + 分隔线 ——
        y0 = (OUTER + 30) * R.SS
        kf = card.fonts.family.get("bold", 18)
        kx = grid.left
        tx = kx
        for ch in category(card.slug):
            d.text((kx, y0), ch, font=kf, fill=card.accent)
            kx += R._tlen(d, kf, ch) + 3 * R.SS
        pf = card.fonts.family.get("bold", 24)
        chip_w = (R._tlen(d, pf, card.page_chip) + 34 * R.SS) if card.page_chip else 0
        title_right = grid.right - 3 * R.SS - (chip_w + 20 * R.SS if card.page_chip else 0)
        t_font = None
        for _sz in (R.FS_TITLE, 40, 36, 32, 29):
            t_font = card.fonts.family.get("bold", _sz)
            if R._tlen(d, t_font, title) <= title_right - tx:
                break
        else:
            title = R._fit_title(d, t_font, title, title_right - tx)
        # Draw a small chart in free header space. It never competes with
        # the title, pagination, user logos or custom image backgrounds.
        free = title_right - max(kx, tx + R._tlen(d, t_font, title))
        if free >= 275 * R.SS and R._THEME["bg_image"] is None:
            cx, cy = title_right - 92 * R.SS, y0 + 39 * R.SS

            def xy(dx, dy):
                return cx + dx * R.SS, cy + dy * R.SS

            for rx, ry in ((64, 24), (87, 33), (33, 33)):
                d.ellipse([xy(-rx, -ry), xy(rx, ry)], outline=R.PANEL_LINE, width=R.SS)
            d.line([xy(-126, 27), xy(74, -28)], fill=R.GOLD_DIM, width=R.SS)
            for x, y, size, color in (
                (-86, 16, 3, R.TEAL),
                (-61, -20, 2, R.GOLD),
                (51, -14, 3, R.GOLD),
                (-144, -24, 1, R.INK_DIM),
                (-111, 4, 1, R.GOLD),
                (83, 18, 1, R.TEAL),
                (-38, 31, 1, R.INK_DIM),
                (-133, 30, 1, R.GOLD),
                (27, -33, 1, R.INK_DIM),
            ):
                d.ellipse([xy(x - size, y - size), xy(x + size, y + size)], fill=color)
            top, low, right, left = xy(0, -30), xy(0, 30), xy(20, 0), xy(-20, 0)
            d.polygon([top, left, low, right], fill=R.BG_TOP, outline=R.TEAL, width=2 * R.SS)
            d.polygon([top, xy(0, 7), left], fill=R.TEAL)
            d.polygon([top, xy(0, 7), right], fill=R.GOLD_DIM)
            d.line([left, xy(0, 7), right], fill=R.GOLD_BRIGHT, width=R.SS)

        ty_title = y0 + 28 * R.SS
        d.text((tx, ty_title), title, font=t_font, fill=R.INK)
        if card.page_chip:
            ch_y0, ch_y1 = ty_title + 8 * R.SS, ty_title + 52 * R.SS
            d.rounded_rectangle(
                [grid.right - chip_w, ch_y0, grid.right, ch_y1],
                radius=22 * R.SS,
                fill=R._tint(card.accent, 40),
                outline=card.accent,
                width=R.SS,
            )
            d.text(
                (
                    grid.right - chip_w / 2 - R._tlen(d, pf, card.page_chip) / 2,
                    canvas.baseline(pf, (ch_y0 + ch_y1) / 2),
                ),
                card.page_chip,
                font=pf,
                fill=R.INK,
            )
        rule_y = y0 + 98 * R.SS
        d.line([(grid.left, rule_y), (grid.right, rule_y)], fill=R.HAIR, width=R.SS)
        d.rectangle(
            [grid.left, rule_y - R.SS, grid.left + 72 * R.SS, rule_y + 2 * R.SS], fill=card.accent
        )


def footer(card: Card, grid: Grid, layout: Layout, canvas: Canvas) -> None:
    d, img = canvas.draw, canvas.image
    # —— 底部：平台 + 来源（左）· 水印（右）——
    fy = canvas.top + (layout.height + 26) * R.SS
    if R._THEME["layout"] in ("void", "prism") and R._THEME["bg_image"] is not None:
        R._translucent_fill(
            img,
            (grid.left - 11 * R.SS, fy, grid.right + 11 * R.SS, fy + 65 * R.SS),
            R.BG_BOT,
            0.82,
            6 * R.SS,
        )
    d.line([(grid.left, fy), (grid.right, fy)], fill=R.HAIR, width=R.SS)
    prism = R._THEME["layout"] == "prism"
    sf_ = card.fonts.family.get("regular", 30 if prism else 20)
    fyc = fy + 34 * R.SS
    left = " · ".join(x for x in ([card.plat_chip] if card.plat_chip else []) + card.foot_notes)
    wm = f"{R.CARD_BRAND} {R.WATERMARK_VERSION}"
    wm_font = card.fonts.family.get("bold", 28 if prism else 18)
    wm = workshop.mark(wm, d, wm_font, (grid.right - grid.left) * 0.52, R._tlen)
    wm_left = grid.right - R._tlen(d, wm_font, wm)
    footer_right = wm_left
    logo = R._visible_logo() if workshop.current().badge else None
    if logo is not None:
        # Reserve a column immediately before the wordmark. Size the badge first,
        # then ellipsize the notes, never the brand. Do not scale a very wide
        # transparent image beyond the footer just to meet the height target.
        logo_right = int(wm_left - 14 * R.SS)
        box_w = max(1, int((logo_right - grid.left) / 3))
        box_h = round(40 * R.SS * R._THEME["logo_scale"] / 100)
        footer_right = R._paste_logo(img, logo, logo_right, fyc, box_h, box_w)
    if left:
        left = R._fit_title(
            d, sf_, " ".join(left.splitlines()), footer_right - grid.left - 20 * R.SS
        )
        d.text((grid.left, canvas.baseline(sf_, fyc)), left, font=sf_, fill=R.INK_FAINT)
    d.text((grid.right, fyc), wm, font=wm_font, fill=R.INK_FAINT, anchor="rm")
