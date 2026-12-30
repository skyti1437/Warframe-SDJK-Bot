"""两份可独立导出的起点。宿主只读取声明，不根据样例名称分支。"""

from __future__ import annotations

from copy import deepcopy

from .card_catalog import CARDS
from .catalog import BASE_CARDS, BLOCKS, DEFAULTS, FIELDS, NAV, SLOTS


def text(field, weight=1, *, style="body", tone="ink", align="start", kind="text", **other):
    return dict(type=kind, field=field, weight=weight, style=style, tone=tone, align=align, **other)


def line(*children, **kw):
    return dict(type="row", children=list(children), **kw)


def stack(*children, **kw):
    return dict(type="stack", children=list(children), **kw)


def starter(choice="orbit", *, cards=None):
    if choice not in ("orbit", "index"):
        raise ValueError("Unknown template")
    targets = list(BASE_CARDS if cards is None else cards)
    if (
        not targets
        or not all(key in FIELDS for key in targets)
        or len(set(targets)) != len(targets)
    ):
        raise ValueError("至少选择一种卡片，同一张卡片只能选择一次")
    orbital = choice == "orbit"
    palette = deepcopy(DEFAULTS)
    if not orbital:
        palette["light"].update(
            base="#FFFCF3", surface="#F5EDDE", ink="#292722", muted="#60584F", accent="#805017"
        )
        palette["dark"].update(
            base="#1B1B20", surface="#2A282B", ink="#F7F3ED", muted="#C1B9B3", accent="#FAD19A"
        )
    data = {
        "manifest.json": dict(
            skin_api=2,
            requires="2.0",
            id="orbital-beacon" if orbital else "ivory-index",
            name="轨道信标" if orbital else "象牙档案",
            author="SDJK",
            license="GPL-3.0",
            version="1.0.0",
            cards=targets,
            views=list(SLOTS) if cards is None else [],
            console=cards is None,
            assets={},
        ),
        "themes/main.json": dict(
            **palette,
            card="dark" if orbital else "light",
            density="normal" if orbital else "compact",
            corners="cut" if orbital else "square",
            motion="brief" if orbital else "none",
        ),
    }

    def add(route, body, stats=()):
        children = [
            dict(
                type="heading",
                align="start" if orbital else "center",
                decoration="orbit" if orbital else "rail",
            )
        ]
        if stats:
            children.append(dict(type="stats", fields=list(stats)))
        children.append(body)
        data[f"cards/{route}.json"] = dict(route=route, layout=stack(*children))

    clock = text("remaining", 4, kind="countdown", tone="accent", align="end")
    if orbital:
        row = stack(
            line(
                text("era", 3, tone="muted"),
                text("mission", 5, style="title"),
                text("tags", 4, kind="badge", tone="accent", if_present=True),
                clock,
            ),
            line(
                text("node", 3, tone="muted"),
                text("faction", 2, kind="emblem", tone="muted", align="end"),
            ),
            gap=4,
        )
        add(
            "fissures",
            dict(type="group", by="planet", mode="orbit", row=row),
            ("count", "hard", "storm"),
        )
        timer = line(
            stack(
                text("name", style="title"),
                text("phase", tone="muted", if_present=True),
                weight=7,
                gap=2,
            ),
            clock,
        )
        add("timers", dict(type="group", by="section", mode="timeline", row=timer))
        orders = line(
            text("number", 2, tone="muted"),
            stack(
                line(
                    text("seller", 3, style="title"), text("status", 2, tone="accent", align="end")
                ),
                line(
                    text("details", 3, style="caption", if_present=True),
                    text("reputation", 2, style="caption", tone="muted", align="end"),
                ),
                weight=12,
                gap=3,
            ),
            stack(
                text("price", tone="accent", style="title", align="end"),
                text("quantity", tone="muted", align="end"),
                weight=4,
                gap=3,
            ),
        )
        add("wm", dict(type="repeat", mode="list", row=orders), ("count", "ingame"))
        add(
            "help",
            dict(
                type="group",
                by="section",
                mode="tiles",
                columns=2,
                row=stack(
                    text("command", tone="accent"),
                    text("description", style="caption", tone="muted"),
                    gap=6,
                ),
            ),
        )
        add(
            "natahgasa",
            dict(
                type="repeat",
                mode="tiles",
                columns=2,
                row=stack(
                    text("offer", style="title"),
                    text("limit", style="caption", tone="accent", if_present=True),
                    {"type": "rule"},
                    text("costs", tone="muted", label=True),
                    gap=6,
                ),
            ),
        )
    else:
        add(
            "fissures",
            dict(
                type="group",
                by="era",
                mode="table",
                row=line(
                    text("mission", 4),
                    text("tags", 3, kind="badge", tone="accent", style="caption"),
                    text("node", 5),
                    text("planet", 4, tone="muted"),
                    text("faction", 5, kind="emblem"),
                    clock,
                    gap=9,
                ),
            ),
        )
        add(
            "timers",
            dict(
                type="group",
                by="section",
                mode="table",
                row=line(text("name", 4), text("phase", 6, tone="muted"), clock),
            ),
        )
        add(
            "wm",
            dict(
                type="repeat",
                mode="table",
                row=line(
                    text("number", 2, style="caption"),
                    text("price", 4, tone="accent"),
                    text("quantity", 3),
                    text("details", 4, style="caption"),
                    text("status", 4),
                    text("seller", 6),
                    text("reputation", 3, tone="muted", align="end"),
                ),
            ),
        )
        add(
            "help",
            dict(
                type="group",
                by="section",
                mode="list",
                row=line(text("command", 4, tone="accent"), text("description", 7)),
            ),
        )
        add(
            "natahgasa",
            dict(
                type="repeat",
                mode="table",
                row=line(
                    text("offer", 6),
                    text("limit", 3, style="caption"),
                    text("costs", 9, tone="accent"),
                ),
            ),
        )
    add("default", dict(type="body", style="rows" if orbital else "index", columns=1))
    if cards is not None:
        for route in targets:
            if route in CARDS:
                data[f"cards/{route}.json"] = extra_layout(route, choice)
        return {
            key: data[key]
            for key in (
                "manifest.json",
                "themes/main.json",
                *(f"cards/{item}.json" for item in targets),
            )
        }
    for name, slots in SLOTS.items():
        order = list(slots)
        if orbital:
            if name == "fissure-watch":
                order = ["results", "filters", "watch"]
            elif name == "query-board":
                order = ["filters", "summary", "results"]
            elif name == "loadout-compare":
                order = ["summary", "results", "controls"]
        spec = dict(view=name, order=order, layout="split" if orbital else "ledger")
        if name == "fissure-watch":
            spec["group_by"] = "planet" if orbital else "era"
        data[f"views/{name}.json"] = spec
    data["console/overview.json"] = dict(
        navigation=list(NAV)
        if not orbital
        else [
            "overview",
            "push",
            "data",
            "commands",
            "appearance",
            "stats",
            "settings",
            "maint",
            "vision",
            "engine",
            "about",
        ],
        home=list(BLOCKS) if orbital else ["attention", "health", "shortcuts", "activity"],
        shortcuts=["push", "data", "appearance", "commands"]
        if orbital
        else ["settings", "commands", "maint"],
        layout="focus" if orbital else "columns",
        position="rail" if orbital else "top",
        details=["fresh", "ledger", "comm", "reg"]
        if orbital
        else ["comm", "fresh", "reg", "ledger"],
    )
    return data


