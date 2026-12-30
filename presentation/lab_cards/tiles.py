"""Summary tiles, quotes, timers and command directories."""

import re

from .. import render as R
from .common import GUTTER, PAD, S, _center, _panel, _px, _row


def quotes(key, value):
    pieces = [p.strip() for p in value.split("｜")]
    if len(pieces) not in (2, 3) or not all(pieces):
        return [(key, value)]
    cards = [(key, pieces[0])]
    for piece in pieces[1:]:
        match = re.match(r"^(.+?)\s+(\d.*)$", piece)
        if match:
            cards.append(match.groups())
        elif match := re.match(r"^(\d+ online)\s+(\(.*\))$", piece):
            cards.append(match.groups())
        else:
            return [(key, value)]
    return cards


def stats(deck, pairs):
    if len(pairs) == 1:
        key, value = pairs[0]
        key_width = deck.width(key, deck.font(28, True))
        value_width = deck.width(value, deck.font(34, True))
        if key_width + value_width + 125 <= deck.content:
            yield _row("strip", 90 + GUTTER, (key, value, key_width))
            return
    i = 0
    while i < len(pairs):
        for count in range(min(3, len(pairs) - i), 0, -1):
            group = pairs[i : i + count]
            label_font = deck.font(24, True)
            space = deck.content - (count - 1) * GUTTER
            # A long summary can share a row with a short number.
            minima = [
                max(deck.width(k, label_font), deck.width(v, deck.font(28, True))) + 54
                for k, v in group
            ]
            if sum(minima) > space and count > 1:
                continue
            widths = [(space - sum(minima)) / count + n for n in minima]
            if max(minima) <= space / count:
                widths = [space / count] * count
            items = []
            h = 0
            for (k, v), w in zip(group, widths, strict=True):
                for size in (40, 36, 32, 30, 28, 26):
                    if deck.width(v, deck.font(size, True)) <= w - 50:
                        break
                font = deck.font(size, True)
                labels = deck.renderer._wrap(k, label_font, w - 50, strict=True, trim_edges=False)
                values = deck.renderer._wrap(v, font, w - 50, strict=True, trim_edges=False)
                h = max(h, 36 + len(labels) * 33 + len(values) * (size + 12))
                items.append((w, labels, values, size))
            yield _row("stats", max(118, h) + GUTTER, items)
            i += count
            break


def clocks(deck, rows):
    i = 0
    while i < len(rows):
        for count in range(2 if len(rows) - i == 4 else min(3, len(rows) - i), 0, -1):
            group = rows[i : i + count]
            w = (deck.content - GUTTER * (count - 1)) / count
            items = []
            for r in group:
                place, state = r["cells"]
                timer = r["timer"]
                if (
                    deck.width(place, deck.font(27, True)) + deck.width(state, deck.font(24)) + 66
                    > w
                ):
                    break
                for size in (36, 33, 30, 28, 26):
                    if deck.width(timer, deck.font(size, True)) <= w - 46:
                        items.append((w, place, state, timer, size))
                        break
            if len(items) == count:
                yield _row("clocks", 120 + GUTTER, items)
                i += count
                break
        else:
            yield rows[i]
            i += 1


def directory(deck, rows, lines):
    """Pair adjacent commands, keeping headings and admin notes full width."""
    if not lines or any(
        not line.startswith(("※", "◆ ", "· ")) or (line.startswith("· ") and line.count("　") != 1)
        for line in lines
    ):
        return rows
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("· "):
            count = 2 if i + 1 < len(lines) and lines[i + 1].startswith("· ") else 1
            w = (deck.content - GUTTER * (count - 1)) / count
            items = []
            height = 0
            for n in range(i, i + count):
                command, desc = lines[n][2:].split("　", 1)
                keys = deck.renderer._wrap(
                    command, deck.font(28, True), w - 52, strict=True, trim_edges=False
                )
                values = deck.renderer._wrap(
                    desc, deck.font(24), w - 52, strict=True, trim_edges=False
                )
                commands = deck.semantic.help_commands.get(n)
                roles = list(R._help_fragments(commands, keys)) if commands else [None] * len(keys)
                height = max(height, 32 + 37 * len(keys) + 33 * len(values))
                items.append((w, keys, roles, values))
            out.append(_row("guide", height + 8, items))
            i += count
            continue
        if line.startswith("◆ "):
            out.append({"kind": "section", "text": line[2:], "section_last": True})
        else:
            parts = deck.renderer._wrap(
                line.lstrip("※").strip(),
                deck.font(R.FS_NOTE),
                deck.w - 210,
                strict=True,
                trim_edges=False,
            )
            out.extend(dict(kind="note", text=part, cont=bool(n)) for n, part in enumerate(parts))
        i += 1
    return out


