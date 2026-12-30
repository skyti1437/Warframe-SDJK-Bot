"""订阅参数、规则序列化与取消筛选。"""

from __future__ import annotations

import re
from typing import Optional

from .. import arbi
from ..parser import FissureFilter, MISSION_CN, TIER_CN, contains_fissure_tier, parse_fissure_filter

from .bounty_rules import _BOUNTY_REGION_WORDS, _BOUNTY_TYPE_HINTS, parse_bounty_rule


# 每种事件类型在 PushDaemon._last[platform] 里占用的基线键（按「平台 × 事件类型」独立管理）
BASELINE_KEYS: dict[str, tuple[str, ...]] = {
    "裂隙": ("fissure_ids",),
    "夜灵": ("cetus_state",),
    "山谷": ("vallis_state",),
    "魔胎": ("cambion_state",),
    "地球": ("earth_state",),
    "双衍": ("duviri_state",),
    "活动": ("goal_ids",),
    "奸商": ("trader_active",),
    "突击": ("sortie_id",),
    "执刑官": ("archon_id",),
    "仲裁": ("arbi_slot",),
    "钢路侵袭": ("sp_incursions",),
    "钢精兑换": ("steel_rotation",),
    "碎银兑换": ("sliver_reset",),
    "赏金": ("bounty_exp",),
    "灵化武器": ("incarnon_window",),
    "信条": ("tenet_window",),
    "终幕": ("coda_window",),
    "阿耶兑换": ("pv_key",),
    "1999日历": ("cal_season", "cal_day"),
    "电波": ("nw_ids",),
    "警报": ("alert_ids",),
    "入侵": ("invasion_ids",),
    "新闻": ("news_ids",),
    "每日特惠": ("deal_key",),
}

# 蹲类型 -> (说明, 是否已接线)
PUSH_EVENTS: dict[str, tuple[str, bool]] = {
    "裂隙": ("新虚空裂隙出现（支持 普通捕获,钢铁虚空生存 等筛选）", True),
    "夜灵": ("夜灵平野入夜（夜灵狩猎）", True),
    "山谷": ("奥布山谷温度切换（温暖 / 寒冷）", True),
    "魔胎": ("魔胎之境派系轮换（Fass / Vome）", True),
    "地球": ("地球昼夜交替（白天 / 夜晚）", True),
    "双衍": ("双衍王境螺旋（情绪）轮换", True),
    "奸商": ("虚空商人巴罗抵达/离开", True),
    "突击": ("每日突击刷新", True),
    "执刑官": ("每周执刑官猎杀刷新", True),
    "仲裁": ("仲裁换场次（可筛选：高效 / 传奇 / 生存 / 防御 …）", True),
    "钢路侵袭": ("钢铁之路每日侵袭刷新", True),
    # ★ C3（2026-10-03）：常规警报确已停用，但**活动型警报**（Tag=LotusGift
    #   等）会下发（实测 3 条：SolNode87/MT_ARTIFACT 等）—— 接线；同一 _id
    #   只推一次（alert_ids 基线去重）。
    "警报": ("活动型警报出现（常规警报已停用；如 Tenno 联合警报）", True),
    "入侵": ("新入侵出现", True),
    "新闻": ("官方新闻/热修发布", True),
    "每日特惠": ("达沃每日特惠刷新", True),
    "活动": ("限时活动开始 / 结束", True),
    "1999日历": ("1999 日历换季时提醒", True),
    "灵化武器": ("本周灵化轮换（钢铁回廊 9 周循环，周一 00:00 UTC）", True),
    "信条": ("信条武器库存与元素加成（每 96 小时）", True),
    "终幕": ("终幕武器批次轮换（A/B 两批每 96 小时）", True),
    "钢精兑换": ("Teshin 钢精兑换周轮换（每周一 00:00 UTC，8 件循环）", True),
    "碎银兑换": ("Palladino 裂罅碎块商店每周限购重置（周一 00:00 UTC）", True),
    "赏金": ("赏金轮换（扎里曼/实验室/1999/熔城；可筛 地区+任务，如 熔城 黑产）", True),
    "阿耶兑换": ("Prime 宝库轮换（Regal Aya 兑换包）", True),
    "电波": ("午夜电波每日/每周挑战刷新", True),
}

PUSH_ALIAS = {
    "钢精": "钢精兑换",
    "裂缝": "裂隙",  # 裂缝 = 裂隙
    "钢铁裂隙": "裂隙",
    "虚空裂隙": "裂隙",
    "九重天裂隙": "裂隙",
    "钢铁裂缝": "裂隙",
    "虚空裂缝": "裂隙",
    "九重天裂缝": "裂隙",
    "执刑官猎杀": "执刑官",
    "日历": "1999日历",
    "夜": "夜灵",
    "平原时间": "夜灵",
    "夜灵平野": "夜灵",
    "奥布山谷": "山谷",
    "金星": "山谷",
    "山谷温度": "山谷",
    "魔胎之境": "魔胎",
    "火卫二": "魔胎",
    "地球昼夜": "地球",
    "白天黑夜": "地球",
    "双衍王境": "双衍",
    "螺旋": "双衍",
    "情绪": "双衍",
}

