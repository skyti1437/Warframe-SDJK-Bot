# -*- coding: utf-8 -*-
"""遗物掉落查询（数据源：core/data/drops.json）。

本模块只服务**遗物**相关指令（遗物入库 / 出库 / 出处）。
原先的通用「掉落 物品名」指令已废弃，对应的 ``fmt_drops`` / ``entries`` /
``resolve`` / ``suggest`` 等一并删除 —— 那些查询走 ``core/search.py``。

drops.json 由 WFCD `warframe-drop-data/all.slim.json`（DE 官方掉落表精简版）
构建，本模块用到的字段：
  places       {pid: "水星 · Apollodorus · 生存 · B轮"}
  relic_drops  {relic_lower: [[pid, rarity, chance], ...]}   # = 当前未入库遗物
"""

from __future__ import annotations

import re

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Optional

try:
    from . import i18n
    from .ui_messages import ui
    from . import paths as _paths  # 共享只读 JSON 缓存（drops.json 三处读者同一份）
except ImportError:  # 离线脚本把 core/ 当顶层路径导入时
    import i18n
    from ui_messages import ui
    import paths as _paths


def load() -> dict:
    """运行目录优先的共享只读掉落表。"""
    return _paths.load_table("drops.json")


def derive_relic_inverse(index: dict) -> dict:
    """保留正表的遗物、槽位和奖励顺序，只对部件键排序。"""
    inverse = {}
    for relic, slots in index.items():
        for rarity, rewards in slots.items():
            for name in rewards:
                inverse.setdefault(name, []).append({"relic": relic, "rarity": rarity})
    return dict(sorted(inverse.items()))


@_paths.table_index("relic_index.json")
def relic_tables(index: dict) -> tuple[dict, dict]:
    return index, derive_relic_inverse(index)


def relic_lookup_key(name: str) -> str:
    from .formatters import relic_en_key

    return relic_en_key(name)


_TERM_IDS = "legacy_term_ids.json"


def _identity_section(current, field):
    seed = _paths.load_table(_TERM_IDS, root=_paths.PKG_DATA)
    local_rows = _paths.table_section(current, field) if current.get("schema") == 1 else {}
    base_rows = _paths.table_section(seed, field)
    if current is seed:
        return base_rows
    return {
        key: {**base_rows.get(key, {}), **row} if isinstance(row, dict) else base_rows.get(key, {})
        for key, row in {**base_rows, **local_rows}.items()
    }


@_paths.table_index("relic_index.json", _TERM_IDS)
def relic_identity_view(index, identities):
    aliases = {key: name for name in index if (key := relic_lookup_key(name))}
    rewards = _identity_section(identities, "rewards")
    return aliases, {
        name: rewards.get(name, {})
        for name in sorted(
            {name for slots in index.values() for row in slots.values() for name in row}
        )
    }


_RELIC_KEY = re.compile(
    r"(?:lith|meso|neo|axi|requiem|vanguard|omnia) (?:[a-z]+[0-9]+|[ivx]+|eterna)"
)
_RELIC_ASSET = re.compile(r"(/lotus/types/game/projections/[^/]+?)(bronze|silver|gold|platinum)?")
_RELIC_QUALITY = dict(
    zip(("bronze", "silver", "gold", "platinum"), ("Intact", "Exceptional", "Flawless", "Radiant"))
)


def relic_asset_path(path: str) -> tuple[str, str]:
    """规范化 DE 包装路径，拆出资产品质。"""
    normalized = re.sub(r"/storeitems(?=/)", "", path.strip().lower())
    match = _RELIC_ASSET.fullmatch(normalized)
    return (match[1], _RELIC_QUALITY.get(match[2], "")) if match else ("", "")


@_paths.table_index("drops.json")
def _relic_assets(current):
    seed = _paths.load_table("drops.json", root=_paths.PKG_DATA)
    return {
        **_paths.table_section(seed, "relic_assets"),
        **_paths.table_section(current, "relic_assets"),
    }


def relic_asset_identity(path: str) -> dict:
    stem, quality = relic_asset_path(path)
    key = _relic_assets().get(stem)
    if isinstance(key, str) and _RELIC_KEY.fullmatch(key):
        era, category = key.split()
        return {
            "era": era.title(),
            "category": category.title() if category == "eterna" else category.upper(),
            "relic_key": key,
            "quality": quality,
        }
    return {}


