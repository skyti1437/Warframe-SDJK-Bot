"""离线数据审计的参考模型。与识卡共用配装解析及面板函数。"""

from __future__ import annotations

from core.damage_calc import (
    ALT_FORM_KINDS,
    BOW_CLASS_UNIQUE,
    COMBO_STEP,
    DEFAULT_BASE_ARMOR,
    FACTION_ZH,
    FIRE_SECONDS_DEFAULT,
    SEG_ZH,
    TYPE_ZH,
    _SKIP_TYPES,
    _after_armor,
    _apply_panel_overrides,
    _hit_from_damage,
    _load,
    _DATA,
    _load_incarnon_forms,
    _loadout_cycle_stats,
    _seg_name,
    _ty,
    _weapon_attacks_rec,
    _zh_or_name,
    apply_static_loadout_bonuses,
    arcane_level_effects,
    attack_rate_label,
    combo_multiplier,
    compose_elements,
    defense_labels,
    faction_label,
    modded_crit_multiplier,
    overguard_multiplier,
    resolve_stance,
    selected_form,
    target_shield_override,
)
import copy
import json
import math
import re
from typing import Optional
from core import damage_calc, i18n
from core.game_terms import game_label
from core.ui_messages import ui

VIRAL_BASE, VIRAL_STEP = 1.0, 0.25  # 病毒：对血 +100% / 每层 +25%
MAGNETIC_BASE, MAGNETIC_STEP = 1.0, 0.25  # 磁力：对盾/超宏 同上
CORROSIVE_BASE, CORROSIVE_STEP = 0.26, 0.06  # 腐蚀：剥甲 26% / 每层 +6%（满 −80%）


# ---------------------------------------------------------------------------
# 敌人血量/护盾缩放（wiki「Enemy Level Scaling」；护甲见下面 armor_multiplier）
# 结构同护甲：f1（等级差<70）/ f2（>80），70-80 之间 smoothstep
# ---------------------------------------------------------------------------
HEALTH_SCALE = {  # (系数1, 指数1, 系数2, 指数2)
    "Grineer": (0.015, 2.12, 24 * 5**0.5 / 5, 0.72),
    "Corpus": (0.015, 2.12, 30 * 5**0.5 / 5, 0.55),
    "Infested": (0.0225, 2.12, 36 * 5**0.5 / 5, 0.72),
    "Orokin": (0.015, 2.10, 24 * 5**0.5 / 5, 0.685),
    "_default": (0.015, 2.00, 24 * 5**0.5 / 5, 0.5),
}


SHIELD_SCALE = {
    "Corpus": (0.02, 1.76, 2.0, 0.76),
    "Orokin": (0.02, 1.75, 2.0, 0.75),
    "Grineer": (0.02, 1.75, 1.6, 0.75),
    "_default": (0.02, 1.75, 1.6, 0.75),
}


def _scale_two(x: float, d: float, c1: float, e1: float, c2: float, e2: float) -> float:
    f1 = 1 + c1 * d**e1
    if d <= 70:
        return f1
    f2 = 1 + c2 * d**e2
    if d >= 80:
        return f2
    t = (d - 70) / 10.0
    s = 3 * t * t - 2 * t**3
    return f1 * (1 - s) + f2 * s


def health_multiplier(faction: str, level: int, base_level: int = 1) -> float:
    c = HEALTH_SCALE.get(faction, HEALTH_SCALE["_default"])
    return _scale_two(level, max(0, level - base_level), *c)


def shield_multiplier(faction: str, level: int, base_level: int = 1) -> float:
    c = SHIELD_SCALE.get(faction, SHIELD_SCALE["_default"])
    return _scale_two(level, max(0, level - base_level), *c)


def enemy_miss_line(name: str, faction: Optional[str], enemy: Optional[dict] = None) -> str:
    """「对 XXX」认不出敌人时的卡面提示：按默认派系计，并列出常用敌人表里可用的名字。"""
    names = [_zh_or_name(e) for e in _load()["enemies"].values()]
    if enemy:  # 后面的词另外认出了敌人（如「对 Elite Lancer」→ Lancer）
        how = ui("damage.enemy_miss_line.ignored_calculated_using", value_1=_zh_or_name(enemy))
    else:
        how = ui(
            "damage.enemy_miss_line.calculated_as_an_unspecified_enemy",
            value_1=(faction_label(faction) or ui("damage.target.default_faction")),
        )
    return ui(
        "damage.enemy_miss_line.is_in_common_enemy_list_available",
        name=name,
        how=how,
        value_3=ui("common.list_separator").join((n for n in names if n)),
    )


# DoT（持续伤害）系数：每秒伤害 = 系数 × MOD 后的基础伤害（wiki「Status Effect」）
# ⚠️ 这里只放**每秒型** DoT；爆炸（blast）是「1.5s 后一次性 30%」，不进这张表，
#    只在异常稳态模型（STATUS_TABLE 里带 instant 标记）里结算
DOT_RATIO = {"slash": 0.35, "heat": 0.5, "electricity": 0.5, "toxin": 0.5, "gas": 0.5}


DOT_BYPASS_ARMOR = {"slash"}  # 切割流血无视护甲


DOT_BYPASS_SHIELD = {"toxin"}  # 毒素无视护盾


DOT_SECONDS = 6  # 表中均为「每秒 × 6 秒」


# 电 / 毒气 DoT 的「落点」层（2026-10-10 第四批）：wiki Enemy_Body_Parts §Notes 把「Electricity
# and Gas status procs」列进「always defaulting to the 1x multiplier, unaffected by acuity-like
# bonuses but affected by deadhead-like bonuses」；wiki Status_Effect §DoT Damage Scaling：
# 初始命中的「Body part multipliers」「Critical Hits」会带进其 DoT ⇒ **种子仍吃命中部位的整条头部
# 倍率（与其它 DoT 同）**，
# 电/毒气的 tick 另外落在头上时再乘「1x 基数 × 爆头加成括号」。⇒ 无爆头加成时与其它 DoT 一样，
# 有加成时电/毒气多乘一次 (1+Σ加成)。暴击爆头只在种子里（与其它 DoT 同），落点层不含暴击。
DOT_HEAD_LANDING = frozenset(("electricity", "gas"))


# 人形头部倍率（wiki Enemy_Body_Parts 各派系头部「3.0x」、Critical_Hit「The Headshot Multiplier
# is 3.0x in almost all cases」）。2026-10-09 B2 由 2.0 改 3.0。
HEADSHOT_BASE = 3.0


# 2026-10-10：「未分类」不再用数值 2 当哨兵 —— enemies.json 的 head_mul 为 null 才是未分类
# （按人形计）；head_none=true = 没有头部（爆头不成立）；出处见各条 head_src，
# 生成脚本 scripts/build_enemies.py（HEAD_* 表）。
# 卡面来源写 wiki 页面标题（空格写法，与下划线 URL 同一页）：下划线会让 QQ Markdown 整卡退回纯文字
HEADSHOT_SOURCE = "人形头部 ×3（wiki Enemy Body Parts / Critical Hit）"


HEADSHOT_SOURCE_EN = "Humanoid head ×3 (wiki Enemy Body Parts / Critical Hit)"


# 暴击爆头（wiki Critical_Hit §Critical Headshots / Enemy_Body_Parts §Critical Headshots）：
# 头部暴击时暴伤 ×2 进分级公式 —— wiki Critical_Hit 原式
#   Headshot Multi × (1 + Critical Tier × (2 × Total Critical Damage Multiplier − 1))
# 敌人头部 ×1 / ×1.5 仍算爆头、可暴击爆头（按逐敌 * 标记 / 派系默认）；只有
# **武器**默认 1x 头部倍率的形态不吃（wiki：「If a weapon defaults to a 1x headshot multiplier it will
# not benefit from the critical bonus」）。派系默认（逐敌例外写在 head_crit）：
#   可触发：Grineer（含 Corrupted/Narmer/Anarchs 变体）、Scaldra、多数 Infested 与 Sentient
#   不可：Corpus 人形与地面单位（飞行单位 Osprey 类可，见 head_crit）、多数 Murmur、多数 Techrot
HEADCRIT_FACTIONS = frozenset(
    (
        "Grineer",
        "Kuva Grineer",
        "Orokin",
        "Narmer",
        "Anarchs",
        "Scaldra",
        "Infested",
        "Infested Deimos",
        "Sentient",
    )
)


NO_HEADCRIT_FACTIONS = frozenset(("Corpus", "Corpus Amalgam", "The Murmur", "Techrot"))


# 武器自带爆头加成（wiki Enemy_Body_Parts §Headshot Multiplier Bonuses）：uniqueName → (加成小数, 是否独立乘算)。
# 只有 Cernos Prime 是独立乘区（wiki「Unique +50% Damage Multiplier bonus on headshots,
# multiplicative with other Headshot Multiplier bonuses」），其余并进同一加法括号（同页
# 「stack their effects additively」）。
WEAPON_INNATE_HEADSHOT = {
    "/Lotus/Weapons/Tenno/Bows/PrimeCernos/PrimeCernos": (0.5, True),
    "/Lotus/Weapons/Grineer/LongGuns/GrnKuvaLichRifle/GrnKuvaLichRifleWeapon": (0.5, False),
    "/Lotus/Weapons/Infested/LongGuns/InfestedRifle": (0.2, False),  # Synapse
    "/Lotus/Weapons/Infested/InfestedLich/LongGuns/CodaSynapse": (0.2, False),
}


# 武器自带「头部倍率覆盖」（2026-10-10 第三批）：小写 uniqueName → {形态: (倍率, 出处)}。
# 语义：该形态打到头部时**用武器的倍率替换敌人头部倍率**；
# 仍算爆头 ⇒ Deadhead 类「爆头倍率加成」照乘；弱点伤害（Acuity）不吃；头部倍率 ≤ 1 ⇒ 无暴击爆头。
# wiki Enemy_Body_Parts §Notes 原文：「Certain weapons do not have bonus damage on headshots,
# always defaulting to the 1x multiplier, unaffected by acuity-like bonuses but affected by
# deadhead-like bonuses」。形态键：default=默认形态（不写形态关键词）/ incarnon=灵化 /
# alt_fire=副开火 / semi_auto=半自动 —— **只在对应形态生效**（wiki 原文按形态写，不跨形态推断）。
# 现收条目都在 wiki §Notes 名单或武器页原文里。名单里未收的：Catchmoon、Lizzie（我方库无）；
# Corufell 射弹、Nepheri 火球、Stropha 射击、Tenet Agendus 能量盘、Argo & Vel 重击飞盾 —— 1x 只在
# 近战武器的某一段攻击上，这张表按形态整体替换、没有段级头部倍率，收进来会错改整把武器。
_HS1_LIST = "wiki Enemy Body Parts §Notes「always defaulting to the 1x multiplier」"


_HS1_PARIS = "wiki Paris Incarnon Genesis「has a headshot multiplier of 1x」"


_HS1_LEX = "wiki Lex Incarnon Genesis「has a headshot multiplier of 1x」"


WEAPON_HEADSHOT_OVERRIDE: dict = {
    # 默认形态
    "/lotus/weapons/corpus/longguns/crpshotgun/crpshotgun": {  # Arca Plasmor
        "default": (
            1.0,
            "wiki Arca Plasmor「Has a headshot multiplier of 1x」",
        ),
    },
    "/lotus/weapons/corpus/boardexec/primary/crpbearcaplasmor/crpbearcaplasmor": {
        "default": (  # Tenet Arca Plasmor
            1.0,
            "wiki Tenet Arca Plasmor「Has a headshot multiplier of 1x」",
        ),
    },
    "/lotus/weapons/tenno/longguns/tnolotuspodshotgun/tnolotuspodshotgun": {  # Steflos
        "default": (1.0, _HS1_LIST + "（Steflos）"),
    },
    "/lotus/weapons/tenno/longguns/gyrerifle/gyrerifleweapon": {  # Alternox 主开火
        "default": (
            1.0,
            "wiki Alternox「All firing modes have a headshot multiplier of 1x」/ "
            + _HS1_LIST
            + "（primary fire）",
        ),
    },
    "/lotus/weapons/tenno/longguns/primealternox/primealternoxweapon": {  # Alternox Prime
        "default": (
            1.0,
            "wiki Alternox Prime「All firing modes have a headshot multiplier of 1x」",
        ),
    },
    # 2026-10-26 补（wiki §Notes 名单逐项）
    "/lotus/weapons/clantech/chemical/flamethrower": {  # Ignis
        "default": (1.0, _HS1_LIST + "（Ignis）"),
    },
    "/lotus/weapons/clantech/chemical/flamethrowerwraith": {  # Ignis Wraith
        "default": (1.0, _HS1_LIST + "（Ignis Wraith）"),
    },
    "/lotus/weapons/corpus/pistols/crpsentamalgpistol/crpsentamalgpistol": {  # Cyanex 主开火
        "default": (1.0, _HS1_LIST + "（Cyanex, Primary Fire）"),
    },
    # 灵化形态（Genesis 页原文）
    "/lotus/weapons/tenno/bows/huntingbow": {  # Paris
        "incarnon": (1.0, _HS1_PARIS),
    },
    "/lotus/weapons/tenno/bows/primehuntingbow": {  # Paris Prime
        "incarnon": (1.0, _HS1_PARIS),
    },
    "/lotus/weapons/mk1series/mk1paris": {  # MK1-Paris
        "incarnon": (1.0, _HS1_PARIS),
    },
    "/lotus/weapons/tenno/bows/stalkerbow": {  # Dread
        "incarnon": (
            1.0,
            "wiki Dread Incarnon Genesis「has a headshot multiplier of 1x」",
        ),
    },
    "/lotus/weapons/tenno/pistol/heavypistol": {  # Lex
        "incarnon": (1.0, _HS1_LEX),
    },
    "/lotus/weapons/tenno/pistols/primelex/primelex": {  # Lex Prime
        "incarnon": (1.0, _HS1_LEX),
    },
    # 副开火 / 半自动
    "/lotus/weapons/tenno/pistols/tnjetturbine/tnjetturbinepistolweapon": {  # Athodai
        "alt_fire": (1.0, _HS1_LIST + "（Athodai's Alternate Fire）"),
    },
    "/lotus/weapons/tenno/pistols/primeathodai/primeathodaipistolweapon": {  # Athodai Prime
        "alt_fire": (
            1.0,
            _HS1_LIST + "（Athodai Prime's Alternate Fire）",
        ),
    },
    "/lotus/weapons/tenno/longguns/tnwisprifle/tnwisprifle": {  # Fulmin
        "semi_auto": (
            1.0,
            "wiki Fulmin 半自动「Has a headshot multiplier of 1x」",
        ),
    },
    "/lotus/weapons/tenno/longguns/primefulmin/primefulmin": {  # Fulmin Prime
        "semi_auto": (
            1.0,
            "wiki Fulmin Prime 半自动「Has a headshot multiplier of 1x」",
        ),
    },
    # 蓄力（2026-10-10 第四批：Nataruk 默认 = 快速射击，完美射击改走「蓄力」形态）
    "/lotus/weapons/tenno/bows/omicrus/omicrusplayerwep": {  # Nataruk
        "charged": (
            1.0,
            "wiki Nataruk「Charged and Perfect Shots have a headshot multiplier of 1x」/ "
            + _HS1_LIST
            + "（Nataruk's charged and perfect shots）",
        ),
    },
}


CORROSIVE_MAX = 0.80


HEAT_STRIP = 0.50  # 火剥甲：−50% 护甲


# ---------------------------------------------------------------------------
# 公式
# ---------------------------------------------------------------------------
def armor_multiplier(level: int, base_level: int = 1) -> float:
    """敌人护甲随等级的乘数（U36 后公式，70-80 之间 smoothstep 过渡）。"""
    d = max(0, level - base_level)
    f1 = 1 + 0.005 * d**1.75
    if d <= 70:
        return f1
    f2 = 1 + 0.4 * d**0.75
    if d >= 80:
        return f2
    t = (d - 70) / 10.0
    s = 3 * t * t - 2 * t**3
    return f1 * (1 - s) + f2 * s


def current_armor(level: int, base_armor: float, base_level: int = 1) -> float:
    """当前护甲：上限 2700（90% 减免）、下限 200。"""
    ar = base_armor * armor_multiplier(level, base_level)
    return min(max(ar, 200.0), 2700.0)


def damage_reduction(armor: float) -> float:
    """**敌人**护甲减伤 = 90% × √(护甲/2700)（wiki《Armor》Enemy Damage Reduction）。

    ⚠️ 2026-09-16 修：原实现误用了 Tenno 公式 `护甲/(护甲+300)`（那是玩家护甲）。
    两者差得很远 —— 护甲 2033 时：敌人 **78.1%** vs Tenno 87.1%，
    即旧版把对敌伤害少报了约 40%。护甲 200（下限）→ 24.5%，2700（上限）→ 90%。
    """
    if armor <= 0:
        return 0.0
    return min(0.90 * math.sqrt(armor / 2700.0), 0.90)


def _corrosive_strip(stacks: float) -> float:
    if stacks < 1:
        return 0.0
    return min(CORROSIVE_BASE + CORROSIVE_STEP * (stacks - 1), CORROSIVE_MAX)


def crit_expectation(cc: float, cm: float) -> float:
    """平均暴击倍率 = 1 + 总暴击率 × (总暴伤 − 1)。

    wiki「Critical Hit → Average Damage」给的就是这一条，**对超过 100% 的
    「大暴击/超暴击」同样成立**：第 k 段暴击的倍率是 1+(cm−1)·k，而段数的
    期望恰好等于总暴击率 ⇒ E[倍率] = 1+(cm−1)·cc。

    ⚠️ 2026-09-16 修：旧实现 cc>1 时写成 `cm × cc`，在多段暴击下偏高
    （绝路P 暴率 238% / 暴伤 6.6：旧 ×15.71，正确 ×14.33，高了约 9%）。
    """
    cc = max(0.0, cc)
    return 1 + cc * (cm - 1.0)


# 爆头依据的英文来源串：数据里的出处（head_src / 覆盖表）本身是中英混写，英文模式只做标点转写；
# 个别整句中文的敌人条目另给英文全文（按敌人英文名）。
_SRC_PUNCT_EN = str.maketrans(
    {"「": ' "', "」": '"', "（": " (", "）": ")", "；": "; ", "，": ", "}
)


_HEAD_SRC_EN = {
    "MOA": "wiki Module:Enemies/data/corpus (Head: 1.0x); Body_Parts rear 3x (not a headshot weak point)",
    "Isolator Bursa": "wiki Enemy_Body_Parts (Bursa: Head 1x*, back console 3x*)",
    "Eidolon Teralyst": (
        'No headshot bonus: per the Eidolon Teralyst page, "Explosives … will hit the invulnerable '
        'body and deal no damage" and the damage lands on Synovia, which "do not count as weak '
        'points for most effects"; the same page\'s "head possesses a 3x headshot multiplier" '
        'conflicts with Enemy_Body_Parts "Eidolon: Head (1x)" and the body is invulnerable, so it '
        "is not adopted (cross-checked online 2026-10-26, Fandom / forums agree)"
    ),
    "Profit-Taker Orb": (
        'No headshot bonus: Module:Enemies/data/corpus lists Multis as "?" and Enemy_Body_Parts has '
        'no entry; the head is only used for the AoE immunity check ("immune to the AoE damage … '
        'unless the head … is within the AoE") and Viral damage, and the damage output part is the '
        "legs; community guides / forums give no head multiplier either (cross-checked online "
        "2026-10-26)"
    ),
    "Legacyte": (
        'wiki Enemy_Body_Parts (Legacyte: Head 3x*, * = no critical headshot) + Legacyte page "Head '
        '(3x, but no headcrit bonus)"; Module:Enemies/data/techrot has Multis commented out '
        '("Head: 4.5x … -- confirm"), not adopted'
    ),
    "Techrot Babau": (
        'wiki Module:Enemies/data/techrot (Head: 1.5x); Babau page "Head: 1.5x / Tendril Bulbs: '
        '1.5x" agrees; the 1x in the Enemy_Body_Parts row "Phone Head¹ (1x)" conflicts with the '
        'page overview "Techrot … closer to 1.5x", so the module is followed; ¹ "Promotes hits to '
        'next crit tier" = Babau page "flat +100% Critical Chance", "2x Critical Damage '
        'multiplier" = critical headshot (cross-checked online 2026-10-26)'
    ),
}


