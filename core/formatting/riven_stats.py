"""紫卡词条的名称、单位和区间文本。"""

from __future__ import annotations

import re

from .. import de_worldstate, i18n, riven_analysis
from ..game_terms import language_term
from ..ui_messages import ui


def _is_melee_weapon(riven_type: str = "", group: str = "") -> bool:
    """WM 的 rivenType/group 是否为近战（含 Zaw）。"""
    from .. import riven_analysis as RA

    return RA.weapon_class(riven_type, group) == "melee"


# 紫卡词条标准 id → 游戏内英文名（英文模式用；与 parser.RIVEN_STAT_ZH 同一套 id）。
# 有 Omega 独立属性键的词条优先查官方词表。
_RIVEN_STAT_EN = {
    "gas_damage": "Gas",
    "corrosive_damage": "Corrosive",
    "viral_damage": "Viral",
    "radiation_damage": "Radiation",
    "blast_damage": "Blast",
    "magnetic_damage": "Magnetic",
    "damage_vs_orokin": "Damage vs Orokin",
    "damage_vs_scaldra": "Damage vs Scaldra",
    "damage_vs_techrot": "Damage vs Techrot",
    "weakpoint_damage": "Weak Point Damage",
    "weakpoint_crit_chance": "Weak Point Critical Chance",
    "status_damage": "Status Damage",
    "ammo_efficiency": "Ammo Efficiency",
    "reload_holstered": "Magazine Reload While Holstered",
    "melee_heavy_attack_damage": "Heavy Attack Damage",
    "melee_heavy_attack_charge": "Heavy Attack Windup Speed",
    "melee_parry_angle": "Parry Angle",
    "melee_slam_damage": "Slam Damage",
    "melee_damage": "Melee Damage",
    "damage": "Damage",
    "crit_chance": "Critical Chance",
    "crit_damage": "Critical Damage",
    "multishot": "Multishot",
    "attack_speed": "Attack Speed",
    "fire_rate": "Fire Rate",
    "status_chance": "Status Chance",
    "status_duration": "Status Duration",
    "range": "Range",
    "initial_combo": "Initial Combo",
    "combo_duration": "Combo Duration",
    "heavy_attack_efficiency": "Heavy Attack Efficiency",
    "finisher_damage": "Finisher Damage",
    "slide_crit": "Critical Chance for Slide Attack",
    "slash_damage": "Slash",
    "impact_damage": "Impact",
    "puncture_damage": "Puncture",
    "heat_damage": "Heat",
    "cold_damage": "Cold",
    "toxin_damage": "Toxin",
    "electric_damage": "Electricity",
    "damage_vs_grineer": "Damage to Grineer",
    "damage_vs_corpus": "Damage to Corpus",
    "damage_vs_infested": "Damage to Infested",
    "magazine_capacity": "Magazine Capacity",
    "ammo_max": "Ammo Maximum",
    "projectile_speed": "Projectile Speed",
    "punch_through": "Punch Through",
    "reload_speed": "Reload Speed",
    "recoil": "Weapon Recoil",
    "zoom": "Zoom",
    "extra_combo_count": "Additional Combo Count Chance",
    "combo_gain_chance": "Chance to Gain Combo Count",
}


def _riven_stat_sid(url_name: str, riven_type: str = "", group: str = "") -> str:
    """拍卖词条 url_name → 标准词条 id（合并名按武器类别消歧射速 / 攻速）。"""
    from ..parser import RIVEN_URL_COMPAT

    to_canon = {v: k for k, v in RIVEN_URL_COMPAT.items()}
    canon = to_canon.get(url_name, url_name)
    if canon == "fire_rate" and _is_melee_weapon(riven_type, group):
        canon = "attack_speed"
    return canon


