"""赏金时间和 Oracle 地区数据，供取数、消息与推送共用。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from .. import de_worldstate
from ..display_time import parse_iso


def bounty_expiry(value: object) -> Optional[datetime]:
    """赏金 Oracle 返回 UTC ISO 时间或 Unix 秒、毫秒。"""
    if isinstance(value, str):
        value = value.strip()
        if not value.isdecimal():
            return parse_iso(value)
    elif type(value) not in (int, float):
        return None
    try:
        milliseconds = de_worldstate._ms(value)
        if milliseconds is not None and milliseconds > 0:
            return datetime.fromtimestamp(milliseconds / 1000, timezone.utc)
    except (ValueError, OSError, OverflowError):
        pass
    return None


ORACLE_REGIONS: tuple[tuple[str, str, str], ...] = (
    # (bounty_pools 键, oracle 的 SyndicateMissions Tag, 显示名)
    ("Holdfasts", "ZarimanSyndicate", "羽化之穹（扎里曼）"),
    ("EntratiLab", "EntratiLabSyndicate", "解剖圣所（实验室）"),
    ("HexCity", "HexSyndicate", "霍瓦尼亚（1999）"),
    ("TauFornax", "TauFornaxSyndicate", "熔城（熔城联盟）"),
)
