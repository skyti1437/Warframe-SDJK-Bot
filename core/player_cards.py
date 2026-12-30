"""A shared projection for the offline cards, accessible fallbacks and inline tools."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import groupby

from . import checklist, display_time
from .commands import directory
from .commands.base import Reply
from .card_document import CardPage, CardSemantics

PAGE_SIZE = 10


@dataclass
class ToolReply(Reply):
    payload: dict | None = field(default=None, repr=False)


def localized(lang):
    def pick(zh, en, tc):
        return tc if lang == "tc" else en if lang == "en" else zh

    return pick


def _acquisition(row, t):
    if row.get("pending") == "unconfirmed":
        return t("旧表来源", "Old table only", "舊表來源")
    if row.get("pending"):
        return t("待核实", "Pending", "待確認")
    if row.get("regional"):
        return t("区域资源", "Regional", "區域資源")
    if row.get("shop"):
        return t("兑换", "Trade", "兌換")
    return _chance(row)


def _chance(row):
    if row["p"] is None:
        return "—"
    return ("≈" if row.get("slots") else "") + f"{row['p']:g}%"


def drop_reply(doc, page):
    t = localized(doc["lang"])
    title = t("掉落查询", "Drop tables", "掉落查詢")
    mods = doc["direction"] == "mod"
    if mods:
        title = t("MOD 检索", "Mod search", "MOD 檢索")
    card = (
        CardPage("drops", "mod_search", "MOD SEARCH")
        if mods
        else CardPage("drops", "drops", "DROP TABLES")
    )
    lines = []
    result = doc["outcome"]
    items = doc["direction"] == "item"
    rows = doc["rows"]
    size = 6 if mods else PAGE_SIZE
    pages = max(1, math.ceil(len(rows) / size))
    pos = min(max(1, page or 1), pages)
    shown = rows[(pos - 1) * size : pos * size]
    if doc["focus"]:
        card.summary(lines, doc["focus"])
    if mods and result in ("choices", "empty", "missing"):
        if not shown:
            if result == "missing":
                card.section(lines, t("没有匹配的 MOD", "No matching mods", "沒有相符的 MOD"))
            lines.append(
                t(
                    "· MOD 效果 技能强度",
                    "· mod effect Ability Strength",
                    "· MOD 效果 技能強度",
                )
            )
            lines.append(t("· MOD 卡名 暴击", "· mod name Critical", "· MOD 卡名 暴擊"))
            lines.append(
                t(
                    "· MOD 战甲 聚精会神",
                    "· mod Warframe Intensify",
                    "· MOD 戰甲 聚精會神",
                )
            )
        else:
            heading = {
                "name": t("按卡名 · 满级效果", "By name · Max rank", "依卡名 · 滿級效果"),
                "effect": t("按效果 · 满级词条", "By effect · Max rank", "依效果 · 滿級詞條"),
            }.get(doc.get("modField"), t("满级效果", "Max rank", "滿級效果"))
            card.section(lines, heading + f" · {doc['count']}")
            for row in shown:
                start = len(lines)
                card.section(lines, row["name"] + "  ·  " + row["group"])
                lines.extend("· " + stat["text"] for stat in row["effects"])
                if row.get("note"):
                    lines.append("※ " + row["note"])
                # Text clients see the complete list. The image groups the same lines by MOD.
                card.records.append(dict(row, start=start, stop=len(lines)))
            if sum(bool(r.get("family")) for r in shown) > 1:
                lines.append(
                    t(
                        "※ 普通、执刑官、暗影、瑕疵和集中这五张聚精会神互斥。",
                        "※ The five Warframe Intensify variants are mutually exclusive.",
                        "※ 一般、執政官、暗影、瑕疵與精準的聚精會神互斥。",
                    )
                )
            if len(rows) < doc["count"]:
                lines.append(
                    t(
                        f"※ 仅列前 {len(rows)} 条，可加上适用类型。",
                        f"※ First {len(rows)} results. Add an equipment type.",
                        f"※ 僅列前 {len(rows)} 筆，可加上適用類型。",
                    )
                )
            lines.append(
                t(
                    "※ 查来源可发「掉落 卡名」。",
                    "※ For sources, use drops followed by the mod name.",
                    "※ 查來源可發「掉落 卡名」。",
                )
            )
    elif result == "matches":
        label = t("掉落来源", "Sources", "掉落來源") if items else t("奖励", "Rewards", "獎勵")
        heading = (
            t("获取方式", "Acquisition", "取得方式")
            if any(r.get("shop") or r.get("regional") for r in shown)
            else t("表列概率", "Listed chance", "表列機率")
        )
        for group, part in groupby(shown, lambda r: r.get("group", "")):
            table = card.table(
                lines,
                ("name", "value"),
                (group or label, heading),
            )
            for row in part:
                name = row["name"]
                if row.get("listed") is False:
                    name += t(" · 未列来源", " · No source listed", " · 未列來源")
                table.append(
                    lines,
                    (name, _acquisition(row, t)),
                )
        if notice := doc.get("relic_notice"):
            lines.append("※ " + notice)
        if any("listed" in r for r in shown):
            lines.append(
                "※ "
                + t(
                    "遗物概率按开启时计算。未列来源的遗物仍可使用库存。",
                    "Relic chances apply when opened. You can still use owned relics without a listed source.",
                    "遺物機率依開啟時計算。未列來源的遺物仍可使用庫存。",
                )
            )
        if hints := doc.get("hints"):
            card.section(lines, hints[0])
            lines.extend("· " + s for s in hints[1:-1])
            lines.append("※ " + hints[-1])
        if any(r.get("slots") for r in shown):
            lines.append(
                "※ "
                + t(
                    "≈ 为同一奖励池内多个槽位的概率之和，原表有舍入。",
                    "≈ adds mutually exclusive slots in one pool. Source values are rounded.",
                    "≈ 為同一獎勵池內多個欄位的機率之和，原表有捨入。",
                )
            )
        if doc.get("shared"):
            lines.append(
                "※ "
                + t(
                    "原表有同名来源，已保留各条记录，未合并概率。",
                    "The source table reuses names. Entries are shown separately.",
                    "原表有同名來源，已保留各筆記錄，未合併機率。",
                )
            )
        if any(r.get("shop") for r in shown):
            lines.append(
                "※ "
                + t(
                    "集团货单需要相应的解锁条件和兑换代价。",
                    "Syndicate offers require unlocks and payment.",
                    "集團商品需要相應的解鎖條件和兌換代價。",
                )
            )
        if any(r.get("regional") for r in shown):
            lines.append(
                "※ "
                + t(
                    "区域资源可在当地任务中收集，具体看敌人、容器和场景。任务结算不保证获得。",
                    "Regional resources depend on enemies, containers and tilesets. Completing the mission does not guarantee them.",
                    "區域資源可在當地任務中收集，視敵人、容器和場景而定。完成任務不一定能取得。",
                )
            )
        if any(
            not (r.get("roll") or r.get("shop") or r.get("regional") or r.get("pending"))
            for r in shown
        ):
            lines.append(
                "※ "
                + t(
                    "表列值可能有前置条件或限定阶段，不能直接当作单次击杀概率。",
                    "Some entries require a specific stage or drop roll. These are not per-kill odds.",
                    "表列值可能有前置條件或限定階段，不能直接當作單次擊殺機率。",
                )
            )
        if doc.get("event") or any(r["kind"] == "event" for r in shown):
            lines.append(
                "※ "
                + t(
                    "活动来源仅在开放时可用。",
                    "Event sources apply while active.",
                    "活動來源僅在開放時可用。",
                )
            )
    elif result == "choices":
        if hints := doc.get("hints"):
            card.section(lines, hints[0])
            lines.extend("※ " + line for line in hints[1:])
        card.section(lines, t("请选择完整名称", "Choose a full name", "請選擇完整名稱"))
        for row in shown:
            how = (
                t("物品", "item", "物品") if row["kind"] == "item" else t("来源", "source", "來源")
            )
            value = row["key"] if row.get("disambiguate") else row["name"]
            lines.append("· " + t("掉落", "drops", "掉落") + f" {how} {value}")
        if doc["count"] > len(rows):
            lines.append(
                "※ "
                + t(
                    f"仅展示前 {len(rows)} 条，可补充名称缩小范围。",
                    f"First {len(rows)} shown. Refine your search.",
                    f"只顯示前 {len(rows)} 筆，可補充名稱縮小範圍。",
                )
            )
    elif result == "unlisted":
        lines.append(
            "※ "
            + (
                doc.get("notice")
                or doc.get("relic_notice")
                or t(
                    "表中未列常规来源，可能涉及入库、活动或商店。",
                    "No regular source listed. Check vaults, events and vendors.",
                    "表中未列常規來源，可能涉及入庫、活動或商店。",
                )
            )
        )
    else:
        if result == "long":
            card.section(
                lines,
                t(
                    "查询太长，请缩短物品或节点名称。",
                    "Shorten the item or node name.",
                    "查詢過長，請縮短物品或節點名稱。",
                ),
            )
        elif result == "missing":
            card.section(
                lines,
                t(
                    "本地表未命中，可换用英文名或缩短关键词。",
                    "No match. Try a shorter name.",
                    "本機資料未命中，可改用英文名稱或縮短關鍵字。",
                ),
            )
        card.section(lines, t("按物品查来源", "Find an item", "依物品查來源"))
        lines.append("· " + t("掉落 重锤射击", "drops Hammer Shot", "掉落 重錘射擊"))
        card.section(
            lines, t("按节点或轮次查奖励", "Check a node or rotation", "依節點或輪次查獎勵")
        )
        lines.extend(
            [
                "· " + t("掉落 Hepit", "drops Hepit", "掉落 Hepit"),
                "· " + t("掉落 节点 Io B轮", "drops node Io B", "掉落 節點 Io B輪"),
            ]
        )
    if doc["related"]:
        card.section(lines, t("相关查询", "Related lookups", "相關查詢"))
        for r in doc["related"][:3]:
            verb = t("物品", "item", "物品") if r["kind"] == "item" else t("来源", "source", "來源")
            lines.append("· " + t("掉落", "drops", "掉落") + f" {verb} {r['name']}")
    if pos < pages:
        lines.append(
            "※ "
            + t(
                f"原指令加 -{pos + 1} 继续查看",
                f"Append -{pos + 1} for the next page.",
                f"原指令加 -{pos + 1} 繼續查看",
            )
        )
    return ToolReply(
        title,
        lines,
        footer=("PC · DE · " + doc["modVersion"])
        if mods
        else f"PC · DE / WFCD · {doc['updated']}" + (" · WF Wiki" if doc.get("regional") else ""),
        semantic=CardSemantics((card,)),
        page_position=(pos, pages) if pages > 1 else None,
        payload=doc,
    )


def checklist_doc(plugin, event, progress, scope, lang):
    blocked = directory.disabled_for(plugin, event)
    rows = []
    for n, task in enumerate(checklist.TASKS, 1):
        until = progress.resets[task.key]
        row = {
            "task": task.key,
            "n": n,
            "name": task.name(lang),
            "period": task.period,
            "done": task.key in progress.done and task.key not in progress.hidden,
            "hidden": task.key in progress.hidden,
            "until": until,
            "reset": display_time.local_datetime(until).strftime("%m-%d %H:%M"),
        }
        if task.command and task.command not in blocked:
            row["copy"] = directory.example_for(plugin, task.command)
        rows.append(row)
    return {
        "kind": "checklist",
        "lang": lang,
        "scope": scope,
        "rows": rows,
        "asof": progress.now,
        "zone": display_time.current_zone_label(),
        "expired": progress.expired,
        "suppressed": progress.suppressed,
    }


def checklist_reply(doc, change=None):
    t = localized(doc["lang"])
    card = CardPage("checklist", "checklist", "CHECKLIST")
    lines = []
    if isinstance(change, checklist.Visibility):
        name = checklist.BY_KEY[change.task].name(doc["lang"])
        status = (
            t("已隐藏", "Hidden", "已隱藏") if change.hidden else t("已显示", "Shown", "已顯示")
        )
        card.summary(lines, f"{status} · {name}")
    elif doc.get("suppressed"):
        card.summary(
            lines,
            t(
                "项目已隐藏，未修改进度",
                "Hidden task. No progress changed.",
                "項目已隱藏，未修改進度",
            ),
        )
    elif change:
        key, done = change
        name = checklist.BY_KEY[key].name(doc["lang"])
        status = t("已完成", "Done", "已完成") if done else t("已撤销", "Undone", "已撤銷")
        card.summary(lines, f"{status} · {name}")
    for period, label in (
        ("daily", t("日常", "Daily", "每日")),
        ("weekly", t("周常", "Weekly", "每週")),
    ):
        manage = doc["scope"] == "manage"
        if doc["scope"] not in ("all", "manage", period):
            continue
        part = [r for r in doc["rows"] if r["period"] == period and (manage or not r.get("hidden"))]
        if not part:
            card.section(lines, label)
            lines.append("· " + t("本组已全隐藏", "All tasks hidden", "本組已全隱藏"))
            continue
        count = sum(not r.get("hidden") if manage else r["done"] for r in part)
        if manage:
            label += t(" · 显示", " · Visible", " · 顯示")
        card.section(
            lines,
            f"{label}   {count}/{len(part)}",
            timer="" if manage else t("重置 ", "Reset ", "重設 ") + part[0]["reset"],
        )
        table = card.table(
            lines, ("name", "value"), (t("项目", "Task", "項目"), t("进度", "Status", "進度"))
        )
        for row in part:
            name = f"{row['n']:02}   {row['name']}"
            if row["task"] == "sortie":
                name += " · " + row["reset"]
            status = t("完成", "Done", "完成") if row["done"] else t("待办", "Open", "待辦")
            tone = "q" if row["done"] else "n"
            if manage:
                status = (
                    t("已隐藏", "Hidden", "已隱藏")
                    if row.get("hidden")
                    else t("显示", "Visible", "顯示")
                )
                tone = "n" if row.get("hidden") else "q"
            table.append(lines, (name, f"⟦{tone}⟧{status}⟦/{tone}⟧"))
    lines.extend(
        [
            "※ "
            + t(
                "手动记录，按玩家和群隔离。突击按北美东部中午重置。",
                "Manual progress per player and group. Sortie resets at noon ET.",
                "手動記錄，依玩家與群組隔離。突擊在北美東部中午重設。",
            ),
            "※ "
            + t(
                "清单 完成 突击  ·  清单 撤销 5",
                "checklist done sortie  ·  checklist undo 5",
                "清單 完成 突擊  ·  清單 撤銷 5",
            ),
        ]
    )
    if doc["scope"] == "manage":
        lines[-1] = "※ " + t(
            "清单 隐藏 5  ·  清单 显示 5",
            "checklist hide 5  ·  checklist show 5",
            "清單 隱藏 5  ·  清單 顯示 5",
        )
    else:
        lines.append(
            "※ "
            + t(
                "清单 管理 · 自定义显示项目",
                "checklist manage · Choose visible tasks",
                "清單 管理 · 自訂顯示項目",
            )
        )
    return ToolReply(
        t("清单管理", "Checklist settings", "清單管理")
        if doc["scope"] == "manage"
        else t("日常与周常", "Daily & weekly checklist", "每日與每週清單"),
        lines,
        footer=doc["zone"],
        semantic=CardSemantics((card,)),
        payload=doc,
    )
