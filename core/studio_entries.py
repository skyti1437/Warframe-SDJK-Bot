"""Descriptive picker labels for catalog records without an individual game name.

These are presentation hints, never item identities. See docs/引擎译名核对.md.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    kind: str
    zh: str
    tc: str
    en: str
    search: str = ""
    family: str = ""

    def label(self, lang):
        return {"tc": self.tc, "en": self.en}.get(lang, self.zh)

    def project(self, path):
        return {
            "id": path.rsplit("/", 1)[-1],
            "kind": self.kind,
            "family": self.family or self.kind,
            "advanced": self.kind in {"base", "unknown", "placeholder"},
        }

    def aliases(self, original, title):
        # Keep aliases out of the caption. The visible title is already indexed.
        return " ".join(
            dict.fromkeys(
                v for v in (original, self.zh, self.tc, self.en, self.search) if v and v != title
            )
        )


def _targets():
    entries = {
        "InfestedLich/Base/InfestedLichBaseAvatar": Entry(
            "base",
            "终幕者 · 未指定成员",
            "勾瘩體 · 未指定成員",
            "Coda · Unspecified member",
            "科技细胞终幕者 技改細胞勾瘩體 Technocyte Coda",
        ),
        "Corpus/Spaceman/ModularSpacemanAvatar": Entry(
            "base",
            "Corpus · 模块化单位",
            "Corpus · 模組化單位",
            "Corpus · Modular unit",
            "Comba Scrambus 驱逐员 扰敌员",
        ),
        "Sentients/Carriers/SentientCarrierAvatar": Entry(
            "placeholder",
            "Sentient · Carrier",
            "Sentient · Carrier",
            "Sentient · Carrier",
        ),
        "Grineer/DeathSquad/Avatars/DeathSquadSentinelAvatar": Entry(
            "mission",
            "Grustrag 三霸 · 随行守护",
            "Grustrag 三霸 · 隨行守護",
            "Grustrag Three · Sentinel",
            "Carabus",
        ),
        "Quests/PriestQuest/EmotionSpecterAvatar": Entry(
            "story",
            "Rell · 情感具化",
            "Rell · 具象體",
            "Rell · Emotion manifestation",
            "Harrow 的枷锁 Harrow 的枷鎖 Chains of Harrow",
        ),
        "Quests/PriestQuest/RellSpecterAvatarB": Entry(
            "story",
            "Rell · 幽影 B",
            "Rell · 幽影 B",
            "Rell · Specter B",
            "Harrow 的枷锁 Harrow 的枷鎖 Chains of Harrow",
        ),
        "Quests/WraithQuest/GroundEnemies/CorpusM3PlasmaAvatarB": Entry(
            "story",
            "风暴的呼唤 · Corpus 船员",
            "暴風號的召喚 · Corpus 船員",
            "Call of the Tempestarii · Corpus Crewman",
        ),
        "Shadowgrapher/ShadowEnemies/ShadowRoyalJesterAvatar": Entry(
            "mission",
            "Follie 的狩猎 · 小丑",
            "Follie 的狩獵 · 小丑",
            "Follie's Hunt · Jester",
            "绘影者 摹影者 Ink Jester",
        ),
        "Shadowgrapher/ShadowEnemies/ShadowSlowBombBipedAvatar": Entry(
            "mission",
            "Follie 的狩猎 · 恐鸟",
            "Follie 的狩獵 · 恐鳥",
            "Follie's Hunt · MOA",
            "绘影者 摹影者 Ink Mutalist MOA",
        ),
        "Duviri/Turrets/DuviriAutoTurretAvatar": Entry(
            "mission",
            "双衍王境 · 自动炮台",
            "渡域 · 自動炮塔",
            "Duviri · Auto turret",
        ),
    }
    # /InfestedBand/*Name keeps the Latin member names in all three locales.
    # The matching glyph titles and generated adversary names are different.
    for token, name in (
        ("DJRom", "Dj RoM"),
        ("Drillbit", "Drillbit"),
        ("HardDrive", "Harddrive"),
        ("Packet", "Packet"),
        ("Zeke", "Zeke"),
    ):
        slug = f"InfestedLich{token}Avatar"
        keywords = "科技细胞终幕者 技改細胞勾瘩體 Technocyte Coda"
        entries[f"InfestedLich/{token}/{slug}"] = Entry(
            "adversary",
            f"终幕者 · {name}",
            f"勾瘩體 · {name}",
            f"Coda · {name}",
            keywords,
            family="coda",
        )
        entries[f"Tau/CoH/CoH{slug}"] = Entry(
            "challenge",
            f"终幕者 · {name}（沉沦之地）",
            f"勾瘩體 · {name}（墮落淵獄）",
            f"Coda · {name} (Descendia)",
            keywords,
            family="coda",
        )
    for suffix, zh, tc, en in (
        ("", "常规", "一般", "Standard"),
        ("Ascension", "扬升", "爬升", "Ascension"),
        ("Clone", "分身", "分身", "Clone"),
        ("Thrall", "随从", "隨從", "Thrall"),
    ):
        entries[f"Corpus/Lawyers/Pets/LawyerDogPet{suffix}Avatar"] = Entry(
            "mission" if suffix == "Ascension" else "adversary",
            f"姐妹猎犬 · {zh}",
            f"姊妹獵犬 · {tc}",
            f"Sister's Hound · {en}",
            "帕尔沃斯的姐妹们 Parvos 的姊妹 Sisters of Parvos",
            family="hound",
        )
    return {"/Lotus/Types/Enemies/" + key: value for key, value in entries.items()}


_ENTRIES = {
    "targets": _targets(),
    "weapons": {
        "/Lotus/Weapons/Grineer/Melee/GrnMiniSaw/GrnMiniSawMeleeWeapon": Entry(
            "unknown",
            "Grineer · 近战锯",
            "Grineer · 近戰鋸",
            "Grineer · Melee saw",
        ),
    },
    "items": {
        "/Lotus/Upgrades/Mods/Railjack/Gunnery/GunnerSideWeaponDamage": Entry(
            "unknown",
            "航道星舰 · 侧炮伤害",
            "銳捷號 · 側砲傷害",
            "Railjack · Side turret damage",
            "九重天",
        ),
        "/Lotus/Upgrades/Mods/Sentinel/Kubrow/BeastWeapon/KubrowBaseConversionMod": Entry(
            "base",
            "兽爪 · 元素转换",
            "野獸爪 · 元素轉換",
            "Beast claws · Elemental conversion",
        ),
    },
}


def identify(group, row):
    """Only annotate an exact path with the reviewed raw fallback, before stripping [PH]."""
    path = row["path"]
    entry = _ENTRIES[group].get(path)
    if entry is None:
        return None
    raw = "[PH] Carrier" if entry.kind == "placeholder" else path.rsplit("/", 1)[-1]
    if row.get("nameEn") != raw or (row.get("nameZh") or raw) != raw:
        return None
    return entry