# 别名自带的「预设筛选词」（与 core/parser.py::_PRESET_COMMANDS 同口径：虚空 = 普通）。
# 补回别名包含的筛选词，例如「蹲 钢铁裂隙」的「钢铁」，避免订阅范围扩大。
PUSH_ALIAS_PRESET = {
    "钢铁裂隙": "钢铁",
    "虚空裂隙": "普通",
    "九重天裂隙": "九重天",
    "钢铁裂缝": "钢铁",
    "虚空裂缝": "普通",
    "九重天裂缝": "九重天",
}

EVENT_CODES = {
    "裂隙": "fissures",
    "夜灵": "plains",
    "山谷": "vallis",
    "魔胎": "cambion",
    "地球": "earth",
    "双衍": "duviri",
    "奸商": "baro",
    "突击": "sortie",
    "执刑官": "archon",
    "仲裁": "arbitration",
    "钢路侵袭": "incursions",
    "警报": "alerts",
    "入侵": "invasions",
    "新闻": "news",
    "每日特惠": "dailydeal",
    "活动": "events",
    "1999日历": "calendar",
    "灵化武器": "incarnon",
    "信条": "tenet",
    "终幕": "coda",
    "钢精兑换": "steel",
    "碎银兑换": "slivers",
    "赏金": "bounties",
    "阿耶兑换": "vault",
    "电波": "nightwave",
}

_EVENT_NAMES = {code: old for old, code in EVENT_CODES.items()}

_EVENT_ROUTES = {
    "plains": "cetus",
    "vallis": "cetus",
    "cambion": "cetus",
    "earth": "cetus",
    "duviri": "cetus",
    "baro": "voidtrader",
    "dailydeal": "dailydeals",
    "steel": "steelpath",
    "slivers": "slivershop",
    "bounties": "bounty",
    "vault": "primevault",
}


def event_code(event):
    return EVENT_CODES.get(event, event)


def event_route(event):
    code = event_code(event)
    return _EVENT_ROUTES.get(code, code)


def canonical_rule(event_id, raw):
    if event_id == "fissures":
        branches = [
            {
                key: sorted(value) if isinstance(value, set) else value
                for key, value in group.items()
            }
            for group in parse_fissure_filter(raw).groups
        ]
        return {"version": 1, "branches": branches}
    if event_id == "bounties":
        return {"version": 1, **parse_bounty_rule(raw)}
    if event_id == "arbitration":
        tasks, ratings, _, unknown = arbi.parse_filter([raw])
        return {"version": 1, "tasks": sorted(tasks), "ratings": list(ratings), "unknown": unknown}
    return None


def decoded_rule(sub):
    spec = sub.rule_spec
    event = sub.event_id
    if isinstance(spec, dict) and type(spec.get("version")) is int and spec["version"] == 1:
        if event == "fissures" and _fissure_spec(spec) is not None:
            return spec
        schema = {
            "bounties": {"tags", "tasks", "challenges", "qualifiers", "words"},
            "arbitration": {"tasks", "ratings", "unknown"},
        }.get(event)
        if (
            schema
            and spec.keys() == schema | {"version"}
            and all(
                isinstance(spec[key], list) and all(isinstance(v, str) and v for v in spec[key])
                for key in schema
            )
        ):
            return spec
    return canonical_rule(event, sub.rule)


def _fissure_spec(spec):
    if (
        not isinstance(spec, dict)
        or spec.get("version") != 1
        or not isinstance(spec.get("branches"), list)
    ):
        return None
    groups = []
    for group in spec["branches"]:
        if (
            not isinstance(group, dict)
            or not group
            or not group.keys() <= {"tiers", "missions", "hard", "storm", "void", "substr"}
        ):
            return None
        row = {}
        for key, value in group.items():
            if (
                key in {"tiers", "missions"}
                and isinstance(value, list)
                and value
                and all(isinstance(v, str) and v for v in value)
            ):
                row[key] = set(value)
            elif key in {"hard", "storm", "void"} and type(value) is bool:
                row[key] = value
            elif key == "substr" and isinstance(value, str) and value.strip():
                row[key] = value
            else:
                return None
        groups.append(row)
    return FissureFilter(groups)


def normalize_event(word: str) -> Optional[str]:
    w = word.strip()
    if w in PUSH_EVENTS:
        return w
    return _EVENT_NAMES.get(w.casefold()) or PUSH_ALIAS.get(w)


def alias_preset(word: str) -> Optional[str]:
    """别名自带的预设筛选词（如 钢铁裂隙 → 钢铁）；没有则 None。"""
    return PUSH_ALIAS_PRESET.get(word.strip())


