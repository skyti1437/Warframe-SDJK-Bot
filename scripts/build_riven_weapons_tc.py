#!/usr/bin/env python3
"""从 DE 44.1.4 同键客户端词表构建紫卡官繁数据。"""

import argparse
import json
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "core/data"
LOCALE = ROOT / "kb_src/asset-packs/locale-tc"
VERSION = "44.1.4"
WEAPON_NAMESPACES = {
    "1999Demo",
    "1999Echoes",
    "ClanTech",
    "Entrati",
    "Iceblade",
    "InfestedMicroplanet",
    "Items",
    "JadeShadows",
    "LastWish",
    "ModQuest",
    "NarmerPrisoner",
    "Necromech",
    "Oraxia",
    "OstronCrafting",
    "Primes",
    "SolarisVenus",
    "Weapons",
}
ANALYSIS_TERM_KEYS = (
    "/Lotus/Language/Labels/WEAPON_RECOIL",
    "/Lotus/Language/Iceblade/RivenSplicer",
    *(
        f"/Lotus/Language/Items/{key}"
        for key in (
            "RifleCategoryName",
            "ShotgunCategoryName",
            "PistolCategoryName",
            "ArchwingGun",
            "MeleeCategoryName",
        )
    ),
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_weapon_names(english, traditional, entries, families):
    active_families = {families[name] for name in entries if name in families}
    eligible = entries.keys() | {name for name, root in families.items() if root in active_families}
    names_by_key = defaultdict(set)
    for name in eligible:
        names_by_key[name.casefold()].add(name)
    translations = defaultdict(set)
    for key, english_name in english.items():
        names = names_by_key.get(english_name.casefold())
        tc_name = traditional.get(key)
        if not names or not tc_name:
            continue
        _, _, _, namespace, leaf = key.split("/", 4)
        if not (
            namespace in WEAPON_NAMESPACES
            or namespace == "Pets"
            and leaf.startswith("ZanukaPetMeleeWeapon")
            or namespace == "Skins"
            and leaf == "PrismaLenzSkinName"
        ):
            continue
        # 大小写相同的两条离线记录优先使用家族表中的规范键。
        canonical = names & families.keys() or names
        if len(canonical) != 1:
            raise ValueError(f"英文身份歧义 {english_name}: {sorted(canonical)}")
        translations[next(iter(canonical))].add(tc_name)
    conflicts = {name: sorted(values) for name, values in translations.items() if len(values) != 1}
    if conflicts:
        raise ValueError(f"官繁名称来源冲突 {conflicts}")
    return {name: next(iter(translations[name])) for name in sorted(translations)}


def write_data(path, payload, *, check):
    content = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if check:
        if path.read_text(encoding="utf-8") != content:
            raise SystemExit(f"随包数据有差异 {path.name}")
    else:
        path.write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="逐字节校验随包数据")
    args = parser.parse_args()
    english = read(LOCALE / f"client-en-{VERSION}.json")
    traditional = read(LOCALE / f"client-tc-{VERSION}.json")
    names = build_weapon_names(
        english,
        traditional,
        read(DATA / "dispositions_rivenmirror.json")["entries"],
        read(DATA / "de/riven_families.json")["by_name"],
    )
    write_data(
        DATA / "de/riven_weapons_tc.json", {"version": VERSION, "names": names}, check=args.check
    )
    messages = {
        key: value
        for key, value in read(LOCALE / "ui.reviewed.json").items()
        if key.startswith(("riven.", "common.", "platform.", "font."))
    }
    terms = {key: [traditional[key], "de_tc", english[key], "de_en"] for key in ANALYSIS_TERM_KEYS}
    write_data(
        DATA / "de/riven_tc_ui.json",
        {"version": VERSION, "messages": messages, "terms": terms},
        check=args.check,
    )
    print(f"官繁武器名 {len(names)} 条，紫卡界面文案 {len(messages)} 条")


if __name__ == "__main__":
    main()
