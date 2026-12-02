#!/usr/bin/env python3
"""按装备资产和 DE 44.1.4 客户端词条键构建随包识卡词表。"""

import argparse
import hashlib
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from build_riven_weapons_tc import DATA, LOCALE, VERSION, read


# 同一面板指标的客户端键。其余写法是截图中可出现的表头或单位缩写。
PANEL_KEYS = {
    "crit_chance": "WEAPON_CRIT_CHANCE",
    "crit_damage": "WEAPON_CRIT_MULTIPLIER",
    "status_chance": "WEAPON_PROC_CHANCE",
    "attack_speed": "WEAPON_FIRE_RATE WEAPON_MELEE_FIRE_RATE",
    "multishot": "WEAPON_FIRE_ITERATIONS",
    "range": "WEAPON_RANGE",
    "magazine": "WEAPON_CLIP WEAPON_CLIP_MAX",
    "reload": "WEAPON_RELOAD WEAPON_RELOAD_SPEED WEAPON_RELOAD_TIME",
    "accuracy": "WEAPON_SPREAD",
    "noise": "WEAPON_NOISE",
    "combo_duration": "AVATAR_COMBO_DURATION",
    "heavy_attack": "AVATAR_HEAVY_ATTACK",
    "heavy_wind_up": "AVATAR_HEAVY_ATTACK_WIND_UP",
    "heavy_slam": "AVATAR_HEAVY_SLAM_ATTACK",
    "heavy_slam_radius": "AVATAR_HEAVY_SLAM_RADIUS",
    "heavy_slam_radial": "AVATAR_HEAVY_SLAM_RADIAL_DAMAGE",
    "slam_damage": "AVATAR_SLAM_ATTACK AVATAR_SLAM_ATTACK_SEARCH",
    "slam_radius": "AVATAR_SLAM_RADIUS",
    "slam_radial": "AVATAR_SLAM_RADIAL_DAMAGE",
    "slide_damage": "AVATAR_SLIDE_ATTACK",
    "follow_through": "AVATAR_FOLLOW_THROUGH",
    "ammo_max": "WEAPON_AMMO_MAX",
    "ammo_pickup": "WEAPON_AMMO_RETRIEVED",
    "punch_through": "WEAPON_PUNCTURE_DEPTH",
}
PANEL_ALIASES = {
    "total": ["總計", "總傷", "總傷害", "總"],
    "crit_chance": ["暴擊率", "暴击率"],
    "crit_damage": ["暴擊倍率", "暴傷"],
    "status_chance": [
        "觸發機率",
        "觸發率",
        "触发率",
        "觸發機率/投射物",
        "Status Chance / Projectile",
    ],
    "range": ["攻擊範圍", "攻击范围", "Attack Range"],
    "reload": ["装填时间", "装填速度"],
    "accuracy": ["準確度", "精準", "准确度"],
    "slam_damage": ["震地"],
    "magazine": ["彈匣", "弹匣容量", "Magazine Size"],
    "follow_through": ["傷害穿透係數"],
    "heat": ["火"],
    "cold": ["冰"],
    "electricity": ["電", "电"],
    "toxin": ["毒"],
}


def family_key(name):
    return re.sub(r"[\s'’]+", "_", name.strip().lower())


def panel_sources():
    keys = {
        field: ["/Lotus/Language/Labels/" + x for x in leaves.split()]
        for field, leaves in PANEL_KEYS.items()
    }
    keys["status_chance"].append("/Lotus/Language/Game/StatusPerProjectile")
    for field, tag in {
        "impact": "IMPACT",
        "puncture": "PUNCTURE",
        "slash": "SLASH",
        "heat": "FIRE",
        "cold": "FREEZE",
        "electricity": "ELECTRICITY",
        "toxin": "POISON",
        "viral": "VIRAL",
        "corrosive": "CORROSIVE",
        "blast": "EXPLOSION",
        "radiation": "RADIATION",
        "magnetic": "MAGNETIC",
        "gas": "GAS",
        "void": "RADIANT",
        "tau": "SENTIENT",
    }.items():
        keys[field] = [f"/Lotus/Language/Game/DT_{tag}_NoIcon"]
    return keys


