"""把输入解释成可折行的语义行。保留原始行号、颜色片段和剩余时间。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .. import render as R
from . import charts, mods
from .context import TEXT_PAD, Card
from .measure import Grid, Measurements


@dataclass(frozen=True, slots=True)
class Line:
    index: int
    raw: str
    clean: str
    had_icon: bool
    leading: int
    indent: int
    timer: str
    level: str
    budget: float
    kv_group: int | None
    evolution: bool
    kind: str
    role: Any


def kind_of(t: str) -> str:
    if t.startswith("※"):
        return "note"
    if t.startswith("◆"):
        return "section"
    if t.startswith("⟦tents⟧"):
        return "tents"
    if t.startswith("§CHART"):
        return "chart"
    # ★ 2026-09-27：赏金**档位行**（块首，格式层用 `_BOUNTY_HEAD_PREFIX`
    #   显式标记）—— 赏金卡「块与块之间画线」的判据。用显式标记而不是
    #   内容启发式：同卡上档位/奖励/点位行混排，猜会漏 oracle 与退路路径。
    if t.startswith("▸"):
        return "bounty_head"
    if R._NUM_HEAD_RE.match(t):
        return "numbered"
    return "normal"


def expand(card: Card, stats: Measurements, grid: Grid) -> list[dict]:
    """将每条源文本分配给一个行处理器。结构化语义优先于文本推断。"""
    rows: list[dict] = []
    incarnon_evolutions = False
    kv_group = None
    mod_rows = {}
    if card.semantic and card.semantic.variant == "mod_search":
        mod_rows = {m["start"]: m for m in card.semantic.records}
    next_line = 0
    for _li, (raw, clean, had_icon) in enumerate(stats.cleaned):
        if _li < next_line:
            continue
        if item := mod_rows.get(_li):
            rows.append(mods.plan(card, grid, item))
            next_line = item["stop"]
            continue
        if clean.startswith("◆"):
            heading = clean.removeprefix("◆").strip()
            kv_group = (
                _li
                if card.events
                or heading in card.damage_kv_sections
                or (
                    card.english
                    and card.buff_override
                    and heading.endswith("　" + card.buff_override)
                )
                else None
            )
            incarnon_evolutions = clean in R._INCARNON_HEADINGS or (
                card.tc and clean == R.ui("riven.build.incarnon_evolutions")
            )
        # 行首全角空格 = 缩进层级。**≥4 个**才额外缩进一级（赏金卡里
        # 「主目标 / 副目标」的分级就靠它）；2 个空格的行（奖励串、
        # 「任务：」标签）保持原样，不然整张卡会整体位移。
        if _li in grid.table_rows:
            rows.extend(grid.table_rows[_li])
            continue
        _n_sp = len(raw) - len(raw.lstrip("　"))
        indent_lv = (_n_sp - 2) // 2 if _n_sp >= 4 else 0
        timer_txt = ""
        level_txt = ""
        mlv = R._LV_RE.search(clean)  # 赏金行的「｜N-M级」抽出来右对齐
        if mlv:
            level_txt = mlv.group(1)
            # 等级后面若还有「｜标签」就保留分隔符，否则把行尾多余的分隔符一并去掉，
            # 不然会出现「◆ 削弱敌人的据点｜」这种吊着一根竖线的行。
            _tail = clean[mlv.end() :]
            clean = (clean[: mlv.start()] + "｜" + _tail) if _tail else clean[: mlv.start()]
        if not card.events and not clean.startswith(("※", "◆")):
            mt = (
                R._TIMER_RE.search(clean)
                or R._TIMER_ALT_RE.search(clean)
                or R._AGE_RE.search(clean)
            )
            if mt:
                timer_txt = mt.group(0).strip()
                clean = (clean[: mt.start()] + clean[mt.end() :]).rstrip(" ·　")
        # 折行宽度预留：右侧时间列 + 芯片底框外扩，防止溢出压字
        wrap_w = grid.width - TEXT_PAD * 2 - 56
        if "[" in clean and "]" in clean:
            wrap_w -= 64
        if indent_lv:
            wrap_w -= indent_lv * R._INDENT_PX
        elif _n_sp and not clean.lstrip().startswith(("·", "▸", "◆", "※")):
            wrap_w -= 2 * R._INDENT_PX  # 从属行会缩进一级，折行预算同步扣掉（含避头标点余量）
        if timer_txt:
            wrap_w -= int(R._tlen(card.measure, card.fonts.timer, timer_txt) / R.SS) + 40
        if level_txt:
            wrap_w -= int(R._tlen(card.measure, card.fonts.timer, level_txt) / R.SS) + 46
        # 两列各自在原列内折行，共用续行行高和斑马纹。
        if _li in grid.help_wrap:
            wraps = grid.help_wrap[_li]
            commands = card.semantic.help_commands.get(_li) if card.semantic else None
            fragments = R._help_fragments(commands, (key for key, _ in wraps)) if commands else None
            for _j, (_key, _value) in enumerate(wraps):
                rows.append(
                    {
                        "text": _key or _value,
                        "icon": had_icon and _j == 0,
                        "timer": "",
                        "level": "",
                        "kind": "normal",
                        "indent": indent_lv,
                        "cells": [_key, _value],
                        "cont": _j > 0,
                        "help_fragments": next(fragments) if fragments else None,
                    }
                )
            continue
        role = card.semantic.row_role(_li) if card.semantic else None
        base_kind = "section" if role else kind_of(clean)

        line = Line(
            index=_li,
            raw=raw,
            clean=clean,
            had_icon=had_icon,
            leading=_n_sp,
            indent=indent_lv,
            timer=timer_txt,
            level=level_txt,
            budget=wrap_w,
            kv_group=kv_group,
            evolution=incarnon_evolutions,
            kind=base_kind,
            role=role,
        )
        if _summary(card, stats, line, rows):
            continue
        if _content(card, stats, grid, line, rows):
            continue
        _paragraph(card, stats, grid, line, rows)
    return rows


def _summary(card: Card, stats: Measurements, line: Line, rows: list[dict]) -> bool:
    if line.index < stats.summary_count and line.kind == "section" and not line.role:
        lab, _, val = R._kv_partition(line.clean.removeprefix("◆").strip())
        rows.append(
            {
                "text": line.clean,
                "kind": "kv",
                "kv": (lab, val.strip()),
                "timer": "",
                "level": "",
                "icon": False,
                "li": line.index,
            }
        )
        return True
    if line.kv_group is not None and line.kind == "normal":
        key, sep, value = line.clean.removeprefix("· ").partition("　")
        if not sep and line.leading and rows and rows[-1].get("kv_group") == line.kv_group:
            key, value = "", line.clean
        if value.strip():
            if card.events and key == R.ui("events.progress").strip("·　 "):
                value = R._FIGURE_PERCENT_RE.sub(r"⟦j⟧\g<0>⟦/j⟧", value)
            rows.append(
                {
                    "text": line.clean,
                    "kind": "kv",
                    "kv": (key, value.strip()),
                    "kv_group": line.kv_group,
                    "cont": not key,
                    "kv_padding": "",
                    "timer": line.timer,
                    "level": line.level,
                    "icon": False,
                    "li": line.index,
                }
            )
            return True

    return False


def _content(card: Card, stats: Measurements, grid: Grid, line: Line, rows: list[dict]) -> bool:
    """点位、折线图、配装和主副任务由专门的布局负责。"""
    if line.kind == "tents":
        # 点位机器行：整行原样保留（不折行），块数据存行上；
        # 行高 = 顶距 + 标题 + n×任务行 + 底距（n 取各块任务数最大值）
        _blocks = R._tents_of(line.clean) or []
        _n = max((len(b) - 1 for b in _blocks), default=0)
        rows.append(
            {
                "text": "",
                "icon": False,
                "timer": "",
                "level": "",
                "kind": "tents",
                "indent": 0,
                "cells": None,
                "tents": _blocks,
                "_extra_h": (
                    R._TENT_PAD_TOP + R._TENT_HEAD_H + _n * R._TENT_LINE_H + R._TENT_PAD_BOT
                ),
            }
        )
        return True
    if line.kind == "chart":
        # 图表机器行：JSON 原样存行上（不折行、不参与计时/分列判定），
        # 高度全走 _extra_h（_base_h 返回 0），由 charts.draw_chart 铺满这一块。
        _chart = R.parse_chart(line.clean)
        if _chart is not None:
            rows.append(
                {
                    "text": "",
                    "icon": False,
                    "timer": "",
                    "level": "",
                    "kind": "chart",
                    "indent": 0,
                    "cells": None,
                    "chart": _chart,
                    "_extra_h": charts.chart_height(_chart),
                }
            )
        return True
    if (card.build_card or line.index in stats.trait_cells) and line.kind == "normal":
        cells = stats.trait_cells.get(line.index) or R._split_cells(line.clean) or []
        columns = R._build_columns(cells) if card.build_card else grid.trait_columns[len(cells)]
        if columns:
            header = cells[0] in {"槽位", "Slot", "词条", "Trait"} or (
                card.tc and cells[0] == R.ui("riven.render.stat")
            )
            cell_font = card.fonts.family.get("bold", R.FS_NOTE) if header else card.fonts.body
            wrapped_cells = [
                card.renderer._wrap_cached(cell, cell_font, width - 4, strict=True)
                for cell, (_, width) in zip(cells, columns, strict=True)
            ]
            rows.append(
                {
                    "text": line.clean,
                    "icon": False,
                    "timer": "",
                    "level": "",
                    "kind": "normal",
                    "indent": 0,
                    "cells": cells,
                    "thead": header,
                    "build_cells": wrapped_cells,
                    "build_columns": columns,
                    "trait_table": not card.build_card,
                    "_extra_h": (max(map(len, wrapped_cells)) - 1) * R.RH_CONT,
                }
            )
            return True
    task = card.semantic.task_lines.get(line.index) if card.semantic else None
    if task:
        label, sep, mission, challenge = task
        label += sep
        start = grid.left + (28 + line.indent * R._INDENT_PX) * R.SS
        right = grid.right - 6 * R.SS
        advance = R._tlen(card.measure, card.fonts.body, label)
        if mission:
            advance += R._tlen(card.measure, card.fonts.body, mission + " ")
        room = (right - start - advance) / R.SS
        continuation = bool(challenge and room < 72)
        budget = (right - start) / R.SS if continuation else room
        pieces = (
            card.renderer._wrap_cached(challenge, card.fonts.body, budget - 3, strict=True)
            if challenge and R._tlen(card.measure, card.fonts.body, challenge) / R.SS > budget - 3
            else [challenge]
        )
        if continuation:
            pieces.insert(0, "")
        rows.append(
            {
                "text": line.clean,
                "kind": "normal",
                "icon": line.had_icon,
                "timer": line.timer,
                "level": line.level,
                "indent": line.indent,
                "li": line.index,
                "bounty_task": (label, mission, pieces),
                "_extra_h": (len(pieces) - 1) * R.RH_CONT,
            }
        )
        return True

    return False


def _paragraph(card: Card, stats: Measurements, grid: Grid, line: Line, rows: list[dict]) -> None:
    is_grid = card.semantic.grids.get(line.index) if card.semantic else None
    _wrap_font = card.fonts.note if line.kind == "note" else card.fonts.body
    if line.kind == "section" or is_grid:
        wrapped = [line.clean]  # 保留完整标签和值，先判定行型再按实际字号折行
    elif grid.help_table and len(R._split_cells(line.clean) or []) == 2:
        wrapped = [line.clean]  # 两格已分别量宽，保留原分列。
    elif line.evolution and line.kind == "normal":
        # 说明使用正文行宽，只在接近右边时才优先在标点处折行。
        wrapped = card.renderer._wrap(line.clean, _wrap_font, max(300, line.budget), prose=True)
    elif (
        grid.grid_need
        and line.kind == "normal"
        and line.clean.lstrip().startswith("·")
        and line.clean.count("　") >= 2
        and grid.grid_need <= grid.width - TEXT_PAD * 2 - 56
    ):
        wrapped = [line.clean]  # 网格整体放得下：不按「单行 + 空格」折行（会把标记折成孤字）
    elif (
        getattr(card.renderer, "_baro_mode", False)
        and card.renderer._table_mode
        and line.kind == "normal"
        and line.clean.lstrip().startswith("·")
        and "　" in line.clean
    ):
        # 奸商货单行按列对齐绘制：列宽已逐列计入卡宽（安全阀保证放得下），
        # 不能再按「整行原文」折行 —— 原文的全角空格分隔比列间隙宽，两件长名
        # 同行时原文超宽被折、退回普通排版，整行脱离列对齐（2026-10-16 实测）。
        wrapped = [line.clean]
    elif "｜" in line.clean:
        # 「A｜B｜C」分组正文：优先在「｜」处折行（遗物出库「推荐刷取」把「水星 · Lares」劈开过）
        wrapped = card.renderer._wrap_kv_value(
            line.clean, _wrap_font, max(300, line.budget), card.measure, strict=line.kind == "note"
        )
    else:
        wrapped = card.renderer._wrap_cached(line.clean, _wrap_font, max(300, line.budget))
    if line.kind == "normal" and not (
        line.had_icon
        or line.timer
        or line.level
        or any(R._SEG_MARK_RE.sub("", seg).strip() for seg in wrapped)
    ):
        return
    # 非表格卡的「· 标签　值」超宽：只在值列内折行，续行（cells=["", 段]）
    # 画在值列下方，标签列与整块列对齐保持不变。以前整行退回普通段落，
    # 续行顶到行首，值里的「形态：」还会被当成「标签：值」染色。
    # 至少 3 行双格才会触发块内列对齐（见 auto_cols），少于此不折列。
    # 判据按「对齐后」的宽度：整行单看放得下、但值列起点被同块更长的标签推后时
    # 也会超宽，那样整块会放弃列对齐，所以同样要在值列内折行。
    _kc = (
        R._split_cells(line.clean)
        if (
            stats.kv_rows >= 3
            and line.kind == "normal"
            and not card.renderer._table_mode
            and not card.renderer._plain_body
            and line.clean.lstrip().startswith("·")
        )
        else None
    )
    _budget = max(300, line.budget) - stats.kv_label_w - 30
    if (
        _kc
        and len(_kc) == 2
        and len(_kc[0]) <= 8
        and _budget >= 240
        and (
            len(wrapped) > 1
            or R._inline_width(card.measure, card.fonts.body, _kc[1]) / R.SS > _budget
        )
    ):
        _segs = card.renderer._wrap_kv_value(_kc[1], card.fonts.body, _budget, card.measure)
        for _j, _seg in enumerate(_segs):
            rows.append(
                {
                    "text": _kc[0] if _j == 0 else _seg,
                    "icon": line.had_icon and _j == 0,
                    "timer": line.timer if _j == 0 else "",
                    "level": line.level if _j == 0 else "",
                    "kind": "normal",
                    "indent": line.indent,
                    "cells": [_kc[0], _seg] if _j == 0 else ["", _seg],
                    "cont": _j > 0,
                    "warn": "⚠" in line.raw,
                    "li": line.index,
                    "lead": line.leading if _j == 0 else 0,
                    "subcont": False,
                }
            )
        return
    # 分列单元格（见 _split_cells 的说明）。
    # 折过行的文本不能再按原串切列：否则第 0 个折行会重画整行、
    # 后续折行又各画一次。折行行退回普通排版更安全。
    visible_parts = [part for part in wrapped if R._SEG_MARK_RE.sub("", part).strip()]
    wrapped = visible_parts or [""]
    aligned = card.aligned_rows.get(line.index)
    cells_split = (
        list(is_grid)
        if is_grid
        else (list(aligned[0]) if aligned else R._split_cells(line.clean))
        if len(wrapped) == 1
        else None
    )
    commands = card.semantic.help_commands.get(line.index) if card.semantic else None
    fragments = (
        next(R._help_fragments(commands, (cells_split[0],))) if commands and cells_split else None
    )
    for j, seg in enumerate(wrapped):
        k = line.kind if (j == 0 or line.kind == "note") else kind_of(seg)
        rows.append(
            {
                "text": seg,
                "icon": line.had_icon and j == 0,
                "timer": line.timer if j == 0 else "",
                "level": line.level if j == 0 else "",
                "kind": k,
                "indent": line.indent,
                "cells": cells_split if j == 0 else None,
                "thead": bool(j == 0 and aligned and aligned[1] and cells_split),
                "incarnon_evolutions": line.evolution,
                "cont": j > 0,
                "warn": "⚠" in line.raw,
                "li": line.index,
                "explicit": line.role is not None,
                "help_fragments": fragments if j == 0 else None,
                "lead": line.leading if j == 0 else 0,
                "subcont": bool(
                    j > 0
                    and line.leading
                    and not line.clean.lstrip().startswith(("·", "▸", "◆", "※"))
                ),
            }
        )
