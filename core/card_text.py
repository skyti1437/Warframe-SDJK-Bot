"""文本与 Markdown 回退。趋势图、词条范围和赏金的结构化行与图片解析共用。"""

from __future__ import annotations
from typing import Optional

import json
import math
import re
import unicodedata

from .card_document import (
    _POL_MARK_RE,
    _SEG_MARK_RE,
    _SPAN_DIM,
    _TENT_SPLIT_RE,
    _is_fast_tent_task,
    _is_kv_line,
    _kv_partition,
    _text_page_title,
    chart_volume,
    chart_volume_label,
)
from .display_time import format_time
from .ui_messages import ui

# ---------------------------------------------------------------------------
# 文本卡片
# ---------------------------------------------------------------------------

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def display_width(text: str) -> int:
    """按终端显示宽度估算：全角/宽字符记 2 列。"""
    text = _ANSI_RE.sub("", text)
    w = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        w += 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1
    return w


def pad(text: str, width: int) -> str:
    """右侧补空格至指定显示宽度。"""
    gap = width - display_width(text)
    return text + " " * max(0, gap)


def _expand_tents_line(line: str) -> list[str]:
    """⟦tents⟧ 点位机器行 → 文本模式纵列（「　小帐篷 X：任务｜任务」）。

    机器行是图片模式的排版指令；文本模式没有块与颜色，展开回原来的
    每点位一行，信息不丢（⟦pol:…⟧ 的「剥掉」先例在这里不够 —— 剥掉
    等于整个点位块消失）。
    """
    if "⟦tents⟧" not in line:
        return [line]
    out: list[str] = []
    for seg in _TENT_SPLIT_RE.split(line):
        parts = [p.strip() for p in seg.split("｜") if p.strip()]
        if parts:
            tasks = [
                ui("tents.task.fast", task=t) if _is_fast_tent_task(t) else t for t in parts[1:]
            ]
            out.append(f"　{parts[0]}：{'｜'.join(tasks)}")
    return out or [line]


# ---------------------------------------------------------------------------
# 图表行（§CHART）：格式层输出机器行，画图模式画真实折线图，文本模式展开回方块字
# ---------------------------------------------------------------------------
# 格式层把同一时间轴的价格 values 和可选成交量 volumes 放到一条 §CHART 机器行中。
# JSON 走 ``ensure_ascii=True``（全 ASCII）—— 机器行不参与折行/列宽判定，含全角字符
# 会让宽度预扫描把卡撑爆。文本模式（text_card / 渲染器不可用）由 chart_text_lines
# 展开为「方块字走势 + 最高/最低/最新一行」，信息不丢（同 ⟦tents⟧ 的先例）。
_CHART_RE = re.compile(r"^§CHART(\{.*\})$")
_CHART_BLOCKS = "▁▂▃▄▅▆▇█"


def parse_chart(text: str) -> Optional[dict]:
    """解析 ``§CHART{json}`` 机器行 → ``{title, unit, labels, values[, volumes]}``；非机器行/坏行返回 None。

    ``values`` 里的 ``None`` **与 0 同义**（价格统计里 0 = 该小时 / 该日无成交），
    都记成「无数据」：折线在此断开，也不参与最高/最低 —— 否则图上会出现
    「最低 0p」这种把用户吓一跳的假点（旧 `_spark` 的 `if x` 也是这个口径）。

    **至少 2 个有效点**才成图，否则返回 None（调用方退回纯文字，避免画出只有一个点的
    「图」）。``labels`` 按需补空串 / 截齐到与 ``values`` 等长（轴标签缺失不影响出图）。
    """
    m = _CHART_RE.match((text or "").strip())
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    raw = obj.get("values")
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    vals: list[Optional[float]] = []
    for v in raw:
        try:
            f = None if v is None else float(v)
        except (TypeError, ValueError, OverflowError):
            f = None
        vals.append(f if f and math.isfinite(f) and not isinstance(v, bool) else None)
    if sum(1 for v in vals if v is not None) < 2:
        return None
    labs = obj.get("labels")
    if not isinstance(labs, list):
        labs = []
    labs = [str(x) for x in labs[: len(vals)]] + [""] * max(0, len(vals) - len(labs))
    chart = {
        "title": str(obj.get("title") or ui("riven.render.trend")),
        "unit": str(obj.get("unit") or ""),
        "labels": labs,
        "values": vals,
    }
    raw_volumes = obj.get("volumes")
    if isinstance(raw_volumes, list) and len(raw_volumes) == len(vals):
        volumes = [chart_volume(v) for v in raw_volumes]
        if any(v is not None for v in volumes):
            chart["volumes"] = volumes
    return chart


