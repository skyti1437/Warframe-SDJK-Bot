"""Parse bounded requests without storing or echoing user-entered tokens."""

import re
import unicodedata
from dataclasses import dataclass

from .catalog import Catalog, Invalid, Options, relic_name
from .language import DEFAULT, Language

COMMANDS = {"远征", "遠征", "wfplan"}
_LANGUAGES = {"-en": "en", "-cn": "zh", "-zh": "zh", "-tc": "tc"}
_FLAGS = {"裂隙": "裂隙", "fissures": "裂隙", "查价": "查价", "查價": "查价", "price": "查价"}
_UNITS = {
    "人": "squad",
    "p": "squad",
    "轮": "rounds",
    "輪": "rounds",
    "r": "rounds",
    "光体": "traces",
    "光體": "traces",
    "虚空光体": "traces",
    "虛空光體": "traces",
    "t": "traces",
}
_FIELDS = {
    "已有": "owned",
    "owned": "owned",
    "只看": "focus",
    "focus": "focus",
    "库存": "stock",
    "庫存": "stock",
    "stock": "stock",
}


@dataclass(frozen=True, slots=True)
class Request:
    language: Language
    tokens: tuple[str, ...]
    mode: str = "auto"
    too_long: bool = False

    def wants_image(self, supported, preferred):
        return supported and (self.mode == "image" or (self.mode == "auto" and preferred))


def request(text: str, default="zh") -> Request:
    if not isinstance(text, str):
        return Request(Language(default), (), too_long=True)
    # Bound normalization too. A rejected request can still use the command's
    # language for its error without retaining the rest of a long message.
    tokens = unicodedata.normalize("NFKC", text[:241]).replace("、", ",").split()
    verb = tokens[0].removeprefix("/").casefold() if tokens else ""
    if verb in COMMANDS:
        tokens.pop(0)
    language = {"遠征": "tc", "wfplan": "en"}.get(verb, default)
    content, modes = [], set()
    for token in tokens:
        flag = token.casefold()
        if flag in _LANGUAGES:
            language = _LANGUAGES[flag]
        elif flag in ("-t", "-w"):
            modes.add(flag)
        else:
            content.append(token)
    mode = "image" if modes == {"-t"} else "text" if modes == {"-w"} else "auto"
    return Request(Language(language), tuple(content), mode, len(text) > 240)


def _stock(raw):
    counts = {}
    for pair in [] if raw.casefold() in ("空", "empty") else raw.split(","):
        match = re.fullmatch(r"([^*×]+)[*×]([0-9]{1,2})", pair)
        if not match:
            raise Invalid(
                "库存示例为 库存=古纪A14*2,后纪K14*1。",
                "Use stock=LithA14*2,AxiK14*1.",
                "庫存範例為 庫存=古紀A14*2,後紀K14*1。",
            )
        label = relic_name(match[1])
        if label in counts:
            raise Invalid(
                "同一遗物请合并数量。", "Combine counts for the same relic.", "同一遺物請合併數量。"
            )
        counts[label] = int(match[2])
    return counts


def parse_chat(catalog: Catalog, text: str | Request):
    incoming = text if isinstance(text, Request) else request(text)
    tokens = incoming.tokens
    if incoming.too_long:
        raise Invalid(
            "指令过长，请减少参数。", "Use at most 240 characters.", "指令過長，請減少參數。"
        )
    if not tokens or (len(tokens) == 1 and tokens[0].casefold() in ("帮助", "幫助", "help")):
        return None, set()
    options, flags, names = {}, set(), []

    def set_once(key, value):
        if key in options:
            raise Invalid(
                "同一参数只能设置一次。", "Use each option only once.", "同一參數只能設定一次。"
            )
        options[key] = value

    for token in tokens:
        word = token.casefold()
        if word in _FLAGS:
            flags.add(_FLAGS[word])
        elif word in ("集齐", "集齊", "finish"):
            set_once("goal", "finish")
        elif (match := re.fullmatch(r"([0-9]{1,4})(\D+)", word)) and match[2] in _UNITS:
            set_once(_UNITS[match[2]], int(match[1]))
        elif "=" in token:
            key, value = token.split("=", 1)
            field = _FIELDS.get(key.casefold())
            if not field or not value:
                raise Invalid(
                    "可使用 已有=蓝图,系统、只看=机体 或 库存=后纪K14*3。",
                    "Try owned=blueprint,systems, focus=chassis or stock=AxiK14*3.",
                    "可使用 已有=藍圖,系統、只看=機體 或 庫存=後紀K14*3。",
                )
            set_once(field, value)
        else:
            names.append(token)
    options["target"] = catalog.resolve(" ".join(names))
    item = catalog.items[options["target"]]
    if "owned" in options:
        options["owned"] = [catalog.part(item, value) for value in options["owned"].split(",")]
    if "focus" in options:
        options["focus"] = catalog.part(item, options["focus"])
    if "stock" in options:
        options["stock"] = _stock(options["stock"])
    return catalog.parse(options), flags


def command(options: Options, lang=DEFAULT) -> str:
    # Numeric part IDs make the command round-trip independently of aliases.
    words = [
        lang("远征", "wfplan", "遠征"),
        options.target,
        str(options.squad) + lang("人", "p", "人"),
        str(options.rounds) + lang("轮", "r", "輪"),
        str(options.traces) + lang("光体", "t", "光體"),
    ]
    if options.owned:
        words.append(lang("已有=", "owned=", "已有=") + ",".join(str(i + 1) for i in options.owned))
    if options.focus is not None:
        words.append(lang("只看=", "focus=", "只看=") + str(options.focus + 1))
    if options.stock is not None:
        entries = ",".join(f"{lang.relic(name).replace(' ', '')}*{n}" for name, n in options.stock)
        words.append(lang("库存=", "stock=", "庫存=") + (entries or lang("空", "empty", "空")))
    if options.goal == "finish":
        words.append(lang("集齐", "finish", "集齊"))
    return " ".join(words)