def varzia_item_key(item: dict) -> str | None:
    """旧货单优先按资产路径补身份，早期仅有名称的货单仍可读。"""
    if "relic_key" in item:
        key = item["relic_key"]
        return key if isinstance(key, str) and _RELIC_KEY.fullmatch(key) else None
    path = item.get("path")
    if isinstance(path, str) and path:
        if identity := relic_asset_identity(path):
            return identity["relic_key"]
    return relic_lookup_key(item.get("name") or "") or None


@_paths.table_index(_TERM_IDS)
def _relic_english_assets(identities):
    names = {}
    for row in _identity_section(identities, "rewards").values():
        if (asset := row.get("asset")) and (english := row.get("official_en")):
            names.setdefault(asset, set()).add(english)
    return {asset: next(iter(values)) for asset, values in names.items() if len(values) == 1}


def relic_english_asset(path: str) -> str:
    return _relic_english_assets().get(path, "")


def legacy_bounty_id(name: str) -> dict:
    identities = _paths.load_table("legacy_term_ids.json")
    return (
        identities.get("bounty_aliases", {}).get(name, {}) if identities.get("schema") == 1 else {}
    )


def legacy_reward_id(name: str) -> dict:
    return relic_identity_view()[1].get(name, {})


def _relic_reward_terms(row, locale=None):
    from .game_terms import term

    for key, field in (("language_key", "text"), ("asset", "name")):
        if row.get(key):
            yield term(row[key], field, locale)


def relic_reward_term(row: dict, locale=None) -> str:
    results = tuple(_relic_reward_terms(row, locale))
    requested = i18n.locale_spec(locale).id
    for lang in dict.fromkeys((requested, "en")):
        for hit in results:
            if hit.resolved_locale == lang:
                return hit.text
    return row.get("official_en", "")


def relic_reward_lookup(value: str) -> str:
    from .game_terms import tc_query_english

    key = re.sub(r"[\s·]", "", tc_query_english(value)).casefold()
    if not key:
        return ""

    def names(old, row):
        yield old
        if row.get("asset"):
            yield row["asset"]
        if row.get("language_key"):
            yield row["language_key"]
        if en := row.get("official_en"):
            yield f"{row['quantity']}X {en}" if row.get("quantity") else en
        if i18n.locale_view():
            for hit in _relic_reward_terms(row):
                if hit.resolved_locale:
                    yield f"{row['quantity']}X {hit.text}" if row.get("quantity") else hit.text

    matches = [
        old
        for old, row in relic_identity_view()[1].items()
        if any(re.sub(r"[\s·]", "", name).casefold() == key for name in names(old, row))
    ]
    return matches[0] if len(matches) == 1 else ""


@dataclass(frozen=True)
class RelicPlace:
    kind: str
    legacy: str
    legacy_fields: tuple[str, ...] = ()
    region: str = ""
    node: str = ""
    mission: str = ""
    activity: str = ""
    merchant: str = ""
    enemy: str = ""
    restriction: str = ""
    rotations: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        if self.rotations:
            return ui(
                "relic.source_rotation",
                "zh",
                location=self.legacy,
                rotations="/".join(self.rotations),
            )
        return self.legacy


@dataclass(frozen=True)
class RelicSource:
    place: RelicPlace
    rarity: str = ""
    chance: float | None = None


@_paths.table_index("drops.json")
def _relic_source_data(current):
    seed = _paths.load_table("drops.json", root=_paths.PKG_DATA)
    current_labels = _paths.table_section(current, "places")
    seed_labels = _paths.table_section(seed, "places")
    stored = _paths.table_section(current, "relic_places")
    base = _paths.table_section(seed, "relic_places")
    indexed_fields = (
        "kind",
        "region",
        "node",
        "mission",
        "activity",
        "merchant",
        "enemy",
        "restriction",
    )
    locations = {}
    drops = {
        relic: [row for row in rows if isinstance(row, (list, tuple)) and len(row) == 3]
        for relic, rows in _paths.table_section(current, "relic_drops").items()
        if isinstance(rows, (list, tuple))
    }
    for rows in drops.values():
        for pid, _, _ in rows:
            key = str(pid)
            label = current_labels.get(key)
            if key in locations or not isinstance(label, str) or not label:
                continue
            identity = stored.get(key)
            if not identity and seed_labels.get(key) == label:
                identity = base.get(key)
            place = parse_relic_place(label)
            if isinstance(identity, dict):
                fields = {
                    field: value
                    for field in indexed_fields
                    if isinstance(value := identity.get(field), str)
                }
                place = replace(place, **fields)
            locations[key] = place
    # 旧调用方传来已合并的简中串时，只有来源唯一才采用相应索引。
    groups = {}
    for place in locations.values():
        head = replace(place, rotations=())
        groups.setdefault(head.legacy, set()).add(head)
    by_label = {label: next(iter(rows)) for label, rows in groups.items() if len(rows) == 1}
    return {**current, "relic_drops": drops}, locations, by_label


