"""Map existing semantic rows to bounded layouts. No network or game logic."""

from .. import render as R
from . import listings, masthead, research, stories, tables, tiles
from .common import _MARKET, Canvas
from .samples import SAMPLE_TYPES as SAMPLE_TYPES
from .samples import sample as sample


class Atlas(Canvas):
    header = masthead.header
    section = masthead.section
    panels = tables.panels

    def draw(self, image, d, row, y):
        painter = {
            "effects": research.paint_effects,
            "missions": research.paint_missions,
            "story": stories.draw,
        }
        painter.get(row["visual"], tiles.draw)(self, image, d, row, y)

    def arrange(self, rows, lines):
        if self.variant == "help":
            return tiles.directory(self, rows, lines)
        if (
            self.slug in {R.CARD_DEFAULT_THEME, "ITEM SEARCH"}
            and len(rows) > 1
            and all(r["kind"] in {"kv", "note"} for r in rows)
        ):
            self.icon = "IconMods"
        out = []
        i = 0
        while i < len(rows):
            row = rows[i]
            if row["kind"] == "normal" and not row.get("cont"):
                if (
                    self.slug == "SYSTEM STATUS"
                    and len(row.get("cells") or ()) == 2
                    and not row.get("timer")
                ):
                    j = i
                    while (
                        j < len(rows)
                        and rows[j]["kind"] == "normal"
                        and len(rows[j].get("cells") or ()) == 2
                        and not any(
                            rows[j].get(k)
                            for k in (
                                "cont",
                                "timer",
                                "level",
                                "table_columns",
                                "_extra_h",
                                "thead",
                            )
                        )
                    ):
                        j += 1
                    if j > i and (j == len(rows) or not rows[j].get("cont")):
                        # Two adjacent measurements form a pair. No inference of on/off state from text.
                        for start in range(i, j, 2):
                            out.extend(
                                tiles.stats(
                                    self, [r["cells"] for r in rows[start : min(j, start + 2)]]
                                )
                            )
                        i = j
                        continue
                if item := listings.offer(self, row):
                    row["offer"] = item
                if (
                    not row.get("thead")
                    and (ratio := listings.progress(self.slug, row.get("cells") or ())) is not None
                ):
                    row["progress"] = ratio
                    row["_extra_h"] = row.get("_extra_h", 0) + 14
            if self.slug in research.THEMES:
                if missions := research.missions(self, rows, i):
                    out.append(missions)
                    i += 4
                    continue
                if effects := research.effects(self, rows, i, lines):
                    out.append(effects[0])
                    i = effects[1]
                    continue
            if self.slug in stories.THEMES and (entry := stories.layout(self, rows, i, lines)):
                out.append(entry[0])
                i = entry[1]
                continue
            cycle = self.slug in {"TIMERS OVERVIEW", "OPEN WORLD CYCLES"}
            if cycle and self._cycle(row):
                j = i + 1
                while j < len(rows) and self._cycle(rows[j]):
                    j += 1
                # Do not pull a continuation out of its paragraph.
                if (
                    j == len(rows)
                    or not rows[j].get("cont")
                    or rows[j].get("li") != rows[j - 1].get("li")
                ):
                    out.extend(tiles.clocks(self, rows[i:j]))
                    i = j
                    continue
            if row["kind"] == "kv" and not row.get("cont") and not row.get("_tier_tail"):
                j = i + 1
                while j < len(rows) and rows[j]["kind"] == "kv":
                    j += 1
                group = rows[i:j]
                # Preserve complex rows (multi-line tokens and embedded grids)
                # verbatim. Their measurement and ink come from the host.
                if all(self._simple(r) for r in group):
                    cards = [r["kv"] for r in group]
                    if self.variant in _MARKET and len(cards) == 1:
                        cards = tiles.quotes(*cards[0])
                    out.extend(tiles.stats(self, cards))
                    i = j
                    continue
            out.append(row)
            i += 1
        return out

    @staticmethod
    def _simple(row):
        pair = row.get("kv")
        return bool(
            pair
            and pair[0]
            and pair[1]
            and not any(
                row.get(k)
                for k in (
                    "cont",
                    "timer",
                    "level",
                    "_extra_h",
                    "_tier_tail",
                    "table_columns",
                    "build_columns",
                    "chart",
                )
            )
        )

    @staticmethod
    def _cycle(row):
        return (
            row["kind"] == "normal"
            and row.get("timer")
            and len(row.get("cells") or []) == 2
            and not any(
                row.get(k) for k in ("cont", "level", "_extra_h", "_tier_tail", "table_columns")
            )
        )