def loadout_zh(english, options, panel_keys, noise_keys, client_zh, check):
    path = LOCALE / f"loadout-labels-zh-{VERSION}.json"
    names = {n.casefold() for n in options} | {
        english[k].casefold() for keys in options.values() for k in keys
    }
    keys = sorted(
        {
            k
            for k in english
            if k.startswith("/Lotus/Language/Mods/") and english[k].casefold() in names
        }
        | {k for refs in panel_keys.values() for k in refs}
        | set(noise_keys)
    )
    pinned = read(LOCALE / "sources.lock.json")[f"client-en-{VERSION}.json"]
    origin = {
        "repository": pinned["repository"],
        "commit": pinned["commit"],
        "file": "zh.json",
        "blob": "f3dbf622e0d621575931da986f83ccea98794717",
    }
    if client_zh:
        raw = client_zh.read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != origin["blob"]:
            raise ValueError("简中客户端文件与锁定的 Git blob 不一致")
        client = json.loads(raw)
        subset = {"source": origin, "strings": {k: client[k] for k in keys}}
        encoded = (json.dumps(subset, ensure_ascii=False, indent=1) + "\n").encode()
        if check:
            if path.read_bytes() != encoded:
                raise ValueError("简中配卡词条摘录与原始客户端不一致")
        else:
            path.write_bytes(encoded)
    subset = read(path)
    if subset["source"] != origin or set(subset["strings"]) != set(keys):
        raise ValueError("简中配卡词条摘录来源或键集不符")
    return subset["strings"]


