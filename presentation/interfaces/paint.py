"""先测量再绘制的布局解释器，不执行第三方脚本或表达式。"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from io import BytesIO
import time
import unicodedata

from PIL import Image, ImageDraw

from . import art
from .catalog import label
from .schema import require


@dataclass
class Box:
    height: int
    draw: object


def place(items, height):
    def draw(img, d, x, y):
        for child, dx, dy in items:
            child.draw(img, d, x + dx, y + dy)

    return Box(height, draw)


def stack(items, gap=0):
    result = []
    h = 0
    for child in items:
        if not child.height:
            continue
        if result:
            h += gap
        result.append((child, 0, h))
        h += child.height
    return place(result, h)


WIDTH = 1024
MARGIN = 40
MAX_HEIGHT = 9800


def _break_at(line, limit):
    """尽量让单位、百分比、短英文和右标点留在上一字符旁，极窄列仍向前推进。"""
    index = limit
    left, right = line[limit - 1], line[limit]
    if left.isascii() and right.isascii():
        gap = line.rfind(" ", max(1, limit // 2), limit + 1)
        if gap > 0:
            index = gap

    def unit(c):
        return c.isascii() and (c.isalnum() or c in ".,%/")

    if unit(left) and unit(right) and not right.isspace():
        pos = limit
        while pos > 0 and unit(line[pos - 1]):
            pos -= 1
        if pos > 0 and pos >= limit // 2:
            index = pos
    while index > 1 and (
        line[index] in "，。；：、！？％%）〉】》」』…”’)]},;!?"
        or line[index - 1] in "（【《「『〈“‘([{"
        or unicodedata.combining(line[index])
    ):
        index -= 1
    return index


class Painter:
    def __init__(self, pack, fonts, sheet, *, until=None):
        self.pack = pack
        self.fonts = fonts
        self.sheet = sheet
        self.until = time.monotonic() + 6 if until is None else until
        theme = pack.theme
        self.c = theme[theme["card"]]
        self.rule = art.tint(self.c["base"], self.c["ink"], 0.21)
        self.density = {"compact": 0, "normal": 1, "airy": 2}[theme["density"]]
        self.pad = (8, 13, 17)[self.density]
        self.radius = {"cut": -1, "square": 0, "soft": 14}[theme["corners"]]
        self.work = 0
        self.lengths = {}
        self.wraps = 0

    def check(self, weight=1):
        self.work += weight
        require(self.work < 64000 and time.monotonic() < self.until, "layout", "budget")

    def shape(self, d, rect, fill):
        if self.radius > 0:
            d.rounded_rectangle(rect, radius=self.radius, fill=fill)
        elif self.radius < 0:
            x, y, x1, y1 = rect
            n = min(14, (x1 - x) // 3, (y1 - y) // 3)
            d.polygon(
                ((x + n, y), (x1, y), (x1, y1 - n), (x1 - n, y1), (x, y1), (x, y + n)), fill=fill
            )
        else:
            d.rectangle(rect, fill=fill)

    def width(self, font, word):
        key = (font.size, id(font), word)
        if key not in self.lengths:
            self.lengths[key] = font.getlength(word)
        return self.lengths[key]

    def split(self, font, text, width):
        require(width >= font.size, "layout", "narrow")
        for segment in text.splitlines():
            line = segment.strip()
            if not line:
                continue
            while self.width(font, line) > width:
                self.check()
                lo, hi = 0, len(line)
                while hi - lo > 1:
                    mid = (lo + hi) // 2
                    if self.width(font, line[:mid]) <= width:
                        lo = mid
                    else:
                        hi = mid
                require(lo > 0, "layout", "narrow")
                lo = _break_at(line, lo)
                yield line[:lo].rstrip()
                self.wraps += 1
                line = line[lo:].lstrip()
            if line:
                yield line

    def text(
        self,
        value,
        width,
        *,
        size=28,
        tone="ink",
        bold=False,
        align="start",
        badge=False,
        emblem=False,
    ):
        value = str(value)
        self.check(len(value) + 1)
        require(len(value) <= 1024, "layout", "length")
        if not value:
            return Box(0, None)
        inset = 10 if badge else 0
        mark = 25 if emblem else 0
        avail = width - inset * 2 - mark - 4
        require(avail >= 20, "layout", "narrow")
        font = self.fonts.get("bold" if bold else "regular", min(size, avail) // 2)
        require(font is not None, "fonts", "missing_font")
        lines = tuple(self.split(font, value, avail))
        if not lines:
            return Box(0, None)
        step = font.size + 10
        h = step * len(lines) + (6 if badge else 0)
        ink = self.c[tone]

        def draw(_, d, x, y):
            if badge:
                length = min(width, int(max(self.width(font, t) for t in lines)) + 2 * inset + 4)
                left = (
                    x + {"start": 0, "center": (width - length) // 2, "end": width - length}[align]
                )
                d.rounded_rectangle(
                    (left, y, left + length, y + h),
                    radius=5,
                    fill=art.tint(self.c["surface"], ink, 0.08),
                )
            for j, line in enumerate(lines):
                left = x + 2 + inset
                spare = avail - int(self.width(font, line))
                left += {"start": 0, "center": spare // 2, "end": spare}[align]
                yp = y + j * step + step // 2 + (3 if badge else 0)
                if emblem and not j:
                    art.diamond(d, left + 9, yp, 8, ink)
                    art.diamond(d, left + 9, yp, 3, ink, fill=True)
                d.text((left + mark, yp), line, font=font, anchor="lm", fill=ink)

        return Box(h, draw)

    def horizontal(self, children, width, gap, weights=None):
        weights = weights or [1] * len(children)
        available = width - gap * (len(children) - 1)
        require(available >= len(children) * 24, "layout", "narrow")
        total = sum(weights)
        start = 0
        blocks = []
        for i, make in enumerate(children):
            left = available * start // total
            start += weights[i]
            cell = make(available * start // total - left)
            if cell.height:
                blocks.append((cell, left + gap * i))
        h = max((b.height for b, _ in blocks), default=0)
        return place([(b, x, (h - b.height) // 2) for b, x in blocks], h)

    def panel(self, child, width, inset=17):
        def draw(image, d, x, y):
            self.shape(
                d, (x, y, x + width - 1, y + child.height + 2 * inset - 1), self.c["surface"]
            )
            child.draw(image, d, x + inset, y + inset)

        return Box(child.height + 2 * inset, draw) if child.height else Box(0, None)

    def line(self, width, gap=4):
        return Box(
            1 + gap * 2,
            lambda _, d, x, y: d.line((x, y + gap, x + width - 1, y + gap), fill=self.rule),
        )

    def render_node(self, node, row, width, headers=False):
        self.check()
        kind = node["type"]
        if kind == "rule":
            return self.line(width, 1)
        if "field" in node:
            key = node["field"]
            title = label(key, self.sheet.lang)
            if headers:
                return self.text(
                    title, width, tone="muted", size=22, bold=True, align=node.get("align", "start")
                )
            value = row[key]
            if not value and node.get("if_present"):
                return Box(0, None)
            if not value:
                return self.text(
                    "—", width, tone="muted", size=22, align=node.get("align", "start")
                )
            size = {"title": 34, "caption": 24, "body": 28}[node.get("style", "body")]
            tone = node.get("tone", "ink")
            leaf = self.text(
                value,
                width,
                size=size,
                tone=tone,
                bold=size == 34 or kind == "countdown",
                align=node.get("align", "start"),
                badge=kind == "badge",
                emblem=kind == "emblem",
            )
            if node.get("label"):
                return stack(
                    [
                        self.text(
                            title, width, size=20, tone="muted", align=node.get("align", "start")
                        ),
                        leaf,
                    ],
                    1,
                )
            return leaf
        children = node["children"]
        gap = node.get("gap", 12 if kind == "row" else 8)
        if kind in ("stack", "panel"):
            inset = 14 if kind == "panel" else 0
            content = stack(
                (self.render_node(ch, row, width - inset * 2, headers) for ch in children), gap
            )
            return self.panel(content, width, inset) if inset else content
        columns = len(children) if kind == "row" else node.get("columns", 2)
        lines = []
        for i in range(0, len(children), columns):
            chunk = children[i : i + columns]
            lines.append(
                self.horizontal(
                    [lambda w, ch=ch: self.render_node(ch, row, w, headers) for ch in chunk],
                    width,
                    gap,
                    [ch.get("weight", 1) for ch in chunk],
                )
            )
        return stack(lines, gap)

    def heading(self, node, width):
        accent = self.c["accent"]
        style = node.get("decoration", "none")
        align = node.get("align", "start")
        reserve = 128 if style == "orbit" or node.get("image") else 0
        # 短标题维持字号。差几个字就能排进一行时让位给标题，长标题仍按词换行。
        title_width = width - reserve
        for size in (46, 44, 42, 40, 38, 36):
            font = self.fonts.get("bold", size // 2)
            require(font is not None, "fonts", "missing_font")
            if self.width(font, self.sheet.title) <= title_width - 4:
                break
        title = self.text(self.sheet.title, title_width, size=size, bold=True, align=align)
        h = max(108 if reserve else 86, title.height + 26)

        def draw(img, d, x, y):
            title.draw(img, d, x, y + (h - title.height) // 2)
            if "image" in node:
                with Image.open(BytesIO(self.pack.images[node["image"]])) as art_img:
                    art_img.thumbnail((106, 98), resample=Image.Resampling.LANCZOS)
                    img.paste(
                        art_img,
                        (x + width - 56 - art_img.width // 2, y + (h - art_img.height) // 2),
                        art_img,
                    )
            elif style == "orbit":
                cx, cy = x + width - 61, y + h // 2
                d.ellipse((cx - 36, cy - 36, cx + 36, cy + 36), outline=self.rule, width=2)
                d.ellipse((cx - 55, cy - 16, cx + 55, cy + 16), outline=accent, width=2)
                art.diamond(d, cx, cy, 12, accent, fill=True)
                art.diamond(d, cx + 36, cy - 12, 4, accent, fill=True)
            if style != "none":
                bottom = y + h - 2
                d.line((x, bottom, x + width - 1, bottom), fill=self.rule, width=2)
                if style == "rail":
                    for xx in (x + 8, x + width - 8):
                        art.diamond(d, xx, bottom, 6, accent, fill=True)
                else:
                    d.line(
                        (x, bottom, x + width // (2 if style == "split" else 10), bottom),
                        fill=accent,
                        width=3,
                    )

        return Box(h + 4, draw)

    def stats(self, keys, width):
        def stat(key, w):
            v = (
                len(self.sheet.rows)
                if key == "count"
                else sum(bool(r.get(key)) for r in self.sheet.rows)
            )
            title = label(key, self.sheet.lang)
            if self.sheet.page and self.sheet.page[1] > 1:
                title = {"zh": "本页", "tc": "本頁", "en": "Page · "}[self.sheet.lang] + title
            return self.panel(
                self.text(
                    f"{title}   {v}",
                    w - 20,
                    tone="accent",
                    size=24,
                    bold=True,
                    align="center",
                ),
                w,
                10,
            )

        return self.horizontal([lambda w, k=k: stat(k, w) for k in keys], width, 10)

    def group_name(self, title, width):
        text = self.text(title, width - 36, tone="accent", bold=True, size=30)

        def draw(img, d, x, y):
            art.diamond(d, x + 11, y + text.height // 2 + 3, 9, self.c["accent"])
            text.draw(img, d, x + 30, y + 3)

        return Box(text.height + 6, draw)

    def orbit_block(self, name, rows, spec, width, index):
        caption = self.text(name, 228, align="center", bold=True, size=26)
        parts = []
        for row in rows:
            if parts:
                parts.append(self.line(width - 322))
            parts.append(self.render_node(spec, row, width - 322))
        body = stack(parts, self.pad)
        h = max(body.height + 12, 180 + caption.height)
        reverse = index % 2 == 1

        def draw(img, d, x, y):
            self.check()
            orb_x = x + (width - 236 if reverse else 0)
            orb_y = y + (h - 172 - caption.height) // 2
            art.orbit(img, orb_x, orb_y, name, self.c)
            caption.draw(img, d, orb_x + 4, orb_y + 172)
            x0 = x + (width - 201 if reverse else 201)
            x1 = x + (width - 277 if reverse else 277)
            x2 = x + (width - 305 if reverse else 305)
            yy = y + (h - body.height) // 2
            for row in parts[::2]:
                mid = yy + row.height // 2
                art.diamond(d, x2, mid, 7, self.c["accent"], fill=True)
                d.line([(x0, orb_y + 86), (x1, mid), (x2, mid)], fill=self.rule, width=2)
                yy += row.height + self.pad * 2 + 9
            body.draw(img, d, x + (0 if reverse else 322), y + (h - body.height) // 2)

        return Box(h, draw)

    def list_block(self, spec, rows, mode, width, caption):
        if mode == "tiles":
            per = spec.get("columns", 2)
            columns = (width - (per - 1) * 14) // per
            blocks = []
            for idx in range(0, len(rows), per):
                parts = [
                    self.render_node(spec["row"], row, columns - 34)
                    for row in rows[idx : idx + per]
                ]
                h = max(p.height for p in parts)
                blocks.append(
                    place(
                        [
                            (self.panel(place([(p, 0, 0)], h), columns), n * (columns + 14), 0)
                            for n, p in enumerate(parts)
                        ],
                        h + 34,
                    )
                )
            return stack(blocks, 14)
        offset = 40 if mode == "timeline" else 0
        blocks = []
        if mode == "table" and caption:
            blocks.append(self.render_node(spec["row"], {}, width, True))
        for row in rows:
            if blocks:
                blocks.append(self.line(width, 0))
            content = self.render_node(spec["row"], row, width - offset)
            if offset:

                def draw(img, d, x, y, box=content):
                    mid = y + box.height // 2
                    d.line(
                        (x + 12, y - self.pad, x + 12, y + box.height + self.pad),
                        fill=self.rule,
                        width=2,
                    )
                    art.diamond(d, x + 12, mid, 8, self.c["accent"], fill=True)
                    box.draw(img, d, x + 40, y)

                content = Box(content.height, draw)
            blocks.append(content)
        return stack(blocks, self.pad)

    def collection(self, node, width):
        groups = OrderedDict()
        by = node.get("by")
        for row in self.sheet.rows:
            groups.setdefault(row[by] if by else None, []).append(row)
        result = []
        mode = node.get("mode", "list")
        if mode == "orbit" and (len(groups) > 7 or any(len(g) > 5 for g in groups.values())):
            mode = "list"
        for i, (name, group) in enumerate(groups.items()):
            if mode == "orbit":
                result.append(self.orbit_block(name, group, node["row"], width, i))
                continue
            if name is not None:
                result.append(self.group_name(name or "—", width))
            result.append(self.list_block(node, group, mode, width, i == 0))
        return stack(result, self.pad + 6)

    def body(self, node, width):
        items = list(self.sheet.intro)
        cols = node.get("columns", 1)
        style = node.get("style", "plain")
        slot = (width - 16 * (cols - 1)) // cols
        lines = []
        for i in range(0, len(items), cols):
            chunk = []
            for n, val in enumerate(items[i : i + cols]):
                cell = self.text(
                    val, slot - (32 if style == "rows" else 56 if style == "index" else 0)
                )
                if not cell.height:
                    continue
                if style == "rows":
                    cell = self.panel(cell, slot, 16)
                if style == "index":
                    no = self.text(f"{i + n + 1:02}", 52, size=20, tone="accent")
                    cell = place([(no, 0, 4), (cell, 56, 0)], max(cell.height, no.height + 4))
                chunk.append((cell, n * (slot + 16), 0))
            if chunk:
                lines.append(place(chunk, max(x[0].height for x in chunk)))
        return stack(lines, self.pad)

    def _layout(self):
        """先算出完整布局。安装复核与真实绘图共用同一套换行和高度检查。"""
        self.check(0)
        sheet = self.sheet
        layout = self.pack.docs["cards/" + sheet.route + ".json"]["layout"]
        width = WIDTH - 2 * MARGIN
        parts = []
        for node in layout["children"]:
            kind = node["type"]
            if kind == "heading":
                parts.append(self.heading(node, width))
                if sheet.route != "default":
                    parts.extend(self.text(v, width, tone="muted", size=24) for v in sheet.intro)
            elif kind == "stats":
                parts.append(self.stats(node["fields"], width))
            elif kind == "rule":
                parts.append(self.line(width))
            elif kind == "body":
                parts.append(self.body(node, width))
            else:
                parts.append(self.collection(node, width))
        if sheet.notes:
            parts.append(self.line(width))
            parts.append(
                stack([self.text(v, width, tone="muted", size=24) for v in sheet.notes], 4)
            )
        parts.append(self.line(width))
        footer = "  ·  ".join(
            filter(
                None,
                (
                    label("sample", sheet.lang) if sheet.sample else "",
                    sheet.footer,
                    ("%s / %s" % sheet.page) if sheet.page and sheet.page[1] > 1 else "",
                ),
            )
        )
        if footer:
            parts.append(self.text(footer, width, size=22, align="end", tone="muted"))
        final = stack(parts, self.pad + 5)
        height = final.height + 52
        require(0 < height <= MAX_HEIGHT, "layout", "height")
        self.check(0)
        return final, height

    def measure(self) -> int:
        return self._layout()[1]

    def render(self):
        final, height = self._layout()
        img = Image.new("RGB", (WIDTH, height), self.c["base"])
        try:
            final.draw(img, ImageDraw.Draw(img), MARGIN, 20)
            self.check()
            return img
        except BaseException:
            img.close()
            raise


def render(pack, fonts, sheet, *, until=None):
    return Painter(pack, fonts, sheet, until=until).render()
