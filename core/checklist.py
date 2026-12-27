"""Per-player manual tasks. Use server cycle boundaries, never the client's clock."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .player_storage import player_transaction
from .store import finish_write


@dataclass(frozen=True, slots=True)
class Task:
    key: str
    period: str
    zh: str
    en: str
    tc: str
    command: str = ""
    aliases: tuple[str, ...] = ()

    def name(self, lang):
        return {"zh": self.zh, "en": self.en, "tc": self.tc}[lang]


# Numbers in chat are stable across the three languages and the daily/weekly filters.
# Keep them append-only. Checkmarks capture a player's intent, never resource counts.
TASKS = (
    Task(
        "login",
        "daily",
        "登录奖励",
        "Daily Tribute",
        "登入獎勵",
        aliases=("登录", "登入", "签到", "簽到"),
    ),
    Task("standing", "daily", "每日声望", "Daily Standing", "每日聲望", "bounty", ("声望", "聲望")),
    Task("focus", "daily", "每日专精", "Daily Focus", "每日專精", aliases=("专精", "專精")),
    Task(
        "incursions",
        "daily",
        "钢铁之路侵袭",
        "Steel Path Incursions",
        "鋼韌之道侵襲",
        "incursions",
        ("侵袭", "侵襲", "钢路侵袭", "钢铁侵袭", "鋼韌侵襲"),
    ),
    Task("sortie", "daily", "每日突击", "Sortie", "每日突擊", "sortie", ("突击", "突擊")),
    Task(
        "archon",
        "weekly",
        "执刑官猎杀",
        "Archon Hunt",
        "執政官狩獵",
        "archon",
        ("执刑官", "執刑官", "大猎杀", "執政官", "執刑官獵殺"),
    ),
    Task(
        "netracells",
        "weekly",
        "衰退室",
        "Netracells",
        "衰變庫",
        aliases=("netracell", "净化室", "淨化室"),
    ),
    Task(
        "deep",
        "weekly",
        "深层科研",
        "Deep Archimedea",
        "深度探研",
        "deeparchimedea",
        ("深层", "深層科研", "eda"),
    ),
    Task(
        "temporal",
        "weekly",
        "时光科研",
        "Temporal Archimedea",
        "時空探研",
        "temporalarchimedea",
        ("时光", "時光科研", "eta"),
    ),
    Task(
        "calendar",
        "weekly",
        "1999 日历",
        "1999 Calendar",
        "1999 日曆",
        "calendar",
        ("日历", "日曆", "1999"),
    ),
    Task(
        "circuit",
        "weekly",
        "无尽回廊（普通）",
        "The Circuit",
        "無盡巡迴（普通）",
        aliases=("普通回廊", "回廊", "迴路", "无尽回廊", "無盡巡迴", "普通迴路", "巡迴"),
    ),
    Task(
        "steel_circuit",
        "weekly",
        "无尽回廊（钢铁之路）",
        "Steel Path Circuit",
        "無盡巡迴（鋼韌之道）",
        "incarnon",
        ("钢路回廊", "钢铁回廊灵化", "灵化", "鋼鐵回廊", "钢铁回廊", "鋼韌迴路", "鋼韌巡迴"),
    ),
    Task(
        "nightwave",
        "weekly",
        "午夜电波周常",
        "Nightwave Weeklies",
        "午夜電波週常",
        "nightwave",
        ("电波", "夜波", "午夜电波", "電波"),
    ),
    Task(
        "teshin",
        "weekly",
        "钢铁之路商店",
        "Teshin’s Steel Path Shop",
        "鋼韌之道商店",
        "steelpath",
        ("钢精", "钢精商店", "钢铁之路", "钢铁商店"),
    ),
    Task(
        "descendia",
        "weekly",
        "沉沦之地",
        "The Descendia",
        "墮落淵獄",
        "descendia",
        ("沉沦", "沉淪之地"),
    ),
    Task(
        "natahgasa",
        "weekly",
        "娜塔喀萨周商店",
        "Natahgasa’s Weekly Wares",
        "娜塔咖薩週商店",
        "natahgasa",
        ("娜塔喀萨", "娜塔喀薩", "娜塔咖薩", "natahgasa"),
    ),
)
BY_KEY = {t.key: t for t in TASKS}
_PERIODS = {
    "daily": ("日常", "每日", "今日", "今天", "daily", "today"),
    "weekly": ("周常", "週常", "本周", "本週", "每周", "每週", "weekly", "week"),
}
_VERBS = {
    True: ("完成", "勾选", "勾選", "打勾", "done", "check"),
    False: ("撤销", "撤銷", "取消", "撤回", "undo", "uncheck"),
}


@dataclass(frozen=True, slots=True)
class Visibility:
    task: str
    hidden: bool


_VISIBILITY = {
    True: ("隐藏", "隱藏", "hide"),
    False: ("显示", "顯示", "恢复", "恢復", "show"),
}


def _norm(text):
    return "".join(text.split()).casefold()


def parse_request(words):
    """Only exact, unambiguous names after a verb may change progress."""
    if not words or len(words) == 1 and words[0].casefold() in ("总览", "總覽", "全部", "all"):
        return "all", None
    head = words[0].casefold()
    if len(words) == 1:
        if head in ("管理", "自定义", "自訂", "manage", "customize"):
            return "manage", None
        for period, names in _PERIODS.items():
            if head in names:
                return period, None
    for done, verbs in (*_VERBS.items(), *_VISIBILITY.items()):
        if head in verbs:
            value = _norm(" ".join(words[1:]))
            matches = [
                t.key
                for n, t in enumerate(TASKS, 1)
                if value
                and value in {_norm(s) for s in (str(n), t.key, t.zh, t.tc, t.en, *t.aliases)}
            ]
            if len(matches) == 1:
                if head in _VISIBILITY[done]:
                    return "manage", Visibility(matches[0], done)
                return "all", (matches[0], done)
    raise ValueError("Unknown task or action")


def _next_sortie(utc):
    """Noon Eastern, including the short March and long November local days."""
    try:
        zone = ZoneInfo("America/Toronto")
    except ZoneInfoNotFoundError:
        # Some hosts lack system tzdata. Noon is already on the new offset on both
        # transition Sundays under the current Canadian DST rule.
        def sunday(year, month):
            first = datetime(year, month, 1, tzinfo=timezone.utc)
            return first + timedelta(days=(6 - first.weekday()) % 7)

        for day in (utc, utc + timedelta(days=1)):
            dst = sunday(day.year, 3) + timedelta(days=7) <= day < sunday(day.year, 11)
            noon = day.replace(hour=16 if dst else 17, minute=0, second=0, microsecond=0)
            if noon > utc:
                return noon
        raise ValueError("No future reset") from None
    local = utc.astimezone(zone)
    noon = local.replace(hour=12, minute=0, second=0, microsecond=0)
    return noon if noon > local else noon + timedelta(days=1)


def deadlines(now):
    utc = datetime.fromtimestamp(now, timezone.utc)
    midnight = utc.replace(hour=0, minute=0, second=0, microsecond=0)
    return {
        "daily": int((midnight + timedelta(days=1)).timestamp()),
        "weekly": int((midnight + timedelta(days=7 - utc.weekday())).timestamp()),
        "sortie": int(_next_sortie(utc).timestamp()),
    }


def identity(event):
    """A stable player per adapter and group. No display-name or shared guest fallback."""
    sender = getattr(event, "get_sender_id", lambda: None)()
    instance = getattr(event, "get_platform_id", lambda: None)()
    group = getattr(event, "get_group_id", lambda: None)() or ""
    if not all(
        isinstance(v, (str, int))
        and not isinstance(v, bool)
        and str(v).strip().casefold() not in {"", "0", "none", "unknown", "anonymous"}
        for v in (sender, instance)
    ):
        raise ValueError("Missing player")
    if not group and ":GroupMessage:" in getattr(event, "unified_msg_origin", ""):
        raise ValueError("Missing group")
    return json.dumps([str(instance), str(group), str(sender)], ensure_ascii=False).encode()


@dataclass(frozen=True, slots=True)
class Progress:
    now: int
    resets: dict[str, int]
    done: frozenset[str]
    expired: bool
    hidden: frozenset[str] = frozenset()
    suppressed: bool = False


class Checklist:
    def __init__(self, path: Path):
        self.path = path

    async def access(self, owner, change=None, *, expected_until=None):
        if isinstance(change, Visibility):
            if change.task not in BY_KEY or type(change.hidden) is not bool:
                raise ValueError("Invalid preference")
        elif change is not None and (change[0] not in BY_KEY or type(change[1]) is not bool):
            raise ValueError("Invalid change")
        return await finish_write(asyncio.to_thread(self._access, owner, change, expected_until))

    def _access(self, owner, change, expected_until):
        # Start by taking the write lock, so concurrent cards cannot overwrite an
        # unrelated checkmark or carry one across the boundary while waiting.
        with player_transaction(self.path, owner) as (db, token):
            db.execute(
                "CREATE TABLE IF NOT EXISTS hidden(owner BLOB NOT NULL, task TEXT NOT NULL, PRIMARY KEY(owner,task)) WITHOUT ROWID"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS marks(owner BLOB NOT NULL, task TEXT NOT NULL, until INTEGER NOT NULL, PRIMARY KEY(owner,task)) WITHOUT ROWID"
            )
            db.execute("CREATE INDEX IF NOT EXISTS mark_expiry ON marks(until)")
            if isinstance(change, Visibility):
                if change.hidden:
                    db.execute("INSERT OR IGNORE INTO hidden VALUES(?,?)", (token, change.task))
                else:
                    db.execute("DELETE FROM hidden WHERE owner=? AND task=?", (token, change.task))
                change = None
            hidden = frozenset(
                key
                for (key,) in db.execute("SELECT task FROM hidden WHERE owner=?", (token,))
                if key in BY_KEY
            )
            now = int(time.time())
            bounds = deadlines(now)
            resets = {t.key: bounds.get(t.key, bounds[t.period]) for t in TASKS}
            db.execute("DELETE FROM marks WHERE until<=?", (now,))
            expired = False
            suppressed = False
            if change:
                key, done = change
                expired = expected_until is not None and resets[key] != expected_until
                suppressed = key in hidden
                if not (expired or suppressed):
                    if done:
                        db.execute(
                            "INSERT OR REPLACE INTO marks VALUES(?,?,?)", (token, key, resets[key])
                        )
                    else:
                        db.execute("DELETE FROM marks WHERE owner=? AND task=?", (token, key))
            active = db.execute("SELECT task,until FROM marks WHERE owner=?", (token,))
            return Progress(
                now,
                resets,
                frozenset(k for k, until in active if resets.get(k) == until),
                expired,
                hidden,
                suppressed,
            )
