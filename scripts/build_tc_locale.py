"""从固定 DE 原料和审校目录构建繁中语言包。

优先读取 --tc-source 目录内的私有冻结原料；目录内缺失时再回退到仓外
SDJK_TC_RAW_DIR（默认 ~/.cache/sdjk/locale-tc）。离线构建不触网。
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile
from collections import Counter
from pathlib import Path

SOURCE_LOCK = {
    "client-en-45.0.2.json": {
        "bytes": 18630209,
        "commit": "95b67a97e7371a798811771ebe45c419cabb60d7",
        "path": "en.json",
        "repository": "calamity-inc/warframe-languages-bin-data",
        "sha256": "6784aa6afb0576ef82410fe56fda17e276262f62cb6ff9ae2bdfa817cdbcc4db",
        "version": "45.0.2",
    },
    "client-tc-45.0.2.json": {
        "bytes": 18831533,
        "commit": "95b67a97e7371a798811771ebe45c419cabb60d7",
        "path": "tc.json",
        "repository": "calamity-inc/warframe-languages-bin-data",
        "sha256": "7606fbdfa675a11d3396a855c69081be28e7832ca13603823e0013713f1950ed",
        "version": "45.0.2",
    },
    "pep-770729f9.zip": {
        "bytes": 14809985,
        "commit": "770729f942d238a431d9e75df816730dfaf30c1c",
        "date": "2026-12-10T23:54:25Z",
        "repository": "calamity-inc/warframe-public-export-plus",
        "sha256": "97f79128c919e76106f5cd016a98a1c0dbdbb837f12e0b12eeae4d2021fea641",
    },
}
CLIENT_VERSION = "45.0.2"
PEP = SOURCE_LOCK["pep-770729f9.zip"]["commit"]
BASES = (
    "de/languages_en.json",
    "de/name_en.json",
    "legacy_term_ids.json",
    "portable_display_names.json",
)
LEGACY_METADATA = {
    "protocol": 2,
    "id": "tc",
    "config_value": "tc",
    "html_lang": "zh-TW",
    "native_name": "繁體中文",
    "aliases": ["zh-Hant", "繁中", "繁體中文"],
    "suffixes": ["tc"],
    "wm": "zh-hant",
    "community": "en",
    "font_profile": "fonts-tc",
}
METADATA = {
    **{
        key: LEGACY_METADATA[key]
        for key in (
            "id",
            "config_value",
            "html_lang",
            "native_name",
            "aliases",
            "suffixes",
        )
    },
    "protocol": 3,
    "upstream_lang": {"wm": LEGACY_METADATA["wm"], "community": LEGACY_METADATA["community"]},
    "formatting": {
        "layout": "traditional-chinese",
        "currency": "compact-wan",
        "countdown": "localized",
        "line_break": "word",
    },
    "font": {"pack_id": LEGACY_METADATA["font_profile"], "fallback": "text"},
}
EXPORT_FIELDS = {
    "ExportRegions.json": ("node", {"name": "name", "system": "systemName"}),
    "ExportMissionTypes.json": ("mission", {"name": "name"}),
    "ExportFactions.json": ("faction", {"name": "name"}),
    "ExportChallenges.json": ("challenge", {"name": "name", "desc": "description"}),
    "ExportBounties.json": ("bounty", {"name": "name", "desc": "description"}),
}
PEP_ONLY = {
    "/Lotus/Language/CapturaScenes/DateMarieSanctumBureauDesc",
    "/Lotus/Language/Game/Faction_CorpusUC",
    "/Lotus/Language/Game/Faction_GrineerUC",
    "/Lotus/Language/Game/Faction_InfestationUC",
    "/Lotus/Language/Game/Faction_MITW",
    "/Lotus/Language/Game/Faction_NarmerUC",
    "/Lotus/Language/Game/Faction_OrokinUC",
    "/Lotus/Language/Game/Faction_RedVeilUC",
    "/Lotus/Language/Game/Faction_SentientUC",
}
CLIENT_LANGUAGE_PREFIXES = (
    "/Lotus/Language/Bosses/Boss",
    "/Lotus/Language/1999/CalendarSeason",
    "/Lotus/Language/Challenges/Challenge_PVPTimedChallenge_",
    "/Lotus/Language/CircleOfHell/",
    "/Lotus/Language/Game/DT_",
    "/Lotus/Language/Game/PVP",
    "/Lotus/Language/Locations/",
    "/Lotus/Language/Missions/MissionName_Railjack",
    "/Lotus/Language/Conquest/",
    "/Lotus/Language/EidolonPlains/Cetus",
    "/Lotus/Language/Entrati/ConquestSetup_",
    "/Lotus/Language/Game/TimeOfDay_",
    "/Lotus/Language/Labels/",
    "/Lotus/Language/NightwaveChallenges/Challenge_",
    "/Lotus/Language/Omega/",
    "/Lotus/Language/Sorties/SOModifier",
    "/Lotus/Language/WorldStateWindow/LiteSortie",
)
CLIENT_LANGUAGE_KEYS = {
    "/Lotus/Language/1999/EnergyOrbToAbilityRangeHUDDesc",
    "/Lotus/Language/Labels/AVATAR_RADIAL_ATTACK",
    "/Lotus/Language/Labels/AVATAR_SLAM_ATTACK",
    "/Lotus/Language/Menu/Loadout_FireModeThrow",
    "/Lotus/Language/Menu/Loadout_FireModeTurboThrow",
    "/Lotus/Language/Menu/Loadout_TriggerAuto",
    "/Lotus/Language/Menu/Loadout_TriggerBurst",
    "/Lotus/Language/Menu/Loadout_TriggerCharge",
    "/Lotus/Language/Menu/Loadout_TriggerSemiAuto",
    "/Lotus/Language/Menu/Loadout_TriggerSemiAutoFireOnUp",
    "/Lotus/Language/Menu/Loadout_TriggerContinous",
    "/Lotus/Language/Stats/ChargedShot",
    "/Lotus/Language/Stats/PerfectShot",
    "/Lotus/Language/Stats/QuickShot",
    "/Lotus/Language/Stats/ResistKey_RK_CORPUS_AMALGAM_FACTION",
    "/Lotus/Language/Stats/ResistKey_RK_GRINEER_KUVA_FACTION",
    "/Lotus/Language/Stats/ResistKey_RK_INFESTED_DEIMOS_FACTION",
    "/Lotus/Language/Stats/ResistKey_RK_ZARIMAN_FACTION",
    "/Lotus/Language/TauPrequel/TauPrequelFinal/FactionAnarch",
    "/Lotus/Language/1999/LegacyteName",
    "/Lotus/Language/1999/ProtoInfestedBabauName",
    "/Lotus/Language/Enemies/DemoDevourerName",
    "/Lotus/Language/Enemies/TeralystName",
    "/Lotus/Language/Game/ChemStrikeNox",
    "/Lotus/Language/Game/CorruptedHeavyGunner",
    "/Lotus/Language/Game/DispersionRiotMoaName",
    "/Lotus/Language/Game/GrineerBombardMinigun",
    "/Lotus/Language/Game/GrineerBombardRocket",
    "/Lotus/Language/Game/GrineerLancerRifle",
    "/Lotus/Language/Game/InfestedAncientHealer",
    "/Lotus/Language/Game/InfestedMeleeRunner",
    "/Lotus/Language/Game/InfestedRunner",
    "/Lotus/Language/Game/LaserCannonBiped",
    "/Lotus/Language/Game/LeechDrone",
    "/Lotus/Language/Game/RifleSpaceMan",
    "/Lotus/Language/Game/WardenGrineer",
    "/Lotus/Language/Items/ArchwingMelee",
    "/Lotus/Language/Items/GenericCosmeticEnhancerName",
    "/Lotus/Language/Items/Stance",
    "/Lotus/Language/Labels/AVATAR_HEAVY_SLAM_ATTACK",
    "/Lotus/Language/Labels/WEAPON_ALT_FIRE",
    "/Lotus/Language/Labels/WEAPON_FIRE_RATE",
    "/Lotus/Language/Labels/WEAPON_MELEE_FIRE_RATE",
    "/Lotus/Language/Labels/WEAPON_PRIMARY_FIRE",
    "/Lotus/Language/Menu/Input_FIGHTER_SWING_HEAVY",
    "/Lotus/Language/Menu/SigninRewardPrefix_Primary",
    "/Lotus/Language/Menu/SigninRewardPrefix_Secondary",
    "/Lotus/Language/Mods/AvatarResistanceOnDamageMod",
    "/Lotus/Language/SolarisVenus/CamperSpiderName",
    "/Lotus/Language/Zariman/DuviriMeleeAgent",
    "/Lotus/Language/Zariman/EvolutionPopupTag",
    "/Lotus/Language/Iceblade/RivenSplicer",
    "/Lotus/Language/Items/ArchwingGun",
    "/Lotus/Language/Items/MeleeCategoryName",
    "/Lotus/Language/Items/OmegaModGenericName",
    "/Lotus/Language/Items/PistolCategoryName",
    "/Lotus/Language/Items/RifleCategoryName",
    "/Lotus/Language/Items/RifleModDamageAmount",
    "/Lotus/Language/Items/ShotgunCategoryName",
    "/Lotus/Language/Mobile/Universal",
    "/Lotus/Language/Menu/Input_FIGHTER_SWING",
    "/Lotus/Language/Mods/ZarimanRifleAltFireUnlockEvo",
    "/Lotus/Language/Zariman/EvolutionTitle",
    "/Lotus/Language/1999/ConquestSetup_Title",
    "/Lotus/Language/1999/HexSyndicateCategoryName",
    "/Lotus/Language/1999/MessengerEleanorName",
    "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    "/Lotus/Language/EidolonPlains/CachesName",
    "/Lotus/Language/Game/CTF_Title",
    "/Lotus/Language/Game/DM_Title",
    "/Lotus/Language/Game/GhoulDataFragment",
    "/Lotus/Language/Game/SB_Title",
    "/Lotus/Language/Game/TDM_Title",
    "/Lotus/Language/G1Quests/VoidTraderName",
    "/Lotus/Language/InfestedMicroplanet/DeimosBountyKeysName",
    "/Lotus/Language/InfestedMicroplanet/PurifyName",
    "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosName",
    "/Lotus/Language/SolarisJobs/EncounterAmbushTitle",
    "/Lotus/Language/SolarisJobs/EncounterResourceCaptureTitle",
    "/Lotus/Language/Items/Kuva",
    "/Lotus/Language/Labels/MapLegend_Archivist",
    "/Lotus/Language/Menu/Profile_SabotageEvent",
    "/Lotus/Language/PrimeStore/Store_PrimeTokens",
    "/Lotus/Language/Relics/VoidProjectionName",
    "/Lotus/Language/CompanionApp/Credits",
    "/Lotus/Language/Consumables/SchismKeysName",
    "/Lotus/Language/Events/PrimeVaultTrader",
    "/Lotus/Language/Game/Marker_FusionBundle",
    "/Lotus/Language/Locations/Zariman",
    "/Lotus/Language/Zariman/ZarimanRegionName",
    "/Lotus/Language/Menu/AlertHardMode",
    "/Lotus/Language/Menu/SortieMissionName",
    "/Lotus/Language/Missions/MissionName_Crossfire",
    "/Lotus/Language/Narmer/ArchonCrystalName",
    "/Lotus/Language/Narmer/ArchonCrystalMythicName",
    "/Lotus/Language/Narmer/ArchonCrystalAmarNameNoIcon",
    "/Lotus/Language/Narmer/ArchonCrystalBorealNameNoIcon",
    "/Lotus/Language/Narmer/ArchonCrystalNiraNameNoIcon",
    "/Lotus/Language/Sacrifice/UmbraAvatarName",
    "/Lotus/Language/TennoWay/Madurai",
    "/Lotus/Language/TennoWay/Naramon",
    "/Lotus/Language/TennoWay/Unairu",
    "/Lotus/Language/TennoWay/Vazarin",
    "/Lotus/Language/TennoWay/Zenurik",
    "/Lotus/Language/Upgrades/ComboInitialBonusModDesc",
    "/Lotus/Language/Upgrades/ComboPointsGainOnHitMod",
    "/Lotus/Language/Upgrades/ComboPointsMissOnHitMod",
    "/Lotus/Language/Upgrades/DamageTo_Corpus",
    "/Lotus/Language/Upgrades/DamageTo_Grineer",
    "/Lotus/Language/Upgrades/SlideAttackCritChanceModDesc",
    "/Lotus/Language/Upgrades/WeaponFactionDamageInfestedDesc",
    "/Lotus/Language/Upgrades/WeaponProjectileSpeedModDesc",
    "/Lotus/Language/WorldStateWindow/VoidStormHeader",
    "/Lotus/Language/TauMafia/FornaxTitle",
    "/Lotus/Language/TauFornaxSyndicate/TauFornaxSyndicateName",
    "/Lotus/Language/TauMafia/HubDocksName",
    "/Lotus/Language/TauMafia/HubJunkyardName",
    "/Lotus/Language/TauMafia/HubCasinoName",
    "/Lotus/Language/TauHighMoon/TauHighMoonName",
    "/Lotus/Language/Missions/MissionName_Racket",
    "/Lotus/Language/Missions/MissionName_Mayhem",
    "/Lotus/Language/Missions/MissionName_ConvoyDefense",
    "/Lotus/Language/Factions/Faction_TauSentientUC",
    "/Lotus/Language/Factions/Faction_DazannahUC",
}


def encode(value):
    return (
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode()


def raw_directory():
    return Path(os.environ.get("SDJK_TC_RAW_DIR", Path.home() / ".cache/sdjk/locale-tc"))


def verify_source(filename, data):
    record = SOURCE_LOCK[filename]
    if len(data) != record["bytes"] or hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError(f"冻结原料大小或摘要不匹配：{filename}")


def fetch_sources():
    """CI 在构建前单独下载原料，校验通过后才写入仓外缓存。"""
    import subprocess

    directory = raw_directory().resolve()
    if directory.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("原料目录必须位于仓库外")
    directory.mkdir(parents=True, exist_ok=True)
    for filename, record in SOURCE_LOCK.items():
        repo, commit = record["repository"], record["commit"]
        url = (
            f"https://raw.githubusercontent.com/{repo}/{commit}/{record['path']}"
            if "path" in record
            else f"https://codeload.github.com/{repo}/zip/{commit}"
        )
        data = subprocess.check_output(["curl", "-fsSL", "--retry", "3", url])
        verify_source(filename, data)
        (directory / filename).write_bytes(data)


def _read_sources(source):
    from core.i18n import _unique_object

    def read(raw):
        return json.loads(raw, object_pairs_hook=_unique_object)

    if read((source / "sources.lock.json").read_bytes()) != SOURCE_LOCK:
        raise ValueError("冻结原料清单与构建器不一致")
    raw = {}
    for filename in SOURCE_LOCK:
        path = source / filename
        if not path.is_file():
            path = raw_directory() / filename
        data = path.read_bytes()
        verify_source(filename, data)
        raw[filename] = data

    with zipfile.ZipFile(io.BytesIO(raw["pep-770729f9.zip"])) as archive:
        prefix = f"warframe-public-export-plus-{PEP}/"
        exports = {
            name.removeprefix(prefix): read(archive.read(name))
            for name in archive.namelist()
            if name.startswith(prefix + "Export") and name.endswith(".json")
        }
        pep = read(archive.read(prefix + "dict.tc.json"))
    return pep, read(raw["client-tc-45.0.2.json"]), read(raw["client-en-45.0.2.json"]), exports


_EVO_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def reviewed_evolutions(data, templates):
    """按武器路径与进化编号保留随包效果的数值，逐句应用審校译文。"""
    display = json.loads((data / "portable_display_names.json").read_bytes())
    rows = {}
    used = set()
    for path, options in display["incarnon"].items():
        if not isinstance(options, dict):  # 数据来源注记。
            continue
        for code, (label, effect) in options.items():
            translated = []
            for clause in effect.split(" · "):
                key = _EVO_NUMBER.sub("@", clause)
                text = templates.get(key)
                numbers = iter(_EVO_NUMBER.findall(clause))
                if not text or text.count("@") != key.count("@"):
                    raise ValueError(f"應感進化說明缺少審校或數值不符：{path}/{code} {clause}")
                if _EVO_NUMBER.search(text) or re.search(r"[A-Za-z]", text):
                    raise ValueError(f"應感進化說明含未審校內容：{text}")
                used.add(key)
                translated.append(re.sub("@", lambda _: next(numbers), text))
            rows[f"{path.lower()}/evolution/{code}"] = (label, effect, " · ".join(translated))
    if unused := templates.keys() - used:
        raise ValueError(f"未使用的應感進化說明：{sorted(unused)}")
    return rows, display["source"]["fingerprint"]


def build_terms(source, data):
    from core.game_terms import _indexed_value, _namespace, _valid, validate_indexed_terms
    from core.i18n import _unique_object

    pep, client, english, exports = _read_sources(source)
    base_en = json.loads((data / BASES[0]).read_bytes())
    base_names = json.loads((data / BASES[1]).read_bytes())
    known_keys = pep.keys() | client.keys() | english.keys() | base_en.keys()
    only = pep.keys() - client.keys()
    changed = {key for key in pep.keys() & client.keys() if pep[key] != client[key]}
    if only != PEP_ONLY or len(changed) != 174 or len(pep) != 36741:
        raise ValueError((only, len(changed), len(pep)))

    refs, conflicts = {}, set()
    for filename, rows in exports.items():
        if filename == "ExportEnemies.json":
            rows = rows["avatars"]
        if not isinstance(rows, dict):
            continue
        namespace, fields = EXPORT_FIELDS.get(
            filename, ("asset", {"name": "name", "description": "description"})
        )
        for identity, row in rows.items():
            if not isinstance(row, dict) or (
                namespace == "asset" and not identity.startswith("/Lotus/")
            ):
                continue
            ns, key = _namespace(f"{namespace}:{identity}")
            for field, column in fields.items():
                value = row.get(column)
                if not isinstance(value, str) or not value.startswith("/Lotus/Language/"):
                    continue
                entry = (f"{ns}:{key}", field)
                if refs.setdefault(entry, value) != value:
                    conflicts.add(entry)
    # Export 同一身份字段如果指向多个 DE 键，只采用带明确来源的人工绑定。
    manual = json.loads((source / "bindings.json").read_bytes(), object_pairs_hook=_unique_object)
    item_aliases = manual.pop("item_aliases", {})
    evolutions, evolution_revision = reviewed_evolutions(data, manual.pop("evolution_effects"))
    for identity, fields in manual.items():
        for field, record in fields.items():
            origin, export_id, column = record
            if origin == "language":
                value = export_id
                if english.get(value) != column:
                    raise ValueError((identity, field, record))
            elif (
                origin == "ExportRecipes.json"
                and column == "resultType"
                and field == "blueprint_result"
            ):
                result_path = exports[origin][export_id][column]
                value = refs.get((f"asset:{result_path.lower()}", "name"))
            else:
                value = exports[origin][export_id][column]
            if not isinstance(value, str) or value not in known_keys:
                raise ValueError((identity, field, record))
            refs[identity, field] = value
            conflicts.discard((identity, field))
    for entry in conflicts:
        refs.pop(entry)

    # 名称仍使用冻结客户端词源，效果来自随包武器路径和分支对应的审校表。
    evolution_names = {}
    for key, value in english.items():
        if key.startswith("/Lotus/Language/") and _valid(client.get(key)):
            evolution_names.setdefault(value, []).append(key)
    reviewed_records = {}
    for identity, (label, en, tc) in evolutions.items():
        entry = (f"asset:{identity}", "name")
        if entry not in refs:
            candidates = evolution_names.get(label, ())
            if len({client[key] for key in candidates}) != 1:
                raise ValueError(f"應感進化名稱無唯一官方譯名：{identity} {label}")
            refs[entry] = min(candidates)
        key = f"/SDJK{identity}"
        refs[f"asset:{identity}", "description"] = key
        reviewed_records[key] = [tc, "reviewed_tc", en, "portable_en"]

    # ExportRecipes 的藍圖用 resultType 指向成品，不另附獨立的名稱語言鍵。
    for identity, recipe in exports["ExportRecipes.json"].items():
        if not identity.lower().endswith("blueprint") or not isinstance(recipe, dict):
            continue
        result = recipe.get("resultType")
        if not isinstance(result, str):
            continue
        key = f"asset:{identity.lower()}"
        if (key, "name") not in refs and (
            result_name := refs.get((f"asset:{result.lower()}", "name"))
        ):
            refs[key, "blueprint_result"] = result_name

    indexes = {}
    bound_keys = set(refs.values())
    records = dict(reviewed_records)
    client_keys = {key for key in client if key.startswith(CLIENT_LANGUAGE_PREFIXES)}
    client_keys |= CLIENT_LANGUAGE_KEYS & client.keys()
    for key in sorted((pep.keys() | base_en.keys() | bound_keys | client_keys) - records.keys()):
        if key in only:
            tc, origin = pep[key], "pep_only"
        elif key in changed or key not in pep:
            tc, origin = client.get(key, ""), "client_tc"
        else:
            tc, origin = pep[key], "pep_tc"
        en = english.get(key, "")
        en_origin = "client_en"
        if not _valid(en) and _valid(base_en.get(key)):
            en, en_origin = base_en[key], "base_en"
        records[key] = [tc, origin, en, en_origin]
    for (identity, field), key in sorted(refs.items()):
        indexes.setdefault(identity, {})[field] = key
    output = {
        "sources": {
            "pep_tc": PEP,
            "pep_only": PEP,
            "client_tc": CLIENT_VERSION,
            "client_en": CLIENT_VERSION,
            "base_en": BASES[0],
            "reviewed_tc": evolution_revision,
            "portable_en": evolution_revision,
        },
        "values": records,
        "bindings": indexes,
        "base_names": base_names,
    }
    if item_aliases:
        output["item_aliases"] = item_aliases
    validate_indexed_terms(output)
    coverage = Counter()
    for (identity, field), key in refs.items():
        tc, _, en, _ = records[key]
        shipped = base_names.get(identity.removeprefix("asset:"), "") if field == "name" else ""
        coverage[
            "tc"
            if _indexed_value(tc, None)
            else "en"
            if _indexed_value(en or shipped, None) or _indexed_value(shipped, None)
            else "missing"
        ] += 1
    ledger = {
        "reviewed_evolution_weapons": len({key.partition("/evolution/")[0] for key in evolutions}),
        "reviewed_evolution_effects": len(evolutions),
        "pep_keys": len(pep),
        "equal": len(pep) - len(changed) - len(only),
        "client_overrides": len(changed),
        "pep_only": {key: pep[key] for key in sorted(only)},
        "base_keys": len(base_en),
        "base_pep_hits": len(base_en.keys() & pep.keys()),
        "base_client_only": len(base_en.keys() - pep.keys()),
        "bound_fields": {key: coverage[key] for key in ("tc", "en", "missing")},
        "base_name_fallback_only": sum(
            (f"asset:{key}", "name") not in refs and bool(_indexed_value(name, None))
            for key, name in base_names.items()
        ),
        "unbound_export_conflicts": [list(v) for v in sorted(conflicts)],
        "unique_values": len(records),
    }
    return output, ledger


# 两版共用语言包。虚空不提供截图留存选项与奥罗金预设。
CLASSIC_PANEL_ONLY = frozenset(
    {
        "word.below_select_orokin_default_to_restore_the_default_palette",
        "word.orokin_default",
        "word.select_save_theme_to_apply_changes_choose_orokin_default_to_restore_the_default_palette",
        "word.keep_loadout_screenshots_when_alignment_fails_for_debugging",
        "field.scan_debug_save.hint",
        "field.scan_debug_save.label",
    }
)


def visible_panel_rows(rows, page):
    profile = json.loads((page.parents[2] / "profile.json").read_bytes())
    if profile["shell"] == "ui_modern":
        return {k: v for k, v in rows.items() if k not in CLASSIC_PANEL_ONLY}
    return rows


def validate_panel(rows, page):
    from core.webpanel import panel_catalog, panel_template_fields

    rows = visible_panel_rows(rows, page)
    catalog = panel_catalog(page)
    expected_ids = {key for category in catalog.values() for key in category}
    missing, extra = expected_ids - rows.keys(), rows.keys() - expected_ids
    if missing or extra:
        raise ValueError(f"繁中面板 ID 不符，缺少 {sorted(missing)}，多出 {sorted(extra)}")

    coverage = {}
    for category, expected in catalog.items():
        for key, (zh, en) in expected.items():
            tc = rows[key]
            if (
                not isinstance(tc, str)
                or not tc.strip()
                or not panel_template_fields(zh)
                == panel_template_fields(en)
                == panel_template_fields(tc)
            ):
                raise ValueError(f"繁中面板模板參數不一致：{key}")
        coverage[category] = {"reviewed": len(expected), "total": len(expected)}
    return coverage


def locale_members(source: Path, data: Path):
    from core.i18n import _unique_object, tc_panel_messages
    from core.parser import LEGACY_TC_OPTIONAL_ROUTES, validate_command_catalog
    from core.ui_messages import validate_messages

    terms, ledger = build_terms(source, data)
    members = {"locale.json": encode(METADATA), "terms.json": encode(terms)}
    for name in ("ui", "panel", "commands"):
        rows = json.loads(
            (source / f"{name}.reviewed.json").read_bytes(), object_pairs_hook=_unique_object
        )
        if name == "ui":
            _, missing = validate_messages(rows)
            if missing:
                raise ValueError(f"繁中 UI 缺少審校 ID：{sorted(missing)}")
        if name == "panel":
            ledger["panel_coverage"] = validate_panel(
                tc_panel_messages(rows), data.parents[1] / "pages/sdjk/index.html"
            )
        if name == "commands":
            commands, _, _ = validate_command_catalog(
                rows, legacy=False, allow_missing_routes=LEGACY_TC_OPTIONAL_ROUTES
            )
            ledger["reviewed_commands"] = len(rows["routes"])
            ledger["effective_commands"] = len(commands)
        # 校验插件最终展示的内容，归档只编码冻结原料，保持已发行版本的字节不变。
        members[name + ".json"] = encode(rows)
    return members, ledger
