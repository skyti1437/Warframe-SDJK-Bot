"""从集团身份找兑换商店与称号。保留来源中的任务前置条件和商人。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NamedTuple

from .game_terms import language_term, term
from .de_worldstate import path_table_index

# 掉落表的集团名 → 客户端集团键、该集团专属的称号前缀。
# 不能按单个英文称号反查，Associate、Defender、Hand 等都重名。
_GROUPS = {
    "Steel Meridian": ("SteelMeridianName", "SteelMeridian"),
    "Arbiters of Hexis": ("ArbitersName", "Arbiters"),
    "Cephalon Suda": ("CephalonSudaName", "Cephalon"),
    "The Perrin Sequence": ("PerrinSequenceName", "Perrin"),
    "Red Veil": ("RedVeilName", "RedVeil"),
    "New Loka": ("NewLokaName", "NewLoka"),
    "Conclave": ("ConclaveName", "Conclave"),
    "Cephalon Simaris": ("LibraryTitle", ""),
    "Ostron": ("CetusName", "Cetus"),
    "The Quills": ("QuillsName", "Quills"),
    "Solaris United": ("SolarisSecretName", "Solaris"),
    "Vox Solaris": ("VoxSolName", "VoxSol"),
    "Ventkids": ("VentkidsName", "Ventkids"),
    "Entrati": ("InfestedMicroplanet/EntratiSyndicateName", "Entrati"),
    "NecraLoid": ("InfestedMicroplanet/NecraloidSyndicateName", "Necraloid"),
    "The Holdfasts": ("ZarimanName", "Zariman"),
    "Kahl's Garrison": ("KahlSyndicateName", "KahlSyndicate"),
    "Operational Supply": ("EventSyndicateName", "EventSyndicate"),
}
_VENDOR_KEYS = {
    "Cavalero": "Zariman/Cavalero",
    "Hombask": "Zariman/Hombask",
    "Daughter": "Bosses/DeimosDaughter",
    "Father": "Bosses/DeimosFather",
    "Otak": "Bosses/Otak",
    "Loid": "Bosses/Loid",
    "Hok": "NewWar/P3M2NarmerHok",
}
# 商店没有独立短词条时，按物品来源、剧情和装饰品词条核对。不在运行时截取长句。
_VENDOR_NAMES = {
    "Son": ("“儿子”", "兒子"),  # SonTokenShipDecoName
    "Fisher Hai-Luk": ("渔人海露", "漁夫 Hai-Luk"),  # FishingSoftTouchDesc
    "Old Man Suumbaat": ("老者松巴", "老者 Suumbaat"),  # CommonGemACutADesc
    "Master Teasonai": ("提松奈大师", "大師 Teasonai"),  # Tennocon2022CosplayBestPet
    "Chipper": ("切片哥", "Chipper"),  # KahlCredsDesc
    "Rude Zuud": ("粗鲁的祖德", "Rude Zuud"),  # Npcs/RudeZuud
}
_UNLOCK = {
    "Daily Tribute": ("每日献礼", "每日獻禮"),
    "Teshin's Cave": ("Teshin 的洞穴", "Teshin 的洞窟"),
}
_PREFIX = "/Lotus/Language/"
_ROW = re.compile(r"([^(),]+)(?: \(([^()]+)\))?(?:, (.+))?")


def _rank_key(name):
    return name.replace(": ", " ").casefold()


class _ShopNames(NamedTuple):
    aliases: dict
    groups: dict
    titles: dict
    quests: dict


@path_table_index("languages_en.json", "languages_zh.json", "name_en.json")
def _lookup(english, chinese, assets):
    names, groups, titles = {}, {}, {}
    for group, (name, prefix) in _GROUPS.items():
        key = _PREFIX + (name if "/" in name else "Syndicates/" + name)
        groups[group] = key
        names[group] = group
        if local := chinese.get(key):
            names[local] = group
        if not prefix:
            continue
        for n in range(1, 6):
            key_rank = f"{key.rsplit('/', 1)[0]}/{prefix}Title{n}"
            if value := english.get(key_rank):
                titles[group, _rank_key(value)] = key_rank
    names["卡尔驻军"] = "Kahl's Garrison"
    # 只接受系列任务资源。相同名字还可能是一件装饰、表情或挑战。
    quests = {}
    for path, name in assets.items():
        if path.startswith("/lotus/types/keys/") and "keychain" in path and name:
            quests.setdefault(name, []).append(path)
    return _ShopNames(names, groups, titles, {k: v[0] for k, v in quests.items() if len(v) == 1})


def _simaris(condition, lang):
    tc = lang == "tc"
    if condition == "Defeat the Glassmaker":
        return "擊敗玻璃工匠" if tc else "击败玻璃匠"
    for prefix in ("Complete ", "Unlock through "):
        if not condition.startswith(prefix):
            continue
        target = condition.removeprefix(prefix).removesuffix(" (Quest)")
        if path := _lookup().quests.get(target):
            title = term(path, "name", lang, official_en=target).text
            target = f"《{title}》"
        elif target in _UNLOCK:
            target = _UNLOCK[target][tc]
        elif target in {"Uranus Junction", "Neptune Junction", "Pluto Junction"}:
            key = _PREFIX + "Locations/" + target.replace(" ", "")
            target = language_term(key, lang, official_en=target).text
        else:
            return condition
        if prefix == "Complete ":
            return "完成" + target
        if target[:1].isascii():
            target = " " + target
        return f"透過{target}解鎖" if tc else f"通过{target}解锁"
    return condition


@dataclass(frozen=True, slots=True)
class Exchange:
    group: str
    vendor: str
    condition: str

    def organization(self, lang):
        if lang == "en":
            return self.group
        if self.group == "Kahl's Garrison":
            # Veilbreaker/KahlCampFastTravelName. The syndicate label alone is just “Garrison”.
            return "Kahl 的駐屯地" if lang == "tc" else "卡尔驻军"
        return language_term(_lookup().groups[self.group], lang, official_en=self.group).text

    def merchant(self, lang):
        if lang == "en":
            return self.vendor
        if key := _VENDOR_KEYS.get(self.vendor):
            return language_term(_PREFIX + key, lang, official_en=self.vendor).text
        if names := _VENDOR_NAMES.get(self.vendor):
            return names[lang == "tc"]
        return self.vendor

    def requirement(self, lang):
        if lang == "en" or not self.condition:
            return self.condition
        if self.group == "Cephalon Simaris":
            return _simaris(self.condition, lang)
        if self.condition == "Neutral":
            return "中立"
        if key := _lookup().titles.get((self.group, _rank_key(self.condition))):
            return language_term(key, lang, official_en=self.condition).text
        return self.condition

    def display(self, lang):
        return " · ".join(
            filter(None, (self.organization(lang), self.merchant(lang), self.requirement(lang)))
        )

    def aliases(self, lang):
        group = self.organization(lang)
        older = ()
        if self.vendor == "Rude Zuud" and lang == "zh":
            legacy = group + "粗鲁的 Zuud"
            older = (self.merchant(lang), "粗鲁的 Zuud", legacy, legacy + self.requirement(lang))
        if self.group == "Kahl's Garrison" and lang == "tc":
            legacy = "駐屯地" + self.merchant(lang)
            older = ("駐屯地", legacy, legacy + self.requirement(lang))
        return (
            *older,
            group,
            group + self.merchant(lang),
            group + self.vendor,
            group + self.vendor + self.condition,
        )


_OSTRON_VENDORS = {
    "hok": "Hok",
    "old man suumbaat": "Old Man Suumbaat",
    "teasonai": "Master Teasonai",
    "hai-luk": "Fisher Hai-Luk",
}


def _ostron_offer(key, rows, items, places):
    """Only collapse a complete four-vendor copy with a matching untagged offer."""
    match = re.fullmatch(r"(.+\S)\(([^)]+)\)", key)
    if not match or not (vendor := _OSTRON_VENDORS.get(match[2])):
        return None
    base = match[1]
    if base not in items or len(rows) != len(_OSTRON_VENDORS):
        return None
    copies = {places.get(str(row[0]), ""): row for row in rows}
    first = next(iter(copies))
    _, separator, rank = first.partition("), ")
    if (
        not separator
        or not rank
        or set(copies) != {f"Ostron ({name}), {rank}" for name in _OSTRON_VENDORS.values()}
    ):
        return None
    offer = copies[f"Ostron ({vendor}), {rank}"]
    if offer not in items[base] or any(row[1:] != offer[1:] for row in rows):
        return None
    # Changing the vendor must never drop a mission, bounty or another rank.
    keep = [r for r in items[base] if r == offer or places.get(str(r[0])) not in copies]
    if any(r not in keep and r[1:] != offer[1:] for r in items[base]):
        return None
    return base, keep


def canonical_offers(items, places, augmented):
    """Leave the input snapshot intact. Return one item graph with legacy search keys."""
    result = items.copy()
    candidates = {}
    for key, rows in items.items():
        if not rows or not key.endswith(")"):
            continue
        if pair := _ostron_offer(key, rows, items, places):
            base, offers = pair
        elif (base := augmented.get(key)) and items.get(base):
            # A few augments have a Conclave row using the plain title and
            # syndicate offers qualified by Warframe. Only combine exchanges.
            offers = [*items[base], *rows]
            if not all(exchange(places.get(str(row[0]), "")) for row in offers):
                continue
            if len({str(row[0]) for row in offers}) != len(offers):
                continue
        else:
            continue
        candidates.setdefault(base, []).append((key, offers))
    aliases = {}
    for base, options in candidates.items():
        # Two independent qualifications of the same plain title are ambiguous.
        if len(options) != 1 or options[0][0] in candidates:
            continue
        key, offers = options[0]
        result[base] = offers
        del result[key]
        aliases[base] = key
    return result, aliases


def reconcile_ranks(places, by_place, shared):
    """修正临时索引中的一条错档兑换，原始快照和另一个集团不变。"""
    # ExportSyndicates 的 FairyDustAugmentCard 在两家均需 5 级。
    # WFCD 将血色面纱的称号重复填给了新世间。只接受这组精确记录。
    old, correct, other = "New Loka, Exalted", "New Loka, Flawless", "Red Veil, Exalted"
    labels = {old, correct, other}
    if shared & labels:
        return {}
    ids = {label: str(pid) for pid, label in places.items() if label in labels}
    if ids.keys() != labels:
        return {}
    reward = ("spellbound harvest (titania)", 100)
    existing = by_place.get(ids[correct], [])
    if (
        by_place.get(ids[old]) != [reward]
        or reward not in by_place.get(ids[other], ())
        or any(key == reward[0] for key, _ in existing)
    ):
        return {}
    by_place[ids[correct]] = [*existing, reward]
    return {correct: old}


def exchange(label):
    match = _ROW.fullmatch(label)
    if match and (group := _lookup().aliases.get(match[1])):
        return Exchange(group, match[2] or "", match[3] or "")
    return None
