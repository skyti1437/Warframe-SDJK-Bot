"""编译界面包之前的白名单校验。错误只携带位置、错误码和字段名。"""

from __future__ import annotations

import re
import unicodedata

from .catalog import (
    ACCENTS,
    API,
    BLOCKS,
    COLOR_KEYS,
    FIELDS,
    FIXED_PAGES,
    GROUPS,
    METRICS,
    NAV,
    SLOTS,
)


class Invalid(ValueError):
    def __init__(self, path, reason, detail=""):
        self.path = path
        self.reason = reason
        self.detail = str(detail)[:90]
        super().__init__(f"{path} [{reason}] {self.detail}".rstrip())

    def info(self):
        return {"path": self.path, "code": self.reason, "detail": self.detail}


def require(ok, path, reason="invalid", detail=""):
    if not ok:
        raise Invalid(path, reason, detail)


def keys(obj, path, required, optional=()):
    require(type(obj) is dict, path, "object")
    missing = set(required) - obj.keys()
    require(not missing, path, "missing", ", ".join(sorted(missing)))
    extra = obj.keys() - set(required) - set(optional)
    if extra:
        # 报错只列字段名，避免回显用户输入的长文本与非打印字符。
        require(False, path, "unknown", ", ".join(sorted(ascii(k)[:48] for k in extra))[:90])


def one(obj, key, allowed, path):
    if key in obj:
        require(
            type(obj[key]) is str and obj[key] in allowed,
            path + "." + key,
            "choice",
            ", ".join(allowed),
        )


def num(obj, key, lo, hi, path):
    if key in obj:
        v = obj[key]
        require(type(v) is int and lo <= v <= hi, path + "." + key, "range", f"{lo}…{hi}")


def strings(value, options, path, *, complete=False):
    require(type(value) is list and len(value) <= len(options), path, "list")
    require(all(type(v) is str and v in options for v in value), path, "choice", ", ".join(options))
    require(len(set(value)) == len(value), path, "duplicate")
    if complete:
        require(
            set(value) == set(options),
            path,
            "missing",
            ", ".join(sorted(set(options) - set(value))),
        )


def plain(value, path, limit=48):
    require(type(value) is str and 0 < len(value) <= limit and value == value.strip(), path, "text")
    require(all(unicodedata.category(c)[0] not in "CZ" or c == " " for c in value), path, "text")
    require(not re.search(r"""[<>\\/:@&`"{}]|(?:www\.|https?://)""", value, re.I), path, "text")


def portable(value):
    # 在大小写不敏感的文件系统以及 Windows 上也能安全导出。
    return re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", value) is None


def manifest(m):
    path = "manifest.json"
    keys(
        m,
        path,
        (
            "skin_api",
            "id",
            "name",
            "version",
            "author",
            "license",
            "requires",
            "cards",
            "views",
            "console",
            "assets",
        ),
    )
    require(
        type(m["skin_api"]) is int and m["skin_api"] == API and m["requires"] == "2.0",
        path,
        "version",
    )
    require(
        type(m["id"]) is str and re.fullmatch(r"[a-z][a-z0-9-]{2,39}", m["id"]),
        path + ".id",
        "identifier",
    )
    require(
        portable(m["id"])
        and m["id"] not in ("default", "atlas", "prism", "classic", "orokin", "void", "builtin"),
        path + ".id",
        "identifier",
    )
    require(
        type(m["version"]) is str
        and re.fullmatch(r"(?:0|[1-9]\d{0,3})(?:\.(?:0|[1-9]\d{0,3})){2}", m["version"], re.ASCII),
        path + ".version",
        "version",
    )
    for name in ("name", "author", "license"):
        plain(m[name], path + "." + name)
    strings(m["cards"], FIELDS, path + ".cards")
    strings(m["views"], SLOTS, path + ".views")
    require(
        type(m["console"]) is bool and (m["cards"] or m["views"] or m["console"]), path, "empty"
    )
    assets = m["assets"]
    require(type(assets) is dict and len(assets) <= 8, path + ".assets", "assets")
    for key, credit in assets.items():
        require(
            type(key) is str and re.fullmatch("[a-z][a-z0-9-]{0,31}", key) and portable(key),
            path + ".assets",
            "identifier",
        )
        plain(credit, path + ".assets." + key, 96)
    return {
        "manifest.json",
        "themes/main.json",
        *(f"cards/{key}.json" for key in m["cards"]),
        *(f"views/{key}.json" for key in m["views"]),
        *(["console/overview.json"] if m["console"] else []),
        *(f"assets/{key}.png" for key in assets),
    }