# ---------------------------------------------------------------------------
# 「词条范围」机器行（§RANGES）：格式层给四种组合的区间，图片模式排成五列表格，
# 文字模式塞不下四列 ⇒ 只出**高亮那一列** + 一行「其余组合怎么查」。
# 与 §CHART / ⟦tents⟧ 同一套：格式层只产出机器行，渲染层按模式展开。
# ---------------------------------------------------------------------------
_RANGES_RE = re.compile(r"^§RANGES(\{.*\})$")


def parse_ranges(text: str) -> Optional[dict]:
    """解析 ``§RANGES{json}`` → ``{cols, primary, rows, text_hint}``；坏行返回 None。

    ``rows`` 每行 = ``[词条名, 组合1的值, 组合2的值, …]``（长度 = ``len(cols)+1``）；
    ``primary`` = 高亮列下标（用户指定的组合）。整行坏掉时**丢弃**，不留裸 JSON 给用户。
    """
    m = _RANGES_RE.match((text or "").strip())
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    cols = obj.get("cols")
    rows = obj.get("rows")
    if not isinstance(cols, list) or not cols or not isinstance(rows, list) or not rows:
        return None
    out_rows = []
    for r in rows:
        if not isinstance(r, list) or len(r) != len(cols) + 1:
            continue
        out_rows.append([str(x) for x in r])
    if not out_rows:
        return None
    try:
        primary = int(obj.get("primary") or 0)
    except (TypeError, ValueError):
        primary = 0
    # 组合色字母（每列一个，见 formatters._RIVEN_COMBO_SPAN）：缺/长度不符时留空
    # ⇒ 展开退化成「无组合色」（旧机器行/手工行也不会炸）。
    _spans = obj.get("spans")
    spans = (
        [str(s) for s in _spans] if isinstance(_spans, list) and len(_spans) == len(cols) else []
    )
    return {
        "cols": [str(c) for c in cols],
        "spans": spans,
        "name_span": str(obj.get("name_span") or "w"),
        "primary": max(0, min(primary, len(cols) - 1)),
        "rows": out_rows,
        "text_hint": str(obj.get("text_hint") or ""),
    }


def _ranges_band_col(primary: int) -> int:
    """§RANGES 的 ``primary``（**数值列**下标，不含「词条」名）→ ``cells`` 列下标。

    ``cells[0]`` 是词条名（见 `_split_cells`），故指定列在 cells 里的位置要 +1 ——
    竖底带按这个下标取列坐标（2026-10-24 实测踩过 off-by-one：底带画到了词条名列）。
    """
    return int(primary) + 1


def _expand_ranges_line(line: str, *, for_text: bool = False) -> list[str]:
    """§RANGES 机器行 → 可绘制的普通行。

    · 图片模式：表头行（无「·」，走既有 thead 小灰粗字）+ 每词条一行五格。
      **上色规则（2026-10-24 配色重做）**：颜色跟**组合**走、不跟列位置走 ——
      表头每格用该列组合色；数据格指定列用组合色全饱和、其余三列用「组合色 ×
      INK_DIM 各半」的次列变体；词条名列普通词条 ``INK``、融合词条 ``VIOLET``
      （**显式染段**，绕开语义词表 —— 切割 / 冲击不再单独变青绿）。
    · 文字模式：只出高亮那一列（``· 词条　值``）+ 一行「其余组合」提示；
      染段标记由 ``text_card`` 统一剥掉，故**文字输出与改版前一致**。
    """
    obj = parse_ranges(line)
    if obj is None:
        # ★ 非 §RANGES 行**原样返回**（与 `_expand_tents_line` 同规矩）。
        #   首版写成 `return []` ⇒ 展开时把所有普通行都吃掉：整张卡只剩表格，
        #   ◆ 分区标题与 ※ 注释全没了，且所有别的卡渲染成空
        #   （2026-10-24 实测：4 个渲染测试直接红）。
        return [line]
    if for_text:
        out = [f"· {r[0]}　{r[1 + obj['primary']]}" for r in obj["rows"]]
        if obj["text_hint"]:
            out.append(obj["text_hint"])
        return out
    cells = _ranges_cells(obj)
    return ["　" + "　".join(cells[0]), *("· " + "　".join(row) for row in cells[1:])]


