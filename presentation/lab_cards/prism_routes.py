"""Prism fissures and timers. Only the source row decides the mission flags."""

from __future__ import annotations

import re

from .. import render as R
from . import void_marks
from .common import PAD, _era
from .prism_surface import END, Cell

_TINTS = {
    "corpus": ("IconCorpus", "BLUE"),
    "grineer": ("IconGrineer", "AMBER"),
    "orokin": ("IconOrokinOn", "GOLD"),
    "infested": ("IconInfested", "GREEN"),
    "murmur": ("", "VIOLET"),
    "crossfire": ("", "STEEL"),
}
_ALIASES = {
    "奥罗金": "orokin",
    "歐羅金": "orokin",
    "奧羅金": "orokin",
    "低语者": "murmur",
    "低語者": "murmur",
    "the murmur": "murmur",
    "多方交战": "crossfire",
    "多方交戰": "crossfire",
    "交火": "crossfire",
    "infestation": "infested",
    "感染者": "infested",
    "感染體": "infested",
}
_URGENT = re.compile(r"^(?:不到|[<＜])?\s*[1-5]\s*(?:分(?:钟|鐘)?|m(?:in)?)$", re.I)
ROLES = ("chip", "mission", "node", "faction", "chip", "timer")


def faction(name):
    key = name.strip().casefold()
    return _TINTS.get(_ALIASES.get(key, key))


def badge(x, width, name, size=39):
    if (
        not name
        or name in {"?", "—", "Tenno", "Duviri", "Anarch"}
        or re.fullmatch(r"(?:Sol|Settlement|Clan)Node\d+", name)
    ):
        return Cell(x, width, "—", size, R.INK_FAINT, align="center")
    key, slot = faction(name) or ("", "INK_DIM")
    return Cell(x, width, name, size, getattr(R, slot), True, "center", key, True)


def clock(x, width, raw, size, compact=False):
    time = raw.strip().removeprefix("剩余 ").removeprefix("剩餘 ").removesuffix(" left")
    urgent = bool(_URGENT.fullmatch(time))
    if compact:
        time = re.sub(r"(?<=\d)\s*分[钟鐘]$", " 分", time)
    return Cell(x, width, time, size, R.RED if urgent else R.GOLD_BRIGHT, True, "end")


def _tags(text):
    hard = False
    storm = False
    for tag in (R.ui("fissure.hard_tag"), "钢铁", "鋼韌之道", "Steel Path"):
        if tag and tag in text:
            hard = True
            text = text.replace(tag, "", 1).strip()
            break
    for tag in (R.ui("fissure.storm_tag"), "九重天", "虛空風暴", "Void Storms", "Void Storm"):
        if tag and tag in text:
            storm = True
            text = text.replace(tag, "", 1).strip()
            break
    return hard, storm, text


def _short(deck, cells):
    tier, mission, node, enemy, flags, timer = cells
    name = tier.strip(" []")
    glyph, tone = _era(name)
    if deck.light:
        tone = R._mix(tone, R.INK, 0.46)
    hard, storm, other = _tags(flags)
    timers = clock(819, END - 819, timer, 47)
    # Allow taller lines for English labels and translated place names.
    start = 194
    title_width = min(580, max(200, round(deck.width(mission, deck.font(54, True))) + 14))
    fields = [Cell(start, title_width, mission or "—", 54, R.INK, True)]
    if flags:
        x = start + title_width + 10
        if hard and storm and not other:
            first, second = (
                deck.tr("钢铁", "Steel Path", "鋼韌之道"),
                deck.tr("九重天", "Void Storm", "虛空風暴"),
            )
            space = 805 - x
            if space >= 230:
                n = int((space - 12) * 0.44)
                fields.extend(
                    [
                        Cell(x, n, first, 36, R.RED, True, "center", badge=True),
                        Cell(
                            x + n + 12,
                            space - n - 12,
                            second,
                            36,
                            R.BLUE,
                            True,
                            "center",
                            badge=True,
                        ),
                    ]
                )
            else:
                fields = [Cell(start, 600, mission + " · " + flags, 45, R.INK, True)]
        elif x < 670:
            w = min(805 - x, round(deck.width(flags, deck.font(39, True))) + 36)
            fields.append(
                Cell(x, w, flags, 39, R.RED if hard else R.BLUE, True, "center", badge=True)
            )
        else:
            fields = [Cell(start, 600, mission + " · " + flags, 45, R.INK, True)]
    deck.line(
        Cell(PAD, 121, "", 65, tone, align="center", icon=glyph),
        *fields,
        timers,
        minimum=116,
        rule=False,
    )
    deck.line(
        Cell(PAD, 121, name or "—", 39, tone, True, "center"),
        Cell(start, 684, node or "—", 42, R.INK_DIM),
        badge(892, END - 892, enemy, 41),
        minimum=108,
    )


