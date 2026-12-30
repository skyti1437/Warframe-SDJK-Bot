# -*- coding: utf-8 -*-
"""Update 45.0.3–45.0.5 Tau 词条三语正式名与可检索旧别名。

搜索兼容旧译名/旧英文名（如 Caustic Reach、霰弹枪逆转、主要·衰弱），展示统一使用正式名称。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Identity:
    path: str
    en: str
    zh: str
    tc: str
    old_en: str = ""
    aliases: tuple[str, ...] = ()

    def keywords(self) -> tuple[str, ...]:
        """分组词与属性短语用于检索提示，不作为卡面主标题。"""
        return tuple(x for x in self.aliases if x in _SUMP or x in _TAU)

    def titles(self) -> tuple[str, ...]:
        keywords = self.keywords()
        return tuple(name for name in self.names() if name not in keywords)

    def names(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(filter(None, (self.en, self.zh, self.tc, self.old_en, *self.aliases)))
        )

    def label(self, lang: str) -> str:
        return self.tc if lang == "tc" else self.en if lang == "en" else self.zh


_SUMP = ("污沼派 MOD", "合污流 MOD", "Sump Mods")
_TAU = ("Tau 伤害", "Tau 傷害", "桃源傷害", "Tau Damage")

# fmt: off
_IDENTITIES = (
    Identity("Mods/Melee/DualStat/CorrosiveRangeMeleeMod", "Caustic Span", "腐蚀剑风", "腐蝕跨度", "Caustic Reach", ("腐蚀跨度", "腐蝕劍風", *_SUMP)),
    Identity("Mods/Archwing/Melee/ArchwingEventCorrosiveMeleeDamageMeleeMod", "Caustic Severity", "腐蚀刃缘", "腐蝕酷烈", "Caustic Edge", ("腐蚀威厉", "腐蝕鋒刃", *_SUMP)),
    Identity("Mods/Rifle/DualStat/CorrosiveFireRateRifleMod", "Caustic Induction", "腐蚀扳机", "腐蝕誘發", "Caustic Trigger", ("腐蚀感应", "腐蝕扳機", *_SUMP)),
    Identity("Mods/Sentinel/Kubrow/DualStat/KubrowCorrosiveEventMeleeMod", "Caustic Bloodlust", "腐蚀狂怒", "腐蝕嗜血", "Caustic Furor", ("腐蚀嗜血", "腐蝕狂怒", *_SUMP)),
    Identity("Mods/Shotgun/DualStat/CorrosiveCritDamageShotgunMod", "Caustic Ruinate", "腐蚀破灭", "腐蝕侵毀", "Caustic Ravage", ("腐蚀毁灭", "腐蝕肆虐", *_SUMP)),
    Identity("Mods/Archwing/Rifle/ArchwingEventCorrosiveAmmoMaxRifleMod", "Caustic Barillet", "腐蚀弹链", "腐蝕彈鼓", "Caustic Ammo Chain", ("腐蚀弹鼓", "腐蝕彈鏈", *_SUMP)),
    Identity("Mods/Pistol/DualStat/CorrosiveCritChancePistolMod", "Caustic Fortuity", "腐蚀瞄具", "腐蝕機緣", "Caustic Scope", ("腐蚀巧合", "腐蝕瞄具", *_SUMP)),
    Identity("Mods/Pistol/WeaponTauDamageMod", "Sensate Shot", "感知射击", "感智射擊", aliases=_TAU),
    Identity("Mods/Melee/WeaponTauDamageMod", "Sensate Strike", "感知打击", "感智打擊", aliases=_TAU),
    Identity("Mods/Rifle/WeaponTauDamageMod", "Sensate Rounds", "感知弹壳", "感智彈頭", aliases=_TAU),
    Identity("Mods/Archwing/Melee/ArchwingWeaponTauDamageMod", "Sensate Edge", "感知边缘", "感智刀鋒", aliases=("感知刃缘", *_TAU)),
    Identity("Mods/Shotgun/WeaponTauDamageMod", "Sensate Shell", "感知弹头", "感智彈丸", aliases=_TAU),
    Identity("Mods/Archwing/Rifle/ArchwingWeaponTauDamageMod", "Sensate Barrel", "感知枪管", "感智槍管", aliases=_TAU),
    Identity("Mods/Sentinel/Kubrow/KubrowTauMod", "Sensate Claws", "感知之爪", "感智爪子", aliases=_TAU),
    Identity("cosmeticenhancers/offensive/healthregenonabilityslash", "Arcane Excision", "赋能·切除", "切除賦能", aliases=("赋能·剔除",)),
    Identity("cosmeticenhancers/offensive/shotguncrossbuff", "Shotgun Chipflip", "霰弹·逆转", "霰彈槍擲籌碼", aliases=("霰弹枪逆转",)),
    Identity("cosmeticenhancers/offensive/splitstatusprocsonstackedstatushit", "Primary Debilitate", "主要·衰变", "主要衰化", aliases=("主要·衰弱",)),
    Identity("cosmeticenhancers/utility/converthealthintoenergy", "Arcane Transposition", "赋能·转化", "調換賦能", aliases=("赋能·移位",)),
)
# fmt: on

IDENTITIES = _IDENTITIES
ARCANES = tuple(x for x in _IDENTITIES if x.path.startswith("cosmeticenhancers/"))

_MISSIONS = (
    (
        "车队",
        "Convoy",
        "車隊護送",
        "护送车队",
        "Convoy Defense",
        "convoy_defense",
        "MT_CONVOY_DEFENSE",
    ),
    ("沙暴生存", "Sandstorm Survival", "沙暴生存", "沙塵生存"),
)
_MISSION_KEYS = {name.casefold(): row for row in _MISSIONS for name in row}
_BY_PATH = {"/lotus/upgrades/" + record.path.casefold(): record for record in _IDENTITIES}
_BY_ALIAS: dict[str, Identity] = {}
for _rec in _IDENTITIES:
    for _nm in _rec.titles():
        _BY_ALIAS.setdefault(_nm.casefold(), _rec)

# 结合 45.0.4/45.0.5 实装数值的模型说明（保留霰弹·逆转重做后的 +150% / 5 秒口径）
_MODEL_HINTS = {
    "primarydamageperammoonreload": (
        "Primary Plated Round",
        "试算 · 换弹完成时按实际补入量增加基础伤害，持续 3 至 10 秒。进入灵化形态清除，电池回充不触发。",
        "Model · Base damage increases for 3–10s according to rounds loaded. Entering Incarnon clears it. Battery recharge does not trigger it.",
        "試算 · 換彈完成時依實際補入量增加基礎傷害，持續 3 至 10 秒。進入靈化形態清除，電池回充不觸發。",
    ),
    "damageogwhileinvisincreasecrit": (
        "Primary Darkshot",
        "试算 · 隐身时对超宏防护造成伤害，满级暴击几率 +300%。所有等级持续 4 秒。",
        "Model · Damage Overguard while invisible for +300% critical chance at max rank. Lasts 4s at every rank.",
        "試算 · 隱形時對超量防護造成傷害，滿級暴擊機率 +300%。所有等級持續 4 秒。",
    ),
    "shotguncrossbuff": (
        "Shotgun Chipflip",
        "试算 · 45.0.4/45.0.5 重做：满级 3 发弹丸命中弱点获得 +150% 暴击几率，命中非弱点获得 +150% 暴击伤害，持续 5 秒。",
        "Model · 45.0.4/45.0.5 rework: at max rank, 3 pellets on Weak Point grant +150% Critical Chance and Non-Weak Point hits grant +150% Critical Damage for 5s.",
        "試算 · 45.0.4/45.0.5 重做：滿級 3 發彈丸命中弱點獲得 +150% 暴擊機率，命中非弱點獲得 +150% 暴擊傷害，持續 5 秒。",
    ),
}


def mission_name(value, lang: str = "zh") -> str:
    if isinstance(value, str) and (row := _MISSION_KEYS.get(value.strip().casefold())):
        return row[{"zh": 0, "en": 1, "tc": 2}.get(lang, 0)]
    return ""


def resolve_identity(name_or_path: str) -> Identity | None:
    if not isinstance(name_or_path, str):
        return None
    key = name_or_path.strip().casefold()
    if not key:
        return None
    return _BY_PATH.get(key) or _BY_ALIAS.get(key)


def for_picker(path: str, name: str = "") -> Identity | None:
    record = _BY_PATH.get(str(path or "").strip().casefold())
    if record is not None:
        return record
    return _BY_ALIAS.get(str(name or "").strip().casefold())


def model_hint(key: str, lang: str = "zh") -> str:
    row = _MODEL_HINTS.get(str(key or "").strip().casefold())
    if not row:
        return ""
    return row[{"zh": 1, "en": 2, "tc": 3}.get(lang, 1)]


_CHIPFLIP_WFSIM = (
    "Shotgun Chipflip",
    "WFSim · 满级时，同一枪在 0.25 秒内命中同一目标，从第 3 颗起每颗记 1 次。跨枪累计 3 次后，弱点给暴击几率，非弱点给暴击伤害，各 +150%，持续 5 秒。",
    "WFSim · At R5, pellets from the third onward count once each on the same target within 0.25s of a shot's first hit. Three counts across shots grant +150% critical chance for weak points or +150% critical damage elsewhere for 5s.",
    "WFSim · 滿級時，同一槍在 0.25 秒內命中同一目標，從第 3 顆起每顆記 1 次。跨槍累計 3 次後，弱點給暴擊機率，非弱點給暴擊傷害，各 +150%，持續 5 秒。",
)


_CHIPFLIP_4504 = (
    "Shotgun Chipflip",
    "45.0.4 试算 · 满级同一次射击 3 发弹丸命中弱点，暴击几率 +150%。3 发命中非弱点，暴击伤害 +150%。各持续 5 秒，按期望直击数分别判定。",
    "45.0.4 model · At max rank, 3 weak point pellets grant +150% critical chance. 3 non-weak point pellets grant +150% critical damage. Each lasts 5s. Uses expected direct hits per shot.",
    "45.0.4 試算 · 滿級同一次射擊 3 發彈丸命中弱點，暴擊機率 +150%。3 發命中非弱點，暴擊傷害 +150%。各持續 5 秒，依預期直擊數分別判定。",
)


_MEASURED_HINTS = {
    "primarydamageperammoonreload": (
        "Primary Plated Round",
        "试算 · 按实际补入量增加基础伤害，持续 3 至 10 秒。进入灵化时默认按普通弹匣补量重算，可切换为清除。搭箭、电池回充和固定灵化补能不触发。",
        "Model · Rounds loaded add base damage for 3–10s. Entering Incarnon uses the base magazine refill by default, with a clear option. Nocking, batteries and fixed-form refills do not trigger it.",
        "試算 · 依實際補入量增加基礎傷害，持續 3 至 10 秒。進入應感時預設依普通彈匣補入量重算，可切換為清除。搭箭、電池回充和固定應感補能不觸發。",
    ),
    "overguardsteal": (
        "Secondary Fortifier",
        "试算 · 满级对超宏防护造成 8 倍伤害。增幅至多打掉剩余超宏防护，额外伤害不会穿透。",
        "Model · At max rank, deals 8× damage to Overguard. Only unboosted damage can carry over after it breaks.",
        "試算 · 滿級對超量防護造成 8 倍傷害。增幅最多打掉剩餘超量防護，額外傷害不會穿透。",
    ),
}


_MEASURED_MODS = {
    "/lotus/upgrades/mods/rifle/event/somacritchanceonhitmod": (
        "Hata-Satya",
        "试算 · 满级每次命中 +1.2% 暴击几率，上限 +500%。按命中弹丸数叠加，换弹或切换形态时清零。",
        "Model · At max rank, each pellet hit adds 1.2% critical chance, up to +500%. Reloading or changing forms resets the bonus.",
        "試算 · 滿級每次命中 +1.2% 暴擊機率，上限 +500%。依命中彈丸數疊加，換彈或切換形態時歸零。",
    ),
    "/lotus/upgrades/mods/archwing/rifle/archwingheadshotkillammoefficiencymod": (
        "Archgun Ace",
        "试算 · 满级爆头击杀后，射速与蓄力速度各约 +50%，装填速度约 +100%，持续 9 秒。重复触发刷新时间。",
        "Model · At max rank, a headshot kill grants about +50% fire and charge rate and +100% reload speed for 9s. Further kills to the head refresh it.",
        "試算 · 滿級爆頭擊殺後，射速與蓄力速度各約 +50%，裝填速度約 +100%，持續 9 秒。再次觸發刷新時間。",
    ),
}


def picker_model_hint(path, english, lang, engine):
    """Versioned engine notes belong to an exact catalog entry, separate from search text."""
    from .engine_scope import (
        CALIBRATED_FINGERPRINT,
        MEASURED_BUILDS,
        TAU_FINGERPRINT,
        WFSIM_BUILDS,
        verified_model,
    )

    if not (fingerprint := verified_model(engine)):
        return ""
    prefix = "/lotus/upgrades/cosmeticenhancers/offensive/"
    key = path.casefold().rstrip("/")
    if fingerprint in MEASURED_BUILDS and (card := _MEASURED_MODS.get(key)):
        if english.casefold() != card[0].casefold():
            return ""
        return card[{"zh": 1, "en": 2, "tc": 3}.get(lang, 1)]
    if not key.startswith(prefix):
        return ""
    asset = key[len(prefix) :]
    data = _MODEL_HINTS.get(asset)
    if fingerprint in WFSIM_BUILDS and asset == "shotguncrossbuff":
        data = _CHIPFLIP_WFSIM
    elif fingerprint == TAU_FINGERPRINT and asset == "shotguncrossbuff":
        data = _CHIPFLIP_4504
    elif asset == "shotguncrossbuff":
        # This path was reused before the rework. Do not describe it with current effects.
        return ""
    elif fingerprint in MEASURED_BUILDS:
        data = _MEASURED_HINTS.get(asset, data)
    elif asset == "primarydamageperammoonreload" and fingerprint != CALIBRATED_FINGERPRINT:
        return ""
    if not data or english.casefold() != data[0].casefold():
        return ""
    return data[{"zh": 1, "en": 2, "tc": 3}.get(lang, 1)]


def drop_identities(items: dict) -> tuple[dict[str, Identity], set[str]]:
    resolved: dict[str, Identity] = {}
    shadowed: set[str] = set()
    for record in _IDENTITIES:
        keys = [
            name.casefold()
            for name in (record.en, record.old_en)
            if name and name.casefold() in items
        ]
        if not keys:
            continue
        if len(keys) == 1:
            resolved[keys[0]] = record
            continue
        populated = [key for key in keys if items[key]]
        if len(populated) == 1:
            resolved[populated[0]] = record
            shadowed.update(key for key in keys if not items[key])
    return resolved, shadowed