def relic_source_records(relic_key: str) -> list[RelicSource]:
    current, locations, _ = _relic_source_data()
    rows = _paths.table_section(current, "relic_drops").get(relic_key, ())
    notes = _paths.table_section(current, "relic_special_sources").get(relic_key) or ()
    out = (
        [RelicSource(parse_relic_place(note)) for note in notes if isinstance(note, str) and note]
        if isinstance(notes, (list, tuple))
        else []
    )
    for pid, rarity, chance in rows:
        if place := locations.get(str(pid)):
            out.append(RelicSource(place, rarity, chance))
    return out


def relic_source_places(relic_key: str, *, legacy: bool = False) -> list[RelicPlace]:
    """合并同一来源的轮次，保留首次出现顺序及特殊渠道优先级。"""
    merged = {}
    for row in relic_source_records(relic_key):
        place = row.place
        # 简中旧卡按显示标签去重，结构化调用保留同名的不同任务。
        key = place.legacy if legacy else replace(place, legacy="", legacy_fields=(), rotations=())
        first = merged.setdefault(key, place)
        rots = tuple(dict.fromkeys((*first.rotations, *place.rotations)))
        merged[key] = replace(first, rotations=rots)
    return sorted(merged.values(), key=lambda place: not _priority_source(place))


def relic_source_lines(relic_key: str, limit: Optional[int] = None) -> list[str]:
    return [place.label for place in relic_source_places(relic_key, legacy=True)[:limit]]


def _priority_source(place: RelicPlace) -> bool:
    return place.kind in {"trader", "enemy", "event"}


def unvaulted_relics() -> dict[str, list[str]]:
    """当前仍在掉落池（= 未入库）的遗物 -> 中文名列表。"""
    db, places, _ = _relic_source_data()
    out = {}
    for key, records in (db.get("relic_drops") or {}).items():
        if not any((place := places.get(str(row[0]))) and place.kind != "event" for row in records):
            continue  # 活动历史表不代表当前常驻出库
        m = key.split()
        if len(m) >= 3:
            tier_cn = {
                "lith": "古纪",
                "meso": "前纪",
                "neo": "中纪",
                "axi": "后纪",
                "requiem": "安魂",
            }.get(m[0], m[0])
            out[key] = f"{tier_cn} {m[1].upper()}"
    return out


def droppable_keys() -> set[str]:
    """当前掉落表里的遗物键前缀（``{"lith a12", …}``），供「能不能获取」判定。

    与 :func:`unvaulted_relics` 的区别只是形态：那边是 ``{键: 中文名}``
    （要展示），这边是纯集合（要判定）。部件反查卡每行都要判一次状态。
    """
    return {k.rsplit(" relic", 1)[0] for k in unvaulted_relics()}


def relic_source_notes(relic_key: str) -> list[str]:
    """活动敌人/奸商等特殊来源，不据此推断当前活动开放或本期在售。"""
    return list((load().get("relic_special_sources") or {}).get(relic_key) or [])


def relic_sources(relic_key: str, limit: int = 12) -> list[str]:
    """遗物原始出处串，保留原单轮格式与顺序。"""
    labels = (
        " · ".join((place.legacy, place.rotations[0] + "轮")) if place.rotations else place.legacy
        for record in relic_source_records(relic_key)
        for place in (record.place,)
    )
    return list(dict.fromkeys(labels))[:limit]


# ---------------------------------------------------------------------------
# 刷取位置建议（2026-09-17 维护者要求：出库卡按「图 4」那种形态给推荐点，
# 并且「只在指定位置能获取」的遗物要单独标记）
# ---------------------------------------------------------------------------