_SRC_EN_FIX = {
    "wiki Fulmin 半自动「Has a headshot multiplier of 1x」": 'wiki Fulmin semi-auto "Has a headshot multiplier of 1x"',
    "wiki Fulmin Prime 半自动「Has a headshot multiplier of 1x」": 'wiki Fulmin Prime semi-auto "Has a headshot multiplier of 1x"',
}


def _src_en(txt: str, enemy: Optional[dict] = None) -> str:
    """head_src / 覆盖表出处的英文显示串（中文模式不走这里）。"""
    if enemy and enemy.get("name") in _HEAD_SRC_EN and re.search(r"[一-鿿]", txt):
        return _HEAD_SRC_EN[enemy["name"]]
    if txt in _SRC_EN_FIX:
        return _SRC_EN_FIX[txt]
    return txt.translate(_SRC_PUNCT_EN).replace("  ", " ")


def headshot_profile(
    enemy: Optional[dict],
    faction: str,
    unique_name: str,
    bonus_pct: float,
    evo_bonus: float,
    form_kind: str = "default",
) -> dict:
    """爆头倍率与暴击爆头资格（2026-10-10 爆头口径批）。

    * 爆头倍率 = 头部基数 × (1 + Σ爆头倍率加成)。加成放大**整个**部位倍率：
      wiki Enemy_Body_Parts 例 (3 + 1.5×(3.5+0.75)) × (1 + 0.3 + 0.4) = 15.9375x；
      Σ = 「爆头加成」手写/MOD（百分数）+ 灵化进化爆头（小数，evolutions.json kind=headshot_damage，
      与 MOD 同括号：wiki「stack their effects additively」）+ 武器自带（WEAPON_INNATE_HEADSHOT，非乘算者）。
    * Cernos Prime 自带 +50% 独立乘算：× 1.5 乘在整个括号外（wiki 原文「multiplicative with
      other Headshot Multiplier bonuses」）。
    * 基数：敌人 head_mul 为数值 → 用它；null / 不指定敌人 → 人形 ×3；head_none → 无头，恒 1.0。
    * 暴击爆头：敌人 head_crit 显式标注优先，否则按派系（HEADCRIT_FACTIONS /
      NO_HEADCRIT_FACTIONS）。敌人头部 ×1 / ×1.5 仍算爆头部位、可暴击爆头（
      wiki Enemy_Body_Parts 弱点默认算爆头并吃暴击爆头，* 标记除外 —— 写进 head_crit）。
      敌人 head_cc_bonus：头部额外暴击率（Babau +100%，Babau 页「flat +100% Critical Chance」）。
    * 武器自带头部倍率覆盖（WEAPON_HEADSHOT_OVERRIDE，2026-10-10 第三批）：当前形态
      ``form_kind`` 在表里 ⇒ 基数换成武器的倍率（替换敌人的头部倍率，仍算爆头、加成照乘），
      武器倍率 ×1 ⇒ 无暴击爆头（wiki Critical_Hit「even if the headshot multiplier is raised」）。
      无头部的敌人（head_none）仍按身体计（覆盖的是头部倍率，不凭空造头）。
    """
    innate, innate_mul = WEAPON_INNATE_HEADSHOT.get(unique_name, (0.0, False))
    if enemy and enemy.get("head_none"):
        return {
            "mult": 1.0,
            "landing": 1.0,
            "crit": False,
            "src": ui("damage.headshot_profile.no_head")
            if i18n.uses_tc_pack()
            else ui(
                "damage.headshot_profile.enemy_no_head_weak_point_so",
                value_1=(
                    enemy.get("head_src") or ""
                    if i18n.current_lang() == "zh"
                    else _src_en(enemy.get("head_src") or "", enemy)
                ),
            ),
            "crit_note": ui("damage.headshot_profile.no_critical_headshot"),
            "formula": "",
        }
    hm = enemy.get("head_mul") if enemy else None
    if hm is not None:
        base = float(hm)
        src = (
            ui("damage.headshot_profile.head_enemy", base=f"{base:g}")
            if i18n.uses_tc_pack()
            else ui(
                "damage.headshot_profile.enemy_head",
                base=f"{base:g}",
                value_2=(
                    enemy.get("head_src") or "敌人数据"
                    if i18n.current_lang() == "zh"
                    else _src_en(enemy.get("head_src") or "", enemy) or "enemy data"
                ),
            )
        )
    else:
        base = HEADSHOT_BASE
        src = ui(
            "damage.headshot_profile.value",
            value_1=(
                ui("damage.headshot_profile.humanoid_default", base=f"{base:g}")
                if i18n.uses_tc_pack()
                else (HEADSHOT_SOURCE if i18n.current_lang() == "zh" else HEADSHOT_SOURCE_EN)
            ),
            value_2=(
                ui("damage.headshot_profile.enemy_unclassified_treated_as_humanoid")
                if enemy
                else ""
            ),
        )
    part_base = base  # 敌人头部部位本身的倍率（武器覆盖时写进出处）
    ov = WEAPON_HEADSHOT_OVERRIDE.get(str(unique_name or "").lower(), {}).get(form_kind)
    if ov:
        base = float(ov[0])
        src = (
            ui(
                "damage.headshot_profile.weapon_head_override",
                base=f"{base:g}",
                part_base=f"{part_base:g}",
            )
            if i18n.uses_tc_pack()
            else ui(
                "damage.headshot_profile.weapon_own_head_multiplier_replacing_enemy",
                base=f"{base:g}",
                part_base=f"{part_base:g}",
                value_3=(ov[1] if i18n.current_lang() == "zh" else _src_en(ov[1])),
            )
        )
    add = bonus_pct / 100.0 + evo_bonus + (0.0 if innate_mul else innate)
    mult = base * (1.0 + add) * (1.0 + (innate if innate_mul else 0.0))
    formula = ui("damage.headshot_profile.head", base=f"{base:g}")
    if add:
        formula += ui("damage.headshot_profile.headshot_bonus", value_1=f"{add * 100:g}")
    if innate_mul:
        formula += ui(
            "damage.headshot_profile.weapon_innate_separate_multiplier", value_1=f"{1 + innate:g}"
        )
    elif innate:
        formula += ui("damage.headshot_profile.incl_weapon_innate", value_1=f"{innate * 100:g}")

    if enemy and "head_crit" in enemy:
        crit, why = bool(enemy["head_crit"]), ui("damage.headshot_profile.marked_per_enemy")
    elif faction in HEADCRIT_FACTIONS:
        crit, why = (
            True,
            ui(
                "damage.headshot_profile.can_trigger_it",
                faction=faction_label(faction) if i18n.uses_tc_pack() else faction,
            ),
        )
    elif faction in NO_HEADCRIT_FACTIONS:
        crit, why = (
            False,
            ui(
                "damage.headshot_profile.humanoid_ground_units_cannot_trigger_it",
                faction=faction_label(faction) if i18n.uses_tc_pack() else faction,
            ),
        )
    else:
        crit, why = (
            False,
            ui(
                "damage.headshot_profile.whether_can_critical_headshot_is_unverified",
                value_1=(
                    (
                        faction_label(faction)
                        if faction
                        else ui("damage.headshot_profile.this_faction")
                    )
                    if i18n.uses_tc_pack()
                    else (
                        faction or "该派系"
                        if i18n.current_lang() == "zh"
                        else faction or "this faction"
                    )
                ),
            ),
        )
    if crit and ov and base <= 1.0:
        crit, why = (
            False,
            ui("damage.headshot_profile.weapon_own_head_cannot_trigger_it", base=f"{base:g}"),
        )
    # 敌人头部 ×1 / ×1.5 仍是爆头部位：爆头效果照触发、暴击爆头按逐敌标注 / 派系默认（
    #   wiki Enemy_Body_Parts「Weak Point … should be assumed to count as headshots and apply the critical
    #   headshot bonus, unless marked otherwise」，* 标记的写进敌人 head_crit）
    hcc = float(enemy.get("head_cc_bonus") or 0.0) if enemy else 0.0
    if crit:
        note = ui("damage.headshot_profile.includes_critical_headshots_head_crits_use", why=why)
        note += (
            ui("damage.headshot_profile.value_2")
            if enemy
            else ui("damage.headshot_profile.no_critical_headshots_against_corpus_humanoids")
        )
        if hcc:
            note = note[:-1] + ui(
                "damage.headshot_profile.enemy_head_extra_crit_chance", value_1=f"{hcc * 100:g}"
            )
    else:
        note = ui("damage.headshot_profile.critical_headshots_counted", why=why)
        if not enemy and faction in ("Corpus", "Corpus Amalgam"):
            note += ui("damage.headshot_profile.flying_units_such_as_osprey_can")
        note += ui("damage.headshot_profile.value_2")
    # 电/毒气 DoT 落点层（DOT_HEAD_LANDING）：1x 基数 × 爆头加成括号，不含头部基数与武器覆盖
    landing = (1.0 + add) * (1.0 + (innate if innate_mul else 0.0))
    return {
        "mult": mult,
        "landing": landing,
        "crit": crit,
        "cc_bonus": hcc,
        "src": src,
        "crit_note": note,
        "formula": formula,
    }


# ---------------------------------------------------------------------------
# 主计算
# ---------------------------------------------------------------------------
# 吃「本元素 MOD 括号」的 DoT（wiki Status_Effect §DoT Damage Scaling：元素 MOD「only applies to
# elemental status effects」⇒ Toxin / Electricity / Heat 吃本元素括号；切割不吃元素 MOD；
# Gas / Blast 不吃组分元素 MOD，只吃字面元素伤害）
_DOT_ELEM_BRACKET_TYPES = ("heat", "toxin", "electricity")


def _dot_elem_bracket(el: str, spec: dict) -> float:
    """DoT 每跳的本元素括号 = 1 + Σ**该元素自身**的 MOD 加成（2026-10-09 B1）。

    按 MOD 自身的元素类型累加，与它后来是否被合成成复合元素无关（wiki 同节：
    「Relevant elemental damage mods」随初始命中带进 DoT）。
    修前 DoT 没有这一项：+90% 火时火 DoT 少 ×1.9。
    """
    if el not in _DOT_ELEM_BRACKET_TYPES:
        return 1.0
    return max(0.0, 1.0 + float((spec.get("singles") or {}).get(el, 0.0)) / 100.0)


def _dmg_sig(d: Optional[dict]) -> tuple:
    """伤害向量签名（段去重 / 判「与主段相同」共用）：只看正值伤害类型。

    ★ 必须剔除 `total` 与非伤害类型（2026-10-09 修）：warframe-items 有 41 把武器的
    attacks 段伤害带 `total` 键，结构化段与主段都不带 ⇒ 签名永远对不上，
    同一段被算两次（Kuva Ayanga「Area Attack」与「范围伤害」各 82.8）、
    「与主段相同」也判不出来。
    """
    return tuple(
        sorted(
            (k, round(float(v), 3))
            for k, v in (d or {}).items()
            if isinstance(v, (int, float))
            and v > 0
            and k != "total"
            and k.lower() not in _SKIP_TYPES
        )
    )


def bow_cycle(w: dict) -> bool:
    """弓的整循环（chargeCadence draw、弹匣 1、有装填；含蓄力与未蓄力）：每发 = 蓄力 + 上弦，
    爆发 DPS 打不出「只算蓄力」的射速 ⇒ 有效射速按 wiki 弓式 1/(蓄力 + 装填)，持续 = 爆发（b8 批）。
    Lanka（draw、弹匣 10）不在此列。"""
    return (
        w.get("chargeCadence") == "draw"
        and float(w.get("magazineSize") or 0.0) == 1.0
        and float(w.get("reloadTime") or 0.0) > 0
    )


def nock_only(w: dict) -> bool:
    """弓的未蓄力点按（chargeCadence draw、蓄力 0、弹匣 1、有装填）：一发 = 一次上弦（b7 批）。"""
    return (
        w.get("chargeCadence") == "draw"
        and float(w.get("chargeTime") or 0.0) <= 0
        and float(w.get("magazineSize") or 0.0) == 1.0
        and float(w.get("reloadTime") or 0.0) > 0
    )


def cadence_fire_rate(w: dict, fr_mult: float = 1.0) -> tuple[float, str]:
    """(每秒有效射弹数, 说明)。fr_mult = 射速加成后的倍率（1 + 射速%，弓的 MOD 部分已 ×2）。

    wiki「Fire Rate」原式：
    · 点射：N / (1/(FR·m) + (N−1)·D / max(1, m))——面板 FR = 每秒点射次数（发间延迟为 0 时），
      射速加成同时缩短发间延迟，但「Burst Delay is not affected by net negative Fire Rate bonuses」；
    · 一般蓄力武器：1 / (蓄力/m + 1/(FR·m))；
    · 弓（chargeCadence = "draw"、弹匣 1，bow_cycle）：wiki 弓式 1/(蓄力/m + 装填)，上弦直接计入
      有效射速 ⇒ 爆发 = 持续（b8 批；修前爆发只算 1/蓄力、上弦放在持续 DPS 的装填项）；
    · Lanka（draw、弹匣 10）：1 / (蓄力/m)（「does not have a delay between charged shots」）；
    · Epitaph 系（b10 批，视频实测）：满蓄力按一般式 1/(蓄力/m + 1/(FR·m))，不装填（noReload）
    · 弓的「未蓄力」（draw 且蓄力 0、弹匣 1）：只付上弦 ⇒ 1 / 装填，射速加成不加快（wiki 未单列；
      暂按「未蓄力 = 蓄力 0、只付上弦」口径，未经实测）——这一循环已含上弦，持续 DPS = 爆发 DPS（见 nock_only）；
    · 「charge time cannot go above 10 times the base charge time」⇒ m 下限 0.1。
    其余武器 = FR·m，说明为空。"""
    fr = float(w.get("fireRate") or 0.0)
    m = float(fr_mult)
    ct = float(w.get("chargeTime") or 0.0)
    if nock_only(w):
        rl = float(w.get("reloadTime") or 0.0)
        return 1.0 / rl, ui(
            "damage.cadence_fire_rate.uncharged_taps_nock_is_paid_effective",
            rl=f"{rl:.3g}",
            value_2=f"{1.0 / rl:.3g}",
        )
    if ct > 0:
        ct_mod = ct / max(m, 0.1)
        if bow_cycle(w):
            # wiki Fire Rate「Effective Fire Rate = 1 / (Modded Charge Time + Modded Reload Time)
            # — Calculation for true fire rate for bow weapons」（b8 批：修前爆发只算 1/蓄力，
            # 弹匣 1 的弓打不出这个射速；上弦改计进有效射速，持续 = 爆发）
            rl = float(w.get("reloadTime") or 0.0)
            eff = 1.0 / (ct_mod + rl)
            return eff, ui(
                "damage.cadence_fire_rate.charge_nock_effective_fire_rate_charge",
                ct_mod=f"{ct_mod:.3g}",
                rl=f"{rl:.3g}",
                eff=f"{eff:.3g}",
            )
        if w.get("chargeCadence") == "draw" or fr <= 0:
            eff = 1.0 / ct_mod
            return eff, ui(
                "damage.cadence_fire_rate.charge_effective_fire_rate_charge_shots",
                ct_mod=f"{ct_mod:.3g}",
                eff=f"{eff:.3g}",
            )
        eff = 1.0 / (ct_mod + 1.0 / (fr * m))
        return eff, ui(
            "damage.cadence_fire_rate.charge_effective_fire_rate_charge_fire",
            ct_mod=f"{ct_mod:.3g}",
            eff=f"{eff:.3g}",
            value_3=f"{fr * m:.3g}",
        )
    n = int(w.get("burstCount") or 0)
    if n > 1 and fr > 0:
        d = float(w.get("burstDelay") or 0.0)
        eff = n / (1.0 / (fr * m) + (n - 1) * d / max(1.0, m))
        return eff, ui(
            "damage.cadence_fire_rate.burst_of_shots_between_shots_effective",
            n=n,
            d=f"{d:g}",
            value_3=f"{fr * m:.3g}",
            value_4=n - 1,
            value_5=f"/{m:.3g}" if m > 1 else "",
            eff=f"{eff:.3g}",
        )
    return fr * m, ""


_CO_BEHAVIOR: Optional[dict] = None


def _load_co_behavior() -> dict:
    """CO 桶别表（wiki CO 页 Attack Catalog，scripts/build_co_behavior.py 生成；key = 小写 uniqueName）。"""
    global _CO_BEHAVIOR
    if _CO_BEHAVIOR is None:
        try:
            _CO_BEHAVIOR = json.loads((_DATA / "co_behavior.json").read_text(encoding="utf-8"))[
                "weapons"
            ]
        except Exception:  # noqa: BLE001
            _CO_BEHAVIOR = {}
    return _CO_BEHAVIOR


def co_behavior_of(weapon: dict, incarnon: bool = False) -> str:
    """该武器（当前形态）的 CO 桶别：additive_with_base_damage / independent / inert。"""
    rec = _load_co_behavior().get(str((weapon or {}).get("uniqueName") or "").lower()) or {}
    return rec.get("incarnon" if incarnon else "base") or "additive_with_base_damage"


def calculate(spec: dict, weapon: dict) -> dict:
    """公开计算结果可自由修改，包括 MOD 来源、嵌套武器面板与敌人记录。"""
    return copy.deepcopy(calculate_for_card(spec, weapon))


