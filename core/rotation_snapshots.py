"""Rotation input validation. Pure functions, independent of transports and the host."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
import re

ELEMENTS = frozenset({"Heat", "Cold", "Electricity", "Toxin", "Impact", "Magnetic", "Radiation"})


def valid_stat(element, bonus):
    # A bounded comparison also rejects non-finite values without coercing enormous integers.
    return (
        isinstance(element, str)
        and element in ELEMENTS
        and type(bonus) in (int, float)
        and 25 <= bonus <= 60
    )


def weapon_valence(it: dict) -> tuple[str, float] | None:
    """兼容旧存档中的小写元素和字符串数值，发布源仍走严格校验。"""
    element = it.get("element")
    if not isinstance(element, str):
        return None
    try:
        num = float(it.get("bonus"))
    except (TypeError, ValueError, OverflowError):
        return None
    name = element.lower()
    return (name, num) if valid_stat(name.title(), num) else None


def valence_values_stale(data: dict, now: datetime) -> bool:
    """快照时刻在本轮，但**当前在售那组数值从上一轮起就没变过** ⇒ wiki 还没人更新。

    ★ 2026-10-18 实测：信条 00:00Z 换轮，00:17 的刷新从 wiki 抓到的仍是上一轮
    的 5 个值（wiki 是玩家人工上报，换轮后要等人改），却因快照时刻落在本轮窗口
    而被标成「本轮快照」，并且整轮不再重抓（10-02 换轮也出过同样的事）。
    信条与终幕的元素 / 加成每轮都会重新生成，所以「当前这组数值最早出现的时刻」
    早于本轮窗口起点 ⇒ 数值已存在超过一个周期 ⇒ 判为未更新。该时刻优先取 wiki
    源页的最近修订时间（数值真正发布的时间），查不到才退回快照时刻。

    - 信条：``valence_values_since``；
    - 终幕：``batch_values_since[当前批]``（每批各记各的，当前批按 epoch+anchor 计算）。
    没有记录时不判（旧数据无从比较）。
    """
    epoch = datetime.fromisoformat(data["epoch"])
    period = timedelta(hours=int(data.get("period_hours", 96)))
    passed = int((now - epoch) // period)
    win = epoch + period * passed
    batches = data.get("batches")
    if batches:
        sinces = data.get("batch_values_since") or []
        bi = (int(data.get("anchor_idx", 0)) + passed) % len(batches)
        since = sinces[bi] if bi < len(sinces) else None
    else:
        since = data.get("valence_values_since")
    if not since:
        return False
    try:
        return datetime.fromisoformat(since) < win
    except (TypeError, ValueError):
        return False


def _items(sect, tag, key):
    values = sect.get("items") if isinstance(sect, dict) else None
    if not isinstance(values, list) or not values:
        raise ValueError("Invalid vendor list")
    names = set()
    result = {}
    for item in values:
        if not isinstance(item, dict):
            raise ValueError("Invalid vendor item")
        name, elem, bonus = item.get(key), item.get("element"), item.get("bonus")
        if (
            not isinstance(name, str)
            or not name
            or name.strip() != name
            or len(name) > 128
            or name.casefold() in names
            or not valid_stat(elem, bonus)
        ):
            raise ValueError("Invalid or duplicate vendor data in " + tag)
        names.add(name.casefold())
        result[name] = (elem, float(bonus))
    return result


def timestamp(value):
    if not isinstance(value, str) or len(value) > 48:
        return None
    try:
        raw = value.strip()
        dt = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        pass
    return None


def parse_community_valence(payload: dict) -> dict:
    """把发布的 ``valence.json`` 变成与 ``parse_wiki_valence`` 同形的解析结果。

    返回 ``{"tenet": {en: (elem, bonus)}, "coda": {...}, "coda_batch": "B",
    "snapshot": <ISO>}``；任何缺失/畸形抛 ``ValueError``。
    """
    if not isinstance(payload, dict):
        raise ValueError("社区快照不是对象")
    out: dict[str, dict] = {}
    for tag in ("tenet", "coda"):
        out[tag] = _items(payload.get(tag), tag, "en")
    batch = payload.get("coda", {}).get("batch")
    if not isinstance(batch, str) or not batch:
        raise ValueError("社区快照缺 coda.batch")
    out["coda_batch"] = batch
    out["snapshot"] = str(payload.get("published_at") or "")
    # ★ 2026-10-19 分段时间戳：信条与终幕各自换轮（epoch 差一天），一个 published_at 表达不了两段。
    #   新发布器给每段写 `<段>.snapshot`（= 发布端运行期该段的 valence_snapshot）；旧快照没有 ⇒
    #   回退 published_at（兼容旧发布器）。published_at 本身保留（= 两段较晚者，供旧版插件用）。
    out["snapshots"] = {
        tag: str((payload.get(tag) or {}).get("snapshot") or out["snapshot"])
        for tag in ("tenet", "coda")
    }
    return out


def parse_wfhelper_valence(payload: dict) -> dict:
    """WFHelper ``adversary-vendors`` → ``{"tenet": {en: (elem, bonus)}, "coda": {批次标签: {...}}}``。

    ``coda`` / ``codaNext`` 两段各带 ``batch``（A/B），两批都收；任何缺失/畸形抛 ``ValueError``。
    """
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ValueError("WFHelper 返回不是 ok 对象")

    out = {"tenet": _items(payload.get("tenet"), "tenet", "name"), "coda": {}}
    for key in ("coda", "codaNext"):
        sect = payload.get(key)
        batch = sect.get("batch") if isinstance(sect, dict) else None
        if not isinstance(batch, str) or not batch or batch in out["coda"]:
            raise ValueError("Invalid or duplicate WFHelper batch")
        out["coda"][batch] = _items(sect, key, "name")
    return out


def verify_lineup(parsed, rotation, now, *, both=False):
    """Validate each mirror against the sold batch before a partial result can mask the next one."""
    tenet = rotation.get("tenet") or {}
    coda = rotation.get("coda") or {}
    if "items" in tenet and set(parsed["tenet"]) != {r["en"] for r in tenet["items"]}:
        raise ValueError("Incomplete Tenet list")
    if "batches" not in coda:
        return
    labels = coda.get("batch_label") or ["A", "B"]
    epoch = timestamp(coda.get("epoch"))
    hours = coda.get("period_hours", 96)
    if (
        not epoch
        or type(hours) is not int
        or hours <= 0
        or len(labels) != len(coda["batches"])
        or not labels
    ):
        raise ValueError("Invalid Coda period")
    batch = (int(coda.get("anchor_idx", 0)) + (now - epoch) // timedelta(hours=hours)) % len(labels)
    if not both and parsed["coda_batch"] != labels[batch]:
        raise ValueError("Wrong Coda batch")
    if both and set(parsed["coda"]) != set(labels):
        raise ValueError("Incomplete Coda coverage")
    for idx in range(len(labels)) if both else (batch,):
        actual = parsed["coda"][labels[idx]] if both else parsed["coda"]
        if set(actual) != {r["en"] for r in coda["batches"][idx]}:
            raise ValueError("Incomplete Coda list")


def community_valence_newer(snapshot: str, *locals_: str) -> bool:
    """发布的快照时间是否**严格新于**本地各段 —— 防「拿旧的覆盖新的」。

    远端必须有时区且能解析。本地没有有效快照时可用合法的新数据恢复。
    """
    pub = timestamp(snapshot)
    if pub is None:
        return False
    return all((loc := timestamp(raw)) is None or pub > loc for raw in locals_)


_ENGLISH_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _parse_acrithis_observed(value: str):
    """社区货单日期固定用英文月份或 ISO 日期，不受宿主 LC_TIME 影响。"""
    from datetime import datetime, timezone

    match = re.fullmatch(r"([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})", value.strip())
    try:
        if match:
            month = tuple(name.lower() for name in _ENGLISH_MONTHS).index(match[1].lower()) + 1
            return datetime(int(match[3]), month, int(match[2]), tzinfo=timezone.utc)
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


_ENGLISH_MONTH_LOOKUP = {
    **{name.lower(): idx for idx, name in enumerate(_ENGLISH_MONTHS, 1)},
    **{name[:3].lower(): idx for idx, name in enumerate(_ENGLISH_MONTHS, 1)},
    "sept": 9,
}


def _parse_natahgasa_updated(value: str, now=None):
    """解析娜塔喀萨货单更新日期（支持 ISO、带年英文日期与无年英文序数日期如 ``December, 21st``）。

    无年份时按 ``now``（UTC）所在年推算；若落在 ``now + 1 天`` 之后（例如元旦查去年 12 月下旬），
    回退到上一年。返回 UTC 零点 datetime；解析不了返回 None。
    """
    from datetime import datetime, timedelta, timezone

    text = str(value or "").strip()
    if not text:
        return None
    base = _parse_acrithis_observed(text)
    if base is not None:
        return base
    # 允许带可选年份与序数后缀：December, 21st / Dec 21st, 2026 / 21 December 2026
    m = re.fullmatch(
        r"([A-Za-z]+)\.?,?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?",
        text,
        flags=re.I,
    )
    if not m:
        m_rev = re.fullmatch(
            r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?(?:,?\s+(\d{4}))?",
            text,
            flags=re.I,
        )
        if not m_rev:
            return None
        day_s, mon_s, year_s = m_rev.group(1), m_rev.group(2), m_rev.group(3)
    else:
        mon_s, day_s, year_s = m.group(1), m.group(2), m.group(3)
    month = _ENGLISH_MONTH_LOOKUP.get(mon_s.lower())
    if not month:
        return None
    day = int(day_s)
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if year_s:
        try:
            return datetime(int(year_s), month, day, tzinfo=timezone.utc)
        except ValueError:
            return None
    # 无年份：先试参考年，落在未来超过 1 天则回退上一年（跨年周常）
    for yr in (ref.year, ref.year - 1):
        try:
            cand = datetime(yr, month, day, tzinfo=timezone.utc)
        except ValueError:
            continue
        if cand <= ref + timedelta(days=1):
            return cand
    return None


def _weekly_window_ok(
    payload: dict, now=None, *, require_observed: bool = False
) -> tuple[bool, str]:
    """校验周一 00:00 UTC 周常货单的时间窗（expiry > now 且已知 observed 在 [本周一, now]）。"""
    from datetime import datetime, timedelta, timezone

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)
    if not isinstance(payload, dict):
        return False, "不是对象"
    try:
        exp = datetime.fromisoformat(str(payload.get("expiry") or "").replace("Z", "+00:00"))
    except ValueError:
        return False, "expiry 缺失/畸形"
    if exp.tzinfo is None:
        return False, "expiry 缺时区"
    if exp <= now:
        return False, f"已过期（{payload.get('expiry')}）"
    monday = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    obs_raw = str(payload.get("observed") or "").strip()
    if len(obs_raw) > 96:
        return False, "更新日期过长"
    if exp > now + timedelta(days=7):
        return False, "过期时间跨越完整周常窗口"
    if require_observed and not obs_raw:
        return False, "缺少更新日期 observed"
    if obs_raw:
        obs = (
            _parse_natahgasa_updated(obs_raw, now=now)
            if require_observed
            else _parse_acrithis_observed(obs_raw)
        )
        if obs is None:
            if require_observed:
                return False, f"更新日期 observed 无法解析（{obs_raw}）"
        else:
            if obs < monday:
                return False, f"observed 早于本周一（{obs_raw}）"
            if obs > now:
                return False, f"observed 晚于当前日期（{obs_raw}）"
    return True, "ok"


def _label(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= 160
        and not re.search(r"[\x00-\x1f\x7f⟦⟧\u202a-\u202e\u2066-\u2069]", value)
    )


def _item_labels(item):
    return (
        isinstance(item, dict)
        and _label(item.get("name"))
        and (item.get("en") in (None, "") or _label(item.get("en")))
    )


def community_acrithis_ok(payload: dict, now=None) -> tuple[bool, str]:
    """发布的言录使货单是否可用：未过期、有物品、已知上报日期在本周内。"""
    ok, why = _weekly_window_ok(payload, now=now, require_observed=False)
    if not ok:
        return False, why
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        return False, "无物品"
    if any(not _item_labels(it) for it in items):
        return False, "有条目缺 name"
    for it in items:
        for field in ("price", "qty"):
            value = it.get(field)
            if field == "qty" and value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                return False, f"{field} 非法"
    return True, "ok"


def community_natahgasa_ok(payload: dict, now=None) -> tuple[bool, str]:
    """发布的娜塔喀萨周商店快照是否可用：沿用周一 00:00 UTC 划周，强制核对货单更新日期与全部材料消耗。"""
    ok, why = _weekly_window_ok(payload, now=now, require_observed=True)
    if not ok:
        return False, why
    return natahgasa_items_ok(payload.get("items"))


def natahgasa_items_ok(items) -> tuple[bool, str]:
    """货单的结构校验与周界分开，过期但完整的上期货单仍可用于比对。"""
    if not isinstance(items, list) or not items:
        return False, "无物品"
    for it in items:
        if not _item_labels(it):
            return False, "有条目缺 name"
        for field in ("pack_qty", "badge_count", "weekly_limit"):
            value = it.get(field)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                return False, f"{field} 非法"
        rem = it.get("personal_remaining")
        limit = it.get("weekly_limit")
        if rem is not None and (
            type(rem) is not int or rem < 0 or (limit is not None and rem > limit)
        ):
            return False, "personal_remaining 非法"
        costs = it.get("costs")
        if not isinstance(costs, list) or not costs:
            return False, f"{it['name']} 缺材料消耗"
        for cost in costs:
            if (
                not _item_labels(cost)
                or isinstance(cost.get("qty"), bool)
                or not isinstance(cost.get("qty"), int)
                or cost["qty"] <= 0
            ):
                return False, f"{it['name']} 材料消耗非法"
    return True, "ok"