def _riven_stat_en(sid: str, fallback: str = "", riven_type: str = "", group: str = "") -> str:
    """标准词条 id → 独立英文属性名；未知词条保留来源标识。"""
    from ..parser import RIVEN_STAT_OMEGA_EN

    if sid == "melee_damage" and fallback == "base_damage_/_melee_damage":
        # WM 合并 slug：枪械是 Damage，近战是 Melee Damage
        return "Melee Damage" if _is_melee_weapon(riven_type, group) else "Damage"
    if key := RIVEN_STAT_OMEGA_EN.get(sid):
        if name := de_worldstate.text_cn(f"/Lotus/Language/Omega/VerboseTrait_{key}"):
            return name
    return _RIVEN_STAT_EN.get(sid, fallback or sid)


_RIVEN_STAT_TC_KEYS: dict[str, tuple[str, dict[str, str] | None]] = {
    "damage": ("/Lotus/Language/Labels/WEAPON_DAMAGE_AMOUNT", None),
    "base_damage": ("/Lotus/Language/Labels/WEAPON_DAMAGE_AMOUNT", None),
    "melee_damage": ("/Lotus/Language/Labels/WEAPON_MELEE_DAMAGE", None),
    "crit_chance": ("/Lotus/Language/Labels/WEAPON_CRIT_CHANCE", None),
    "crit_damage": ("/Lotus/Language/Labels/WEAPON_CRIT_DAMAGE", None),
    "multishot": ("/Lotus/Language/Labels/WEAPON_FIRE_ITERATIONS", None),
    "attack_speed": ("/Lotus/Language/Labels/WEAPON_MELEE_FIRE_RATE", None),
    "fire_rate": ("/Lotus/Language/Labels/WEAPON_FIRE_RATE", None),
    "status_chance": ("/Lotus/Language/Labels/WEAPON_PROC_CHANCE", None),
    "status_duration": ("/Lotus/Language/Labels/WEAPON_PROC_TIME", None),
    "status_damage": ("/Lotus/Language/Labels/WEAPON_PROC_DAMAGE", None),
    "range": ("/Lotus/Language/Labels/WEAPON_RANGE", None),
    "initial_combo": ("/Lotus/Language/Upgrades/ComboInitialBonusModDesc", {"val": ""}),
    "combo_duration": ("/Lotus/Language/Labels/AVATAR_COMBO_DURATION", None),
    "heavy_attack_efficiency": ("/Lotus/Language/Labels/AVATAR_COMBO_EFFICIENCY", None),
    "melee_heavy_attack_damage": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMeleeHeavyAttackDamageMod",
        None,
    ),
    "melee_heavy_attack_charge": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMeleeHeavyAttackChargeMod",
        None,
    ),
    "melee_parry_angle": ("/Lotus/Language/Labels/WEAPON_PARRY_ANGLE", None),
    "melee_slam_damage": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMeleeSlamDamageMod",
        None,
    ),
    "finisher_damage": ("/Lotus/Language/Labels/WEAPON_MELEE_FINISHER_DAMAGE", None),
    "slide_crit": ("/Lotus/Language/Upgrades/SlideAttackCritChanceModDesc", {"STAT1": ""}),
    "slash_damage": ("/Lotus/Language/Game/DT_SLASH_NoIcon", None),
    "impact_damage": ("/Lotus/Language/Game/DT_IMPACT_NoIcon", None),
    "puncture_damage": ("/Lotus/Language/Game/DT_PUNCTURE_NoIcon", None),
    "heat_damage": ("/Lotus/Language/Game/DT_FIRE_NoIcon", None),
    "cold_damage": ("/Lotus/Language/Game/DT_FREEZE_NoIcon", None),
    "toxin_damage": ("/Lotus/Language/Game/DT_POISON_NoIcon", None),
    "electric_damage": ("/Lotus/Language/Game/DT_ELECTRICITY_NoIcon", None),
    "gas_damage": ("/Lotus/Language/Game/DT_GAS_NoIcon", None),
    "corrosive_damage": ("/Lotus/Language/Game/DT_CORROSIVE_NoIcon", None),
    "viral_damage": ("/Lotus/Language/Game/DT_VIRAL_NoIcon", None),
    "radiation_damage": ("/Lotus/Language/Game/DT_RADIATION_NoIcon", None),
    "blast_damage": ("/Lotus/Language/Game/DT_EXPLOSION_NoIcon", None),
    "magnetic_damage": ("/Lotus/Language/Game/DT_MAGNETIC_NoIcon", None),
    "damage_vs_grineer": ("/Lotus/Language/Upgrades/DamageTo_Grineer", None),
    "damage_vs_corpus": ("/Lotus/Language/Upgrades/DamageTo_Corpus", None),
    "damage_vs_infested": (
        "/Lotus/Language/Upgrades/WeaponFactionDamageInfestedDesc",
        {"val": ""},
    ),
    "damage_vs_orokin": ("/Lotus/Language/Omega/VerboseTrait_WeaponFactionDamageOrokin", None),
    "damage_vs_scaldra": ("/Lotus/Language/Omega/VerboseTrait_WeaponFactionDamageScaldra", None),
    "damage_vs_techrot": ("/Lotus/Language/Omega/VerboseTrait_WeaponFactionDamageTechrot", None),
    "weakpoint_damage": ("/Lotus/Language/Labels/WEAPON_WEAKPOINT_MULTIPLIER", None),
    "weakpoint_crit_chance": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponWeakpointCriticalChance",
        None,
    ),
    "ammo_efficiency": ("/Lotus/Language/Labels/WEAPON_AMMO_CONSUME_RATE", None),
    "reload_holstered": (
        "/Lotus/Language/Omega/VerboseTrait_WeaponMagazineReloadHolstered",
        None,
    ),
    "magazine_capacity": ("/Lotus/Language/Labels/WEAPON_CLIP_MAX", None),
    "ammo_max": ("/Lotus/Language/Labels/WEAPON_AMMO_MAX", None),
    "projectile_speed": ("/Lotus/Language/Upgrades/WeaponProjectileSpeedModDesc", {"val": ""}),
    "punch_through": ("/Lotus/Language/Labels/WEAPON_PUNCTURE_DEPTH", None),
    "reload_speed": ("/Lotus/Language/Labels/WEAPON_RELOAD_SPEED", None),
    "recoil": ("/Lotus/Language/Labels/WEAPON_RECOIL", None),
    "zoom": ("/Lotus/Language/Labels/WEAPON_ZOOM", None),
    "extra_combo_count": ("/Lotus/Language/Upgrades/ComboPointsGainOnHitMod", {"val": ""}),
    "combo_gain_chance": ("/Lotus/Language/Upgrades/ComboPointsMissOnHitMod", {"val": ""}),
}