def calculate_for_card(spec: dict, weapon: dict) -> dict:
    """内部出卡读取共享元数据；形态和进化只改写本次标量、注释和条件说明。"""
    spec = {
        **spec,
        "notes": list(spec.get("notes") or ()),
        "conditional": list(spec.get("conditional") or ()),
    }
    if spec.get("arcanes") and not spec.get("loadout_slots") and "_scan_reload_pct" not in spec:
        apply_static_loadout_bonuses(
            spec,
            reload_pct=spec.get("reload_pct", 0.0),
            magazine_pct=spec.get("magazine_pct", 0.0),
            arcanes=spec["arcanes"],
        )
    if type(tier := (spec.get("combat_options") or {}).get("comboTier")) is int and tier >= 0:
        spec["combo_hits"] = tier * COMBO_STEP
    if not isinstance(weapon, dict) or not isinstance(weapon.get("damage"), dict):
        return {
            "ok": False,
            "mods": spec.get("mods") or [],
            "unknown": spec.get("unknown") or [],
            "error": ui("damage.calculate_for_card.could_get_weapon_base_data_weapon"),
        }
    inc = _load_incarnon_forms().get(str(weapon.get("uniqueName") or "").lower()) or {}
    native_normal_only = spec.get("form") == "incarnon" and inc.get("kind") == "melee_native"
    if native_normal_only:
        error = help_text = ""
        # 中文原文写的是这把武器的名字（古声 = Ruvox）；英文取数据里的英文名
        _native = inc.get("base_name") or "Ruvox"
        native_zh = inc.get("base_zh") or _native
        native_tc = _zh_or_name(weapon) if i18n.uses_tc_pack() else None
        native_label = native_tc or (native_zh if i18n.current_lang() == "zh" else _native)
        if inc.get("damage_conversion") and (
            any(float(v) != 0 for v in (spec.get("physical") or {}).values())
            or spec.get("physical_convert")
        ):
            error = ui(
                "damage.calculate_for_card.conversion_order_between_incarnon_form_physical",
                native=native_tc or ("" if i18n.current_lang() == "zh" else _native),
            )
            help_text = ui("damage.calculate_for_card.remove_impact_puncture_slash_damage_bonuses")
        elif spec.get("heavy"):
            error = ui(
                "damage.calculate_for_card.incarnon_form_currently_supports_normal_attacks",
                native_zh=native_label,
            )
            help_text = ui("damage.calculate_for_card.remove_heavy_to_see_normal_attack")
        elif inc.get("attack_speed_stacking") == "unverified" and spec.get("fire_rate_pct"):
            error = ui(
                "damage.calculate_for_card.how_incarnon_attack_speed_stacks_other",
                native_zh=native_label,
            )
            help_text = ui("damage.calculate_for_card.remove_other_attack_speed_bonuses_or")
        elif any("射速" in key or "攻速" in key for key in spec.get("evo_keys") or []):
            error = ui(
                "damage.calculate_for_card.how_optional_evolution_attack_speed_stacks",
                native_zh=native_label,
            )
            help_text = ui("damage.calculate_for_card.remove_evolution_fire_rate_argument_or")
        if error:
            return {
                "ok": False,
                "mods": spec.get("mods") or [],
                "unknown": spec.get("unknown") or [],
                "error": error,
                "help": help_text,
            }
    _weapon_lib = weapon  # 形态/进化改造前的库值（段计算要算基础暴击增量）
    weapon = _apply_panel_overrides(spec, weapon)
    dmg: dict = weapon["damage"]
    fac_table = (damage_calc._cache or _load())["fac_table"]
    faction = spec["faction"]
    level = spec["level"]
    enemy = spec.get("enemy")
    base_level = 1
    if enemy:
        # 指定了具体敌人：派系、基准甲、基准等级都按它的真实数值来
        faction = enemy.get("faction") or faction
        base_level = int(enemy.get("base_level") or 1)

    base_armor = spec["base_armor"]
    if base_armor is None:
        base_armor = (
            enemy.get("base_armor") if enemy else DEFAULT_BASE_ARMOR.get(faction, 0.0)
        ) or 0.0
    armor = current_armor(level, base_armor, base_level) if base_armor > 0 else 0.0

    # 派系 MOD（灭亡/歼灭类）按最终派系取用：faction_of 与派系名是包含关系即生效
    # （「Grineer」 ⊂ 「Kuva Grineer」；与 fac_table 按子派系分列的口径一致）。
    # 2026-10-06 修：旧版把派系卡折进通用桶，打任意派系都生效。
    _fac_of_extra = sum(
        float(p)
        for f, p in (spec.get("faction_dmg_of") or [])
        if str(f).lower() in str(faction).lower()
    )
    if _fac_of_extra:
        spec = {**spec, "faction_dmg": float(spec.get("faction_dmg") or 0.0) + _fac_of_extra}

    # 剥甲：腐蚀层数（26% + 6%×每层，封顶 80%）与火剥甲（−50%）先后相乘
    strip = _corrosive_strip(spec["corrosive"])
    strip_note = []
    if strip:
        strip_note.append(
            ui(
                "damage.calculate_for_card.corrosive_stacks",
                corrosive=spec["corrosive"],
                value_2=f"{strip * 100:.0f}",
            )
        )
    if spec["heat_strip"]:
        strip = 1 - (1 - strip) * (1 - HEAT_STRIP)
        strip_note.append(ui("damage.calculate_for_card.heat_armor_strip"))
    armor_eff = armor * (1 - strip)
    dr = damage_reduction(armor_eff) if armor_eff > 0 else 0.0
    dr_raw = damage_reduction(armor) if armor > 0 else 0.0

    # 异常状态加伤：病毒 → 打血；磁力 → 打盾/超宏（均 +100% 起，每层 +25%）
    viral_mult = 1.0
    if spec["viral"]:
        viral_mult = 1 + VIRAL_BASE + VIRAL_STEP * (spec["viral"] - 1)
    mag_mult = 1.0
    if spec["magnetic"]:
        mag_mult = 1 + MAGNETIC_BASE + MAGNETIC_STEP * (spec["magnetic"] - 1)

    if spec["steel_path"]:
        # 钢路：血量/护盾 ×2.5（+150%，wiki《The Steel Path》Enemy Health / Shield 250%；
        #   护甲自 U36 起不再加成）——只影响「击杀发数」，
        # 本卡是对敌伤害，故不乘算，仅提示。
        pass

    pools = compose_elements(spec["singles"])
    fac_mod = 1 + spec["faction_dmg"] / 100.0

    # 架势（近战专用槽）：决定每段倍率 + 强制异常。warframe-items 里架势没有任何
    # 数值，这块只能来自 wiki；默认取「Neutral（站立连招）」的每段平均倍率。
    _st = resolve_stance(spec.get("stance"))
    _st_combo = ((_st or {}).get("combos") or {}).get("Neutral") or {}
    _st_mult = float(_st_combo.get("avg_mult") or 100.0) / 100.0 if _st else 1.0
    _st_procs = list(_st_combo.get("procs") or [])

    # 目标身上异常种类数（异况超量 / 镀层战术的加成基数）
    _types = {
        k.lower()
        for k in dmg
        if k.lower() in STATUS_TABLE and isinstance(dmg.get(k), (int, float)) and dmg.get(k) > 0
    }
    # ★ MOD 加成的元素（合成后）与物理转换目标也会触发 ⇒ 计入种类数（2026-10-09 B3；
    #   wiki Condition_Overload_(Mechanic) 数的是目标身上实际挂着的各类异常）。
    #   修前只数武器原生类型：Braton Prime 加火90 后仍是 3 种（应 4 种）。
    _types |= {k for k in compose_elements(spec["singles"]) if k in STATUS_TABLE}
    _types |= {k for k in (spec.get("physical_convert") or {}) if k in STATUS_TABLE}
    # CO 桶别按**当前实际计算的形态**取：开了「灵化」且确有灵化数据才查灵化那一行
    _inc_form_on = (
        spec.get("form") == "incarnon"
        and bool(inc)
        and inc.get("kind") not in {"melee_buff", "melee_native"}
    )
    _co_mode = co_behavior_of(_weapon_lib, incarnon=_inc_form_on)
    # 非默认形态（副开火 / 蓄力 …）：CO 桶别是按攻击给的（wiki §Attack Catalog 逐攻击列），取该形态
    # 自己的（forms 记录只写非 additive 的）
    _form_kind, _form_rec = selected_form(spec, _weapon_lib)
    if _form_kind in ALT_FORM_KINDS:
        _co_mode = str(_form_rec.get("co_behavior") or "additive_with_base_damage")
    _can_proc = (
        (weapon.get("procChance") or 0.0) > 0
        or spec["status_chance"] > 0
        or spec["status_per_combo"] > 0
        or bool(spec["singles"])
        or bool(_st_procs)
    )
    _n_types = max(
        0,
        int(
            spec["status_types"]
            if spec.get("status_types") is not None
            else (len(_types | set(_st_procs)) if _can_proc else 0)
        ),
    )

    if spec["dmg_per_status"] and _n_types and _co_mode != "additive_with_base_damage":
        spec["notes"].append(
            ui(
                "damage.calculate_for_card.condition_overload_basis_weapon_wiki_condition",
                value_1=(
                    ui("damage.calculate_for_card.separate_multiplier_added_to_base_damage")
                    if _co_mode == "independent"
                    else ui("damage.calculate_for_card.does_benefit_bonus")
                ),
            )
        )

    # 1)+2)+3)+4) 见 _hit_from_damage：基础各类型×基伤、物理 MOD 只加同类型、
    #    元素 MOD 按基伤总量加成并合成、派系 MOD×倍率、护甲减免、病毒/磁力
    per_type, per_type_health, per_type_shield, base_total_dot = _hit_from_damage(
        dmg,
        float(dmg.get("total") or 0.0),
        spec,
        fac_table,
        faction,
        dr,
        viral_mult,
        mag_mult,
        n_types=_n_types,
        stance_mult=_st_mult,
        co_mode=_co_mode,
    )
    health = sum(per_type_health.values())
    shield = sum(per_type_shield.values())
    # 独立乘区在基数之后结算。只有加到基伤的 CO 才需要另取无 CO 的 DoT 种子。
    if spec["dmg_per_status"] and _n_types and _co_mode not in ("inert", "independent"):
        _, _, _, base_total_dot = _hit_from_damage(
            dmg,
            float(dmg.get("total") or 0.0),
            spec,
            fac_table,
            faction,
            dr,
            viral_mult,
            mag_mult,
            n_types=_n_types,
            stance_mult=_st_mult,
            co_mode=_co_mode,
            with_co=False,
        )

    # 暴击与爆头（放在 DoT 之前算：DoT 要继承初始命中的暴击/爆头加成）
    # 连击层数（近战）：狂怒/创口溃烂都按「连击倍率那一列」算
    _is_venka = "venka prime" in (weapon.get("name") or "").lower()
    # ★ 初始连击是**下限**，不与连击数相加（2026-10-10 修）：wiki Melee「Initial Combo grants
    #   a minimum value of combo points when idle or after a combo reset」（稳态取满）。
    #   修前相加：连击40 + 邪恶蓄力30 = 70（×4）；应为 max(40, 30) = 40（×3）。
    #   狂怒 / 创口溃烂 / 重击三处统一读这一个数。
    _combo_eff = max(int(spec["combo_hits"]), int(spec["initial_combo"]))
    _combo_tier = combo_multiplier(_combo_eff, venka=_is_venka)[0]
    if float(spec.get("initial_combo") or 0.0) > 0:
        spec["notes"].append(
            ui(
                "damage.calculate_for_card.initial_combo_is_combo_floor_counted",
                value_1=int(spec["initial_combo"]),
                value_2=int(spec["combo_hits"]),
                combo_eff=_combo_eff,
            )
        )

    # ⚠️ 暴击率 MOD 是**相对基础值**的百分比加成，不是加绝对值：
    #    wiki 口径「+150% Critical Chance」让 38% 变成 95%（38×2.5），
    #    不是 188%。写成加法的话，斩铁（+120%）会把 20% 算成 140%，
    #    暴击期望从 ×2.58 虚高到 ×5.98（2026-09-16 配卡截图识别时暴露）。
    #    狂怒（Blood Rush）是额外一项，**按 (连击倍率−1) 缩放**：
    #    wiki 原式 CC = 基础 × [1 + MOD加成 + 狂怒×(连击倍率 − 1)]
    cc_base = weapon.get("criticalChance") or 0.0
    cc = cc_base * (
        1 + (spec["crit_chance"] + spec["crit_per_combo"] * (_combo_tier - 1.0)) / 100.0
    )
    final_crit_bonus = spec.get("final_crit_multiplier_bonus", 0.0)
    cm = modded_crit_multiplier(
        weapon.get("criticalMultiplier") or 1.0, spec["crit_dmg"], final_crit_bonus
    )
    e_body = crit_expectation(cc, cm)
    # 重击的暴击期望：斩铁这类卡的暴击几率加成在重击时翻倍（wiki 26.0.7）
    cc_heavy = cc_base * (1 + (spec["crit_chance"] + spec["crit_chance_heavy"]) / 100.0)
    e_heavy = crit_expectation(cc_heavy, cm)
    # 爆头（2026-10-10 爆头口径批，见 headshot_profile）：
    #   爆头倍率 = 头部基数 × (1 + Σ爆头倍率加成) [× Cernos Prime 自带 1.5]
    #   头部暴击期望 = 1 + 暴率 × (2 × 总暴伤 − 1)（可暴击爆头时；否则同身体）
    _hp = headshot_profile(
        enemy,
        faction,
        str(_weapon_lib.get("uniqueName") or ""),
        float(spec["headshot_bonus"] or 0.0),
        float(spec.get("evo_headshot") or 0.0),
        form_kind=_form_kind,
    )
    head_mult = _hp["mult"]
    head_landing = _hp.get("landing", 1.0)
    head_src = _hp["src"]
    head_crit = _hp["crit"]
    head_cc = float(_hp.get("cc_bonus") or 0.0)  # 敌人头部额外暴击率（Babau +100%）
    _hcm = 2.0 if head_crit else 1.0
    e_head_crit = crit_expectation(cc + head_cc, _hcm * cm) if (head_crit or head_cc) else e_body
    e_heavy_head = (
        crit_expectation(cc_heavy + head_cc, _hcm * cm) if (head_crit or head_cc) else e_heavy
    )
    # 头部相对身体的暴击期望比（DoT 继承初始命中的暴击，爆头时同样继承暴击爆头）
    head_crit_ratio = e_head_crit / e_body if e_body else 1.0
    e_head = head_mult * e_head_crit

    # 5) 异常 DoT（6 秒总量）：每秒 = ratio × MOD 后基础伤害 × 派系MOD²
    #    × 状态伤害加成 × 暴击期望（× 爆头倍率，指定爆头时）
    dots: dict[str, float] = {}
    # wiki《Status Effect → DoT Damage Scaling》：初始命中吃到的加成，DoT 同样享受 ——
    # ① 状态伤害 MOD（Elementalist 类，独立乘区）② 暴击（按期望值）
    # ③ 爆头倍率（指定爆头时才乘；电/毒气另乘落点层，见 DOT_HEAD_LANDING）
    # ④ 派系 MOD 结算两次（下面 fac_mod²）
    status_mult = 1 + spec["status_dmg"] / 100.0
    for el, ratio in DOT_RATIO.items():
        if per_type.get(el, 0.0) <= 0:
            continue
        vm = fac_table.get(el, {}).get(faction, 1.0)
        # DoT 累加器起点为 1（(ΣSᵢ+1)×C×M；wiki 未写明，沿用旧口径）——
        # 单次 proc 即 (基础+1)×系数，基础大时可忽略但结构上应有
        tick = (
            (base_total_dot + 1.0)
            * ratio
            * fac_mod
            * fac_mod
            * vm
            * status_mult
            * e_body
            * _dot_elem_bracket(el, spec)
        )
        if spec["headshot"]:
            tick *= head_mult * head_crit_ratio
            if el in DOT_HEAD_LANDING:
                tick *= head_landing
        if el in DOT_BYPASS_ARMOR:
            dmg_tick = tick * viral_mult  # 流血无视护甲
        elif el in DOT_BYPASS_SHIELD:
            dmg_tick = tick * (1 - dr) * viral_mult  # 毒 DoT 打血
        else:
            dmg_tick = tick * (1 - dr) * viral_mult
        dots[el] = dmg_tick * DOT_SECONDS
    if spec["headshot"] and head_landing != 1.0 and any(e in dots for e in DOT_HEAD_LANDING):
        spec["notes"].append(
            ui(
                "damage.calculate_for_card.electricity_gas_dot_headshots_take_an",
                head_landing=f"{head_landing:g}",
            )
        )

    ms = (weapon.get("multishot") or 1) * (1 + spec["multishot"] / 100.0)
    # 拟成枪系「出膛预合并」（b8 批，build_damage_data.ORB_PREMERGE_FIX）：多重不多发球，
    # 复制球出膛即并进原球 ⇒ 只有一次爆炸，伤害 = 基础 × min(k, 4)，k = floor / ceil(多重)
    # （取 ceil 概率 = 小数部分）⇒ 期望 = 基础 × min(多重, 4)；暴击 / 触发按这一次爆炸判定，
    # 不随多重放大。wiki Synoid Simulor §Notes「Deals 240 / 480 / 720 / 960 Magnetic damage
    # depending on multishot (capped at 960)」、Simulor §Notes「Multishot will create duplicate
    # orbs … merged with the original orb」。合并伤害 / 奇点 DoT 不吃多重。
    _orb_cap = float(weapon.get("orbMultishotCap") or 0.0)
    _seg_ms = min(ms, _orb_cap) if _orb_cap > 0 else ms
    if _orb_cap > 0:
        spec["notes"].append(
            ui(
                "damage.calculate_for_card.simulor_type_orb_multishot_currently_pre",
                ms=f"{ms:.3g}",
                orb_cap=f"{_orb_cap:g}",
                seg_ms=f"{_seg_ms:.3g}",
            )
        )
    fire_rate = weapon.get("fireRate") or 0.0
    # ★ 射速 MOD **先**乘进来，再算持续 DPS（2026-10-06 修）。
    # 原来 dps_sustained 用**基础**射速、而下面的 dps 用改造后射速，于是
    # 「持续/爆发」比值会随射速反向缩小：射速 MOD 的收益被抵消（实测：恐惧
    # +90% 射速在指标上收益 ≈0，被自动配卡错误淘汰；而 -20% 的负射速卡反而
    # 被高估）。持续 DPS 的定义就该是「爆发 DPS × 弹匣时间/(弹匣时间+装填)」，
    # 两项同用改造后射速。
    fr_note = ""
    _fr_mult = 1.0
    rate_label = attack_rate_label(weapon.get("category") == "Melee")
    if spec["no_fire_rate_mod"]:
        fr_note = ui(
            "damage.calculate_for_card.cannot_be_modified_changes_ignored",
            rate_label=(rate_label if i18n.current_lang() == "zh" else rate_label.lower()),
        )
    elif spec["fire_rate_pct"]:
        # 只按基础射速乘算（不含其它射速 MOD 的叠加细节）
        _fr_pct = float(spec["fire_rate_pct"])
        _fr_mod = float(spec.get("fire_rate_mod_pct") or 0.0)
        _is_bow = str(_weapon_lib.get("uniqueName") or "").lower() in BOW_CLASS_UNIQUE
        if _is_bow and _fr_mod:
            # 弓/弩：射速 MOD 卡面「(x2 for Bows)」⇒ MOD 部分翻倍（负射速卡同样翻倍）；
            # 赋能/镀层叠层/进化等非 MOD 卡来源不翻倍（翻倍条款只写在射速 MOD 卡面上）
            _fr_pct += _fr_mod
            fr_note = ui(
                "damage.calculate_for_card.incl_fire_rate_bow_crossbow_fire",
                fr_pct=f"{_fr_pct:+g}",
                fr_mod=f"{_fr_mod:+g}",
            )
        else:
            fr_note = ui(
                "damage.calculate_for_card.incl",
                rate_label=(rate_label if i18n.current_lang() == "zh" else rate_label.lower()),
                fr_pct=f"{_fr_pct:+g}",
            )
        _fr_mult = max(0.05, 1 + _fr_pct / 100.0)
        fire_rate *= _fr_mult
    # ★ 每秒有效射弹数（b6 批）：点射 / 蓄力按 wiki Fire Rate 换算；fire_rate 仍是面板射速（卡面
    #   「射速」= 军械库口径），DPS / 持续 DPS / 异常频率一律用 fire_rate_eff
    magazine, reload_t = _loadout_cycle_stats(weapon, spec)
    cadence_weapon = {**weapon, "magazineSize": magazine, "reloadTime": reload_t}
    fire_rate_eff, _cad_note = cadence_fire_rate(cadence_weapon, _fr_mult)
    if _cad_note:
        spec["notes"].append(_cad_note)
    # 持续 DPS = 爆发 DPS × 弹匣时间/(弹匣时间+装填)；近战/无弹匣数据则为 None
    # 弹匣时间 = 弹匣 / (有效射速 × 每发耗弹)（wiki AmmoCost：持续射击 0.5、Kohm 满转 4…，b7 批）；
    # 每发耗弹 0（wiki：Cedo 副开火 / Cortege 榴弹等不耗弹）或弓的未蓄力点按（循环已含上弦）⇒ 无装填
    # 循环，持续 = 爆发
    _ac_raw = weapon.get("ammoCost")
    _ammo_cost = 1.0 if _ac_raw is None else float(_ac_raw)
    # noReload：葬铭系不装填（wiki Epitaph §Notes「does not "reload" between shots」，b8 批）
    _no_cycle = _ammo_cost <= 0 or bow_cycle(cadence_weapon) or bool(weapon.get("noReload"))
    dps_sustained = None
    _cycle_ratio = None  # 持续 / 爆发（主段与含段合计共用）
    # 逐发射速曲线（凤殁灵化降速 / 起转类）：打空一匣的实际用时按逐发射速累加；爆发按面板射速，
    # 实战 DPS 按打空一匣的平均射速 _fr_hold；降速类另出一条「短点射重置降速」按起始射速
    _rate_at, _curve_kind = fire_rate_curve(_weapon_lib, spec, _form_kind)
    _fr_hold = fire_rate_eff
    if magazine > 0 and fire_rate_eff > 0 and reload_t > 0:
        if _no_cycle:
            _cycle_ratio = 1.0
        else:
            mag_time = magazine / (fire_rate_eff * _ammo_cost)
            hold_time = (
                ramp_hold_seconds(magazine / _ammo_cost, fire_rate_eff, _rate_at)
                if _rate_at
                else mag_time
            )
            if _rate_at:
                _fr_hold = fire_rate_eff * mag_time / hold_time
            _cycle_ratio = mag_time / (hold_time + reload_t)
        dps_sustained = health * ms * fire_rate_eff * _cycle_ratio

    # 敌人血量/护盾（指定敌人时）：按派系公式缩放；钢路 ×2.5（血量与护盾）
    # ★ 2026-10-16：原为 ×2（注释写 +100%），wiki《The Steel Path》写 Enemy Health / Shield 250%。
    hp = shield_hp = None
    shield_override = target_shield_override(enemy, spec.get("shield_mode"))
    shots = None
    n_shield = 0
    if enemy:
        sp_mult = 2.5 if spec["steel_path"] else 1.0
        hp = (
            (enemy.get("base_health") or 0.0)
            * health_multiplier(faction, level, base_level)
            * sp_mult
        )
        base_shield = enemy.get("base_shield") or 0.0
        if shield_override is not None:
            base_shield = shield_override
        shield_hp = base_shield * shield_multiplier(faction, level, base_level) * sp_mult
        # 击杀发数：护盾段（不吃护甲减免）+ 血量段（吃减免与病毒），
        # 两段都按选定命中部位的暴击期望估算平均发数。
        hit_expectation = e_head if spec["headshot"] else e_body
        avg_health = health * hit_expectation
        avg_shield = shield * hit_expectation
        n_shield = math.ceil(shield_hp / avg_shield) if shield_hp > 0 and avg_shield > 0 else 0
        n_health = math.ceil(hp / avg_health) if hp > 0 and avg_health > 0 else 0
        shots = n_shield + n_health

    # 派系弱点提示：本武器用到的类型里哪些吃了 +50%
    weak = sorted({k for k in per_type if fac_table.get(k, {}).get(faction, 1.0) > 1.0})
    resist = sorted({k for k in per_type if fac_table.get(k, {}).get(faction, 1.0) < 1.0})
    fac_weak = sorted(k for k, v in fac_table.items() if v.get(faction, 1.0) > 1.0)
    fac_resist = sorted(k for k, v in fac_table.items() if v.get(faction, 1.0) < 1.0)

    # ------------------------------------------------------------------
    # v1.6：异常稳态 / 近战重击 / 超宏 / Sentient 适应
    # ------------------------------------------------------------------
    spec["_armor"] = armor  # 稳态模型要用「未剥甲」的原始护甲
    # wiki Weeping Wounds 原式（2026-10-09 订正）：
    #   SC = 基础 ×[1 + MOD + 创口溃烂 ×(连击倍率 − 1)] —— 与狂怒（暴击侧）同构、同一括号。
    # 修前写成 基础 ×(1+MOD) ×(1 + 创口 × 连击倍率)：独立乘区且少了 −1，
    # MOD +90%、创口 +40%、12 层时 11.02× 对 6.3×（高估约 75%）。
    status_chance_total = (weapon.get("procChance") or 0.0) * (
        1 + (spec["status_chance"] + spec["status_per_combo"] * (_combo_tier - 1.0)) / 100.0
    )

    # 拟成枪系：一次扳机一次爆炸 ⇒ 触发判定次数不乘多重（b8 批）
    def _steady(fr: float) -> dict:
        _p = status_procs_per_sec(fr, 1.0 if _orb_cap > 0 else ms, status_chance_total)
        _ss = steady_state_dps(
            per_type,
            base_total_dot,  # 稳态里它只用于 DoT 种子 ⇒ 同样不含 CO
            fac_mod,
            fac_table,
            faction,
            _p,
            1 + spec["status_dmg"] / 100.0,
            cc,
            cm,
            head_mult,
            ms,
            fr,
            spec,
            head_crit=head_crit,
            head_landing=head_landing,
            head_cc=head_cc,
        )
        _ss["status_chance"] = status_chance_total
        return _ss, _p

    ss, procs = _steady(_fr_hold)
    ss_burst = (
        _steady(fire_rate_eff)[0]
        if _curve_kind == "spooldown" and _fr_hold != fire_rate_eff
        else None
    )

    # 近战重击：wiki《Melee Combo》——重击吃满连击倍率、并消耗连击数
    heavy_info = None
    if spec["heavy"]:
        hv = weapon.get("heavyAttackDamage") or 0.0
        if hv > 0:
            total_base = float(dmg.get("total") or 0.0) or 1.0
            is_venka = "venka prime" in (weapon.get("name") or "").lower()
            # 重击读的连击数 = 上面同一个 _combo_eff（初始连击是下限，不相加）
            hits = _combo_eff
            mul_h, _mul_n = combo_multiplier(hits, venka=is_venka)
            # ★ 一击必杀类「重击伤害」**进基伤加法组**（2026-10-10 修）：wiki Killing Blow
            #   「Damage bonus is additive to mods such as Pressure Point」，再按 co_behavior 进 CO 括号（
            #   additive ⇒ 1+基伤+重击+CO；independent ⇒ (1+基伤+重击)×(1+CO)）。
            #   修前 ×(1+重击) 独立乘区，压迫点 +165%、一击必杀 +120% 时高估 ≈ 1.6 倍。
            # ★ 重击按**自己的伤害构成整段重算**（不再拿普通攻击的「对血」等比缩放）：
            #   护甲后的「每类型至少 1 点」是非线性的，缩放会把被抬到 1 的小分量一起放大
            #   （Dual Zoren 冲击/穿刺 3.5 即踩中）。架势倍率不进重击：重击用的是武器类别的
            #   重击倍率（heavyAttackDamage 已含），不是架势那一段。
            #   连击倍率是攻击本身的倍率（护甲之前），一并乘进伤害构成再过护甲。
            _hk = hv / total_base * mul_h
            _hdmg = {
                k: float(v) * _hk
                for k, v in dmg.items()
                if k != "total" and isinstance(v, (int, float)) and v > 0
            }
            _hspec = {**spec, "base_dmg": spec["base_dmg"] + spec["heavy_dmg"]}
            _, _h_types, _, _ = _hit_from_damage(
                _hdmg,
                float(hv) * mul_h,
                _hspec,
                fac_table,
                faction,
                dr,
                viral_mult,
                mag_mult,
                n_types=_n_types,
                stance_mult=1.0,
                co_mode=_co_mode,
            )
            _h_health = sum(_h_types.values())
            heavy_info = {
                "base": hv,
                "multiplier": mul_h,
                "combo_hits": hits,
                "initial_combo": int(spec["initial_combo"]),
                "dmg_bonus": spec["heavy_dmg"],
                "crit_cc": cc_heavy,
                "crit_exp": e_heavy,
                "health": _h_health,
                "health_crit": _h_health * e_heavy,
                # 爆头时重击的暴击期望改用暴击爆头口径（e_heavy_head，爆头批）
                "head": _h_health * e_heavy_head * head_mult,
            }
        else:
            spec["notes"].append(ui("damage.calculate_for_card.no_heavy_attack_data_weapon_melee"))

    # 多段判定：一把武器常有多段独立伤害（投掷命中 / 投掷爆炸 / 充能投掷 /
    # 震地 / 重击震地 / 灵化形态 / 次级开火…），**各段单独走一遍完整公式**。
    # 卡面只挑「与普通攻击构成不同」的段展示，避免同值噪音。
    # ★ 含段合计只算**默认开火方式在一次扳机里的各阶段**（2026-10-09 修：
    #   每发 = 直击 → 范围 → 集束各一次；其它开火方式是另一种打法，不相加）。段的 `in_total` 标记决定是否计入：
    #   · 与主段相同的段 —— 就是主段本身，不计（修前 134 把武器重复加一次）；
    #   · 结构化段（weapon_attacks.json，wiki 生成，只收带 InternalName 的条目 =
    #     默认形态）—— 计；与某个 attacks 段同签名时只算一次（标在该 attacks 段上）；
    #   · 开「灵化」时灵化形态自己的 AoE 段 —— 计；
    #   · 其余 attacks 段（副开火 / 蓄力 / 投掷 / 开镜档位 / 震地…）—— 只展示不计
    #     （修前 Komorex 把 Unzoomed/2x/3.5x 三档相加）。
    mode_segments: list[dict] = []
    _main_sig = _dmg_sig(dmg)
    _inc_this = _load_incarnon_forms().get(str(weapon.get("uniqueName") or "").lower())
    for _atk in weapon.get("attacks") or []:
        if native_normal_only:
            continue
        _nm = (_atk.get("name") or "").strip()
        _md = {
            k: float(v)
            for k, v in (_atk.get("damage") or {}).items()
            if isinstance(v, (int, float)) and v > 0 and k != "total"
        }
        if not _nm or not _md or _nm == "Normal Attack":
            continue
        if (_inc_this or {}).get("kind") == "melee_buff" and _nm not in {
            "Heavy Attack",
            "Slam Attack",
            "Heavy Slam Attack",
            "Slide Attack",
            "Wall Attack",
            "Aerial Attack",
        }:
            # 本批只保留常规近战动作。Spectral Blade/Axe/Dagger 等特殊段未建模，
            # 不能仅靠名称是否含 Incarnon 判断，更不能直接继承主武器倍率。
            continue
        _inc_aoe = False
        _inc_rad: dict = {}  # 与 incarnon_forms.radial 同签名 ⇒ 带上结构化段的标记
        # 灵化武器的 attacks 里带「Incarnon Form / Incarnon Form AoE / … Radial Attack」：
        # 形态替换后主段已等于 Incarnon 主段（重复计一次会翻倍）；
        # 原型（默认或「基础形态」）下不算任何灵化段 —— 灵化段只在「灵化」时成立。
        if _inc_this and "incarnon" in _nm.lower():
            if spec.get("form") != "incarnon":
                continue
            # 2026-10-10：名字叫「… Radial Attack」的（Zylok / Burston / Gammacor 等灵化）
            # 修前被漏掉；签名对上灵化 radial（incarnon_forms.radial）才认作该形态的
            # 范围阶段（Onos「Incarnon Mode Charge Radial Attack」是蓄力模式，incarnon_forms 无此
            # radial ⇒ 不收），并用它的 takes_multishot / takes_condition_overload。
            # Burston 灵化范围段与直击同为 heat 3 —— 是两个阶段，不能按「同主段」去掉。
            _r = _inc_this.get("radial") or {}
            if (
                ("radial" in _nm.lower() or "aoe" in _nm.lower())
                and _r.get("damage")
                and _dmg_sig(_r["damage"]) == _dmg_sig(_md)
            ):
                _inc_rad = _r
            if "aoe" not in _nm.lower() and not _inc_rad:
                continue
            _inc_aoe = True  # 灵化形态自己的范围段：属于该形态一次扳机的阶段
        # total 优先取段自带值（含伤害字典里的 total 键），否则按分量求和
        # —— 修前 total 键混在 _md 里，兜底求和会把它自己也加进去（基数翻倍）
        _mt = float(
            _atk.get("total") or (_atk.get("damage") or {}).get("total") or sum(_md.values())
        )
        _atk_spec = spec
        if _nm.lower() == "heavy slam attack":
            # 重击震地（b8 批）：wiki Melee §Heavy Slams「additionally benefits from the Heavy
            # Attack combo multiplier」「calculated similarly to Heavy Attacks, except that the
            # Heavy Attack Multiplier is always 3x weapon damage」；「Melee Damage on Heavy
            # Attack」（一击必杀类）「only applies when the attack is a Heavy Attack or Heavy Slam」
            _md = {k: v * _combo_tier for k, v in _md.items()}
            _mt *= _combo_tier
            _atk_spec = {**spec, "base_dmg": spec["base_dmg"] + spec["heavy_dmg"]}
        _pt, _pth, _pts, _ = _hit_from_damage(
            _md,
            _mt,
            _atk_spec,
            fac_table,
            faction,
            dr,
            viral_mult,
            mag_mult,
            n_types=_n_types,
            stance_mult=_st_mult,
            co_mode=_co_mode,
            # 范围段不吃 CO（wiki Condition_Overload_(Mechanic)）；直击类段（副开火/投掷…）照常；
            # wiki 标 CO Adding 的范围段例外（takes_condition_overload：灵化 Braton / Burston / Zylok）
            with_co=str(_atk.get("shot_type") or "") != "AoE"
            or bool(_inc_rad.get("takes_condition_overload")),
        )
        # 该段自己的暴击参数（充能投掷常比普通高，如 Xoris 22%/20%）
        # 段写明 0 就是 0（b8 批：葬铭「Uncharged AoE」crit_chance 0 被 `or cc_base` 回落成
        # 主段 0.48，卡面字段显示错；暴击期望因暴伤 1 不受影响）；缺字段才继承主段
        _cc_raw = cc_base if _atk.get("crit_chance") is None else float(_atk["crit_chance"]) / 100.0
        _cm_raw = float(_atk.get("crit_mult") or 0.0) or 1.0
        _mcc = _cc_raw * (1 + spec["crit_chance"] / 100.0)
        _mcm = modded_crit_multiplier(_cm_raw, spec["crit_dmg"], final_crit_bonus)
        _me = crit_expectation(_mcc, _mcm)
        _sig = _dmg_sig(_md)
        # 有出处的「不吃多重」（一次扳机一次爆炸）只来自灵化 radial 白名单（wiki「AoE does not scale off multishot」）
        _ms_row = ms if _inc_rad.get("takes_multishot", True) else 1.0
        if _orb_cap > 0:
            _ms_row = 1.0  # 拟成枪系：合并伤害 / 奇点 DoT 不吃多重；爆炸段在下面按 min(多重, 4)
        _row = {
            "name": _nm,
            "damage": _md,
            "total": _mt,
            "health": sum(_pth.values()),
            "shield": sum(_pts.values()),
            "health_crit": sum(_pth.values()) * _me,
            "per_type": _pth,
            "crit_cc": _mcc,
            "crit_exp": _me,
            "shot_type": _atk.get("shot_type"),
            "falloff": _atk.get("falloff"),
            "same_as_main": _sig == _main_sig and not _inc_rad,
            "in_total": _inc_aoe and (_sig != _main_sig or bool(_inc_rad)),
            "per_trigger_health": sum(_pth.values()) * _me * _ms_row,
        }
        if _inc_rad:
            _row["takes_multishot"] = bool(_inc_rad.get("takes_multishot", True))
            if _inc_rad.get("takes_condition_overload"):
                _row["takes_condition_overload"] = True
        mode_segments.append(_row)

    # 近战震地：**部分武器**在 attacks 里带 "Slam Attack"（那是最准的），
    # 其余按 wiki 公式估算（b8 批）：wiki Melee §Slam Attack「Slam attacks deal 2x weapon damage
    # (3x for Heavy Slams), with a single element base damage composition (Impact typically, and
    # Blast for Heavy Slams, but the element can vary depending on the weapon)」——wiki
    # Module:Weapons/data/melee 的 Slam / Heavy Slam Attack 逐把核对：2× 210/211、3× 208/211。
    # 修前用 WFCD 顶层 slamAttack / heavySlamAttack（旧版 3× / 4×：Kronen Prime 重击震地 848，
    # wiki 636 爆炸），且重击震地不乘连击倍率。类型按 wiki 典型（冲击 / 爆炸；投掷类沿用电击），
    # 约 66 把与典型不同（wiki 模块逐把列出），未逐把建表 ⇒ 仍标「估算」。
    _has_slam = any("slam" in (m.get("name") or "").lower() for m in mode_segments)
    _wtot = float(dmg.get("total") or 0.0)
    if (
        not native_normal_only
        and not _has_slam
        and _wtot > 0
        and (weapon.get("slamAttack") or weapon.get("heavySlamAttack"))
    ):
        _slam_type = "electricity" if weapon.get("throwDamage") else "impact"
        _hslam_type = "electricity" if weapon.get("throwDamage") else "blast"
        _hspec_slam = {**spec, "base_dmg": spec["base_dmg"] + spec["heavy_dmg"]}
        for _lbl, _sv, _ty, _sp in (
            (ui("damage.calculate_for_card.slam_attack_est"), 2.0 * _wtot, _slam_type, spec),
            # 重击震地 = 3× 武器伤害 × 重击连击倍率，吃「重击伤害」加成（同上 attacks 段口径）
            (
                ui("damage.calculate_for_card.heavy_slam_est"),
                3.0 * _wtot * _combo_tier,
                _hslam_type,
                _hspec_slam,
            ),
        ):
            _sd = {_ty: _sv}
            _pt, _pth, _pts, _ = _hit_from_damage(
                _sd,
                _sv,
                _sp,
                fac_table,
                faction,
                dr,
                viral_mult,
                mag_mult,
                n_types=_n_types,
                stance_mult=_st_mult,
                co_mode=_co_mode,
            )
            mode_segments.append(
                {
                    "name": _lbl,
                    "damage": _sd,
                    "total": _sv,
                    "health": sum(_pth.values()),
                    "shield": sum(_pts.values()),
                    "health_crit": sum(_pth.values()) * e_body,
                    "per_type": _pth,
                    "crit_cc": cc,
                    "crit_exp": e_body,
                    "shot_type": "AoE",
                    "falloff": None,
                    "same_as_main": False,
                }
            )

    # ---- 结构化额外段（范围/集束，wiki 生成）：与 attacks 段同规则并入 ----
    # warframe-items 的 attacks 对爆炸武器常缺 radial 明细，weapon_attacks 的 radial
    # 块（伤害向量/自带宽高暴击/R 半径/衰减/是否吃多重）更完整。按伤害
    # 签名去重，避免与上面 attacks 的段重复。
    _wa = _weapon_attacks_rec(weapon)
    if _form_kind != "default":
        # 选了形态（灵化 / 副开火 / 蓄力 …）：原型的结构化段是**原型**一次扳机的阶段，不参与；
        # 换成该形态自己的（weapon_attacks.json forms，2026-10-10 第三批）。灵化形态没有
        # forms 记录（无额外段）⇒ 空，与修前一致。
        _wa = _form_rec
    _by_sig = {_dmg_sig(m.get("damage")): m for m in mode_segments}
    _seen_sig = set(_by_sig) | {_main_sig}
    # 段暴击 = 段自带值 + 进化 / 回响带来的基础暴击增量。增量的参照是**当前形态**未改造的
    # 面板（默认 = 库值；灵化 = incarnon_forms；副开火等 = forms 主段）—— 段的值本身已是
    # 该形态的（缺省继承该形态直击段），不能再加一次形态差。
    _ref = _weapon_lib
    if _form_kind == "incarnon":
        _ref = _inc_this or _weapon_lib
    elif _form_kind != "default":
        _ref = _form_rec.get("main") or _weapon_lib
    _cc_delta = float(weapon.get("criticalChance") or 0.0) - float(
        _ref.get("criticalChance") or 0.0
    )
    _cm_delta = float(weapon.get("criticalMultiplier") or 1.0) - float(
        _ref.get("criticalMultiplier") or 1.0
    )
    _head_skipped = []
    for _seg in _wa.get("segments") or []:
        if _seg.get("headshot_only") and not spec["headshot"]:
            # 只在爆头时触发的爆炸（Vectis 灵化 / Zymos 等，wiki「Headshot …」子攻击）：写「爆头」才计入
            _head_skipped.append(str(_seg.get("attack") or _seg.get("name") or ""))
            continue
        _sd = {
            k: float(v)
            for k, v in (_seg.get("damage") or {}).items()
            if isinstance(v, (int, float)) and v > 0 and k != "total"
        }
        if not _sd:
            continue
        # 段的「每次扳机」口径（2026-10-10 生成器批）：
        #   · takes_multishot 缺省吃多重，只有白名单（有出处）的 false 才会出现在数据里；
        #   · count = 集束子炸弹颗数（attacks 的 Cluster Bomb Contact/Explosion 是单颗值）；
        #   · takes_condition_overload = wiki 标吃 CO 的范围段 / 云团（「范围不吃 CO」的
        #     例外；桶别随武器 co_behavior）；
        #   · merge_only = 云团（lingering）：只给同签名 attacks 段带 CO，不建段、不进合计。
        _takes_ms = bool(_seg.get("takes_multishot", True))
        _count = float(_seg.get("count") or 1.0)
        _seg_co = bool(_seg.get("takes_condition_overload"))
        _merge_only = bool(_seg.get("merge_only"))
        _sig = _dmg_sig(_sd)
        # 爆头爆炸是直击之后另起的一个阶段（Vectis Prime 灵化：爆头爆炸与直击同为冰 150），不按签名去重
        if _sig in _seen_sig and not _seg.get("headshot_only"):
            # 已有同签名段：不重复建段，但它是默认开火的一个阶段 ⇒ 让那一段计入合计
            # （与主段同签名则就是主段本身，不另计）
            _dup = _by_sig.get(_sig)
            if _dup is not None and not _dup.get("same_as_main"):
                # 会改数值的字段合并到该 attacks 段上（修前只补衰减 / 半径展示元数据，
                # Trumna 等 wiki 标吃 CO 的范围段被 attacks 的「AoE 不吃 CO」吃掉）。
                # 段暴击仍取 attacks 段自己的。
                if _seg_co and str(_dup.get("shot_type") or "") == "AoE":
                    _pt, _pth, _pts, _ = _hit_from_damage(
                        _dup["damage"],
                        float(_dup.get("total") or 0.0),
                        spec,
                        fac_table,
                        faction,
                        dr,
                        viral_mult,
                        mag_mult,
                        n_types=_n_types,
                        stance_mult=_st_mult,
                        co_mode=_co_mode,
                        with_co=True,
                    )
                    _dup["health"] = sum(_pth.values())
                    _dup["shield"] = sum(_pts.values())
                    _dup["health_crit"] = _dup["health"] * float(_dup.get("crit_exp") or 1.0)
                    _dup["per_type"] = _pth
                if _seg_co:
                    _dup["takes_condition_overload"] = True
                if _merge_only:
                    _dup["per_trigger_health"] = float(_dup.get("health_crit") or 0.0) * ms
                    continue
                _dup["in_total"] = True
                _dup["takes_multishot"] = _takes_ms
                if _count != 1.0:
                    _dup["count"] = _count
                _dup["per_trigger_health"] = (
                    float(_dup.get("health_crit") or 0.0) * _count * (_seg_ms if _takes_ms else 1.0)
                )
                if _orb_cap > 0:
                    _dup["orb_premerge"] = _orb_cap
                if not _dup.get("falloff") and isinstance(
                    _seg.get("falloff_reduction"), (int, float)
                ):
                    _dup["falloff"] = {
                        "start": _seg.get("falloff_start_m"),
                        "end": _seg.get("radius_m"),
                        "reduction": float(_seg["falloff_reduction"]),
                    }
                if not _dup.get("radius_m") and _seg.get("radius_m"):
                    _dup["radius_m"] = _seg.get("radius_m")
            continue
        if _merge_only:
            continue  # 云团没有对应的 attacks 段：不凭空建段（只为 CO 标记而收）
        _seen_sig.add(_sig)
        _sv = float((_seg.get("damage") or {}).get("total") or sum(_sd.values()))
        _pt, _pth, _pts, _ = _hit_from_damage(
            _sd,
            _sv,
            spec,
            fac_table,
            faction,
            dr,
            viral_mult,
            mag_mult,
            n_types=_n_types,
            stance_mult=_st_mult,
            co_mode=_co_mode,
            with_co=_seg_co,  # 范围 / 集束默认不吃 CO，wiki 标明的例外才吃
        )
        # 段自带宽高暴击（与主段常不同）；进化/形态引入的基础暴击增量一并计入
        _cc_raw = float(_seg.get("criticalChance") or 0.0) + _cc_delta
        _cm_raw = float(_seg.get("criticalMultiplier") or 1.0) + _cm_delta
        _mcc = _cc_raw * (1 + spec["crit_chance"] / 100.0)
        _mcm = modded_crit_multiplier(_cm_raw, spec["crit_dmg"], final_crit_bonus)
        _me = crit_expectation(_mcc, _mcm)
        mode_segments.append(
            {
                "name": _seg.get("name") or ui("damage.calculate_for_card.radial_damage"),
                "damage": _sd,
                "total": _sv,
                "health": sum(_pth.values()),
                "shield": sum(_pts.values()),
                "health_crit": sum(_pth.values()) * _me,
                "per_type": _pth,
                "crit_cc": _mcc,
                "crit_exp": _me,
                # 子炸弹的接触命中不是范围伤害（按单体直击计）
                "shot_type": "Projectile" if _seg.get("id") == "cluster" else "AoE",
                # ★ 与 attacks 段同构（{start, end, reduction}）：结构化段给的是裸数字
                #   falloff_reduction（0–1，与 warframe-items 的 reduction 同义），
                #   原样塞进来会让 card_lines 的 .get 崩（Kuva Ayanga 等 9 把默认即崩）
                "falloff": (
                    {
                        "start": _seg.get("falloff_start_m"),
                        "end": _seg.get("radius_m"),
                        "reduction": float(_seg["falloff_reduction"]),
                    }
                    if isinstance(_seg.get("falloff_reduction"), (int, float))
                    else None
                ),
                "same_as_main": False,
                "in_total": True,
                "takes_multishot": _takes_ms,
                "takes_condition_overload": _seg_co,
                "count": _count,
                "radius_m": _seg.get("radius_m"),
                "per_trigger_health": (
                    sum(_pth.values()) * _me * _count * (_seg_ms if _takes_ms else 1.0)
                ),
            }
        )

    if _head_skipped:
        spec["notes"].append(
            ui(
                "damage.calculate_for_card.headshots_also_trigger_explosion_segments_add",
                value_1=ui("common.list_separator").join(_head_skipped),
            )
        )
    # 含段合计：主段每次扳机 + 同一扳机的其它阶段（in_total，见上方口径）
    _in_total = [m for m in mode_segments if m.get("in_total") and m.get("per_trigger_health")]
    _seg_sum = sum(float(m["per_trigger_health"]) for m in _in_total)
    segments_total = (
        {
            "main": health * ms * e_body,
            "segments": _seg_sum,
            "total": health * ms * e_body + _seg_sum,
            "n_segments": len(_in_total),
        }
        if _in_total
        else None
    )

    # 直击 0 的武器（Simulor 系主段 = Orb Launch，伤害全在范围段；b7 批）：DPS 按含段合计算，
    # 否则爆发 / 持续 DPS 恒为 0。含暴击值 = 含段合计（各段自带暴击期望），无暴击值 = 各段除去
    # 自己的暴击期望。其它武器的 DPS 口径不变（仍为主段；范围段见「含段合计（每次扳机）」）。
    dps_seg = None
    _main_base = sum(
        float(v)
        for k, v in dmg.items()
        if isinstance(v, (int, float)) and v > 0 and k != "total" and k.lower() not in _SKIP_TYPES
    )
    if _main_base <= 0 and segments_total:
        _nocrit = sum(
            float(m["per_trigger_health"]) / (float(m.get("crit_exp") or 1.0) or 1.0)
            for m in _in_total
        )
        _sus_ratio = _cycle_ratio  # 持续 / 爆发：与主段同一弹匣循环
        dps_seg = {
            "crit": segments_total["total"] * fire_rate_eff,
            "nocrit": _nocrit * fire_rate_eff,
            "sustained_crit": (
                segments_total["total"] * fire_rate_eff * _sus_ratio
                if _sus_ratio is not None
                else None
            ),
        }

    # 投掷（Glaive 类）：奋力一掷「连续投掷时每层 +X% 投掷伤害，最多 N 层」。
    # 投掷基础伤害取武器的 Throw 攻击（数据里单独存着），与普通攻击分开算。
    throw_info = None
    _td = float(spec.get("throw_dmg") or 0.0)
    _tw = weapon.get("throwDamage") or {}
    # ⚠️ 不同批次的数据里 throwDamage 有时带 total、有时只有各类型分量
    _tw_total = float(_tw.get("total") or 0.0) or sum(
        v
        for k, v in _tw.items()
        if isinstance(v, (int, float)) and v > 0 and k.lower() not in _SKIP_TYPES
    )
    if _td > 0 and _tw_total > 0:
        _cap = max(1, int(spec.get("throw_max_stacks") or 1))
        _stacks = max(0, min(int(spec.get("throw_stacks") or 0), _cap))
        _ratio = _tw_total / (dmg.get("total") or 1.0)
        _mult = 1 + _td * _stacks / 100.0
        throw_info = {
            "base": _tw_total,
            "per_stack": _td,
            "stacks": _stacks,
            "max_stacks": _cap,
            "mult": _mult,
            "health": health * _ratio * _mult,
            "health_crit": health * _ratio * _mult * e_body,
            "head": health * _ratio * _mult * e_head_crit * head_mult,
        }

    # 超宏 Overguard：不吃护甲与派系弱点/抗性，虚空 +50%，磁力加成
    og_info = None
    overguard_mode = spec.get("overguard_mode")
    if overguard_mode == "on" or (overguard_mode is None and spec.get("overguard")):
        flat = sum(per_type.values()) * fac_mod
        pool = spec.get("overguard")
        if pool is None or pool is True:
            pool = ((enemy or {}).get("base_overguard") or 0.0) * overguard_multiplier(level)
        damage = overguard_damage(flat, mag_mult, per_type)
        crit = damage * (e_head if spec["headshot"] else e_body)
        breaks = math.ceil(pool / crit) if pool and crit > 0 else None
        og_info = {"damage": damage, "crit": crit, "mag_mult": mag_mult, "pool": pool or None}
        if shots is not None and breaks:
            shots += breaks

    # Sentient 适应：按伤害占比前 N 个类型各吃 90/80/75/70% 抗性
    adapt_info = None
    if spec["adapt"]:
        _sum_h = sum(per_type_health.values())
        eff, resisted = adapt_damage(per_type_health, spec["adapt"])
        adapt_info = {
            "levels": min(len(ADAPT_RESIST), spec["adapt"]),
            "resisted": resisted,
            "factor": (eff / _sum_h) if _sum_h else 1.0,
        }

    return {
        "ok": True,
        "faction": faction,
        "level": level,
        "armor": armor,
        "dr": dr,
        "dr_raw": dr_raw,
        "armor_eff": armor_eff,
        "strip": strip,
        "strip_note": strip_note,
        "base_armor": base_armor,
        "per_type_health": per_type_health,
        "per_type_shield": per_type_shield,
        "health": health,
        "shield": shield,
        "head_health": health * e_head if spec["headshot"] else None,
        "headshot": spec["headshot"],
        "head_mult": head_mult,
        "head_src": head_src,
        "head_crit": head_crit,
        "head_crit_exp": e_head_crit,
        "head_crit_note": _hp["crit_note"],
        "head_formula": _hp["formula"],
        "crit_cc": cc,
        "crit_cm": cm,
        "crit_exp": e_body,
        "multishot_total": ms,
        "fire_rate": fire_rate,
        "fire_rate_eff": fire_rate_eff,
        "fire_note": fr_note,
        "per_trigger_health": health * ms,
        "dps": health * ms * fire_rate_eff,
        "dps_sustained": dps_sustained,
        "dps_seg": dps_seg,
        "galv_applied": spec.get("galv_applied") or [],
        "galv_mods": spec.get("galv_mods") or [],
        "magazine": magazine,
        "ammo_cost": _ammo_cost,
        "no_cycle": _no_cycle,
        "reload": reload_t,
        "pools": pools,
        "steel_path": spec["steel_path"],
        "dots": dots,
        "viral_mult": viral_mult,
        "mag_mult": mag_mult,
        "viral": spec["viral"],
        "magnetic": spec["magnetic"],
        "hit_weak": weak,
        "hit_resist": resist,
        "fac_weak": fac_weak,
        "fac_resist": fac_resist,
        "enemy": enemy,
        "hp": hp,
        "shield_hp": shield_hp,
        "shield_shots": n_shield,
        "shield_override": shield_override,
        "shots": shots,
        "base_level": base_level,
        "mods": spec.get("mods") or [],
        "physical": spec["physical"],
        "notes": spec.get("notes") or [],
        "unknown": spec.get("unknown") or [],
        "steady": ss,
        "steady_burst": ss_burst,  # 降速武器：短点射重置降速（起始射速）的实战 DPS
        "fire_rate_curve": _curve_kind,  # "spooldown" / "spoolup" / ""（卡面注明与计算同一判断）
        "form_kind": _form_kind,
        "heavy": heavy_info,
        "overguard": og_info,
        "stance": (
            {
                "name": _st.get("name"),
                "zh": _st.get("zh"),
                "combo": _st_combo.get("name"),
                "mult": _st_mult,
                "procs": _st_procs,
            }
            if _st
            else None
        ),
        "status_types": _n_types,
        "conditional": spec.get("conditional") or [],
        "adapt": adapt_info,
        "throw": throw_info,
        "modes": mode_segments,
        "segments_total": segments_total,
        "arcanes": spec.get("arcanes") or [],
        "crit_cc_heavy": cc_heavy,
        "crit_exp_heavy": e_heavy,
        # 实际参与计算的武器面板（已套形态/部署/进化/回响）。卡面头部必须读它：
        # 2026-10-09 修前头部读库值（拉特昂 Prime 普通形态 基伤 90 / 暴击 22%），而射速与
        # 全部数值按当时默认开的灵化形态（基础 50 / 射速 3.33）算 ⇒「射速 2.66（含 −20%）」
        # 看着像 4.17 被多乘了一次 −20%（同日默认已改回原型，见 _apply_incarnon_form）。
        "weapon_eff": weapon,
    }


