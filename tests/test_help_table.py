# -*- coding: utf-8 -*-
"""帮助卡列对齐/配色链路离线测试：python3 tests/test_help_table.py

2026-09-14 玩家反馈「指令和介绍颜色太接近」「一行三个指令要三个颜色」。
根因：帮助卡说明列整体超宽，触发 render() 的列宽安全阀把 _table_mode
整个关掉 —— _draw_plain_cell（指令列金色 / 说明列压暗 / 「A / B / C」
多指令分色）整条链路从未执行，全卡退化成单色。

双列各自折行（_plan_help_columns），保住列对齐与配色。
纯逻辑检查可独立运行。安装 Pillow 时另外验证随包字体绘制的完整帮助卡。
"""

from __future__ import annotations

import ast
import asyncio
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import i18n, render  # noqa: E402
from core.parser import COMMAND_ALIASES, parse  # noqa: E402
from core.render import _plan_help_columns, _split_cells  # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


# 假宽度函数：CJK/全角按 2、其余按 1（测试只要单调可复现，不要像素精度）
def w(text: str) -> float:
    return float(sum(2 if ord(c) > 0x2E7F else 1 for c in text))


def wrap(text: str, budget: float, *, strict: bool = False) -> list[str]:
    out, cur, cur_w = [], "", 0.0
    for ch in text:
        cw = w(ch)
        if cur and cur_w + cw > budget:
            out.append(cur)
            cur, cur_w = ch, cw
        else:
            cur += ch
            cur_w += cw
    if cur:
        out.append(cur)
    return out


# ------------------------------------------------ 不超宽：原样返回，不折行
cells = [(0, "帮助", "指令总览"), (1, "赏金", "各地区轮换")]
wrap_map, widths = _plan_help_columns(cells, wrap, w, 80, gap=4)
check("不超宽不折行", wrap_map == {}, f"{wrap_map}")
check("未折行时保留原列宽", widths == [4.0, 10.0], str(widths))

# ------------------------------------------------ 超宽：长说明折行、短说明不动
cells = [
    (0, "帮助", "指令总览"),
    (1, "蹲 取消", "取消订阅：蹲 取消=全部；带筛选词=只取消匹配项（词序随意）"),
]
wrap_map, widths = _plan_help_columns(cells, wrap, w, 50, gap=4)
check("超宽触发折行", 1 in wrap_map, str(wrap_map.keys()))
check("短说明不在折行表", 0 not in wrap_map)
segs = [value for _, value in wrap_map.get(1, ())]
check("折行≥2段", len(segs) >= 2, str(segs))
budget = 50 - widths[0] - 4
check(
    "每段都不超预算",
    all(w(s) <= budget for s in segs),
    f"budget={budget} segs={[(s, w(s)) for s in segs]}",
)
check("折行后说明列符合预算", widths[1] <= budget, str(widths))
check("折行不丢字", "".join(segs) == cells[1][2])

# ------------------------------------------------ 超长指令留出说明宽度，两列分别延续
long_key = "loadoutrecommend <weapon> [mode] [target options]"
short_value = "Categories and subscriptions"
wrap_map, widths = _plan_help_columns([(0, long_key, short_value)], wrap, w, 80, gap=4)
parts = wrap_map.get(0, [])
check("超长指令折行并限制左列宽度", len(parts) > 1 and widths[0] <= 80 * 0.46, str(parts))
check("指令折行时说明仍从首行开始", bool(parts) and parts[0][1] == short_value, str(parts))
check("指令续行不丢字", "".join(key for key, _ in parts) == long_key, str(parts))

# ------------------------------------------------ 空输入
wrap_map, widths = _plan_help_columns([], wrap, w, 80, gap=4)
check("空输入安全", wrap_map == {} and widths == [0.0, 0.0], f"{wrap_map} {widths}")

# ------------------------------------------------ _split_cells 配合「·」剥离
cells_line = _split_cells("· 活动 / 武形秘仪 / 九重天　限时活动 / Conclave / 航道星舰")
check(
    "切列剥点+保住斜杠词条",
    cells_line == ["活动 / 武形秘仪 / 九重天", "限时活动 / Conclave / 航道星舰"],
    str(cells_line),
)
check("多指令词条可按「 / 」分成3段", len(cells_line[0].split(" / ")) == 3)

# 直接读取 HELP_TOPIC 字面值，纯逻辑检查无需导入包含 OCR 依赖的插件入口。
main_source = Path(__file__).resolve().parents[1] / "main.py"
(topics_node,) = (
    node.value
    for node in ast.parse(main_source.read_text(encoding="utf-8")).body
    if isinstance(node, ast.AnnAssign)
    and isinstance(node.target, ast.Name)
    and node.target.id == "HELP_TOPIC"
)
topics = ast.literal_eval(topics_node)
pairs = []
for items in topics.values():
    for cmd, desc in items:
        pairs.append((len(pairs), cmd, desc))
