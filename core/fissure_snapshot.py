"""Immutable fissure query input shared with the chat continuation."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from . import de_worldstate, formatters
from .commands.base import Reply
from .parser import PLATFORMS
from .formatting.fissures import _fissure_faction, mission_place

MAX_ROWS = 256
FILTER_LIMITS = {"query": 160, "window": 48}


@dataclass(frozen=True)
class FissureSnapshot:
    platform: str
    query: str
    fetched_at: int  # UTC Unix 毫秒
    rows: list[dict]

    @classmethod
    def capture(cls, rows, platform, query):
        """仅保留展示及既有 FissureFilter.match 所需字段。超限时保留原卡片。"""
        if len(query) > FILTER_LIMITS["query"] or platform not in PLATFORMS:
            return None
        now = int(time.time() * 1000)
        result = []
        for row in rows:
            if not row.get("expiry") or not de_worldstate._in_window(
                row, now, "activation", "expiry"
            ):
                continue
            if len(result) >= MAX_ROWS:
                return None
            item = {
                key: row.get(key) or ""
                for key in (
                    "id",
                    "tier",
                    "missionType",
                    "missionKey",
                    "missionCode",
                    "node",
                    "nodeKey",
                )
            }
            if any(not isinstance(v, str) or len(v) > 160 for v in item.values()):
                return None
            if not item["id"].strip():
                return None
            short_node, planet = mission_place(row)
            result.append(
                dict(
                    item,
                    isHard=bool(row.get("isHard")),
                    isStorm=bool(row.get("isStorm")),
                    expiry=de_worldstate._ms(row["expiry"]),
                    tierLabel=formatters.tier_cn(item["tier"]),
                    short_node=short_node[:160],
                    planet=planet[:160],
                    faction=_fissure_faction(row)[:160],
                    mission=formatters.fissure_mission_name(row),
                )
            )
        result.sort(key=lambda r: (formatters._TIER_ORDER.get(r["tier"], 99), r["expiry"]))
        # 宿主单卡 JSON 上限 1 MiB，给筛选、可见行索引及确认回执留出空间。
        if len(json.dumps(result, ensure_ascii=False).encode()) > 768 * 1024:
            return None
        return cls(platform, query, now, result)


@dataclass
class FissureReply(Reply):
    """数据字段可穿过分发器的 dataclasses.replace。"""

    fissure_view: FissureSnapshot | None = None