def _ranges_cells(obj: dict) -> list[list[str]]:
    _spans = obj["spans"] or [""] * len(obj["cols"])
    _nsp = obj["name_span"] or "w"

    def _cell_mark(i: int, v: str) -> str:
        s = _spans[i] if i < len(_spans) else ""
        if not s:
            return f"⟦w⟧{v}⟦/w⟧"
        if i == obj["primary"]:
            return f"⟦{s}⟧{v}⟦/{s}⟧"
        d = _SPAN_DIM.get(s, s)
        return f"⟦{d}⟧{v}⟦/{d}⟧"

    out = [
        [
            ui("riven.render.stat"),
            *(f"⟦{s}⟧{c}⟦/{s}⟧" if s else c for s, c in zip(_spans, obj["cols"], strict=True)),
        ]
    ]
    for r in obj["rows"]:
        cells = [_cell_mark(i, v) for i, v in enumerate(r[1:])]
        out.append([f"⟦{_nsp}⟧{r[0]}⟦/{_nsp}⟧", *cells])
    return out


def _fmt_num(v: float) -> str:
    """数值显示：整数不带小数、小数留 1 位（118.667 → 118.7）。"""
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _spark(values: list, target: int = 30, *, volume: bool = False) -> str:
    """把价格或成交量序列压成一行趋势条（8 档；分段取均值降到 ``target`` 格以内）。

    分段的点**取段均值**而不是抽样 —— 抽样会把单小时的尖峰整个丢掉。
    """
    v = [x for x in values if (x is not None if volume else x)]
    if len(v) < 2:
        return ""
    n = len(v)
    if n > target:
        out: list[float] = []
        for i in range(target):
            lo = i * n // target
            hi = max(lo + 1, (i + 1) * n // target)
            seg = v[lo:hi]
            out.append(sum(seg) / len(seg))
        v = out
    lo, hi = (0, max(v)) if volume else (min(v), max(v))
    if hi <= lo:
        return _CHART_BLOCKS[0] * len(v)
    return "".join(_CHART_BLOCKS[min(7, int((x - lo) / (hi - lo) * 7.999))] for x in v)


def chart_text_lines(chart: dict) -> list[str]:
    """图表行的文本模式展开：方块字走势 + 「最高 / 最低 / 最新」一行。

    文字模式没有坐标轴，最高最低必须用这一行说清楚（维护者 2026-10-23 的原始诉求
    就是「最高最低不明确」）。空值点跳过，时间取该点的轴标签。
    """
    vals = chart.get("values") or []
    labs = chart.get("labels") or []
    title = chart.get("title") or ui("riven.render.trend")
    unit = chart.get("unit") or ""
    idx = [i for i, v in enumerate(vals) if v is not None]
    if not idx:
        return [f"· {title}　" + ui("riven.render.no_valid_data_in_range")]

    def _lab(i: int) -> str:
        s = labs[i] if i < len(labs) else ""
        return ui("riven.render.chart_time_label", s=s) if s else ""

    out: list[str] = []
    spark = _spark([vals[i] for i in idx])
    if spark:
        out.append(f"· {title}　{spark}")
    if chart.get("volumes"):
        vspark = _spark(chart["volumes"], volume=True)
        if vspark:
            out.append(f"· {chart_volume_label()}　{vspark}")
    hi = max(idx, key=lambda i: vals[i])
    lo = min(idx, key=lambda i: vals[i])
    last = idx[-1]
    out.append(
        f"· {ui('chart.high')} {_fmt_num(vals[hi])}{unit}{_lab(hi)}｜"
        f"{ui('chart.low')} {_fmt_num(vals[lo])}{unit}{_lab(lo)}｜"
        f"{ui('chart.latest')} {_fmt_num(vals[last])}{unit}{_lab(last)}"
    )
    return out


def _expand_chart_line(line: str) -> list[str]:
    """``§CHART{…}`` 机器行 → 文本模式行（方块字 + 最高/最低/最新）；非机器行原样返回。"""
    if not line.startswith("§CHART"):
        return [line]
    chart = parse_chart(line)
    if chart is None:
        return []  # 坏行/点太少：整行丢掉，不留一串裸 JSON 给用户看
    return chart_text_lines(chart)


# 图片卡的颜色图例（「※ 金色＝杜卡德 · 青色＝现金…」）：文字输出没有颜色，留着反而误导。
_COLOR_LEGEND_RE = re.compile(r"^※.*[金青红绿灰白紫橙蓝]色＝")
# 英文图例写法：「※ Gold = Ducats · Cyan = Credits」
_COLOR_LEGEND_EN_RE = re.compile(
    r"^※.*\b(?:Gold|Cyan|Red|Green|Gr[ae]y|White|Purple|Orange|Blue)\s*="
)


# 卡片页脚的快照时间，图片、纯文字和 Markdown 使用相同的展示时区。
_ISO_TIME_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})"
)