_NOTE_ZH = (
    ("Fire Rate cannot be modified", "射速不可修改"),
    ("Only compatible with Semi-Auto Trigger", "仅限半自动扳机"),
    ("Only compatible with Semi-Auto", "仅限半自动"),
)


def _note_zh(note: str) -> str:
    """MOD 的使用限制说明在游戏数据里是英文，翻一下常用几条。"""
    out = note
    for en, zh in _NOTE_ZH:
        out = out.replace(en, zh)
    return out.replace(". ", "；").rstrip(".").strip()


# ---------------------------------------------------------------------------
# 异常状态表 / 近战连击 / Sentient 适应（数据源：英文 wiki，2026-09-16 抓取）
# ---------------------------------------------------------------------------
STATUS_TABLE: dict[str, dict] = {
    #  dur：单层持续时间(s)；max：层数上限（None = 不限）；ratio：DoT 每秒系数
    # 冲击 6s（wiki Damage/Impact_Damage）。
    # 2026-10-10 由 1.0 订正；冲击层数在稳态模型里不参与任何数值（只影响处决阈值），改动不动数。
    "impact": {"dur": 6.0, "max": 5},
    "puncture": {"dur": 10.0, "max": 5},
    "slash": {"dur": 6.0, "max": None, "ratio": 0.35, "bypass_armor": True},
    "heat": {"dur": 6.0, "max": None, "ratio": 0.50},
    "cold": {"dur": 6.0, "max": 10},
    "electricity": {"dur": 6.0, "max": None, "ratio": 0.50},
    "toxin": {"dur": 6.0, "max": None, "ratio": 0.50, "bypass_shield": True},
    "blast": {"dur": 1.5, "max": 10, "ratio": 0.30, "instant": True},
    "corrosive": {"dur": 8.0, "max": 10},
    "gas": {"dur": 6.0, "max": 10, "ratio": 0.50},
    "magnetic": {"dur": 6.0, "max": 10},
    "radiation": {"dur": 12.0, "max": 10},
    "viral": {"dur": 6.0, "max": 10},
    "void": {"dur": 3.0, "max": None},
    "tau": {"dur": 8.0, "max": 10},
}