def _tc_riven_stat_name(
    canon: str, riven_type: str = "", group: str = "", *, locale=None, missing=None
) -> str:
    """按规范词条 ID 从官方繁中键表取词条显示名。"""
    from ..parser import RIVEN_STAT_OMEGA_EN, RIVEN_STAT_TC

    lookup_id = canon
    if canon == "melee_damage" and not _is_melee_weapon(riven_type, group):
        lookup_id = "damage"
    view = i18n.locale_view(locale)
    if view and view.pack_id == "riven-tc" and lookup_id in RIVEN_STAT_TC:
        return RIVEN_STAT_TC[lookup_id]
    if spec := _RIVEN_STAT_TC_KEYS.get(lookup_id):
        key, params = spec
        val = language_term(key, locale, parameters=params)
        if val.resolved_locale:
            text = re.sub(r"\s+", " ", val.text.replace("%", " ")).strip()
            if text:
                return text
    if omega := RIVEN_STAT_OMEGA_EN.get(lookup_id):
        val = language_term(f"/Lotus/Language/Omega/VerboseTrait_{omega}", locale)
        if val.resolved_locale:
            return val.text
    return ui("term.missing", locale) if missing is None else missing


def _riven_stat_cn(url_name: str, riven_type: str = "", group: str = "") -> str:
    """拍卖词条 url_name -> 中文名（合并名/标准名都处理）。

    ⚠️ WM 把**射速**和**攻速**合成同一个 slug `fire_rate_/_attack_speed`
    （官网中文也写成「射速/攻击速度」），光看 slug 分不出近战还是枪械，
    必须用武器类别消歧：近战 → 攻速，其余 → 射速。
    2026-09-14 玩家报障：「翁（Okina，匕首）紫卡里怎么会有射速」。
    """
    from ..parser import RIVEN_STAT_ZH

    canon = _riven_stat_sid(url_name, riven_type, group)
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(canon, riven_type, group)
    if i18n.is_en():
        return _riven_stat_en(canon, url_name, riven_type, group)
    return RIVEN_STAT_ZH.get(canon, url_name.replace("_", " "))