def display_footer(footer: str) -> str:
    return _ISO_TIME_RE.sub(lambda m: format_time(m[0], "%Y-%m-%d %H:%M") or m[0], footer or "")


# 纯文字表格行里的空单元格（如裂隙没有标记、电波没有精英标签）会留下连续全角空格，
# 手机上像排版断了 ⇒ 只在文字输出里并成一个（列表行本就不对齐，图片仍按列画）。
_EMPTY_CELLS_RE = re.compile("　{2,}")


def _plain_parts(title: str, lines: list[str], footer: str, *, keep_columns=False):
    """文字输出共用的预处理：展开机器行、剥掉画图专用的染色与极性标记。"""
    title = _POL_MARK_RE.sub("", title or "")
    rows = []
    hints: set[str] = set()
    for i, line in enumerate(lines):
        for part in _expand_tents_line(_POL_MARK_RE.sub("", line or "")):
            for text in _expand_chart_line(part):
                if not text.startswith("§RANGES"):
                    rows.append((i, text))
                elif payload := parse_ranges(text):
                    # 同类范围仅在第一次展开时给出说明。
                    hint = payload["text_hint"]
                    parts = (
                        [f"· {r[0]}　{r[1 + payload['primary']]}" for r in payload["rows"]]
                        if hint in hints
                        else _expand_ranges_line(text, for_text=True)
                    )
                    rows.extend((i, part) for part in parts)
                    hints.add(hint)
    # ⟦c⟧/⟦v⟧/⟦w⟧ 及其闭合 = 染段标记（画图模式分段上色），文本模式剥掉
    rows = [
        (i, _SEG_MARK_RE.sub("", x))
        for i, x in rows
        if not _COLOR_LEGEND_RE.match(x) and not _COLOR_LEGEND_EN_RE.match(x)
    ]
    # 小帐篷的「蓝字」说明在文字里没有颜色可对，任务已逐个标「（快速）」
    lines = [
        x.replace("；蓝字 = 快速任务", "").replace("; blue text = fast tasks", "") for _, x in rows
    ]
    if not keep_columns:
        lines = [
            x[:2] + _EMPTY_CELLS_RE.sub("　", x[2:]).rstrip("　") if x.startswith("· ") else x
            for x in lines
        ]
    footer = display_footer(_POL_MARK_RE.sub("", footer or ""))
    return title, lines, footer, [i for i, _ in rows]


def text_card(
    title: str, lines: list[str], footer: str = "", max_width: int = 44, *, semantic=None
) -> str:
    """纯文字卡片：无框线、不硬折行，交给聊天客户端按屏宽自动换行。

    旧版用 ╔═╗ 框线按「CJK 记 2 格」补齐右边框：聊天客户端是比例字体，右框从来对不齐，
    长行在 44 格处硬折后手机上又被二次折行。现在只保留结构：
    【标题】→ 小节（◆ 无冒号）前空一行 → 列表 / 注释原样 → 空一行后接页脚。
    max_width 仅为兼容旧调用保留。
    """
    title, lines, footer, indices = _plain_parts(title, lines, footer)
    title = _text_page_title(title, lines, indices, semantic)
    out = [ui("card.text_title", title=title)] if title else []
    typed = semantic.table_rows() if semantic else {}
    span = 0  # 双栏表（表头左右重复，如货单）在手机上挤成两件一行，拆成一件一行
    for i, line in enumerate(lines):
        source = indices[i]
        role = semantic.row_role(source) if semantic else None
        is_section = role == "section" or (
            role is None and line.startswith("◆ ") and not _is_kv_line(line)
        )
        if role or line.startswith("◆ "):
            span = 0
        if is_section and out and out[-1] != "":
            out.append("")
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if source in typed:
            cells, header, split = typed[source]
            if split and header:
                out.append("　" + "　".join(cells[:split]))
            elif split:
                cells = _md_cells(_SEG_MARK_RE.sub("", "　".join(cells)))
                out.extend(
                    "· " + "　".join(cells[k : k + split]) for k in range(0, len(cells), split)
                )
            else:
                out.append(line)
            continue
        if line.startswith("　") and nxt.startswith("·"):
            head = _md_cells(line)
            half = len(head) // 2
            span = half if half and len(head) % 2 == 0 and head[:half] == head[half:] else 0
            if span:
                line = "　" + "　".join(head[:span])
        elif span and line.startswith("· "):
            cells = _md_cells(line[2:])
            out += ["· " + "　".join(cells[k : k + span]) for k in range(0, len(cells), span)]
            continue
        out.append(line)
    if footer:
        out += ["", f"—— {footer}"]
    return "\n".join(out)