def _compact(deck, cells, dense):
    tier, mission, node, enemy, flags, timer = cells
    hard, storm, rest = _tags(flags)
    prefix = ("◆" if hard else "") + ("◇" if storm else "")
    if rest:
        mission += " · " + rest
    if not mission:
        mission = "—"
    size = 33 if dense else 41
    offset = 0 if prefix else size
    deck.line(
        Cell(
            PAD + offset,
            224 - offset,
            (prefix + " " if prefix else "") + mission,
            size,
            R.RED if hard else R.INK,
            True,
        ),
        Cell(278, 470, node or "—", size - 1, R.INK_DIM),
        badge(760, 244, enemy, size - 2),
        clock(1013, END - 1013, timer, size, True),
        minimum=63 if dense else 87,
        space=6 if dense else 10,
    )


def fissures(deck, lines, table):
    members = table.members
    if not members or not members[0][2] or len(members[0][1]) != 5:
        return False
    start, headers, _ = members[0]
    data = members[1:]
    count = len(data)
    if not count or any(
        h or len(c) != 6 or i != start + j or i >= len(lines) for j, (i, c, h) in enumerate(data, 1)
    ):
        return False
    grouped = count > 10
    dense = count > 52
    left = deck.tr("剩余", "Left", "剩餘")
    description = deck.tr(
        f"按纪元排列 · {count} 场", f"By era · {count} fissures", f"依時代排列 · {count} 場"
    )
    if grouped:
        tags = [_tags(c[4]) for _, c, _ in data]
        if any(h for h, _, _ in tags):
            description += "    ◆ " + deck.tr("钢铁之路", "Steel Path", "鋼韌之道")
        if any(s for _, s, _ in tags):
            description += "    ◇ " + deck.tr("九重天", "Void Storm", "虛空風暴")
    deck.caption = description
    for i, s in enumerate(lines[:start]):
        if (
            i == start - 1
            and s.startswith("◆ ")
            and (
                s == R.ui("fissure.list")
                or (i == 0 and s.startswith(("◆ 裂隙列表", "◆ Fissure List", "◆ 裂縫清單")))
            )
        ):
            continue
        deck.text(s.removeprefix("◆ "), size=37 if dense else 41, minimum=68 if dense else 85)
    if grouped:
        labels = [
            (PAD + 40, 184, headers[1], "left"),
            (278, 470, headers[2], "left"),
            (760, 244, headers[3], "center"),
            (1013, END - 1013, left, "end"),
        ]
    else:
        labels = [
            (PAD, 121, headers[0], "center"),
            (194, 585, headers[1] + " · " + headers[2], "left"),
            (790, END - 790, left + " / " + headers[3], "end"),
        ]
    deck.line(*(Cell(x, w, t, 38, R.INK_DIM, True, align) for x, w, t, align in labels), minimum=92)
    last = None
    for _, cells, _ in data:
        if grouped:
            era = cells[0].strip(" []")
            if era != last:
                glyph, tone = _era(era)
                deck.heading(
                    era or "—",
                    glyph,
                    R._mix(tone, R.INK, 0.47) if deck.light else tone,
                    small=dense,
                )
                last = era
            _compact(deck, cells, dense)
        else:
            _short(deck, cells)
    for s in lines[start + count + 1 :]:
        deck.text(s, size=34 if dense else 37, tone=R.INK_DIM, inset=True)
    return True


def timers(deck, lines):
    deck.caption = deck.tr(
        "剩余时间 · 到点轮换或重置", "Time left · Rotations and resets", "剩餘時間 · 到點輪換或重設"
    )
    for s in lines:
        if s.startswith("◆ "):
            deck.heading(s[2:])
        elif s.startswith("· "):
            fields = s[2:].split("　")
            if len(fields) not in (2, 3):
                deck.text(s)
                continue
            name, stamp = fields[0], fields[-1]
            state = fields[1] if len(fields) == 3 else ""
            key = void_marks.WORLDS.get(name, "")
            if name in {"双衍王境", "雙衍王境", "扎里曼号", "扎里曼號", "Duviri", "Zariman"}:
                key = "diamond"
            if not state:
                mid = Cell(0, 10, "", 36, R.INK)
            elif faction(state):
                mid = badge(433, 266, state, 40)
            else:
                mid = Cell(434, 325, state, 39, R.INK_DIM)
            deck.line(
                Cell(PAD, 379 if state else 706, name, 45, R.INK, True, icon=key),
                mid,
                clock(773, END - 773, stamp, 44),
                minimum=104,
            )
        elif s.strip():
            deck.text(s.strip(), size=36 if s.startswith("※") else 40, inset=s.startswith("※"))
    return bool(deck.rows)