def percent(value: float) -> str:
    if 0 < value < 0.00005:
        return "<0.01%"
    if 0.99995 <= value < 1:
        return ">99.99%"
    return f"{value:.2%}"


_STATES_ZH = {
    "disabled": "未开启",
    "idle": "尚未查询",
    "ok": "已读取",
    "empty": "暂无符合条件的结果",
    "limited": "服务限流，请稍后再试",
    "busy": "查询繁忙",
    "unavailable": "暂时无法使用",
    "invalid": "来源数据异常",
    "stale": "快照已过期",
    "closed": "已停止",
}


def _lookups(catalog, extra, lang, part):
    STATES = _STATES_ZH

    if world := extra.get("world"):
        title = lang("裂隙", "Fissure", "裂隙")
        if world["state"] == "ok":
            f = world["data"][0]
            minutes = (f["expiry"] - world["now"]) // 60
            remaining = (
                lang(f"约 {minutes} 分钟", f"{minutes} min", f"約 {minutes} 分鐘")
                if minutes
                else lang("不足 1 分钟", "<1 min", "不足 1 分鐘")
            )
            tags = [lang.tier(f["tier"]), title]
            if f["hard"]:
                tags.append(lang("钢铁", "Steel Path", "鋼鐵"))
            if f["storm"]:
                tags.append(lang("九重天", "Void Storm", "銳捷號"))
            tags.append(lang.location(catalog, f["type"]))
            yield f"{' '.join(tags)} · {lang.location(catalog, f['node'])} · {remaining}"
        else:
            yield title + " · " + lang.state(world["state"], STATES[world["state"]])
    if market := extra.get("market"):
        if market["state"] == "ok":
            asks = market["data"]
            n, plat = asks["samples"], asks["lowest"]
            status = (
                lang("游戏在线", "in-game", "遊戲中")
                if asks.get("status") == "ingame"
                else lang("网页在线", "web-only", "網頁線上")
            )
            yield (
                part
                + " · "
                + lang(
                    f"PC 跨平台{status}卖单最低 {plat} 白金（{n} 单，仅供参考）",
                    f"PC crossplay · Lowest {status} ask {plat}p ({n} sampled, reference only)",
                    f"PC 跨平台{status}賣單最低 {plat} 白金（{n} 單，僅供參考）",
                )
            )
        else:
            yield (
                lang("查价", "Price", "查價")
                + " · "
                + lang.state(market["state"], STATES[market["state"]])
            )


def format_reply(catalog, opts, result, extra, lang=DEFAULT):
    it = catalog.items[opts.target]
    status = result["status"]
    title = lang.target(it)
    if status == "complete":
        return title + lang(
            " · 所选部件种类已集齐，请另核对合成数量。",
            " · All selected part types collected. Check crafting quantities.",
            " · 所選部件種類已集齊，請另核對合成數量。",
        )
    stock = opts.stock is not None
    squad, rounds, traces = opts.squad, opts.rounds, opts.traces
    lines = [
        title
        + " · "
        + lang(
            f"{squad}人同开 · {rounds}轮 · {traces}光体",
            f"Squad {squad} · Rounds {rounds} · Traces {traces}",
            f"{squad}人同開 · {rounds}輪 · {traces}光體",
        ),
        lang("仅库存", "Stock only", "僅庫存")
        if stock
        else lang("假设可刷遗物充足", "Assume enough farmable relics", "假設可刷遺物充足"),
    ]
    lines[-1] += lang(
        "，从完整起算，按部件种类计",
        " · From Intact, one of each part",
        "，從完整起算，按部件種類計",
    )
    if status == "ready":
        step = result["route"][0]
        relic, grade, cost = lang.relic(step["relic"]), lang.grade(step["grade"]), step["cost"]
        hit, finish, added = (
            percent(step["hit"]),
            percent(result["finish"]),
            f"{result['expected']:.2f}",
        )
        lines += [
            lang("下一轮 ", "Next ", "下一輪 ")
            + f"{relic} · {grade} · "
            + lang(f"每人 {cost} 光体", f"{cost} Traces each", f"每人 {cost} 光體"),
            lang("优先选 ", "Priority ", "優先選 ") + lang.priority(it, step, " > "),
            lang(
                f"本轮命中 {hit}，最多只能选一件",
                f"Hit this round {hit} · Pick one reward",
                f"本輪命中 {hit}，最多只能選一件",
            ),
            lang(
                f"预算内预计新增 {added} 种，集齐所选 {finish}",
                f"Expected new types {added} · All selected {finish}",
                f"預算內預計新增 {added} 種，集齊所選 {finish}",
            ),
        ]
        if places := catalog.sources.get(step["relic"]):
            location, prob = places[0]
            lines.append(
                lang("遗物来源 ", "Relic source ", "遺物來源 ")
                + f"{lang.location(catalog, location)} ({prob:g}%)"
            )
        lines.extend(_lookups(catalog, extra, lang, lang.part(it, step["order"][0])))
    if result["unavailable"]:
        lines.append(
            lang(
                "以下部件缺少可用遗物，可补填库存",
                "No eligible relics. Check your stock for",
                "以下部件缺少可用遺物，可補填庫存",
            )
        )
        for part in result["unavailable"]:
            candidates = [
                label for label, slots in it["relics"].items() if any(i == part for i, _ in slots)
            ]
            candidates.sort(key=lambda label: label not in catalog.sources)
            lines.append(lang.part(it, part) + " · " + " / ".join(map(lang.relic, candidates[:2])))
    return "\n".join(lines)