# QQ 官方 Markdown 会解释这些字符；正文里出现时整张卡退回纯文字，不做转义猜测。
_MD_UNSAFE_RE = re.compile(r"[*_`~\\<]|\]\(|^\s*(?:[#>+\-]|\d+[.)])\s", re.MULTILINE)


def _md_cells(text: str) -> list[str]:
    return [c.strip() for c in text.split("　") if c.strip()]


def card_markdown(
    title: str, lines: list[str], footer: str = "", *, semantic=None
) -> Optional[str]:
    """把卡片行转成 QQ 官方 Markdown 正文；含会被误解释的字符时返回 None。

    行类型沿用卡片约定：「◆ 标签：值」/「◆ 小节」、「· 单元格」列表行、
    紧跟小节的「　表头」行、列表行后的「　续行」、「※ 注释」。
    """
    title, lines, footer, indices = _plain_parts(title, lines, footer)
    title = _text_page_title(title, lines, indices, semantic)
    # 「§CHART / §RANGES」机器行都在行首（_plain_parts 已展开；剩下的是未知机器行 ⇒ 不转）；
    # 正文里的 wiki 章节号「§Notes」不是机器行，不再让整卡退回纯文字
    if any(x.lstrip().startswith("§") or _MD_UNSAFE_RE.search(x) for x in [title, *lines, footer]):
        return None
    blocks: list[list[str]] = []

    def block(kind: str) -> list[str]:
        if not blocks or blocks[-1][0] != kind:
            blocks.append([kind])
        return blocks[-1]

    prev = ""
    keyed = semantic.key_values if semantic else {}
    span = 0  # 双栏表（表头左右重复）每行拆成两条，一条一件
    group = ""
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if not line.strip():
            prev = ""
            continue
        source = indices[i]
        role = semantic.row_role(source) if semantic else None
        if role or line.startswith("◆"):
            span, group = 0, ""
            body = line.removeprefix("◆").strip()
            label, sep, value = keyed.get(source) or _kv_partition(body)
            if role != "section" and sep and value.strip():
                block("kv").append(f"**{label}**{sep}{value.strip()}")
            elif role == "kv":
                block("kv").append(body)
            else:
                blocks.append(["head", f"**{body}**"])
        elif line.startswith("·"):
            cells = _md_cells(line[1:])
            if len(cells) == 1 and re.fullmatch(r"\[[^\]]+\]", cells[0]):
                blocks.append(["head", f"**{cells[0][1:-1]}**"])
            elif cells:
                for k in range(0, len(cells), span or len(cells)):
                    row = cells[k : k + (span or len(cells))]
                    tag = re.fullmatch(r"\[([^\]]+)\]", row[0])
                    if tag and len(row) > 1:
                        # 「[古纪]　捕获…」这类分组首格：同组只出一次小标题
                        if group != tag.group(1):
                            group = tag.group(1)
                            blocks.append(["head", f"**{group}**"])
                        row = row[1:]
                    rest = " · ".join(row[1:])
                    block("list").append(f"- **{row[0]}**" + (f" · {rest}" if rest else ""))
        elif line.startswith("※"):
            blocks.append(["note", "> " + line[1:].strip()])
        elif (
            line.startswith("　")
            and prev.startswith(("·", "　"))
            and blocks[-1:]
            and blocks[-1][0] == "list"
        ):
            # 列表行的说明续行：挂成子项，避免与下一条混在一起
            blocks[-1].append("    - " + " ".join(_md_cells(line)))
        elif line.startswith("　") and nxt.startswith("·"):
            head = _md_cells(line)
            half = len(head) // 2
            span = half if half and len(head) % 2 == 0 and head[:half] == head[half:] else 0
            blocks.append(["legend", "*" + " · ".join(head[: span or len(head)]) + "*"])
        else:
            block("text").append(line.strip())
        prev = line
    out = [f"## {title}"] if title else []
    for kind, *rows in blocks:
        # 段内换行用行尾两个空格；列表与引用各自成块
        out.append(("  \n" if kind in ("kv", "text") else "\n").join(rows))
    if footer:
        out.append("***")
        out.append(footer)
    return "\n\n".join(out)


def _wrap_cjk(line: str, width: int) -> list[str]:
    """逐字符换行（全角按 2 列），超长行折行显示。"""
    if display_width(line) <= width:
        return [line]
    out: list[str] = []
    cur = ""
    cur_w = 0
    for ch in line:
        cw = 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1
        if cur_w + cw > width:
            out.append(cur)
            cur, cur_w = ch, cw
        else:
            cur += ch
            cur_w += cw
    if cur:
        out.append(cur)
    return out