# 出处「很窄」的分界：常规遗物能在一两百个节点掉（实测最少 57），
# 而九重天储藏库那类只有 4~17 个节点。取 25 留足余量。
_NARROW_SOURCE_MAX = 25
# 速刷优先的任务类型（只用于同覆盖率时的排序）
_FAST_MISSIONS = (
    "破坏",
    "捕获",
    "歼灭",
    "中断",
    "防御",
    "生存",
    "拦截",
    "间谍",
    "挖掘",
    "救援",
    "移动防御",
    "破坏（航道星舰）",
    "护送车队",
    "黑产",
    "作乱",
    "Convoy",
    "Racket",
    "Mayhem",
)

_TIER_CN_FROM_EN = {
    "lith": "古纪",
    "meso": "前纪",
    "neo": "中纪",
    "axi": "后纪",
    "requiem": "安魂",
    "omnia": "全能",
}


def relic_places(relic_key: str) -> list[tuple[str, str, str]]:
    """遗物的掉落地点，(星球, 节点, 任务类型) 去重后的列表。

    ★ limit 必须给足：地点统计需要完整出处；展示行数由调用方独立截断。
      截断统计会让「某节点能掉几个遗物」偏小，进而把推荐刷取点选错。
    ★ 结果缓存：出库卡要按遗物逐条问，重复解析很浪费（每次都要 split 上千行）。
    """
    out: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for row in relic_source_records(relic_key):
        place = row.place
        if _priority_source(place) or not place.region or not place.node:
            continue
        # 旧推荐标签与排序仍按原掉落表字段。
        if len(place.legacy_fields) != 3:
            continue
        t = place.legacy_fields
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def special_source(relic_key: str) -> str:
    """出处很窄的遗物 → 返回简短说明（如「仅金星比邻星域 · 储藏库」）。

    常规遗物（出处遍地）返回空串 —— 它们用纪元级的「推荐刷取」即可覆盖。
    """
    places = relic_places(relic_key)
    if not places or len(places) > _NARROW_SOURCE_MAX:
        return ""
    combos: list[tuple[str, str]] = []
    for p, _node, m in places:
        if (p, m) not in combos:
            combos.append((p, m))
    if i18n.uses_tc_pack():
        localized = [place_tc(" · ".join(combo)) for combo in combos[:2]]
        return ui("relic.sources_only", locations=ui("common.list_separator").join(localized))
    # 同一任务类型、多个星球 → 合并成「仅A / B · 类型」（比逐个列短得多）
    if len({m for _p, m in combos}) == 1:
        mission = combos[0][1]
        planets: list[str] = []
        for p, _m in combos:
            if p not in planets:
                planets.append(p)
        return f"仅{' / '.join(planets[:2])} · {mission}"
    if len(combos) == 1:
        p, m = combos[0]
        return f"仅{p} · {m}"
    return "仅" + "、".join(f"{p} · {m}" for p, m in combos[:2])


def farm_hints(top: int = 4) -> dict[str, list[str]]:
    """按纪元给出**推荐刷取点**（数据驱动，随掉落表自动更新）。

    口径：统计该纪元当前可掉落的遗物各自出现在哪些节点，取「覆盖遗物数最多」
    的节点；同分时优先速刷任务类型，并且**每种任务类型只取一个**（速刷与耐力
    兼顾）。实测结果与社区公认刷取点一致：前纪 → 虚空 · Ani · 生存、
    中纪 → 天王星 · Ur · 中断、后纪 → 阋神星 · Xini · 拦截。

    Returns:
        ``{"古纪": ["虚空 · Taranis · 防御", …]}``
    """
    db = load()
    per_tier: dict[str, "Counter[str]"] = {}
    for key in db.get("relic_drops") or {}:
        m = key.split()
        if len(m) < 2:
            continue
        tier = _TIER_CN_FROM_EN.get(m[0], m[0])
        cnt = per_tier.setdefault(tier, Counter())
        for p, node, mission in relic_places(key):
            # ★ 只把「能当刷取目标」的任务类型计入候选：
            #   九重天的「储藏库」/「空战」这类附赠掉落覆盖的遗物反而最多
            #   （实测古纪 8/8 都出现在金星比邻星域的储藏库表里），
            #   不排除掉它们就会把「储藏库」推成推荐点 —— 那不是玩家会去刷的地方。
            if mission not in _FAST_MISSIONS:
                continue
            cnt[f"{p} · {node} · {mission}"] += 1

    out: dict[str, list[str]] = {}
    for tier, cnt in per_tier.items():

        def _rank(item: tuple[str, int]):
            node, n = item
            mission = node.split(" · ")[-1]
            order = _FAST_MISSIONS.index(mission) if mission in _FAST_MISSIONS else 99
            return (-n, order)

        picked: list[str] = []
        # 多样性约束：星球与任务类型都**不重复**。
        # 否则同一颗星球/同一种任务会占满 4 个推荐位（实测中纪会给出
        # 「火星 · Olympus · 中断 / 木星 · Ganymede · 中断 / 天王星 · Ur · 中断」
        # 三个中断），对玩家没有参考价值。
        used_missions: set[str] = set()
        used_planets: set[str] = set()
        for node, _n in sorted(cnt.items(), key=_rank):
            parts = node.split(" · ")
            planet, mission = parts[0], parts[-1]
            if mission in used_missions or planet in used_planets:
                continue
            used_missions.add(mission)
            used_planets.add(planet)
            picked.append(node)
            if len(picked) >= top:
                break
        out[tier] = picked
    return out