def subscription_event(toks, *, event_aliases=None):
    event_type = None
    rest: list[str] = []
    has_tier = any(contains_fissure_tier(t) for t in toks)
    steel_filter = any(t.casefold() == "steel" for t in toks) and (
        has_tier
        or any(group.get("missions") for group in parse_fissure_filter(" ".join(toks)).groups)
    )
    for tok in toks:
        if steel_filter and tok.casefold() == "steel":
            rest.append(tok)
            continue
        ev = normalize_event(tok) or (event_aliases or {}).get(tok.casefold())
        if ev and event_type is None:
            event_type = ev
            if alias_preset(tok):  # 钢铁裂隙 → 裂隙 + 筛选「钢铁」（别把档位吃掉）
                rest.append(alias_preset(tok))
        else:
            rest.append(tok)
    # ★ 2026-10-03（口径）：「T1–T6 / 古纪…全能」这类**档位词本身
    #   就含裂隙语义** —— 没写类型词时自动判定为裂隙（「蹲 钢铁t5歼灭」
    #   直接生效，不必再写「裂隙」）。⚠ 只认档位词：钢铁/虚空/地点词
    #   仍走「未识别」提示，不重蹈 2026-09-14 静默降级的覆辙。
    if event_type is None and (has_tier or steel_filter):
        event_type = "裂隙"
    return event_type, rest


def subscription_rule(event, words):
    return (" " if event == "裂隙" else ",").join(words)


def compatible_rule(event_id, spec, raw):
    """把同一已解析规则写成旧存档可读的筛选值。"""
    if not spec:
        return raw
    if re.search(r"[\u4e00-\u9fff]", raw) and not re.search(
        r"[A-Za-z]", re.sub(r"(?i)t[1-6](?!\d)", "", raw)
    ):
        return raw
    if event_id == "fissures":
        parts = []
        for branch in spec["branches"]:
            words = []
            if branch.get("hard") is True:
                words.append("钢铁")
            elif branch.get("hard") is False:
                words.append("普通")
            if branch.get("storm"):
                words.append("九重天")
            if branch.get("void"):
                words.append("虚空")
            words.extend(TIER_CN.get(tier, tier) for tier in branch.get("tiers", ()))
            words.extend(MISSION_CN.get(task, task) for task in branch.get("missions", ()))
            words.extend(filter(None, [branch.get("substr")]))
            parts.append(" ".join(words))
        return ",".join(parts)
    if event_id == "bounties":
        regions = {tag: word for word, tag, _ in reversed(_BOUNTY_REGION_WORDS)}
        tasks = {("Defense" if key == "Defend" else key): zh for key, zh in _BOUNTY_TYPE_HINTS}
        return ",".join(
            [
                *(regions.get(tag, tag) for tag in spec["tags"]),
                *(tasks.get(task, task) for task in spec["tasks"]),
                *spec["challenges"],
                *("高效" for qualifier in spec["qualifiers"] if qualifier == "efficient"),
                *spec["words"],
            ]
        )
    ratings = next(
        (label for label, values in arbi.RATING.items() if list(values) == spec["ratings"]), ""
    )
    return ",".join(filter(None, [ratings, *spec["tasks"], *spec["unknown"]]))


def build_cancel_selector(umo, heads, *, event_aliases=None, scopes=None):
    """同一规则解析分别提供精确匹配和部分匹配。"""
    event, words = subscription_event(heads, event_aliases=event_aliases)

    scopes = {umo} if scopes is None else scopes

    def in_scope(sub):
        return sub.scope in scopes and (not event or sub.event_id == event_code(event))

    def exact(sub):
        if not in_scope(sub):
            return False
        raw = subscription_rule(sub.event, words)
        request = canonical_rule(sub.event_id, raw)
        return not words or (request == decoded_rule(sub) if request else raw == sub.rule)

    def includes(conditions, target):
        if not conditions:
            return False
        for key, value in conditions.items():
            actual = target.get(key)
            if key in {"substr", "words", "unknown"}:
                wanted = value if isinstance(value, list) else [value]
                choices = actual if isinstance(actual, list) else [actual or ""]
                if not all(
                    any(word.casefold() in choice.casefold() for choice in choices)
                    for word in wanted
                ):
                    return False
            elif isinstance(value, list):
                if value and not set(value) <= set(actual or []):
                    return False
            elif value != actual:
                return False
        return True

    def fuzzy(sub):
        if not in_scope(sub) or not words:
            return False
        request = canonical_rule(sub.event_id, subscription_rule(sub.event, words))
        target = decoded_rule(sub)
        if not request:
            return any(word.casefold() in sub.rule.casefold() for word in words)
        if sub.event_id == "fissures":
            return any(
                includes({key: [entry] if isinstance(value, list) else entry}, b)
                for a in request["branches"]
                for b in target["branches"]
                for key, value in a.items()
                for entry in (value if isinstance(value, list) else [value])
            )
        conditions = {key: value for key, value in request.items() if key != "version" and value}
        return includes(conditions, target)

    return event, words, exact, fuzzy, " ".join(heads) or "全部"