# Sentient 适应：血线 25/45/65/80% 各适应一次，按「打得最多的类型」排序取抗性
ADAPT_RESIST = (0.90, 0.80, 0.75, 0.70)


OVERGUARD_VOID_BONUS = 0.50  # 超宏：虚空 +50%，其余类型不吃派系倍率


# 冰冻（wiki Damage/Cold_Damage）
FROZEN_STACKS = 10  # 第 10 层冰 ⇒ 冻结


FROZEN_SECONDS = 3.0  # 冻结持续


FROZEN_THAW_STACKS = 3  # 解冻后剩 3 层


FROZEN_CM_BONUS = 1.0  # 冻结期间暴伤 +1.0x（替换阶梯的 +0.5，不叠加）


def status_procs_per_sec(fire_rate: float, multishot: float, chance: float) -> float:
    """每秒异常触发次数 = 射速 × 多重 × 触发率（多重弹片各自判定）。"""
    return max(0.0, fire_rate) * max(0.0, multishot) * max(0.0, chance)


def _stack_multiplier(base: float, step: float, stacks: int, cap: int = 10) -> float:
    """病毒/磁力那类「首层 +base，之后每层 +step」的加伤倍率。"""
    n = min(cap, max(0, int(stacks)))
    if n <= 0:
        return 1.0
    return 1.0 + base + step * (n - 1)


