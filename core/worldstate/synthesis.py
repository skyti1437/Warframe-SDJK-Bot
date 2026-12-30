"""每日结合目标。"""

from __future__ import annotations

import json
from functools import lru_cache

from .. import paths

from .factions import faction_name
from .nodes import _node_name, node_key_of, planet_name


# ---------------------------------------------------------------------------
# 各结构解析
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _synth_table() -> list[dict]:
    # 静态表（随包分发），worldstate 每 30 s 解析一次都会用到 ⇒ 只读一次盘

    try:
        return json.loads((paths.PKG_DATA / "synth_targets.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _parse_synth(raw: dict) -> list[dict]:
    """结合仪式目标（DE 源无此项，用 WFCD 静态表带出）。

    静态表的 mission/planet/faction 都是英文，这里补齐官方中文：
    节点名取 ``nodes_zh.json``（DE 官方导出），星球与派系走各自的中文表。
    """
    table = _synth_table()
    out = []
    for en, locs in table.items():
        first = (locs or [{}])[0]
        mission_en = first.get("mission", "")
        planet_en = first.get("planet", "")
        key = node_key_of(mission_en, planet_en)
        out.append(
            {
                "name": en,
                "planet": planet_name(planet_en),
                "mission": mission_en,
                "node": _node_name(key) if key else mission_en,
                "type": first.get("type", ""),
                "faction_en": first.get("faction", ""),
                "faction": faction_name(first.get("faction", "")),
                "spawn": first.get("spawn", ""),
                "active": True,
            }
        )
    return out
