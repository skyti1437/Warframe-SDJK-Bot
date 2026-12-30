"""Typed, copyable results for the same collection on WebChat, images and text."""

from __future__ import annotations

import base64
import json
import math
import zlib
from functools import lru_cache

from .collection_catalog import STATES
from .collection_store import Inventory
from .player_cards import ToolReply, localized
from .card_document import CardPage, CardSemantics, DisplayRows

PAGE = 9


def _entry(gear, saves, foundry, mastery):
    row = {
        "id": gear.key,
        "name": gear.name,
        "en": gear.en,
        "group": gear.group,
        "terms": gear.aliases,
    }
    if mastery and gear.masterable:
        row["level"] = saves.stage.get(gear.key, 0)
    if foundry and gear.parts:
        row["pin"] = bool(saves.track.get(gear.key))
        row["parts"] = [
            {
                "id": p.key,
                "name": p.name,
                "need": p.need,
                "have": saves.stock.get(p.key, 0),
                **({"built": p.built} if p.built else {"en": p.english}),
            }
            for p in gear.parts
        ]
        row["need"] = sum(p.need for p in gear.parts)
        row["have"] = sum(min(p.need, saves.stock.get(p.key, 0)) for p in gear.parts)
    return row


def _header(index, request, blocked, platform):
    foundry = "foundry" not in blocked
    mastery = "mastery" not in blocked
    return {
        "kind": request.mode,
        "lang": index.lang,
        "focus": request.focus,
        "status": request.status,
        "choices": request.choices,
        "group": request.group,
        "groups": index.groups,
        "foundry": foundry,
        "mastery": mastery,
        "platform": platform,
        "links": [k for k in ("drops", "wfplan", "wm") if foundry and k not in blocked],
    }


def collection_doc(index, saves, request, blocked, platform="pc"):
    doc = _header(index, request, blocked, platform)
    foundry, mastery = doc["foundry"], doc["mastery"]
    candidates = (index.gear[request.focus],) if request.focus else index.gear.values()
    doc["rows"] = [
        _entry(g, saves, foundry, mastery)
        for g in candidates
        if (mastery and g.masterable) or (foundry and g.parts)
    ]
    return doc


@lru_cache(maxsize=6)
def _public_catalog(index, foundry, mastery):
    """Only cache public names, roles and quantities. Never include player state."""
    blank = Inventory()
    rows = [
        _entry(g, blank, foundry, mastery)
        for g in index.gear.values()
        if (mastery and g.masterable) or (foundry and g.parts)
    ]
    raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    return base64.b64encode(zlib.compress(raw)).decode("ascii")


def view_doc(index, saves, request, blocked, platform):
    # AstrBot persists the entire view after each edit. Keep immutable data
    # compact and separate from the owner's sparse, whitelisted manual changes.
    doc = _header(index, request, blocked, platform)
    doc["catalog"] = _public_catalog(index, doc["foundry"], doc["mastery"])
    doc["conflict"] = saves.conflict
    if doc["foundry"]:
        doc["stock"] = {k: n for k, n in saves.stock.items() if k in index.by_part}
        doc["track"] = [k for k in saves.track if k in index.gear and index.gear[k].parts]
    if doc["mastery"]:
        doc["stage"] = {
            k: n for k, n in saves.stage.items() if k in index.gear and index.gear[k].masterable
        }
    return doc


def _select(doc):
    status = doc["status"]
    choices = set(doc["choices"]) if doc["choices"] is not None else None
    foundry = doc["kind"] == "foundry"
    for r in doc["rows"]:
        if (foundry and not r.get("parts")) or (not foundry and "level" not in r):
            continue
        if choices is not None and r["id"] not in choices:
            continue
        if doc["group"] and doc["group"] != r["group"]:
            continue
        if foundry:
            if status == "tracked" and not r["pin"]:
                continue
            if status == "ready" and r["have"] != r["need"]:
                continue
            if status == "missing" and r["have"] == r["need"]:
                continue
        elif (status == "unfinished" and r["level"] == 2) or (
            status in STATES and STATES[r["level"]] != status
        ):
            continue
        yield r


def _stage(t, level):
    return (
        t("未登记", "Unmarked", "未登記"),
        t("练级中", "Leveling", "練級中"),
        t("已练满", "Mastered", "已練滿"),
    )[level]


def _total(row):
    return f"{row['have']}/{row['need']}"


def _parts(doc, card, lines, r, t):
    pin = t("已关注", "Tracked", "已關注") if r["pin"] else t("未关注", "Not tracked", "未關注")
    card.summary(lines, f"{r['name']}   {_total(r)} · {pin}")
    table = card.table(
        lines,
        ("name", "value"),
        (t("部件", "Parts", "部件"), t("已有 / 需要", "Have / Need", "已有 / 需要")),
    )
    first = None
    for n, p in enumerate(r["parts"], 1):
        if first is None and p["have"] < p["need"]:
            first = n
        finished = t(" · 成品", " · Built", " · 成品") if p.get("built") else ""
        count = f"{p['have']} / {p['need']}"
        if p["have"] >= p["need"]:
            count = f"⟦q⟧{count}⟦/q⟧"
        table.append(lines, (f"{n:02}   {p['name']}{finished}", count))
    if first:
        p = r["parts"][first - 1]
        card.section(lines, t("下一件", "Next part", "下一件"))
        if p.get("built"):
            lines.append("· " + t("缺件 ", "foundry ", "缺件 ") + p["name"])
        else:
            full = p["en"]
            if "drops" in doc["links"]:
                lines.append("· " + t("掉落 物品 ", "drops item ", "掉落 物品 ") + full)
            if "wfplan" in doc["links"]:
                lines.append(
                    "· "
                    + t("远征 ", "wfplan ", "遠征 ")
                    + r["en"]
                    + t(" 只看=", " focus=", " 只看=")
                    + str(first)
                )
            if "wm" in doc["links"]:
                lines.append("· " + t("wm ", "wm ", "wm ") + full)
    else:
        card.section(lines, t("部件已齐", "Parts collected", "部件已齊"))
    number = first or 1
    count = r["parts"][number - 1]["need"]
    lines.append(
        "※ "
        + t("设定数量示例", "Set quantity", "設定數量範例")
        + " · "
        + t("缺件 ", "foundry ", "缺件 ")
        + r["name"]
        + t(" 设置 ", " set ", " 設定 ")
        + f"{number} {count}"
    )
    lines.append(
        "※ "
        + t(
            "只记部件和成品，通用材料与现金另计。",
            "Parts and finished items only. Check resources and credits separately.",
            "只記部件和成品，通用材料與現金另計。",
        )
    )