def steady_state_dps(
    per_type: dict[str, float],
    base_after: float,
    fac_mod: float,
    fac_table: dict,
    faction: str,
    procs_per_sec: float,
    status_mult: float,
    crit_cc: float,
    crit_cm: float,
    head_mult: float,
    multishot_total: float,
    fire_rate: float,
    spec: dict,
    strip_explicit: float = 0.0,
    head_crit: bool = False,
    head_landing: float = 1.0,
    head_cc: float = 0.0,
) -> dict:
    """异常稳态模型：把「持续打同一目标」的实战 DPS 拆成 直伤 + DoT 两部分。

    这是**稳态近似**：假设目标已经在挨打（病毒/腐蚀层数已建立、DoT 已叠满），
    不模拟前几秒的爬升，也不模拟目标死亡/换目标。Proc 类型按伤害占比分配
    （wiki：proc 类型由伤害分布决定）。

    Returns:
        含 `dps_total` / `dps_direct` / `dps_dot` / 层数与剥甲细节 的 dict。
    """
    total = sum(v for v in per_type.values() if v > 0)
    if total <= 0 or procs_per_sec <= 0:
        return {"procs_per_sec": procs_per_sec, "dps_total": None}

    # 每个伤害类型的 proc 频率
    rate = {k: procs_per_sec * (v / total) for k, v in per_type.items() if v > 0}

    def stacks_of(el: str) -> float:
        cfg = STATUS_TABLE.get(el)
        if not cfg:
            return 0.0
        r = rate.get(el, 0.0)
        active = r * cfg["dur"]
        if cfg["max"] is not None:
            active = min(cfg["max"], active)
        return active

    # ① 病毒 / 磁力：层数 → 加伤倍率
    viral_stacks = max(stacks_of("viral"), spec.get("viral", 0))
    viral_mult = _stack_multiplier(VIRAL_BASE, VIRAL_STEP, viral_stacks)
    mag_stacks = max(stacks_of("magnetic"), spec.get("magnetic", 0))
    mag_mult = _stack_multiplier(MAGNETIC_BASE, MAGNETIC_STEP, mag_stacks)

    # ② 腐蚀（8s / 10 层，26%+6%/层，封顶 80%）与火（逐步剥 50%）
    cor_stacks = max(stacks_of("corrosive"), spec.get("corrosive", 0))
    strip = _corrosive_strip(cor_stacks)
    if spec.get("heat_strip") or rate.get("heat", 0.0) > 0:
        strip = 1 - (1 - strip) * (1 - HEAT_STRIP)
    # 指定的状态与武器触发共用层数上限，只有独立的额外剥甲才再乘一次。
    strip = 1 - (1 - strip) * (1 - max(0.0, min(1.0, strip_explicit)))
    armor_ss = float(spec.get("_armor") or 0.0) * (1 - strip)
    dr_ss = damage_reduction(armor_ss) if armor_ss > 0 else 0.0

    # ③ 冰 +0.5 暴伤、穿刺 +25% 暴率（封顶，加法叠加在 MOD 之后）
    cold_stacks = stacks_of("cold")
    cm_bonus = 0.0
    frozen_share = 0.0
    if cold_stacks >= FROZEN_STACKS:
        # ★ 满 10 层 = 冻结（2026-10-10 修）：wiki Damage/Cold_Damage「On the 10th stack,
        #   enemies become Frozen for 3 seconds … increasing the Critical Damage Multiplier
        #   bonus to +1.0x. After the Frozen effects wears off, 3 Cold stacks will remain」+
        #   「Frozen enemies cannot receive additional Cold stacks」；同页暴伤 +1.0x **替换**
        #   9 层的 +0.50x、不作用于范围伤害。
        #   稳态 = 循环「冻结 3s（+1.0）→ 解冻剩 3 层 → 再挨 7 次冰触发爬回 10 层」：
        #   爬升段每层停留 1/r 秒、值 = 阶梯 3..9 层（0.20..0.50，和 2.45）。冻结期间命中照常
        #   （伤害与时间成正比，暴击期望对暴伤线性）⇒ 按时间加权平均：
        #     (3×1.0 + 2.45/r) / (3 + 7/r)，r = 冰触发/秒（r×6 ≥ 10 时爬升 7/r ≤ 4.2s < 6s，
        #   解冻剩下的 3 层不会先过期，循环成立）。修前封顶 +0.5（从不冻结）。
        r_cold = rate.get("cold", 0.0)
        climb = (FROZEN_STACKS - FROZEN_THAW_STACKS) / r_cold
        ladder = sum(
            0.1 + 0.05 * (k - 1) for k in range(FROZEN_THAW_STACKS, FROZEN_STACKS)
        )  # 3..9 层
        cycle = FROZEN_SECONDS + climb
        cm_bonus = (FROZEN_SECONDS * FROZEN_CM_BONUS + ladder / r_cold) / cycle
        frozen_share = FROZEN_SECONDS / cycle
    elif cold_stacks >= 1:
        cm_bonus = min(0.5, 0.1 + 0.05 * (cold_stacks - 1))
    pun_stacks = stacks_of("puncture")
    cc_bonus = min(0.25, 0.05 * pun_stacks) if pun_stacks >= 1 else 0.0
    e_crit_ss = crit_expectation(crit_cc + cc_bonus, crit_cm + cm_bonus)
    # 直击和由它触发的 DoT 共用选定命中部位的暴击期望。
    _head_crit_ratio = (
        crit_expectation(
            crit_cc + cc_bonus + head_cc, (2.0 if head_crit else 1.0) * (crit_cm + cm_bonus)
        )
        / e_crit_ss
        if (head_crit or head_cc) and e_crit_ss
        else 1.0
    )

    # ④ 直伤（稳态层数下的白字 × 稳态暴击 × 病毒）
    direct = 0.0
    for k, v in per_type.items():
        vm = fac_table.get(k, {}).get(faction, 1.0)
        d = v * fac_mod * vm
        direct += _after_armor(d, dr_ss)
    hit_mult = head_mult * _head_crit_ratio if spec.get("headshot") else 1.0
    direct_dps = direct * viral_mult * e_crit_ss * multishot_total * fire_rate * hit_mult

    # ⑤ DoT 流：每种异常单独的「活跃层数 × 每秒每层伤害」
    # 火焰单例累加（2026-10-10 第三批，见 FIRE_SECONDS_DEFAULT 的口径）：开火 T 秒内的平均层数
    fire_seconds = float(spec.get("fire_seconds") or FIRE_SECONDS_DEFAULT)
    r_heat = rate.get("heat", 0.0)
    heat_refreshed = r_heat * STATUS_TABLE["heat"]["dur"] >= 1.0
    heat_stacks = (
        r_heat * (fire_seconds / 2.0) if heat_refreshed else r_heat * STATUS_TABLE["heat"]["dur"]
    )
    dots_detail: dict[str, float] = {}
    dot_dps = 0.0
    for el, cfg in STATUS_TABLE.items():
        ratio = cfg.get("ratio")
        if not ratio or rate.get(el, 0.0) <= 0:
            continue
        vm = fac_table.get(el, {}).get(faction, 1.0)
        per_stack = (
            base_after
            * ratio
            * fac_mod
            * fac_mod
            * vm
            * status_mult
            * e_crit_ss
            * _dot_elem_bracket(el, spec)
        )
        if spec.get("headshot"):
            per_stack *= hit_mult
            if el in DOT_HEAD_LANDING:  # 电/毒气落点层（见 DOT_HEAD_LANDING）
                per_stack *= head_landing
        if cfg.get("instant"):  # 爆炸：1.5s 后一次性结算
            contribution = rate[el] * per_stack
        else:
            active = heat_stacks if el == "heat" else rate[el] * cfg["dur"]
            if cfg["max"] is not None:
                active = min(cfg["max"], active)
            contribution = active * per_stack
        if not cfg.get("bypass_armor"):
            contribution *= 1 - dr_ss
        dots_detail[el] = contribution * viral_mult
        dot_dps += contribution * viral_mult

    return {
        "procs_per_sec": procs_per_sec,
        "viral_stacks": viral_stacks,
        "viral_mult": viral_mult,
        "mag_stacks": mag_stacks,
        "mag_mult": mag_mult,
        "corrosive_stacks": cor_stacks,
        "strip": strip,
        "dr": dr_ss,
        "cold_stacks": cold_stacks,
        "cm_bonus": cm_bonus,
        "frozen_share": frozen_share,
        "puncture_stacks": pun_stacks,
        "cc_bonus": cc_bonus,
        "crit_exp": e_crit_ss,
        "dps_direct": direct_dps,
        "dps_dot": dot_dps,
        "dps_total": direct_dps + dot_dps,
        "dots_detail": dots_detail,
        "fire_seconds": fire_seconds,
        "heat_stacks": heat_stacks if r_heat > 0 else 0.0,
        "heat_refreshed": heat_refreshed,
    }


def overguard_damage(per_type_flat: float, mag_mult: float, per_type: dict[str, float]) -> float:
    """对超宏（Overguard）伤害：不吃护甲减免、不吃派系倍率，虚空 +50%。

    wiki《Overguard》：neutral to all damage types except +50% from Void；
    Magnetic 对其加伤与护盾同理；免疫异常状态（因此病毒/剥甲/DoT 都不作用于它）。
    """
    void_share = per_type.get("void", 0.0)
    total = sum(v for k, v in per_type.items() if k != "void")
    dmg = total + void_share * (1 + OVERGUARD_VOID_BONUS)
    return dmg * mag_mult


def adapt_damage(per_type: dict[str, float], levels: int) -> tuple[float, dict]:
    """Sentient 适应：按伤害占比从高到低，前 N 个类型各吃 90/80/75/70% 抗性。

    wiki《Sentient》：血线 25/45/65/80% 各适应一次，最多 4 种；
    每次抗性 = 90/80/75/70%（依次递减）。虚空伤害可重置适应（卡面提示）。
    """
    levels = max(0, min(len(ADAPT_RESIST), int(levels)))
    order = sorted((k for k, v in per_type.items() if v > 0), key=lambda k: -per_type[k])
    resisted = {}
    remaining = dict(per_type)
    for i, k in enumerate(order[:levels]):
        r = ADAPT_RESIST[i]
        resisted[k] = r
        remaining[k] = remaining[k] * (1 - r)
    return sum(remaining.values()), resisted


def damage_disclaimer() -> str:
    """免责声明（按当前语言）。"""
    return ui("damage.disclaimer")


# 持续 DPS 考虑凤殁灵化的降速和其他武器的起转。
# 起转发数取英文 Wiki 的 Spool 字段。其余起转参数仅在 Wiki 有数据时采用。
# Zylok 的第二发在松开扳机时打出，间隔随按住时长变化。
_FIRE_RATE_SPOOL_SHOTS = {
    "Gorgon": 9,
    "Gorgon Wraith": 6,
    "Prisma Gorgon": 7,
    "Soma": 6,
    "Soma Prime": 4,
    "Supra": 5,
    "Supra Vandal": 4,
    "Kohm": 5,
    "Kuva Kohm": 5,
    "Kohmak": 4,
    "Twin Kohmak": 11,
    "Aksomati": 6,
    "Aksomati Prime": 11,
    "Secura Dual Cestra": 5,
    "Tenora": 9,
    "Tenora Prime": 9,
    "Grattler": 4,
    "Phaedra": 11,
    "Imperator Vandal": 16,
}


# 起转（只在默认形态）：武器名 → (第 1 发射速 %, 每发增加百分点, wiki oldid)。英文 wiki 各武器页
# Characteristics「Fire rate starts at X% of the listed value, and increases by Y% per shot」；第 k 发射速 =
# min(100%, X + Y×(k−1))，按此式到满速的发数与上表 wiki Spool 一致（数值按原文 13.33 / 3.11 抄写，满速那发
# 差 0.02% 以内）。例外：Secura Dual Cestra 原文同句写 5 发满速，按式要第 6 发 —— 按式算。
# 不建模：Aksomati Prime（wiki 正文未写比例）；Kohm / Kuva Kohm / Kohmak / Twin Kohmak（起转同时改弹片数与每发
#   耗弹 —— Kohmak / Twin Kohmak 页「each consecutive shot adds an additional pellet」「1.67 ammo per shot at full
#   spool-up」，只建射速会错）。
_FIRE_RATE_SPOOLUP = {
    "Gorgon": (20, 10.667, 2816881),
    "Gorgon Wraith": (20, 16, 2816882),
    "Prisma Gorgon": (20, 13.33, 2816883),
    "Soma": (25, 15, 2816891),
    "Soma Prime": (25, 30, 2819758),
    "Supra": (10, 22.5, 2814719),
    "Supra Vandal": (40, 20, 2785484),
    "Aksomati": (25, 15, 2789988),
    "Secura Dual Cestra": (60, 8, 2784073),
    "Tenora": (40, 7.5, 2791908),
    "Tenora Prime": (40, 7.5, 2791909),
    "Grattler": (40, 20, 2817556),
    "Phaedra": (50, 5, 2817554),
    "Imperator Vandal": (53.33, 3.11, 2817555),
}


_DUPLEX = {"Zylok", "Zylok Prime"}


# 持续开火降速（只在灵化形态）：武器名 → (降到底所需发数, 最终射速比例)。
# wiki Phenmor「Fire rate decreases from 100% to 60% over 51 shots as the trigger is held」
# 「Spool resets once the player stops firing」。建模：已打出 n 发后射速 = 满速 ×
# (1 − (1 − 比例) × min(n, 发数) / 发数)，持续 DPS 按住扳机打空整个弹池；爆发 DPS 按起始射速。
_FIRE_RATE_SPOOLDOWN = {"Phenmor": (51, 0.60)}


def ramp_hold_seconds(shots: float, fire_rate: float, rate_at) -> float:
    """按住扳机连射 ``shots`` 发的用时；``rate_at(n)`` = 已打出 n 发后的射速比例（第 n+1 发用它）。"""
    n_full = int(shots)
    t = sum(1.0 / (fire_rate * rate_at(n)) for n in range(n_full))
    rest = shots - n_full  # 弹池非整数发（每发耗弹非整数）时的零头
    if rest > 0:
        t += rest / (fire_rate * rate_at(n_full))
    return t


def spooldown_hold_seconds(shots: float, fire_rate: float, ramp_shots: int, floor: float) -> float:
    """按住扳机连射 ``shots`` 发的用时（逐发降速，见 _FIRE_RATE_SPOOLDOWN）。"""
    return ramp_hold_seconds(
        shots, fire_rate, lambda n: 1.0 - (1.0 - floor) * min(n, ramp_shots) / ramp_shots
    )


def spoolup_rate_at(start_pct: float, inc_pct: float):
    """起转曲线：已打出 n 发后的射速比例 = min(1, (起始 + 增量 × n) / 100)。"""
    return lambda n: min(1.0, (start_pct + inc_pct * n) / 100.0)


def fire_rate_curve(weapon_lib: dict, spec: dict, form_kind: str):
    """该武器当前形态的逐发射速曲线 → (rate_at, "spooldown" / "spoolup")；没有曲线返回 (None, "")。"""
    name = str((weapon_lib or {}).get("name") or "")
    if spec.get("form") == "incarnon":
        if name in _FIRE_RATE_SPOOLDOWN:
            _n, _floor = _FIRE_RATE_SPOOLDOWN[name]
            return (lambda n: 1.0 - (1.0 - _floor) * min(n, _n) / _n), "spooldown"
        return None, ""
    if form_kind == "default" and name in _FIRE_RATE_SPOOLUP:
        _st, _inc, _ = _FIRE_RATE_SPOOLUP[name]
        return spoolup_rate_at(_st, _inc), "spoolup"
    return None, ""


def _fire_rate_ramp_note(weapon: dict, spec: dict, res: Optional[dict] = None) -> str:
    """射速曲线武器的持续 DPS 注明（没有曲线返回空串）。起转类只在默认形态注明（曲线只建在默认形态）。"""
    name = str((weapon or {}).get("name") or "")
    _default = (res or {}).get("form_kind", "default") == "default" and spec.get(
        "form"
    ) != "incarnon"
    if spec.get("form") == "incarnon" and name in _FIRE_RATE_SPOOLDOWN:
        _n, _floor = _FIRE_RATE_SPOOLDOWN[name]
        return ui(
            "damage.fire_rate_ramp_note.incarnon_form_while_trigger_is_held",
            n=_n,
            floor=f"{_floor:.0%}",
        )
    if name in _FIRE_RATE_SPOOLUP and _default:
        _st, _inc, _ = _FIRE_RATE_SPOOLUP[name]
        _k = 1
        while _k < 200 and _st + _inc * (_k - 1) < 100 - 0.05:
            _k += 1
        return ui(
            "damage.fire_rate_ramp_note.spools_up_when_firing_shot_at",
            st=f"{_st:g}",
            inc=f"{_inc:g}",
            k=_k,
        )
    if name in _FIRE_RATE_SPOOL_SHOTS and _default:
        return ui(
            "damage.fire_rate_ramp_note.weapon_spools_up_when_firing_reaching",
            value_1=_FIRE_RATE_SPOOL_SHOTS[name],
        )
    if name in _DUPLEX and spec.get("form") != "incarnon":
        return ui("damage.fire_rate_ramp_note.duplex_trigger_first_shot_fires_on")
    return ""


def _armor_suffix(res):
    if res["armor"] <= 0:
        return ui("damage.target.unarmored")
    suffix = ui("damage.target.reduction", reduction=f"{res.get('dr_raw', res['dr']) * 100:.1f}")
    if res["armor"] >= 2700:
        suffix += ui("damage.target.armor_cap")
    return suffix


def _reloadless_note(weapon, ammo_cost):
    if ammo_cost <= 0:
        return ui("damage.cadence.no_ammo")
    if weapon.get("noReload"):
        return ui("damage.cadence.no_reload")
    if nock_only(weapon):
        return ui("damage.cadence.nock")
    return ui("damage.cadence.bow")