def build(client_zh=None, *, check=False):
    en, tc = (read(LOCALE / f"client-{lang}-{VERSION}.json") for lang in ("en", "tc"))
    local_weapons = read(DATA / "weapons_stats.json")
    riven = read(DATA / "de/riven_weapons_tc.json")["names"]
    local_mods = read(DATA / "mods_stats.json")
    stats_names = {
        row["name"].casefold() for part in ("mods", "names") for row in local_mods[part].values()
    }
    names = {kind: set() for kind in ("weapons", "mods", "arcanes", "evolutions")}
    metadata = defaultdict(set)
    arcane_ranks = defaultdict(set)
    riven_ranks = set()
    weapon_parents = defaultdict(dict)
    with zipfile.ZipFile(LOCALE / "pep-513105d5.zip") as archive:
        prefix = Path(archive.namelist()[0]).parts[0] + "/"

        def member(name):
            return json.loads(archive.read(prefix + name + ".json"))

        zh = member("dict.zh")
        for kind, tables in (
            ("weapons", ("ExportWarframes", "ExportWeapons")),
            ("mods", ("ExportUpgrades", "ExportAvionics")),
            ("arcanes", ("ExportArcanes",)),
        ):
            for table in tables:
                for asset, row in member(table).items():
                    key = row["name"]
                    if not key or key not in en or not tc.get(key):
                        continue
                    name = en[key]
                    names[kind].add((name, tc[key], zh.get(key, "")))
                    if kind == "weapons":
                        weapon_parents[name][asset] = row.get("parentName")
                    if kind == "arcanes":
                        arcane_ranks[name].add(row["fusionLimit"])
                    if kind == "mods" and "/Randomized/" in asset and row.get("baseDrain", 0) > 0:
                        riven_ranks.add(row["fusionLimit"])
                    if kind == "mods" and name.casefold() not in stats_names:
                        metadata[name].add(
                            (row.get("baseDrain"), row.get("fusionLimit"), row.get("type"))
                        )

    local = defaultdict(set)
    for row in local_weapons.values():
        local[row["name"]].add(row["uniqueName"].lower())
    weapon_paths = {}
    for name, parents in weapon_parents.items():
        roots = [path for path, parent in parents.items() if parent not in parents]
        if len(roots) == 1 and len(local[name]) != 1:
            weapon_paths[name] = roots[0]

    # 新于 PEP 导出的武器仍可由伤害库英文名与紫卡同键词表确定。
    known = {name.casefold() for name, _, _ in names["weapons"]}
    for row in local_weapons.values():
        name = row["name"]
        if name.casefold() not in known:
            names["weapons"].add((name, riven[name], row.get("zh", "")))
    names["weapons"] = {(n, "" if riven.get(n) == t else t, z) for n, t, z in names["weapons"]}

    # 词头别称仅作用于对应英文 Mod 家族，后半段须来自同键译名或唯一的普通卡。
    by_simplified = defaultdict(set)
    for _, traditional, simplified in names["mods"]:
        by_simplified[simplified].add(traditional)
    mod_aliases = defaultdict(set)
    for name, traditional, simplified in names["mods"]:
        if name.startswith("Galvanized ") and traditional.startswith("激昂"):
            mod_aliases[name].add("鍍層" + traditional.removeprefix("激昂"))
            basic = by_simplified.get(simplified.removeprefix("镀层").strip(), set())
            if len(basic) == 1:
                mod_aliases[name].add("鍍層" + next(iter(basic)))
        if name.startswith("Amar's ") and traditional.startswith("亞瑪爾"):
            mod_aliases[name].add("阿瑪爾" + traditional.removeprefix("亞瑪爾"))

    # Wiki 的少量英式拼写随已审校的武器/层/选项绑定到同一个客户端键。
    by_name = defaultdict(set)
    for key, name in en.items():
        if key.startswith("/Lotus/Language/Mods/") and tc.get(key):
            by_name[name.casefold()].add(key)
    bindings = read(LOCALE / "bindings.json")
    equipment = {family_key(row["name"]): path for path, row in local_weapons.items()}
    options = defaultdict(set)
    for family, row in read(DATA / "evolutions.json").items():
        for tier, choices in row.get("tiers", {}).items():
            for i, choice in enumerate(choices, 1):
                name = choice["name"]
                ref = f"asset:{equipment.get(family, '')}/evolution/{tier}-{i}"
                bound = bindings.get(ref, {}).get("name")
                if bound:
                    source, key, english = bound
                    if source != "language" or en.get(key) != english:
                        raise ValueError(ref)
                    options[name].add(key)
                else:
                    options[name].update(by_name[name.casefold()])
    simplified = defaultdict(set)
    for _, label, _, english, *_ in read(DATA / "portable_display_names.json")[
        "referenceEvolutions"
    ].values():
        simplified[english.casefold()].add(label)
    keys = panel_sources()
    noise_keys = [
        "/Lotus/Language/Labels/WEAPON_NOISE" + suffix for suffix in ("LOUD", "QUIET", "SUPPRESSED")
    ]
    zh_client = loadout_zh(en, options, keys, noise_keys, client_zh, check)
    evo_aliases = defaultdict(set)
    for name, refs in options.items():
        if not refs:
            raise ValueError(f"进化名称缺少客户端词条 {name}")
        for key in refs:
            names["evolutions"].add((name, tc[key], zh_client[key]))
            evo_aliases[name].update(simplified[en[key].casefold()] - {zh_client[key]})
            if en[key] != name:
                evo_aliases[name].add(en[key])

    panel = defaultdict(set, {field: set(labels) for field, labels in PANEL_ALIASES.items()})
    for field, refs in keys.items():
        for k in refs:
            panel[field].update(v for v in (tc[k], en[k], zh.get(k), zh_client[k]) if v)
    panel_names = {
        field: {"zh": zh_client[refs[0]], "en": en[refs[0]], "tc": tc[refs[0]]}
        for field, refs in keys.items()
    }

    # 识卡和复算结果所用的显示文案与游戏术语。
    messages = {
        k: v
        for k, v in read(LOCALE / "ui.reviewed.json").items()
        if k.startswith(
            (
                "scan.",
                "damage.",
                "engine.",
                "queue.",
                "notice.",
                "rank.category_",
                "market.orders.rank_",
                "term.",
            )
        )
    }
    terms = {
        k: [tc[k], "de_tc", en[k], "de_en"]
        for k in en
        if k.startswith(
            (
                "/Lotus/Language/Game/DT_",
                "/Lotus/Language/Labels/WEAPON_",
                "/Lotus/Language/Labels/AVATAR_",
            )
        )
        or k.rsplit("/", 1)[-1]
        in {
            "SigninRewardPrefix_Primary",
            "SigninRewardPrefix_Secondary",
            "MeleeCategoryName",
            "ArchwingGun",
            "ArchwingMelee",
        }
    }
    if any(len(ranks) != 1 for ranks in arcane_ranks.values()):
        raise ValueError("同名赋能的等级上限存在冲突")
    if len(riven_ranks) != 1:
        raise ValueError("已揭示裂罅的等级上限无法唯一确定")
    return {
        "version": VERSION,
        **{kind: sorted(rows) for kind, rows in names.items()},
        "weapon_paths": weapon_paths,
        "mod_aliases": {k: sorted(v) for k, v in mod_aliases.items()},
        "evolution_aliases": {k: sorted(v) for k, v in evo_aliases.items() if v},
        "mod_ranks": {name: next(iter(vals)) for name, vals in metadata.items() if len(vals) == 1},
        "arcane_ranks": {name: next(iter(ranks)) for name, ranks in arcane_ranks.items()},
        "riven_max_rank": riven_ranks.pop(),
        "panel": {k: sorted(v) for k, v in panel.items()},
        "panel_names": panel_names,
        "messages": messages,
        "terms": terms,
        "noise": {
            label: en[key].lower()
            for key in noise_keys
            for label in (en[key], tc[key], zh_client[key])
            if label
        },
        "noise_names": {
            en[k].lower(): {"zh": zh_client[k], "en": en[k], "tc": tc[k]} for k in noise_keys
        },
        "filters": {
            item["token"]: item["id"]
            for item in read(LOCALE / "commands.reviewed.json")["routes"]["scandamage"]["filters"]
            if item["kind"] == "option"
        },
    }


