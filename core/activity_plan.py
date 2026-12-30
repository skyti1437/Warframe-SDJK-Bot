"""Bounded planning over a frozen, already-authorized set of Warframe activities."""

from __future__ import annotations

from dataclasses import dataclass
import re

MINUTES = (5, 180)
MAX_STEPS = 5
FOCUS = {
    "balanced": ("均衡", "Balanced", "均衡"),
    "daily": ("日常", "Daily", "日常"),
    "weekly": ("周常", "Weekly", "週常"),
    "gear": ("缺件", "Parts", "缺件"),
    "mastery": ("精通", "Mastery", "精通"),
    "relic": ("裂隙", "Fissures", "裂縫"),
}
ALIASES = {word.casefold(): k for k, choices in FOCUS.items() for word in (k, *choices)}
ALIASES.update(
    {
        "裂缝": "relic",
        "fissure": "relic",
        "遗物": "relic",
        "遺物": "relic",
        "追踪": "gear",
        "追蹤": "gear",
        "装备": "gear",
        "裝備": "gear",
    }
)
_PLAN_WORDS = {"计划", "計畫", "計劃", "规划", "規劃", "plan"}
_SPAN = re.compile(r"([0-9]{1,3})\s*(?:分钟|分鐘|分|min(?:ute)?s?|m)?", re.I)
_SENTENCE = re.compile(
    r"(?:我)?(?:今天|今日)(?:只有|只有大约|只有大約|有|只剩|剩下)\s*([0-9]{1,3})\s*(?:分钟|分鐘|分)[，,、\s]*(?:该|該|可以|能)?(?:刷|打|做)(?:什么|什麼|啥)[?？。!]?"
)


@dataclass(frozen=True, slots=True)
class Request:
    minutes: int
    focus: str = "balanced"
    personal: bool = False

    def __post_init__(self):
        if (
            type(self.minutes) is not int
            or not MINUTES[0] <= self.minutes <= MINUTES[1]
            or type(self.focus) is not str
            or self.focus not in FOCUS
            or type(self.personal) is not bool
        ):
            raise ValueError("Bad time budget or focus")


def natural(text: str) -> str:
    # Only a complete planning question counts. Do not seize ordinary chat containing a number.
    if len(text) <= 72 and (match := _SENTENCE.fullmatch(text)):
        return "今日 " + match[1] + "分钟"
    return text


def options(tokens, private):
    if not tokens or len(tokens) > 7:
        raise ValueError("Specify a budget")
    privacy = focus = None
    remaining = []
    for word in tokens:
        key = word.casefold()
        if key in {"我的", "mine", "公共", "public"}:
            if privacy is not None:
                raise ValueError("Ambiguous visibility")
            privacy = key in {"我的", "mine"}
        elif key in ALIASES:
            if focus is not None:
                raise ValueError("Ambiguous focus")
            focus = ALIASES[key]
        elif key not in _PLAN_WORDS:
            remaining.append(key)
    span = _SPAN.fullmatch(" ".join(remaining))
    if span is None:
        raise ValueError("Specify minutes")
    return Request(int(span[1]), focus or "balanced", private if privacy is None else privacy)


def english_args(tokens):
    # "today" on its own also occurs very often in English chat.
    if not tokens or not any(
        re.fullmatch(r"[0-9]{1,3}(?:m|min(?:ute)?s?)", word, re.I)
        or word.casefold() in {"plan", "min", "mins", "minutes", "minute"}
        for word in tokens
    ):
        return False
    try:
        options(tokens, False)
    except ValueError:
        return (
            tokens[0].casefold() == "plan"
            and len(tokens) < 6
            and all(
                w.casefold() in {"plan", "mine", "public", *ALIASES} or _SPAN.fullmatch(w)
                for w in tokens
            )
        )
    return True


@dataclass(frozen=True, slots=True)
class Activity:
    key: str
    group: str
    title: str
    minutes: int
    points: int
    reason: str
    command: str
    until: int = 0
    tags: tuple[str, ...] = ()
    also: tuple[str, ...] = ()


def schedule(request: Request, candidates: list[Activity], now: int):
    """Exact selection for these estimates, never a simulation of actual completion times.

    For a selected set with fixed costs, earliest deadline first is feasible whenever
    any order is feasible. State includes covered groups to exclude duplicate goals.
    """
    limit = request.minutes
    available = sorted(
        (x for x in candidates if 0 < x.minutes <= limit and (not x.until or x.until > now)),
        key=lambda x: (x.until or 2**45, -x.points, x.key),
    )
    labels = {
        k: 1 << i for i, k in enumerate(sorted({g for r in available for g in (r.group, *r.also)}))
    }
    choices = {(0, 0, 0): (0, ())}
    for row in available:
        mask = labels[row.group]
        for key in row.also:
            mask |= labels[key]
        boost = 120 if request.focus != "balanced" and request.focus in row.tags else 0
        rush = (
            0
            if not row.until
            else 18
            if row.until - now <= 3600
            else 10
            if row.until - now <= 21600
            else 0
        )
        for (minutes, seen, count), (quality, used) in tuple(choices.items()):
            elapsed = minutes + row.minutes
            if seen & mask or len(used) >= MAX_STEPS or elapsed > limit:
                continue
            # Leave one minute for clock skew and transitions before a server boundary.
            if row.until and now + elapsed * 60 + 60 >= row.until:
                continue
            cost = elapsed, seen | mask, count + 1
            score = quality + row.points + boost + rush
            if cost not in choices or score > choices[cost][0]:
                choices[cost] = (score, used + (row,))
    return max(choices.items(), key=lambda kv: (kv[1][0], -kv[0][0]))[1][1]
