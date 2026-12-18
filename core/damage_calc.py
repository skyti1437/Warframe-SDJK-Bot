# -*- coding: utf-8 -*-
"""武器、装备和靶标查表，指令解析及识卡面板核验。"""

from __future__ import annotations

import difflib
import functools
import json
import math
import re
import struct
import threading
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

try:
    from . import i18n, loadout_names, matching, paths  # core 包内正常导入
    from .game_terms import language_term, tc_name_matches, term
    from .ui_messages import ui
except ImportError:
    # ★ 只在**非包上下文**（离线脚本把 core/ 当顶层路径）才回退绝对导入；
    #   包内失败 = 真错误，原样抛出（2026-09-25 事故：兜底把真错掩盖成
    #   "No module named 'core'"，见 main.py 同处注释）。
    if __package__:
        raise
    import i18n
    import loadout_names
    import matching
    import paths
    from game_terms import language_term, tc_name_matches, term
    from ui_messages import ui


def attack_rate_label(melee: bool) -> str:
    if i18n.uses_tc_pack():
        key = "WEAPON_MELEE_FIRE_RATE" if melee else "WEAPON_FIRE_RATE"
        return language_term(f"/Lotus/Language/Labels/{key}").text
    return (
        ui("damage.attack_rate_label.attack_speed")
        if melee
        else ui("damage.attack_rate_label.fire_rate")
    )


_DATA = Path(__file__).resolve().parent / "data"
_cache: dict = {}
_load_lock = threading.Lock()


_PARSE_DATA = ContextVar("damage_parse_data", default=None)