# ---------------------------------------------------------------------------
# 单把遗物的刷取点（「刷」指令用）
# ---------------------------------------------------------------------------

# 耐久任务每 4 轮奖励是 A A B C，B/C 轮出现次数是 A 轮的一半；
# 非耐久任务（捕获 / 歼灭…）每次完成给一次奖励，按 A 轮同权。
_ROT_WEIGHT = {"A": 1.0, "B": 0.5, "C": 0.5}


def relic_best_places(relic_key: str, top: int = 2) -> list[tuple[str, str, float]]:
    """遗物的推荐刷取点：``[(「星球 · 节点 · 任务」, 轮次, 几率%)]``。

    口径：只看「能当刷取目标」的任务类型（同 :func:`farm_hints` 的 ``_FAST_MISSIONS``），
    按「几率 × 轮次权重」排序，同分时速刷类型优先；同一节点只留最好的一个轮次。
    几率是掉落表里的**单次奖励几率**，不是每小时期望。

    没有常规任务出处的（只在活动、储藏库等地方掉）返回空列表，
    调用方改用「遗物 名称」查看全部出处。
    """
    best: dict[str, tuple[float, str, float, str]] = {}
    for row in relic_source_records(relic_key):
        place = row.place
        parts = place.legacy_fields
        if _priority_source(place) or len(parts) != 3 or parts[2] not in _FAST_MISSIONS:
            continue
        rot = place.rotations[0] if place.rotations else ""
        try:
            pct = float(row.chance)
        except (TypeError, ValueError, OverflowError):
            continue
        if isinstance(row.chance, bool) or not 0 < pct <= 100:
            continue
        score = pct * _ROT_WEIGHT.get(rot, 1.0)
        head = " · ".join(parts[:3])
        if head not in best or score > best[head][0]:
            best[head] = (score, rot, pct, parts[2])
    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], _FAST_MISSIONS.index(kv[1][3])))
    return [(head, rot, pct) for head, (_s, rot, pct, _mission) in ranked[:top]]


# 掉落表地点串的英文显示（drops.json 生成时已把星球与任务类型译成中文，节点名保留英文）。
# 星球写法以掉落表为准（与世界状态的 PLANET_CN 不完全相同：塞德娜 / 木卫二 / 扎利曼）。
_PLACE_PLANET_EN = {
    "水星": "Mercury",
    "金星": "Venus",
    "地球": "Earth",
    "月球": "Lua",
    "火星": "Mars",
    "火卫一": "Phobos",
    "火卫二": "Deimos",
    "谷神星": "Ceres",
    "木星": "Jupiter",
    "木卫二": "Europa",
    "欧罗巴": "Europa",
    "土星": "Saturn",
    "天王星": "Uranus",
    "海王星": "Neptune",
    "冥王星": "Pluto",
    "塞德娜": "Sedna",
    "赛德娜": "Sedna",
    "阋神星": "Eris",
    "虚空": "Void",
    "女皇要塞": "Kuva Fortress",
    "赤毒要塞": "Kuva Fortress",
    "面纱比邻星域": "Veil Proxima",
    "扎利曼": "Zariman",
    "扎里曼": "Zariman",
    "双衍王境": "Duviri",
    "霍瓦尼亚": "Höllvania",
    "佩里塔": "Perita",
    "熔城": "Fornax",
    "死之阋神星": "Eris Mortem",
    "圣殿": "Sanctuary",
    "深溯池，火卫二": "Dark Refractory, Deimos",
}