def card_lines(weapon: dict, spec: dict, res: dict, alts: Optional[list] = None) -> list[str]:
    """伤害计算卡的正文行（独立成模块函数：便于离线渲染探针与测试复用）。

    U36 抗性重构后，元素之间的差异只有两处：**派系弱点 ±50%** 与**异常状态**
    （病毒/磁力加伤、腐蚀与火剥甲、DoT）。卡面把这两处显式写出来，
    免得用户以为「换了元素数值却一样」是算错了。
    """
    _en = i18n.current_lang() != "zh"
    _sep = ui("common.list_separator")
    if res and res.get("ok") is False:  # 绝不返回空：出错也要有卡面
        out = [
            ui(
                "damage.card_lines.reason",
                value_1=(res.get("error") or ui("damage.error.missing_data")),
            )
        ]
        if res.get("unknown"):
            out.append(
                ui(
                    "damage.card_lines.unrecognized_ignored",
                    value_1=ui("common.list_separator").join(res["unknown"]),
                )
            )
        out.append(
            ui(
                "damage.card_lines.how_to_fix",
                value_1=(res.get("help") or ui("damage.error.help")),
            )
        )
        return out
    # 头部与「面板口径」都按**实际参与计算**的面板（形态/进化已套用），库值只取名字与 MR
    pw = res.get("weapon_eff") or weapon or {}
    melee = weapon.get("category") == "Melee"
    hit_label = ui("damage.card_lines.per_hit") if melee else ui("damage.card_lines.per_shot")
    rate_label = attack_rate_label(melee)
    dt = pw.get("damage") or {}
    base_parts = _sep.join(
        f"{_ty(k)}{round(v, 1):g}"
        for k, v in dt.items()
        if isinstance(v, (int, float))
        and v > 0
        and k not in ("total", "cinematic", "shieldDrain", "healthDrain", "energyDrain")
    )
    if _en and not i18n.uses_tc_pack():
        # 英文名称与数值之间要有空格（"Impact 5, Slash 10"）
        base_parts = ", ".join(
            f"{_ty(k)} {round(v, 1):g}"
            for k, v in dt.items()
            if isinstance(v, (int, float))
            and v > 0
            and k not in ("total", "cinematic", "shieldDrain", "healthDrain", "energyDrain")
        )
    mod_bits = []
    if spec["base_dmg"]:
        mod_bits.append(ui("damage.card_lines.base_dmg", base_dmg=f"{spec['base_dmg']:+g}"))
    if spec["multishot"]:
        mod_bits.append(ui("damage.card_lines.multishot", multishot=f"{spec['multishot']:g}"))
    if spec["crit_chance"]:
        mod_bits.append(ui("damage.card_lines.crit_chance", crit_chance=f"{spec['crit_chance']:g}"))
    if spec["crit_dmg"]:
        mod_bits.append(ui("damage.card_lines.crit_dmg", crit_dmg=f"{spec['crit_dmg']:g}"))
    if final_crit_bonus := spec.get("final_crit_multiplier_bonus"):
        mod_bits.append(
            ui("damage.card_lines.final_crit_mult", final_crit_bonus=f"{final_crit_bonus:g}")
        )
    if spec["faction_dmg"]:
        mod_bits.append(ui("damage.card_lines.faction", faction_dmg=f"{spec['faction_dmg']:g}"))
    _singles = spec.get("singles") or {}
    for el, pct in _singles.items():
        mod_bits.append(
            ui(
                "damage.card_lines.value",
                value_1=(TYPE_ZH.get(el, el) if i18n.current_lang() == "zh" else _ty(el)),
                pct=f"{pct:g}",
            )
        )
    if len(_singles) > 1 and res.get("pools"):
        # 顺带标出合成结果，免得用户以为「火90冰30」是两项独立伤害
        mod_bits.append(
            ui(
                "damage.card_lines.combined",
                value_1=(
                    "、".join((f"{TYPE_ZH.get(k, k)}+{v:g}%" for k, v in res["pools"].items()))
                    if i18n.current_lang() == "zh"
                    else ", ".join((f"{_ty(k)} +{v:g}%" for k, v in res["pools"].items()))
                ),
            )
        )
    for el, pct in res["physical"].items():
        mod_bits.append(
            ui(
                "damage.card_lines.value",
                value_1=(TYPE_ZH.get(el, el) if i18n.current_lang() == "zh" else _ty(el)),
                pct=f"{pct:g}",
            )
        )
    if spec.get("headshot_bonus"):
        mod_bits.append(
            ui("damage.card_lines.headshot_mult", headshot_bonus=f"{spec['headshot_bonus']:g}")
        )
    cc = pw.get("criticalChance") or 0.0
    cm = pw.get("criticalMultiplier") or 1.0
    ms = pw.get("multishot") or 1
    # 基础与终值之间用随包字体具备的箭头；U+25B8 在四款 Noto CJK 字体均缺字。
    _fr_base = float(pw.get("fireRate") or 0.0)
    _fr_txt = f"{res['fire_rate']:.2f}".rstrip("0").rstrip(".")
    if _fr_base and abs(_fr_base - res["fire_rate"]) > 1e-6:
        _fr_txt = f"{_fr_base:.2f}".rstrip("0").rstrip(".") + " → " + _fr_txt
    if not _fr_base and not res["fire_rate"]:
        _fr_txt = "—"  # Lanka：wiki 面板射速 math.huge（不限），节奏全由蓄力决定
    _fr_eff = res.get("fire_rate_eff")
    if _fr_eff is not None and abs(_fr_eff - res["fire_rate"]) > 1e-6:
        # 点射 / 蓄力：面板射速 ≠ 每秒有效射弹数（DPS 用后者，算式见备注）
        rate_unit = ui("damage.card_lines.attacks") if melee else ui("damage.card_lines.shots")
        _fr_txt += ui("damage.card_lines.effective", fr_eff=f"{_fr_eff:.3g}", rate_unit=rate_unit)

    ssr = res.get("steady") or {}
    crit_exp = res["crit_exp"]
    pt = res["per_trigger_health"]
    head = res["headshot"]
    location_mult = res["head_mult"] if head else 1.0
    location_crit = res["head_crit_exp"] if head else crit_exp
    dps = res["dps"] * location_mult
    _dseg = res.get("dps_seg")

    # ==================================================================
    # 行文法（2026-10-11 卡片改版）：卡首 KV 答案 → 单发 → 专项 → 输入回显 → 分段表 → 注脚
    # ==================================================================
    # —— 卡首答案（≤4 行）：实战 / 爆发 / 持续 DPS + 击杀 ——
    kv: list[str] = []
    kv.append(ui("damage.card_lines.built_in_estimate"))
    if set(spec.get("combat_options", ())) - {"comboTier", "weaponAiming"}:
        kv.append(ui("damage.card_lines.manual_range_spread_armor_strip_settings"))
    if spec.get("combat_options", {}).get("weaponAiming"):
        kv.append(ui("damage.card_lines.aiming_effects_use_standalone_engine"))
    if ssr.get("dps_total"):
        kv.append(
            ui(
                "damage.card_lines.practical_dps_direct_dot",
                dps_total=f"{ssr['dps_total']:.0f}",
                dps_direct=f"{ssr['dps_direct']:.0f}",
                dps_dot=f"{ssr['dps_dot']:.0f}",
            )
        )
    _ssb = res.get("steady_burst") or {}
    if _ssb.get("dps_total"):
        kv.append(
            ui(
                "damage.card_lines.practical_dps_short_bursts_reset_drop",
                dps_total=f"{_ssb['dps_total']:.0f}",
                dps_direct=f"{_ssb['dps_direct']:.0f}",
                dps_dot=f"{_ssb['dps_dot']:.0f}",
            )
        )
    if _dseg:
        # 直击 0（Simulor 系，b7 批）：DPS 按含段合计（各段自带暴击期望）
        kv.append(
            ui(
                "damage.card_lines.burst_dps_crit_direct_hit_summed",
                crit=f"{_dseg['crit']:.0f}",
                value_2=(
                    ui("damage.hit.no_crit_suffix", damage=f"{_dseg['nocrit']:.0f}")
                    if abs(_dseg["crit"] - _dseg["nocrit"]) > 1e-9
                    else ""
                ),
            )
        )
    else:
        kv.append(
            ui(
                "damage.card_lines.burst_dps_crit",
                value_1=f"{dps * location_crit:.0f}",
                value_2=(
                    ui("damage.hit.no_crit_suffix", damage=f"{dps:.0f}")
                    if location_crit != 1.0
                    else ""
                ),
            )
        )
    if _dseg:
        _sus = _dseg.get("sustained_crit")
    else:
        _sus = (
            res["dps_sustained"] * location_mult * location_crit
            if res.get("dps_sustained")
            else None
        )
    if _sus:
        _ac = float(1.0 if res.get("ammo_cost") is None else res["ammo_cost"])
        if res.get("no_cycle"):
            kv.append(
                ui(
                    "damage.card_lines.sustained_dps",
                    sus=f"{_sus:.0f}",
                    value_2=(_reloadless_note(pw, _ac)),
                )
            )
        else:
            kv.append(
                ui(
                    "damage.card_lines.sustained_dps_reload_cycle",
                    sus=f"{_sus:.0f}",
                    value_2=(
                        ui(
                            "damage.cadence.ammo_cost",
                            magazine=f"{res['magazine']:g}",
                            ammo=f"{_ac:g}",
                            shots=f"{res['magazine'] / _ac:.3g}",
                        )
                        if _ac != 1.0
                        else ui("damage.cadence.magazine", size=f"{res['magazine']:.0f}")
                    ),
                    reload=f"{res['reload']:.1f}",
                )
            )
    _ramp = _fire_rate_ramp_note(weapon, spec, res)
    if _ramp and _sus:
        kv.append(_ramp)
    if res.get("hp") is not None:
        _pool = ui("damage.card_lines.hp", hp=f"{res['hp']:.0f}")
        if res.get("shield_hp"):
            _pool = (
                ui(
                    "damage.card_lines.shield_hits",
                    shield_hp=f"{res['shield_hp']:.0f}",
                    shield_shots=res["shield_shots"],
                )
                + _pool
            )
        if (og := res.get("overguard")) and og["pool"]:
            _pool = ui("damage.card_lines.overguard", pool=f"{og['pool']:.0f}") + _pool
        hit = ui("damage.card_lines.head") if res["headshot"] else ui("damage.card_lines.body")
        count = (
            ui("damage.card_lines.avg_hits", shots=res["shots"])
            if melee
            else ui("damage.card_lines.avg_shots", shots=res["shots"])
        )
        kv.append(
            ui("damage.card_lines.kills_crit_expectation_target", count=count, hit=hit, pool=_pool)
        )
    lines: list[str] = kv[:]

    # —— 单发：对血 / 对盾 / 每次扳机 / 爆头 / 暴击期望 / 明细 / DoT / 触发 ——
    sing: list[str] = []
    _mult = res["multishot_total"]
    _merged = _mult <= 1 and abs(pt - res["health"]) < 0.5
    _row = ui("damage.card_lines.vs_health_no_crit", health=f"{res['health']:.0f}")
    if _merged and crit_exp != 1.0:
        _row += ui("damage.card_lines.crit", value_1=f"{pt * crit_exp:.0f}")
    sing.append(_row)
    sing.append(ui("damage.card_lines.vs_shield", shield=f"{res['shield']:.0f}"))
    if not _merged:
        _crit_txt = ui("damage.card_lines.no_crit", pt=f"{pt:.0f}") if crit_exp != 1.0 else ""
        _lab = (
            ui("damage.card_lines.per_attack")
            if melee
            else ui("damage.card_lines.per_trigger_multishot", mult=f"{_mult:.2f}")
            if _mult > 1
            else ui("damage.card_lines.per_shot_2")
        )
        sing.append(
            ui(
                "damage.card_lines.crit_2",
                lab=_lab,
                value_2=f"{pt * crit_exp:.0f}",
                crit_txt=_crit_txt,
            )
        )
    # 多段合计：主段 + 各额外段（范围/AoE/集束…），段吃同样的 MOD 乘区
    _st = res.get("segments_total")
    if _st and _st.get("n_segments"):
        _parts = [ui("damage.card_lines.main", main=f"{_st['main']:.0f}")]
        _detail = []
        for _m in res.get("modes") or []:
            _pv = float(_m.get("per_trigger_health") or 0.0)
            if _pv <= 0 or not _m.get("in_total"):
                continue
            _extra = []
            if _m.get("radius_m"):
                _extra.append(ui("damage.card_lines.radius", radius_m=f"{_m['radius_m']:g}"))
            if float(_m.get("count") or 1.0) != 1.0:
                unit = ui("damage.card_lines.hits") if melee else ui("damage.card_lines.pcs")
                _extra.append(f"×{float(_m['count']):g} {unit}")
            if not melee and _m.get("takes_multishot") is False:
                _extra.append(ui("damage.card_lines.no_multishot"))
            if _m.get("takes_condition_overload"):
                _extra.append(ui("damage.card_lines.affected_by_condition_overload"))
            _detail.append(
                f"{_seg_name(_m['name'])} {_pv:.0f}"
                + (f"（{'、'.join(_extra)}）" if not _en and _extra else "")
                + (f" ({', '.join(_extra)})" if _en and _extra else "")
            )
        sing.append(
            ui(
                "damage.card_lines.total_segments_crit",
                total=f"{_st['total']:.0f}",
                value_2=" + ".join(_parts + _detail),
            )
        )
        sing.append(ui("damage.card_lines.segments_separate_hit_instances_each_using"))
    _hce = res.get("head_crit_exp") or crit_exp
    sing.append(
        ui(
            "damage.card_lines.headshot_expectation_crit_headshot_mult",
            value_1=f"{res['health'] * _hce * res['head_mult']:.0f}",
            value_2=(ui("damage.card_lines.head_crit") if res.get("head_crit") else ""),
            head_mult=f"{res['head_mult']:.2f}",
        )
    )
    if basis := res.get("head_src"):
        # 卡面保留弱点倍率的依据，数据源和完整倍率公式供后台查阅。
        basis = re.sub(r"（wiki .*）(?=；|$)| \(wiki .*\)(?=;|$)", "", basis)
        sing.append(ui("damage.card_lines.headshot_basis", basis=basis))
        if spec.get("headshot") and res.get("head_crit_note"):
            sing.append(f"　{res['head_crit_note']}")
    sing.append(
        ui(
            "damage.card_lines.crit_expectation_crit_chance_crit_dmg",
            crit_exp=f"{crit_exp:.2f}",
            value_2=f"{res['crit_cc'] * 100:.0f}",
            crit_cm=f"{res['crit_cm']:.2f}",
            hit_label=(hit_label if i18n.current_lang() == "zh" else hit_label.capitalize()),
            value_5=f"{res['health'] * crit_exp:.0f}",
        )
    )
    top = sorted(res["per_type_health"].items(), key=lambda kv_: -kv_[1])[:4]
    if len(top) > 1:
        sing.append(
            ui("damage.card_lines.breakdown")
            + _sep.join(f"{_ty(k)} {v:.0f}" for k, v in top if v > 0)
        )
    if res["dots"]:
        sing.append(
            ui("damage.card_lines.status_dot")
            + _sep.join(
                f"{_ty(k)} {v:.0f}" for k, v in sorted(res["dots"].items(), key=lambda kv_: -kv_[1])
            )
            + ui("damage.card_lines.total_crit_expectation")
        )
    if ssr.get("dps_total"):
        bits = [
            ui(
                "damage.card_lines.procs",
                value_1=f"{ssr['status_chance'] * 100:.0f}",
                procs_per_sec=f"{ssr['procs_per_sec']:.2f}",
            )
        ]
        if ssr.get("viral_stacks"):
            bits.append(
                ui(
                    "damage.card_lines.viral_stacks",
                    viral_stacks=f"{ssr['viral_stacks']:.0f}",
                    viral_mult=f"{ssr['viral_mult']:.2f}",
                )
            )
        if ssr.get("corrosive_stacks"):
            bits.append(
                ui("damage.card_lines.corrosive_strips_armor", value_1=f"{ssr['strip'] * 100:.0f}")
            )
        if ssr.get("cm_bonus"):
            if ssr.get("frozen_share"):
                bits.append(
                    ui(
                        "damage.card_lines.cold_at_max_stacks_frozen_of",
                        value_1=f"{ssr['frozen_share'] * 100:.0f}",
                        cm_bonus=f"{ssr['cm_bonus']:.2f}",
                    )
                )
            else:
                bits.append(
                    ui("damage.card_lines.cold_crit_dmg", cm_bonus=f"{ssr['cm_bonus']:.2f}")
                )
        if ssr.get("cc_bonus"):
            bits.append(
                ui("damage.card_lines.puncture_crit_chance", value_1=f"{ssr['cc_bonus'] * 100:.0f}")
            )
        if ssr.get("heat_stacks"):
            bits.append(
                ui(
                    "damage.card_lines.heat_stacks",
                    heat_stacks=f"{ssr['heat_stacks']:.1f}",
                    value_2=(
                        ui(
                            "damage.card_lines.heat_average_attack"
                            if melee
                            else "damage.card_lines.heat_average_fire",
                            seconds=f"{ssr['fire_seconds']:g}",
                        )
                        if ssr.get("heat_refreshed")
                        else ui("damage.card_lines.heat_stacks_expire")
                    ),
                )
            )
        det = _sep.join(
            f"{_ty(k)} {v:.0f}"
            for k, v in sorted(ssr["dots_detail"].items(), key=lambda kv_: -kv_[1])[:3]
            if v > 0
        )
        if det:
            bits.append(ui("damage.card_lines.dot", det=det))
        sing.append(ui("damage.card_lines.procs_2") + "｜".join(bits))
    lines.append(f"◆ {hit_label}")
    lines += sing

    # —— 专项：重击 / 对超宏 / 适应 ——
    spec_rows: list[str] = []
    hv = res.get("heavy")
    if hv:
        spec_rows.append(
            ui(
                "damage.card_lines.heavy_attack_combo_per_hit_crit",
                combo_hits=hv["combo_hits"],
                multiplier=f"{hv['multiplier']:.1f}",
                health=f"{hv['health']:.0f}",
                health_crit=f"{hv['health_crit']:.0f}",
                head=f"{hv['head']:.0f}",
            )
        )
        if hv.get("initial_combo"):
            spec_rows.append(
                ui(
                    "damage.card_lines.initial_combo_is_floor_reset_it",
                    initial_combo=hv["initial_combo"],
                )
            )
    og = res.get("overguard")
    if og:
        line = ui(
            "damage.card_lines.vs_overguard_crit_magnetic_overguard_ignores",
            damage=f"{og['damage']:.0f}",
            crit=f"{og['crit']:.0f}",
            mag_mult=f"{og['mag_mult']:.2f}",
        )
        if og.get("pool"):
            count = math.ceil(og["pool"] / og["crit"]) if og["crit"] > 0 else "—"
            hits = (
                ui("damage.card_lines.hits_to_break", count=count)
                if melee
                else ui("damage.card_lines.shots_to_break", count=count)
            )
            line += ui("damage.card_lines.overguard_pool", pool=f"{og['pool']:.0f}", hits=hits)
        spec_rows.append(line)
    ad = res.get("adapt")
    if ad:
        who = _sep.join(f"{_ty(k)} −{v * 100:.0f}%" for k, v in ad["resisted"].items())
        spec_rows.append(
            ui(
                "damage.card_lines.adaptation_sentient_stacks_effective_damage_void",
                levels=ad["levels"],
                who=who,
                factor=f"{ad['factor']:.2f}",
            )
        )
    if spec_rows:
        lines.append(ui("damage.card_lines.special_checks"))
        lines += spec_rows

    # —— 输入回显：武器 / 面板 / 配卡 / 目标 / 弱点 / MOD / 赋能 / 架势 … ——
    inp: list[str] = []
    if i18n.uses_tc_pack():
        inp.append(
            ui(
                "damage.card.weapon",
                weapon=_zh_or_name(weapon),
                mastery=weapon.get("masteryReq", 0),
            )
        )
    else:
        inp.append(
            ui(
                "damage.card_lines.weapon_mr",
                value_1=(weapon.get("zh") or weapon["name"] if i18n.current_lang() == "zh" else ""),
                name=weapon["name"],
                value_3=weapon.get("masteryReq", 0),
            )
        )
    inp.append(
        ui(
            "damage.card_lines.panel_base_dmg_crit",
            value_1=f"{dt.get('total', 0):g}",
            value_2=(ui("damage.panel.details", details=base_parts) if base_parts else ""),
            value_3=f"{cc * 100:g}",
            cm=f"{cm:g}",
            rate_label=rate_label,
            fr_txt=_fr_txt,
            value_7=(
                ui("damage.panel.details", details=res["fire_note"]) if res.get("fire_note") else ""
            ),
            value_8=(ui("damage.panel.multishot_suffix", value=f"{ms:g}") if ms and ms > 1 else ""),
        )
    )
    if mod_bits:
        inp.append(
            ui("damage.card_lines.build", value_1=ui("common.list_separator").join(mod_bits))
        )
    _fac_name = faction_label(res["faction"])
    inp.append(
        ui(
            "damage.card_lines.target_lv_armor",
            fac_name=_fac_name,
            level=res["level"],
            armor=f"{res['armor']:.0f}",
            value_4=(_armor_suffix(res)),
        )
    )
    en = res.get("enemy")
    defense = " · ".join(defense_labels(en, not res.get("overguard"), res.get("shield_override")))
    difficulty = (
        game_label("/Lotus/Language/Labels/HardModeShort", "钢铁之路", "Steel Path")
        if res["steel_path"]
        else ui("subscription.rule.normal")
    )
    hit = ui("damage.card_lines.headshots") if res["headshot"] else ui("damage.card_lines.body_2")
    seconds = spec["fire_seconds"]
    window = ui("damage.card_lines.value_2", seconds=f"{seconds:g}")
    inp.append(f"　{difficulty} · {defense} · {hit} · {window}")
    if en:
        nm = _zh_or_name(en)
        inp.append(
            ui(
                "damage.card_lines.enemy_base_lv_hp",
                nm=nm,
                value_2=en.get("base_level"),
                value_3=f"{en.get('base_health'):.0f}",
                value_4=(
                    ui("damage.enemy.shield", value=f"{en['base_shield']:.0f}")
                    if en.get("base_shield")
                    else ""
                ),
                value_5=(
                    ui("damage.enemy.armor", value=f"{en['base_armor']:.0f}")
                    if en.get("base_armor")
                    else ""
                ),
            )
        )
    if res["fac_weak"] or res["fac_resist"]:
        weak_txt = _sep.join(_ty(k) for k in res["fac_weak"]) or ui("common.none")
        res_txt = _sep.join(_ty(k) for k in res["fac_resist"]) or ui("common.none")
        inp.append(
            ui("damage.card_lines.faction_weakness_resists", weak_txt=weak_txt, res_txt=res_txt)
        )
        if res["fac_weak"]:
            hit = [_ty(k) for k in res["hit_weak"]] or [ui("damage.card_lines.by_build")]
            inp.append(
                ui(
                    "damage.card_lines.bonus_applied_in_build",
                    value_1=ui("common.list_separator").join(hit),
                )
            )
    if res.get("arcanes"):
        _cond = [
            a
            for a in res["arcanes"]
            if any(
                k in (a.get("text") or "").lower()
                for k in (
                    "chance",
                    "on kill",
                    "on hit",
                    "on critical",
                    "on status",
                    "on damaged",
                    "on headshot",
                    "while ",
                )
            )
        ]
        for index, arc in enumerate(res["arcanes"]):
            rank = arc.get("rank", arc.get("max_rank"))
            inp.append(
                ui(
                    "damage.card_lines.arcane_rank",
                    name=(_zh_or_name(arc)),
                    rank=rank,
                )
            )
            eff = arcane_level_effects(arc)
            if reload := eff.get("reload_pct"):
                inp.append(ui("damage.card_lines.passive_reload_speed", reload=f"{reload:g}"))
            if head := eff.get("headshot_bonus"):
                inp.append(ui("damage.card_lines.passive_headshot_bonus", head=f"{head:g}"))
            if arc in _cond:
                inp.append(ui("damage.card_lines.conditional_triggers_stacks_unmodeled"))
            if (
                not i18n.uses_tc_pack()
                and index < 2
                and (conditional := " ".join(eff.get("conditional") or ()))
            ):
                text = re.sub(r"<[A-Z][A-Z0-9_]*>", "", conditional.replace("\\n", " "))
                inp.append("　" + " ".join(text.split())[:110])
    if res.get("mods"):
        # 注释乘区：直接回答「这张卡属于哪个乘区、和谁相加」；
        # 认得出但算不动的效果标明「未计入」，不装作算过。
        tag = []
        for m in res["mods"]:
            eff = m.get("effects") or {}
            name = f"{_zh_or_name(m)}"
            _zname = f"{m.get('zh') or m.get('name')}"  # galv_mods 记的是中文优先名，比对用
            # 架势没有数值效果（数据在 wiki 侧），但有独立的「架势」行，先认出来
            if (m.get("compat") or "") == "Stance":
                tag.append(ui("damage.card_lines.stance", name=name))
                continue
            if not m.get("numeric") or not eff:
                tag.append(ui("damage.card_lines.counted", name=name))
                continue
            where = []
            if eff.get("magazine_pct"):
                where.append(ui("damage.card_lines.magazine_capacity"))
            if eff.get("reload_pct"):
                where.append(ui("damage.card_lines.reload_speed"))
            if eff.get("base_dmg"):
                where.append(ui("damage.card_lines.base_dmg_additive"))
            if eff.get("multishot"):
                where.append(ui("damage.card_lines.multishot_additive"))
            if eff.get("fire_rate"):
                tag_rate = rate_label if melee else ui("damage.card_lines.fire_rate")
                where.append(
                    ui("damage.card_lines.cannot_be_modified_ignored", tag_rate=tag_rate)
                    if spec.get("no_fire_rate_mod")
                    else ui("damage.card_lines.additive", tag_rate=tag_rate)
                )
            if eff.get("crit_chance"):
                where.append(ui("damage.card_lines.crit_chance_additive"))
            if eff.get("crit_dmg"):
                where.append(ui("damage.card_lines.crit_dmg_additive"))
            if eff.get("elements"):
                where.append(ui("damage.card_lines.elements_summed_then_combined"))
            if eff.get("physical"):
                where.append(ui("damage.card_lines.physical_same_type"))
            if eff.get("headshot_bonus"):
                where.append(ui("damage.card_lines.headshot_mult_2"))
            if eff.get("faction_mul") or eff.get("faction_dmg"):
                where.append(ui("damage.card_lines.faction_separate_multiplier"))
            if eff.get("dmg_per_status"):
                where.append(ui("damage.card_lines.base_dmg_group_per_status_type"))
            if eff.get("crit_per_combo"):
                where.append(ui("damage.card_lines.crit_chance_scales_combo_multiplier"))
            if eff.get("status_per_combo"):
                where.append(ui("damage.card_lines.status_chance_scales_combo_multiplier"))
            if eff.get("heavy_dmg"):
                where.append(ui("damage.card_lines.base_dmg_group_heavy_attacks"))
            if eff.get("initial_combo"):
                where.append(ui("damage.card_lines.initial_combo_floor"))
            if eff.get("physical_convert"):
                where.append(ui("damage.card_lines.physical_conversion_total_unchanged"))
            if eff.get("status_dmg"):
                where.append(ui("damage.card_lines.status_damage_adds_no_direct_damage"))
            if eff.get("punch_through"):
                where.append(
                    ui(
                        "damage.card_lines.punch_through_converted_to_dps",
                        punch_through=f"{eff['punch_through']:g}",
                    )
                )
            if eff.get("conditional"):
                _galv_in = _zname in (res.get("galv_mods") or [])
                where.append(
                    (
                        ui("damage.card_lines.conditional_effects_galvanized_stacks_counted")
                        if _galv_in
                        else ui("damage.card_lines.conditional_effects_counted")
                    )
                )
            tag.append(
                ui(
                    "damage.card_lines.value_3",
                    name=name,
                    value_2=(
                        ui("common.list_separator").join(where) or ui("damage.mods.not_counted")
                    ),
                )
            )
        inp.append(ui("damage.card_lines.mods") + "｜".join(tag))
    _stc = res.get("stance")
    if _stc:
        _p = _sep.join(_ty(k) for k in _stc["procs"])
        inp.append(
            ui(
                "damage.card_lines.stance_per_hit",
                value_1=(_zh_or_name(_stc)),
                combo=_stc["combo"],
                mult=f"{_stc['mult']:.2f}",
                value_4=(
                    ui("damage.stance.forced_suffix", procs=_p)
                    if _p
                    else ui("damage.stance.no_forced_suffix")
                ),
            )
        )
    if res.get("status_types"):
        inp.append(
            ui(
                "damage.card_lines.condition_overload_counted_as_status_types",
                status_types=res["status_types"],
            )
        )
    # galv_mods 记的是中文优先名（比对键）；conditional 前缀按当前语言的显示名
    _gm = tuple(
        f"{_zh_or_name(m)}{ui('common.label_separator')}"
        for m in res.get("mods") or []
        if f"{m.get('zh') or m.get('name')}" in (res.get("galv_mods") or [])
    )
    _cond = [c for c in res.get("conditional") or [] if not (_gm and c.startswith(_gm))]
    for _c in _cond[:3]:
        # MOD 英文原文夹着 <DT_GAS_COLOR> 这类游戏富文本标记：只在展示时剥掉，不改记录
        _c = re.sub(r"<[A-Z][A-Z0-9_]*>", "", _c)
        inp.append(ui("damage.card_lines.conditional_counted", c=_c).replace("\\n", " "))
    if len(_cond) > 3:
        inp.append(
            ui(
                "damage.card_lines.conditional_more_conditional_effects_counted",
                value_1=len(_cond) - 3,
            )
        )
    _galv = res.get("galv_applied") or []
    if _galv:
        inp.append(
            ui(
                "damage.card_lines.galvanized_stacks_counted",
                value_1="｜".join(_galv[:4]),
                value_2="｜…" if len(_galv) > 4 else "",
            )
        )
    if res["strip_note"]:
        inp.append(
            ui(
                "damage.card_lines.armor_strip_armor_reduction",
                value_1=ui("common.list_separator").join(res["strip_note"]),
                armor=f"{res['armor']:.0f}",
                armor_eff=f"{res['armor_eff']:.0f}",
                value_4=f"{res['dr_raw'] * 100:.1f}",
                value_5=f"{res['dr'] * 100:.1f}",
            )
        )
    st_bits = []
    if res["viral"]:
        st_bits.append(
            ui(
                "damage.card_lines.viral_stacks_vs_health",
                viral=res["viral"],
                viral_mult=f"{res['viral_mult']:.2f}",
            )
        )
    if res["magnetic"]:
        st_bits.append(
            ui(
                "damage.card_lines.magnetic_stacks_vs_shield",
                magnetic=res["magnetic"],
                mag_mult=f"{res['mag_mult']:.2f}",
            )
        )
    if st_bits:
        inp.append(
            ui("damage.card_lines.status_bonus", value_1=ui("common.list_separator").join(st_bits))
        )
    # 面板口径：顶层伤害取自 attacks 里哪一段（弓箭=蓄力、爆炸=含范围段…）
    # —— 不同计算器对「基础伤害」的口径常不同（有的面板对弓显示未蓄力、
    # 对 lich 默认套 +60% 回响、爆炸只显示直击段），显式标注免得被当算错。
    _ats = pw.get("attacks") or []
    _basis_name = None  # 找到「本表主段」时并进「分段」区块标题
    _basis_row = ""
    # 识卡从面板反推的基础（loadout_ocr 打 _panel_derived）就是面板那一种攻击，
    # 与库内 attacks 的多段口径无关 —— 不标，免得把 96 说成「含多段合并」
    _card_inc = _load_incarnon_forms().get(str(pw.get("uniqueName") or "").lower()) or {}
    if res.get("form_kind") == "incarnon" and _card_inc.get("kind") == "melee_native":
        _ats = []
        _basis_row = ui("damage.card_lines.panel_basis_main_segment_of_table")
    if len(_ats) > 1 and not pw.get("_panel_derived"):
        _main_d = {
            k: float(v)
            for k, v in (pw.get("damage") or {}).items()
            if isinstance(v, (int, float)) and v > 0 and k != "total"
        }
        _main_sig = tuple(sorted((k, round(v, 3)) for k, v in _main_d.items()))
        # 段伤害同样只取 > 0 的分量（Simulor 系 Orb Launch = 冲击 0 ⇒ 签名为空，与直击 0 的主段对上）
        _cands = [
            a
            for a in _ats
            if tuple(
                sorted(
                    (k, round(float(v), 3))
                    for k, v in (a.get("damage") or {}).items()
                    if isinstance(v, (int, float)) and v > 0 and k != "total"
                )
            )
            == _main_sig
        ]
        # 同伤害的几段（Kohm 单弹片 / 满转）按触发几率认主段（b6 批：主段 = 满转 6.25%）
        # 同伤害同触发的蓄力 / 未蓄力两段（Staticor 44 辐射）按是否蓄力认（b8 批：默认满蓄力，
        # 修前取第一段写成「Uncharged Projectile」）
        _charged = float(pw.get("chargeTime") or 0.0) > 0
        _cands = [a for a in _cands if bool(a.get("charge_time")) == _charged] or _cands
        _pc = float(pw.get("procChance") or 0.0)
        _basis = next(
            (
                a.get("name")
                for a in _cands
                if abs(float(a.get("status_chance") or -100) / 100.0 - _pc) < 0.002
            ),
            _cands[0].get("name") if _cands else None,
        )
        _all_names = [a.get("name") for a in _ats if a.get("name")][:4]
        if _basis:
            _basis_name = _seg_name(_basis)
            _others = [_seg_name(n) for n in _all_names if n != _basis]
            _basis_row = ui(
                "damage.card_lines.panel_basis_main_segment_of_table_2",
                basis_name=_basis_name,
                value_2=(
                    "、".join((SEG_ZH.get(n, n) for n in _all_names if n != _basis))
                    if i18n.current_lang() == "zh"
                    else ", ".join(_others)
                ),
            )
        else:
            # 顶层伤害不等于任何单段 → 它把多段合并了（爆炸/蓄力武器常见，
            # warframe-items 的顶层 damage 就是这么给的）。这是数据源口径，
            # 逐把核对 wiki 前先如实标注，避免被当成算错。
            _basis_row = ui(
                "damage.card_lines.panel_basis_base_damage_in_table",
                value_1=(
                    "、".join((SEG_ZH.get(n, n) for n in _all_names))
                    if i18n.current_lang() == "zh"
                    else ", ".join(_seg_name(n) for n in _all_names)
                ),
            )
    modes = res.get("modes") or []
    if _basis_row and not (_basis_name and modes):
        inp.append(_basis_row)  # 有分段表且认出主段时，并进分段区块标题
    if alts:
        inp.append(
            ui("damage.card_lines.similar")
            + _sep.join(_zh_or_name(v) if _en else (v.get("zh") or v.get("name", "")) for v in alts)
        )
    for n in res.get("notes") or []:
        # 说明里混有形态切换、未计入范围与 MOD 限制等多类内容，不全是 MOD 说明；
        # 形态单独成行，标签与面板/配卡等行一样走块内列对齐。
        # 英文模式：notes 由计算阶段按当前语言生成，原样贴出；MOD 限制说明本来就是英文原文。
        _nz = _note_zh(n) if not _en else n.replace(". ", "; ").rstrip(".").strip()
        _fp = next((p for p in ("形态：", "Form: ") if _nz.startswith(p)), None)
        if _fp:
            inp.append(ui("damage.card_lines.form", value_1=_nz[len(_fp) :]))
        else:
            inp.append(ui("damage.card_lines.notes", nz=_nz))
    if res["steel_path"]:
        kill_count = (
            ui("damage.card_lines.hits_to_kill") if melee else ui("damage.card_lines.shots_to_kill")
        )
        inp.append(
            ui("damage.card_lines.steel_path_enemy_health_shield_armor", kill_count=kill_count)
        )
    lines.append(ui("damage.card_lines.input"))
    lines += inp

    # —— 分段表：多段判定（投掷 / 投掷爆炸 / 充能投掷 / 震地…各段类型构成常常完全不同）——
    if modes:
        lines.append(
            ui(
                "damage.card_lines.segments_incl_element_faction_armor",
                value_1=len(modes),
                value_2=(
                    ui("damage.card_lines.main_segment", name=_basis_name) if _basis_name else ""
                ),
            )
        )
        recs = []
        for m in modes[:8]:
            _top = max((m["damage"] or {"?": 0}).items(), key=lambda kv_: kv_[1])
            _tag = ui("damage.card_lines.same_as_normal") if m.get("same_as_main") else _ty(_top[0])
            _fo = m.get("falloff")
            # 兜底：段结构来自多份数据源，裸数字也按衰减比例读（不许因形状不同崩卡）
            _rv = _fo.get("reduction") if isinstance(_fo, dict) else _fo
            _redu = float(_rv) if isinstance(_rv, (int, float)) else 0.0
            recs.append(
                (
                    ui(
                        "damage.card_lines.value_4",
                        name=_seg_name(m["name"]) if i18n.uses_tc_pack() else m["name"],
                        tag=_tag,
                        total=f"{m['total']:g}",
                    ),
                    f"{m['health']:.0f}",
                    f"{m['health_crit']:.0f}",
                    f"{_redu * 100:.0f}%" if _redu > 0 else "",
                    ui("damage.card_lines.dot_tick_value_counted_in_dps")
                    if m.get("shot_type") == "DoT"
                    else "",
                )
            )
        _has_fo = any(r[3] for r in recs)
        _has_dot = any(r[4] for r in recs)
        lines.append(
            ui(
                "damage.card_lines.segment_crit",
                hit_label=hit_label,
                value_2=(
                    (
                        ui("damage.card_lines.distance_falloff")
                        if melee
                        else ui("damage.card_lines.range_falloff")
                    )
                    if _has_fo
                    else ""
                ),
                value_3=(ui("damage.card_lines.notes_2") if _has_dot else ""),
            )
        )
        for r in recs:
            cells = [r[0], r[1], r[2]]
            if _has_fo:
                cells.append(r[3])
            if _has_dot:
                cells.append(r[4])
            lines.append("· " + "　".join(cells).rstrip("　"))
        if len(modes) > 8:
            lines.append(
                ui("damage.card_lines.more_attack_segments_omitted", value_1=len(modes) - 8)
            )

    # —— 警示 / 注脚 ——
    lines.append(damage_disclaimer())
    if spec.get("enemy_miss"):
        lines.append(
            "※ "
            + enemy_miss_line(
                spec["enemy_miss"], res.get("faction") or spec.get("faction"), res.get("enemy")
            )
        )
    if res.get("unknown"):
        lines.append(
            ui(
                "damage.card_lines.unrecognized_ignored_in_mod_name_table",
                value_1=ui("common.list_separator").join(res["unknown"]),
            )
        )
    if _singles:
        lines.append(ui("damage.card_lines.elements_pair_in_heat_cold_electricity"))
    return lines