def _load() -> dict:
    """发布完整的一代武器、MOD 和派生视图；同一次参数解析复用该快照。"""
    global _cache
    if (snapshot := _PARSE_DATA.get()) is not None:
        return snapshot
    with _load_lock:
        root = paths.run_dir()
        weapons = paths.load_table("weapons_stats.json", root=root, required=True)
        raw = paths.load_table("mods_stats.json", root=root)
        if _cache and _cache["weapons"] is weapons and _cache["_mod_source"] is raw:
            return _cache
        if _cache:
            loaded = _cache.copy()
        else:
            fac = json.loads((_DATA / "damage_faction.json").read_text(encoding="utf-8"))
            loaded = {
                "fac_table": {k.lower(): v for k, v in fac["table"].items() if isinstance(v, dict)}
            }
            try:
                loaded["enemies"] = json.loads(
                    (_DATA / "enemies.json").read_text(encoding="utf-8")
                )["enemies"]
            except (OSError, ValueError, KeyError, TypeError):
                loaded["enemies"] = {}
            try:
                loaded["mods_extra"] = json.loads(
                    (_DATA / "mods_wfsim_extra.json").read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                loaded["mods_extra"] = {}
        if loaded.get("_mod_source") is not raw:
            mods = {
                k: {**v, "numeric": section == "mods" and bool(v.get("effects"))}
                for section in ("names", "mods")
                for k, v in paths.table_section(raw, section).items()
                if isinstance(v, dict)
            }
            loaded.update(mods=mods, _mod_source=raw)
            loaded.pop("_lookup_indexes", None)
        if loaded.get("weapons") is not weapons:
            loaded["weapons"] = weapons
            loaded.pop("_weapon_names", None)
        _cache = loaded
        return loaded


def mod_extra(mod: dict) -> dict:
    """按 MOD 记录（name 字段）取补充元数据（family / conditionals / excludes_weapons）。"""
    if not isinstance(mod, dict):
        return {}
    nm = str(mod.get("name") or "").lower()
    return ((_cache or _load()).get("mods_extra") or {}).get(nm) or {}


def _lookup_index(kind: str) -> tuple[dict, list]:
    """预计算只读名称表；缓存随 _cache 清空、整表替换或记录数变化重建。

    同一记录原位改名时需先清 _cache；运行期加载后的名称表不原位改写。
    精确匹配保留原表首命中；子串行保留重复记录，避免误判为唯一命中。
    """
    data = _load()
    source = data[kind]
    indexes = data.setdefault("_lookup_indexes", {})
    saved = indexes.get(kind)
    if saved is None or saved[0] is not source or saved[1] != len(source):
        exact, rows = {}, []
        for rec in source.values():
            zh, en = _norm(rec.get("zh")), _norm(rec.get("name"))
            rows.append((rec, zh, en))
            for name in (zh, en):
                if name:
                    exact.setdefault(name, rec)
        # 敌人的全部主名优先于全部别名，不能逐记录交织填入。
        if kind == "enemies":
            for rec in source.values():
                for alias in rec.get("aliases") or ():
                    name = _norm(alias)
                    if name:
                        exact.setdefault(name, rec)
        saved = (source, len(source), exact, rows)
        indexes[kind] = saved
    return saved[2], saved[3]


def overguard_multiplier(level: int) -> float:
    """原生超宏按绝对等级缩放，45–50 级用引擎相同的 float32 插值。"""
    delta = max(0, level - 1)
    low = 1.0 + 0.0015 * delta**4
    high = 1.0 + 260.0 * delta**0.9
    if level <= 45:
        return low
    if level >= 50:
        return high

    def f32(value):
        return struct.unpack("f", struct.pack("f", value))[0]

    t = f32((level - 45.0) / 5.0)
    blend = f32(3.0 * t * t - 2.0 * t**3)
    return f32(low + f32(f32(high - low) * blend))


def target_shield_override(enemy, mode):
    """None 沿用原生护盾，0 去盾，正数为模拟护盾的基准池。"""
    if mode == "off":
        return 0.0
    if mode == "on" and enemy and not enemy.get("base_shield"):
        return float(enemy["base_health"])
    return None


def defense_labels(enemy, no_overguard, shield_override):
    labels = [
        ui("damage.defense_labels.no_overguard")
        if no_overguard
        else ui("damage.defense_labels.overguard_enabled")
    ]
    if shield_override:
        labels.append(
            ui(
                "damage.defense_labels.simulated_shields_base",
                shield_override=f"{shield_override:g}",
            )
        )
    elif shield_override == 0 or not (enemy or {}).get("base_shield"):
        labels.append(ui("damage.defense_labels.no_shields"))
    else:
        labels.append(ui("damage.defense_labels.native_shields"))
    return labels


def _best_by_name(query: str, items: list[dict], fuzzy: bool = True) -> Optional[dict]:
    """通用名字匹配：精确 → 子串（多个取最短、最不啰嗦的那个）→ 模糊（difflib）。

    模糊这一步是必要的：玩家会说「重机枪手」，而官方名是「重型机枪手」。
    """
    q = _norm(query)
    if not q:
        return None
    cand = sorted(items, key=lambda r: len(_norm(r.get("zh") or r.get("name"))))
    for rec in cand:
        if _norm(rec.get("zh")) == q or _norm(rec.get("name")) == q:
            return rec
    subs = [r for r in cand if q in _norm(r.get("zh")) or q in _norm(r.get("name"))]
    if subs:
        return subs[0]
    pool = {}
    for r in cand:
        for nm in (r.get("zh"), r.get("name")):
            key = _norm(nm)
            if key and key not in pool:
                pool[key] = r
    if not fuzzy:
        return None
    near = difflib.get_close_matches(q, list(pool), n=2, cutoff=0.72)
    if near:
        return pool[near[0]]
    return None


def _tc_equipment(query, named, by_path=None):
    if not i18n.locale_view("tc") or query.isascii():
        return None
    hits = {}
    for path, _, english in tc_name_matches(query):
        record = by_path.get(path) if by_path is not None else None
        if record is None:
            record = named.get(_norm(english))
            if isinstance(record, list):
                record = record[0] if len(record) == 1 else None
            if record:
                ref = record.get("_source_unique_name") or record.get("uniqueName")
                if ref and ref.casefold() != path:
                    record = None
        if record:
            hits[id(record)] = record
    return next(iter(hits.values())) if len(hits) == 1 else None


def find_enemy_exact(query: str) -> Optional[dict]:
    """敌人在**归一化后完全相等**时命中（英文名、中文名或 aliases 额外叫法）。"""
    q = _norm(query)
    if not q:
        return None
    index = _lookup_index("enemies")[0]
    if hit := index.get(q):
        return hit
    if i18n.locale_view("tc") and not query.isascii():
        names = [
            name
            for name, key in _ENEMY_NAME_TERMS.items()
            if _norm(language_term(key, "tc").text) == q
        ]
        if len(names) == 1:
            return index.get(_norm(names[0]))
    return _tc_equipment(query, index)


def find_enemy(query: str) -> Optional[dict]:
    """按中文名/英文名找敌人（数据来自极镜的 codex/enemy.ts 基准数值表，支持模糊）。"""
    return find_enemy_exact(query) or _best_by_name(query, list(_load()["enemies"].values()))


_arcanes_cache: dict = {}
_stances_cache: dict = {}


def stances_payload() -> dict:
    """架势表（131 条，来自 wiki `Module:Stances/data` 的 Lua 数据）。

    同样是**独立缓存**（理由同 arcanes）。
    """
    if not _stances_cache:
        try:
            d = json.loads((_DATA / "stances_stats.json").read_text(encoding="utf-8"))
            _stances_cache["stances"] = d.get("stances") or {}
        except Exception:  # noqa: BLE001
            _stances_cache["stances"] = {}
    return _stances_cache["stances"]


def resolve_stance(mod: dict) -> Optional[dict]:
    """把架势 MOD 记录解析成 wiki 的架势数据（命中不了则返回 None）。"""
    if not mod:
        return None
    pool = stances_payload()
    for cand in (_norm(mod.get("name")), _norm(mod.get("zh"))):
        if cand and cand in pool:
            return pool[cand]
    return None


def arcanes_payload() -> dict:
    """武器赋能表（54 条，带每级数值与效果原文）。

    ⚠️ 用**独立缓存**，不能借 `_cache`：`_load()` 是「_cache 为空才填充」，
    先在这里塞一个 arcanes 键会让 _load() 直接跳过 → 武器表读不到（KeyError）。
    """
    if not _arcanes_cache:
        try:
            d = json.loads((_DATA / "arcanes_stats.json").read_text(encoding="utf-8"))
            _arcanes_cache["arcanes"] = d.get("arcanes") or {}
        except Exception:  # noqa: BLE001
            _arcanes_cache["arcanes"] = {}
    return _arcanes_cache["arcanes"]


def find_arcane(query: str, *, exact: bool = False) -> Optional[dict]:
    """按中文名/英文名找武器赋能（支持「滑射」这种子串）。"""
    pool = arcanes_payload()
    q = _norm(query)
    if not q:
        return None
    if ids := loadout_names.candidates("arcanes", query):
        return pool.get(ids[0].lower()) if len(ids) == 1 else None
    for rec in pool.values():
        if (
            q == _norm(rec.get("zh"))
            or q == _norm(rec.get("name"))
            or any(q == _norm(alias) for alias in (rec.get("aliases") or ()))
        ):
            return rec
    if hit := _tc_equipment(query, pool):
        return hit
    if exact:
        return None
    hits = [r for r in pool.values() if q in _norm(r.get("zh")) or q in _norm(r.get("name"))]
    if len(hits) == 1:
        return hits[0]
    near = difflib.get_close_matches(
        q, [_norm(r.get("zh")) for r in pool.values() if r.get("zh")], n=1, cutoff=0.72
    )
    if near:
        for r in pool.values():
            if _norm(r.get("zh")) == near[0]:
                return r
    return None


def find_mod_exact(query: str) -> Optional[dict]:
    """MOD 精确匹配（归一化后完全等于英文名或中文名）。"""
    q = _norm(query)
    if not q:
        return None
    index = _lookup_index("mods")[0]
    if ids := loadout_names.candidates("mods", query):
        return index.get(_norm(ids[0])) if len(ids) == 1 else None
    return index.get(q) or _tc_equipment(query, index)


def find_mod_sub_unique(query: str) -> Optional[dict]:
    """MOD 子串匹配，**只在唯一命中时**返回。

    为什么必须「唯一」：敌人名/武器名常是某张 MOD 名的子串
    （Butcher→Butcher's Revelry、Comba→Combat Reload、Napalm→Nightwatch Napalm），
    不设限就会把敌人悄悄换成一张卡，还顺手改掉数值。
    """
    q = _norm(query)
    if len(q) < 2:
        return None
    hit = None
    for rec, zh, en in _lookup_index("mods")[1]:
        if q in zh or q in en:
            if hit is not None:
                return None
            hit = rec
    return hit


def resolve_mod(query: str) -> Optional[dict]:
    """把「膛线 / Hellfire / 地狱火」解析成 MOD 记录（数值为满级值）。

    两级：① 归一化后完全相等 ② 唯一子串命中；**不做 difflib 模糊**
    （否则武器名会被误判成某张卡，宁可匹配不上）。
    """
    return find_mod_exact(query) or find_mod_sub_unique(query)


# ---------------------------------------------------------------------------
# 常量表
# ---------------------------------------------------------------------------
TYPE_ZH = {
    "impact": "冲击",
    "puncture": "穿刺",
    "slash": "切割",
    "cold": "冰冻",
    "electricity": "电击",
    "heat": "火焰",
    "toxin": "毒素",
    "blast": "爆炸",
    "corrosive": "腐蚀",
    "gas": "毒气",
    "magnetic": "磁力",
    "radiation": "辐射",
    "viral": "病毒",
    "void": "虚空",
    "tau": "Tau",
    "tau_impact": "束缚",
    "tau_puncture": "穿骨",
    "tau_slash": "撕裂",
    "true": "真实",
}
_SKIP_TYPES = {"cinematic", "shielddrain", "healthdrain", "energydrain"}
_TAU_PHYSICAL_COMPOUND = {
    "impact": "tau_impact",
    "puncture": "tau_puncture",
    "slash": "tau_slash",
}

ELEM_ALIASES = {
    "电": "electricity",
    "电击": "electricity",
    "火": "heat",
    "火焰": "heat",
    "冰": "cold",
    "冰冻": "cold",
    "毒": "toxin",
    "毒素": "toxin",
    **{key: key for key in ("electricity", "heat", "cold", "toxin")},
}
_RAW_ELEM_ALIASES = {
    **ELEM_ALIASES,
    "tau": "tau",
}
# 物理三系（长名在前，正则用它们做交替匹配）
PHYS_ALIASES = {
    "冲击": "impact",
    "穿刺": "puncture",
    "穿": "puncture",
    "切割": "slash",
    "切": "slash",
    **{key: key for key in ("impact", "puncture", "slash")},
}

# 回响（赤毒 / 信条 / 终幕）加成元素关键词 → 伤害类型（b8 批）：正则接受的 11 个词全部映射。
# 修前只查 ELEM_ALIASES（火 / 冰 / 电 / 毒），「赤毒冲击25」「赤毒辐射25」「信条磁力60」解析成
# element None ⇒ calculate 回落到可滚列表里第一个非冲击元素（Kuva Bramma 成了火焰 +46.75）。
# 冲击是合法回响元素（core/data/lich_valence.json 各武器 elements；wiki Kuva / Tenet / Coda 页
# 列出 Impact）；不在该武器可滚列表里的（病毒 / 爆炸 / 穿刺 / 切割 …）仍由 calculate 注明。
VALENCE_ALIASES = {
    **ELEM_ALIASES,
    "冲击": "impact",
    "穿刺": "puncture",
    "切割": "slash",
    "辐射": "radiation",
    "磁力": "magnetic",
    "病毒": "viral",
    "爆炸": "blast",
    **PHYS_ALIASES,
    **{key: key for key in ("radiation", "magnetic", "viral", "blast")},
}

# 复合元素合成表（两两）
COMPOSITE = {
    frozenset(("heat", "cold")): "blast",
    frozenset(("heat", "electricity")): "radiation",
    frozenset(("heat", "toxin")): "gas",
    frozenset(("cold", "electricity")): "magnetic",
    frozenset(("cold", "toxin")): "viral",
    frozenset(("electricity", "toxin")): "corrosive",
}
# MOD 元素合成顺序：火 > 冰 > 电 > 毒
HCET = ["heat", "cold", "electricity", "toxin"]

FACTION_ALIASES = {
    "grineer": "Grineer",
    "g系": "Grineer",
    "g": "Grineer",
    "corpus": "Corpus",
    "c系": "Corpus",
    "c": "Corpus",
    "amalgam": "Corpus Amalgam",
    "奥布": "Corpus Amalgam",
    "合体": "Corpus Amalgam",
    "infested": "Infested",
    "i系": "Infested",
    "i": "Infested",
    "异融": "Infested",
    "deimos": "Infested Deimos",
    "魔胎": "Infested Deimos",
    "orokin": "Orokin",
    "奥罗金": "Orokin",
    "虚空": "Orokin",
    "sentient": "Sentient",
    "sentients": "Sentient",
    "感灵": "Sentient",
    "narmer": "Narmer",
    "合一众": "Narmer",
    "murmur": "The Murmur",
    "低语者": "The Murmur",
    "低语": "The Murmur",
    "zariman": "Zariman",
    "扎里曼": "Zariman",
    "scaldra": "Scaldra",
    "炽蛇军": "Scaldra",
    "techrot": "Techrot",
    "科腐者": "Techrot",
    "anarch": "Anarchs",
    "anarchs": "Anarchs",
}
FACTION_ZH = {
    "Grineer": "Grineer（G系）",
    "Kuva Grineer": "赤毒 Grineer",
    "Corpus": "Corpus（C系）",
    "Corpus Amalgam": "Corpus 合体体",
    "Infested": "Infested（I系）",
    "Infested Deimos": "魔胎之境 Infested",
    "Orokin": "Orokin（奥罗金）",
    "Sentient": "Sentient",
    "Narmer": "合一众 Narmer",
    "The Murmur": "低语者 The Murmur",
    "Zariman": "扎里曼",
    "Scaldra": "炽蛇军 Scaldra（1999）",
    "Techrot": "科腐者 Techrot（1999）",
    "Anarchs": "Anarchs（The Old Peace 新派系：冲击/电 +50%，抗辐射 −50%）",
}
# 各派系默认基准甲（中型单位量级；可用「基甲N」覆盖）
DEFAULT_BASE_ARMOR = {"Grineer": 150, "Kuva Grineer": 150, "Narmer": 150}

# 火焰（Heat）单例累加（2026-10-10 第三批，#12）：wiki Damage/Heat_Damage「adds a stack and
# refreshes the duration of all currently active heat stacks」「consolidated into one tick of
# damage per second」、无层数上限，保持刷新时「indefinitely (scaling up linearly)」。持续开火 T 秒、火触发率 r（次/秒）、相邻两次触发
# 间隔 ≤ 6s（r×6 ≥ 1，单例不过期）时，层数从 0 线性涨到 r×T，**开火窗口内平均 r×T/2 层**；
# 间隔 > 6s 时每层独立过期，平均 r×6 层（与其它 DoT 同）。
DEFAULT_ENEMY = "Thrax Centurion"
DEFAULT_ENEMY_PATH = "/Lotus/Types/Enemies/Duviri/Avatars/DuviriMeleeAvatar"
DEFAULT_FACTION = "Zariman"
DEFAULT_LEVEL = 170
DEFAULT_STEEL_PATH = True
DEFAULT_HEADSHOT = False
FIRE_SECONDS_DEFAULT = 30.0
FIRE_SECONDS_MIN, FIRE_SECONDS_MAX = 1.0, 600.0
_PHYS_TYPES = ("impact", "puncture", "slash")  # 物理三系（转换类 MOD 只在它们之间搬）
# 效果键 → spec 键（两边命名不一致的只有射速）。条件叠层（mods_wfsim_extra 的
# conditionals[].field）与赋能折算都按效果键写，必须经此映射：2026-10-09 修前
# field="fire_rate" 写进了无人读取的 spec["fire_rate"]，「满镀层」射速加成从未生效。
_EFFECT_TO_SPEC = {"fire_rate": "fire_rate_pct"}
_CONDITIONAL_GRANT_ZH = {
    "fire_rate": "射速",
    "crit_chance": "暴击几率",
    "status_chance": "触发几率",
    "base_damage": "基础伤害",
    "multishot": "多重射击",
    "crit_damage": "暴击伤害",
    "condition_overload": "每种异常状态伤害",
}
_CONDITIONAL_GRANT_EN = {
    "fire_rate": "Fire Rate",
    "crit_chance": "Critical Chance",
    "status_chance": "Status Chance",
    "base_damage": "Base Damage",
    "multishot": "Multishot",
    "crit_damage": "Critical Damage",
    "condition_overload": "Damage per Status Type",
}


def _conditional_grant_label(grant):
    if i18n.uses_tc_pack():
        from .formatters import _stat_name

        if grant == "fire_rate":
            return attack_rate_label(False)
        if grant == "condition_overload":
            return language_term("/Lotus/Language/Labels/WEAPON_DAMAGE_IF_VICTIM_PROC_ACTIVE").text
        sid = {"base_damage": "melee_damage", "crit_damage": "crit_damage"}.get(grant, grant)
        return _stat_name(sid) if sid else ui("term.missing")
    labels = _CONDITIONAL_GRANT_ZH if i18n.current_lang() == "zh" else _CONDITIONAL_GRANT_EN
    return labels.get(grant, grant)


# 弓 / 弩（射速 MOD 翻倍的武器类别，key = 小写 uniqueName）。
# 依据：射速 MOD 卡面「(x2 for Bows)」、wiki Speed_Trigger 的「Fire rate (Bows)」列恰为步枪列 2 倍；
# 弩：wiki Zhuge / Zhuge_Prime / Attica / Nagantaka / Nagantaka_Prime 均写
# 「Counts as a bow in regards to fire rate mods, doubling the fire rate bonus」。
# 名单 = wiki Module:Weapons/data/primary 里 Class 为 Bow / Crossbow 的 23 个条目的
# InternalName（2026-10-26 快照逐条核对一致；副武器 Ballistica 系 Class 也是 Crossbow，
# 但手枪射速 MOD 没有弓的翻倍条款，不收；Nunchasa、Daikyu Prime 我方库暂无，留着无害）。我方 weapons_stats 里弓/弩的
# type 都是 "Rifle"、无类别字段，uniqueName 路径也不可靠（Ballistica/Bolto/Stug 含 Crossbow
# 却是手枪类，MK1-Paris 不含 Bow）⇒ 用显式名单。
BOW_CLASS_UNIQUE = frozenset(
    u.lower()
    for u in (
        # bow
        "/Lotus/Weapons/Corpus/Bow/Longbow/CrpBow",  # Lenz
        "/Lotus/Weapons/Corpus/Bow/Longbow/PrismaLenz/PrismaLenzWeapon",
        "/Lotus/Weapons/Grineer/Bows/GrnBow/GrnBowWeapon",  # Kuva Bramma
        "/Lotus/Weapons/Infested/Bow/InfCernosBow/InfCernos",  # Mutalist Cernos
        "/Lotus/Weapons/MK1Series/MK1Paris",
        "/Lotus/Weapons/Syndicates/RedVeil/Bows/RVCernos",  # Rakta Cernos
        "/Lotus/Weapons/Tenno/Bows/AntlerBow/AntlerBow",  # Cernos
        "/Lotus/Weapons/Tenno/Bows/AsymetricalBow/AsymetricalBow",  # Daikyu
        "/Lotus/Weapons/Tenno/Bows/DaxDuviriAsymetricalBow/DaxDuviriAsymmetricalLongBowPlayerWeapon",
        "/Lotus/Weapons/Tenno/Bows/DuelistBow/DuelistBow",  # Nunchasa
        "/Lotus/Weapons/Tenno/Bows/HuntingBow",  # Paris
        "/Lotus/Weapons/Tenno/Bows/Omicrus/OmicrusPlayerWep",  # Nataruk
        "/Lotus/Weapons/Tenno/Bows/PrimeCernos/PrimeCernos",
        "/Lotus/Weapons/Tenno/Bows/PrimeDaikyu/PrimeDaikyuBow",
        "/Lotus/Weapons/Tenno/Bows/PrimeDerelictCernos/DerelictCernos",  # Proboscis Cernos
        "/Lotus/Weapons/Tenno/Bows/PrimeHuntingBow",  # Paris Prime
        "/Lotus/Weapons/Tenno/Bows/StalkerBow",  # Dread
        "/Lotus/Weapons/Tenno/Bows/TnChoirBow/TnChoirBow",  # Evensong
        # crossbow（射速 MOD 规则上按弓算）
        "/Lotus/Weapons/Tenno/LongGuns/GarudaCrossbow/GarudaCrossbow",  # Nagantaka
        "/Lotus/Weapons/Tenno/LongGuns/PrimeNagantaka/PrimeNagantakaWeapon",
        "/Lotus/Weapons/Tenno/LongGuns/PrimeZhuge/PrimeZhugeCrossbow",
        "/Lotus/Weapons/Tenno/LongGuns/RepeatingCrossbow/RepeatingCrossbow",  # Zhuge
        "/Lotus/Weapons/Tenno/LongGuns/TnoPrmryXbow/TnoPrmryXbowWeapon",  # Attica
    )
)


# ---------------------------------------------------------------------------
# 武器查询
# ---------------------------------------------------------------------------
def playable_weapon_rows(rows: list[dict]) -> list[dict]:
    """同名实体中有官方家族本体时，名称查询采用玩家实体，内部 ID 仍可单独查。"""
    if len(rows) < 2 or any(w.get("name") != rows[0].get("name") for w in rows[1:]):
        return rows
    family = matching.family_key(rows[0].get("name")).casefold()
    return [
        w for w in rows if (w.get("uniqueName") or "").rsplit("/", 1)[-1].casefold() == family
    ] or rows


def _name_index() -> dict:
    """归一化名 → [武器] 索引（首次构建一次；581 把武器的正则归一很贵，
    之前每次查询都要跑 1700+ 次正则）。"""
    data = _load()
    if "_weapon_names" not in data:
        idx: dict = {}
        for v in data["weapons"].values():
            for k in dict.fromkeys(
                (
                    _norm(v.get("zh")),
                    _norm(v.get("name")),
                    _norm((v.get("uniqueName") or "").rsplit("/", 1)[-1]),
                )
            ):
                if k:
                    idx.setdefault(k, []).append(v)
        data["_weapon_names"] = {k: playable_weapon_rows(rows) for k, rows in idx.items()}
    return data["_weapon_names"]


def find_weapon_exact(query: str) -> Optional[dict]:
    """只做**精确**武器匹配（中/英文全名）——token 分派时优先用它，
    避免「Soma」这类英文名被敌人的模糊匹配抢走。"""
    q = _norm(query)
    if not q:
        return None
    index = _name_index()
    if ids := loadout_names.candidates("weapons", query):
        if len(ids) != 1:
            return None
        if path := loadout_names.catalog().get("weapon_paths", {}).get(ids[0]):
            return _load()["weapons"].get(path.lower())
        rows = index.get(_norm(ids[0]), ())
        return min(rows, key=lambda v: v.get("masteryReq", 99), default=None)
    hit = index.get(q)
    return hit[0] if hit else _tc_equipment(query, index, _load()["weapons"])


def _norm(s: str) -> str:
    """匹配用的归一化：去空格/间隔号/连字符 + 小写
    （官方中文名形如「赤毒·布拉玛」「赤毒 布拉玛」，玩家输入一般不带分隔符）。"""
    s = s or ""
    return _norm_cached(s) if len(s) <= 128 else matching.normalize(s)


@functools.lru_cache(maxsize=16384)
def _norm_cached(s: str) -> str:
    # 记忆化：武器/MOD/敌人名是有限集合，但每次模糊查询都要对全表逐条归一；
    # 不缓存时一条 40 词的「伤害」指令要跑约 20 万次正则、在事件循环上卡 1.5 s+
    return matching.normalize(s)


_VARIANT_ONLY = frozenset(
    {matching.normalize(t) for t in (*matching.VARIANT_TOKENS, *matching._EN_TOKENS, "p", "p版")}
)


def is_variant_only(query: str) -> bool:
    """查询词只剩变体词（「Prime」「赤毒」「Vandal」…）。

    伤害指令入口用它拦截：武器名写错（「布拉顿 Prime」）被当未识别词丢掉后，剩下的「Prime」
    若交给 find_weapon 的子串匹配会随手配到某把 Prime 照算（2026-10-26 修，此前配成翁 Prime）。
    find_weapon 本身不拦 —— parse_args 拿单个词问它来判断「Tenet / 棱晶」是不是武器名的一部分。
    """
    return matching.normalize(query) in _VARIANT_ONLY


def find_weapon_alias(query: str) -> Optional[dict]:
    """共用变体的等价写法只按完整名称匹配武器。"""
    forms = matching.expand_variants(query)
    if len(forms) < 2:
        return None
    index = _name_index()
    for form in forms:
        if rows := index.get(form):
            return min(rows, key=lambda row: row.get("masteryReq", 99))
    return None


def find_weapon(query: str) -> tuple[dict | None, list[dict]]:
    """按中文名/英文名找武器；返回 (精确或最优匹配, 同名候选)。"""
    q = _norm(query)
    if not q:
        return None, []
    index = _name_index()
    if loadout_names.candidates("weapons", query):
        return find_weapon_exact(query), []
    exact = index.get(q) or index.get(matching.normalize(query))
    if exact:
        return min(exact, key=lambda v: v.get("masteryReq", 99)), []
    if weapon := _tc_equipment(query, index, _load()["weapons"]) or find_weapon_alias(query):
        return weapon, []
    weapons = _load()["weapons"]
    sub = [v for v in weapons.values() if q in _norm(v.get("zh")) or q in _norm(v.get("name"))]
    if not sub:
        return None, []
    sub.sort(key=lambda v: (len(_norm(v.get("zh"))), v.get("masteryReq", 99)))
    return sub[0], sub[1:6]


def warmup() -> None:
    """预热：一次性加载全部重 JSON 并建索引（插件启动后台调用）。

    不预热时首次指令要现读 900KB 武器库 + 60 个灵化形态 + 668 个进化
    选项 + 95 把多段 + 部署表，叠加起来会让第一条指令明显变慢。
    """
    _load()
    _name_index()
    _load_evo_data()
    _load_incarnon_forms()
    _load_weapon_attacks()
    _load_deployments()
    # 渲染预热已移除（2026-09-17）：字体+暗角缓存只值 ~0.5 s，而启动期
    # 容器 CPU 被占满时这次预热要 3~10 s，日志里还会显示成「预热 50 s」
    # 误导排查。首张卡多花 0.5 s 完全可接受，不值得。


def _after_armor(damage: float, dr: float) -> float:
    reduced = damage * (1 - dr)
    return max(reduced, 1.0) if damage > 0 and dr > 0 else reduced


def modded_crit_multiplier(base: float, mod_pct: float, final_bonus: float = 0.0) -> float:
    """暴伤 MOD 乘基础倍率，生效的坚韧连结等在乘算后加到倍率上。"""
    return base * (1 + mod_pct / 100.0) + final_bonus


def compose_elements(singles: dict[str, float]) -> dict[str, float]:
    """按 HCET 顺序把单元素 MOD 两两合成复合元素；合成后加成取两者之和。"""
    pools: dict[str, float] = {}
    remaining = sorted(
        (e for e in singles if singles[e] > 0), key=lambda e: HCET.index(e) if e in HCET else 99
    )
    while len(remaining) >= 2:
        pair = frozenset(remaining[:2])
        if pair in COMPOSITE:
            comp = COMPOSITE[pair]
            pools[comp] = pools.get(comp, 0.0) + singles[remaining[0]] + singles[remaining[1]]
            remaining = remaining[2:]
        else:
            break
    for e in remaining:
        pools[e] = pools.get(e, 0.0) + singles[e]
    return pools


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------
_NUM = r"(\d+(?:\.\d+)?)"

# token 判定阶梯：精确全部优先于模糊/子串，避免「MOD 子串」抢走敌人名
_DISPATCH_LEVELS = (
    "weapon_exact",
    "mod_exact",
    "enemy_exact",
    "mod_sub",
    "enemy_fuzzy",
    "weapon_fuzzy",
)
_FUZZY_LEVELS = ("enemy_fuzzy", "weapon_fuzzy")


def _classify_token(tok: str, level: str):
    """按 level 判定一个 token 是武器 / MOD / 敌人；认不出返回 None。"""
    if level == "weapon_exact":
        if w := find_weapon_exact(tok) or find_weapon_alias(tok):
            return "weapon", w
        words = tok.split()
        if len(words) > 1 and (
            (is_variant_only(words[0]) and find_weapon_exact(" ".join(words[1:])))
            or (is_variant_only(words[-1]) and find_weapon_exact(" ".join(words[:-1])))
        ):
            # 保留明确指定的变体，让查无此变体的结果完整回显武器名。
            return "weapon", None
        return None
    if level == "mod_exact":
        m = find_mod_exact(tok)
        return ("mod", m) if m else None
    if level == "enemy_exact":
        e = find_enemy_exact(tok)
        return ("enemy", e) if e else None
    if level == "mod_sub":
        m = find_mod_sub_unique(tok)
        return ("mod", m) if m else None
    if level == "enemy_fuzzy":
        # 单字不做模糊（会把「火」之类误判成某敌人）
        e = find_enemy(tok) if len(tok.strip()) >= 2 else None
        return ("enemy", e) if e else None
    if level == "weapon_fuzzy":
        w, _alts = find_weapon(tok)
        return ("weapon", w) if w else None
    return None


_SALVAGE_MAX_SPAN = 6  # 摘武器名时最长试几个词拼接（库内武器名最长 4 词）
# 单条指令的参数上限：整条配卡粘贴一般 20~30 个词；超出部分不解析，避免恶意长串拖垮事件循环
MAX_ARG_TOKENS = 64
MAX_TOKEN_LEN = 40  # 单个词超过该长度不可能是武器/MOD/敌人名，直接记为未识别


def read_ranked_equipment(tokens, start, *, arcane):
    """读装备名及紧随的等级，返回装备副本和下一参数位置。"""
    for exact in (True, False) if arcane else (True,):
        for end in range(min(len(tokens), start + _SALVAGE_MAX_SPAN), start, -1):
            name, separator, suffix = " ".join(tokens[start:end]).rpartition("@")
            if not separator:
                name = suffix
            elif " " in suffix:
                continue
            item = find_arcane(name, exact=exact) if arcane else find_mod_exact(name)
            if item is None:
                continue
            rank = item.get("max_rank", 0)
            if not separator and end < len(tokens):
                # 紧挨赋能的个位「N级」视为赋能等级，保留后置的高等级敌人写法。
                if match := re.fullmatch(r"(-?[0-9]+)|(-?[0-9])[级級]", tokens[end]):
                    suffix, separator = match[1] or match[2], "@"
                    end += 1
            if separator:
                match = re.fullmatch(r"([0-9]{1,4})(?:[级級])?", suffix)
                rank = int(match[1]) if match else -1
            return {**item, "rank": rank}, end
    return None, min(start + 1, len(tokens))


def arcane_rank_valid(item):
    return type(item.get("rank")) is int and 0 <= item["rank"] <= item.get("max_rank", 0)


_COMBAT_OPTIONS = tuple(
    (re.compile(rf"(?:{pattern})(?:=(.*)|(-?\d.*))"), key, re.compile(r"(-?\d+(?:\.\d+)?)" + unit))
    for pattern, key, unit in (
        (r"距离|distance", "distance", r"(?:米|m)?"),
        (r"最近敌人距离|nearestenemydistance", "nearestEnemyDistance", r"(?:米|m)?"),
        (r"连击档位|combotier", "comboTier", ""),
        (r"剥甲|armourstrip", "armourStrip", "%?"),
        (r"元素剥甲|elementalarmourstrip", "elementalArmourStrip", "%?"),
        (r"modelspread", "modelSpread", ""),
    )
)


def combat_option(token):
    """读取中英文命令共用的距离、散布和剥甲参数。"""
    if token in {"散布", "关闭散布", "modelspread=true", "modelspread=false"}:
        return "modelSpread", token in {"散布", "modelspread=true"}
    for pattern, key, value_pattern in _COMBAT_OPTIONS:
        if match := pattern.fullmatch(token):
            raw = match[1] if match[1] is not None else match[2]
            number = value_pattern.fullmatch(raw)
            if not number:
                return key, raw
            if key == "comboTier":
                return key, int(raw) if len(raw) < 10 and "." not in raw else raw
            return key, float(number[1]) / (100 if raw.endswith("%") else 1)
    return None


def _salvage_weapon(tokens: list[str], spec: dict) -> list[str]:
    """从「武器名 + 没认出来的垃圾」里把武器名摘出来。

    背景：玩家会把配卡整串粘过来，只要有一个 token 没进 MOD 名表（新卡、错字、
    别名），它就会混进武器名，整串查不到武器 → 指令看起来「没反应」。
    这里退一步找**最长的可解析片段**，其余记进 spec["unknown"] 由卡面明示。
    """
    if not tokens:
        return tokens
    joined = " ".join(tokens)
    if len(tokens) == 1 or find_weapon(joined)[0] is not None:
        return tokens
    # 先试最长片段，同长时从左到右。首个命中就是最终选择。
    for length in range(min(len(tokens), _SALVAGE_MAX_SPAN), 0, -1):
        for i in range(len(tokens) - length + 1):
            j = i + length
            if find_weapon(" ".join(tokens[i:j]))[0] is not None:
                spec["unknown"].extend(tokens[:i] + tokens[j:])
                return tokens[i:j]
    spec["unknown"].extend(tokens[1:])
    return tokens[:1]


_STANDARD_TARGET_WORDS = {"三靶", "标准靶", "百夫长", "benchmark"}
_RANKING_TARGET_WORDS = {"百夫长9999", "9999靶", "9999百夫长", "sp9999"}


_TARGET_HELP_MESSAGES = (
    "damage.help.target_default",
    "damage.help.target_ranking",
    "damage.help.target_overrides",
)


def target_help_lines(locale=None):
    return [ui(key, locale) for key in _TARGET_HELP_MESSAGES]


TARGET_HELP_ZH = target_help_lines("zh")
TARGET_HELP_EN = target_help_lines("en")


def default_target():
    return {
        "enemy": find_enemy_exact(DEFAULT_ENEMY),
        "faction": DEFAULT_FACTION,
        "level": DEFAULT_LEVEL,
        "steel_path": DEFAULT_STEEL_PATH,
        "headshot": DEFAULT_HEADSHOT,
        "fire_seconds": FIRE_SECONDS_DEFAULT,
        "overguard": None,
        "overguard_mode": "off",
        "shield_mode": None,
    }


def target_option(token):
    """读一个目标预设或开关。调用方按指令顺序应用。"""
    if token in _STANDARD_TARGET_WORDS | _RANKING_TARGET_WORDS:
        ranking = token in _RANKING_TARGET_WORDS
        return {
            **default_target(),
            "level": 9999 if ranking else DEFAULT_LEVEL,
            "headshot": True if ranking else DEFAULT_HEADSHOT,
            "fire_seconds": 180.0 if ranking else FIRE_SECONDS_DEFAULT,
            "overguard_mode": "on" if ranking else "off",
            "shield_mode": "off",
            "combat_options": {"weaponAiming": ranking},
            "enemy_miss": "",
        }
    if match := re.fullmatch(r"(?:lv(\d{1,4})|(\d{1,4})级?)", token):
        return {"level": int(match[1] or match[2])}
    if token in {"爆头", "头部", "headshot", "躯干", "不爆头", "body", "noheadshot"}:
        return {"headshot": token in {"爆头", "头部", "headshot"}}
    if token in {"瞄准", "aiming", "腰射", "hipfire"}:
        return {"combat_options": {"weaponAiming": token in {"瞄准", "aiming"}}}
    if token in {"钢路", "钢铁之路", "sp", "steelpath"}:
        return {"steel_path": True}
    if token in {"普通", "非钢路", "normal"}:
        return {"steel_path": False}
    if token in {"有超宏", "带超宏", "超宏", "overguard"}:
        return {"overguard_mode": "on", "overguard": None}
    if token in {"无超宏", "去超宏", "nooverguard"}:
        return {"overguard_mode": "off", "overguard": None}
    if match := re.fullmatch(r"(?:超宏|overguard)" + _NUM, token):
        return {"overguard_mode": "on", "overguard": float(match[1])}
    if token in {"无盾", "去盾", "noshield"}:
        return {"shield_mode": "off"}
    if token in {"有盾", "带盾", "护盾", "shield"}:
        return {"shield_mode": "on"}
    return {}


def merge_target_options(target, changes):
    combat = changes.get("combat_options")
    if combat:
        target["combat_options"] = {**target.get("combat_options", {}), **combat}
    target.update((key, value) for key, value in changes.items() if key != "combat_options")


# weapons_stats 的旧面板只标 Melee。这几类有专用 MOD，按随包配卡中的已装备架势
# 与 stances_stats.weapon_type 核对家族；同家族的 Prime、集团等变体共用类别。
_MELEE_MOD_FAMILIES = {
    "daggers": {
        "sheev",
        "rumblejack",
        "darkdagger",
        "ceramicdagger",
        "heatdagger",
        "karyst",
        "innodem",
    },
    "dualdaggers": {"nepheri", "fang", "etherdaggers", "okina"},
    "polearms": {
        "korumm",
        "serro",
        "kesheg",
        "sydon",
        "pupacyst",
        "lesion",
        "edun",
        "tonbo",
        "amanata",
        "orthos",
        "guandao",
        "cassowar",
    },
    "whips": {"verdilac", "lecta", "galvacord", "atterax", "scoliac", "spinnerex"},
    "thrownmelee": {
        "xoris",
        "falcor",
        "halikar",
        "pathocyst",
        "cerata",
        "kestrel",
        "glaive",
        "glaivevariant",
        "orvius",
    },
}


def _weapon_mod_types(weapon: dict) -> set[str]:
    category = _norm(weapon.get("category"))
    kind = _norm(weapon.get("type"))
    name = weapon.get("name") or ""
    if category in {"primary", "sentinel"}:
        # 部分主手霰弹枪的面板 type 是 Rifle（如 Kohm），使用随包武器分类补全。
        entries = paths.table_section(paths.load_table("dispositions_rivenmirror.json"), "entries")
        entry = entries.get(name) or {}
        kind = _norm(entry.get("riven_type")) or kind
        if category == "sentinel":
            category = {"pistol": "secondary", "melee": "melee", "glaive": "melee"}.get(
                kind, "primary"
            )
    if category == "secondary":
        types = {"secondary", "pistol"}
        if kind == "tome" or name.lower() in {"grimoire", "noctua"}:
            types.add("tome")
        return types
    if category == "primary":
        if kind == "shotgun":
            return {"primary", "shotgun"}
        types = {"primary", "rifle"}
        asset = (weapon.get("uniqueName") or "").lower()
        if asset in BOW_CLASS_UNIQUE or kind == "bow":
            types.add("bow")
        elif (
            "sniper" in _norm(weapon.get("type"))
            or "sniper" in asset
            or matching.strip_variant_norm(_norm(name))
            in {
                "komorex",
                "lanka",
                "perigale",
                "rubico",
                "snipetron",
                "sporothrix",
                "vadarya",
                "vectis",
                "vulkar",
            }
        ):
            types.add("sniper")
        else:
            types.add("assaultrifle")
        return types
    if category == "melee":
        types = {"melee", "stance", kind, kind + "s"}
        if kind == "glaive":
            types.add("thrownmelee")
        stem = matching.strip_variant_norm(_norm(name))
        types.update(label for label, members in _MELEE_MOD_FAMILIES.items() if stem in members)
        return types
    return {category}


def _mount_restriction(mod, weapon, extra):
    label = _zh_or_name(mod)
    note = str((mod.get("effects") or {}).get("note") or "").lower()
    trigger = (weapon or {}).get("trigger") or ""
    if (
        "only compatible" in note
        and "semi" in note
        and trigger.strip().lower() not in {"semi", "semi-auto"}
    ):
        return ui(
            "damage.mount_restriction.compatible_semi_auto_triggers_weapon_is",
            label=label,
            value_2=(
                _seg_name(trigger)
                if i18n.uses_tc_pack()
                else (trigger or "未知" if i18n.current_lang() == "zh" else trigger or "unknown")
            ),
        )
    if weapon and weapon["name"].lower() in (extra.get("excludes_weapons") or ()):
        return ui(
            "damage.mount_restriction.card_states_it_does_apply_to",
            label=label,
            name=_zh_or_name(weapon) if i18n.uses_tc_pack() else weapon["name"],
        )
    return ""


def _eligible_mods(mods, weapon, notes, validate):
    """按输入顺序保留可用卡，拒绝项不进入普通数值和镀层的二次折算。"""
    types = _weapon_mod_types(weapon) if validate and weapon and mods else set()
    displayed, active = [], []
    assets, names, families = set(), set(), {}
    family_index = None
    for mod in mods:
        extra = mod_extra(mod)
        if restriction := _mount_restriction(mod, weapon, extra):
            notes.append(restriction)
            displayed.append(mod)
            continue
        if not validate:
            displayed.append(mod)
            active.append(mod)
            continue
        label = _zh_or_name(mod)
        name = _norm(mod.get("name") or mod.get("zh"))
        asset = mod.get("_source_unique_name") or mod.get("uniqueName")
        if name in names or (asset and asset in assets):
            notes.append(ui("damage.eligible_mods.duplicate_mod_counted_once", label=label))
            continue
        compat = mod.get("compat") or ""
        if (
            weapon
            and compat
            and _norm(compat) not in types
            and _norm(compat) != _norm(weapon.get("name"))
        ):
            # 点名普通武器的专属卡兼容同族变体；点名特定变体的卡只接受上面的精确命中。
            specific = find_weapon_exact(compat) and not matching.variant_intent_any(compat)
            if specific and family_index is None:
                family_index = matching.family_index_snapshot()
            if not specific or matching.family_key(compat, family_index) != matching.family_key(
                weapon["name"], family_index
            ):
                notes.append(
                    ui(
                        "damage.eligible_mods.incompatible_counted",
                        label=label,
                        value_2=_zh_or_name(weapon),
                        compat=compat,
                    )
                )
                continue
        family = (
            extra.get("family")
            if extra.get("family_status") != "singleton_protocol_identifier"
            else None
        )
        if family and family in families:
            other = families[family]
            notes.append(
                ui("damage.eligible_mods.mutually_exclusive_counted", label=label, other=other)
            )
            continue
        if family:
            families[family] = label
        names.add(name)
        if asset:
            assets.add(asset)
        displayed.append(mod)
        active.append(mod)
    return displayed, active


_DAMAGE_NUMERIC_FIELDS = {
    "basedmg": "base_dmg",
    "multishot": "multishot",
    "critchance": "crit_chance",
    "critdmg": "crit_dmg",
    "hsmult": "headshot_bonus",
    "faction": "faction_dmg",
    "basearmor": "base_armor",
    "statusdmg": "status_dmg",
    "statuschance": "status_chance",
    "status": "status_types",
    "galv": "galv_stacks",
    "adaptation": "adapt",
    "combo": "combo_hits",
}
_DAMAGE_STACKS = {"viral", "magnetic", "corrosive"}
_DAMAGE_FORM_INPUTS = {
    "base form": "base",
    "alt fire": "alt_fire",
    "charged": "charged",
    "uncharged": "uncharged",
    "semi-auto": "semi_auto",
    "semi auto": "semi_auto",
    "semiauto": "semi_auto",
    "auto": "auto",
}
_DAMAGE_EVO_INPUTS = {
    "damage": "基伤",
    "crit": "暴击",
    "critdmg": "暴伤",
    "status": "触发",
    "multishot": "多重",
    "headshot": "爆头",
    "firerate": "射速",
    "reload": "装填",
    "combo": "连击",
    "punchthrough": "穿透",
    "magazine": "弹匣",
}
_DAMAGE_EN_NUMBER = re.compile(
    r"("
    + "|".join(sorted((*_DAMAGE_NUMERIC_FIELDS, *_DAMAGE_STACKS, "fire"), key=len, reverse=True))
    + r")\s*([+-]?\d+(?:\.\d+)?)(?:%|s)?$"
)
_DAMAGE_EN_VALENCE = re.compile(r"(?:kuva|tenet|coda)-?([a-z]+)(\d+(?:\.\d+)?)%?$")


def _set_damage_duration(spec, target, duration):
    seconds = min(FIRE_SECONDS_MAX, max(FIRE_SECONDS_MIN, duration))
    target["fire_seconds"] = seconds
    if seconds != duration:
        spec["notes"].append(
            ui(
                "damage.set_damage_duration.duration_is_clamped_to",
                value_1=f"{FIRE_SECONDS_MIN:g}",
                value_2=f"{FIRE_SECONDS_MAX:g}",
                duration=f"{duration:g}",
                seconds=f"{seconds:g}",
            )
        )


def parse_args(
    tokens: list[str],
    *,
    target_overrides=None,
    validate_mods=True,
    route="damage",
    apply_stacks=True,
) -> tuple[dict, list[str]]:
    """把 content tokens 拆成 (spec, 武器名 tokens)。"""
    token = _PARSE_DATA.set(_load())
    try:
        return _parse_args(
            tokens,
            target_overrides=target_overrides,
            validate_mods=validate_mods,
            route=route,
            apply_stacks=apply_stacks,
        )
    finally:
        _PARSE_DATA.reset(token)


def _tc_damage_arguments(tokens, route):
    """只规范化参数槽，武器、MOD、敌人与原始文本保留到各自解析器。"""
    from .parser import tc_filter_tokens

    words = tc_filter_tokens(route, "option")
    units = tc_filter_tokens(route, "unit")
    valence_prefixes = tc_filter_tokens(route, "valence_prefix")
    element_words = {
        language_term(key, "tc").text.casefold(): kind
        for kind, key in _DAMAGE_TYPE_TERMS.items()
        if kind in VALENCE_ALIASES or kind in _DAMAGE_STACKS
    }
    valence_words = {
        prefix + word: f"{canonical}-{element}"
        for prefix, canonical in valence_prefixes.items()
        for word, element in element_words.items()
        if element in VALENCE_ALIASES
    }
    factions = {}
    with i18n.use_lang("tc"):
        missing_label = ui("term.missing")
        for alias, faction in FACTION_ALIASES.items():
            if alias.isascii() and len(alias) > 1:
                label = faction_label(faction)
                if label != missing_label:
                    factions[label.casefold()] = alias
    options = {**element_words, **factions, **words}
    result = []
    for token in tokens:
        normalized = token.casefold()
        if normalized in options:
            result.append(options[normalized])
            continue
        if "=" in normalized:
            stem, rhs = normalized.split("=", 1)
            if stem in options:
                result.append(f"{options[stem]}={rhs}")
                continue
        match = re.fullmatch(r"([^0-9@=+\-]*)([@=+\-]?[0-9][0-9.]*)([^0-9]*)", normalized)
        if match:
            stem, number, unit = match.groups()
            if valence := valence_words.get(stem):
                result.append(valence + number + unit)
                continue
            if stem in options or unit in units:
                result.append((options.get(stem) or stem) + number + units.get(unit, unit))
                continue
        result.append(token)
    return result


_MOD_ADD_FIELDS = (
    "base_dmg",
    "multishot",
    "crit_chance",
    "crit_dmg",
    "headshot_bonus",
    "magazine_pct",
    "reload_pct",
    "status_dmg",
    "status_chance",
    "heavy_dmg",
    "initial_combo",
    "punch_through",
    "crit_per_combo",
    "status_per_combo",
    "dmg_per_status",
    "throw_dmg",
)


def empty_mod_effects() -> dict:
    return {
        **dict.fromkeys(_MOD_ADD_FIELDS, 0.0),
        "fire_rate_pct": 0.0,
        "fire_rate_mod_pct": 0.0,  # 弓和弩只翻倍卡面射速
        "crit_chance_heavy": 0.0,
        "faction_dmg": 0.0,
        "singles": {},
        "physical": {},
        "physical_convert": {},
        "conditional": [],
        "stance": None,
        "faction_dmg_of": [],
        "throw_max_stacks": 0,
        "no_fire_rate_mod": False,
    }


def apply_mod_effects(spec, mods):
    """按槽位顺序累计已装备 MOD 的效果。识卡传入已确认等级的 effects。"""
    for m in mods:
        eff = m.get("effects") or {}
        for key in _MOD_ADD_FIELDS:
            spec[key] += eff.get(key, 0.0)
        spec["fire_rate_pct"] += eff.get("fire_rate", 0.0)
        spec["fire_rate_mod_pct"] += eff.get("fire_rate", 0.0)
        # 斩铁：`+120% 暴击几率（重击时 x2）` → 重击额外再吃一份
        _hm = float(eff.get("heavy_crit_mult") or 1.0)
        if _hm > 1.0:
            spec["crit_chance_heavy"] += eff.get("crit_chance", 0.0) * (_hm - 1.0)
        # 物理转换（彗星弹等）：把 X% 物理伤害「搬」到该类型，总量不变
        for el, pct in (eff.get("physical_convert") or {}).items():
            spec["physical_convert"][el] = spec["physical_convert"].get(el, 0.0) + pct
        # 条件触发：只记录，绝不折进数值
        conditional = eff.get("conditional") or ()
        if conditional and i18n.uses_tc_pack():
            spec["conditional"].append(
                f"{_zh_or_name(m)}{ui('common.label_separator')}"
                + ui("damage.card_lines.conditional_triggers_stacks_unmodeled")
            )
        else:
            for c in conditional:
                spec["conditional"].append(
                    f"{_zh_or_name(m)}{ui('common.label_separator')}"
                    + str(c).replace("\\n", " ").replace("\r", "").replace("\n", " ")
                )
        # 架势：单独存，不参与上面的数值折算
        if (m.get("compat") or "") == "Stance":
            spec["stance"] = m
        # 奋力一掷：连续投掷的投掷伤害加成（每层 X%，最多 N 层）
        if eff.get("throw_max_stacks"):
            spec["throw_max_stacks"] = max(
                int(spec["throw_max_stacks"]), int(eff["throw_max_stacks"])
            )
        # 元素 / 物理 / 派系（这几项原先在循环外，被补丁误并进赋能循环了）
        _fac_of = str(eff.get("faction_of") or "")
        if eff.get("faction_mul"):  # 派系 MOD 是倍率写法（x1.3）
            _fac_pct = (eff["faction_mul"] - 1) * 100
        else:
            _fac_pct = eff.get("faction_dmg", 0.0)
        if _fac_of and _fac_pct:
            # 灭亡/歼灭类：按派系分桶，calculate 按最终派系取用
            # （2026-10-06 修：旧版折进通用桶，打任意派系都生效）
            spec["faction_dmg_of"].append([_fac_of, _fac_pct])
        else:
            spec["faction_dmg"] += _fac_pct
        for el, pct in (eff.get("elements") or {}).items():
            if el in _PHYS_TYPES:
                # 数据层历史双写（wfsim 同步把物理类型也写进 elements）——
                # 物理加成只走 physical 通道（同类型基值乘区），这里跳过防重复
                continue
            spec["singles"][el] = spec["singles"].get(el, 0.0) + pct
        for el, pct in (eff.get("physical") or {}).items():
            spec["physical"][el] = spec["physical"].get(el, 0.0) + pct
        note = eff.get("note") or ""
        if note:
            spec["notes"].append(f"{_zh_or_name(m)}{ui('common.label_separator')}{note}")
            if "fire rate cannot be modified" in note.lower():
                spec["no_fire_rate_mod"] = True


_RANKED_CONDITION_NUMBER = re.compile(r"(Stacks up to )?([+-]?\d+(?:\.\d+)?)(%|x\b)?")


def _ranked_stack_rules(mod):
    rules = mod_extra(mod).get("conditionals") or ()
    rank = mod.get("rank", mod.get("max_rank"))
    if not rules or rank == mod.get("max_rank"):
        return rules
    levels = (mod.get("levels") or (find_mod_exact(mod["name"]) or {}).get("levels")) or []
    if type(rank) is not int or not 0 <= rank < len(levels):
        return ()

    # 普通条件的结构化规则是满级数据。只有文字模板吻合时，才从等级行读取同一数值槽。
    def source_text(level):
        return " ".join(" ".join(level.get("conditional") or ()).split())

    maximum, current = source_text(levels[-1]), source_text(levels[rank])

    def template(text):
        return _RANKED_CONDITION_NUMBER.sub(r"\1#\3", text)

    if template(maximum) != template(current):
        return ()
    numbers = list(
        zip(
            _RANKED_CONDITION_NUMBER.findall(maximum),
            _RANKED_CONDITION_NUMBER.findall(current),
            strict=True,
        )
    )
    ranked = []
    for rule in rules:
        value = rule.get("value")
        if not rule.get("mappable") or value is None:
            continue
        values = {float(new[1]) for old, new in numbers if old[2] == "%" and float(old[1]) == value}
        if len(values) != 1:
            continue
        cap = rule.get("max_stacks")
        if cap is not None:
            caps = {int(new[1]) for old, new in numbers if old[0] and old[1] == str(cap)}
            if len(caps) == 1:
                cap = caps.pop()
            elif caps:
                continue
        ranked.append({**rule, "value": values.pop(), "max_stacks": cap})
    return ranked


def apply_galvanized_stacks(spec, mods):
    """在未计层的配装上按请求折算，最多计入卡面上限。"""
    if spec.get("galv_stacks") is not None:
        for m in mods:
            for cond in _ranked_stack_rules(m):
                if not cond.get("mappable") or not cond.get("field"):
                    continue
                # 层数 null = 来源原文没写（P4-A：不当作已证的 1 层），按 1 层计并在卡面注明
                _cap_known = cond.get("max_stacks") is not None
                cap = int(cond.get("max_stacks") or 1)
                n = cap if spec["galv_stacks"] == -1 else max(0, min(int(spec["galv_stacks"]), cap))
                if n <= 0:
                    continue
                add = float(cond.get("value") or 0.0) * n
                _fk = _EFFECT_TO_SPEC.get(cond["field"], cond["field"])
                spec[_fk] = spec.get(_fk, 0.0) + add
                _mn = m.get("zh") or m.get("name")  # 比对键（galv_mods），不随语言变
                _grant = cond.get("grants")
                _grant_label = _conditional_grant_label(_grant)
                spec["galv_applied"].append(
                    f"{_zh_or_name(m)} {_grant_label} +{add:.1f}%"
                    + (
                        ui("damage.parse_args.stacks", n=n, cap=cap)
                        if _cap_known
                        else ui("damage.parse_args.stack_count_stated_in_source_counted")
                    )
                )
                if _mn not in spec["galv_mods"]:
                    spec["galv_mods"].append(_mn)


def _parse_args(
    tokens: list[str], *, target_overrides, validate_mods, route, apply_stacks
) -> tuple[dict, list[str]]:
    spec: dict = {
        **default_target(),
        "base_armor": None,
        **empty_mod_effects(),
        "final_crit_multiplier_bonus": 0.0,
        "status_types": None,
        # 镀层堆叠（mods_wfsim_extra 结构化条件）：None=未指定，-1=满层，N=N 层
        "galv_stacks": None,
        "galv_applied": [],
        "galv_mods": [],  # 镀层条件已按层数计入的 MOD（卡面不再列为「条件触发未计入」）
        "combo_hits": 0,
        "heavy": False,
        "adapt": None,
        "_armor": 0.0,
        "throw_stacks": 3,
        # 赋能按实际等级折算常驻值。
        "arcanes": [],
        "arcane_texts": [],
        # 灵化进化选项（进化 基伤/暴击/爆头…）与 lich 回响加成
        "evo_keys": [],
        "lich_bonus": None,
        # 形态：None=默认原型（军械库常态）/ incarnon=灵化 / base=原型 / keep=不动（识卡）
        # / alt_fire 副开火 / charged 蓄力 / uncharged 未蓄力 / semi_auto 半自动 / auto 全自动
        "form": None,
        # 部署（Archgun）：None=默认（地面/大气）/ archwing / atmosphere
        "deployment": None,
        "notes": [],
        "unknown": [],
        "enemy_miss": "",  # 「对 XXX」里认不出的敌人名（卡面提示可用敌人）
        "viral": 0,
        "magnetic": 0,
        "corrosive": 0,
        "heat_strip": False,
        "mods": [],
        "errors": [],
    }
    target = {}
    explicit_enemy = None
    name_tokens: list[str] = []
    enemy_hint_pos = None  # 「对」之后第一个名字 token 的下标（该词按敌人解析）
    enemy_hint_raw = -1  # 「对」后紧跟的原始 token 下标（紧跟 = 无派系/等级词隔开）
    enemy_hint_adjacent = False
    tks = [t for t in tokens if t.strip()]
    if len(tks) > MAX_ARG_TOKENS:
        spec["notes"].append(
            ui("damage.parse_args.too_many_arguments_first_words_parsed", value_1=MAX_ARG_TOKENS)
        )
        tks = tks[:MAX_ARG_TOKENS]
    _long = [t for t in tks if len(t) > MAX_TOKEN_LEN]
    if _long:
        spec["unknown"].extend(t[:MAX_TOKEN_LEN] + "…" for t in _long)
        tks = [t for t in tks if len(t) <= MAX_TOKEN_LEN]
    if i18n.tc_commands():
        tks = _tc_damage_arguments(tks, route)
    elif route in {"damage", "scandamage"}:
        options = loadout_names.catalog().get("filters", {})
        tks = [options.get(t, t) for t in tks]
    tokens = tks  # 下文「进化 <关键词>」按下标取 tokens[i+1]，须与 tks 同一份列表
    i = 0
    while i < len(tks):
        t = tks[i]
        low = t.lower()
        nxt = tks[i + 1] if i + 1 < len(tks) else ""
        num_next = re.fullmatch(_NUM + r"%?", nxt)
        pair = f"{low} {nxt.casefold()}"
        damage_num = _DAMAGE_EN_NUMBER.fullmatch(low)
        paired_num = None if damage_num else _DAMAGE_EN_NUMBER.fullmatch(pair)
        if low in {"对", "vs", "versus"}:  # 「对 重机枪手」的介词：丢掉，但记下「下一个词是敌人」
            enemy_hint_pos = len(name_tokens)
            enemy_hint_raw = i + 1
            i += 1
            continue
        # 「对 百夫长」允许明确指定敌人；独立出现的「百夫长」才加载整套预设。
        option = {} if i == enemy_hint_raw and low == "百夫长" else target_option(low)
        if pair == "steel path":
            option = {"steel_path": True}
            i += 1
        if option:
            merge_target_options(target, option)
            if "enemy" in option and i == enemy_hint_raw:
                enemy_hint_pos = None
        elif low in ("火剥甲", "火焰剥甲", "strip"):
            spec["heat_strip"] = True
        elif re.fullmatch(r"(病毒|磁力|腐蚀)(\d{1,2})层?", low):
            m_st = re.fullmatch(r"(病毒|磁力|腐蚀)(\d{1,2})层?", low)
            key = {"病毒": "viral", "磁力": "magnetic", "腐蚀": "corrosive"}[m_st.group(1)]
            spec[key] = min(10, int(m_st.group(2)))
        elif hit := damage_num or paired_num:
            key, raw = hit.groups()
            value = float(raw)
            if key in _DAMAGE_STACKS:
                spec[key] = min(10, max(0, int(value)))
            elif key == "fire":
                _set_damage_duration(spec, target, value)
            else:
                field = _DAMAGE_NUMERIC_FIELDS[key]
                spec[field] = (
                    int(value)
                    if field in ("combo_hits", "status_types", "galv_stacks", "adapt")
                    else value
                )
            i += paired_num is not None
        elif (bonus := _DAMAGE_EN_VALENCE.fullmatch(low)) and bonus[1] in VALENCE_ALIASES:
            spec["lich_bonus"] = {"element": VALENCE_ALIASES[bonus[1]], "pct": float(bonus[2])}
        elif form := _DAMAGE_FORM_INPUTS.get(pair) or _DAMAGE_FORM_INPUTS.get(low):
            spec["form"] = form
            i += pair in _DAMAGE_FORM_INPUTS
        elif low in ("灵化", "灵化形态", "开灵化", "incarnon"):
            spec["form"] = "incarnon"
        elif low in ("基础形态", "基础面板", "base"):
            spec["form"] = "base"
        elif low == "alt_fire":
            spec["form"] = "alt_fire"
        elif low in _ALT_FORM_WORDS:
            # 非默认形态（2026-10-10 第三批）：用 weapon_attacks.json forms 整套替换主段与额外段
            spec["form"] = _ALT_FORM_WORDS[low]
            spec["form_word"] = low  # 原词（区分「满蓄力」与「完美射击」，见 _apply_alt_form）
        elif re.fullmatch(r"开火" + _NUM + r"(秒|s)?", low):
            # 火焰单例累加的开火时长（2026-10-10 第三批，见 steady_state_dps）
            _fs = float(re.search(_NUM, low).group(1))
            _set_damage_duration(spec, target, _fs)
        elif low in ("空战", "空战模式", "aerial"):
            spec["deployment"] = "archwing"
        elif low in ("地面", "大气", "地面模式", "ground"):
            spec["deployment"] = "atmosphere"
        elif low in ("进化", "evolve") and nxt:
            for end in range(min(len(tks), i + 1 + _SALVAGE_MAX_SPAN), i + 1, -1):
                text = " ".join(tks[i + 1 : end])
                if loadout_names.candidates("evolutions", text):
                    spec["evo_keys"].append(text)
                    i = end - 1
                    break
            else:
                spec["evo_keys"].append(
                    _DAMAGE_EVO_INPUTS.get(nxt.casefold().replace(" ", ""), nxt)
                )
                i += 1
        elif re.fullmatch(
            r"进化(基伤|伤害|暴击|暴伤|触发|多重|爆头|射速|装填|连击|穿透|弹匣)", low
        ):
            spec["evo_keys"].append(
                re.fullmatch(
                    r"进化(基伤|伤害|暴击|暴伤|触发|多重|爆头|射速|装填|连击|穿透|弹匣)", low
                ).group(1)
            )
        elif re.fullmatch(
            r"(赤毒|信条|终幕|回响)(辐射|火|冰|电|毒|磁力|病毒|爆炸|冲击|穿刺|切割)?"
            + _NUM
            + r"%?",
            low,
        ):
            m_l = re.fullmatch(
                r"(赤毒|信条|终幕|回响)(辐射|火|冰|电|毒|磁力|病毒|爆炸|冲击|穿刺|切割)?"
                + _NUM
                + r"%?",
                low,
            )
            el = VALENCE_ALIASES.get(m_l.group(2)) if m_l.group(2) else None
            spec["lich_bonus"] = {"element": el, "pct": float(m_l.group(3))}
        elif re.fullmatch(r"加成" + _NUM + r"%?", low):
            spec["lich_bonus"] = {"element": None, "pct": float(re.search(_NUM, low).group(1))}
        elif re.fullmatch(r"基甲" + _NUM + r"%?", low):
            spec["base_armor"] = float(re.search(_NUM, low).group(1))
        elif re.fullmatch(r"派系" + _NUM + r"%?", low):
            spec["faction_dmg"] = float(re.search(_NUM, low).group(1))
        elif m := re.fullmatch(r"基伤([+-]?\d+(?:\.\d+)?)%?", low):
            spec["base_dmg"] = float(m[1])
        elif re.fullmatch(r"多重" + _NUM + r"%?", low):
            spec["multishot"] = float(re.search(_NUM, low).group(1))
        elif re.fullmatch(r"暴率" + _NUM + r"%?", low):
            spec["crit_chance"] = float(re.search(_NUM, low).group(1))
        elif re.fullmatch(r"暴伤" + _NUM + r"%?", low):
            spec["crit_dmg"] = float(re.search(_NUM, low).group(1))
        elif m := re.fullmatch(r"(?:最终暴伤|flatcrit)" + _NUM, low):
            spec["final_crit_multiplier_bonus"] = float(m.group(1))
        elif re.fullmatch(r"(爆头倍率|爆头加成)" + _NUM + r"%?", low):
            spec["headshot_bonus"] = float(re.search(_NUM, low).group(1))
        elif re.fullmatch(r"(状态伤害|状态强度)" + _NUM + r"%?", low):
            spec["status_dmg"] = float(re.search(_NUM, low).group(1))
        elif re.fullmatch(r"(触发|触发率|触发几率|状态几率|触发几率)" + _NUM + r"%?", low):
            spec["status_chance"] = float(re.search(_NUM, low).group(1))
        # ★ 以下四类「关键词+数字」的数字**必填**（2026-10-09 修）：原正则写成 `_NUM + "?"`，
        #   裸词「镀层 / 异常 / 连击 / 连投」也会命中，随后 re.search(...).group 对 None 崩；
        #   而「镀层 分裂膛室」这类带空格的 MOD 名首词恰是「镀层」。改为必填后裸词
        #   落回名字分派（双词窗口拼回 MOD 名），认不出的进「未识别」明示。
        elif re.fullmatch(r"(异常|异常种类|异常数)" + _NUM, low):
            # 异况超量 / 镀层战术 按「目标身上异常种类数」加成
            spec["status_types"] = int(float(re.search(_NUM, low).group(1)))
        elif re.fullmatch(r"满镀层|镀层满|maxgalv", low):
            # 镀层堆叠：每张已装的镀层类卡按各自的满层数计入
            spec["galv_stacks"] = -1
        elif re.fullmatch(r"镀层" + _NUM, low):
            spec["galv_stacks"] = int(float(re.search(_NUM, low).group(1)))
        elif re.fullmatch(r"连击" + _NUM, low):
            spec["combo_hits"] = int(float(re.search(_NUM, low).group(1)))
        elif low in ("重击", "重击攻击") or pair == "heavy attack" or (low == "heavy" and not nxt):
            spec["heavy"] = True
            i += pair == "heavy attack"
        elif low in {"赋能", "arcane"}:
            rec, i = read_ranked_equipment(tks, i + 1, arcane=True)
            if rec and arcane_rank_valid(rec):
                spec["arcanes"].append(rec)
                if rec.get("text"):
                    spec["arcane_texts"].append(f"{rec.get('zh') or rec['name']}：{rec['text']}")
            elif rec:
                spec["errors"].append(
                    ui("riven.recommend.arcane_rank_must_be_0", max_rank=rec["max_rank"])
                )
            else:
                spec["errors"].append(ui("damage.parse_args.arcane_found", nxt=nxt))
            continue
        elif option := combat_option(low):
            key, value = option
            spec.setdefault("combat_options", {})[key] = value
        elif re.fullmatch(r"(连投|投掷层数)" + _NUM, low):
            spec["throw_stacks"] = int(float(re.search(_NUM, low).group(1)))
        elif low in ("投掷", "投掷伤害"):
            spec["throw_stacks"] = 3  # 默认按满层算
        elif re.fullmatch(r"适应" + _NUM + r"?", low):
            spec["adapt"] = int(float(re.search(_NUM, low).group(1))) if re.search(_NUM, low) else 1
        elif low == "适应":
            spec["adapt"] = 1
        elif (
            low
            in ("基伤", "多重", "暴率", "暴伤", "派系", "基甲", "爆头倍率", "爆头加成", "状态伤害")
            and num_next
        ):
            key = {
                "基伤": "base_dmg",
                "多重": "multishot",
                "暴率": "crit_chance",
                "暴伤": "crit_dmg",
                "派系": "faction_dmg",
                "基甲": "base_armor",
                "爆头倍率": "headshot_bonus",
                "爆头加成": "headshot_bonus",
                "状态伤害": "status_dmg",
            }[low]
            spec[key] = float(num_next.group(1))
            i += 1
        else:
            m_fac = re.fullmatch(r"对?([GgCcIi])系?" + _NUM + r"%?", t)
            elem_m = re.fullmatch(r"(" + "|".join(_RAW_ELEM_ALIASES) + r")" + _NUM + r"%?", low)
            phys_m = re.fullmatch(r"(" + "|".join(PHYS_ALIASES) + r")" + _NUM + r"%?", low)
            if m_fac:  # 对G30 / C30 这类派系 MOD 加成
                spec["faction_dmg"] = float(m_fac.group(2))
            elif elem_m:
                el = _RAW_ELEM_ALIASES[elem_m.group(1)]
                spec["singles"][el] = spec["singles"].get(el, 0.0) + float(elem_m.group(2))
            elif phys_m:
                el = PHYS_ALIASES[phys_m.group(1)]
                spec["physical"][el] = spec["physical"].get(el, 0.0) + float(phys_m.group(2))
            elif low in _RAW_ELEM_ALIASES and num_next:
                el = _RAW_ELEM_ALIASES[low]
                spec["singles"][el] = spec["singles"].get(el, 0.0) + float(num_next.group(1))
                i += 1
            elif low in PHYS_ALIASES and num_next:
                el = PHYS_ALIASES[low]
                spec["physical"][el] = spec["physical"].get(el, 0.0) + float(num_next.group(1))
                i += 1
            elif low in FACTION_ALIASES:
                target.update(enemy=None, faction=FACTION_ALIASES[low], enemy_miss="")
                if i == enemy_hint_raw:
                    enemy_hint_pos = None
            else:
                if i == enemy_hint_raw and enemy_hint_pos == len(name_tokens):
                    enemy_hint_adjacent = True
                name_tokens.append(t)
        i += 1

    # 剩下的 token 混着「武器名 / MOD 名 / 敌人名」：按**精确优先**的阶梯判定。
    # 顺序很关键（2026-09-16 修）：MOD 的子串匹配若排在敌人精确匹配之前，
    # 「Butcher」会被 MOD「Butcher's Revelry」抢走、「Comba」被「Combat Reload」抢走
    # → 敌人识别失败、还悄悄套了一张错卡。
    # 「对 XXX」是**明确的敌人意图**：先单独把它摘出来解析，免得被同名 MOD 抢走
    # （Scorch / Seeker 这两个名字在 MOD 表和敌人表里同时存在）。
    # 先按 3/2/1 词窗口做精确匹配（英文名常带空格，如 Eidolon Teralyst），
    # 再对单词做模糊（「重机枪手」→「重型机枪手」）。
    if enemy_hint_pos is not None and enemy_hint_pos < len(name_tokens):
        for size in (3, 2, 1):
            if enemy_hint_pos + size > len(name_tokens):
                continue
            cand = " ".join(name_tokens[enemy_hint_pos : enemy_hint_pos + size])
            e = find_enemy_exact(cand)
            if not e and size == 1:
                e = find_enemy(cand)
            if e:
                explicit_enemy = e
                del name_tokens[enemy_hint_pos : enemy_hint_pos + size]
                break
        else:
            # 「对」后的词不在敌人表（2026-10-10 敌人表精简到常用 19 个）：它是明确的敌人
            # 意图，不再落回 MOD/武器分派（修前「对 Butcher」会被 MOD 子串套上
            # Butcher's Revelry）；按未指定敌人（默认派系）计，卡面列出可用敌人。
            # 只在它不是武器名（含模糊，如「对 G系 绝路p」）时这样处理；「对」与它之间隔了
            # 派系/等级词时（「对 C系 膛线」）MOD 全名仍按 MOD 认。
            tok = name_tokens[enemy_hint_pos]
            if not find_weapon(tok)[0] and (enemy_hint_adjacent or not find_mod_exact(tok)):
                target.update(enemy=None, enemy_miss=tok)
                del name_tokens[enemy_hint_pos]

    weapon_tokens: list[str] = []
    pending = list(name_tokens)
    while pending:
        matched = False
        for level in _DISPATCH_LEVELS:
            # ⚠️ 模糊级别只允许**单词窗口**：两词串做 difflib 会把
            # 「绝路p 重型机枪手」整串判给敌人（相似度 0.77），顺手吞掉武器名
            if level == "weapon_exact":
                sizes = range(min(len(pending), _SALVAGE_MAX_SPAN), 0, -1)
            else:
                sizes = (1,) if level in _FUZZY_LEVELS else (2, 1)
            for size in sizes:
                if size > len(pending):
                    continue
                tok = " ".join(pending[:size])
                hit = _classify_token(tok, level)
                if not hit:
                    continue
                kind, obj = hit
                if kind == "weapon":
                    weapon_tokens.append(tok)
                elif kind == "mod":
                    spec["mods"].append(obj)
                elif explicit_enemy is None:
                    explicit_enemy = obj
                del pending[:size]
                matched = True
                break
            if matched:
                break
        if not matched:
            spec["unknown"].append(pending[0])
            del pending[:1]
    if not weapon_tokens and spec["unknown"]:
        # 一个武器片段都没认出来：把第一个未识别词当武器名交给上层，
        # 好让用户看到「没找到「XXX」」而不是一份使用说明
        weapon_tokens.append(spec["unknown"].pop(0))

    # 武器名抢救：剩下的 token 里若混进了没人认领的垃圾（例如没录进名表的
    # MOD、错别字），整串拼起来就查不到武器 → 那时退一步，挑**能查到武器的最长
    # 片段**当武器名，剩下的记进 unknown，卡面明确写出「未识别」。
    weapon_tokens = _salvage_weapon(weapon_tokens, spec)

    if explicit_enemy:
        target.update(enemy=explicit_enemy, faction=explicit_enemy["faction"])
    merge_target_options(spec, target)
    if target_overrides is not None:
        target_overrides.update(target)

    # 武器记录（扳机限制卡要用）：Cannonade 系「仅限半自动扳机」是装备规则，
    # 只对扳机为 Semi 的武器生效；点射（Burst）不算半自动 —— wiki Cannonade
    # 表逐武器核对过（Burston 不吃 Semi-Rifle Cannonade）。
    weapon_rec = None
    _wj = " ".join(weapon_tokens).strip()
    if _wj:
        weapon_rec = find_weapon(_wj)[0]
        if weapon_rec:
            spec["evo_keys"] = [evolution_code(weapon_rec, key) or key for key in spec["evo_keys"]]
    spec["mods"], active_mods = _eligible_mods(
        spec["mods"], weapon_rec, spec["notes"], validate_mods
    )

    apply_mod_effects(spec, active_mods)
    if apply_stacks:
        apply_galvanized_stacks(spec, active_mods)

    # 赋能：**只有能被解析成无条件数值的部分才计入**。武器赋能绝大多数是
    # 「On X: Y% chance for +Z」这种条件触发（如 Arcane Fury），把它们当常驻加成
    # 会系统性高估 —— 所以默认只在卡面列出效果原文，条件性的不折进数值。
    for _arc in spec["arcanes"]:
        _text = (_arc.get("text") or "").lower()
        _conditional = any(
            k in _text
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
        if _conditional:
            continue
        _eff = arcane_level_effects(_arc)
        for key in (
            "base_dmg",
            "multishot",
            "crit_chance",
            "crit_dmg",
            "fire_rate",
            "status_chance",
        ):
            if _eff.get(key):
                # fire_rate → fire_rate_pct（原写法 spec["fire_rate"] += … 会 KeyError）
                _sk = _EFFECT_TO_SPEC.get(key, key)
                spec[_sk] = spec.get(_sk, 0.0) + float(_eff[key])
    return spec, weapon_tokens


QUANTIZATION_DENOMINATOR = 32.0  # U40 起 1/32（此前 1/16）


def quantize_damage(per_type: dict[str, float], modded_base: float) -> dict[str, float]:
    """伤害量化：每个类型的值取整到 ``modded_base / 32`` 的整数倍（四舍五入 floor(y+0.5)）。

    依据：wiki Damage/Calculation §Quantization —— ``Scale = Modded Base Damage / 32``，
    ``Quantized(x) = sign(x)·floor(|x|·32 + 0.5)/32``，量化后才乘其它倍率（派系等）。
    ★ 分母是 ModdedBase = 基础 ×(1 + 基伤 MOD [+ 加法型 CO])，**不含元素、不含物理单项 MOD**
    （wiki Quantization：scale = Modded Base Damage / 32，「Elemental and Physical bonuses do not
    affect the scale」；物理单项 MOD 乘在该类型基值上再取整，元素单独量化后相加）。
    纯物理也会动：各类型占比不是 1/32 整数倍时同样取整（wiki 例 30/30/40 ⇒ 100 面板实打
    103.125）；混元素 / 物理单项 MOD 时偏差更明显（± 几个百分点）。
    量化到 0 的类型直接去掉（否则护甲后「每类型至少 1 点」会凭空造出伤害）。
    """
    if modded_base <= 0:
        return per_type
    sc = modded_base / QUANTIZATION_DENOMINATOR
    out: dict[str, float] = {}
    for k, v in per_type.items():
        scaled = abs(v) / sc
        steps = math.floor(scaled)
        # 中间乘除可能把恰好半步压低一个浮点间隔。
        if scaled > steps and math.nextafter(scaled, math.inf) >= steps + 0.5:
            steps += 1
        q = steps * sc
        if q > 0:
            out[k] = q if v >= 0 else -q
    return out


def _hit_from_damage(
    dmg: dict,
    total: float,
    spec: dict,
    fac_table: dict,
    faction: str,
    dr: float,
    viral_mult: float,
    mag_mult: float,
    n_types: int = 0,
    stance_mult: float = 1.0,
    with_co: bool = True,
    co_mode: str = "additive_with_base_damage",
    quantize: bool = True,
) -> tuple[dict, dict, dict, float]:
    """给定**一段攻击**的伤害构成，算出 MOD 后的各类型值与对血/对盾明细。

    抽出来是为了让「普通攻击」之外的段（投掷、投掷爆炸、震地、充能投掷…）
    走**完全相同的规则**去算，而不是按普通攻击等比缩放（缩放会把元素合成、
    派系弱点、护甲减免全算错——各段的类型构成常常完全不同）。

    返回 ``(MOD 后各类型, 对血各类型, 对盾各类型, MOD 后基础总伤)``。

    ``with_co=False``：不计异况超量类加成（CO 只作用于**直击**，2026-10-09 修，
    DoT 种子取 CO 之前的 ``mb_live``（wiki 未写明 CO 是否带进 DoT，按此口径），范围段
    默认不吃 CO（wiki Condition_Overload_(Mechanic)「Direct Damage」专指不含范围爆炸伤害）。
    修前 CO 0→80 时 Braton Prime 切割 DoT 84.7→282.2、Kuva Ogris 爆炸段 150.5→511.6。

    ``quantize=False``：不做伤害量化 —— 只给「军械库面板」复算用（面板显示的是量化前的值，
    识卡截图实测 Xoris「总计 156>264」= 未量化和；量化后实打 262.5）。

    ``co_mode``（co_behavior.json，由 wiki Condition_Overload_(Mechanic) §Attack Catalog 生成）：
    ``additive_with_base_damage`` = 与基伤同一加法括号（Adding）；``independent`` = 独立乘区
    ×(1+CO)（Multiplying）；``inert`` = CO 无效（Does not apply）。
    """
    # 异况超量 / 镀层战术：目标身上每种异常 +N%，**进基伤组**
    # （wiki Condition Overload 原式：Total = 基础 ×[1+伤害MOD+(CO×n)]×(1+元素MOD)）
    # n_types（目标身上异常种类数）由 calculate 统一算好传进来：
    # 这里拿不到 weapon，没法判断武器自身有没有触发率
    _n_types = max(0, int(n_types or 0))
    _co = spec["dmg_per_status"] * _n_types if (with_co and co_mode != "inert") else 0.0
    if co_mode == "independent":
        after_base = max(0.0, 1 + spec["base_dmg"] / 100.0)
        _co_indep = 1 + _co / 100.0
    else:
        after_base = max(0.0, 1 + (spec["base_dmg"] + _co) / 100.0)
        _co_indep = 1.0
    per_type: dict[str, float] = {}
    for k, v in dmg.items():
        # ⚠️ 大小写不敏感：武器数据里是 shieldDrain/healthDrain 这种 camelCase，
        #    而 _SKIP_TYPES 是小写 —— 不加 .lower() 就会把「护盾吸取」当伤害算
        if k in ("total",) or k.lower() in _SKIP_TYPES or not isinstance(v, (int, float)) or v <= 0:
            continue
        phys = 1 + spec["physical"].get(k, 0.0) / 100.0
        per_type[k] = per_type.get(k, 0.0) + v * after_base * phys
    base_total_after = float(total or sum(per_type.values())) * after_base
    for el, pct in compose_elements(spec["singles"]).items():
        per_type[el] = per_type.get(el, 0.0) + base_total_after * pct / 100.0

    # Update 45: Tau-物理复合（束缚 Bind / 穿骨 Marrow / 撕裂 Rend）。
    # 按 wfsim 29e9957b8 规则：武器带 Tau 时，按槽位顺序找第一张已装备且对应物理通道 > 0
    # 的物理 MOD，将其物理伤害与全部 Tau 合并为对应复合类型；未装备对应物理 MOD 时保留纯 Tau。
    if per_type.get("tau", 0.0) > 0:
        for phys_el, phys_pct in spec["physical"].items():
            if (
                phys_pct > 0
                and phys_el in _TAU_PHYSICAL_COMPOUND
                and per_type.get(phys_el, 0.0) > 0
            ):
                comp = _TAU_PHYSICAL_COMPOUND[phys_el]
                merged = per_type.pop(phys_el) + per_type.pop("tau")
                per_type[comp] = per_type.get(comp, 0.0) + merged
                break

    # 物理转换（彗星弹/锯齿弹/穿刺弹…）：把 X% 的**物理伤害**搬到目标类型，
    # 总量不变（wiki：only converts physical damage；且同时只能装一张）。
    if spec["physical_convert"]:
        _phys_now = {k: v for k, v in per_type.items() if k in _PHYS_TYPES}
        _ptot = sum(_phys_now.values())
        if _ptot > 0:
            for el, pct in spec["physical_convert"].items():
                amount = _ptot * pct / 100.0
                for k in _phys_now:
                    per_type[k] -= amount * (per_type[k] / _ptot)
                per_type[el] = per_type.get(el, 0.0) + amount

    # ★ 伤害量化（2026-10-10 加）：每个类型取整到 ModdedBase/32 的整数倍，再进 CO 独立乘区 /
    #   派系 / 护甲 / 暴击。见 quantize_damage。
    if quantize:
        per_type = quantize_damage(per_type, base_total_after)

    # CO 独立乘区（co_mode == independent）：整段直击 ×(1+CO)，不被基伤 MOD 稀释
    #   —— 在量化**之后**乘（wiki Quantization：其它乘区「only multiply final quantized values」）
    if _co_indep != 1.0:
        per_type = {k: v * _co_indep for k, v in per_type.items()}

    # 架势倍率：近战每一段都按连招倍率放大（默认取站立连招的每段平均）
    if stance_mult and stance_mult != 1.0:
        per_type = {k: v * stance_mult for k, v in per_type.items()}

    fac_mod = 1 + spec["faction_dmg"] / 100.0
    per_type_health: dict[str, float] = {}
    per_type_shield: dict[str, float] = {}
    for k, v in per_type.items():
        vm = fac_table.get(k, {}).get(faction, 1.0)
        d = v * fac_mod * vm
        # 打血：护甲减免后**每个伤害类型至少 1 点**（wiki Armor），再乘病毒。
        # 只对有伤害的类型兜底：直击 0 的段（Simulor 系 Orb Launch，b7 批）加元素 MOD 后各类型仍是
        # 0，修前被抬成每类型 1 点（重力奇点拟成枪 火 90 + 触发 90 ⇒ 直击 1.12）
        per_type_health[k] = _after_armor(d, dr) * viral_mult
        per_type_shield[k] = 0.0 if k == "toxin" else d * mag_mult
    return per_type, per_type_health, per_type_shield, base_total_after


_EVO_DATA: Optional[dict] = None
_LICH_DATA: Optional[dict] = None
_INC_FORMS: Optional[dict] = None


_WEAPON_ATTACKS: Optional[dict] = None


def _load_weapon_attacks() -> dict:
    """武器的结构化额外段（radial/cluster 等，wiki 武器模块生成，key = 小写 uniqueName）。"""
    global _WEAPON_ATTACKS
    if _WEAPON_ATTACKS is None:
        try:
            _WEAPON_ATTACKS = json.loads(
                (_DATA / "weapon_attacks.json").read_text(encoding="utf-8")
            )
        except Exception:  # noqa: BLE001
            _WEAPON_ATTACKS = {}
    return _WEAPON_ATTACKS


def _load_incarnon_forms() -> dict:
    """灵化面板或近战形态加成（wiki 生成，key = 小写 uniqueName）。"""
    global _INC_FORMS
    if _INC_FORMS is None:
        try:
            _INC_FORMS = json.loads((_DATA / "incarnon_forms.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _INC_FORMS = {}
    return _INC_FORMS


def _apply_incarnon_form(spec: dict, w: dict) -> dict:
    """灵化形态切换：**默认原型，写「灵化」才切灵化形态**。

    spec["form"]：None=默认（原型）/ "incarnon"=灵化 / "base"=原型（显式）/
    "keep"=不动（识卡用：面板已反推过）。
    ★ 2026-10-09 改（维护者定，推翻 2026-09-17「默认开灵化」）：灵化是临时形态（弱点命中
    充能、备用开火切入、打空切回），军械库常态是原型（如 Latron Prime 原型射速 4.17、
    灵化 3.33）。旧默认让「拉特昂 Prime + 关键延迟」得 2.66 而非
    游戏面板的 3.33。
    灵化形态是另一套基础面板（伤害向量/暴击/触发/射速），MOD 照常叠算；
    带范围（radial）段的形态在卡面标注 AoE 值（不并入主段数值）。
    """
    form = spec.get("form")
    if form == "keep" or form in ALT_FORM_KINDS:
        return w  # 副开火 / 蓄力 等非默认形态走 _apply_alt_form
    key = str(w.get("uniqueName") or "").lower()
    inc = _load_incarnon_forms().get(key)
    if not inc:
        if form == "incarnon":
            spec["notes"].append(ui("damage.apply_incarnon_form.no_incarnon_form_data_on_record"))
        return w
    if form == "base":
        spec["notes"].append(ui("damage.apply_incarnon_form.form_base_form_add_incarnon_to"))
        return w
    if form != "incarnon":  # None = 默认原型
        spec["notes"].append(ui("damage.apply_incarnon_form.form_base_form_default_weapon_an"))
        return w
    if inc.get("kind") == "melee_native" and not inc.get("damage_conversion"):
        speed = float(inc["attack_speed_multiplier"])
        reach = float(inc["range_bonus_m"])
        spec["notes"].extend(
            [
                ui(
                    "damage.apply_incarnon_form.form_native_melee_incarnon_normal_attacks",
                    value_1=f"{(speed - 1) * 100:g}",
                ),
                ui(
                    "damage.apply_incarnon_form.range_is_informational_extra_attacks_activation",
                    reach=f"{reach:g}",
                ),
            ]
        )
        return {**w, "fireRate": float(w.get("fireRate") or 0.0) * speed}
    if inc.get("kind") == "melee_native":
        # 原生近战只接入来源明确的普通攻击。物理 MOD 转换先后未定，calculate
        # 在进入这里前拒绝相关组合，不能把物理转换套在一份已含 IPS 加成的面板上。
        w2 = dict(w)
        dmg = dict(w.get("damage") or {})
        conv = inc["damage_conversion"]
        source, target = conv["from"], conv["to"]
        amount = float(dmg.get(source) or 0.0) * float(conv["ratio"])
        dmg[source] = float(dmg.get(source) or 0.0) - amount
        dmg[target] = float(dmg.get(target) or 0.0) + amount
        w2["damage"] = dmg
        speed_mult = float(inc["attack_speed_multiplier"])
        w2["fireRate"] = float(w.get("fireRate") or 0.0) * speed_mult
        spec["notes"].append(
            ui(
                "damage.apply_incarnon_form.form_native_melee_incarnon_active_normal",
                speed_mult=f"{speed_mult:g}",
            )
        )
        spec["notes"].append(
            ui(
                "damage.apply_incarnon_form.attack_range_is_informational_hit_counts",
                value_1=f"{float(inc.get('range_bonus_m') or 0.0):g}",
            )
        )
        spec["notes"].append(ui("damage.apply_incarnon_form.counted_time_heavy_attack_slam_heavy"))
        return w2
    if inc.get("kind") == "melee_buff":
        # Genesis EVO I 的近战伤害与压迫点同桶，不是另一套基础伤害面板。
        # calculate 已深拷贝 spec，重复复算或识卡 keep 不会累积这项临时加成。
        bonus = float(inc.get("damage_mod_pct") or 0.0)
        spec["base_dmg"] += bonus
        spec["notes"].append(
            ui("damage.apply_incarnon_form.form_melee_incarnon_active_evo_base", bonus=f"{bonus:g}")
        )
        spec["notes"].append(ui("damage.apply_incarnon_form.base_damage_bonus_is_counted_time"))
        return w
    w2 = dict(w)
    dmg = dict(inc.get("damage") or {})
    w2["damage"] = dmg
    for src, dst in (
        ("criticalChance", "criticalChance"),
        ("criticalMultiplier", "criticalMultiplier"),
        ("procChance", "procChance"),
        ("fireRate", "fireRate"),
        ("multishot", "multishot"),
    ):
        if inc.get(src) is not None:
            w2[dst] = inc[src]
    set_form_cadence(w2, inc)  # 点射 / 蓄力随灵化形态（b6 批）
    # 灵化弹池（2026-10-09 C 批）：灵化形态的子弹由能量槽供给，不是弹匣 ——
    # 持续 DPS 的「弹匣 + 装填」循环按 pseudo_reload（弹池 = wiki IncarnonCharges；循环停顿 =
    # 原型装填 + 1 s 变形，我方建模约定，见 build_incarnon_forms.py）。修前沿用原型弹匣 / 装填
    # （拉特昂 Prime 灵化按 15 发 / 2.4s 算，应为 40 发 / 3.4s）
    pr = inc.get("pseudo_reload") or {}
    if pr.get("magazine") and pr.get("reload_seconds"):
        w2["magazineSize"] = float(pr["magazine"])
        w2["reloadTime"] = float(pr["reload_seconds"])
    txt = ui(
        "damage.apply_incarnon_form.form_incarnon_form_base", value_1=f"{dmg.get('total', 0):g}"
    )
    if pr.get("magazine"):
        # 枪械灵化没有时限，打空灵化弹药或手动切回才结束；再次灵化要靠命中重新充能（wiki 各 Incarnon
        # Genesis 页）—— 持续 DPS 按「打空即切回再切灵化」算，是上限
        txt += ui(
            "damage.apply_incarnon_form.incarnon_ammo_shots_sustained_dps_assumes",
            magazine=f"{pr['magazine']:g}",
        )
    rad = inc.get("radial") or {}
    if rad.get("damage"):
        txt += ui(
            "damage.apply_incarnon_form.radial_segment_radius_resolved_separately",
            value_1=f"{rad['damage'].get('total', 0):g}",
            value_2=f"{rad.get('radius_m', 0):g}",
        )
    if inc.get("forced_procs"):
        txt += ui(
            "damage.apply_incarnon_form.forced_procs",
            value_1=(
                "、".join((TYPE_ZH.get(x, x) for x in inc["forced_procs"]))
                if i18n.current_lang() == "zh"
                else ", ".join((_ty(x) for x in inc["forced_procs"]))
            ),
        )
    rc = inc.get("ricochet") or {}
    if rc.get("bounces"):
        txt += ui("damage.apply_incarnon_form.ricochet_damage_counted", bounces=rc["bounces"])
    spec["notes"].append(txt)
    return w2


# 形态关键词 → spec["form"]（parse_args 用）
_ALT_FORM_WORDS = {
    "副开火": "alt_fire",
    "次要开火": "alt_fire",
    "备用开火": "alt_fire",
    "蓄力": "charged",
    "蓄力射击": "charged",
    "满蓄力": "charged",
    # 完美射击与满蓄力的暴击参数不同，例如太始弓。按原词选择各自的形态键。
    # 仅收录一种形态时，由 _apply_alt_form 依据已有键名注明实际形态。
    "完美": "charged",
    "完美射击": "charged",
    "完美蓄力": "charged",
    "未蓄力": "uncharged",
    "不蓄力": "uncharged",
    "半自动": "semi_auto",
    "全自动": "auto",
}
# 非默认形态（2026-10-10 第三批）：spec["form"] → 形态种类（weapon_attacks.json 的
# forms 键前缀 <kind>:<wiki 攻击名>）。只在用户显式写了关键词时生效；默认口径不读 forms。
ALT_FORM_KINDS = {
    "alt_fire": "副开火",
    "charged": "蓄力",
    "uncharged": "未蓄力",
    "semi_auto": "半自动",
    "auto": "全自动",
}
_ALT_FORM_WFSIM = {"uncharged": "base"}  # 我方关键词 → 形态种类名（其余同名）
_PERFECT_WORDS = ("完美", "完美射击", "完美蓄力")
_ALT_FORM_EN = {
    "alt_fire": "Alt Fire",
    "charged": "Charged",
    "uncharged": "Uncharged",
    "semi_auto": "Semi-Auto",
    "auto": "Full-Auto",
}


def _weapon_attacks_rec(weapon: dict) -> dict:
    return _load_weapon_attacks().get(str((weapon or {}).get("uniqueName") or "").lower()) or {}


def selected_form(spec: dict, weapon: dict) -> tuple[str, dict]:
    """当前实际计算的形态：("default", {}) / ("incarnon", <forms 里的灵化记录或 {}>) /
    (<非默认形态种类>, <forms 记录>)。选了形态但该武器没有对应数据 ⇒ 回落 default。"""
    form = spec.get("form")
    forms = _weapon_attacks_rec(weapon).get("forms") or {}
    if form == "incarnon":
        inc = _load_incarnon_forms().get(str(weapon.get("uniqueName") or "").lower())
        if inc and inc.get("kind") == "melee_native":
            # 普通攻击局部模型不得带入旧底库或结构化表中的其它形态攻击段。
            return "incarnon", {}
        if not inc or inc.get("kind") == "melee_buff":
            # 近战 EVO I 叠加基伤，不替换原攻击；仍保留基础重击/震地等段和参照面板。
            return "default", {}
        hit = sorted(k for k in forms if k.startswith("incarnon:"))
        return "incarnon", (forms[hit[0]] if hit else {})
    if form in ALT_FORM_KINDS:
        kind = _ALT_FORM_WFSIM.get(form, form)
        hit = sorted(k for k in forms if k.startswith(kind + ":"))
        if kind == "charged" and len(hit) > 1:
            # 完美射击与普通满蓄力并存（Nataruk / Cinta）：按用户原词挑
            want = spec.get("form_word") in _PERFECT_WORDS
            hit = sorted(hit, key=lambda k: ("perfect" in k) != want)
        if not hit and kind in ("alt_fire", "charged"):
            # 「副开火」与「蓄力」互为回落：同一攻击 wiki 有的叫 Alt-Fire（Stahlta / Larkspur 的
            # 蓄力副开火），有的只写蓄力（EFV-5 Jupiter Buckshot）；副开火要求带蓄力时间才算蓄力
            other = "charged" if kind == "alt_fire" else "alt_fire"
            hit = sorted(
                k
                for k in forms
                if k.startswith(other + ":")
                and (kind == "alt_fire" or forms[k].get("charge_seconds"))
            )
        if hit:
            return form, forms[hit[0]]
    return "default", {}


# ---------------------------------------------------------------------------
# 射击节奏（2026-10-10 b6 批）：点射 / 蓄力 → 每秒有效射弹数
# ---------------------------------------------------------------------------
# 武器字典上的节奏字段：burstCount / burstDelay（点射，weapons_stats 由 build_damage_data.py
# BURST_FIX 写入；形态来自 weapon_attacks / incarnon_forms 的 burst）、chargeTime（蓄力秒数，
# 默认形态取 weapon_attacks.json 顶层 charge_seconds，形态取该形态的）、chargeCadence（"draw" =
# 弓 / Lanka，不付「1/射速」那一项，CHARGE_DRAW_ONLY）、ammoCost（每发耗弹：weapons_stats 由
# build_damage_data.py AMMO_COST_FIX 写入，形态取 weapon_attacks forms 的 ammo_cost，b7 批）。
_CADENCE_KEYS = ("burstCount", "burstDelay", "chargeTime", "ammoCost")


def set_form_cadence(w: dict, rec: dict) -> None:
    """形态整套替换主段时，节奏字段随形态走：形态带 burst / charge_seconds 就写，没有就去掉
    母武器的（Burston 灵化是全自动，不能沿用原型的 3 连发）。每发耗弹取形态自己的 ammo_cost
    （b7 批：Zenith 半自动 3、Staticor 未蓄力 1、Cedo 副开火 0…），不带则回到 1（灵化形态对
    能量槽每发 1）。"""
    for k in _CADENCE_KEYS:
        w.pop(k, None)
    b = rec.get("burst") or {}
    if int(b.get("count") or 0) > 1:
        w["burstCount"] = int(b["count"])
        w["burstDelay"] = float(b.get("delay_seconds") or 0.0)
    # 0.0 而不是删键：_apply_panel_overrides 见到键就不再回填默认形态的蓄力秒数（识卡面板路径）
    w["chargeTime"] = float(rec.get("charge_seconds") or 0.0)
    if rec.get("ammo_cost") is not None:
        w["ammoCost"] = float(rec["ammo_cost"])


# 进化关键词的英文写法（与 commands 的 _DMG_EN_EVO 互为反查，仅用于提示里回显）
_EVO_KEY_EN = {
    "基伤": "damage",
    "暴击": "crit",
    "暴伤": "critdmg",
    "触发": "status",
    "多重": "multishot",
    "爆头": "headshot",
    "射速": "firerate",
    "装填": "reload",
    "连击": "combo",
    "穿透": "punchthrough",
    "弹匣": "magazine",
}


def _alt_form_label(form):
    if i18n.uses_tc_pack():
        if segment := _FORM_DISPLAY_SEGMENTS.get(form):
            return _seg_name(segment)
        return ui("damage.form.uncharged")
    return ALT_FORM_KINDS[form] if i18n.current_lang() == "zh" else _ALT_FORM_EN[form]


_FORM_DISPLAY_SEGMENTS = {
    "alt_fire": "Alternate Fire",
    "charged": "Charge",
    "semi_auto": "Semi",
    "auto": "Auto",
}


def _apply_alt_form(spec: dict, w: dict) -> dict:
    """非默认形态（副开火 / 蓄力 / 未蓄力 / 半自动 / 全自动）：用 weapon_attacks.json
    forms 里该形态的整套面板替换主段（伤害向量 / 暴击 / 触发 / 射速 / 多重），额外段在
    calculate 里同样整套换成该形态的（原型的范围段不参与）。弹匣 / 装填沿用母武器（wiki 灵化
    形态通常不单列弹匣 / 装填）。没有该形态数据 ⇒ 按默认形态算并注明。"""
    form = spec.get("form")
    if form not in ALT_FORM_KINDS:
        return w
    kind, rec = selected_form(spec, w)
    label = _alt_form_label(form)
    if kind == "default":
        if _weapon_attacks_rec(w).get("main_form") == _ALT_FORM_WFSIM.get(form, form):
            # 默认主段本身就是这一形态（如 Nataruk 默认 = 快速射击 = 未蓄力）
            spec["notes"].append(
                ui("damage.apply_alt_form.is_weapon_default_main_segment_calculated", label=label)
            )
        else:
            spec["notes"].append(
                ui("damage.apply_alt_form.no_form_data_weapon_covered_by", label=label)
            )
        return w
    main = rec.get("main") or {}
    _key = next((k for k, v in (_weapon_attacks_rec(w).get("forms") or {}).items() if v is rec), "")
    if form == "charged" and "perfect" in _key:
        # 数据是「完美射击」：标签照实写；用户写的是满蓄力 / 蓄力 ⇒ 明说没有普通满蓄力数据
        label = (
            _seg_name("Perfect Shot")
            if i18n.uses_tc_pack()
            else ui("damage.apply_alt_form.perfect_shot")
        )
        if spec.get("form_word") not in _PERFECT_WORDS:
            spec["notes"].append(ui("damage.apply_alt_form.perfect_shot_release_at_exact_moment"))
    w2 = dict(w)
    if main.get("damage"):
        w2["damage"] = dict(main["damage"])
    for src in ("criticalChance", "criticalMultiplier", "procChance", "fireRate", "multishot"):
        if main.get(src) is not None:
            w2[src] = main[src]
    set_form_cadence(w2, rec)
    _ftot = (main.get("damage") or {}).get("total", 0)
    txt = ui(
        "damage.apply_alt_form.form_base",
        label=label,
        value_2=rec.get("name") or "",
        ftot=f"{_ftot:g}",
    )
    if rec.get("charge_seconds"):
        # 蓄力节奏（b6 批起建模）：cadence_fire_rate 按 wiki Fire Rate 换算有效射速
        txt += ui(
            "damage.apply_alt_form.charge_dps_includes_charge_time",
            charge_seconds=f"{rec['charge_seconds']:g}",
        )
    if (rec.get("burst") or {}).get("count", 0) > 1:
        txt += ui("damage.apply_alt_form.shot_burst", count=rec["burst"]["count"])
    txt += ui("damage.headshot_profile.value_2")
    if rec.get("segments"):
        txt += ui("damage.apply_alt_form.radial_cluster_segments_use_form")
    if rec.get("forced_procs"):
        txt += ui(
            "damage.apply_incarnon_form.forced_procs",
            value_1=(
                "、".join((TYPE_ZH.get(x, x) for x in rec["forced_procs"]))
                if i18n.current_lang() == "zh"
                else ", ".join((_ty(x) for x in rec["forced_procs"]))
            ),
        )
    spec["notes"].append(txt)
    return w2


def _load_evo_data() -> tuple[dict, dict]:
    """懒加载 evolutions.json / lich_valence.json（缺失时给空表）。"""
    global _EVO_DATA, _LICH_DATA
    if _EVO_DATA is None:
        try:
            _EVO_DATA = json.loads((_DATA / "evolutions.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _EVO_DATA = {}
    if _LICH_DATA is None:
        try:
            _LICH_DATA = json.loads((_DATA / "lich_valence.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _LICH_DATA = {}
    return _EVO_DATA, _LICH_DATA


# 「进化 <关键词>」→ 要找的效果 kind（按序匹配；一条选项可含多个效果）
_EVO_KEY_KINDS = [
    ("基伤", "flat_base_damage"),
    ("伤害", "flat_base_damage"),
    ("暴击", "flat_base_crit_chance"),
    ("暴伤", "flat_base_crit_multiplier"),
    ("触发", "flat_base_status_chance"),
    ("多重", "flat_base_multishot"),
    ("爆头", "headshot_damage"),
    ("射速", "fire_rate_bonus"),
    ("装填", "reload_speed_bonus"),
    ("连击", "initial_combo"),
    ("穿透", "punch_through_bonus"),
    ("弹匣", "flat_base_magazine"),
]


def evolution_choice(weapon, text):
    """同名进化按当前武器及层级唯一定位，返回编号和英文选项记录。"""
    if not weapon or not isinstance(text, str):
        return None
    names = set(loadout_names.candidates("evolutions", text))
    tiers = (_load_evo_data()[0].get(_weapon_family_key(weapon)) or {}).get("tiers", {})
    matches = [
        (f"{tier}-{index}", option)
        for tier, choices in tiers.items()
        for index, option in enumerate(choices, 1)
        if text in (f"{tier}-{index}", option["id"]) or option["name"] in names
    ]
    return matches[0] if len(matches) == 1 else None


def evolution_code(weapon, text):
    choice = evolution_choice(weapon, text)
    return choice[0] if choice else None


def _weapon_family_key(weapon: dict) -> str:
    """武器 → 进化 / 回响数据（evolutions / lich_valence）的 key（Latron Prime → latron_prime）。"""
    for src in (weapon.get("name"), weapon.get("zh")):
        if src:
            return re.sub(r"[\s'’]+", "_", str(src).strip().lower())
    return ""


_DEPLOYMENTS: Optional[dict] = None


def _load_deployments() -> dict:
    """Archgun 双部署面板（wiki 大气 / 空战两条，key = 小写 uniqueName）。"""
    global _DEPLOYMENTS
    if _DEPLOYMENTS is None:
        try:
            _DEPLOYMENTS = json.loads(
                (_DATA / "weapon_deployments.json").read_text(encoding="utf-8")
            )
        except Exception:  # noqa: BLE001
            _DEPLOYMENTS = {}
    return _DEPLOYMENTS


def _apply_deployment(spec: dict, w: dict) -> dict:
    """Archgun 部署切换：空战（archwing）覆盖面板 / 地面·大气（默认）。

    这类武器（Gravimag 空战枪）两套面板不同：默认（atmosphere）= 顶层
    attack；空战模式用 deployments.archwing 的伤害/范围伤害/装填覆盖，
    个别武器还覆盖暴击与弹药。空战的范围伤害作为独立段并入 attacks。
    """
    dep = _load_deployments().get(str(w.get("uniqueName") or "").lower())
    if not dep:
        return w
    mode = spec.get("deployment")
    if mode == "archwing":
        a = dep.get("archwing") or {}
        w2 = dict(w)
        if a.get("damage"):
            w2["damage"] = dict(a["damage"])
        for src, dst in (
            ("criticalChance", "criticalChance"),
            ("criticalMultiplier", "criticalMultiplier"),
        ):
            if a.get(src) is not None:
                w2[dst] = a[src]
        if a.get("reload_seconds"):
            w2["reloadTime"] = a["reload_seconds"]
        if a.get("magazine"):
            w2["magazineSize"] = a["magazine"]
        if a.get("radial_damage"):
            atks = list(w2.get("attacks") or [])
            atks.append(
                {
                    "name": ui("damage.apply_deployment.archwing_radial_damage"),
                    "damage": dict(a["radial_damage"]),
                    "total": a["radial_damage"].get("total"),
                    "shot_type": "AoE",
                }
            )
            w2["attacks"] = atks
        spec["notes"].append(
            ui("damage.apply_deployment.deployment_archwing_panel")
            + (
                ui("damage.apply_deployment.plus_an_archwing_radial_damage_segment")
                if a.get("radial_damage")
                else ""
            )
            + (
                ui("damage.apply_deployment.magazine_uses_archwing_value")
                if a.get("magazine")
                else ""
            )
        )
        return w2
    if mode == "atmosphere":
        spec["notes"].append(
            ui("damage.apply_deployment.deployment_ground_atmosphere_gravimag_default_panel")
        )
    return w


# 缺攻击段的 WFCD 旧面板有两列对调。穿刺、切割值按游戏数据 2026.08.13.13.24
# 默认开火模式的 DT_PUNCTURE / DT_SLASH；仅匹配这组值恰好反向的旧记录。
_PANEL_PUNCTURE_SLASH = {
    "tc2024ak47weapon": (40, 0),
    "lasgooakplayerweapon": (31, 23),
    "grnorokinrifleweapon": (25, 0),
    "shrinemaidengunbrellaweapon": (15.6, 10.4),
    "lasgoopistolplayerweapon": (55, 0),
    "tndoppelgangergrimoire": (7.5000005, 0),
    "daxduvirimaceshieldweapon": (0, 240),
    "codacaustacyst": (75, 70),
    "codapathocyst": (55, 65),
    "grnsharbolaweapon": (93.239998, 166.5),
}


def panel_damage(weapon: dict) -> dict:
    dmg = paths.table_section(weapon, "damage")
    key = (weapon.get("uniqueName") or "").rsplit("/", 1)[-1].casefold()
    values = _PANEL_PUNCTURE_SLASH.get(key)
    if values and not weapon.get("attacks") and (dmg.get("slash"), dmg.get("puncture")) == values:
        return {**dmg, "puncture": values[0], "slash": values[1]}
    return dmg


def _apply_panel_overrides(spec: dict, weapon: dict) -> dict:
    """灵化进化选项 + 赤毒/信条/终幕 valence bonus → 改武器基础面板。

    进化（evolutions.json，wiki 各武器灵化页生成）：flat_base_damage/crit/multishot 等
    平坦效果直接改基础面板（MOD 乘区随后作用其上 —— wiki 语义：进化
    改的是武器自身面板）。条件类效果只展示不计入。
    lich bonus：valence 元素额外伤害 = 原总基伤 × pct，计入该元素
    （随基伤 MOD 放大，wiki Valence Fusion 口径）。
    """
    w = {**weapon, "damage": panel_damage(weapon)}
    if "chargeTime" not in w:
        # 默认形态的蓄力秒数（weapon_attacks.json 顶层只收默认形态 / 我方主段，b6 批）
        _cs = _weapon_attacks_rec(w).get("charge_seconds")
        if _cs:
            w["chargeTime"] = float(_cs)
    w = _apply_incarnon_form(spec, w)  # ⓿ 形态（默认原型；写「灵化」才切）
    w = _apply_alt_form(spec, w)  # ⓿a 非默认形态（副开火 / 蓄力 …，显式选了才切）
    w = _apply_deployment(spec, w)  # ⓿b 空战/地面部署（Archgun）
    dmg = dict(w.get("damage") or {})

    total0 = sum(
        float(v)
        for k, v in dmg.items()
        if isinstance(v, (int, float))
        and v > 0
        and k not in ("total", "cinematic", "shieldDrain", "healthDrain", "energyDrain")
    )

    def scale_damage(add_flat: float, elem: Optional[str] = None) -> None:
        """把 add_flat 加进基础伤害：指定元素直加，否则按原构成比例摊。"""
        nonlocal total0
        if add_flat <= 0 or total0 <= 0:
            return
        if elem:
            dmg[elem] = float(dmg.get(elem) or 0.0) + add_flat
        else:
            for k, v in list(dmg.items()):
                if (
                    isinstance(v, (int, float))
                    and v > 0
                    and k not in ("total", "cinematic", "shieldDrain", "healthDrain", "energyDrain")
                ):
                    dmg[k] = v + add_flat * v / total0
        total0 += add_flat

    # ---- ① 灵化进化选项 ----
    used_ids: set = set()
    # choose_one 层内互斥，仅按选项 ID 去重会允许同一层的两项基础伤害同时生效。
    used_tiers: set = set()
    spec["evo_headshot"] = 0.0
    for key in spec.get("evo_keys") or []:
        if loadout_names.candidates("evolutions", key):
            if not (code := evolution_code(weapon, key)):
                spec["notes"].append(ui("scan.quality.evolution_unconfirmed"))
                continue
            key = code
        numbered = re.fullmatch(r"([2-5])-([1-9][0-9]*)", key)
        kind = next((k for kw, k in _EVO_KEY_KINDS if kw in key), None)
        if not (kind or numbered):
            spec["notes"].append(
                ui(
                    "damage.apply_panel_overrides.unknown_evolution_keyword_available_damage_crit",
                    key=key,
                )
            )
            continue
        fam = _load_evo_data()[0].get(_weapon_family_key(weapon)) or {}
        tiers = fam.get("tiers") or {}
        picked = None
        for tier in sorted(tiers, key=lambda x: int(x) if x.isdigit() else 99):
            if tier == "1":  # EVO I 是灵化形态解锁，非选项
                continue
            if numbered and tier != numbered[1]:
                continue
            for index, opt in enumerate(tiers[tier], 1):
                if numbered and index != int(numbered[2]):
                    continue
                if opt.get("id") in used_ids:
                    continue
                if tier in used_tiers and opt.get("selection") == "choose_one":
                    continue
                if numbered or any(e.get("kind") == kind for e in opt.get("effects") or []):
                    picked = (tier, index, opt)
                    break
            if picked:
                break
        if not picked:
            spec["notes"].append(
                ui(
                    "damage.apply_panel_overrides.evolution_no_matching_option_weapon_or",
                    key=(
                        key
                        if i18n.uses_tc_pack() or i18n.current_lang() == "zh"
                        else _EVO_KEY_EN.get(key, key)
                    ),
                )
            )
            continue
        tier, position, opt = picked
        used_ids.add(opt.get("id"))
        if opt.get("selection") == "choose_one":
            used_tiers.add(tier)
        applied, shown = [], []
        _inc_on = spec.get("form") == "incarnon"
        for e in opt.get("effects") or []:
            kind2, v = e.get("kind"), float(e.get("value") or 0.0)
            if kind2 == "form_scoped" and _inc_on:
                continue  # 灵化形态的那句已按 incarnon_value 计入，不再列「未计入」
            if _inc_on and e.get("incarnon_value") is not None:
                # 只对灵化形态另给的值（wiki Boar 系「+96% for Incarnon Form」、Stug「灵化形态翻倍」）
                v = float(e["incarnon_value"])
            elif e.get("incarnon_value") is not None and v == 0:
                shown.append(e)  # 只在灵化形态生效、当前不是灵化
                continue
            if kind2 == "flat_base_damage":
                scale_damage(v)
                applied.append(ui("damage.apply_panel_overrides.base_dmg", v=f"{v:g}"))
            elif kind2 == "flat_base_crit_chance":
                w["criticalChance"] = float(w.get("criticalChance") or 0.0) + v
                applied.append(
                    ui("damage.apply_panel_overrides.crit_chance", value_1=f"{v * 100:g}")
                )
            elif kind2 == "flat_base_crit_multiplier":
                w["criticalMultiplier"] = float(w.get("criticalMultiplier") or 1.0) + v
                applied.append(ui("damage.apply_panel_overrides.crit_dmg", v=f"{v:g}"))
            elif kind2 == "flat_base_status_chance":
                w["procChance"] = float(w.get("procChance") or 0.0) + v
                applied.append(
                    ui("damage.apply_panel_overrides.status_chance", value_1=f"{v * 100:g}")
                )
            elif kind2 == "flat_base_multishot":
                w["multishot"] = float(w.get("multishot") or 1.0) + v
                applied.append(ui("damage.apply_panel_overrides.multishot", v=f"{v:g}"))
            elif kind2 == "fire_rate_bonus":
                w["fireRate"] = float(w.get("fireRate") or 0.0) * (1 + v)
                applied.append(ui("damage.apply_panel_overrides.fire_rate", value_1=f"{v * 100:g}"))
            elif kind2 == "headshot_damage":
                spec["evo_headshot"] += v
                applied.append(
                    ui("damage.apply_panel_overrides.headshot_dmg", value_1=f"{v * 100:g}")
                )
            elif kind2 == "initial_combo":
                spec["initial_combo"] = float(spec.get("initial_combo") or 0.0) + v
                applied.append(ui("damage.apply_panel_overrides.initial_combo", v=f"{v:g}"))
            elif kind2 == "flat_base_magazine":
                w["magazineSize"] = float(w.get("magazineSize") or 0.0) + v
                applied.append(ui("damage.apply_panel_overrides.magazine", v=f"{v:g}"))
            else:
                shown.append(e)
        if spec.get("_scan_inferred_evolutions"):
            if applied:
                spec["notes"].append(
                    ui(
                        "damage.apply_panel_overrides.screenshot_panel_matched",
                        value_1=ui("common.list_separator").join(applied),
                    )
                )
            continue
        name = opt["name"]
        record = loadout_names.by_id("evolutions", name) or {"name": name}
        label = _zh_or_name(record)
        if path := weapon.get("uniqueName"):
            localized = term(f"{path}/evolution/{tier}-{position}", "name")
            if localized.resolved_locale == localized.requested_locale:
                label = localized.text
        line = (
            ui(
                "damage.apply_panel_overrides.evo",
                tier=tier,
                value_2=label,
                value_3=ui("common.list_separator").join(applied),
            )
            if applied
            else ui("damage.apply_panel_overrides.evo_counted", tier=tier, value_2=label)
        )
        # 未计入的效果按类别计数显示（evolutions.json 由 build_evolutions 从 wiki 生成：conditional = 带条件，
        # form_scoped = 只对灵化形态生效，other = 计算器不建模的其余效果）
        _EVO_SKIP_ZH = {
            "conditional": "条件效果",
            "form_scoped": "仅灵化形态生效",
            "other": "其他效果",
        }
        _EVO_SKIP_EN = {
            "conditional": "conditional effects",
            "form_scoped": "Incarnon form only",
            "other": "other effects",
        }
        _cnt: dict = {}
        for e in shown:
            _lbl = (
                ui(_EVO_SKIP_MESSAGES.get(e.get("kind"), "damage.evolution.other"))
                if i18n.uses_tc_pack()
                else (
                    _EVO_SKIP_ZH.get(str(e.get("kind")), str(e.get("kind")))
                    if i18n.current_lang() == "zh"
                    else _EVO_SKIP_EN.get(str(e.get("kind")), str(e.get("kind")))
                )
            )
            _cnt[_lbl] = _cnt.get(_lbl, 0) + 1
        spec["notes"].append(
            line
            + (
                ui("damage.apply_panel_overrides.counted")
                + ui("common.section_separator").join(
                    f"{k}" + (f" ×{v}" if v > 1 else "") for k, v in _cnt.items()
                )
                if shown
                else ""
            )
        )
        spec.setdefault("conditional", []).append(
            ui(
                "damage.apply_panel_overrides.evo_conditional_part_counted",
                tier=tier,
                value_2=label,
            )
        ) if shown else None

    # ---- ② 赤毒/信条/终幕 valence bonus ----
    lb = spec.get("lich_bonus")
    if lb and lb.get("pct"):
        wkey = _weapon_family_key(weapon)
        val = _load_evo_data()[1].get(wkey)
        if not val:
            spec["notes"].append(
                ui("damage.apply_panel_overrides.weapon_is_kuva_tenet_coda_weapon")
            )
        else:
            elem = lb.get("element")
            if not elem:
                elem = next((e for e in val["elements"] if e != "impact"), val["elements"][0])
                spec["notes"].append(
                    ui(
                        "damage.apply_panel_overrides.valence_bonus_element_specified_estimated_as",
                        elem=(elem if i18n.current_lang() == "zh" else _ty(elem)),
                    )
                )
            elif elem not in val["elements"]:
                spec["notes"].append(
                    ui(
                        "damage.apply_panel_overrides.valence_bonus_element_is_in_rollable",
                        elem=(elem if i18n.current_lang() == "zh" else _ty(elem)),
                        value_2=(
                            "、".join(val["elements"])
                            if i18n.current_lang() == "zh"
                            else ", ".join((_ty(e) for e in val["elements"]))
                        ),
                    )
                )
            scale_damage(total0 * lb["pct"] / 100.0, elem=elem)
            spec["notes"].append(
                ui(
                    "damage.apply_panel_overrides.valence_bonus",
                    elem=(elem if i18n.current_lang() == "zh" else _ty(elem)),
                    pct=f"{lb['pct']:g}",
                    min=f"{val['min']:g}",
                    max=f"{val['max']:g}",
                )
            )

    if dmg:
        dmg["total"] = sum(
            float(v)
            for k, v in dmg.items()
            if isinstance(v, (int, float))
            and v > 0
            and k not in ("total", "cinematic", "shieldDrain", "healthDrain", "energyDrain")
        )
        w["damage"] = dmg
    return w


def arcane_level_effects(item):
    arcane = item if "effects" in item else find_arcane(item.get("name") or "")
    ranks = (arcane or {}).get("levels") or ()
    rank = item.get("rank", (arcane or {}).get("max_rank", 0))
    if not ranks:
        return (arcane or {}).get("effects") or {}
    return (ranks[rank] or {}) if type(rank) is int and 0 <= rank < len(ranks) else {}


def apply_static_loadout_bonuses(spec, *, reload_pct=0.0, magazine_pct=0.0, arcanes=()):
    """接收已确认的常驻值和赋能等级，按随包口径计入装填、弹匣和爆头倍率。"""
    spec["_scan_reload_pct"] = float(reload_pct)
    spec["_scan_magazine_pct"] = float(magazine_pct)
    for item in arcanes:
        effects = arcane_level_effects(item)
        spec["_scan_reload_pct"] += float(effects.get("reload_pct") or 0)
        spec["headshot_bonus"] += float(effects.get("headshot_bonus") or 0)


def _loadout_cycle_stats(weapon, spec):
    magazine = weapon.get("magazineSize") or 0
    reload_time = weapon.get("reloadTime") or 0.0
    magazine_pct = spec.get("_scan_magazine_pct", spec.get("magazine_pct", 0.0))
    reload_pct = spec.get("_scan_reload_pct", spec.get("reload_pct", 0.0))
    if magazine and magazine_pct:
        magazine = max(1, math.floor(magazine * (1 + magazine_pct / 100) + 0.5))
    reload_time /= max(0.05, 1 + reload_pct / 100)
    return magazine, reload_time


# 段名中文（warframe-items 段名是英文；结构化段段名已中文）
SEG_ZH = {
    "Rocket Impact": "火箭直击",
    "Rocket Explosion": "火箭爆炸",
    "Area Attack": "范围攻击",
    "Charged Attack": "蓄力攻击",
    "Charged Explosion": "蓄力爆炸",
    "Incarnon Form": "灵化形态",
    "Incarnon Form AoE": "灵化形态范围",
    "Slam Attack": "震地攻击",
    "Heavy Slam": "重击震地",
    "Throw": "投掷",
    "Throw Explosion": "投掷爆炸",
    "Explosion": "爆炸",
    "Radial": "范围伤害",
    "Cluster": "集束子炸弹",
    # —— 投掷类（Glaive/战刃）：warframe-items 的段名是英文，逐条汉化 ——
    "Normal Attack": "普通攻击",
    "Throw Impact": "投掷命中",
    "Throw Bounce": "投掷弹跳",
    "Throw Bounce Explosion": "投掷弹跳爆炸",
    "Throw Recall": "投掷回旋",
    "Throw Recall Explosion": "投掷回旋爆炸",
    "Charged Throw": "充能投掷",
    "Charged Throw Impact": "充能投掷命中",
    "Charged Throw Explosion": "充能投掷爆炸",
    "Charged Throw Bounce Explosion": "充能投掷弹跳爆炸",
    "Charged Throw Recall Explosion": "充能投掷回旋爆炸",
    "Power Throw": "奋力一掷",
    "Glaive Radial Attack": "战刃范围攻击",
    "Charge": "蓄力",
    "Charged Shot": "蓄力射击",
    "Uncharged Shot": "未蓄力射击",
    "Quick Shot": "速射",
    "Perfect Shot": "完美射击",
    "Full Auto Mode": "全自动模式",
    "Alt-Fire": "次要开火",
    "Alt-Fire Explosion": "次要开火爆炸",
    "Secondary Fire": "次要开火",
    "Secondary Fire AoE": "次要开火范围",
    "Radial Attack": "范围攻击",
    "Cannon Mode Projectile": "炮击模式直击",
    "Cannon Mode Explosion": "炮击模式爆炸",
    "Cannon Mode Cluster Bomb Contact": "炮击集束弹接触",
    "Cannon Mode Cluster Bomb Explosion": "炮击集束弹爆炸",
    "Glass Explosion": "玻璃爆炸",
    "Slug Impact": "弹丸直击",
    "Grenade Impact": "榴弹直击",
    "Grenade Detonation": "榴弹引爆",
    "Projectile Impact": "弹丸直击",
    "Orb Merging Damage": "球体融合伤害",
    "Orb Launch": "发射球体（直击）",
    "Orb Explosion": "球体爆炸",
    "Fully Stacked Orb Singularity": "满层奇点（持续）",
    "Mid-Flight Detonation": "飞行中引爆",
    "Embedded Detonation": "黏附后引爆",
    "Dual Swords Normal Attack": "双剑形态·普通攻击",
    "Dual Swords Slam Attack": "双剑形态·震地攻击",
    "Dual Swords Heavy Slam Attack": "双剑形态·重击震地",
    "Poison Cloud": "毒气云",
    "Corrosive DoT": "腐蚀持续伤害",
    "Toxin Cloud": "毒素云",
    "Spear Throw": "长矛投掷",
    "Auto": "全自动",
    "Semi": "半自动",
    "Burst": "点射",
    "Slug": "弹丸",
    "Charged": "蓄力",
}


COMBO_STEP = 20  # 近战连击：每 20 连击一层
COMBO_CAP_TIER = 12  # 220 连击（12 层）封顶；Venka Prime 可到 13 层未建模


def combo_multiplier(hits: int, venka: bool = False) -> tuple[float, float]:
    """近战连击倍率 → (重击倍率, 普通近战倍率)（wiki《Melee Combo》表）。

    20 连击起：重击 2.0x / 普通近战 1.25x；每 +20 连击再加 1.0x / 0.25x，
    220 连击（12 层）封顶 → 12.0x / 3.75x（Venka Prime 240 连击可到 13 层）。
    """
    # 表里「层数 T」对应 (T−1)×20 连击：20→2 层、40→3 层、220→12 层、240→13 层
    cap = 13 if venka else COMBO_CAP_TIER
    hits = max(0, int(hits))
    if hits < COMBO_STEP:
        return 1.0, 1.0
    tier = min(cap, hits // COMBO_STEP + 1)
    return float(tier), 1.0 + 0.25 * (tier - 1)


def evolution_command(code: str) -> str:
    return ui("damage.command.evolution", code=code)


def form_command(form: str) -> str:
    if i18n.uses_tc_pack():
        if form == "alt_fire":
            return language_term("/Lotus/Language/Labels/WEAPON_ALT_FIRE").text
        if form == "incarnon":
            return language_term("/Lotus/Language/Mods/ZarimanRifleAltFireUnlockEvo").text
    return ui(_FORM_COMMANDS[form])


_FORM_COMMANDS = {
    "base": "damage.command.form.base",
    "alt_fire": "damage.command.form.alt_fire",
    "incarnon": "damage.command.form.incarnon",
}


# 伤害计算卡的英文取名：元素 / 段名 / 派系 / 名称。中文表（TYPE_ZH / SEG_ZH / FACTION_ZH）不动，
# 出卡处按语言取；段名与派系的数据键本身就是英文原名，英文模式直接用。
_TYPE_EN = {
    "impact": "Impact",
    "puncture": "Puncture",
    "slash": "Slash",
    "cold": "Cold",
    "electricity": "Electricity",
    "heat": "Heat",
    "toxin": "Toxin",
    "blast": "Blast",
    "corrosive": "Corrosive",
    "gas": "Gas",
    "magnetic": "Magnetic",
    "radiation": "Radiation",
    "viral": "Viral",
    "void": "Void",
    "tau": "Tau",
    "tau_impact": "Bind",
    "tau_puncture": "Marrow",
    "tau_slash": "Rend",
    "true": "True",
}


_TAU_TC = {"tau_impact": "束縛", "tau_puncture": "鑽鑿", "tau_slash": "撕裂"}
_DAMAGE_TYPE_TERMS = {
    "tau_impact": "/Lotus/Language/Game/DT_SENTIENT_IMPACT_NoIcon",
    "tau_puncture": "/Lotus/Language/Game/DT_SENTIENT_PUNCTURE_NoIcon",
    "tau_slash": "/Lotus/Language/Game/DT_SENTIENT_SLASH_NoIcon",
    "impact": "/Lotus/Language/Game/DT_IMPACT_NoIcon",
    "puncture": "/Lotus/Language/Game/DT_PUNCTURE_NoIcon",
    "slash": "/Lotus/Language/Game/DT_SLASH_NoIcon",
    "cold": "/Lotus/Language/Game/DT_FREEZE_NoIcon",
    "electricity": "/Lotus/Language/Game/DT_ELECTRICITY_NoIcon",
    "heat": "/Lotus/Language/Game/DT_FIRE_NoIcon",
    "toxin": "/Lotus/Language/Game/DT_POISON_NoIcon",
    "blast": "/Lotus/Language/Game/DT_EXPLOSION_NoIcon",
    "corrosive": "/Lotus/Language/Game/DT_CORROSIVE_NoIcon",
    "gas": "/Lotus/Language/Game/DT_GAS_NoIcon",
    "magnetic": "/Lotus/Language/Game/DT_MAGNETIC_NoIcon",
    "radiation": "/Lotus/Language/Game/DT_RADIATION_NoIcon",
    "viral": "/Lotus/Language/Game/DT_VIRAL_NoIcon",
    "void": "/Lotus/Language/Game/DT_RADIANT_NoIcon",
    "tau": "/Lotus/Language/Game/DT_SENTIENT_NoIcon",
}

_ENEMY_NAME_TERMS = {
    "Lancer": "/Lotus/Language/Game/GrineerLancerRifle",
    "Heavy Gunner": "/Lotus/Language/Game/GrineerBombardMinigun",
    "Crewman": "/Lotus/Language/Game/RifleSpaceMan",
    "Charger": "/Lotus/Language/Game/InfestedMeleeRunner",
    "Runner": "/Lotus/Language/Game/InfestedRunner",
    "Corrupted Heavy Gunner": "/Lotus/Language/Game/CorruptedHeavyGunner",
    "MOA": "/Lotus/Language/Game/LaserCannonBiped",
    "Leech Osprey": "/Lotus/Language/Game/LeechDrone",
    "Isolator Bursa": "/Lotus/Language/Game/DispersionRiotMoaName",
    "Nox": "/Lotus/Language/Game/ChemStrikeNox",
    "Bombard": "/Lotus/Language/Game/GrineerBombardRocket",
    "Grineer Warden": "/Lotus/Language/Game/WardenGrineer",
    "Ancient Healer": "/Lotus/Language/Game/InfestedAncientHealer",
    "Demolisher Devourer": "/Lotus/Language/Enemies/DemoDevourerName",
    "Thrax Centurion": "/Lotus/Language/Zariman/DuviriMeleeAgent",
    "Eidolon Teralyst": "/Lotus/Language/Enemies/TeralystName",
    "Profit-Taker Orb": "/Lotus/Language/SolarisVenus/CamperSpiderName",
    "Legacyte": "/Lotus/Language/1999/LegacyteName",
    "Techrot Babau": "/Lotus/Language/1999/ProtoInfestedBabauName",
}

_ATTACK_SEGMENT_TERMS = {
    "Incarnon Form": "/Lotus/Language/Mods/ZarimanRifleAltFireUnlockEvo",
    "Slam Attack": "/Lotus/Language/Labels/AVATAR_SLAM_ATTACK",
    "Throw": "/Lotus/Language/Menu/Loadout_FireModeThrow",
    "Charged Throw": "/Lotus/Language/Menu/Loadout_FireModeTurboThrow",
    "Charged Shot": "/Lotus/Language/Stats/ChargedShot",
    "Quick Shot": "/Lotus/Language/Stats/QuickShot",
    "Perfect Shot": "/Lotus/Language/Stats/PerfectShot",
    "Radial Attack": "/Lotus/Language/Labels/AVATAR_RADIAL_ATTACK",
    "Primary Fire": "/Lotus/Language/Labels/WEAPON_PRIMARY_FIRE",
    "Alternate Fire": "/Lotus/Language/Labels/WEAPON_ALT_FIRE",
    "Alt Fire": "/Lotus/Language/Labels/WEAPON_ALT_FIRE",
    "Heavy Attack": "/Lotus/Language/Menu/Input_FIGHTER_SWING_HEAVY",
    "Heavy Slam Attack": "/Lotus/Language/Labels/AVATAR_HEAVY_SLAM_ATTACK",
}


_TRIGGER_TERMS = {
    "auto": "/Lotus/Language/Menu/Loadout_TriggerAuto",
    "semi": "/Lotus/Language/Menu/Loadout_TriggerSemiAuto",
    "semi-auto": "/Lotus/Language/Menu/Loadout_TriggerSemiAuto",
    "burst": "/Lotus/Language/Menu/Loadout_TriggerBurst",
    "charge": "/Lotus/Language/Menu/Loadout_TriggerCharge",
    "held": "/Lotus/Language/Menu/Loadout_TriggerContinous",
    "duplex": "/Lotus/Language/Menu/Loadout_TriggerSemiAutoFireOnUp",
}
_EVO_SKIP_MESSAGES = {
    "conditional": "damage.evolution.conditional",
    "form_scoped": "damage.evolution.form_scoped",
}


def _ty(k: str) -> str:
    if i18n.uses_tc_pack():
        if key := _DAMAGE_TYPE_TERMS.get(k):
            label = language_term(key)
            if k in _TAU_TC and label.resolved_locale != "tc":
                return _TAU_TC[k]
            return label.text
        if k == "true":
            return ui("damage.type.true")
        return ui("damage.segment.unconfirmed")
    if i18n.current_lang() == "zh":
        return TYPE_ZH.get(k, k)
    return _TYPE_EN.get(k, k)


def _seg_name(name: str) -> str:
    if i18n.uses_tc_pack():
        key = _ATTACK_SEGMENT_TERMS.get(name) or _TRIGGER_TERMS.get(name.casefold())
        return language_term(key).text if key else ui("damage.segment.unconfirmed")
    return SEG_ZH.get(name, name) if i18n.current_lang() == "zh" else name


_FACTION_RESIST_TERMS = {
    "Corpus Amalgam": "/Lotus/Language/Stats/ResistKey_RK_CORPUS_AMALGAM_FACTION",
    "Kuva Grineer": "/Lotus/Language/Stats/ResistKey_RK_GRINEER_KUVA_FACTION",
    "Infested Deimos": "/Lotus/Language/Stats/ResistKey_RK_INFESTED_DEIMOS_FACTION",
    "Zariman": "/Lotus/Language/Stats/ResistKey_RK_ZARIMAN_FACTION",
    "Anarchs": "/Lotus/Language/TauPrequel/TauPrequelFinal/FactionAnarch",
}


def faction_label(faction):
    if i18n.uses_tc_pack():
        from .de_worldstate import faction_name

        if key := _FACTION_RESIST_TERMS.get(faction):
            return language_term(key).text
        return faction_name(faction) if faction else ui("term.missing")
    return FACTION_ZH.get(faction, faction) if i18n.current_lang() == "zh" else faction


def _zh_or_name(row: dict) -> str:
    """从已匹配记录取显示名称。"""
    if i18n.uses_tc_pack():
        if key := _ENEMY_NAME_TERMS.get(row.get("name")):
            return language_term(key).text
        ref = (
            row.get("_source_unique_name")
            or row.get("game_ref")
            or row.get("uniqueName")
            or row.get("path")
        )
        resolved = term(ref, "name") if ref else None
        if resolved and resolved.resolved_locale == resolved.requested_locale:
            return resolved.text
        if label := row.get("tc") or loadout_names.display_name(row.get("name")):
            return label
        if resolved:
            return resolved.display()
        name = row.get("name") or ""
        refs = [path for path, _, en in tc_name_matches(name) if en.casefold() == name.casefold()]
        if len(refs) == 1:
            return term(refs[0], "name", official_en=name).display()
        return ui("term.missing")
    if i18n.current_lang() != "zh":
        return row.get("name") or row.get("zh") or ""
    return row.get("zh") or row.get("name")


def _release_cached_data():
    global \
        _cache, \
        _arcanes_cache, \
        _stances_cache, \
        _EVO_DATA, \
        _LICH_DATA, \
        _INC_FORMS, \
        _WEAPON_ATTACKS, \
        _DEPLOYMENTS
    _cache = {}
    _arcanes_cache = {}
    _stances_cache = {}
    _EVO_DATA = _LICH_DATA = _INC_FORMS = _WEAPON_ATTACKS = _DEPLOYMENTS = None
