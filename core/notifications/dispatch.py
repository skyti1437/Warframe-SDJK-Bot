"""事件检查顺序。仅在对应来源存在订阅时执行。"""

from __future__ import annotations

from .bounties import _ev_bounty
from .cycles import _ev_cambion, _ev_cetus, _ev_duviri, _ev_earth, _ev_vallis
from .events import _ev_alerts, _ev_goals, _ev_invasions, _ev_news, _ev_nightwave
from .merchants import _ev_deals, _ev_sliver, _ev_steel, _ev_trader
from .missions import _ev_arbi, _ev_archon, _ev_fissure, _ev_sortie, _ev_sp
from .rotations import _ev_calendar, _ev_rotations, _ev_vault


HANDLERS = (
    (("裂隙",), _ev_fissure),
    (("夜灵",), _ev_cetus),
    (("山谷",), _ev_vallis),
    (("魔胎",), _ev_cambion),
    (("地球",), _ev_earth),
    (("双衍",), _ev_duviri),
    (("活动",), _ev_goals),
    (("奸商",), _ev_trader),
    (("突击",), _ev_sortie),
    (("执刑官",), _ev_archon),
    (("仲裁",), _ev_arbi),
    (("钢路侵袭",), _ev_sp),
    (("钢精兑换",), _ev_steel),
    (("碎银兑换",), _ev_sliver),
    (("赏金",), _ev_bounty),
    (("灵化武器", "信条", "终幕"), _ev_rotations),
    (("阿耶兑换",), _ev_vault),
    (("1999日历",), _ev_calendar),
    (("电波",), _ev_nightwave),
    (("警报",), _ev_alerts),
    (("入侵",), _ev_invasions),
    (("新闻",), _ev_news),
    (("每日特惠",), _ev_deals),
)