# 比重优先给名称、任务描述和长词条。按场景决定哪些字段需要两行呈现。
_WEIGHTS = {
    "weapon": 8,
    "offer": 9,
    "node": 6,
    "price": 4,
    "points": 4,
    "name": 8,
    "rarity": 4,
    "mission": 5,
    "faction": 5,
    "status": 5,
    "source": 9,
    "acquisition": 6,
    "reward": 9,
    "part": 10,
    "relic_name": 5,
    "objective": 10,
    "time": 6,
    "number": 2,
    "target": 7,
    "rating": 4,
    "activity": 7,
    "seller": 8,
    "details": 8,
    "matchup": 8,
    "progress": 7,
    "description": 10,
    "variants": 8,
    "attributes": 10,
    "costs": 6,
    "remaining": 5,
    "element": 4,
    "modifier": 8,
    "phase": 6,
    "stock": 5,
    "stage": 3,
    "floor": 3,
}
_HEADLINE = {
    "news": ("name",),
    "events": ("name", "remaining"),
    "bounty": ("name", "level"),
    "openrelic": ("era", "mission", "remaining"),
    "temporalarchimedea": ("mission", "faction"),
    "deeparchimedea": ("mission", "faction"),
    "incursions": ("node", "level"),
    "voidstorms": ("node", "remaining"),
    "sortie": ("stage", "mission", "node"),
    "archon": ("stage", "mission", "node"),
    "dailydeals": ("offer", "sale"),
    "alerts": ("node", "remaining"),
    "nightwave": ("name", "standing"),
    "arbitration": ("time", "node", "rating"),
    "arbtable": ("time", "node", "rating"),
    "invasions": ("matchup",),
    "relic": ("reward", "ducats"),
    "parts": ("relic_name", "slot"),
    "wfplan": ("round", "relic_name", "chance"),
    "farm": ("part", "relic_name"),
    "ducats": ("number", "part", "ratio"),
    "wr": ("seller", "price"),
    "rm": ("seller", "price"),
    "xh": ("seller", "element", "bonus", "price"),
    "rank": ("name", "price"),
    "tenet": ("weapon", "bonus"),
    "coda": ("weapon", "bonus"),
    "voidtrader": ("offer", "ducats"),
    "descendia": ("floor", "mission"),
    "construction": ("name", "progress"),
    "slivershop": ("offer", "costs"),
}
_ACCENT = {
    "bonus",
    "remaining",
    "sale",
    "costs",
    "price",
    "chance",
    "status",
    "points",
    "ratio",
    "ducats",
    "rating",
    "progress",
    "standing",
    "floor",
    "owned",
    "number",
    "stage",
    "round",
}
_NUMERIC = _ACCENT | {
    "credits",
    "original",
    "quantity",
    "traces",
    "stock",
    "previous",
    "high",
    "low",
    "time",
    "duration",
    "reputation",
    "platinum",
    "limit",
    "level",
    "age",
}
_WITH_CAPTION = {
    "deviation",
    "risk",
    "additional",
    "traces",
    "original",
    "credits",
    "high",
    "low",
    "previous",
    "ratio",
    "owned",
    "points",
    "level",
    "chance",
    "variants",
    "sale",
    "age",
    "slot",
    "platinum",
}
_WIDE = {
    "link",
    "attributes",
    "description",
    "reward",
    "details",
    "objective",
    "modifier",
    "matchup",
}


