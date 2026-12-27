"""Exact writes, forgiving read-only search and stable status filters."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .collection_catalog import GROUPS
from .collection_store import Edit
from .drop_terms import fold

FOUND = {
    "track": ("关注", "關注", "追踪", "追蹤", "track"),
    "untrack": ("取消关注", "取消關注", "取消追踪", "取消追蹤", "untrack"),
    "stock": ("设置", "設定", "设为", "設為", "已有", "持有", "库存", "庫存", "set", "own"),
}
LEVELS = {
    "mastered": (
        "练满",
        "練滿",
        "已练满",
        "已練滿",
        "精通",
        "已精通",
        "满级",
        "滿級",
        "mastered",
        "done",
    ),
    "leveling": ("练级中", "練級中", "在练", "在練", "练级", "練級", "leveling", "training"),
    "open": ("未登记", "未登記", "取消", "撤销", "撤銷", "reset", "clear", "unmarked"),
}
FILTERS = {
    "tracked": ("已关注", "已關注", "我的", "我的目标", "我的目標", "tracked", "mine"),
    "missing": ("未齐", "未齊", "缺件", "未集齐", "未集齊", "missing"),
    "ready": ("已齐", "已齊", "集齐", "集齊", "已集齐", "已集齊", "ready"),
    "unfinished": ("未练满", "未練滿", "未满", "未滿", "未精通", "unfinished", "unmastered"),
    "all": ("全部", "所有", "all"),
}


@dataclass(frozen=True, slots=True)
class Request:
    mode: str
    focus: str = ""
    choices: tuple | None = None
    status: str = "all"
    group: str = ""
    edit: Edit | None = None


def _match(labels, text):
    return next((k for k, forms in labels.items() if text.casefold() in forms), None)


def parse_request(index, mode, words):
    if not words:
        return Request(mode)
    foundry = mode == "foundry"
    values = FOUND if foundry else LEVELS
    if len(words) == 1:
        value = _match(FILTERS, words[0]) or _match(values, words[0])
        if value == "track":
            value = "tracked"
        allowed = (
            ("tracked", "missing", "ready")
            if foundry
            else ("mastered", "leveling", "open", "unfinished")
        )
        if value == "all" or value in allowed:
            return Request(mode, status=value)

    def resolve(text):
        matches = index.resolve(text, mode)
        if len(matches) != 1:
            raise ValueError("An edit requires one exact name")
        return matches[0]

    args = list(words)
    verb = None
    if foundry and len(args) >= 4 and _match(FOUND, args[-3]) == "stock":
        # Missing Volt Prime set 4 1. Only this explicit action edits a count.
        gear = resolve(" ".join(args[:-3]))
        part = index.part(gear, args[-2])
        if not re.fullmatch("[0-9]{1,2}", args[-1]):
            raise ValueError("Use a whole quantity")
        return Request(mode, gear.key, edit=Edit("stock", part.key, int(args[-1])))
    if len(args) > 1:
        if verb := _match(values, args[0]):
            args.pop(0)
        elif verb := _match(values, args[-1]):
            args.pop()
    if foundry and any(_match(FOUND, arg) == "stock" for arg in args):
        raise ValueError("Check part and quantity")
    if verb == "stock":
        if len(args) < 3 or not re.fullmatch("[0-9]{1,2}", args[-1]):
            raise ValueError("Check part and quantity")
        gear = resolve(" ".join(args[:-2]))
        part = index.part(gear, args[-2])
        return Request(mode, gear.key, edit=Edit("stock", part.key, int(args[-1])))
    if verb:
        gear = resolve(" ".join(args))
        edit = (
            Edit("track", gear.key, int(verb == "track"))
            if foundry
            else Edit("stage", gear.key, {"open": 0, "leveling": 1, "mastered": 2}[verb])
        )
        return Request(mode, gear.key, edit=edit)

    status = "all"
    if len(args) > 1:
        side = _match(FILTERS, args[0])
        if side in (("tracked", "missing", "ready") if foundry else ("unfinished",)):
            status = side
            args.pop(0)
    query = " ".join(args)
    for group, labels in GROUPS.items():
        if fold(query) in {fold(label) for label in (*labels, group)}:
            return Request(mode, status=status, group=group)
    choices = tuple(g.key for g in index.search(query, mode))
    if len(choices) == 1 and status == "all":
        return Request(mode, choices[0])
    return Request(mode, status=status, choices=choices)
