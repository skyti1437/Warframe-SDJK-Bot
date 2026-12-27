"""Read-only names, drop data and strictly bounded planning requests."""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .language import english_part, normalize_tier, tc_part

MAX_ROUNDS = 8
MAX_STOCK = 5
MAX_TRACES = 1800
TIERS = {"lith": "古纪", "meso": "前纪", "neo": "中纪", "axi": "后纪"}
ERA_ORDER = tuple(TIERS.values())
RARITIES = ("铜", "银", "金")


class Invalid(ValueError):
    """Only fixed messages and trusted catalog labels should reach the UI."""

    def __init__(self, zh, en="Check the plan options and try again.", tc="請核對規劃選項。"):
        super().__init__(zh)
        self.messages = (zh, en, tc)

    def explain(self, language, prefix):
        text = language(*self.messages)
        lead = language.prefix(prefix)
        return (
            text.replace("「远征 ", "「" + lead + "远征 ")
            .replace("「遠征 ", "「" + lead + "遠征 ")
            .replace("“wfplan ", "“" + lead + "wfplan ")
        )


def fold(value: str) -> str:
    return re.sub(r"[\s_·-]", "", unicodedata.normalize("NFKC", value).casefold())


def relic_name(value: str) -> str:
    key = normalize_tier(fold(value))
    for latin, era in TIERS.items():
        if key.startswith(latin):
            key = era + key[len(latin) :]
            break
    return key.upper()


def bounded(value, low: int, high: int, label: str) -> int:
    if type(value) is not int or not low <= value <= high:
        en, tc = {
            "组队人数": ("Players", "組隊人數"),
            "轮数": ("Rounds", "輪數"),
            "虚空光体": ("Void Traces", "虛空光體"),
            "库存数量": ("Number of relics", "庫存數量"),
            "部件编号": ("Part index", "部件編號"),
            "目标部件编号": ("Selected part", "目標部件編號"),
        }[label]
        raise Invalid(
            f"{label}请填 {low} 到 {high} 之间的整数。",
            f"{en} must be a whole number from {low} to {high}.",
            f"{tc}請填 {low} 到 {high} 之間的整數。",
        )
    return value


@dataclass(frozen=True)
class Options:
    target: str
    squad: int = 4
    rounds: int = 6
    traces: int = 300
    owned: tuple[int, ...] = ()
    focus: int | None = None
    stock: tuple[tuple[str, int], ...] | None = None
    goal: str = "collect"

    def remaining(self, total: int) -> tuple[int, ...]:
        return tuple(
            i
            for i in range(total)
            if i not in self.owned and (self.focus is None or self.focus == i)
        )