wrap_map, widths = _plan_help_columns(pairs, wrap, w, 220, gap=4)
check("真实帮助数据：折行后两列不超预算", sum(widths) + 4 <= 220, str(widths))
check("真实帮助数据：说明不含全角空格（切列安全）", all("　" not in d for _, _, d in pairs))
check("真实帮助数据：说明不含换行", all("\n" not in d for _, _, d in pairs))


def verify_pillow_help():
    from test_card_locale_audit import (
        AuditRenderer,
        body_calls,
        plugin,
        validate_page,
        verify_help_columns,
    )

    host = object.__new__(plugin.WarframeSDJK)
    host.cfg = {"disabled_commands": []}
    with (
        tempfile.TemporaryDirectory(prefix="sdjk-help-table-") as root,
        i18n.use_lang("zh"),
        patch.object(render._Fonts, "SYSTEM", []),
    ):
        reply = asyncio.run(host._h_help(parse("帮助"), None, "pc"))
        renderer = AuditRenderer(Path(root), required=True)
        semantic = reply.card_page()
        assert semantic and semantic.variant == "help" and semantic.theme == "COMMAND CODEX"
        assert list(semantic.help_commands.values()) == [
            tuple((command, i) for i, command in enumerate(label.split(" / ")))
            for _, label, _ in pairs
        ]
        path = renderer.render("使用指南", reply.lines, reply.footer, semantic=semantic)
        (page,) = renderer.pages
        assert renderer._table_mode, "双列安全阀关闭了帮助表格"
        validate_page(page, "zh", "help")
        assert not page["missing"], page["missing"]
        assert page["kicker"] == "COMMAND CODEX"
        colors = (render.GOLD_BRIGHT, render.CYAN, render.VIOLET, render.GREEN)
        assert len(set(colors)) == 4 and render.ImageRenderer._HELP_CMD_COLORS == colors
        with render.Image.open(path) as image:
            verify_help_columns(image, page)

        headings = (
            "最常用",
            "周期与日常",
            "周常轮换",
            "商店",
            "市场与紫卡",
            "遗物与资源",
            "伤害与配卡",
            "资料与推送",
        )
        drawn = body_calls(page)
        assert tuple(plugin.HELP_TOPIC) == headings
        assert [call["value"] for call in drawn if call["value"] in headings] == list(headings)
        grid = page["legacy_grids"]
        commands = ("警报", "入侵", "活动", "武形秘仪")
        multicolor = [
            (call["value"], call["color"])
            for row in grid
            if row["cells"][0] == " / ".join(commands)
            for call in row["drawn"]
            if call["value"] in commands
        ]
        assert multicolor == list(zip(commands, colors, strict=True)), multicolor

        def compact(value):
            return re.sub(r"\s+", "", value)

        for column in (0, 1):
            expected = compact("".join(row[column + 1] for row in pairs))
            actual = []
            for row in grid:
                boundary = row["columns"][1]
                calls = [
                    call for call in row["drawn"] if (call["xy"][0] >= boundary) == bool(column)
                ]
                actual.extend(call["value"] for call in calls)
                assert all(
                    call["color"] == render.INK_FAINT
                    if column
                    else call["color"] in (*render.ImageRenderer._HELP_CMD_COLORS, render.GOLD_DIM)
                    for call in calls
                ), (column, calls)
            actual_text = compact("".join(actual))
            if column:
                # 排版会剥掉折行边界的顿号，正文和指令仍须完整落笔。
                expected, actual_text = (
                    value.replace("、", "") for value in (expected, actual_text)
                )
            assert actual_text == expected, f"第 {column + 1} 列丢行或截字"

        # 有些路由（例如帮助和状态）在注脚中列出。先核对注脚完整绘制，
        # 再用实际左列和注脚对注册路由逐项找代表性写法。
        def note_text(value):
            return re.sub(r"[·｜、]", "", compact(value))

        drawn_body = note_text("".join(call["value"] for call in drawn))
        notes = [line for lines in plugin.HELP_NOTES.values() for line in lines]
        missing_notes = [note for note in notes if note_text(note) not in drawn_body]
        assert not missing_notes, missing_notes
        note_examples = ("帮助", "状态")
        assert all(example in drawn_body for example in note_examples)
        examples = [part for _, label, _ in pairs for part in label.split(" / ")]
        covered = {parse(example).command for example in [*examples, *note_examples]}
        assert len(COMMAND_ALIASES) == 59 and covered == COMMAND_ALIASES.keys(), (
            sorted(COMMAND_ALIASES.keys() - covered),
            examples,
        )
        return f"8 组 / 59 路由，四色像素 {page['help_color_pixels']}"


if not render.Image:
    print("[SKIP] 帮助卡真渲染需要 Pillow，双列纯逻辑已检查")
else:
    try:
        result = verify_pillow_help()
    except AssertionError as exc:
        check("随包字体渲染全量帮助卡", False, str(exc))
    else:
        check(f"随包字体渲染全量帮助卡（{result}）", True)

print()
if FAILED:
    print(f"FAILED {len(FAILED)}: " + "; ".join(FAILED))
    sys.exit(1)
print("ALL PASS")
