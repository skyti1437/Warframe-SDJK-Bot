"""Anonymous fixtures for the theme preview endpoint."""

import json
from pathlib import Path

from .. import render as R

SAMPLE_TYPES = ("timers", "fissures", "wm", "relic", "help", "long")


def sample(kind):
    """Fixed, anonymous data. Exercise real semantic tables without a client."""
    lang = "tc" if R.i18n.uses_tc_pack() else "en" if R.i18n.is_en() else "zh"
    stub = Path(__file__).with_name("samples.json")
    dataset = json.loads(stub.read_bytes())[lang]
    if kind == "long":
        # Use only the same packaged node names and mission labels the command uses.
        # This is a synthetic list, not a live world-state request.
        if __package__ == "presentation.lab_cards":
            from core.formatters import _fissure_faction
            from core.de_worldstate import _node_name, sol_node, fissure_mission as fissure_fields
        else:
            from ...core.formatters import _fissure_faction
            from ...core.de_worldstate import (
                _node_name,
                sol_node,
                fissure_mission as fissure_fields,
            )

        nodes = (
            (401, 27, 39, 123, 2),
            (125, 70, 406, 131, 96),
            (83, 1, 118, 407, 84),
            (38, 195, 181, 409, 411),
            (741, 744, 747, 742, 745),
            (717, 718, 230, 232, 302),
        )
        title, rows = dataset["fissures"]
        lines = rows[:2]
        for tier, group in zip(rows[2:], nodes, strict=True):
            for j, node_id in enumerate(group):
                key = f"SolNode{node_id}"
                cells = tier.split("　")
                cells[1] = fissure_fields(key)[0]
                cells[2] = _node_name(key)
                cells[3] = _fissure_faction(sol_node(key))
                cells[4] = (
                    {"zh": "钢铁", "en": "Steel Path", "tc": "鋼韌之道"}[lang]
                    if j in (1, 3)
                    else ""
                )
                minutes = len(lines) + j * 4
                cells[-1] = {
                    "zh": f"剩余 {minutes}分钟",
                    "tc": f"剩餘 {minutes} 分鐘",
                    "en": f"{minutes}m left",
                }[lang]
                lines.append("　".join(cells))
        kind = "fissures"
    else:
        title, lines = dataset[kind]
    bottom = {
        "zh": "排版预览 · 模拟数据",
        "en": "Layout preview · Demo data",
        "tc": "排版預覽 · 模擬資料",
    }[lang]
    if kind == "timers":
        return title, lines, bottom
    if kind == "help":
        page = R.CardPage("help", "help", "COMMAND CODEX")
        for i, line in enumerate(lines):
            if line.startswith("· "):
                names = line[2:].split("　")[0].split(" / ")
                page.help_commands[i] = tuple((s, n % 4) for n, s in enumerate(names))
    elif kind == "fissures":
        page = R.CardPage(kind, "fissure", "VOID FISSURES")
        page.table_from_lines(
            lines, ("chip", "mission", "node", "faction", "chip", "timer"), 1, len(lines)
        )
    elif kind == "wm":
        page = R.CardPage(kind, "market", "WARFRAME.MARKET", page_position=(1, 1))
        page.table_from_lines(lines, ("value", "value", "name", "value"), 2, 4)
    elif kind == "relic":
        page = R.CardPage(kind, "relic_rewards", "VOID RELICS")
        page.table_from_lines(lines, ("chip", "reward", "ducats", "value", "value"), 2, 9)
    else:
        raise ValueError("Unavailable sample")
    if kind in ("relic", "wm"):
        page.key_values[0] = R._kv_partition(lines[0][1:].strip())
        page.sections[1] = "section"
    return title, R._CardLines(lines, page), bottom
