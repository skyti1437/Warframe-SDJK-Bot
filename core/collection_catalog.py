"""Display and resolve the same catalog IDs for Prime parts and manual mastery."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import game_terms, i18n
from .drop_terms import fold

from .expedition.catalog import Catalog
from .expedition.language import Language

GROUPS = {
    "Warframes": ("战甲", "Warframes", "戰甲"),
    "Primary": ("主要", "Primary", "主要"),
    "Secondary": ("次要", "Secondary", "次要"),
    "Melee": ("近战", "Melee", "近戰"),
    "Sentinels": ("守护", "Sentinels", "守護"),
    "SentinelWeapons": ("守护装备", "Sentinel gear", "守護裝備"),
    "Pets": ("同伴", "Companions", "夥伴"),
    "Archwing": ("曲翼", "Archwing", "Archwing"),
    "Arch-Gun": ("曲翼枪械", "Archguns", "Archwing 槍械"),
    "Arch-Melee": ("曲翼近战武器", "Archmelee", "Archwing 近戰武器"),
    "Mech": ("殁世机甲", "Necramechs", "亡骸機甲"),
    "Kitgun": ("组合枪", "Kitguns", "組合槍"),
    "Zaw": ("Zaw", "Zaw", "Zaw"),
    "K-Drive": ("K 式悬浮板", "K-Drives", "K 式懸浮板"),
    "Amp": ("增幅器", "Amps", "增幅器"),
    "Other": ("其他", "Other", "其他"),
}
MAX_STOCK = 99
STATES = ("open", "leveling", "mastered")


def _label(text):
    return text.removeprefix("<ARCHWING> ").strip()


@dataclass(frozen=True, slots=True)
class Part:
    key: str
    name: str
    need: int
    index: int
    built: str = ""
    english: str = ""


@dataclass(frozen=True, slots=True)
class Gear:
    key: str
    group: str
    name: str
    en: str
    aliases: tuple[str, ...]
    parts: tuple[Part, ...] = ()

    @property
    def masterable(self):
        return self.group != "Other"

    @property
    def target(self):
        return self.key.removesuffix("_prime")


class CollectionIndex:
    def __init__(self, lang):
        self.lang = lang
        self.planner = planner()
        self.gear = {}
        self.by_part = {}
        self.names = defaultdict(set)
        self.part_labels = defaultdict(lambda: defaultdict(set))
        self.groups = {k: Language(lang)(*v) for k, v in GROUPS.items()}
        raw = json.loads(Path(__file__).with_name("collection_data.json").read_bytes())
        # Only shipped vocabulary may be shared in search hints. Local aliases stay local.
        data = Path(__file__).resolve().parent / "data"
        official = json.loads((data / "de/name_zh.json").read_bytes())
        aliases = json.loads((data / "aliases.json").read_bytes())
        rewards = json.loads((data / "legacy_term_ids.json").read_bytes())["rewards"]
        english = {
            re.sub("[^a-z0-9]+", "_", r["official_en"].lower().replace("&", "and")).strip("_"): r[
                "official_en"
            ].removeprefix("<ARCHWING> ")
            for r in rewards.values()
            if " Prime " in r["official_en"]
        }
        nicknames = defaultdict(set)
        for domain in ("wm_items", "riven_items"):
            for label, target in (aliases.get(domain) or {}).items():
                if (
                    type(target) is str
                    and type(label) is str
                    and re.fullmatch(r"[a-zA-Z0-9\u3400-\u9fff ]{1,24}", label)
                ):
                    nicknames[target.removesuffix("_set")].add(label)
        for family, spec in self.planner.items.items():
            normalized = {fold(family), fold(spec["name"].removesuffix(" Prime"))}
            for label in spec["aliases"]:
                folded = fold(label)
                if not folded.startswith(("圣装", "聖裝")) and (
                    folded in normalized or not folded.endswith(("p", "prime"))
                ):
                    nicknames[family].add(label)
        labels = {}
        for key, (group, asset, en) in raw["gear"].items():
            zh = _label(official.get(asset, en))
            local = zh if lang == "zh" else en
            if lang == "tc":
                name = game_terms.term(asset, "name", locale="tc", official_en=en).text
                local = _label(name or en)
            labels[key] = (local, en, zh, group)
        collar = self.planner.items["kavasa"]
        labels["kavasa_prime"] = (
            Language(lang)(
                "喀婆萨 Prime 库狛项圈", "Kavasa Prime Kubrow Collar", "喀婆薩 Prime 庫狛項圈"
            ),
            "Kavasa Prime",
            collar["name"],
            "Other",
        )
        for key, (name, en, zh, group) in sorted(labels.items()):
            family = key.removesuffix("_prime")
            parts = []
            variants = {key, name, en, zh, *nicknames[key]}
            if key == "sirius_and_orion":
                variants.add("Orion & Sirius")
            if key.endswith("_prime") and family in raw["recipes"]:
                item = self.planner.items[family]
                # Bare family names select a Prime only in the foundry. Mastery
                # gives an exact ordinary variant precedence over its Prime.
                variants.update([item["name"], item["en"], *item["aliases"]])
                for base in (name, en, zh, item["name"], item["en"], *item["aliases"]):
                    base = base.removesuffix(" Prime").strip()
                    if (
                        base
                        and not base.startswith(("圣装", "聖裝"))
                        and (fold(base) == fold(family) or not fold(base).endswith(("p", "prime")))
                    ):
                        variants.update((base, base + "P", "圣装" + base, "聖裝" + base))
                recipe = raw["recipes"][family]
                for pos, slug in enumerate(item["slugs"]):
                    title = Language(lang).part(item, pos)
                    parts.append(Part(slug, title, recipe[slug], pos, english=english[slug]))
                    for word in {
                        title,
                        Language("tc").part(item, pos),
                        Language("en").part(item, pos),
                        item["parts"][pos],
                    }:
                        self.part_labels[key][fold(word)].add(pos)
                        short = (
                            fold(word)
                            .removesuffix("蓝图")
                            .removesuffix("藍圖")
                            .removesuffix("blueprint")
                        )
                        if short:
                            self.part_labels[key][short].add(pos)
                for slug, count in recipe.items():
                    if slug.startswith("built_"):
                        dep = slug.removeprefix("built_") + "_prime"
                        self.part_labels[key][fold(labels[dep][0])].add(len(parts))
                        self.part_labels[key][fold(labels[dep][1])].add(len(parts))
                        parts.append(Part(slug, labels[dep][0], count, len(parts), dep))
            if key == "mote_prism":
                variants.update(("Mote Amp", "微尘增幅器", "微塵增幅器"))
            terms = tuple(sorted({fold(w) for w in variants if fold(w)}))
            gear = Gear(key, group, name, en, terms, tuple(parts))
            self.gear[key] = gear
            for word in terms:
                self.names[word].add(key)
            for part in parts:
                self.by_part[part.key] = (gear, part)

    def resolve(self, text, mode):
        key = fold(text)
        if not key:
            return []

        def eligible(g):
            return bool(g.parts) if mode == "foundry" else g.masterable

        matched = [self.gear[k] for k in sorted(self.names.get(key, ())) if eligible(self.gear[k])]
        exact = [g for g in matched if key in {fold(g.key), fold(g.name), fold(g.en)}]
        if exact:
            return exact
        if mode == "mastery" and len(matched) > 1:
            ordinary = [g for g in matched if not g.key.endswith("_prime")]
            if len(ordinary) == 1 and all(
                g.key in {ordinary[0].key, ordinary[0].key + "_prime"} for g in matched
            ):
                return ordinary
        return matched

    def part(self, gear, text):
        if re.fullmatch("[1-9]", text) and int(text) <= len(gear.parts):
            return gear.parts[int(text) - 1]
        key = fold(text)
        if key in {"总图", "主图", "總圖", "主圖", "bp"}:
            return gear.parts[0]
        choices = self.part_labels[gear.key].get(key)
        if choices and len(choices) == 1:
            return gear.parts[next(iter(choices))]
        raise ValueError("Unknown part")

    def search(self, text, mode):
        if matched := self.resolve(text, mode):
            return matched
        words = [fold(word) for word in text.split() if fold(word)]
        if not words:
            return []
        return [
            g
            for g in self.gear.values()
            if (g.parts if mode == "foundry" else g.masterable)
            and all(any(word in token for token in g.aliases) for word in words)
        ]


@lru_cache(maxsize=1)
def planner():
    return Catalog()


@lru_cache(maxsize=6)
def _index(lang, generation):
    return CollectionIndex(lang)


def catalog(lang):
    pack = i18n.legacy_chinese_view() if lang == "tc" else None
    return _index(lang, pack.generation if pack else None)
