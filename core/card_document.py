"""文本和图片共享的卡片结构。这里只定义字段、分页和标记，不读取字体或主题。"""

from __future__ import annotations

import re
from typing import Optional
from dataclasses import dataclass, field

from . import i18n
from .market_contacts import ListingContact
from .ui_messages import ui

# 行内标记：⟦pol:<key>⟧ = 极性小图标（画图模式就地绘制，文本模式剥掉）。
# 生成方见 core/wiki_intro.py（知识库「自带极性：…」行）。
_POL_MARK_RE = re.compile(r"⟦pol:([a-z_]+)⟧")


def chart_volume_label() -> str:
    return "成交量" if i18n.uses_tc_pack() or not i18n.is_en() else "Volume"


def chart_volume(value: object) -> int | None:
    """保持 0 笔成交与缺失数据分离；WebChat JSON 往返也安全。"""
    if isinstance(value, str) and value.isdecimal() and len(value) <= 16:
        value = int(value)
    elif type(value) is float and value.is_integer():
        value = int(value)
    return value if type(value) is int and 0 <= value < 2**53 else None


_EN_KV_RE = re.compile(r"^◆\s*([^:：]{1,30}): +\S")


def _is_kv_line(line: str) -> bool:
    """「◆ 标签：值」（英文模式也认 ``◆ Label: value``）。"""
    return "：" in line or (i18n.locale_spec().id == "en" and _EN_KV_RE.match(line) is not None)


def _kv_partition(body: str) -> tuple[str, str, str]:
    """``partition("：")`` 的英文兼容版：英文模式也按首个 ": " 切，分隔符原样带回。"""
    label, sep, value = body.partition("：")
    if sep or i18n.locale_spec().id != "en":
        return label, sep, value
    label, sep, value = body.partition(": ")
    if sep and len(label) <= 30:
        return label, ": ", value
    return body, "", ""


_SEG_MARK_RE = re.compile(r"(⟦/?[a-z]⟧)")


# 组合色 → 其「非指定列」变体字母（§RANGES 展开用）
_SPAN_DIM = {"a": "d", "m": "e", "y": "f", "t": "h"}


_TENT_SPLIT_RE = re.compile(r"⟦tents⟧")


# 蓝色高亮的点位任务 = 攻略视频推荐的四个快速任务（卡面注脚「蓝字 = 快速任务」）。
# 官方简中链名；比对前去空白——「捕获 Grineer 特工」带空格。
# ⚠️ 拼写以 tents 实际用的 bounty_jobs_zh.json 为准：「搜索并救援」（另一张
#    官方表 bounty_job_names.json 写「搜索与救援」，两种拼写都收防串表）。
_TENT_BLUE_TASKS = frozenset(
    {
        "捕获grineer特工",
        "找出遗失的器物",
        "取回被偷的器物",
        "搜索并救援",
        "搜索与救援",
        # 英文模式的同一组任务（DE 英文赏金名，比对键同样去空白、小写）
        "capturethegrineeragent",
        "findthehiddenartifact",
        "reclaimthestolenartifact",
        "searchandrescue",
    }
)
_TENT_BLUE_TASKS_TC = frozenset(
    {"捕獲grineer特工", "找出遺失的器物", "取回被偷的器物", "搜索並救援", "搜索與救援"}
)


def _tents_of(text: str) -> Optional[list[list[str]]]:
    """拆 ⟦tents⟧ 机器行 → ``[[标题, 任务…], …]``；非机器行返回 None。"""
    if "⟦tents⟧" not in text:
        return None
    blocks: list[list[str]] = []
    for seg in _TENT_SPLIT_RE.split(text):
        parts = [p.strip() for p in seg.split("｜") if p.strip()]
        if parts:
            blocks.append(parts)
    return blocks or None


def _tent_norm(name: str) -> str:
    """任务名比对键：去空白 + 小写（「捕获 Grineer 特工」→「捕获grineer特工」）。"""
    return re.sub(r"[\s\u3000]+", "", name).lower()


def _is_fast_tent_task(name: str) -> bool:
    key = _tent_norm(name)
    return key in _TENT_BLUE_TASKS or (i18n.uses_tc_pack() and key in _TENT_BLUE_TASKS_TC)


_PAGE_RE = re.compile(r"（第(\d+)/(\d+)页(?:[，,]\s*共(\d+)[^\d）]*)?）")
# 英文分页规范写法："(Page N/M)" 或 "(Page N/M, K total)"（total 后可跟名词，如 "48 total items"）
_PAGE_RE_EN = re.compile(r"\s*\(Page (\d+)/(\d+)(?:,\s*(\d+)[^\d)]*)?\)")


def _title_page(title: str):
    pattern = i18n.tc_page_pattern() if i18n.uses_tc_pack() else _PAGE_RE
    return pattern.search(title) or _PAGE_RE_EN.search(title)


def _text_page_title(title: str, lines, indices, semantic) -> str:
    position = semantic.page_position if semantic else None
    if position is None:
        return title
    page, total = position
    if semantic.page_line is not None and any(
        i == semantic.page_line and f"{page}/{total}" in line
        for i, line in zip(indices, lines, strict=True)
    ):
        return title
    old = _title_page(title)
    if old:
        if tuple(map(int, old.group(1, 2))) == position:
            return title  # 保留原有的总条数和用语
        title = title[: old.start()] + title[old.end() :]
    if old or total > 1:
        title += ui("card.page_suffix", page=page, total=total)
    return title


def _image_page_title(title: str, semantic) -> tuple[str, str]:
    position = semantic.page_position if semantic else None
    if position is None:
        return title.strip(), ""
    if old := _title_page(title):
        title = title[: old.start()] + title[old.end() :]
    page, total = position
    return title.strip(), f"{page}/{total}"


