"""从已产生的表格读取显示字段。只接受声明过的变体和列角色，保留表外说明。"""

from __future__ import annotations

if "." in __package__:
    from ..core.ui_messages import ui
    from ..core.card_document import DisplayRows
    from ..core.card_text import _plain_parts
    from ..presentation.interfaces.catalog import FIELDS
else:
    from core.ui_messages import ui
    from core.card_document import DisplayRows
    from core.card_text import _plain_parts
    from presentation.interfaces.catalog import FIELDS

# 角色是生产端契约，不能从本地化的表头或任意单元格猜测内容。
_TABLES = {
    "arbitration": ("arbitration", ("value", "node", "mission", "faction", "rating")),
    "arbtable": ("arbitration", ("value", "node", "node", "mission", "faction", "rating")),
    "synthtargets": ("synthesis", ("name", "node", "mission_faction")),
    "primevault": ("redemption", ("chip", "name", "value")),
    "flashsales": ("bundles", ("name", "prose")),
    "relic": ("relic_rewards", ("chip", "reward", "ducats", "value", "value")),
    "parts": ("relic_piece", ("name", "value", "prose")),
    "farm": ("farming", ("name", "name", "value", "prose")),
    "ducats": ("ducats", ("value", "name", "ducats", "value", "value")),
    "drops": ("drops", ("name", "value")),
    "wfplan": ("expedition", ("value", "name", "value", "value", "value")),
    "checklist": ("checklist", ("name", "value")),
    "today": ("today", ("name", "value")),
    "foundry": ("foundry", ("name", "value")),
}


def plain_lines(lines):
    """清理仅供原卡绘图的标记，同时保留表外提示、来源与命令。"""
    return tuple(_plain_parts("", list(lines), "", keep_columns=True)[1])


def legend(lines, lang):
    """可换色的排版沿用正负符号，图例不承诺原生颜色。"""
    old = ui("riven.stats_legend")
    if not any(s.startswith(old) for s in lines):
        return lines
    new = {
        "zh": "※ ▲ 正面词条 · ▼ 负面词条",
        "tc": "※ ▲ 正面詞條 · ▼ 負面詞條",
        "en": "※ ▲ Positive stats · ▼ Negative stats",
    }[lang]
    return [x.replace(old, new, 1) if x.startswith(old) else x for x in lines]


def _cell(value):
    # 单元格可能包含杜卡德颜色和清单进度的语义标记。禁止把整段机器行解释成列。
    parts = plain_lines([value])
    return "\n".join(parts)


def display_for(reply, route):
    direct = reply.display_rows
    if direct is not None:
        return direct if direct.route == route else None
    if route not in _TABLES or reply.pages:
        return None
    variant, roles = _TABLES[route]
    page = reply.card_page()
    if not page or page.variant != variant or not page.tables:
        return None
    # 农场的第二张表（推荐位置）与其余说明按原序保留，不能当成部件数据。
    grouped = route in ("checklist", "drops")
    tables = page.tables if grouped else page.tables[:1]
    lines = reply.lines
    result = DisplayRows(route)
    start = end = None
    for table in tables:
        columns = FIELDS[route]
        optional_chance = route == "relic" and table.roles == roles + ("value",)
        if (table.roles != roles and not optional_chance) or len(table.members) < 2:
            return None
        first, header, is_heading = table.members[0]
        if not is_heading or first < 0 or first + len(table.members) > len(lines):
            return None
        begin = first
        section = ""
        if route == "checklist":
            begin = first - 1
            if begin < 0 or begin not in page.sections:
                return None
            section = _cell(lines[begin]).removeprefix("◆").strip()
        elif route == "drops":
            if len(header) != 2:
                return None
            section = " · ".join(header)
        if start is None:
            start = begin
        elif end != begin:
            return None
        end = first + len(table.members)
        for offset, (n, values, is_header) in enumerate(table.members[1:], 1):
            if is_header or n != first + offset or len(values) != len(table.roles):
                return None
            if not all(isinstance(x, str) for x in values):
                return None
            values = tuple(_cell(v) for v in values)
            if grouped:
                values = (section, *values)
            if route == "relic" and not optional_chance:
                values = (*values, "")
            if len(values) != len(columns):
                return None
            result.items.append(dict(zip(columns, values, strict=True)))
    if not result.items:
        return None
    result.intro = lines[:start]
    result.notes = lines[end:]
    return result