class Catalog:
    def __init__(self):
        data = json.loads(Path(__file__).with_name("catalog.json").read_bytes())
        self.items = data["items"]
        self.snapshot = data["snapshot"]
        self.sources = data["sources"]
        self.nodes = data["nodes"]
        self.missions = data["missions"]
        self.english = data["english"]
        self.names = {}
        self.aliases = {}
        for key, item in self.items.items():
            for name in (key, item["en"], item["name"]):
                self.names[fold(name.removesuffix(" Prime"))] = key
            for alias in item["aliases"]:
                self.aliases[fold(alias)] = key

    def resolve(self, name: str) -> str:
        clean = fold(name)
        for word in (clean, clean.removesuffix("prime"), clean.removesuffix("p")):
            if key := self.names.get(word) or self.aliases.get(word):
                return key
        raise Invalid(
            "未找到目标。请用完整的 Prime 名称，例如「远征 Kullervo」。",
            "Unknown target. Use a Prime name, for example “wfplan Kullervo”.",
            "找不到目標，請使用完整的 Prime 名稱，例如「遠征 Kullervo」。",
        )

    @staticmethod
    def part(item: dict, text: str) -> int:
        value = fold(text)
        parts = item["parts"]
        for i, name in enumerate(parts):
            en = item["slugs"][i].split("_prime_", 1)[1]
            if value and value in {
                fold(name),
                fold(name.removesuffix("蓝图")),
                fold(tc_part(name)),
                fold(tc_part(name).removesuffix("藍圖")),
                fold(en),
                fold(en.removesuffix("_blueprint")),
                str(i + 1),
            }:
                return i
        if value in {"头", "头部", "头部蓝图", "头图", "頭", "頭部", "頭部藍圖", "頭圖"}:
            for i, name in enumerate(parts):
                if name.startswith("头部"):
                    return i
        raise Invalid(
            "可选部件有 " + "、".join(parts) + "。",
            "Available parts include " + ", ".join(map(english_part, item["slugs"])) + ".",
            "可選部件有 " + "、".join(map(tc_part, parts)) + "。",
        )

    def parse(self, payload: dict) -> Options:
        if not isinstance(payload, dict) or payload.keys() - {
            "target",
            "squad",
            "rounds",
            "traces",
            "owned",
            "focus",
            "stock",
            "goal",
        }:
            raise Invalid("计划参数无效，请重设后再试。")
        target = payload.get("target")
        if not isinstance(target, str) or target not in self.items:
            raise Invalid("请选择一个目录中的目标。")
        item = self.items[target]
        n = len(item["parts"])
        goal = payload.get("goal", "collect")
        if goal not in ("collect", "finish"):
            raise Invalid("请选择多拿部件或优先集齐。")
        owned = payload.get("owned", [])
        if not isinstance(owned, list) or len(owned) > n:
            raise Invalid(
                "已有部件列表不正确。", "Check the list of owned parts.", "請核對已有部件。"
            )
        have = {bounded(i, 0, n - 1, "部件编号") for i in owned}
        if len(owned) != len(have):
            raise Invalid(
                "已有部件请勿重复填写。", "List each owned part once.", "已有部件請勿重複填寫。"
            )
        focus = payload.get("focus")
        if focus is not None:
            bounded(focus, 0, n - 1, "目标部件编号")
        stock = payload.get("stock")
        if stock is not None:
            if not isinstance(stock, dict) or len(stock) > MAX_STOCK:
                raise Invalid(
                    f"库存最多填 {MAX_STOCK} 种相关遗物。",
                    f"Use at most {MAX_STOCK} related relic types.",
                    f"庫存最多填 {MAX_STOCK} 種相關遺物。",
                )
            for label, count in stock.items():
                if label not in item["relics"]:
                    raise Invalid(
                        "库存中有与目标不匹配的遗物，请核对纪元与编号。",
                        "A relic does not match your target. Check its era and number.",
                        "庫存中有與目標不符的遺物，請核對紀元與編號。",
                    )
                bounded(count, 1, 99, "库存数量")
        return Options(
            target=target,
            squad=bounded(payload.get("squad", 4), 1, 4, "组队人数"),
            rounds=bounded(payload.get("rounds", 6), 1, MAX_ROUNDS, "轮数"),
            traces=bounded(payload.get("traces", 300), 0, MAX_TRACES, "虚空光体"),
            owned=tuple(sorted(have)),
            focus=focus,
            stock=None if stock is None else tuple(sorted(stock.items())),
            goal=goal,
        )

    def summary(self) -> dict:
        return {
            "snapshot": self.snapshot,
            "items": [
                {"id": key, "name": it["name"], "en": it["en"], "aliases": it["aliases"]}
                for key, it in self.items.items()
            ],
            "limits": {"rounds": MAX_ROUNDS, "stock": MAX_STOCK, "traces": MAX_TRACES},
        }

    def detail(self, key: str) -> dict:
        if not isinstance(key, str) or key not in self.items:
            raise Invalid("请选择一个目录中的目标。")
        it = self.items[key]
        return {
            "id": key,
            "name": it["name"],
            "parts": it["parts"],
            "relics": [
                {"label": label, "drops": slots, "sources": self.sources.get(label, [])}
                for label, slots in sorted(
                    it["relics"].items(),
                    key=lambda row: (
                        row[0] not in self.sources,
                        ERA_ORDER.index(row[0][:2]),
                        row[0][2:3],
                        len(row[0]),
                        row[0],
                    ),
                )
            ],
        }