def _range_txt(RA, sid: str, lo: float, hi: float) -> str:
    """区间「96.2~117.6%」：单位只写一次（在上限后面）。"""
    a, b = RA.fmt_value(sid, lo), RA.fmt_value(sid, hi)
    unit = b[len(b.rstrip("%ms")) :]
    if unit and a.endswith(unit):
        a = a[: -len(unit)]
    return f"{a}~{b}"


def _riven_range_text(RA, sid: str, lo: float, hi: float, *, negative: bool) -> str:
    """一条词条的卡面区间文本（符号 + 单位只写一次）。

    · **派系伤害**（对 G/C/I/O/S/T）按**乘数**显示（基值 45% ⇒ ×1.45~1.56）；
    · 反转词条（后坐力，`RA.INVERTED_STATS`）的卡面符号与收益方向相反 ——
      负面表里写「+」（+95% 后坐力才是负面）；
    · 其余按 `_range_txt` 的既有写法（单位只写在上限后面）。
    """
    # 百分数保留一位小数，避免四列表格最宽的格子折行。派系乘数保留两位。
    if not sid.startswith("damage_vs_"):
        lo, hi = round(lo + 1e-9, 1), round(hi + 1e-9, 1)
    if sid.startswith("damage_vs_"):
        # 负面派系词条会降低伤害，乘数小于 1。
        if negative:
            return f"×{1 - hi / 100:.2f}~{1 - lo / 100:.2f}"
        return f"×{1 + lo / 100:.2f}~{1 + hi / 100:.2f}"
    # 卡面符号：正面「+」、负面「−」；反转词条（后坐力）反过来 —— 正面是「−后坐力」、负面是「+后坐力」
    plus = (not negative) != bool(RA.is_inverted(sid))
    if plus:
        return "+" + _range_txt(RA, sid, lo, hi)
    # 负号区间两头都带符号、绝对值大的在前（「−89.1~−72.9%」），避免读成「−89.1 到 +72.9」
    a, b = _range_txt(RA, sid, hi, lo).split("~", 1)
    return f"−{a}~−{b}"


def _stat_name(sid: str, cls: str = "") -> str:
    """标准词条 id → 展示名（中文取 RIVEN_STAT_ZH，英文取游戏内英文名）。

    cls 为基值列名（rifle / melee …）：英文卡面上基伤枪械写 Damage、近战写 Melee Damage。
    """
    from ..parser import RIVEN_STAT_ZH

    sid = riven_analysis.stat_id_for_class(sid, cls)
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(sid, cls)
    if sid == "melee_damage" and cls:
        if i18n.is_en():
            return "Melee Damage" if cls == "melee" else "Damage"
        return "近战伤害" if cls == "melee" else "基伤"
    if i18n.is_en():
        if sid in {"fire_rate", "attack_speed"}:
            return _RIVEN_STAT_EN[sid]
        return _riven_stat_en(sid, sid)
    return RIVEN_STAT_ZH.get(sid, sid)