def extra_layout(route, choice):
    """只生成声明。所有资费、顺序和本地化信息继续由宿主给出。"""
    if choice not in ("orbit", "index"):
        raise ValueError("Unknown template")
    spec = CARDS[route]
    primary = spec.groups[0] if spec.groups else None
    fields = [k for k in spec.columns if k != primary]
    compact = (
        choice == "index"
        and len(fields) <= 6
        and route not in ("nightwave", "invasions", "events", "news", "bounty")
    )

    def leaf(k, *, front=False, align="start"):
        kind = (
            "countdown"
            if k == "remaining"
            else "emblem"
            if k in ("era", "faction")
            else "badge"
            if k in ("rating", "number", "round", "stage", "floor") and not compact
            else "text"
        )
        return text(
            k,
            _WEIGHTS.get(k, 4),
            kind=kind,
            align=align,
            style="caption"
            if compact and len(fields) >= 5
            else "title"
            if front and k not in ("stage", "round", "number", "floor")
            else "body"
            if compact or front
            else "caption",
            tone="accent" if k in _ACCENT else "ink" if front or compact else "muted",
            **({} if compact else {"if_present": True, "label": k in _WITH_CAPTION}),
        )

    if compact:
        row = line(
            *(
                leaf(k, align="end" if k in _NUMERIC and k != fields[0] else "start")
                for k in fields
            ),
            gap=8,
        )
        mode = "table"
    else:
        first = _HEADLINE.get(route, (fields[0], fields[-1]))
        first = tuple(dict.fromkeys(k for k in first if k in fields))
        blocks = [
            line(
                *(
                    leaf(k, front=True, align="end" if i and i == len(first) - 1 else "start")
                    for i, k in enumerate(first)
                )
            )
        ]
        rest = [k for k in fields if k not in first]
        extras = [k for k in rest if k not in _WIDE]
        if extras:
            blocks.append(
                line(
                    *(
                        leaf(k, align="end" if len(extras) > 1 and k == extras[-1] else "start")
                        for k in extras
                    )
                )
            )
        blocks.extend(leaf(k) for k in rest if k in _WIDE)
        row = blocks[0] if len(blocks) == 1 else stack(*blocks, gap=6)
        mode = (
            "timeline"
            if route in ("archon", "sortie", "calendar", "wfplan", "descendia")
            else "list"
        )
    body = dict(type="group" if primary else "repeat", mode=mode, row=row)
    if primary:
        body["by"] = primary
    return dict(
        route=route,
        layout=stack(
            dict(
                type="heading",
                align="start" if choice == "orbit" else "center",
                decoration="orbit" if choice == "orbit" else "rail",
            ),
            body,
        ),
    )
