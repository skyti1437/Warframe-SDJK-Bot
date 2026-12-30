# -*- coding: utf-8 -*-
"""指令可见性与示例命令查询辅助，供玩家工具（掉落/清单/今日/缺件/精通）复用。"""

from __future__ import annotations

from .. import i18n
from ..store import GroupStore, group_scope

_EXAMPLES = {
    "bounty": ("赏金", "bounty", "賞金"),
    "incursions": ("侵袭", "incursions", "侵襲"),
    "sortie": ("突击", "sortie", "突擊"),
    "archon": ("执刑官", "archon", "執政官"),
    "deeparchimedea": ("深层科研", "eda", "深度探研"),
    "temporalarchimedea": ("时光科研", "eta", "時空探研"),
    "calendar": ("日历", "calendar", "日曆"),
    "incarnon": ("灵化", "incarnon", "靈化"),
    "nightwave": ("电波", "nightwave", "電波"),
    "steelpath": ("钢铁之路", "steelpath", "鋼韌之道"),
    "descendia": ("沉沦", "descendia", "墮落淵獄"),
    "natahgasa": ("娜塔喀萨", "natahgasa", "娜塔喀薩"),
    "cetus": ("平原", "cycles", "平原"),
    "voidtrader": ("奸商", "baro", "虛空商人"),
    "fissures": ("裂隙", "fissures", "裂縫"),
    "trend": ("走势 膛线", "trend Serration", "走勢 膛線"),
}


_GROUP_PROTECTED_COMMANDS = frozenset({"help", "status"})


def disabled_for(host, event) -> frozenset[str]:
    from ..command_catalog import _global_disabled_commands

    blocked = set(_global_disabled_commands(getattr(host, "cfg", None)))
    groups = getattr(host, "groups", None)
    if event is not None and isinstance(groups, GroupStore):
        blocked |= (
            set(groups.disabled_commands(group_scope(event, groups))) - _GROUP_PROTECTED_COMMANDS
        )
    return frozenset(blocked)


def example_for(_host, command: str) -> str:
    pair = _EXAMPLES.get(command)
    if not pair:
        return command
    return pair[2] if i18n.uses_tc_pack() else pair[1] if i18n.is_en() else pair[0]
