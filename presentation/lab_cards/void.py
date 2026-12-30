"""Optional Void design for normal bot replies. Atlas stays the default."""

from __future__ import annotations

from .. import render as R
from ..card_render.labels import category
from . import Atlas, void_bands, void_marks
from .common import PAD, S, _center, _era, _panel, _px, _row


def _diamond(draw, x, y, r, stroke, fill=None):
    draw.polygon(
        [_px(x - r, y), _px(x, y - r), _px(x + r, y), _px(x, y + r)],
        outline=stroke,
        fill=fill,
        width=S,
    )


class VoidDeck(Atlas):
    head = 165

    def header(self, image, d, title, page):
        left, edge = PAD + 15, self.w - PAD
        custom = R._THEME["bg_image"] is not None
        if custom:
            R._translucent_fill(image, _px(PAD - 9, 13, edge + 9, 203), R.BG_TOP, 0.78, 9 * S)
        key = category(self.slug)
        cap = self.font(21, True)
        marker = self.font(21, True)
        token = "WARFRAME"
        body = self.width(token, marker)
        end = left + body + 56 + self.width(key, cap)
        if page:
            end += self.width(page, cap) + 47
        limit = edge - left - 8
        for size in (57, 51, 46, 39, 34, 30, 27):
            f = self.font(size, True)
            if self.width(title, f) <= limit:
                break
        else:
            title = R._fit_title(d, f, title, limit * S)
        free = edge - max(end, left + self.width(title, f))
        # Category artwork belongs to the command. The user's badge is a footer signature.
        void_marks.heading(image, d, self, title, edge, free)
        d.text(_px(left, 58), token, font=marker, fill=R.GOLD, anchor="lm")
        _diamond(d, left + body + 24, 58, 6, R.GOLD, R.GOLD)
        label = left + body + 50
        if end + 10 < edge:
            d.text(_px(label, 58), key, font=cap, fill=R.INK_DIM, anchor="lm")
        if page:
            px = min(end, edge)
            d.text(_px(px, 58), page, font=cap, fill=R.GOLD_BRIGHT, anchor="rm")
        d.text(_px(left, 133), title, font=f, fill=R.INK, anchor="lm")
        d.line(_px(PAD, 203, edge, 203), fill=R.PANEL_LINE, width=S)
        d.line(_px(PAD, 203, PAD + 131, 203), fill=R.GOLD, width=2 * S)
        _diamond(d, PAD + 142, 203, 5, R.GOLD, R.GOLD)

    def section(self, d, text, cy, cont, font, start, end):
        y = cy / S
        if R._THEME["bg_image"] is not None:
            d.rectangle(_px(PAD, y - 25, self.w - PAD, y + 25), fill=R.BG_TOP)
        if not cont:
            _diamond(d, PAD + 12, y, 11, R.GOLD)
            _diamond(d, PAD + 12, y, 5, R.GOLD_BRIGHT, R.GOLD_BRIGHT)
        right = self.renderer._draw_tokens(
            d, text, start, _center(d, font, y), font, R.GOLD_BRIGHT, end
        )
        if right < end - 57 * S:
            d.line(_px(right / S + 20, y, self.w - PAD, y), fill=R.PANEL_LINE, width=S)

    def arrange(self, rows, lines):
        # Keep the measured, wrapped fallback for wide localisations or custom fonts.
        normal = super().arrange(rows, lines)
        if self.slug == "VOID FISSURES" and self.variant == "fissure":
            return self._routes(normal)
        result = []
        which = 0
        for row in normal:
            if row.get("visual") != "clocks":
                which = 0
                result.append(row)
                continue
            items = row["items"]
            for size in (32, 30, 28, 26):
                if all(
                    self.width(name, self.font(29, True)) < self.content * 0.37 - 64
                    and self.width(phase, self.font(25)) < self.content * 0.30 - 22
                    and self.width(time, self.font(size, True)) < self.content * 0.33 - 35
                    for _, name, phase, time, _ in items
                ):
                    for _, name, phase, time, _ in items:
                        result.append(_row("phase", 66, (name, phase, time, size, which)))
                        which += 1
                    break
            else:
                result.append(row)
        return result

    def _routes(self, rows):
        # Re-use the host's measured fallback for unfamiliar or split tables.
        # Eleven or more routes are easier to scan in one aligned list.
        table = [r for r in rows if r.get("table_columns")]
        roles = ["chip", "mission", "node", "faction", "chip"]
        if not table or not table[0].get("thead"):
            return rows

        def compact():
            grid = void_bands.plan(self, table)
            if not grid:
                return rows
            return [grid.get(id(row), row) for row in rows]

        if len(table) > 11:
            return compact()
        packed = {}
        for i, row in enumerate(table):
            if [col[-1] for col in row["table_columns"]] != roles or len(row["cells"]) != 5:
                return compact()
            tier, mission, node, faction, flags = row["cells"]
            if row.get("thead"):
                label = "   /   ".join(s for s in (mission, node, faction, flags) if s)
                timer = row.get("table_timer_label", "")
                if (
                    self.width(label, self.font(25)) + self.width(timer, self.font(25))
                    > self.content - 317
                ):
                    return compact()
                packed[id(row)] = _row("route_title", 59, (tier, label, timer))
                continue
            tier = tier.strip(" []")
            lines = "  ·  ".join(s for s in (node, faction) if s)
            timer = row.get("timer") or ""
            room = self.content - 282
            if (
                not tier
                or not mission
                or not timer
                or self.width(tier, self.font(32, True)) > 79
                or self.width(mission, self.font(39, True))
                + self.width(flags, self.font(28, True))
                + self.width(timer, self.font(37, True))
                + 112
                > room
                or self.width(lines, self.font(31)) > room
            ):
                return compact()
            packed[id(row)] = _row("route", 130, (i, tier, mission, lines, flags, timer))
        return [packed.get(id(row), row) for row in rows]

    def _draw_route(self, image, d, row, y):
        edge = self.w - PAD
        x = PAD + 231
        if row["visual"] == "route_title":
            tier, label, timer = row["items"]
            if R._THEME["bg_image"] is not None:
                R._translucent_fill(image, _px(PAD, y - 2, edge, y + 55), R.PANEL_BG, 0.86, 3 * S)
            for px, text, anchor in [
                (PAD + 30, tier, "lm"),
                (x, label, "lm"),
                (edge - 25, timer, "rm"),
            ]:
                d.text(
                    _px(px, y + 25), text, font=self.font(25, True), fill=R.INK_FAINT, anchor=anchor
                )
            return
        i, tier, mission, lines, flags, timer = row["items"]
        name, color = _era(tier)
        bg = R.PANEL_BG if i % 2 else R._mix(R.PANEL_BG, R.PANEL_ALT, 0.5)
        _panel(image, d, (PAD, y, edge, y + 126), bg, 3)
        d.line(_px(PAD + 2, y + 20, PAD + 2, y + 106), fill=color, width=3 * S)
        mid = y + 63
        void_marks.paint(image, name, PAD + 63, mid, 62, color)
        d.text(_px(PAD + 116, mid), tier, font=self.font(32, True), fill=color, anchor="lm")
        d.line(_px(x - 28, y + 21, x - 28, y + 105), fill=R.PANEL_LINE, width=S)
        face = self.font(39, True)
        d.text(_px(x, y + 38), mission, font=face, fill=R.INK, anchor="lm")
        if flags:
            start = x + self.width(mission, face) + 33
            _diamond(d, start, y + 39, 5, R.TEAL, R.TEAL)
            d.text(
                _px(start + 19, y + 39), flags, font=self.font(28, True), fill=R.TEAL, anchor="lm"
            )
        d.text(_px(edge - 25, y + 40), timer, font=self.font(37, True), fill=R.AMBER, anchor="rm")
        d.text(_px(x, y + 91), lines, font=self.font(31), fill=R.INK_DIM, anchor="lm")

    def draw(self, image, d, row, y):
        if row["visual"] in ("route_columns", "route_compact"):
            return void_bands.paint(self, image, d, row, y)
        if row["visual"] in ("route", "route_title"):
            return self._draw_route(image, d, row, y)
        if row["visual"] != "phase":
            return super().draw(image, d, row, y)
        name, state, timer, size, number = row["items"]
        tone = R._cycle_ink(state)
        right = self.w - PAD
        _panel(image, d, (PAD, y, right, y + 65), R.PANEL_ALT if number % 2 else R.PANEL_BG, 0)
        x, cy = PAD + 26, y + 32
        void_marks.paint(image, void_marks.WORLDS.get(name, "IconLimitedTime"), x, cy, 32, tone)
        d.text(_px(PAD + 51, cy), name, font=self.font(29, True), fill=R.INK, anchor="lm")
        d.text(
            _px(PAD + self.content * 0.37, cy), state, font=self.font(25), fill=tone, anchor="lm"
        )
        d.text(_px(right - 22, cy), timer, font=self.font(size, True), fill=R.AMBER, anchor="rm")
        return None

    def panels(self, image, d, layout, blocks, by):
        striped = super().panels(image, d, layout, blocks, by)
        for kind, start, end in blocks:
            if kind != "body":
                continue
            x, y = PAD - 9, by / S + start + 18
            bottom = by / S + end - 18
            d.line(_px(x, y, x, bottom), fill=R.PANEL_LINE, width=S)
            _diamond(d, x, y, 3, R.GOLD_DIM, R.GOLD_DIM)
        return striped