@dataclass
class DisplayRows:
    """仅包含可展示的结构化数据。来源、密语、操作和原始 API 对象不随行传递。"""

    route: str
    items: list[dict] = field(default_factory=list)
    intro: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    summary: str = ""

    def with_context(self, lines: list[str], start: int, stop: int) -> list[str]:
        """把一段已登记的表格或任务替换为具名行，前后说明留在原位置。"""
        if not self.items:
            return lines
        self.intro = lines[:start]
        self.notes = lines[stop:]
        return self.attach(lines)

    def attach(self, lines: list[str]) -> list[str]:
        """沿用格式化函数的列表返回值。调用方不读取额外字段时可照常处理文字。"""
        return _CardLines(lines, display_rows=self)


@dataclass
class CardTable:
    roles: tuple[str, ...]
    members: list[tuple[int, tuple[str, ...], bool]] = field(default_factory=list)
    split: int = 0
    aligned: bool = False

    def append(self, lines, cells, *, header=False):
        cells = tuple(cells)
        if len(cells) > len(self.roles):
            raise ValueError(self.roles)
        self.members.append((len(lines), cells, header))
        lines.append(("　" if header else "· ") + "　".join(cells))


@dataclass
class CardPage:
    route: str
    variant: str
    theme: str
    tables: list[CardTable] = field(default_factory=list)
    key_values: dict[int, tuple[str, str, str]] = field(default_factory=dict)
    sections: dict[int, str] = field(default_factory=dict)
    records: list[dict] = field(default_factory=list)
    total: int | None = None
    grids: dict[int, tuple[str, ...]] = field(default_factory=dict)
    task_lines: dict[int, tuple[str, str, str, str]] = field(default_factory=dict)
    mission_prefixes: dict[int, str] = field(default_factory=dict)
    section_timers: dict[int, str] = field(default_factory=dict)
    key_value_image_padding: dict[int, str] = field(default_factory=dict)
    page_position: tuple[int, int] | None = None
    page_line: int | None = None
    help_commands: dict[int, tuple[tuple[str, int], ...]] = field(default_factory=dict)
    listings: dict[int, ListingContact] = field(default_factory=dict)
    search_terms: dict[int, str] = field(default_factory=dict)  # public aliases, never rendered

    def table(self, lines, roles, headers, *, split=0, aligned=False):
        table = CardTable(tuple(roles), split=split, aligned=aligned)
        table.append(lines, headers, header=True)
        self.tables.append(table)
        return table

    def table_from_lines(self, lines, roles, header, stop):
        """登记仍供文字降级使用的行，角色由生产端传入。"""
        table = CardTable(tuple(roles))
        for i in range(header, stop):
            cells = lines[i].removeprefix("· ").lstrip("　").split("　")
            table.members.append((i, tuple(cells), i == header))
        self.tables.append(table)

    def section(self, lines, title, *, role="section", timer=""):
        position = len(lines)
        self.sections[position] = role
        if timer:
            self.section_timers[position] = timer
        lines.append(f"◆ {title}" + (f"　{timer}" if timer else ""))

    def grid(self, lines, cells):
        self.grids[len(lines)] = tuple(cells)
        lines.append("· " + "　".join(cells))

    def task(self, lines, label, sep, mission, challenge):
        self.task_lines[len(lines)] = (label, sep, mission, challenge)
        lines.append(f"　　{label}{sep}" + " ".join(filter(None, (mission, challenge))))

    def kv(self, lines, label, value, sep, *, image_padding=None):
        self.key_values[len(lines)] = (label, sep, value)
        if image_padding is not None:
            self.key_value_image_padding[len(lines)] = image_padding
        lines.append(f"◆ {label}{sep}{value}")

    def summary(self, lines, text):
        """整句或带标签的摘要。分隔符只影响绘制方式。"""
        body = text.removeprefix("◆").strip()
        self.key_values[len(lines)] = _kv_partition(body)
        self.key_value_image_padding[len(lines)] = "："
        lines.append(text)

    def heading(self, lines, text):
        """登记已翻译的章节标题，保留原行。"""
        self.sections[len(lines)] = "section"
        lines.append(text)

    def row_role(self, index):
        if index in self.key_values:
            return "kv"
        if index in self.sections:
            return "section"
        return None

    def help_row(self, lines, commands, description):
        self.help_commands[len(lines)] = tuple(
            (command, i % 4) for i, command in enumerate(commands)
        )
        lines.append(f"· {' / '.join(commands)}　{description}")

    def remap(self, positions):
        if self.page_line is not None:
            self.page_line = positions.get(self.page_line)
        for table in self.tables:
            table.members = [(positions[i], cells, header) for i, cells, header in table.members]
        for name in (
            "sections",
            "key_values",
            "key_value_image_padding",
            "grids",
            "task_lines",
            "mission_prefixes",
            "section_timers",
            "help_commands",
            "listings",
            "search_terms",
        ):
            values = getattr(self, name)
            setattr(self, name, {positions[i]: value for i, value in values.items()})

    def table_rows(self):
        return {
            i: (cells, header, table.split)
            for table in self.tables
            for i, cells, header in table.members
        }


@dataclass(frozen=True)
class CardSemantics:
    pages: tuple[CardPage, ...]

    def at(self, index):
        return self.pages[index] if index < len(self.pages) else None


class _CardLines(list):
    """供三参数渲染适配器转发正文及其结构。"""

    def __init__(self, lines, semantic=None, *, display_rows=None):
        super().__init__(lines)
        self.semantic = semantic
        self.display_rows = display_rows


# 文字与卡片共同遵守的单页内容上限。
MAX_BODY_LINES = 90