_SOURCE_PREFIX = {"活动": "event", "奸商": "trader", "敌人": "enemy"}
_SOURCE_LABEL = {"event": "Event", "trader": "Void Trader", "enemy": "Enemy"}
_TC_SOURCE_LABEL = {"event": "活動", "trader": "虛空商人", "enemy": "敵人"}
_SOURCE_RESTRICTIONS = {
    "（轮换出售，以当期货单为准）": "stock",
    "（活动开放时）": "active",
}
_SOURCE_RESTRICTION_LABEL = {
    "stock": "check the current stock",
    "active": "while the event is active",
}
_TC_SOURCE_RESTRICTION_LABEL = {"stock": "以當期貨單為準", "active": "活動開放時"}
_SOURCE_ACTIVITY_EN = {
    "瘟疫之星": "Operation: Plague Star",
    "赤毒虹吸器": "Kuva Siphon",
}
_SOURCE_NODE_EN = {
    "魔胎之境": "Cambion Drift",
    "无尽回廊": "The Circuit",
    "歼灭: Scaldra": "Exterminate: Scaldra",
    "歼灭: Techrot": "Exterminate: Techrot",
}
_PERITA_NODE_KEYS = {
    "Ooid": "NodeSurvivalName",
    "Olivine": "NodeExterminateName",
    "Basalt": "NodeConvoyDefense",
    "Coral": "NodeFloraDefense",
    "Garnet": "NodeAssassinateName",
    "Silica": "NodeMobileDefenseName",
}
_SOURCE_NODE_KEYS = {
    "Cambion Drift": "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosLandscapeName",
    "The Circuit": "/Lotus/Language/Duviri/MapNodeEndless",
    "Exterminate: Scaldra": "/Lotus/Language/1999/1999NodeD",
    "Legacyte Harvest": "/Lotus/Language/1999/1999NodeA",
}
_SOURCE_ROTATION = re.compile(r"(?:（([ABC/]+)轮）| · ([ABC/]+)轮)$")


def _source_region_en(name):
    if name.endswith("比邻星域") and name not in _PLACE_PLANET_EN:
        base = name.removesuffix("比邻星域")
        if planet := _PLACE_PLANET_EN.get(base):
            return planet + " Proxima"
    return _PLACE_PLANET_EN.get(name, name)


@lru_cache(maxsize=1)
def _source_missions_en():
    from .parser import MISSION_CN

    names = {}
    for en, cn in MISSION_CN.items():
        names.setdefault(cn, en.title())
    names.update(
        {
            "储藏库": "Caches",
            "空战": "Archwing",
            "宝藏": "Vault",
            "爆发": "Volatile",
            "交汇生存": "Conjunction Survival",
            "无尽回廊": "The Circuit",
            "传承种收割": "Legacyte Harvest",
            "瘟疫之星": "Plague Star",
        }
    )
    return names


def _source_mission_en(name):
    if level := re.fullmatch(r"(Level \d+ - \d+) (隔离库|实验室赏金|赏金|瘟疫之星)", name):
        english = {
            "隔离库": "Isolation Vault",
            "实验室赏金": "Entrati Lab Bounty",
            "赏金": "Bounty",
            "瘟疫之星": "Plague Star",
        }
        return f"{level[1]} {english[level[2]]}"
    return _source_missions_en().get(name, name)