def card_footer(weapon: Optional[dict], res: dict) -> str:
    """伤害卡页脚：武器与敌人回显（卡面输入区之外再给一眼能确认「算的是谁」）。

    形如「绝路（Rubico） 对 重型机枪手 · Grineer 100级」；出错 / 无武器返回空串。
    """
    if not weapon or not res or res.get("ok") is False:
        return ""
    if i18n.uses_tc_pack():
        enemy = res.get("enemy")
        target = ui(
            "damage.footer.target",
            faction=faction_label(res.get("faction")),
            level=res.get("level", ""),
        )
        if enemy:
            target = f"{_zh_or_name(enemy)} · {target}"
        return ui("damage.footer.against", weapon=_zh_or_name(weapon), target=target)
    if i18n.current_lang() != "zh":
        _wn = weapon.get("name") or weapon.get("zh") or ""
        _fac = str(res.get("faction") or "").strip()
        _en_enemy = res.get("enemy")
        _who = ((_en_enemy.get("name") or _en_enemy.get("zh")) if _en_enemy else "") or ""
        _tgt = f"{_fac} Lv {res.get('level', '')}".strip()
        return f"{_wn} vs {_who} · {_tgt}" if _who else f"{_wn} vs {_tgt}"
    zh, en_name = weapon.get("zh") or "", weapon.get("name") or ""
    wtxt = f"{zh}（{en_name}）" if zh and en_name else (zh or en_name)
    fac = re.sub(
        r"（.*?）", "", FACTION_ZH.get(res.get("faction"), res.get("faction") or "")
    ).strip()
    en = res.get("enemy")
    who = (en.get("zh") or en.get("name")) if en else ""
    tgt = f"{fac} {res.get('level', '')}级".strip()
    return f"{wtxt} 对 {who} · {tgt}" if who else f"{wtxt} 对 {tgt}"
