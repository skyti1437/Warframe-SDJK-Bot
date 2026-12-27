"""Local search vocabulary for Prime parts and the star chart's regional resources."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .parser import WM_PART_EN

# /Lotus/Language/Relics/Era_*。按纪元对应，不能只转换简繁字形。
TC_RELIC_TIERS = {
    "古紀": "古纪",
    "前紀": "前纪",
    "中紀": "中纪",
    "後紀": "后纪",
    "鎮魂": "安魂",
    "全紀": "全能",
    "先鋒": "先锋",
}

# /Lotus/Language/Relics/Category_Omni 在客户端对应 Eterna，冻结包未收录该参数。
TC_RELIC_ETERNA = "永恆"


@dataclass(frozen=True, slots=True)
class LocalName:
    """Display names are independent of the number and language of search aliases."""

    zh: str
    tc: str
    aliases: tuple[str, ...] = ()

    def names(self):
        return self.zh, self.tc, *self.aliases


# PC 45.0.3. Mission, faction and difficulty combinations are display labels.
# See docs/游戏译名核对.md for the language keys. Never rewrite the raw source IDs.
REWARD_POOLS = {
    "Nightmare Mode Rewards": LocalName("噩梦模式", "噩夢模式", ("噩梦", "噩夢", "nightmare")),
    "Arbitrations": LocalName("仲裁", "仲裁", ("Arbitration",)),
    "Derelict Vault": LocalName(
        "奥罗金宝库",
        "Orokin 寶庫",
        ("奧羅金寶庫", "龙门", "龙门卡", "Orokin Vault", "Orokin Vaults"),
    ),
    "Sorties": LocalName("突击", "突擊", ("每日突击", "每日突擊", "sortie")),
    "Archon Nira": LocalName("执刑官混沌蛇主", "執政官妮菈", ("执刑官", "蛇主", "執政官", "妮菈")),
    "Archon Amar": LocalName(
        "执刑官欺谋狼主", "執政官亞瑪爾", ("执刑官", "狼主", "執政官", "亞瑪爾")
    ),
    "Archon Boreal": LocalName(
        "执刑官诡文枭主", "執政官玻瑞爾", ("执刑官", "枭主", "執政官", "玻瑞爾")
    ),
    "Void Fissure Corrupted Enemy": LocalName(
        # Short event label from NightwaveChallenges/Challenge_SeasonWeeklyVoidNet_Tip.
        "虚空裂缝 · 堕落敌人",
        "虛空裂縫 · 墮落敵人",
        ("虚空裂隙堕落敌人", "裂隙堕落敌人", "虛空裂隙墮落敵人"),
    ),
    "Sanctuary Onslaught": LocalName("圣殿突袭", "聖殿突襲", ("普通圣殿", "普通圣殿突袭")),
    "Elite Sanctuary Onslaught": LocalName(
        "精英级圣殿突袭", "精英級聖殿突襲", ("精英圣殿", "精英圣殿突袭", "ESO")
    ),
    "Granum Void": LocalName("格拉努虚空", "Granum 虛空", ("格拉努虛空",)),
    "Extended Granum Void": LocalName(
        "扩充格拉努虚空", "Granum 虛空－折磨", ("延伸格拉努虚空", "延伸格拉努虛空")
    ),
    "Nightmare Granum Void": LocalName("噩梦格拉努虚空", "Granum 虛空－噩夢", ("噩夢格拉努虛空",)),
    "Fornax/Survival": LocalName("熔城 · 生存", "焚市 · 生存", ("熔城生存",)),
    "Eximus Enemy (Steel Path)": LocalName(
        "卓越者（钢铁之路）", "卓越者（鋼韌之道）", ("卓越者", "钢路卓越者")
    ),
    "Eximus Enemy (Descendia Steel Path)": LocalName(
        "卓越者（沉沦之地 · 钢铁之路）", "卓越者（墮落淵獄 · 鋼韌之道）", ("卓越者",)
    ),
}

ITEM_LABELS = {
    "salvage": LocalName("回收金属", "回收金屬"),  # 资源，与同名任务分开
    "aya": LocalName("阿耶精华", "阿耶", ("阿耶精華",)),
    "forma blueprint": LocalName("Forma 蓝图", "Forma 藍圖", ("福马蓝图", "福马")),
    "hammer shot": LocalName("重锤射击", "重錘射擊", ("重锤", "重錘")),
    "argon crystal": LocalName("氩结晶", "氬結晶", ("氩晶",)),
    "orokin cell": LocalName("奥罗金电池", "Orokin 電池", ("Orokin 电池", "奧羅金電池")),
    "region resource": LocalName("区域资源", "區域資源"),
    "serration": LocalName("膛线", "膛線"),
}


def split_rotation(label):
    if match := re.search(r" · ([ABC])轮$", label):
        return label[: match.start()], match[1]
    return label, ""


@lru_cache(maxsize=1)
def drop_locales():
    return json.loads(Path(__file__).with_name("drop_locales.json").read_bytes())


@lru_cache(maxsize=1)
def tc_source_conflicts():
    """A TC name can be the raw Simplified Chinese lookup key of a different enemy."""
    sources = drop_locales()["sources"]
    return {
        tc: label
        for label, (_, zh, tc, _) in sources.items()
        if tc != zh and tc in sources and sources[tc][1] == tc
    }


@lru_cache(maxsize=1)
def _rotation_labels():
    return {key: LocalName(zh, tc) for key, (_, zh, tc, _) in drop_locales()["rotations"].items()}


def pool_label(base):
    return REWARD_POOLS.get(base) or _rotation_labels().get(base)


def pool_name(base, rotation, lang):
    if lang not in ("zh", "tc") or not (names := pool_label(base)):
        return ""
    name = names.tc if lang == "tc" else names.zh
    return name + (f" · {rotation}" + ("輪" if lang == "tc" else "轮") if rotation else "")


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


@dataclass(frozen=True, slots=True)
class Region:
    en: str
    zh: str
    tc: str
    materials: tuple[str, ...]
    aliases: tuple[str, ...] = ()

    def names(self):
        return {self.zh, self.tc, self.en, *self.aliases}

    def name(self, lang):
        if lang == "en":
            # en 也是旧掉落表的关联键，不能因星图更名而改变。
            return "Eris Mortem" if self.en == "Eris" else self.en
        return self.tc if lang == "tc" else self.zh

    def nodes(self, lang):
        suffix = {"zh": "节点", "tc": "節點", "en": " nodes"}
        return self.name(lang) + suffix[lang]


# Regional associations cross-checked against the in-game Star Chart references:
# https://wiki.warframe.com/w/Planet and https://warframe-analytics.com/resources
# This is independent from mission completion, enemy rolls and bounty rewards.
# Do not infer a probability or a quantity from the order of these identifiers.
REGIONS = (
    Region("Mercury", "水星", "水星", ("ferrite", "polymer bundle", "morphics", "detonite ampule")),
    Region(
        "Venus", "金星", "金星", ("polymer bundle", "alloy plate", "circuits", "fieldron sample")
    ),
    Region("Earth", "地球", "地球", ("neurodes", "ferrite", "rubedo", "detonite ampule")),
    Region("Lua", "月球", "月球", ("neurodes", "ferrite", "rubedo", "detonite ampule")),
    Region("Mars", "火星", "火星", ("gallium", "morphics", "salvage", "fieldron sample")),
    Region(
        "Deimos", "火卫二", "火衛二", ("neurodes", "nano spores", "orokin cell", "mutagen sample")
    ),
    Region("Phobos", "火卫一", "火衛一", ("plastids", "alloy plate", "morphics", "rubedo")),
    Region(
        "Ceres", "谷神星", "穀神星", ("orokin cell", "circuits", "alloy plate", "detonite ampule")
    ),
    Region("Jupiter", "木星", "木星", ("neural sensors", "salvage", "hexenon", "alloy plate")),
    Region(
        "Europa",
        "欧罗巴",
        "歐羅巴",
        ("control module", "rubedo", "morphics", "fieldron sample"),
        ("木卫二", "木衛二"),
    ),
    Region("Saturn", "土星", "土星", ("plastids", "nano spores", "orokin cell", "detonite ampule")),
    Region(
        "Uranus", "天王星", "天王星", ("polymer bundle", "gallium", "plastids", "detonite ampule")
    ),
    Region(
        "Neptune",
        "海王星",
        "海王星",
        ("control module", "nano spores", "ferrite", "fieldron sample"),
    ),
    Region(
        "Pluto",
        "冥王星",
        "冥王星",
        ("morphics", "plastids", "rubedo", "alloy plate", "fieldron sample"),
    ),
    Region(
        "Sedna",
        "赛德娜",
        "賽德娜",
        ("salvage", "alloy plate", "rubedo", "detonite ampule"),
        ("塞德娜",),
    ),
    Region(
        "Eris",
        "死之阋神星",
        "鬩神星（歿）",
        ("neurodes", "nano spores", "plastids", "mutagen sample"),
        ("阋神星", "鬩神星", "Eris Mortem"),
    ),
    Region(
        "Kuva Fortress",
        "赤毒要塞",
        "赤毒要塞",
        ("neural sensors", "circuits", "salvage", "detonite ampule"),
        ("女皇要塞",),
    ),
    Region("Void", "虚空", "虛空", ("argon crystal", "control module", "rubedo", "ferrite")),
    Region(
        "Zariman",
        "扎里曼号",
        "扎日曼",
        ("entrati lanthorn", "alloy plate", "voidgel orb", "ferrite"),
        ("扎利曼", "扎里曼", "扎里曼號", "Zariman Ten Zero"),
    ),
)
BY_NAME = {fold(name): region for region in REGIONS for name in region.names()}


MATERIALS = frozenset(item for region in REGIONS for item in region.materials)
MATERIAL_ALIASES = {
    "salvage": ("废旧金属", "廢舊金屬", "物资回收", "物資回收", "回收金屬"),
    "plastids": ("塑性块", "塑性塊", "生物質"),
    "ferrite": ("鐵氧體",),
    "rubedo": ("紅化結晶",),
    "polymer bundle": ("聚合物",),
    "morphics": ("非晶", "非晶態合金"),
    "nano spores": ("納米孢子", "奈米孢子"),
    "neural sensors": ("神經傳感器",),
    "neurodes": ("神經元",),
    "entrati lanthorn": ("英择谛灯", "英擇諦燈籠"),
    "mutagen sample": ("突变原样本", "突變原樣本", "樣本突變原"),
}


def _parts(part):
    stem = part.removesuffix(" blueprint")
    zh = WM_PART_EN.get(stem, stem)
    out = {part, stem, zh}
    if part.endswith(" blueprint"):
        out.add(zh + "蓝图")
    if stem == "neuroptics":
        out.update(("头", "头盔", "头部神经光元"))
    elif stem == "blueprint":
        out.update(("总图", "主图", "主蓝图"))
    table = str.maketrans("蓝图总机枪头盔体统连护饰", "藍圖總機槍頭盔體統連護飾")
    return {fold(name) for s in out for name in (s, s.translate(table))}


class PrimeParts:
    """Turn an exact set alias into a selection, never assume which part was meant."""

    def __init__(self, keys, aliases, names):
        self._families = defaultdict(set)
        self._items = defaultdict(lambda: defaultdict(list))
        self._standard = {}
        for key in keys:
            base, sep, part = key.partition(" prime ")
            if not sep or not base or not part:
                continue
            plain = base + " " + part
            if plain in keys:
                self._standard[key] = plain
            parts = self._items[base]
            parts[""].append(key)
            for k in _parts(part):
                parts[k].append(key)
        for base in self._items:
            self._register(base, base)
            if name := names.get(base):
                self._register(name, base)
        for alias, slug in aliases.items():
            if not isinstance(slug, str) or not slug.endswith("_prime_set"):
                continue
            base = slug.removesuffix("_prime_set").replace("_", " ").lower()
            if base in self._items:
                self._register(alias, base)

    def _register(self, alias, base):
        head = fold(alias)
        if not head:
            return
        # Some normal names end in p (Wisp). A bare name must preserve both
        # versions when the table actually lists both.
        explicit = head.startswith(("圣装", "聖裝")) or (
            head != fold(base) and head.endswith(("prime", "p"))
        )
        self._families[head].add((base, explicit))
        if not explicit:
            for key in (head + "p", head + "prime", "圣装" + head, "聖裝" + head):
                self._families[key].add((base, True))

    def match(self, key):
        for end in range(len(key), 0, -1):
            if families := self._families.get(key[:end]):
                suffix = key[end:]
                matches = set()
                for base, explicit in families:
                    for item in self._items[base].get(suffix, ()):
                        matches.add(item)
                        if not explicit and item in self._standard:
                            matches.add(self._standard[item])
                if matches:
                    return sorted(matches)
        return []
