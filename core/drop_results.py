"""Project only public, canonical drop-table labels into text and WebChat snapshots."""

from __future__ import annotations

import re

from . import mod_search
from .drop_index import catalog, relic_title, split_query
from .drop_rates import POOL_GROUPS
from .drop_terms import BY_NAME, fold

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


def drop_snapshot_date(value: str) -> str:
    from datetime import date

    if not isinstance(value, str):
        return ""
    if match := re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+),\s*(\d{4})", value.strip()):
        try:
            month = _ENGLISH_MONTHS.index(match[2].title()) + 1
            return date(int(match[3]), month, int(match[1])).isoformat()
        except ValueError:
            pass
    return value


MAX_QUERY = 128
MAX_CHOICES = 64

_TAU_RATE_NOTES = {
    "caustic": {
        "zh": "污沼派精英掉落任意一张腐蚀系列 MOD 的总概率从 3% 提高到 6%。单卡概率待核实。",
        "tc": "合污流精英掉落任一張腐蝕系列 MOD 的總機率從 3% 提高到 6%。單卡機率待確認。",
        "en": "The combined drop chance for all Caustic Mods on Sump Elites rose from 3% to 6%. Individual rates are unconfirmed.",
    },
    "fornax": {
        "zh": "Fornax 据点敌人掉落感知系列和弱点 MOD 的概率已提高。单卡概率待核实。",
        "tc": "Fornax 據點敵人掉落感智系列和弱點 MOD 的機率已提高。單卡機率待確認。",
        "en": "Fornax hub enemies drop Sensate and Weak Point Mods more often. Individual rates are unconfirmed.",
    },
    "unconfirmed": {
        "zh": "旧表还列有联盟线轴使。45.0.4 公告的掉落清单未列该敌人，来源待核实。",
        "tc": "舊表另列 Alliance Clotholyst。45.0.4 公告的掉落清單未列該敵人，來源待確認。",
        "en": "Alliance Clotholyst appears in the old table only. This source is absent from the 45.0.4 enemy list and remains unconfirmed.",
    },
}

_TAU_GROUPS = {
    fold(alias): (scope, keys, pool)
    for scope, keys, pool, aliases in POOL_GROUPS
    for alias in aliases
}


def _entry(e, lang):
    return {"name": e.display(lang), "kind": e.kind, "key": e.follow_key(lang)}


def _choices(index, entries, lang):
    for entry in entries[:MAX_CHOICES]:
        row = _entry(entry, lang)
        # Different items can have the same translated name. A text-only client
        # needs a way to select one of them without getting the same menu again.
        if entry.kind == "item" and index.find(row["name"], "item")[0] == "suggest":
            row["disambiguate"] = True
        yield row


def _related(index, e, lang):
    if region := index.region_of(e):
        if e.kind == "region":
            if fold(region.nodes("en")) in index.region_nodes:
                return [{"name": region.nodes(lang), "kind": "nodes", "key": region.nodes("en")}]
        else:
            return [_entry(index.regions[region], lang)]
    if e.kind == "item":
        result = [_entry(other, lang) for other in index.related(e)]
        key = index.relic_key(e)
        if (label := relic_title(key, "en")) and index.find(label, "source")[0] == "source":
            result.append({"name": relic_title(key, lang), "kind": "relic", "key": label})
        return result
    if e.kind == "relic":
        key = index.relic_key(e)
        if item := index.entries.get(("item", key)):
            return [_entry(item, lang)]
    return []


def _relic_notice(index, entry, lang):
    key = index.relic_key(entry)
    if not key.endswith(" relic") or index.listed(entry):
        return ""
    column = {"en": 1, "tc": 2}.get(lang, 0)
    if key in index.trader_relics:
        return (
            "这枚遗物有虚空商人轮换记录，请核对当期货单。",
            "This relic has appeared in Baro’s rotation. Check his current stock.",
            "這枚遺物有虛空商人輪換紀錄，請確認當期商品。",
        )[column]
    return (
        "本表未列这枚遗物的常规来源。可以用已有库存开启，或核对阿耶兑换与活动。",
        "No regular source listed. Check your inventory, Aya offerings or events.",
        "本表未列這枚遺物的常規來源。可使用庫存開啟，或查看阿耶兌換與活動。",
    )[column]


def _focus(entries, lang):
    first = entries[0].display(lang)
    if len(entries) == 1:
        return first
    common = re.split(r" · [ABC][轮輪]$| \(Rotation [ABC]\)$| · 完整$| Relic$", first)[0]
    if all(e.display(lang).startswith(common) for e in entries):
        return common
    return ""