def encode(table):
    """每行一条记录，按键排序以便逐项对拍。"""

    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

    fields = []
    for key, value in sorted(table.items()):
        if isinstance(value, list):
            data = "[\n" + ",\n".join(compact(row) for row in value) + "\n]"
        elif isinstance(value, dict):
            data = (
                "{\n"
                + ",\n".join(compact(k) + ":" + compact(v) for k, v in sorted(value.items()))
                + "\n}"
            )
        else:
            data = compact(value)
        fields.append(compact(key) + ":" + data)
    return ("{\n" + ",\n".join(fields) + "\n}\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="逐字节校验随包词表")
    parser.add_argument(
        "--client-zh", type=Path, help="用锁定版本的完整 zh.json 重建或校验简中配卡词条摘录"
    )
    args = parser.parse_args()
    table = build(args.client_zh, check=args.check)
    content = encode(table)
    path = DATA / "de/loadout_tc_names.json"
    if args.check:
        if not path.is_file() or path.read_bytes() != content:
            raise SystemExit("配卡随包官繁表与源数据不一致")
    else:
        path.write_bytes(content)
    print(
        "、".join(
            f"{k} {len({row[0] for row in table[k]})}"
            for k in ("weapons", "mods", "arcanes", "evolutions")
        ),
        f"；面板 {len(table['panel'])} 项",
    )


if __name__ == "__main__":
    main()