def collection_reply(doc, page):
    t = localized(doc["lang"])
    foundry = doc["kind"] == "foundry"
    title = (
        t("Prime 缺件", "Prime collection", "Prime 缺件")
        if foundry
        else t("精通进度", "Mastery log", "精通進度")
    )
    card = CardPage(doc["kind"], doc["kind"], "PRIME PARTS" if foundry else "MASTERY")
    lines = []
    pos = total = 1
    display = DisplayRows("mastery")
    if focus := doc["focus"]:
        r = next(row for row in doc["rows"] if row["id"] == focus)
        if foundry:
            _parts(doc, card, lines, r, t)
        else:
            card.summary(lines, r["name"] + " · " + _stage(t, r["level"]))
            card.section(lines, doc["groups"][r["group"]])
            display.items.append(
                dict(
                    name=r["name"],
                    section=doc["groups"][r["group"]],
                    progress=_stage(t, r["level"]),
                )
            )
            end = len(lines)
            if r.get("parts"):
                lines.append("· " + t("缺件 ", "foundry ", "缺件 ") + r["en"] + "   " + _total(r))
            for action in (
                t("练级中", "leveling", "練級中"),
                t("练满", "mastered", "練滿"),
                t("撤销", "reset", "撤銷"),
            ):
                lines.append("· " + t("精通 ", "mastery ", "精通 ") + action + " " + r["en"])
            lines.append(
                "※ "
                + t(
                    "手动记录，普通和 Prime 分开计算。",
                    "Manual log. Regular and Prime are separate.",
                    "手動記錄，普通和 Prime 分開計算。",
                )
            )
    else:
        rows = list(_select(doc))
        if foundry:
            rows.sort(
                key=lambda r: (
                    not r["pin"],
                    r["have"] == r["need"],
                    -r["have"] / r["need"],
                    r["en"],
                )
            )
        total = max(1, math.ceil(len(rows) / PAGE))
        pos = max(1, min(total, page or 1))
        start = (pos - 1) * PAGE
        if foundry:
            count = sum(1 for r in rows if r["have"] == r["need"])
            summary = t("部件齐全", "Parts collected", "部件齊全")
        else:
            count = sum(1 for r in rows if r["level"] == 2)
            summary = t("已练满", "Mastered", "已練滿")
        if rows:
            status = doc["status"]
            if status in STATES:
                summary = _stage(t, STATES.index(status))
            elif status == "unfinished":
                summary = t("未练满", "Unfinished", "未練滿")
            elif status == "tracked":
                summary = t("已关注", "Tracked", "已關注")
            elif status == "missing":
                summary = t("有缺件", "Missing parts", "有缺件")
            amount = str(len(rows)) if status != "all" else f"{count}/{len(rows)}"
            card.summary(lines, f"{summary}   {amount}")
            table = card.table(
                lines,
                ("name", "value"),
                (
                    doc["groups"].get(doc["group"], t("装备", "Equipment", "裝備")),
                    t("进度", "Progress", "進度"),
                ),
            )
            display.intro = lines[:1]
            for r in rows[start : start + PAGE]:
                if not foundry:
                    display.items.append(
                        dict(
                            name=r["name"],
                            section=doc["groups"].get(r["group"], "—"),
                            progress=_stage(t, r["level"]),
                        )
                    )
                table.append(
                    lines,
                    (
                        ("★ " if foundry and r["pin"] else "") + r["name"],
                        _total(r) if foundry else _stage(t, r["level"]),
                    ),
                )
        else:
            card.summary(lines, t("没有匹配项", "No matches", "沒有相符項目"))
        end = len(lines)
        if pos < total:
            lines.append("※ " + t("原指令末尾加 ", "Append ", "原指令末尾加 ") + f"-{pos + 1}")
        if foundry:
            lines.extend(
                [
                    "· " + t("缺件 电男P", "foundry Volt Prime", "缺件 Volt Prime"),
                    "· "
                    + t(
                        "缺件 关注 电男P",
                        "foundry track Volt Prime",
                        "缺件 關注 Volt Prime",
                    ),
                ]
            )
        else:
            lines.extend(
                [
                    "· " + t("精通 未练满", "mastery unfinished", "精通 未練滿"),
                    "· "
                    + t(
                        "精通 练满 伏特P",
                        "mastery mastered Volt Prime",
                        "精通 練滿 Volt Prime",
                    ),
                ]
            )
    if display.items:
        display.notes = lines[end:]
    return ToolReply(
        title,
        lines,
        display_rows=display if display.items else None,
        footer=t("个人记录 · 按群分开", "Manual · Per chat group", "個人紀錄 · 依群組分開"),
        semantic=CardSemantics((card,)),
        page_position=(pos, total) if total > 1 else None,
    )