# Rotation rules adapted from https://wiki.warframe.com/w/Nightmare_Mode
# Count only draws that actually reward a mod. Replaying the same node does not.
def _nightmare(entries, rows, lang):
    label = "Nightmare Mode Rewards · "
    stages = {
        v[-2]
        for v in [*(e.key for e in entries), *(r["key"] for r in rows)]
        if v.startswith(label) and v.endswith(("A轮", "B轮", "C轮"))
    }
    if not stages:
        return []
    col = {"zh": 0, "en": 1, "tc": 2}.get(lang, 0)
    # 轮换只保存区域键，所有语言共用掉落索引里的星图名称。
    regions = {
        "A": ("Mercury", "Venus", "Earth", "Mars"),
        "B": (
            "Phobos",
            "Ceres",
            "Jupiter",
            "Europa",
            "Void",
            "Lua",
            "Kuva Fortress",
            "Deimos",
            "Saturn",
        ),
        "C": ("Uranus", "Neptune", "Pluto", "Eris", "Sedna"),
    }
    sep = ", " if lang == "en" else "、"
    hints = [
        (
            "非救援噩梦任务按星球分档",
            "Non-Rescue Nightmare missions by planet",
            "非救援噩夢任務依星球分組",
        )[col]
    ]
    for stage in sorted(stages):
        names = sep.join(BY_NAME[fold(key)].name(lang) for key in regions[stage])
        hints.append(f"{stage} · {names}")
    hints.append(
        (
            "救援按达成 1 / 2 / 3 项目标分别给 A / B / C 档。同一轮换的同一节点只计首次获奖。",
            "Rescue uses 1 / 2 / 3 objectives for A / B / C. Count only the first reward per node per cycle.",
            "救援依達成 1 / 2 / 3 項目標分別給 A / B / C 組。同一輪換的同一節點只計首次獲獎。",
        )[col]
    )
    return hints


def project(query, mode, lang):
    """One local search in either direction. The raw input is never echoed or saved."""
    idx = catalog()
    if mode == "auto":
        head = query.strip().split(maxsplit=1)
        if head and head[0].casefold() in mod_search.COMMANDS:
            mode, query = "mod", head[1] if len(head) > 1 else ""
        else:
            mode, query = split_query(query)
    doc = {
        "kind": "drops",
        "lang": lang,
        "updated": drop_snapshot_date(idx.updated or ""),
        "direction": mode,
        "outcome": "empty",
        "focus": "",
        "count": 0,
        "rows": [],
        "related": [],
    }
    scope = ""
    too_long = len(query) > MAX_QUERY
    if mode in mod_search.MODES:
        scope, query = mod_search.split_field(query, mode)
        mode = "mod"
        doc.update(direction=mode, modVersion=mod_search.version())
        if scope:
            doc["modField"] = scope
    if too_long:
        return dict(doc, outcome="long")
    if not query.strip():
        return doc
    group = _TAU_GROUPS.get(fold(query))
    if group and mode in ("auto", group[0]):
        scope, keys, pool = group
        entries = [
            row
            for name in sorted(keys)
            if (row := idx.entries.get((scope, name)))
            and any(link.pending == pool for link in idx.links.get(row, ()))
        ]
        if entries:
            return dict(
                doc,
                outcome="choices",
                count=len(entries),
                rows=list(_choices(idx, entries, lang)),
                hints=["Tau 45.0.4", _TAU_RATE_NOTES[pool][lang]],
            )
    direction, entries = ("suggest", []) if mode == "mod" else idx.find(query.strip(), mode, lang)
    if mode == "mod" or (mode == "auto" and not entries):
        rows, count = mod_search.search(
            idx, query, lang, MAX_CHOICES, fallback=mode != "mod", scope=scope
        )
        if rows:
            return dict(
                doc,
                outcome="choices",
                direction="mod",
                modVersion=mod_search.version(),
                rows=rows,
                count=count,
            )
    if not entries:
        return dict(doc, outcome="missing")
    if direction == "unlisted":
        key = idx.relic_key(entries[0])
        return dict(
            doc,
            outcome="unlisted",
            direction="item",
            focus=_focus(entries, lang),
            relic_notice=_relic_notice(idx, entries[0], lang),
            related=[
                {"kind": "relic", "key": relic_title(key, "en"), "name": relic_title(key, lang)}
            ],
        )
    if direction == "suggest":
        return dict(
            doc,
            outcome="choices",
            count=len(entries),
            rows=list(_choices(idx, entries, lang)),
        )
    focus = _focus(entries, lang)
    rows = []
    for e in entries:
        group = e.display(lang) if len(entries) > 1 else ""
        for link in idx.links.get(e, ()):
            row = _entry(link.target, lang)
            if group:
                row["group"] = group
            row["p"] = link.percent
            if link.pending:
                row["pending"] = link.pending
            if e.kind == "shop" or link.target.kind == "shop":
                row["shop"] = True
            if e.kind == "region" or link.target.kind == "region":
                row["regional"] = True
            if link.target.kind == "relic":
                row["listed"] = idx.listed(link.target)
            if link.roll:
                row["roll"] = True
            if link.slots:
                row["slots"] = list(link.slots)
            rows.append(row)
    if not rows and entries and all(e.kind == "shop" for e in entries):
        doc["notice"] = {
            "zh": "本表暂无该商人在此等级可确认的兑换物品。",
            "tc": "本表暫無該商人在此階級可確認的兌換物品。",
            "en": "No confirmed offers for this vendor at this rank in the current table.",
        }.get(lang, "No confirmed offers in the current table.")
    hints = _nightmare(entries, rows, lang)
    pending = {r.get("pending") for r in rows}
    for name, localized in _TAU_RATE_NOTES.items():
        if name in pending:
            if not hints:
                hints = ["Tau 45.0.4"]
            hints.append(localized[lang])
    return dict(
        doc,
        outcome="matches" if rows else "unlisted",
        direction=direction,
        focus=focus,
        count=len(rows),
        rows=rows,
        related=_related(idx, entries[0], lang),
        regional=any(r.get("regional") for r in rows),
        relic_notice=_relic_notice(idx, entries[0], lang),
        hints=hints,
        event=any(e.kind == "event" for e in entries),
        shared=any(e.key in idx.shared_names for e in entries)
        or any(r["key"] in idx.shared_names for r in rows),
    )