def parse_relic_place(label: str, *, region="", node="", mission="") -> RelicPlace:
    """在旧数据读取边界拆开来源，生成时可传入同位置的英文原始字段。"""
    rotations = ()
    if match := _SOURCE_ROTATION.search(label):
        rotations = tuple((match[1] or match[2]).split("/"))
        label = label[: match.start()]
    before = label
    parts = label.split(" · ")
    kind = _SOURCE_PREFIX.get(parts[0], "activity")
    if parts[0] in _SOURCE_PREFIX:
        parts.pop(0)
    restriction = ""
    for suffix, code in _SOURCE_RESTRICTIONS.items():
        if parts and parts[-1].endswith(suffix):
            parts[-1] = parts[-1].removesuffix(suffix)
            restriction = code
            break
    source = RelicPlace(kind, before, restriction=restriction, rotations=rotations)
    if kind == "trader":
        return replace(source, merchant=" · ".join(parts))
    if kind == "enemy":
        return replace(source, enemy=" · ".join(parts))
    if kind == "event" and len(parts) == 2:
        return replace(source, activity=_SOURCE_ACTIVITY_EN.get(parts[0], parts[0]), enemy=parts[1])
    if len(parts) == 3:
        region = region or _source_region_en(parts[0])
        node = node or _SOURCE_NODE_EN.get(parts[1], parts[1])
        mission = mission or _source_mission_en(parts[2])
        if kind != "event":
            kind = "cache" if mission.casefold() == "caches" else "mission"
        return replace(
            source, kind=kind, legacy_fields=tuple(parts), region=region, node=node, mission=mission
        )
    if len(parts) == 2:
        return replace(
            source, region=_source_region_en(parts[0]), mission=_source_mission_en(parts[1])
        )
    if parts and (storm := re.fullmatch(r"Void Storm \(([^)]+)\)", parts[0])):
        region = storm[1]
        return replace(source, region=region, activity="Void Storm")
    activity = " · ".join(parts)
    return replace(source, activity=_SOURCE_ACTIVITY_EN.get(activity, activity))


def _place_identity(place):
    if isinstance(place, RelicPlace):
        return place
    parsed = parse_relic_place(place)
    if known := _relic_source_data()[2].get(parsed.legacy):
        return replace(known, rotations=parsed.rotations)
    return parsed


def _localized_source(place: RelicPlace, *, tc=False) -> str:
    from .de_worldstate import mission_type_display, planet_name, source_node_key
    from .game_terms import language_term, term
    from .tau_terms import mission_name as tau_mission_name

    parts = []
    if label := (_TC_SOURCE_LABEL if tc else _SOURCE_LABEL).get(place.kind):
        parts.append(label)
    if place.region and place.activity == "Void Storm":
        parts.append(f"{place.activity} ({planet_name(place.region) if tc else place.region})")
    elif place.region:
        node = place.node
        region = planet_name(place.region) if tc else place.region
        if tc and node:
            if place.region == "Perita" and node in _PERITA_NODE_KEYS:
                node = language_term(
                    f"/Lotus/Language/TauHighMoon/{_PERITA_NODE_KEYS[node]}", official_en=node
                ).display()
            elif key := source_node_key(node, place.region):
                node = term(f"node:{key}", "name", official_en=node).display()
            elif key := _SOURCE_NODE_KEYS.get(node):
                node = language_term(key, official_en=node).display()
        mission = place.mission
        if tc:
            mission = tau_mission_name(mission, "tc") or mission_type_display(
                mission, official_en=mission
            )
        parts.extend(filter(None, (region, node, mission)))
    else:
        activity, enemy = place.activity, place.enemy
        if tc and activity == "Operation: Plague Star":
            activity = language_term(
                "/Lotus/Language/InfestedPlainsEvent/InfestedPlainsBountyName", official_en=activity
            ).text
            if enemy == "Hemocyte":
                enemy = language_term(
                    "/Lotus/Language/Game/EidolonLephantisBossFull", official_en=enemy
                ).text
        parts.extend(filter(None, (place.merchant, activity, enemy)))
    if not parts:
        return ui("term.missing", "tc" if tc else "en")
    restrictions = _TC_SOURCE_RESTRICTION_LABEL if tc else _SOURCE_RESTRICTION_LABEL
    if restriction := restrictions.get(place.restriction):
        parts[-1] += f"（{restriction}）" if tc else f" ({restriction})"
    line = " · ".join(parts)
    if place.rotations:
        return ui(
            "relic.source_rotation",
            "tc" if tc else "en",
            location=line,
            rotations="/".join(place.rotations),
        )
    return line


def place_tc(place: str | RelicPlace) -> str:
    return _localized_source(_place_identity(place), tc=True)


def place_en(place: str | RelicPlace) -> str:
    if isinstance(place, str) and place.startswith("仅"):
        return "Only " + ", ".join(place_en(part) for part in place[1:].split("、"))
    return _localized_source(_place_identity(place))


def place_display(place: RelicPlace) -> str:
    if i18n.uses_tc_pack():
        return place_tc(place)
    return place_en(place) if i18n.is_en() else place.label