def draw(deck, image, d, row, y):
    x = PAD
    mode = row["visual"]
    h = row["height"] - (8 if mode == "guide" else GUTTER)
    if mode == "strip":
        key, value, key_width = row["items"]
        edge = deck.w - PAD
        a = deck.accent
        _panel(
            image,
            d,
            (x, y, edge, y + h),
            R._mix(R.PANEL_BG, a, 0.045),
            16,
            R._mix(R.PANEL_BG, a, 0.21),
        )
        deck.literal(
            d, key, x + 28, y + 45, deck.font(28, True), R._mix(R.INK_DIM, a, 0.56), edge - 28
        )
        split = x + key_width + 58
        d.line(_px(split, y + 25, split, y + 65), fill=R._mix(R.PANEL_BG, a, 0.32), width=2 * S)
        deck.tokens(d, value, split + 30, y + 45, deck.font(34, True), R.INK, edge - 24)
        return
    for item in row["items"]:
        w = item[0]
        a = deck.accent
        box = (x, y, x + w, y + h)
        if mode == "guide":
            _, keys, roles, values = item
            _panel(image, d, box, R.PANEL_BG, 14)
            cy = y + 34
            font = deck.font(28, True)
            for text, parts in zip(keys, roles, strict=True):
                deck.renderer._draw_plain_cell(
                    d, 0, text, (x + 24) * S, _center(d, font, cy), font, parts
                )
                cy += 37
            for line in values:
                d.text(_px(x + 24, cy), line, font=deck.font(24), fill=R.INK_DIM, anchor="lm")
                cy += 33
        elif mode == "stats":
            _, labels, values, size = item
            tint = R._mix(R.PANEL_BG, a, 0.055)
            _panel(image, d, box, tint, 18, R._mix(R.PANEL_BG, a, 0.28))
            cy = y + 31
            for label in labels:
                face = deck.font(24, True)
                deck.renderer._draw_tokens(
                    d,
                    label,
                    (x + 24) * S,
                    _center(d, face, cy),
                    face,
                    a,
                    (x + w - 20) * S,
                    literal=True,
                )
                cy += 33
            cy += size * 0.5 - 5
            for value in values:
                deck.tokens(d, value, x + 24, cy, deck.font(size, True), R.INK, x + w - 20)
                cy += size + 12
        elif mode == "clocks":
            _, place, state, timer, size = item
            phase = R._cycle_ink(state)
            a = deck.accent if phase == R.INK_DIM else phase
            _panel(image, d, box, R._mix(R.PANEL_BG, a, 0.035), 18, R._mix(R.PANEL_BG, a, 0.25))
            d.rounded_rectangle(_px(x + 2, y + 26, x + 6, y + h - 26), radius=2 * S, fill=a)
            d.text(_px(x + 25, y + 33), place, font=deck.font(27, True), fill=R.INK, anchor="lm")
            face = deck.font(24)
            d.text(_px(x + w - 21, y + 33), state, font=face, fill=phase, anchor="rm")
            d.text(
                _px(x + 25, y + 82), timer, font=deck.font(size, True), fill=R.AMBER, anchor="lm"
            )
            if w - deck.width(timer, deck.font(size, True)) >= 89:
                cx = x + w - 36
                cy = y + 81
                d.ellipse(
                    _px(cx - 13, cy - 13, cx + 13, cy + 13),
                    outline=R._mix(R.PANEL_BG, a, 0.64),
                    width=2 * S,
                )
                d.line([_px(cx, cy - 9), _px(cx, cy), _px(cx + 5, cy + 3)], fill=a, width=2 * S)
        x += w + GUTTER