def luminance(hexcode):
    values = [int(hexcode[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(
        w * (a / 12.92 if a <= 0.04045 else ((a + 0.055) / 1.055) ** 2.4)
        for w, a in zip((0.2126, 0.7152, 0.0722), values)
    )


def theme(doc):
    path = "themes/main.json"
    keys(doc, path, ("light", "dark", "card", "density", "corners", "motion"))
    one(doc, "card", ("light", "dark"), path)
    one(doc, "density", ("compact", "normal", "airy"), path)
    one(doc, "corners", ("square", "cut", "soft"), path)
    one(doc, "motion", ("none", "brief"), path)
    for mode in ("light", "dark"):
        colors = doc[mode]
        p = path + "." + mode
        keys(colors, p, COLOR_KEYS)
        for name, color in colors.items():
            require(
                type(color) is str and re.fullmatch(r"#[\da-fA-F]{6}", color, re.ASCII),
                p + "." + name,
                "color",
            )
        for bg in ("base", "surface"):
            b = luminance(colors[bg])
            require((b > 0.42 if mode == "light" else b < 0.23), p + "." + bg, "theme")
            for fg in ACCENTS:
                a = luminance(colors[fg])
                require(
                    (max(a, b) + 0.05) / (min(a, b) + 0.05) >= 4.5, p + "." + fg, "contrast", bg
                )


def card(doc, route, assets):
    """所有数据行只迭代一次。应用前证明每个必需字段有且仅有一个可见落点。"""
    p = f"cards/{route}.json"
    keys(
        doc,
        p,
        ("route", "layout"),
        ("page_size",) if route not in FIXED_PAGES else (),
    )
    num(doc, "page_size", 12, 90, p)
    require(doc["route"] == route, p + ".route", "binding")
    fields = FIELDS[route]
    used = set()
    nodes = 0

    def bind(key, path):
        require(type(key) is str and key in fields, path, "field", ", ".join(fields))
        require(key not in used, path, "duplicate", key)
        used.add(key)

    def walk(node, path, depth):
        nonlocal nodes
        nodes += 1
        require(nodes <= 40 and depth <= 5, path, "complex")
        require(type(node) is dict, path, "object")
        kind = node.get("type")
        basic = ("type",)
        optional = ("weight",)
        num(node, "weight", 1, 16, path)
        if kind in ("row", "stack", "panel", "grid"):
            keys(
                node,
                path,
                (*basic, "children"),
                (*optional, "gap", *(["columns"] if kind == "grid" else [])),
            )
            num(node, "gap", 0, 28, path)
            num(node, "columns", 1, 4, path)
            kids = node["children"]
            require(type(kids) is list and 1 <= len(kids) <= 8, path + ".children", "list")
            if kind == "grid":
                require(1 <= node.get("columns", 2) <= len(kids), path + ".columns", "grid")
            for i, kid in enumerate(kids):
                walk(kid, f"{path}.children[{i}]", depth + 1)
        elif kind in ("text", "badge", "countdown", "emblem"):
            keys(
                node,
                path,
                (*basic, "field"),
                (*optional, "style", "align", "tone", "label", "if_present"),
            )
            one(node, "align", ("start", "center", "end"), path)
            one(node, "style", ("title", "body", "caption"), path)
            one(node, "tone", ACCENTS, path)
            for flag in ("label", "if_present"):
                if flag in node:
                    require(type(node[flag]) is bool, path + "." + flag, "boolean")
            key = node["field"]
            bind(key, path + ".field")
            if kind == "countdown":
                require(key == "remaining", path, "binding")
            if kind == "emblem":
                require(key in ("faction", "era"), path, "binding")
        elif kind == "rule":
            keys(node, path, basic, optional)
        else:
            raise Invalid(path + ".type", "component")

    root = doc["layout"]
    keys(root, p + ".layout", ("type", "children"))
    require(root["type"] == "stack", p + ".layout.type", "component")
    children = root["children"]
    require(type(children) is list and 2 <= len(children) <= 8, p, "list")
    roles = []
    for i, x in enumerate(children):
        path = f"{p}.layout.children[{i}]"
        require(type(x) is dict, path, "object")
        kind = x.get("type")
        if kind == "heading":
            keys(x, path, ("type",), ("align", "image", "decoration"))
            one(x, "align", ("start", "center", "end"), path)
            one(x, "image", assets, path)
            one(x, "decoration", ("none", "rail", "orbit", "split"), path)
        elif kind == "stats":
            keys(x, path, ("type", "fields"))
            strings(x["fields"], METRICS[route], path + ".fields")
            require(bool(x["fields"]), path, "empty")
        elif kind == "rule":
            keys(x, path, ("type",))
        elif kind == "body" and not fields:
            keys(x, path, ("type",), ("style", "columns"))
            one(x, "style", ("plain", "rows", "index"), path)
            num(x, "columns", 1, 2, path)
        elif kind in ("group", "repeat") and fields:
            keys(
                x, path, ("type", "row"), ("mode", "columns", *(["by"] if kind == "group" else []))
            )
            one(x, "mode", ("list", "tiles", "timeline", "orbit", "table"), path)
            if kind == "group":
                require("by" in x, path, "missing", "by")
                one(x, "by", GROUPS[route], path)
                bind(x["by"], path + ".by")
            mode = x.get("mode", "list")
            if mode == "orbit":
                require(x.get("by") == "planet", path, "binding")
            if mode == "tiles":
                num(x, "columns", 1, 3, path)
            else:
                require("columns" not in x, path, "unknown")
            walk(x["row"], path + ".row", 1)
            if mode == "table":
                require(
                    x["row"].get("type") == "row"
                    and all("field" in cell for cell in x["row"]["children"]),
                    path,
                    "table",
                )
        else:
            raise Invalid(path + ".type", "component")
        roles.append(kind)
    require(roles[0] == "heading" and roles.count("heading") == 1, p, "heading")
    require(
        sum(roles.count(k) for k in ("group", "repeat", "body")) == 1 and roles.count("stats") <= 1,
        p,
        "primary",
    )
    require(used == set(fields), p, "missing", ", ".join(sorted(set(fields) - used)))


def view(doc, name):
    p = f"views/{name}.json"
    keys(doc, p, ("view", "order", "layout"), ("group_by",) if name == "fissure-watch" else ())
    require(doc["view"] == name, p + ".view", "binding")
    strings(doc["order"], SLOTS[name], p + ".order", complete=True)
    one(doc, "layout", ("stack", "split", "ledger"), p)
    one(doc, "group_by", ("none", "era", "planet", "faction"), p)


def console(doc):
    p = "console/overview.json"
    keys(doc, p, ("navigation", "home", "shortcuts", "layout", "position"), ("details",))
    if "details" in doc:
        strings(doc["details"], ("fresh", "comm", "ledger", "reg"), p + ".details", complete=True)
    strings(doc["navigation"], NAV, p + ".navigation", complete=True)
    strings(doc["home"], BLOCKS, p + ".home", complete=True)
    strings(doc["shortcuts"], NAV, p + ".shortcuts")
    require(1 <= len(doc["shortcuts"]) <= 6, p + ".shortcuts", "list")
    one(doc, "position", ("rail", "top"), p)
    one(doc, "layout", ("focus", "columns", "stack"), p)
