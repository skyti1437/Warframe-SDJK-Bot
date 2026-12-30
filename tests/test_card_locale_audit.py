"""66 个真实指令的离线三语巡检，使用 AstrBot 输出入口和已验证字体。"""

from __future__ import annotations

import argparse
import ast
import asyncio
import copy
import csv
import datetime as clock
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
import unicodedata
import zipfile
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import httpx

from asset_pack_cases import (
    PACKS,
    PRODUCTION_PACK_RELEASES,
    deterministic_ids,
    digest,
    import_pack,
    json_out,
    offline,
)
from edition import MODERN, PROFILE, detailed_renderer, enable_fixture_push
from test_message_output import Event, Image, Plain, new_plugin, plugin
from test_riven_rating import _build_reply, _live_catalog_weapon, _matrix_reply

from core import (
    api_client,
    asset_packs,
    damage_calc,
    damage_engine,
    display_time,
    drops,
    wiki_intro,
    de_worldstate,
    formatters,
    game_terms,
    i18n,
    loadout_ocr,
    paths,
    render,
    riven_ocr_reader,
    riven_sale,
)
from core.commands.base import Reply
from core.ui_messages import _FIELDS, ui
from core.parser import COMMAND_ALIASES, RIVEN_STAT_ZH, parse, parse_fissure_filter
from core.store import GroupStore, SubscriptionStore

ROOT = Path(__file__).resolve().parents[1]
RAW = json.loads((ROOT / "tests/fixtures/de_worldstate.json").read_text(encoding="utf-8"))
STAMP = 1788964350
assert RAW["Time"] == STAMP, "DE 审计夹具的基线时钟发生变化"
NOW = datetime.fromtimestamp(STAMP, timezone.utc)
EXPIRY = (NOW + timedelta(hours=6)).isoformat()
FROZEN_PACK_SHA256 = {
    "fonts-sc-enhanced-1.0.0.zip": "92cd9c96358961ed87d0e0603dff3e67c7b212ea72f4845baa72236ba18561dd",
    "wiki-intro-1.0.1.zip": "0d9ca987397f0e7c2850c6cfe43fc30a52978456e9fb6e872d8d498328edce1d",
    "fonts-tc-1.0.0.zip": "bb7a7dec36d09c7d7877db6b976a8278fcb5378bebbd609dbe817860167f5bdb",
}


def verify_frozen_packs(*directories):
    for directory in dict.fromkeys(path.resolve() for path in directories if path is not None):
        for filename in FROZEN_PACK_SHA256:
            path = directory / filename
            if not path.is_file():
                raise AssertionError(f"{path}: 缺少冻结 ZIP")
        for filename, expected in FROZEN_PACK_SHA256.items():
            path = directory / filename
            sha256 = hashlib.sha256()
            with path.open("rb") as archive:
                while block := archive.read(1024 * 1024):
                    sha256.update(block)
            actual = sha256.hexdigest()
            if actual != expected:
                raise ValueError(f"{path}: SHA-256 {actual} != {expected}")
            print(f"[PASS] {filename} SHA-256 {actual}", flush=True)


# 固定客户端 en.json blob 5d90158936d9f15c475fb3d526e27cb15208015b。
DESCENT_GOALS = (
    ("VeryToxic", "CircleOfHell/CoHChallengeEximusVeryToxic", "Toxic Leech Eximus Cabal"),
    ("GrenadesOnly", "CircleOfHell/CoHChallengeGrenadesOnly", "Foes Vulnerable to Amphors"),
    ("SlipAndSlide", "CircleOfHell/CoHSlipAndSlideDesc", "Frictionless"),
    ("RangedArcadiaOnly", "CircleOfHell/CoHChallengeRangedArcadiaOnly", "Bubble Blasters"),
    ("BasicLootCreatures", "CircleOfHell/CoHCreaturesLoot", "Gruzzling Plunder"),
    ("Sunlight", "CircleOfHell/CoHChallengeSunlight", "Sol's Fury"),
    ("Wisp", "CircleOfHell/CoHProtoframeWisp", "Marie's Sanctuary"),
    ("HeadShotsOnly", "CircleOfHell/CoHChallengeWeakpointsOnly", "Only Weak Points are Vulnerable"),
    ("GlassMaker", "CircleOfHell/CoHChallengeGlassMaker", "Glassmaker Cephalites"),
    ("Manics", "CircleOfHell/CoHChallengeManicsOnly", "Manic Mania"),
    ("BasicRace", "CircleOfHell/CoHGamemodeRace", "TIME TRIBULATION"),
    ("FreezeInShoot", "CircleOfHell/CoHChallengeEximusFreezeInShoot", "Frozen Light Eximus Cabal"),
    ("NC_SecuritySpin", "CircleOfHell/CoHSecuritySpinDesc", "Laser Limbo"),
    ("Harrow", "CircleOfHell/CoHProtoframeHarrow", "Lyon's Sanctuary"),
    ("BasicBreakTargets", "CircleOfHell/CoHGamemodeDestroyTargets", "Destroy Hologlobes"),
    ("SpicyKnife", "CircleOfHell/CoHChallengeSpicyKnife", "Bomb Defusal"),
    ("VoidAberration", "Conquest/Condition_VoidAberration", "Vampyric Liminus"),
    ("JumpSmash", "CircleOfHell/CoHChallengeJumpsmash", "Head Stompers"),
    (
        "HeavyWeaponsOnly",
        "CircleOfHell/CoHChallengeHeavyWeaponsOnly",
        "Foes Vulnerable to Archguns",
    ),
    ("BasicLoot", "CircleOfHell/CoHGamemodeCollectionBasic", "Plunder"),
    ("Devil", "CircleOfHell/CoHProtoframeDevil", "Roathe's Oblivion"),
)
BARO_KEYS = (
    "Mods/KahlAvatarAbilityRange",
    "Items/WarframeModPowerToHealthOnDeath",
    "Mods/ShotgunModFactionDamageCorpusExpert",
    "Mods/ExpertPistolModFireDamage",
)
# 同一件奖励以官方语言键标识。Forma 以配方和数量标识。
RELIC_REWARDS = (
    ("Menu/CraftingComponent_PrimeBallisticaLowerLimb", "常见", 15, 25.33),
    ("Menu/CraftingComponent_SybarisPrimeStock", "常见", 25, 25.33),
    ("Menu/CraftingComponent_PrimePolearmHandle", "常见", 45, None),
    ("FormaRecipe×2", "罕见", None, 11),
    ("Primes/CraftingComponent_KronenPrimeHandle", "罕见", 65, 11),
    ("Primes/CraftingComponent_AkjagaraPrimeBarrel", "稀有", 100, 0),
)
WEAPON = {
    "zh": "绝路Prime",
    "en": "Rubico Prime",
    "url_name": "rubico_prime",
    "riven_type": "rifle",
    "group": "Sniper",
    "disposition": 0.7,
}
ITEM = {"zh": "膛线", "en": "Serration", "url_name": "serration", "tags": ["mod"]}
ORDER = {
    "id": "fixture-order",
    "order_type": "sell",
    "platinum": 31,
    "quantity": 2,
    "mod_rank": 0,
    "user": {"ingame_name": "FixtureTrader", "status": "ingame", "reputation": 42},
}
AUCTION = {
    "id": "fixture-auction",
    "starting_price": 90,
    "buyout_price": 120,
    "owner": {"ingame_name": "FixtureTrader", "status": "ingame", "reputation": 42},
}
# 每个案例使用同一业务对象及同一查询范围。命令本身用各语言实际对外名称。
CASES = {
    "help": ("帮助", "wfhelp"),
    "status": ("状态", "wfstatus"),
    "cetus": ("夜灵", "cetus"),
    "timers": ("时效", "timers"),
    "bounty": ("赏金 地球", "bounty cetus"),
    "fissures": ("裂隙", "fissures"),
    "sortie": ("突击", "sortie"),
    "archon": ("执刑官", "archon"),
    "voidtrader": ("奸商", "baro"),
    "dailydeals": ("达沃", "darvo"),
    "calendar": ("日历", "calendar"),
    "deeparchimedea": ("深层", "deeparchimedea"),
    "temporalarchimedea": ("时光", "temporalarchimedea"),
    "steelpath": ("钢精", "steelpath"),
    "translate": ("翻译 膛线", "translate Serration"),
    "slivershop": ("碎银", "slivers"),
    "arbitration": ("仲裁 生存", "arbi survival"),
    "arbtable": ("仲裁表", "arbtable"),
    "alerts": ("警报", "alerts"),
    "invasions": ("入侵", "invasions"),
    "nightwave": ("电波", "nightwave"),
    "news": ("新闻", "news"),
    "synthtargets": ("结合目标", "synthesis"),
    "construction": ("舰队进度", "construction"),
    "voidstorms": ("九重天", "voidstorms"),
    "events": ("活动", "events"),
    "conclave": ("武形", "conclave"),
    "primevault": ("阿耶", "varzia"),
    "clanrewards": ("氏族奖励", "clanrewards"),
    "flashsales": ("商城折扣", "flashsales"),
    "incarnon": ("本周灵化", "incarnon"),
    "tenet": ("信条", "tenet"),
    "coda": ("终幕", "coda"),
    "acrichis": ("言录使", "acrithis"),
    "natahgasa": ("娜塔喀萨", "natahgasa"),
    "descendia": ("沉沦之地", "descendia"),
    "incursions": ("侵袭", "incursions"),
    "wiki": ("wiki 膛线", "wiki Serration"),
    "valence": ("武器融合 电45 火52", "valence electricity45 heat52"),
    "damage": ("伤害 卡拉克", "damage Karak"),
    "scan": ("识卡", "scan"),
    "scandamage": ("识卡伤害", "scandamage"),
    "loadoutrecommend": ("配卡推荐 凤殁", "loadoutrecommend Phenmor"),
    "wm": ("wm 膛线", "wm Serration"),
    "wr": ("wr 绝路", "wr Rubico"),
    "rm": ("rm 绝路", "rm Rubico"),
    "rank": ("排行 卡", "rank mod"),
    "trend": ("趋势 膛线", "trend Serration"),
    "openrelic": ("开核桃 前纪", "openrelic meso"),
    "xh": ("xh 赤毒海克", "xh Kuva Hek"),
    "disposition": ("倾向 绝路Prime", "dispo Rubico Prime"),
    "analysis": (
        "紫卡分析 绝路Prime 暴击225 暴伤178 负变焦36",
        "rivenanalysis Rubico Prime CriticalChance225 CriticalDamage178 -Zoom36",
    ),
    "riventraits": ("词条推荐 凤殁", "riventraits Phenmor"),
    "ranges": ("词条范围 绝路Prime 3+1-", "rivenranges Rubico Prime 3+1-"),
    "splice": ("紫卡融合 步枪", "splice rifle"),
    "relic": ("遗物 前纪 A1", "relic Meso A1"),
    "parts": ("部件 Wisp Prime 系统", "parts Wisp Prime Systems Blueprint"),
    "farm": ("刷 Gyre Prime", "farm Gyre Prime"),
    "ducats": ("金垃圾", "ducats gold"),
    "drops": ("掉落 重锤射击", "drops Hammer Shot"),
    "wfplan": ("远征 伏特P 4人 2轮 200光体", "wfplan Volt Prime 4p 2r 200t"),
    "checklist": ("清单", "checklist"),
    "today": ("今日", "today"),
    "foundry": ("缺件 伏特P", "foundry Volt Prime"),
    "mastery": ("精通 伏特P", "mastery Volt Prime"),
    "dun": ("蹲 裂隙 钢铁 生存 1小时", "subscribe fissures steel survival 1h"),
}
PHASE_1B_2 = frozenset(
    "damage scan scandamage loadoutrecommend disposition analysis riventraits ranges splice".split()
)
PHASE_1B_1 = tuple(route for route in CASES if route not in PHASE_1B_2)
# 输出契约及固定输入的可见事实。每个主路由都要单独声明，空态另走对应案例。
BASELINE_EXPECTATIONS = {
    "help": ("image", "时效 / 周报", "timers"),
    "status": ("image", "· 蹲订阅　1 条", "· Subscriptions　1"),
    "cetus": ("image", "白天　剩余 27分42秒", "Day　27m left"),
    "timers": (
        "image",
        "夜灵平野　白天　剩余 27分钟",
        "Plains of Eidolon　Day　27m left",
    ),
    "bounty": ("image", "搜索并救援｜5-15级", "SEARCH AND RESCUE｜Lv 5-15"),
    "fissures": ("image", "女娲之矿", "Nu-gua Mines"),
    "sortie": ("image", "Alad V", "Alad V"),
    "archon": ("image", "深红执刑官源力石", "Crimson Archon Shard"),
    "voidtrader": ("image", "净化 Corpus Prime　350杜", "Primed Cleanse Corpus　350 Ducats"),
    "dailydeals": ("image", "锡斯特　52白金", "Cestra　52 Platinum"),
    "calendar": ("image", "75 名炽蛇军", "75 Scaldra Troops"),
    "deeparchimedea": ("image", "寄生装置塔", "Parasitic Towers"),
    "temporalarchimedea": ("image", "屏住呼吸", "Hold Your Breath"),
    "steelpath": ("image", "霰弹枪裂罅 Mod（75 精华）", "Shotgun Riven Mod (75 Essence)"),
    "translate": ("text", "[膛线] => Serration", "[Serration] => 膛线"),
    "slivershop": ("image", "150,000 现金", "150,000 Credits"),
    "arbitration": ("image", "阿波罗多罗斯号（水星）　生存", "Apollodorus (Mercury)　Survival"),
    "arbtable": ("image", "A 733", "A 733"),
    "alerts": ("image", "1.2万现金", "12K cr"),
    "invasions": ("image", "44% vs 56%", "44% vs 56%"),
    "nightwave": ("image", "7000 声望", "7000 Standing"),
    "news": (
        "image",
        "www.warframe.com/news/devstream-197-overview",
        "www.warframe.com/news/devstream-197-overview",
    ),
    "synthtargets": ("image", "远古干扰者", "Ancient Disruptor"),
    "construction": ("image", "Grineer　90%", "Grineer　90%"),
    "voidstorms": (
        "image",
        "女娲之矿（海王星比邻星域）　歼灭",
        "Nu-gua Mines (Neptune Proxima)　Exterminate",
    ),
    "events": ("image", "5/100（5%）", "5/100 (5%)"),
    "conclave": ("image", "赢得一场限时比赛", "Win a timed match"),
    "primevault": ("image", "本期 21 + 常驻 82", "21 current + 82 permanent"),
    "clanrewards": ("image", "神经传感器 ×12", "Neural Sensors ×12"),
    "flashsales": (
        "image",
        "Initiate III Console Pack　长期在售",
        "Initiate III Console Pack　Long-running",
    ),
    "incarnon": ("image", "野猪　含 Prime", "Boar (Boar / Prime)"),
    "tenet": ("image", "31.5%", "31.5%"),
    "coda": ("image", "38.5%", "38.5%"),
    "acrichis": ("image", "Arcane Reaper　20 苦栓", "Arcane Reaper　20 Pathos Clamps"),
    "natahgasa": (
        "image",
        "Umbra Forma　嵌合蒸馏液 ×32 + 终绽图章 ×214",
        "Umbra Forma　Chimeric Distillate ×32 + Lastbloom Signet ×214",
    ),
    "descendia": ("image", "易受元素瓶攻击的敌人", "Foes Vulnerable to Amphors"),
    "incursions": ("image", "木星-Carme", "Jupiter-Carme"),
    "wiki": (
        "image+text",
        "https://wiki.warframe.com/w/Serration",
        "https://wiki.warframe.com/w/Serration",
    ),
    "valence": ("image", "57.2%", "57.2%"),
    "damage": ("image", "76.0", "76.0"),
    "scan": ("image2", "容量 56/60", "Capacity 56/60"),
    "scandamage": ("image", "84.0", "84.0"),
    "loadoutrecommend": ("image", "1,622,602", "1,622,602"),
    "wm": ("image", "31p　×2　FixtureTrader", "31p　×2　FixtureTrader"),
    "wr": ("image", "120p　FixtureTrader", "120p　FixtureTrader"),
    "rm": ("image", "120p　FixtureTrader", "120p　FixtureTrader"),
    "rank": ("image", "膛线　31p　29p　35p", "Serration　31p　29p　35p"),
    "trend": ("image", "35.5p", "35.5p"),
    "openrelic": ("image", "Bode（谷神星）", "Bode (Ceres)"),
    "xh": ("image", "120p　火焰　51%", "120p　Heat　51%"),
    "disposition": ("image", "0.70 → 已有紫卡数值 ×1.71", "0.70 → existing riven values ×1.71"),
    "analysis": ("image", "暴击 +225%", "Critical Chance +225%"),
    "riventraits": ("image", "400,022", "400,022"),
    "ranges": ("image", "+96.2~117.6%", "+96.2~117.6%"),
    "splice": ("image", "◆ 适用：步枪", "◆ Applies to: Rifle"),
    "relic": ("image", "觉醒双枪 Prime 枪管", "Akjagara Prime Barrel"),
    "parts": ("image", "古纪 N15", "Lith N15"),
    "farm": ("image", "前纪 D10", "Meso D10"),
    "ducats": ("image", "100杜　8p　12.5", "100 Ducats　8p　12.5"),
    "drops": ("image", "重锤射击", "Hammer Shot"),
    "wfplan": ("image", "未命中续刷路线", "If-Missed Route"),
    "checklist": ("image", "每日突击", "Sortie"),
    "today": ("image", "日常", "Daily"),
    "foundry": ("image", "0 / 1", "0 / 1"),
    "mastery": ("image", "未登记", "Unmarked"),
    "dun": ("image", "钢铁 生存", "Steel Path + Survival"),
}
EMPTY_CASES = {
    "alerts": ("alerts", "◆ 进行中：当前没有进行中的警报", "◆ Active: no alerts at the moment"),
    "news": ("news", "暂无新闻", "No news"),
    "flashsales": (
        "flash_sales",
        "◆ 状态：当前没有在售的限时礼包",
        "◆ Status: No limited-time bundles on sale",
    ),
}
CASE_OUTPUTS = {
    "text": "text",
    "markdown": "markdown",
    "actions": "image",
    "page-2": "image",
    "2-pos": "image",
    "2-pos-1-neg": "image",
    "3-pos": "image",
    "empty": "image",
}
OUTPUT_COUNTS = {
    "image": (1, 0, 0),
    "image2": (2, 0, 0),
    "image+text": (1, 1, 0),
    "text": (0, 1, 0),
    "markdown": (0, 0, 1),
}
FIXTURE_METHODS = {
    "sortie": "sortie",
    "archon_hunt": "archonHunt",
    "daily_deals": "dailyDeals",
    "calendar": "calendar",
    "deep_archimedea": "deepArchimedea",
    "temporal_archimedea": "temporalArchimedea",
    "alerts": "alerts",
    "invasions": "invasions",
    "nightwave": "nightwave",
    "news": "news",
    "synth_targets": "synthTargets",
    "construction": "constructionProgress",
    "void_storms": "voidStorms",
    "events": "goals",
    "conclave": "conclaveChallenges",
    "prime_vault": "primeVault",
    "clan_rewards": "clanRewards",
    "flash_sales": "flashSales",
    "descendia": "descendia",
    "syndicate_missions": "syndicateMissions",
    "fissures": "fissures",
    "void_trader": "voidTrader",
}


class FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(STAMP, tz)

    @classmethod
    def utcnow(cls):
        return cls.fromtimestamp(STAMP, timezone.utc).replace(tzinfo=None)


def worldstate():
    raw = copy.deepcopy(RAW)
    del raw["VoidStorms"][10:]
    mines, expanse = raw["VoidStorms"][:2]
    mines.update(Node="CrewBattleNode516", MissionType="MT_RAILJACK", Hard=True)
    mines["Expiry"] = {"$date": {"$numberLong": str((STAMP + 47) * 1000)}}
    expanse.update(Node="CrewBattleNode515", MissionType="")
    expanse["Expiry"] = {"$date": {"$numberLong": str((STAMP + 30 * 3600) * 1000)}}
    data = de_worldstate.parse_worldstate(raw, STAMP * 1000)
    assert not data["_failed"], data["_failed"]
    shop = data["voidTrader"]
    shop.update(
        active=True,
        expiry=EXPIRY,
        inventory=[
            {
                "item": de_worldstate.language_text_zh(f"/Lotus/Language/{key}"),
                "language_key": key,
                "ducats": 300 + i * 25,
                "credits": 120000,
            }
            for i, key in enumerate(BARO_KEYS)
        ],
    )
    data["alerts"] = [
        {
            "expiry": EXPIRY,
            "mission": {
                "node": de_worldstate._node_name("SolNode74"),
                "type": de_worldstate.mission_type("MT_RESCUE"),
                "min_level": 15,
                "max_level": 25,
                "reward": {"credits": 12000},
            },
        }
    ]
    return data


def verified_ocr():
    """冻结 OCR 输入及槽位观察，再走真实定级、伤害计算和快照回读。"""
    name = i18n.L("膛线", "Serration")
    fields = {
        "weapon": i18n.L("卡拉克", "Karak"),
        "capacity": "56/60",
        "mods": [{"name": name, "drain": 4}],
    }
    ids = [f"mod-{row}-{col}" for row in (1, 2) for col in range(1, 5)] + ["exilus", "arcane"]
    tiles, reads = [], []
    for i, slot in enumerate(ids):
        label = f"T{i + 1}"
        x, y = 0.30 + i % 4 * 0.12, 0.35 + i // 4 * 0.20
        kind = "regular" if slot.startswith("mod-") else slot
        tile = {"id": slot, "label": label, "kind": kind, "box": [x, y, x + 0.1, y + 0.1]}
        if i == 0:
            tile.update(
                rank_observation={"count": 0, "maxed": False}, capacity_badge={"color": "白"}
            )
            reads.append({"tile": label, "state": "installed", "name": name, "drain": 4})
        elif kind == "regular":
            reads.append({"tile": label, "state": "empty", "mark": "empty_frame"})
        else:
            reads.append({"tile": label, "state": "locked", "mark": "padlock"})
        tiles.append(tile)
    fields["_upgrade_slots"] = loadout_ocr.verify_upgrade_slots(
        fields, {"slots": reads}, tiles, None
    )
    return fields


def price_map(*, stable=False):
    prices = {}
    for key, _, value, _ in RELIC_REWARDS:
        if value is not None:
            prices[re.sub(r"\s+", "", reward_label(key)).casefold()] = {
                "ducats": value,
                "plat": 8,
                "dpp": value / 8,
            }
    if stable:
        by_id = {
            f"/Lotus/Language/{key}": {"ducats": value, "plat": 8, "dpp": value / 8}
            for key, _, value, _ in RELIC_REWARDS
            if value is not None
        }
        return api_client.RewardPrices(prices, by_id)
    return prices


def reward_label(key):
    if key == "FormaRecipe×2":
        return i18n.L("2X Forma 蓝图", "2X Forma Blueprint")
    name = de_worldstate.language_text_zh(f"/Lotus/Language/{key}")
    assert name, key
    return name


AUDIT_ENGINE_URL = "https://engine.invalid"


async def audit_engine_response(endpoint, route, body=None, *, timeout):
    if endpoint != damage_engine.portable_endpoint({"damage_engine_url": AUDIT_ENGINE_URL}):
        raise AssertionError("unexpected engine endpoint")
    identity = damage_engine.LEGACY_PORTABLE_IDENTITY.fields()
    if route == "/api/health":
        return httpx.Response(200, json={"ok": True, "schemaVersion": 3, **identity})

    karak = _live_catalog_weapon("Karak", {"index": 0, "available": True})
    phenmor = _live_catalog_weapon("Phenmor", {"index": 0, "available": True})
    serration = {
        "path": damage_calc.find_mod_exact("Serration")["_source_unique_name"],
        "nameEn": "Serration",
        "nameZh": "膛线",
        "rank": 0,
        "maxRank": 10,
        "drain": 4,
        "rawDrain": 4,
    }
    arcane = {
        "path": "/Lotus/Upgrades/CosmeticEnhancers/Offensive/PrimaryDamageOnKill",
        "nameEn": "Primary Merciless",
        "nameZh": "主要·无情",
        "rank": 5,
        "maxRank": 5,
    }
    if route == "/api/catalog":
        return httpx.Response(
            200,
            json={
                **identity,
                "schemaVersion": 3,
                "weapons": [karak, phenmor],
                "enemies": [
                    {
                        "path": damage_calc.DEFAULT_ENEMY_PATH,
                        "nameEn": "Thrax Centurion",
                        "complete": True,
                        "scalingSupported": True,
                    }
                ],
                "manualMods": [serration],
                "arcanes": [arcane],
            },
        )

    assert body["weapon"] in {karak["path"], phenmor["path"]} and body["fireMode"] == 0
    if route == "/api/build":
        assert body["weapon"] == phenmor["path"]
        result = _build_reply(body)
        result["build"]["mods"] = [{**serration, "slot": 0}]
        result["autoLoadout"] = {"arcane": {"chosen": [arcane]}}
        return httpx.Response(200, json=result)
    if route == "/api/trait-matrix":
        assert body["weapon"] == phenmor["path"]
        result = _matrix_reply(body)
        result["build"].update(full_dps=400022, arcanes=[arcane], incarnonChoices={"tier5": "5-1"})
        result["matrix"]["baseline_dps"] = 400022
        crit = {
            **result["matrix"]["positive"][0],
            "code": "0",
            "stat_id": "critical_chance",
            "pct_31": -8,
            "pct_21": -6,
        }
        fusion = {
            **result["matrix"]["positive"][1],
            "code": "CO",
            "stat_id": "corrosive_damage",
            "pct_31": 38.6,
            "pct_21": 40.0,
        }
        fusion.pop("weakpoint", None)
        result["matrix"]["positive"].extend([crit, fusion])
        return httpx.Response(200, json=result)

    assert route == "/api/simulate", route
    mods = [{**serration, **mod} for mod in body["mods"]]
    if body["weapon"] == karak["path"]:
        dps, shot, critical = (84, 75.8, 0.118) if mods else (76, 65.9, 0.118)
    else:
        dps, shot, critical = (1622602 if mods else 1300000), 200.0, 0.2
    return httpx.Response(
        200,
        json={
            **identity,
            "damageModel": body["damageModel"],
            "enemyEnhancements": body["enemyEnhancements"],
            "headshotMix": {"chance": body["headshotChance"]},
            "selection": {
                "weapon": {"path": body["weapon"]},
                "fireMode": body["fireMode"],
                "mods": mods,
                "scenario": body.get("scenario", {}),
            },
            "loadoutValidation": {
                "assignments": mods,
                "valid": True,
                "capacity": 4 * len(mods),
                "capacityLimit": 60,
            },
            "benchmarkTimeline": {
                "windowSeconds": body["windowSeconds"],
                "windowDps": dps,
                "shots": 30,
                "reloads": 1,
                "context": {
                    "enemyPath": body["enemy"],
                    "level": body["level"],
                    "steelPath": body["steelPath"],
                },
            },
            "moddedStats": {
                "totalDamage": shot,
                "critChance": critical,
                "critMultiplier": 1.5,
                "statusChance": 0.15,
                "fireRate": 11.67,
                "multishot": 1.0,
                "damageTypes": {"DT_IMPACT": shot},
            },
            "arcanes": [{**arcane, **row, "applied": True} for row in body.get("arcanes", ())],
        },
    )


class AuditHost(plugin.WarframeSDJK):
    def __init__(self, root: Path, renderer):
        self.cfg = {
            "display_timezone": "UTC",
            "scan_cooldown": 0,
            "scan_detail_mode": "eager",
            "damage_engine_url": AUDIT_ENGINE_URL,
            "disabled_commands": [],
        }
        enable_fixture_push(self)
        self.damage_engine = damage_engine.EngineService(root)
        self.data_dir = root
        self.page_size = 15
        self.render_mode = "image"
        self.renderer = renderer
        self.asset_packs = asset_packs.AssetPackManager(root, settings=lambda: self.cfg)
        self.cfg["asset_auto_download"] = False
        renderer.asset_packs = self.asset_packs
        renderer._fonts_ready = False
        self.groups = GroupStore(root / "groups.json")
        self.subs = SubscriptionStore(root / "subs.json")
        self._ocr_busy, self._ocr_last = set(), {}
        self.riven_sale = type("SaleFixture", (), {})()
        self.riven_sale.lookup = AsyncMock(return_value=riven_sale.SaleResult("", "missing"))
        self.client = api_client.WarframeClient(flare_enabled=False)
        data = worldstate()
        for method, key in FIXTURE_METHODS.items():
            setattr(self.client, method, AsyncMock(return_value=data[key]))
        self.client.cycle = AsyncMock(
            side_effect=lambda _, name: dict(data[name + "Cycle"], _name=name)
        )
        self.client.today_bundle = AsyncMock(return_value=data)
        self.client.bounty_cycle = AsyncMock(return_value=data["cetusCycle"])
        self.client.location_bounties = AsyncMock(return_value={})
        self.client.steel_path_incursions = AsyncMock(
            return_value={
                "nodes": [
                    "SolNode74",
                    "SolNode94",
                    "SolNode230",
                    "SolNode36",
                    "SolNode11",
                    "SolNode139",
                ],
                "expiry": EXPIRY,
            }
        )
        self.client.acrithis_week = AsyncMock(
            return_value={
                "items": [
                    {"name": "Arcane Reaper", "price": 20},
                    {"name": "Arcane Intention", "price": 15},
                ],
                "next_reset": EXPIRY,
            }
        )
        self.client.natahgasa_week = AsyncMock(
            return_value={
                "observed": "2026-12-21",
                "items": [
                    {
                        "name": "Umbra Forma",
                        "en": "Umbra Forma",
                        "pack_qty": None,
                        "badge_count": None,
                        "weekly_limit": None,
                        "personal_remaining": None,
                        "costs": [
                            {"name": "嵌合蒸馏液", "en": "Chimeric Distillate", "qty": 32},
                            {"name": "终绽图章", "en": "Lastbloom Signet", "qty": 214},
                        ],
                    },
                    {
                        "name": "赤毒",
                        "en": "Kuva",
                        "pack_qty": 20000,
                        "badge_count": 5,
                        "weekly_limit": None,
                        "personal_remaining": None,
                        "costs": [
                            {"name": "液压流体", "en": "Hydraulystic Fluid", "qty": 40},
                            {"name": "巢溺核心", "en": "Hive-Drowned Core", "qty": 200},
                        ],
                    },
                ],
                "next_reset": EXPIRY,
            }
        )
        self.client.ducats_price_map = AsyncMock(side_effect=lambda: price_map(stable=True))
        self.client.ducats_board = AsyncMock(
            return_value=[
                {
                    "name": i18n.L("阿克贾格拉 Prime 枪管", "Akjagara Prime Barrel"),
                    "ducats": 100,
                    "plat": 8,
                    "dpp": 12.5,
                    "volume": 77,
                }
            ]
        )
        self.client.resolve_wm_item = AsyncMock(return_value=ITEM)
        self.client.wm_orders = AsyncMock(return_value=([ORDER], {}))
        self.client.rank_rows = lambda: [dict(ITEM, median48=31, min48=29, max48=35, median90=30)]
        self.client.wm_statistics = AsyncMock(
            return_value={
                "h48": [
                    {
                        "t": (NOW - timedelta(hours=i)).isoformat(),
                        "median": 30 + i,
                        "avg": 30 + i,
                        "min": 18,
                        "max": 50,
                        "volume": 11 + i,
                        "rank": 0,
                    }
                    for i in range(12)
                ],
                "d90": [],
            }
        )
        self.client.resolve_riven_weapon = AsyncMock(return_value=WEAPON)
        self.client.suggest_riven_weapons = AsyncMock(return_value=[])
        self.client.wm_riven_weapons = AsyncMock(
            return_value=api_client._RivenWeapons([WEAPON], {"rubico_prime"})
        )
        self.client.riven_price_reference = AsyncMock(return_value={})
        self.client.wm_riven_auctions = AsyncMock(
            return_value=[
                dict(
                    AUCTION,
                    item={
                        "weapon_url_name": "rubico_prime",
                        "re_rolls": 1,
                        "mastery_level": 12,
                        "polarity": "madurai",
                        "attributes": [
                            {"url_name": "critical_chance", "value": 102, "positive": True},
                            {"url_name": "critical_damage", "value": 80, "positive": True},
                        ],
                    },
                )
            ]
        )
        self.client.wm_lich_auctions = AsyncMock(
            return_value=[
                dict(
                    AUCTION,
                    item={"element": "heat", "damage": 51, "having_ephemera": True},
                )
            ]
        )

    @staticmethod
    def _is_admin(event):
        return True

    @staticmethod
    def _event_has_image(event):
        return event.audit_image

    @staticmethod
    async def _image_data_urls(event):
        return ["fixture:upgrade"]

    async def _extract_loadout_validated(self, image):
        assert image == "fixture:upgrade"
        return verified_ocr()

    async def _arb_fetch(self):
        return (
            {"startTs": STAMP - 1800, "stepSec": 3600, "nodes": ["SolNode94"], "seq": [0] * 36},
            {
                "SolNode94": {
                    "nameZh": "Apollodorus",
                    "systemNameZh": "水星",
                    "missionNameZh": "生存",
                    "factionNameZh": de_worldstate.sol_node("SolNode94")["enemy"],
                    "name": "Apollodorus",
                    "systemName": "Mercury",
                    "missionName": "Survival",
                    "factionName": "Grineer",
                }
            },
            {"SolNode94": "A"},
        )


class AuditRenderer(detailed_renderer(render.ImageRenderer)):
    def __init__(self, directory: Path, required: bool):
        super().__init__(directory)
        if required:
            self.assert_fonts(False)
        self.pages = []
        self.observe_font_draws = False
        self.force_faces = None

    def assert_fonts(self, enhanced):
        regular, bold = (self.fonts.slot_info(slot) for slot in ("regular", "bold"))
        if enhanced:
            assert regular["origin"] == bold["origin"] == "enhanced"
            assert regular["version"] == bold["version"] == "1.0.0"
            assert (regular["weight"], bold["weight"]) == (400, 700)
        else:
            assert regular["origin"] == bold["origin"] == "subset"
            assert regular["file"] == bold["file"] == "NotoSansCJKsc-Subset-Regular.otf"
            assert regular["weight"] == bold["weight"] == 400

    def render(self, title, lines, footer="", *, semantic=None, fonts=None):
        trace = {"title": title, "texts": [], "chips": [], "tables": [], "bands": [], "missing": []}
        page = semantic or getattr(lines, "semantic", None)
        trace["page_position"] = page.page_position if page else None
        if semantic:
            trace["semantic"] = {
                "theme": semantic.theme,
                "roles": [table.roles for table in semantic.tables],
                "grids": semantic.grids,
                "sections": semantic.sections,
                "timers": semantic.section_timers,
            }
        drawing_fonts = self.force_faces or fonts or self.fonts
        if isinstance(drawing_fonts, render._TCFonts):
            trace["fonts"] = {
                slot: {
                    "origin": "fonts-tc",
                    "file": drawing_fonts.PROFILE[slot],
                    "version": drawing_fonts.version,
                    "sha256": digest(getattr(drawing_fonts, slot)),
                }
                for slot in ("regular", "bold")
            }
        else:
            trace["fonts"] = {slot: drawing_fonts.slot_info(slot) for slot in ("regular", "bold")}
        real_text = render.ImageDraw.ImageDraw.text
        chamfer = render._chamfer
        real_rectangle = render.ImageDraw.ImageDraw.rectangle
        table_row = self._draw_card_table_row
        old_grid = self._draw_aligned_cells

        def text(draw, xy, value, *args, **kwargs):
            if value:
                font = kwargs.get("font") or (args[1] if len(args) > 1 else None)
                if font is not None:
                    if not hasattr(font, "_audit_missing"):
                        mask = font.getmask(render._NOTDEF_PROBE)
                        font._audit_notdef = mask.size, bytes(mask)
                        font._audit_missing = {}
                    for char in set(value):
                        if char.isspace() or unicodedata.category(char)[0] in "CM":
                            continue
                        if char not in font._audit_missing:
                            font._audit_missing[char] = render._glyph_missing(
                                font, char, font._audit_notdef
                            )
                        if font._audit_missing[char]:
                            trace["missing"].append(
                                {
                                    "text": value,
                                    "codepoint": f"U+{ord(char):04X}",
                                    "char": char,
                                    "face": font.getname(),
                                }
                            )
                bbox = draw.textbbox(xy, value, font=font, anchor=kwargs.get("anchor"))
                trace["texts"].append(
                    {
                        "value": value,
                        "xy": [v / render.SS for v in xy],
                        "bbox": [v / render.SS for v in bbox],
                        "color": kwargs.get("fill", args[0] if args else None),
                    }
                )
                if self.observe_font_draws and font is not None:
                    if not hasattr(font, "_audit_face"):
                        raw = getattr(font, "font_bytes", None)
                        raw = raw if raw is not None else Path(font.path).read_bytes()
                        font._audit_face = {
                            "name": font.getname(),
                            "weight": render._face_weight(io.BytesIO(raw), font.index),
                            "member_sha256": digest(raw),
                        }
                    trace["texts"][-1]["face"] = font._audit_face
            return real_text(draw, xy, value, *args, **kwargs)

        def chip(draw, box, corner, *args, **kwargs):
            if corner < 10 * render.SS and kwargs.get("fill") is not None:
                trace["chips"].append(
                    {
                        "box": [v / render.SS for v in box],
                        "outline": kwargs.get("outline"),
                        "fill": kwargs["fill"],
                    }
                )
            return chamfer(draw, box, corner, *args, **kwargs)

        band_colors = {render._tint(render._span_color(key), 14) for key in ("a", "m", "y", "t")}

        def rectangle(draw, box, *args, **kwargs):
            if kwargs.get("fill") in band_colors:
                trace["bands"].append({"box": [v / render.SS for v in box], "fill": kwargs["fill"]})
            return real_rectangle(draw, box, *args, **kwargs)

        def table(draw, row, x, y, font):
            start = len(trace["texts"])
            start_chips = len(trace["chips"])
            table_row(draw, row, x, y, font)
            trace["tables"].append(
                {
                    "cells": row["cells"],
                    "header": row["thead"],
                    "timer": row["timer"],
                    "y": y / render.SS,
                    "x": x / render.SS,
                    "columns": row["table_columns"],
                    "numeric_widths": [
                        render._inline_width(draw, font, lines[0]) / render.SS
                        if i in row.get("right_align", ()) and lines
                        else None
                        for i, lines in enumerate(row["table_lines"])
                    ],
                    "lines": row["table_lines"],
                    "drawn": trace["texts"][start:],
                    "band": row.get("table_band"),
                    "chips": trace["chips"][start_chips:],
                }
            )

        def grid(draw, cells, offsets, x, y, font, right, **kwargs):
            start = len(trace["texts"])
            old_grid(draw, cells, offsets, x, y, font, right, **kwargs)
            trace.setdefault("legacy_grids", []).append(
                {
                    "cells": cells,
                    "head": kwargs.get("header", False),
                    "columns": [(x + off) / render.SS for off in offsets],
                    "right": right / render.SS,
                    "drawn": trace["texts"][start:],
                }
            )

        with (
            patch.object(render.ImageDraw.ImageDraw, "text", text),
            patch.object(render.ImageDraw.ImageDraw, "rectangle", rectangle),
            patch.object(render, "_chamfer", chip),
            patch.object(self, "_draw_card_table_row", table),
            patch.object(self, "_draw_aligned_cells", grid),
        ):
            kwargs = {"semantic": semantic} if semantic else {}
            if fonts is not None or self.force_faces is not None:
                kwargs["fonts"] = drawing_fonts
            path = super().render(title, lines, footer, **kwargs)
        if not path:
            if i18n.uses_tc_pack():
                return None
            raise AssertionError(f"渲染失败 {title}")
        slug = render._card_slug(title)
        kicker = semantic.theme if semantic else slug
        if i18n.uses_tc_pack() and not kicker:
            kicker = slug
        accent = render._card_accent(title, kicker)
        trace["layout"] = {
            "slug": slug,
            "accent": render._card_accent(title, slug),
            "table_title": render.is_table_title(title),
            "plain": self._plain_body,
            "table": self._table_mode,
            "bounty": self._bounty_mode,
            "baro": self._baro_mode,
            "fissure_grid": self._fissure_grid_mode,
        }
        # 眉标按单字绘制和加字距，单独验证开头同一基线上的绘制调用。
        visible = kicker
        if MODERN:
            from presentation.card_render.labels import category

            visible = category(kicker)
        calls = trace["texts"][: len(visible)]
        if (
            "".join(call["value"] for call in calls) == visible
            and len({call["xy"][1] for call in calls}) == 1
            and all(call["color"] == accent for call in calls)
        ):
            trace["visible_kicker"] = visible
            trace["kicker"] = kicker
        with render.Image.open(path) as image:
            trace["size"] = width, height = image.size
            palette = {render.INK, render.INK_DIM, render.INK_FAINT, render.MISSION_TYPE_COLOR}
            right = image.crop((width - 52, 186, width - 22, height - 105))
            trace["right_edge_pixels"] = sum(
                count
                for count, color in right.getcolors(right.width * right.height)
                if color in palette
            )
        self.pages.append(trace)
        return path


_CJK = re.compile(r"[\u3400-\u9fff]")
_ERROR = re.compile(r"^(?:◆\s*(?:原因|Reason)[:：]|※\s*⚠\s*(?:怎么改|How to fix))")
_MARK = re.compile(r"§(?:RANGES|CHART)|⟦|⟧")
_EQUAL = re.compile(r"\b([A-Za-z]+)\s*=\s*\1\b", re.IGNORECASE)


def check_language(values, lang, route):
    for value in values:
        assert not _MARK.search(value), value
        if lang == "en":
            assert not _CJK.search(value), ("extra-Chinese", route, value)
            assert not _EQUAL.search(value), value


def validate_page(trace, lang, route):
    width, height = trace["size"]
    check_language((call["value"] for call in trace["texts"]), lang, route)
    assert trace["right_edge_pixels"] == 0, (route, trace["right_edge_pixels"])
    for call in trace["texts"]:
        left, top, right, bottom = call["bbox"]
        body = 186 <= top < height - 105
        assert 0 <= left <= right <= width - (53 if body else 22), call
        assert 0 <= top <= bottom <= height, call
    for row in trace.get("legacy_grids", ()):
        if not row["drawn"]:
            continue
        edges = [*row["columns"], row["right"]]
        for call in row["drawn"]:
            x = call["xy"][0]
            edge = next((edge for edge in edges[1:] if edge > x + 0.01), row["right"])
            assert call["bbox"][2] <= edge + 1, (route, row["cells"], call, edge)
    heads = []
    for row in trace["tables"]:
        columns = row["columns"]
        assert all(row["lines"]) and any(cell.strip() for cell in row["cells"]), row
        if row["header"]:
            heads = columns
        assert heads == columns, row
        for i, (offset, span, _) in enumerate(columns):
            left = row["x"] + offset
            right = left + span
            starts = [call for call in row["drawn"] if left - 1 <= call["xy"][0] < right]
            if starts:
                advance = row["numeric_widths"][i]
                if advance is not None:
                    assert columns[i][2] in ("value", "ducats"), columns[i]
                    expected = max(left, right - 2 - advance)
                    assert abs(starts[0]["xy"][0] - expected) <= 1, (starts[0], expected)
                else:
                    assert abs(starts[0]["xy"][0] - left) <= 1 or columns[i][2] == "chip", starts[0]
            for call in starts:
                assert call["bbox"][2] <= right + 1, (row["cells"], call, right)
            for part in row["lines"][i]:
                assert not part or render._SEG_MARK_RE.sub("", part).strip(), row
        edge = row["x"] + columns[-1][0] + columns[-1][1]
        assert edge <= width - 74, row
        if row["timer"]:
            # 不同字号的括注可分两次落笔，主计时在行上并锚定独立右槽。
            timers = [
                call
                for call in trace["texts"]
                if call["value"] == row["timer"].split(" (")[0].split("（")[0]
                and abs(call["xy"][1] - row["y"]) < 10
                and call["color"] == render.AMBER
            ]
            assert len(timers) == 1 and timers[0]["bbox"][0] >= edge, (row, timers)
        for chip in row["chips"]:
            assert chip["box"][0] >= row["x"] - 10 and chip["box"][2] <= edge, chip
        if row["band"]:
            offset, span, shade = row["band"]
            matching = [
                box
                for box in trace["bands"]
                if box["fill"] == render._tint(render._span_color(shade), 14)
                and abs(box["box"][1] - row["y"]) < 40
            ]
            assert matching, row
            box = matching[0]["box"]
            assert abs(box[0] - (row["x"] + offset - 5)) <= 1, (row, box)
            assert abs(box[2] - (row["x"] + offset + span + 5)) <= 1, (row, box)


def _count_color(image, box, color):
    box = (math.floor(box[0]), math.floor(box[1]), math.ceil(box[2]), math.ceil(box[3]))
    region = image.crop(box)
    return sum(n for n, rgb in region.getcolors(region.width * region.height) if rgb == color)


def verify_help_columns(image, trace):
    assert trace["layout"]["plain"] and trace["layout"]["table"], trace["layout"]
    rows = trace["legacy_grids"]
    assert rows and all(row["columns"] == rows[0]["columns"] for row in rows), rows
    right_start = rows[0]["columns"][1]
    assert any(
        call["xy"][0] == right_start and call["color"] == render.INK_FAINT
        for row in rows
        for call in row["drawn"]
    ), right_start
    pixels = Counter()
    for row in rows:
        for call in row["drawn"]:
            color = call["color"]
            if call["xy"][0] < right_start and color in render.ImageRenderer._HELP_CMD_COLORS:
                pixels[color] += _count_color(image, call["bbox"], color)
    assert all(pixels[color] > 10 for color in render.ImageRenderer._HELP_CMD_COLORS), pixels
    trace["help_color_pixels"] = dict(
        zip(
            ("gold", "cyan", "violet", "green"),
            map(pixels.get, render.ImageRenderer._HELP_CMD_COLORS),
            strict=True,
        )
    )


def verify_colors(path, trace, route, lang, label, artifacts):
    rows = trace["tables"]
    if label not in {"main", "relic-edge", "words"}:
        return
    with render.Image.open(path) as image:
        if route == "help" and label == "main":
            verify_help_columns(image, trace)
        if route == "relic":
            data = [row for row in rows if not row["header"]]
            assert len(data) == 6, data
            rarity = "[罕見]" if lang == "tc" else i18n.L("[罕见]", "[Uncommon]")
            uncommon = [row for row in data if row["cells"][0] == rarity]
            assert len(uncommon) == 2
            for row in uncommon:
                assert len(row["chips"]) == 1 and row["chips"][0]["outline"] == render.STEEL
                chip = row["chips"][0]
                assert _count_color(image, chip["box"], render.STEEL) > 10
            observed = []
            for row in data:
                expected = " 杜卡德" if lang == "tc" else i18n.L("杜", " Ducats")
                quantity = row["cells"][2]
                name = render._SEG_MARK_RE.sub("", row["cells"][1])
                amount = render._SEG_MARK_RE.sub("", quantity).removesuffix(expected)
                target = int(amount) if amount.isdigit() else None
                color = (
                    render.RARITY_GOLD
                    if target == 100
                    else render.RARITY_SILVER
                    if target in (45, 65)
                    else render.RARITY_BRONZE
                    if target in (15, 25)
                    else render.INK
                )
                drawn = [call for call in row["drawn"] if call["value"] == name]
                assert len(drawn) == 1 and drawn[0]["color"] == color, (row, color)
                amount_pixels = 0
                if target is not None:
                    emitted = [
                        call for call in row["drawn"] if call["value"] == f"{target}{expected}"
                    ]
                    assert len(emitted) == 1 and emitted[0]["color"] == color
                    amount_pixels = _count_color(image, emitted[0]["bbox"], color)
                    assert amount_pixels > 10
                hits = _count_color(image, drawn[0]["bbox"], color)
                assert hits > 10, (name, color, hits)
                observed.append(
                    {
                        "name": name,
                        "ducats": target,
                        "rgb": color,
                        "pixels": hits,
                        "amount_pixels": amount_pixels,
                    }
                )
            trace["relic_values"] = observed
            if artifacts and lang == "en":
                x0 = uncommon[0]["chips"][0]["box"][0]
                y0 = uncommon[0]["chips"][0]["box"][1]
                destination = artifacts / "crops" / f"relic-{label}.png"
                destination.parent.mkdir(parents=True, exist_ok=True)
                image.crop((int(x0) - 4, int(y0) - 4, image.width - 70, int(y0) + 185)).save(
                    destination
                )
        if route == "fissures" and label == "main":
            data = [row for row in rows if not row["header"]]
            assert len(data) == 30 and all(len(row["cells"]) == 5 for row in data)
            assert any(not row["cells"][4] for row in data)
            both = (
                next(
                    row
                    for row in data
                    if "Neptune Proxima" in row["cells"][2] and "Nu-gua Mines" in row["cells"][2]
                )
                if lang == "en"
                else next(
                    row
                    for row in data
                    if ("女媧星礦" if lang == "tc" else "女娲之矿") in row["cells"][2]
                )
            )
            tags = [chip["outline"] for chip in both["chips"]]
            assert render.RED in tags and render.CYAN in tags, both
            for chip in both["chips"]:
                assert _count_color(image, chip["box"], chip["outline"]) > 10
            mission = "殲滅" if lang == "tc" else i18n.L("歼灭", "Exterminate")
            assert [call["color"] for call in both["drawn"] if call["value"] == mission] == [
                render.MISSION_TYPE_COLOR
            ], both
            assert any(
                ("落運廣袤" if lang == "tc" else i18n.L("不幸", "Luckless Expanse"))
                in row["cells"][2]
                for row in data
            ) or (lang == "zh" and any("金星比邻星域" in row["cells"][2] for row in data))
        expected = {}
        if route == "voidtrader" and lang == "en":
            expected = {"Archon Stretch": render.INK, "Quick Thinking": render.INK}
        elif route == "arbtable":
            faction = "Infestation" if lang == "tc" else "Infested"
            expected = {"A": render.GREEN, faction: render.FACTION_COLOR}
        elif route == "descendia" and lang == "en":
            expected = {
                "Marie's Sanctuary": render.INK,
                "Lyon's Sanctuary": render.INK,
                "Infested Salvage": render.MISSION_TYPE_COLOR,
            }
        elif label == "words":
            expected = {
                "A New Threat": render.INK,
                "Gas City": render.INK,
                "100  Ducats": render.RARITY_GOLD,
                "Shrine Defense": render.MISSION_TYPE_COLOR,
            }
        for value, color in expected.items():
            found = [
                call for call in trace["texts"] if call["value"] == value and call["color"] == color
            ]
            assert found and _count_color(image, found[0]["bbox"], color) > 10, (
                route,
                value,
                color,
            )


def export_page(path, trace, route, lang, label, number, artifacts):
    filename = f"{route}/{lang}/{label}-{number:02}.png"
    trace["file"] = filename
    trace["png_sha256"] = digest(Path(path).read_bytes())
    if artifacts:
        dest = artifacts / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    try:
        validate_page(trace, lang, route)
        verify_colors(path, trace, route, lang, label, artifacts)
    finally:
        Path(path).unlink()
    return filename


async def replay(host, route, command, lang, artifacts, *, label="main"):
    start = len(host.renderer.pages)
    qq = label in {"markdown", "actions"}
    event = Event(platform="qq_official" if qq else "fixture", text=command)
    event.audit_image = route == "scan"
    if route == "dun":
        await host.groups.set_switch(event.unified_msg_origin, "推送", True)
    parsed = parse(
        command + (" -w" if route == "translate" or label in {"text", "markdown"} else " -t")
    )
    assert parsed.command == route, (command, parsed)
    replies = []

    async def capture(*args):
        try:
            reply = await host._build_routes()[route](*args)
        except Exception as exc:
            replies.append(exc)
            raise
        replies.append(reply)
        return reply

    if qq:
        host._messaging = new_plugin()._messaging
        host.cfg["qq_merge_image_actions"] = False
    try:
        results = [result async for result in host._dispatch(capture, parsed, event, "pc")]
    finally:
        if qq:
            del host._messaging
    (reply,) = replies
    if isinstance(reply, Exception):
        raise reply
    assert isinstance(reply, Reply) and event.stopped, reply
    all_lines = [line for _, page in reply.pages for line in page] if reply.pages else reply.lines
    notes = [line.strip() for line in all_lines if line.startswith("※")]
    assert len(notes) == len(set(notes)), notes
    assert not any(_ERROR.search(line) for line in all_lines), "\n".join(all_lines)
    images = [seg.path for result in results for seg in result.chain if isinstance(seg, Image)]
    literal = [seg.text for result in results for seg in result.chain if isinstance(seg, Plain)]
    markdown = [
        payload["markdown"]["content"]
        for _, payload in event.deliveries
        if "markdown" in payload and "keyboard" not in payload
    ]
    buttons = [
        button
        for _, payload in event.deliveries
        if "keyboard" in payload
        for row in payload["keyboard"]["content"]["rows"]
        for button in row["buttons"]
    ]
    comparison = route == "wiki" and label == "comparison"
    expected_kind = (
        BASELINE_EXPECTATIONS[route][0] if label == "main" or comparison else CASE_OUTPUTS[label]
    )
    actual_counts = len(images), len(literal), len(markdown)
    expected_counts = (len(images) or 1, 1, 0) if comparison else OUTPUT_COUNTS[expected_kind]
    assert actual_counts == expected_counts, (
        "wrong-output",
        (route, label),
        expected_kind,
        actual_counts,
        literal,
    )
    assert not qq or bool(buttons) == (label == "actions"), buttons
    language_text = literal
    if route == "translate" and lang == "en":
        # 固定输入只有一个可返回的译名字段。保留同一段中的其余内容供巡检。
        language_text = [
            re.sub(r"^(\[Serration\] => )膛线(?=$|\n)", r"\1", value, count=1) for value in literal
        ]
    if not comparison:
        check_language([*language_text, *markdown], lang, route)
    for action in reply.actions:
        check_language((action.label, action.send), lang, route)
    for button in buttons:
        check_language((button["render_data"]["label"], button["action"]["data"]), lang, route)
    pages = host.renderer.pages[start:]
    number = [
        export_page(path, trace, route, lang, label, i, artifacts)
        for i, (path, trace) in enumerate(zip(images, pages, strict=True), 1)
    ]
    return {
        "route": route,
        "lang": lang,
        "case": label,
        "input": command,
        "images": number,
        "text": literal,
        "markdown": markdown,
        "buttons": buttons,
        "title": reply.title,
        "lines": all_lines,
        "footer": reply.footer,
        "pages": pages,
        "output_kind": expected_kind,
        "reply_page_count": len(reply.pages) or 1,
        "semantics": [
            {
                "route": page.route,
                "variant": page.variant,
                "theme": page.theme,
                "tables": [table.roles for table in page.tables],
                "records": page.records,
            }
            for page in reply.semantic.pages
        ]
        if reply.semantic
        else [],
    }


EXTRA_CASES = {
    "ranges": {
        "2-pos": ("词条范围 绝路Prime 2+", "rivenranges Rubico Prime 2+"),
        "2-pos-1-neg": ("词条范围 绝路Prime 2+1-", "rivenranges Rubico Prime 2+1-"),
        "3-pos": ("词条范围 绝路Prime 3+", "rivenranges Rubico Prime 3+"),
        "text": ("词条范围 绝路Prime 3+1-", "rivenranges Rubico Prime 3+1-"),
    },
    "arbtable": {"page-2": ("仲裁表 -2", "arbtable -2")},
    "primevault": {"page-2": ("阿耶 -2", "varzia -2")},
    "acrichis": {"markdown": CASES["acrichis"]},
    "damage": {"actions": CASES["damage"]},
    **{route: {"empty": CASES[route]} for route in EMPTY_CASES},
}
LOCALE_EXTRA_LINES = {
    # 帮助的额外英文时区说明。
    "help": 1,
    "scan": -1,  # 简中另有识出的 MOD 英文名对照。
}

# 正则的捕获字段是两种语言共用的业务值。单条规则适用于双语，成对时按简中、英文选用。
BASELINE_FIELDS = {
    "help": (
        r"(-w) 纯文字 (-t) 强制图片 · (-1) 第一页 · (-r) 生成密语",
        r"(-w) plain text \| (-t) force image \| (-1) first page \| (-r) whisper text",
    ),
    "status": (r"蹲订阅 (\d+) 条", r"Subscriptions (\d+)"),
    "cetus": (
        r"夜灵平野 白天 剩余 (\d+)分(\d+)秒",
        r"Plains of Eidolon Day (\d+)m left \(\1m (\d+)s\)",
    ),
    "timers": (
        r"夜灵平野 (?:白天|夜晚) 剩余 (\d+)分钟",
        r"Plains of Eidolon (?:Day|Night) (\d+)m left",
    ),
    "bounty": (r"搜索并救援 (\d+)-(\d+)级", r"SEARCH AND RESCUE Lv (\d+)-(\d+)"),
    "sortie": (r"(Alad V) 剩余 (\d+)小时(\d+)分", r"(Alad V) (\d+)h (\d+)m left"),
    "archon": (r"第 (\d+) 阶段奖励 深红执刑官源力石", r"Stage (\d+) Reward Crimson Archon Shard"),
    "dailydeals": (
        r"锡斯特 (\d+)白金 原价(\d+) 余量(\d+)/(\d+)",
        r"Cestra (\d+) Platinum Was (\d+) Stock (\d+)/(\d+)",
    ),
    "calendar": (r"(\d+) 名炽蛇军", r"(\d+) Scaldra Troops"),
    "deeparchimedea": (r"本周 剩余 (\d+)天(\d+)小时", r"This week (\d+)d (\d+)h left"),
    "temporalarchimedea": (r"本周 剩余 (\d+)天(\d+)小时", r"This week (\d+)d (\d+)h left"),
    "steelpath": (
        r"霰弹枪裂罅 Mod（(\d+) 精华）.+?第 (\d+)/(\d+) 周 · 每周限购 (\d+)",
        r"Shotgun Riven Mod \((\d+) Essence\) Week (\d+)/(\d+) · limit (\d+) per week",
    ),
    "slivershop": (r"([\d,]+) 现金 (\d+) 碎块 (\d+)", r"([\d,]+) Credits (\d+) Slivers (\d+)"),
    "alerts": (
        r"救援 (\d+)-(\d+)级 (\d+(?:\.\d)?)万现金",
        r"Rescue Lv (\d+)-(\d+) (\d+(?:\.\d)?)K cr",
    ),
    "invasions": r"(\d+)% vs (\d+)%",
    "nightwave": (r"(\d+) 声望(?= |$)", r"(\d+) Standing(?= |$)"),
    "news": r"(www\.warframe\.com/news/devstream-197-overview)(?= |$)",
    "synthtargets": (r"共收录 (\d+) 种", r"Total (\d+) \(static library\)"),
    "construction": r"(Grineer|Corpus) (\d+)%",
    "events": r"(\d+)/(\d+) ?[（(] (\d+)% [）)]",
    "primevault": (
        r"本期 (\d+) \+ 常驻 (\d+)，共 (\d+)",
        r"(\d+) current \+ (\d+) permanent, (\d+) total",
    ),
    "clanrewards": (r"(\d+) 分 神经传感器 ×(\d+)", r"(\d+) pts Neural Sensors ×(\d+)"),
    "flashsales": (
        r"共 (\d+) 项｜长期在售 (\d+) 项｜限时 (\d+) 项",
        r"(\d+) total｜(\d+) long-running｜(\d+) limited-time",
    ),
    "incarnon": (r"第 (\d+)/(\d+) 周", r"week (\d+)/(\d+)"),
    "tenet": (r"火焰 ([\d.]+)%", r"Heat ([\d.]+)%"),
    "coda": (r"当前批次 ([AB]) 批\s*｜共 (\d+) 批", r"Current batch ([AB])\s*｜(\d+) batches"),
    "acrichis": r"(Arcane Reaper|Arcane Intention) (\d+) (?:苦栓|Pathos Clamps)",
    "natahgasa": (r"×(\d[\d,]*)", r"×(\d[\d,]*)"),
    "incursions": (r"今日侵袭 (\d+) 个节点", r"Today's incursions (\d+) nodes"),
    "wiki": (r"基础容量 (\d+)｜\s*满级 (\d+)", r"Base Drain (\d+)｜\s*Max Rank (\d+)"),
    "valence": (
        r"加成 ([\d.]+)% ｜到满值还需 (\d+) 次融合",
        r"Bonus ([\d.]+)% (1) more fusion(?!s)",
    ),
    "damage": (
        r"30 秒平均 DPS ([\d.]+)",
        r"Average DPS over 30 s ([\d.]+)",
    ),
    "scan": r"(?:容量|Capacity) (\d+)/(\d+)",
    "scandamage": (
        r"30 秒平均 DPS ([\d.]+)",
        r"Average DPS over 30 s ([\d.]+)",
    ),
    "loadoutrecommend": (r"30 秒平均 DPS ([\d,]+)", r"Average DPS over 30 s ([\d,]+)"),
    "wm": r"(\d+)p ×(\d+) (FixtureTrader)",
    "wr": r"(\d+)p (FixtureTrader)",
    "rm": r"(\d+)p (FixtureTrader)",
    "rank": r"(?:膛线|Serration) (\d+)p (\d+)p (\d+)p",
    "trend": (
        r"近 48 小时 (\d+) 笔成交｜中位 ([\d.]+)p",
        r"Last 48h (\d+) trades｜Median ([\d.]+)p",
    ),
    "xh": r"(\d+)p (?:火焰|Heat) (\d+)%",
    "disposition": (
        r"原倾向 ([\d.]+) → 已有紫卡数值 ×([\d.]+)",
        r"Old disposition ([\d.]+) → existing riven values ×([\d.]+)",
    ),
    "analysis": (
        r"([▲▼])(?:暴击|暴伤|变焦) ([+-]) ?(\d+)%",
        r"([▲▼])(?:Critical Chance|Critical Damage|Zoom) ([+-]) ?(\d+)%",
    ),
    "riventraits": (r"参考 DPS ([\d,]+) · KPM ([\d.]+)", r"Reference DPS ([\d,]+) · KPM ([\d.]+)"),
    "splice": (r"通用 · 所有武器（(\d+) 个）", r"Universal · All Weapons \((\d+)\)"),
    "parts": (r"可获取 (\d+) 把｜已入库 (\d+) 把", r"Obtainable (\d+)｜Vaulted (\d+)"),
    "ducats": r"(\d+)(?:杜| Ducats) (\d+)p ([\d.]+)",
    "drops": r"(\d+(?:\.\d+)?)%",
    "wfplan": (r"(\d+)人同开 · (\d+)轮 · (\d+)光体", r"Squad (\d+) · (\d+) rounds · (\d+) traces"),
    "checklist": (r"日常\s+(\d+)/(\d+)", r"Daily\s+(\d+)/(\d+)"),
    "today": (r"日常\s+(\d+)/(\d+)", r"Daily\s+(\d+)/(\d+)"),
    "foundry": r"(\d+)\s*/\s*(\d+)",
    "mastery": r"(Volt Prime)",
    "dun": (r"时长 (\d+) 小时", r"Duration (\d+) hour\b"),
}


def body_calls(page):
    return [call for call in page["texts"] if 186 <= call["bbox"][1] < page["size"][1] - 105]


def drawn_text(calls):
    return " ".join(" ".join(call["value"] for call in calls).split())


def assert_rendered_fact(row, fact, *, page=None):
    pages = row["pages"] if page is None else [row["pages"][page]]
    target = "".join(fact.split())
    assert any(target in "".join(drawn_text(body_calls(p)).split()) for p in pages), (
        "missing-rendered-business-fact",
        row["route"],
        row["case"],
        row["lang"],
        fact,
    )


def verify_rendered_baseline(row, fact=None):
    route, lang = row["route"], row["lang"]
    if route == "translate":
        return
    fact = fact or BASELINE_EXPECTATIONS[route][1 + (lang == "en")]
    if route == "wiki":
        assert any(fact in text for text in row["text"]), ("missing-wiki-link", lang)
        fact = i18n.L("伤害 +165%", "Damage +165%")
    elif route == "bounty":
        fact = fact.replace("｜", " ")
    elif route == "status":
        fact = fact.removeprefix("· ")
    elif route == "splice":
        fact = i18n.L("适用 步枪", "Applies to Rifle")
    elif route == "dun":
        fact = i18n.L("[钢铁] 生存", "[Steel Path] + Survival")
        if MODERN:
            # 虚空用切角框取代方括号。文字和实际边框都必须存在。
            fact = fact.replace("[", "").replace("]", "")
            assert any(item["outline"] == render.RED for item in row["pages"][0]["chips"])
    assert_rendered_fact(row, fact, page=0)
    if route == "scan":
        assert_rendered_fact(row, "84.0", page=1)


# 68103892，固定 DE 夹具和 NOW。依次为行数、章节、摘要、列表行、注释。
ZH_PLAYER_STRUCTURE = {
    "help": (64, 8, 0, 43, 13),
    "status": (7, 2, 0, 5, 0),
    "cetus": (9, 1, 1, 6, 0),
    "timers": (19, 4, 0, 13, 1),
    "bounty": (18, 1, 0, 0, 2),
    "fissures": (35, 1, 2, 30, 1),
    "sortie": (17, 2, 1, 11, 1),
    "archon": (10, 1, 2, 3, 3),
    "voidtrader": (10, 1, 3, 3, 2),
    "dailydeals": (4, 1, 1, 1, 0),
    "calendar": (45, 15, 2, 27, 1),
    "deeparchimedea": (29, 3, 1, 13, 1),
    "temporalarchimedea": (29, 3, 1, 13, 1),
    "steelpath": (34, 5, 3, 24, 2),
    "translate": (0, 0, 0, 0, 0),
    "slivershop": (34, 1, 2, 29, 1),
    "arbitration": (20, 1, 1, 15, 1),
    "arbtable": (20, 1, 1, 15, 2),
    "alerts": (5, 1, 2, 1, 0),
    "invasions": (24, 6, 1, 14, 3),
    "nightwave": (24, 2, 1, 10, 1),
    "news": (14, 1, 1, 6, 0),
    "synthtargets": (42, 1, 1, 39, 0),
    "construction": (6, 1, 1, 2, 1),
    "voidstorms": (15, 1, 2, 10, 1),
    "events": (15, 3, 1, 11, 0),
    "conclave": (17, 2, 0, 12, 1),
    "primevault": (17, 1, 3, 12, 0),
    "clanrewards": (12, 2, 0, 8, 0),
    "flashsales": (20, 1, 1, 15, 2),
    "incarnon": (9, 1, 2, 5, 1),
    "tenet": (9, 1, 1, 5, 2),
    "coda": (13, 1, 3, 7, 2),
    "acrichis": (6, 1, 1, 2, 1),
    "natahgasa": (6, 1, 1, 2, 1),
    "descendia": (25, 1, 1, 21, 2),
    "incursions": (10, 1, 1, 6, 1),
    "wiki": (5, 0, 4, 0, 1),
    "valence": (7, 0, 4, 0, 3),
    "damage": (10, 3, 0, 7, 0),
    "scan": (32, 6, 3, 20, 2),
    "scandamage": (11, 3, 0, 8, 0),
    "loadoutrecommend": (22, 4, 0, 16, 1),
    "wm": (5, 1, 1, 1, 1),
    "wr": (6, 1, 1, 1, 1),
    "rm": (6, 1, 1, 1, 1),
    "rank": (6, 1, 1, 1, 2),
    "trend": (8, 2, 2, 2, 1),
    "openrelic": (16, 2, 2, 8, 2),
    "xh": (5, 1, 1, 1, 1),
    "disposition": (3, 0, 3, 0, 0),
    "analysis": (18, 3, 1, 6, 3),
    "riventraits": (25, 6, 0, 12, 4),
    "ranges": (8, 3, 0, 0, 2),
    "splice": (27, 2, 1, 18, 4),
    "relic": (10, 1, 1, 6, 1),
    "parts": (12, 1, 1, 8, 1),
    "farm": (35, 4, 2, 20, 5),
    "ducats": (5, 1, 1, 1, 1),
    "drops": (6, 1, 0, 2, 1),
    "wfplan": (9, 2, 0, 4, 1),
    "checklist": (23, 2, 0, 16, 3),
    "today": (29, 2, 0, 24, 1),
    "foundry": (12, 1, 0, 7, 2),
    "mastery": (7, 1, 0, 4, 1),
    "dun": (9, 1, 2, 5, 1),
}
# 默认内建巡检直接调 handler，状态卡保留该入口的独立基线。
ZH_BUILTIN_STRUCTURE = {
    **ZH_PLAYER_STRUCTURE,
    "status": (9, 3, 0, 6, 0),
}


def verify_zh_structure(row, *, player, enhanced=False):
    route, lines = row["route"], row["lines"]
    expected = (ZH_PLAYER_STRUCTURE if player else ZH_BUILTIN_STRUCTURE)[route]
    if route == "wiki" and enhanced:
        # 完整 Wiki 包额外提供膛线的获取渠道，沿用增强字体验收的真实入口。
        expected = (10, 1, 5, 3, 0)
    actual = (
        len(lines),
        sum(line.startswith("◆ ") and "：" not in line for line in lines),
        sum(line.startswith("◆ ") and "：" in line for line in lines),
        sum(line.startswith("· ") for line in lines),
        sum(line.startswith("※") for line in lines),
    )
    assert actual == expected, (route, "ZH 结构变化", expected, actual)
    kind, fact, _ = BASELINE_EXPECTATIONS[route]
    if player and route == "status":
        fact = "· 蹲订阅　0 条"
    counts = len(row["images"]), len(row["text"]), len(row["markdown"])
    assert counts == OUTPUT_COUNTS[kind], (route, "ZH 输出结构变化", kind, counts)
    assert row["reply_page_count"] == (2 if route == "scan" else 1), route
    assert fact in "\n".join([row["title"], *lines, *row["text"]]), (route, fact)
    if player:
        verify_rendered_baseline(row, fact)
    if route == "translate":
        assert row["text"] == ["[膛线] => Serration"], row["text"]
    elif route == "scan":
        first, second = row["pages"]
        assert [first["title"], second["title"]] == ["配卡识别", "配卡识别 · 伤害详情"]
        for number, page in enumerate((first, second), 1):
            assert page["page_position"] == (number, 2)
            header = {call["value"] for call in page["texts"] if call["bbox"][1] < 186}
            assert {page["title"], f"{number}/2"} <= header, (page["title"], header)
        assert_rendered_fact(row, "56/60", page=0)


def ranges_payload(lines):
    return [render.parse_ranges(line) for line in lines if line.startswith("§RANGES")]


def verify_business(row):
    route, label, lang = row["route"], row["case"], row["lang"]
    blob = "\n".join([row["title"], *row["lines"], *row["text"], *row["markdown"]])
    if label == "empty":
        assert row["lines"] == [EMPTY_CASES[route][1 + (lang == "en")]], row["lines"]
        if route == "news":
            fact = row["lines"][0]
        else:
            fact = row["lines"][0].split("：" if lang == "zh" else ": ", 1)[1]
        assert_rendered_fact(row, fact)
        return
    if label == "main":
        fact = BASELINE_EXPECTATIONS[route][1 + (lang == "en")]
        assert fact in blob, ("missing-business-fact", route, fact)
        assert not re.search(r"^(?:No data|Data unavailable|暂无数据|未找到)", blob, re.M), blob
        row["business_records"] = baseline_business(row)
    if route == "translate":
        assert row["text"] == [BASELINE_EXPECTATIONS[route][1 + (lang == "en")]], row["text"]
    if route == "scan":
        assert len(row["pages"]) == 2 and all(
            any("1/2" in call["value"] or "2/2" in call["value"] for call in page["texts"])
            for page in row["pages"]
        ), row["images"]
        assert i18n.L("膛线", "Serration") in blob
    if route == "scandamage":
        assert i18n.L("卡拉克", "Karak") in blob
    if route in {"wm", "wr", "rm"}:
        assert "FixtureTrader" in blob and ("31p" if route == "wm" else "120p") in blob
    if route == "xh":
        assert "51%" in blob and "120p" in blob
    if route == "trend":
        charts = [render.parse_chart(line) for line in row["lines"] if line.startswith("§CHART")]
        assert len(charts) == 1 and charts[0]["values"] == list(range(30, 42)), charts
    if route == "analysis":
        assert "225%" in blob and "178%" in blob and "36%" in blob and "▼" in blob
    if route == "riventraits" and label == "main":
        for driver in (
            ("主要·无情", "Primary Merciless"),
            ("压制损耗", "Devouring Attrition"),
            ("非暴击命中越少", "fewer non-critical hits"),
        ):
            assert_rendered_fact(row, driver[lang == "en"])
    if route == "nightwave":
        assert i18n.L("7000 声望", "7000 Standing") in blob and "150" in blob
    if route == "dun":
        assert i18n.L("订阅成功", "Subscribed") in blob and i18n.L("钢铁", "Steel Path") in blob
        assert i18n.L("1 小时", "1 hour") in blob and "1 hours" not in blob
    if route == "fissures":
        assert i18n.L("女娲之矿", "Nu-gua Mines") in row["lines"][1]
        assert i18n.L("歼灭", "Exterminate") in row["lines"][1]
    if route == "farm":
        assert all(key in blob for key in ("G15", "D10", "C12", "K14"))
        assert i18n.L("九重天裂隙", "Void Storm Fissures") in blob
    if route == "relic" and label == "main":
        assert relic_business(row) == [
            (
                key,
                rarity,
                value,
                8 if value is not None else None,
                float(f"{value / 8:.1f}") if value is not None else None,
                None,
            )
            for key, rarity, value, _ in RELIC_REWARDS
        ]
    if route == "ranges":
        payloads = ranges_payload(row["lines"])
        assert [len(p["cols"]) for p in payloads] == [4, 4, 2], payloads
        combo = {
            "main": ("3正1负", "3 Pos 1 Neg"),
            "text": ("3正1负", "3 Pos 1 Neg"),
            "2-pos": ("2正", "2 Pos"),
            "2-pos-1-neg": ("2正1负", "2 Pos 1 Neg"),
            "3-pos": ("3正", "3 Pos"),
        }[label]
        assert payloads[0]["cols"][payloads[0]["primary"]] == i18n.L(*combo)
        numeric = [cell for p in payloads for r in p["rows"] for cell in r[1:]]
        assert "+96.2~117.6%" in numeric
        if label == "text":
            assert not row["pages"]
            assert len(
                [line for line in row["text"][0].splitlines() if line.startswith("· ")]
            ) == sum(len(p["rows"]) for p in payloads)
        else:
            (page,) = row["pages"]
            assert any(call["value"] == "+96.2~117.6%" for call in page["texts"])
            assert [len(r["cells"]) for r in page["tables"] if r["header"]] == [5, 5, 3]
    if label == "page-2":
        verify_rendered_baseline(row)
        assert (
            "2/" in blob
            if route == "primevault"
            else any(call["value"].startswith("2/") for call in row["pages"][0]["texts"])
        ), blob
    if label == "actions":
        verify_rendered_baseline(row)


def table_data(row):
    return [data for page in row["pages"] for data in page["tables"] if not data["header"]]


def relic_business(row):
    by_name = {reward_label(key): (key, rarity) for key, rarity, _, _ in RELIC_REWARDS}
    logical = [line[2:].split("　") for line in row["lines"] if line.startswith("· ")]
    drawn = [data["cells"] for data in table_data(row)]
    assert logical == drawn, ("relic-lines-and-table", row["lang"], logical, drawn)
    texts = [call["value"] for page in row["pages"] for call in page["texts"]]
    assert texts.count(i18n.L("三槽位奖励", "Three Reward Slots")) == 1
    for name in by_name:
        assert texts.count(name) == 1, (row["lang"], name, texts.count(name))
    actual = []
    for data in drawn:
        rarity, name, ducats, plat, ratio, *chance = [
            render._SEG_MARK_RE.sub("", cell) for cell in data
        ]
        key, slot = by_name[name]
        assert rarity == f"[{i18n.L(slot, formatters._RARITY_EN[slot])}]", (key, rarity)
        actual.append(
            (
                key,
                slot,
                None if ducats == "—" else int(ducats.removesuffix(i18n.L("杜", " Ducats"))),
                None if plat == "—" else int(plat.removesuffix("p")),
                None if ratio == "—" else float(ratio),
                None if not chance or chance[0] == "—" else float(chance[0].removesuffix("%")),
            )
        )
    return actual


def fissure_business(row):
    route = row["route"]
    storms = route == "voidstorms"
    by_node = {f["node"]: f for f in worldstate()["fissures"] if not storms or f["isStorm"]}
    tier_keys = {f"[{formatters.tier_cn(tier)}]": tier for tier in formatters._TIER_ORDER}
    actual = []
    for data in table_data(row):
        if storms:
            tier, node, mission = data["cells"]
            faction = tags = ""
        else:
            tier, mission, node, *tail = data["cells"]
            faction, tags = tail if len(tail) == 2 else ("", tail[0])
        f = by_node[node]
        assert tier_keys[tier] == f["tier"], data
        assert mission == formatters.fissure_mission_name(f), data
        if route in ("fissures", "openrelic"):
            assert faction == formatters._fissure_faction(f), data
        expiry = f["expiry"]
        duration = formatters.countdown(expiry)
        expected_time = (
            duration if route in ("fissures", "openrelic") else formatters._left(duration)
        )
        assert data["timer"] == expected_time, data
        marks = []
        for key, zh, en in (
            ("steel", "钢铁", "Steel Path"),
            ("storm", "九重天", "Void Storms"),
            ("endless", "无尽", "Endless"),
            ("quick", "速刷", "Quick"),
        ):
            mark = i18n.L(zh, en)
            if mark in tags:
                marks.append(key)
                tags = tags.replace(mark, "", 1)
        assert not tags.strip(), data
        if route == "fissures":
            assert ("steel" in marks) == f["isHard"] and ("storm" in marks) == f["isStorm"], data
        actual.append((f["nodeKey"], f["tier"], f["missionKey"], tuple(marks), expiry))
    return actual


def conclave_business(row):
    periods = {
        i18n.L("每日挑战", "Daily Challenges"): "daily",
        i18n.L("每周挑战", "Weekly Challenges"): "weekly",
    }
    by_label = {}
    for challenge in RAW["PVPChallengeInstances"]:
        ref = challenge["challengeTypeRefID"]
        period = "weekly" if "WEEKLY" in challenge["Category"] else "daily"
        mode = challenge["PVPMode"]
        text, _ = de_worldstate.language_text(ref)
        assert text, ref
        label = text if i18n.is_en() else de_worldstate.conclave_text(text)
        key = period, f"{de_worldstate.pvp_mode_name(mode)} {label}"
        assert key not in by_label, key
        count = next(
            param["v"] for param in challenge["params"] if param["n"] == "ScriptParamValue"
        )
        by_label[key] = (challenge["_id"]["$oid"], ref, period, mode, count)

    actual = []
    period = None
    (page,) = row["pages"]
    for _, calls in groupby(body_calls(page), key=lambda call: call["xy"][1]):
        line = drawn_text(calls)
        if line in periods:
            period = periods[line]
        elif line == i18n.L("模式 挑战", "Mode Challenge"):
            continue
        elif line.startswith(i18n.L("声望：", "Standing:")):
            break
        else:
            label, _, value = line.partition(" ×")
            key = period, label
            assert key in by_label, ("conclave-period-mode-challenge", row["lang"], key)
            challenge_id, ref, _, mode, expected_count = by_label[key]
            count = int(value) if value else 0
            assert count == expected_count, (
                "conclave-count",
                row["lang"],
                ref,
                expected_count,
                count,
            )
            actual.append((challenge_id, ref, period, mode, count))
    assert sorted(actual) == sorted(by_label.values()), ("conclave-coverage", row["lang"], actual)
    return sorted(actual)


def descendia_business(row):
    codes = "|".join(re.escape(code.removeprefix("NC_")) for code, _, _ in DESCENT_GOALS)
    internal_code = re.compile(rf"\b(?:NC_)?(?:{codes})\b")
    (page,) = row["pages"]
    page_lines = [
        drawn_text(calls) for _, calls in groupby(page["texts"], key=lambda c: c["xy"][1])
    ]
    for source, lines in (
        ("reply", [row["title"], *row["lines"], row["footer"]]),
        ("PNG", page_lines),
    ):
        leaks = [line for line in lines if internal_code.search(line)]
        assert not leaks, ("descendia-internal-code", row["lang"], source, leaks)

    floors = [line[2:].split("　") for line in row["lines"] if line.startswith("· ")]
    drawn_floors = [line for line in page_lines if line.startswith(i18n.L("炼狱 [", "Floor ["))]
    result = []
    for index, ((code, key, en), cells, drawn) in enumerate(
        zip(DESCENT_GOALS, floors, drawn_floors, strict=True), 1
    ):
        full_key = f"/Lotus/Language/{key}"
        assert de_worldstate.descent_goal_official(code)[0] == full_key, code
        expected = en if i18n.is_en() else de_worldstate.language_text_zh(full_key)
        assert expected and cells[0].endswith(f"[{index}]"), cells
        assert cells[1 if index in (7, 14, 21) else 2] == expected, cells
        assert drawn.startswith(i18n.L(f"炼狱 [{index}] ", f"Floor [{index}] ")), drawn
        assert " ".join(expected.split()) in drawn, ("descendia-drawn-floor", index, drawn)
        result.append((index, code, full_key))
        if code in de_worldstate.DESCENT_GOAL_CAVEAT:
            note = i18n.L(
                f"待实机确认：第 {index} 层：{expected}",
                f"pending in-game confirmation: Floor {index}: {expected}",
            )
            assert row["lines"][-1].endswith(note), row["lines"][-1]
            assert_rendered_fact(row, note)
    assert not any(
        i18n.L("官方无简中", "English names unavailable") in line for line in row["lines"]
    ), row["lines"]
    return result


def baseline_business(row):
    verify_rendered_baseline(row)
    route, lang = row["route"], row["lang"]
    if route == "conclave":
        return conclave_business(row)
    if route == "translate":
        (text,) = row["text"]
        match = re.fullmatch(r"\[(.+)\] => (.+)", text)
        assert match, ("translate-pair", lang, text)
        return sorted(match.groups())
    if route in BASELINE_FIELDS:
        rule = BASELINE_FIELDS[route]
        pattern = rule[lang == "en"] if isinstance(rule, tuple) else rule
        records = re.findall(pattern, drawn_text(body_calls(row["pages"][0])))
        assert records, ("missing-rendered-business-fact", route, lang, pattern)
        if route == "alerts":
            scale = 1000 if lang == "en" else 10000
            return [(low, high, str(round(float(value) * scale))) for low, high, value in records]
        return records
    records = business_records(row)
    assert records, ("missing-baseline-business-rule-or-records", route, lang)
    return records


def business_records(row):
    """把卡上实际出现的字段回读为固定输入的稳定 ID 与业务值。"""
    route = row["route"]
    if route in {"fissures", "openrelic", "voidstorms"}:
        return fissure_business(row)
    if route == "farm":
        fissures = fissure_business(row)
        drops = []
        for line in row["lines"]:
            if line.startswith("· ") and (
                match := re.search(r"(?:Rot |^|　)([A-C])(?:轮)? ([\d.]+)%$", line)
            ):
                relic, _, spot, _ = line[2:].split("　")
                drops.append(
                    (
                        formatters.relic_en_key(relic),
                        spot.split(" · ")[1],
                        match[1],
                        float(match[2]),
                    )
                )
        assert len(drops) == 4 and len(fissures) == 12, (drops, fissures)
        return {"drop_locations": drops, "fissures": fissures}
    if route == "relic":
        return relic_business(row)
    if route == "voidtrader":
        shop = worldstate()["voidTrader"]
        by_name = {item["item"]: item for item in shop["inventory"]}
        expiry = shop["expiry"]
        assert row["lines"][1].endswith(formatters._left(formatters.countdown(expiry))), row[
            "lines"
        ][1]
        records = []
        for data in table_data(row):
            for index in range(0, len(data["cells"]), 3):
                name, ducats, credits = data["cells"][index : index + 3]
                if not name:
                    continue
                item = by_name[name]
                assert credits == formatters._baro_cash(item["credits"]), data
                value = int(ducats.removesuffix(i18n.L("杜", " Ducats")))
                assert value == item["ducats"], data
                records.append((item["language_key"], value, item["credits"], expiry))
        assert [record[0] for record in records] == list(BARO_KEYS), records
        return records
    if route in {"arbitration", "arbtable"}:
        by_node = {de_worldstate._node_name("SolNode94"): "SolNode94"}
        records = []
        for data in table_data(row):
            clock_label, node, *fields = data["cells"]
            if route == "arbtable":
                planet, *fields = fields
                node += i18n.L(f"（{planet}）", f" ({planet})")
            mission, faction, rating = fields
            assert (mission, faction) == (i18n.L("生存", "Survival"), "Infested"), data
            clock_label = re.sub(r"(\d+)月(\d+)日", r"\1/\2", clock_label)
            pattern = "%b %d %H:%M" if i18n.is_en() else "%m/%d %H:%M"
            # datetime 的当前日期已冻结。用显示区 UTC+08:00 还原每场的真实开始时间。
            start = datetime.strptime(clock_label, pattern).replace(
                year=NOW.year, tzinfo=timezone(timedelta(hours=8))
            )
            records.append((by_node[node], start.astimezone(timezone.utc).isoformat(), rating))
        return records
    if route == "ranges" and row["case"] != "long-label":
        by_label = {}
        for sid in RIVEN_STAT_ZH:
            by_label.setdefault(formatters._stat_name(sid, "rifle"), sid)
        return [
            (
                payload["spans"],
                payload["primary"],
                [
                    (
                        by_label[render._SEG_MARK_RE.sub("", name).removesuffix("?")],
                        name.endswith("?⟦/n⟧"),
                        *values,
                    )
                    for name, *values in payload["rows"]
                ],
            )
            for payload in ranges_payload(row["lines"])
        ]
    if route == "descendia":
        return descendia_business(row)
    return None


def compare_locales(report):
    pairs = {(row["route"], row["case"], row["lang"]): row for row in report}
    for (route, label, lang), zh in pairs.items():
        if lang != "zh" or (route, label, "en") not in pairs:
            continue
        en = pairs[route, label, "en"]
        assert (len(zh["images"]), bool(zh["text"]), bool(zh["markdown"]), len(zh["buttons"])) == (
            len(en["images"]),
            bool(en["text"]),
            bool(en["markdown"]),
            len(en["buttons"]),
        ), (route, label)
        if label in {"main", "page-2"}:
            assert len(en["lines"]) - len(zh["lines"]) == LOCALE_EXTRA_LINES.get(route, 0), (
                route,
                len(zh["lines"]),
                len(en["lines"]),
            )
        extract = baseline_business if label == "main" else business_records
        with i18n.use_lang("zh"):
            zh_data = extract(zh)
        with i18n.use_lang("en"):
            en_data = extract(en)
        assert zh_data == en_data, ("ordered-business-records", route, label, zh_data, en_data)
        if zh_data is not None:
            zh["business_records"] = zh_data
            en["business_records"] = en_data


def direct_card(renderer, route, lang, label, title, lines, artifacts):
    path = renderer.render(title, lines)
    trace = renderer.pages[-1]
    return {
        "route": route,
        "lang": lang,
        "case": label,
        "title": title,
        "lines": lines,
        "images": [export_page(path, trace, route, lang, label, 1, artifacts)],
        "pages": [trace],
        "text": [],
        "markdown": [],
        "buttons": [],
    }


def pressure_cases(renderer, lang, report, artifacts):
    slots = [
        {"rarity": rarity, "name": reward_label(key), "chance": chance}
        for key, rarity, _, chance in RELIC_REWARDS
    ]
    prices = price_map()
    barrel = slots[-1]["name"]
    prices[re.sub(r"\s+", "", barrel).casefold()] = {"ducats": 0}
    title, lines = formatters.fmt_relic_rewards("Meso A1", slots, prices)
    relic = direct_card(renderer, "relic", lang, "relic-edge", title, lines, artifacts)
    table = relic["pages"][0]["tables"]
    assert len(table) == 7 and all(len(row["cells"]) == 6 for row in table)
    assert table[-1]["cells"][2] == i18n.L("0杜", "0 Ducats")
    assert table[3]["cells"][-1] == "—"
    assert [(item[0], item[-1]) for item in relic_business(relic)] == [
        (key, chance) for key, _, _, chance in RELIC_REWARDS
    ]
    report.append(relic)

    if lang == "en":
        assert set(de_worldstate._load("mission_types_en.json").values()) <= set(
            render.MISSION_TYPE_WORDS_EN
        )
        name = "Weak Point Critical Chance"
        font = renderer.fonts.get("regular", render.FS_BODY)
        width = render._inline_width(render._measure_draw(), font, name) / render.SS
        assert renderer._wrap(name + "　⟦h⟧⟦/h⟧", font, width, strict=True) == [name]
        words = [
            "· Gas City",
            "· A New Threat",
            "· 100  Ducats",
            "· Shrine Defense",
        ]
        report.append(
            direct_card(
                renderer, "token-colors", lang, "words", "Semantic colors", words, artifacts
            )
        )

        data = next(
            row
            for row in report
            if row["route"] == "ranges" and row["lang"] == lang and row["case"] == "main"
        )
        text = []
        for line in data["lines"]:
            text.append(
                line.replace(
                    "Magazine Reload While Holstered", "Magazine Reloaded/s when Holstered"
                ).replace("Weak Point Critical Chance", "Weak Point Critical Chance⟦h⟧⟦/h⟧")
            )
        long = direct_card(renderer, "ranges", lang, "long-label", data["title"], text, artifacts)
        (page,) = long["pages"]
        assert any(call["value"] == "+96.2~117.6%" for call in page["texts"])
        names = [
            row for row in page["tables"] if "Magazine Reloaded/s when Holstered" in row["cells"][0]
        ]
        assert names and all(len(row["lines"][0]) > 1 for row in names)
        report.append(long)


def verify_community(host):
    value = "Nu-gua Mines (Neptune Proxima)"
    data = {
        "timestamp": NOW.isoformat(),
        "fissures": [
            {"node": value, "missionType": "Extermination", "isStorm": True, "expiry": EXPIRY},
            {"node": value, "missionTypeKey": "MT_SURVIVAL", "isStorm": True, "expiry": EXPIRY},
        ],
    }
    bundle, _ = host.client._convert_community_ws(data, True, STAMP)
    first, second = bundle["fissures"]
    assert first["nodeKey"] == second["nodeKey"] == "CrewBattleNode516"
    assert first["missionKey"] == bundle["voidStorms"][0]["missionKey"] == "Exterminate"
    assert second["missionKey"] == "Survival"
    assert parse_fissure_filter("歼灭").match(first) and not parse_fissure_filter("歼灭").match(
        second
    )


async def review_openrelic(host):
    expected = ["SolNode132", "SolNode137", "CrewBattleNode501", "CrewBattleNode534"]
    observed = {}
    for lang, command, quick in (
        ("zh", "开核桃 前纪 速刷", "速刷"),
        ("en", "openrelic meso quick", "Quick"),
    ):
        with i18n.use_lang(lang):
            data = de_worldstate.parse_worldstate(RAW, STAMP * 1000)["fissures"]
            by_name = {f["node"]: f for f in data}
            with patch.object(host.client, "fissures", AsyncMock(return_value=data)):
                reply = await host._build_routes()["openrelic"](parse(command), None, "pc")
            observed[lang] = [
                {
                    "node": by_name[cells[2]]["nodeKey"],
                    "quick": quick in cells[4].split(),
                    "expiry": by_name[cells[2]]["expiry"],
                }
                for line in reply.lines
                if line.startswith("· ")
                for cells in [line.split("　")]
            ]
            legacy = [{key: value for key, value in f.items() if key != "missionKey"} for f in data]
            with patch.object(host.client, "fissures", AsyncMock(return_value=legacy)):
                legacy_reply = await host._build_routes()["openrelic"](parse(command), None, "pc")
            assert legacy_reply.lines == reply.lines, (lang, legacy_reply.lines, reply.lines)
    assert observed["zh"] == observed["en"], observed
    assert [item["node"] for item in observed["en"]] == expected, observed
    assert all(item["quick"] for item in observed["en"]), observed
    return observed


async def review_community(host):
    rows = [
        {"node": "Yuvarium (Lua)", "missionKey": "Survival", "missionType": "Survival"},
        {"node": "Nu-gua Mines", "missionTypeKey": "MT_RAILJACK", "isStorm": True},
        {"node": "Nu-gua Mines", "isStorm": True},
        {
            "node": "Nu-gua Mines",
            "missionTypeKey": "MT_RAILJACK",
            "missionType": "Extermination",
            "isStorm": True,
        },
        {
            "node": "Nu-gua Mines",
            "missionTypeKey": "MT_RAILJACK",
            "missionType": "Survival",
            "isStorm": True,
        },
    ]
    payload = dict(
        timestamp=NOW.isoformat(),
        fissures=[dict(row, tier="Meso", expiry=EXPIRY) for row in rows],
    )
    for lang, survival, extermination in (
        ("zh", "生存", "歼灭"),
        ("en", "Survival", "Exterminate"),
    ):
        with i18n.use_lang(lang):
            bundle, _ = host.client._convert_community_ws(payload, True, STAMP)
            result = bundle["fissures"]
            assert [(row["nodeKey"], row["missionKey"], row["missionType"]) for row in result] == [
                ("SolNode309", "Survival", survival),
                ("CrewBattleNode516", "Exterminate", extermination),
                ("CrewBattleNode516", "Exterminate", extermination),
                ("CrewBattleNode516", "Exterminate", extermination),
                ("CrewBattleNode516", "Survival", survival),
            ], result
            with patch.object(host.client, "fissures", AsyncMock(return_value=result)):
                for query, count, names in (
                    (survival, 2, ("SolNode309", "CrewBattleNode516")),
                    (extermination, 3, ("CrewBattleNode516",) * 3),
                ):
                    reply = await host._build_routes()["fissures"](
                        parse(f"{i18n.L('裂隙', 'fissures')} {query}"), None, "pc"
                    )
                    cells = [line.split("　") for line in reply.lines if line.startswith("· ")]
                    assert len(cells) == count, (query, cells)
                    assert [row[1] for row in cells] == [query] * count, cells
                    assert [row[2] for row in cells] == [
                        de_worldstate._node_name(key) for key in names
                    ], cells
                reply = await host._build_routes()["openrelic"](
                    parse(i18n.L("开核桃 无尽", "openrelic endless")), None, "pc"
                )
            assert len([line for line in reply.lines if line.startswith("· ")]) == 2, reply.lines


async def review_false_success(host):
    rejected = {}

    async def expect_rejection(route, lang, name, cause):
        try:
            row = await replay(host, route, CASES[route][lang == "en"], lang, None)
            verify_business(row)
        except AssertionError as exc:
            assert cause in str(exc), (route, cause, str(exc))
            rejected[name] = cause

    for lang in ("zh", "en"):
        with i18n.use_lang(lang):
            for route, (method, _, _) in EMPTY_CASES.items():
                with patch.object(host.client, method, AsyncMock(return_value=[])):
                    await expect_rejection(
                        route, lang, f"{lang}/empty/{route}", "missing-business-fact"
                    )
    with i18n.use_lang("en"):
        routes = host._build_routes()
        for route, reply, tag in (
            ("alerts", Reply(raw_text="placeholder"), "wrong-output"),
            ("translate", Reply(raw_text="[Serration] => 膛线\n额外中文注脚"), "extra-Chinese"),
        ):
            with patch.object(
                host,
                "_build_routes",
                return_value=dict(routes, **{route: AsyncMock(return_value=reply)}),
            ):
                await expect_rejection(route, "en", tag, tag)
    assert set(rejected) == {
        *(f"{lang}/empty/{route}" for lang in ("zh", "en") for route in EMPTY_CASES),
        "wrong-output",
        "extra-Chinese",
    }, rejected
    return rejected


async def review_empty_render(host):
    """逻辑回复保留正常正文，渲染入口只丢弃英文正文。"""
    render_card = host.renderer.render

    def without_body(title, lines, footer=""):
        assert lines, title
        return render_card(title, [], footer)

    rejected = {}
    for route, (method, _, _) in EMPTY_CASES.items():
        zh_command, en_command = CASES[route]
        key = FIXTURE_METHODS[method]
        with (
            i18n.use_lang("zh"),
            patch.object(host.client, method, AsyncMock(return_value=worldstate()[key])),
        ):
            zh = await replay(host, route, zh_command, "zh", None)
        with (
            i18n.use_lang("en"),
            patch.object(host.client, method, AsyncMock(return_value=worldstate()[key])),
            patch.object(host.renderer, "render", side_effect=without_body),
        ):
            en = await replay(host, route, en_command, "en", None)
            fact = BASELINE_EXPECTATIONS[route][2]
            assert fact in "\n".join(en["lines"]), (route, en["lines"])
            assert not any(body_calls(page) for page in en["pages"]), route
            for check in (lambda: verify_business(en), lambda: compare_locales([zh, en])):
                try:
                    check()
                except AssertionError as exc:
                    assert "missing-rendered-business-fact" in str(exc), (route, exc)
                    rejected.setdefault(route, []).append(str(exc))
    assert all(len(rejected.get(route, [])) == 2 for route in EMPTY_CASES), (
        "空图未被两道门禁拦截",
        rejected,
    )
    return rejected


async def review_conclave_count(host):
    routes = host._build_routes()

    async def wrong_count(*args):
        reply = await routes["conclave"](*args)
        original = "Win a timed match ×6"
        assert sum(original in line for line in reply.lines) == 1, reply.lines
        reply.lines = [line.replace(original, "Win a timed match ×99") for line in reply.lines]
        return reply

    with (
        i18n.use_lang("zh"),
        patch.object(
            host.client, "conclave", AsyncMock(return_value=worldstate()["conclaveChallenges"])
        ),
    ):
        zh = await replay(host, "conclave", CASES["conclave"][0], "zh", None)
    with (
        i18n.use_lang("en"),
        patch.object(
            host.client, "conclave", AsyncMock(return_value=worldstate()["conclaveChallenges"])
        ),
        patch.object(host, "_build_routes", return_value=dict(routes, conclave=wrong_count)),
    ):
        en = await replay(host, "conclave", CASES["conclave"][1], "en", None)
    assert any("×99" in call["value"] for p in en["pages"] for call in p["texts"])
    try:
        compare_locales([zh, en])
    except AssertionError as exc:
        assert "conclave-count" in str(exc), exc
        return str(exc)
    raise AssertionError("武形秘仪英文每周限时比赛画出 ×99 后，对拍仍然通过")


async def review_baro(host):
    observed = {}
    for lang in ("zh", "en"):
        with i18n.use_lang(lang):
            with patch.object(
                host.client, "void_trader", AsyncMock(return_value=worldstate()["voidTrader"])
            ):
                row = await replay(
                    host, "voidtrader", CASES["voidtrader"][lang == "en"], lang, None
                )
            observed[lang] = [
                cells[i]
                for line in row["lines"]
                if line.startswith("· ") and "　" in line
                for cells in [line[2:].split("　")]
                for i in range(0, len(cells), 3)
            ]
            expected = [
                de_worldstate.language_text_zh(f"/Lotus/Language/{key}") for key in BARO_KEYS
            ]
            assert observed[lang] == expected, (observed, expected)


async def review_order(host):
    pair = []
    for lang in ("zh", "en"):
        with i18n.use_lang(lang):
            pair.append(await replay(host, "relic", CASES["relic"][lang == "en"], lang, None))
    logical_only = copy.deepcopy(pair[1])
    lines = logical_only["lines"]
    indexes = [i for i, line in enumerate(lines) if line.startswith("· ")]
    first, last = indexes[0], indexes[-1]
    lines[first], lines[last] = lines[last], lines[first]
    try:
        compare_locales([pair[0], logical_only])
    except AssertionError as exc:
        assert "relic-lines-and-table" in str(exc), str(exc)
    else:
        raise AssertionError("交换英文遗物正文首尾奖励后，对拍仍然通过")
    tables = logical_only["pages"][0]["tables"]
    tables[1], tables[-1] = tables[-1], tables[1]
    try:
        compare_locales([pair[0], logical_only])
    except AssertionError as exc:
        assert "ordered-business-records" in str(exc), str(exc)
        return ["relic-lines-and-table", "ordered-business-records"]
    raise AssertionError("交换英文遗物首尾奖励后，对拍仍然通过")


async def review_descendia(host):
    observed = {}
    for lang, command in zip(("zh", "en"), CASES["descendia"], strict=True):
        with i18n.use_lang(lang):
            data = worldstate()["descendia"]
            with patch.object(host.client, "descendia", AsyncMock(return_value=data)):
                row = await replay(host, "descendia", command, lang, None)
            floors = descendia_business(row)
            missing = "FixtureMissingGoal"
            fallback = i18n.L("Fixture Missing Goal", missing)
            assert formatters.descent_goal_label(missing) == (fallback, False)
            data["challenges"][0]["code"] = missing
            with patch.object(host.client, "descendia", AsyncMock(return_value=data)):
                row = await replay(host, "descendia", command, lang, None)
            note = i18n.L(
                f"官方无简中、保留内部代码：{missing}",
                f"English names unavailable for the following codes: {missing}",
            )
            assert any(line.endswith(fallback) and line.startswith("· ") for line in row["lines"])
            assert f"※ {note}" in row["lines"], row["lines"]
            assert_rendered_fact(row, note)
            observed[lang] = {"official_floors": len(floors), "missing_key_fallback": fallback}
    return observed


def review_ranges_line():
    return "§RANGES" + json.dumps({"cols": ["Value"], "rows": [["A", "9" * 102], ["B", "1"]]})


def review_row_budget():
    observed = {}
    for plain_rows in (88, 89):
        lines, blocks = render._card_table_blocks(
            ["body"] * plain_rows + [review_ranges_line()], limited=True
        )
        observed[plain_rows] = len(lines)
        assert len(lines) <= render.MAX_BODY_LINES == 90, len(lines)
        if blocks:
            assert len(blocks[0][2]) == 2 and blocks[0][2][0][-1] is True, blocks
    assert observed == {88: 90, 89: 89}, observed
    return observed


def review_wide_cell(renderer, artifacts):
    path = renderer.render("Widths", [review_ranges_line()])
    trace = renderer.pages[-1]
    if artifacts:
        dest = artifacts / "diagnostics" / "wide-ranges.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    Path(path).unlink()
    right = max(call["bbox"][2] for t in trace["tables"] for call in t["drawn"])
    assert right < trace["size"][0] <= 1500, (right, trace["size"])
    assert any(call["value"].endswith("…") for call in trace["texts"]), trace["texts"]
    return {"canvas": trace["size"], "right_edge": right}


def review_colors(renderer):
    with i18n.use_lang("en"):
        time_table = [
            "　Time　Node　Planet　Type　Faction　Rating",
            "· 00:00　Apollodorus　Mercury　Survival　Grineer　A 733",
        ]
        shop_table = [
            "　Item　Ducats　Credits　Item　Ducats　Credits",
            "· Archon Continuity　300 Ducats　120k Credits　Archon Stretch　325 Ducats　120k Credits",
            "· Heat Survival　350 Ducats　120k Credits",
        ]
        actual = {}
        for title, lines in (("Arbitration Timetable", time_table), ("Void Trader", shop_table)):
            path = renderer.render(title, lines)
            trace = renderer.pages[-1]
            for row in [*trace["tables"], *trace.get("legacy_grids", ())]:
                if not (row.get("header") or row.get("head")):
                    actual.update((call["value"], call["color"]) for call in row["drawn"])
            Path(path).unlink()
        assert (
            (actual.get("A") == render.GREEN or actual.get("A 733") == render.GREEN)
            and actual.get("Grineer") == render.FACTION_COLOR
            and all(
                actual.get(name) == render.INK
                for name in ("Archon Continuity", "Archon Stretch", "Heat Survival")
            )
        ), actual
        return actual


def review_negative_stats(host):
    for command in ("rivenanalysis", "loadoutrecommend"):
        for stat in ("-Heat36", "-Heat36.5", "-Zoom36", "-Zoom36.5"):
            parsed = parse(f"{command} Rubico Prime {stat}")
            assert stat in parsed.content and not parsed.unknown_modifiers, (command, stat, parsed)
            name, value = re.fullmatch(r"-(Heat|Zoom)([\d.]+)", stat).groups()
            assert host._riven_text_input(parsed).negative == [
                ("heat_damage" if name == "Heat" else "zoom", float(value))
            ], (command, stat)
        assert parse(f"{command} Rubico Prime -unknown36").unknown_modifiers == ["-unknown36"]
        assert parse(f"{command} Rubico Prime -2").page == 2


async def review_ducats():
    client = api_client.WarframeClient(flare_enabled=False)
    observed = {}
    try:
        items = [
            {"id": "unknown", "zh": "缺值", "en": "Missing value"},
            {"id": "zero", "zh": "零值", "en": "Explicit zero", "ducats": 45},
            {"id": "item-zero", "zh": "物品零值", "en": "Item zero", "ducats": 0},
            {"id": "known", "zh": "已知", "en": "Known value", "ducats": 45},
        ]
        offers = [
            dict(item=it["id"], wa_price=8, **({"ducats": 0} if it["id"] == "zero" else {}))
            for it in items
        ]
        for lang in ("zh", "en"):
            with (
                i18n.use_lang(lang),
                patch.object(
                    client,
                    "_fetch_json",
                    AsyncMock(return_value={"payload": {"previous_hour": offers}}),
                ),
                patch.object(client, "wm_items", AsyncMock(return_value=items)),
            ):
                prices = await client.ducats_price_map()
                assert [p["ducats"] for p in prices.values()] == [None, 0, 0, 45], prices
                slots = [{"name": it[lang], "rarity": "常见"} for it in items]
                _, lines = formatters.fmt_relic_rewards("Meso A1", slots, prices)
                amounts = [
                    render._SEG_MARK_RE.sub("", line.split("　")[2])
                    for line in lines
                    if line.startswith("· ")
                ]
                assert amounts == [
                    "—",
                    *([i18n.L("0杜", "0 Ducats")] * 2),
                    i18n.L("45杜", "45 Ducats"),
                ], (prices, amounts)
                observed[lang] = amounts
    finally:
        await client._http.aclose()
    return observed


async def review_regressions(host, failures, artifacts):
    async def run(check):
        value = check()
        return await value if asyncio.iscoroutine(value) else value

    evidence = {}
    for label, check in (
        ("P1-1/openrelic", lambda: review_openrelic(host)),
        ("P1-2/community", lambda: review_community(host)),
        ("P1-3/false-success", lambda: review_false_success(host)),
        ("P1-3/empty-render", lambda: review_empty_render(host)),
        ("P1-4/official-baro", lambda: review_baro(host)),
        ("P1-4/relic-order", lambda: review_order(host)),
        ("P1-4/conclave-count", lambda: review_conclave_count(host)),
        ("P1-5/descendia", lambda: review_descendia(host)),
        ("B1/row-budget", review_row_budget),
        ("B1/wide-cell", lambda: review_wide_cell(host.renderer, artifacts)),
        ("B2/column-colors", lambda: review_colors(host.renderer)),
        ("B3/negative-stat", lambda: review_negative_stats(host)),
        ("B3/ducats", review_ducats),
    ):
        try:
            detail = await run(check)
            evidence[label] = detail
            print(f"[PASS] {label} {detail or ''}", flush=True)
        except Exception as exc:
            failures.append(
                {"route": label, "cause": str(exc), "traceback": traceback.format_exc()}
            )
            print(f"[FAIL] {label} {type(exc).__name__}: {exc}", flush=True)
    if artifacts:
        (artifacts / "rework-evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def write_report(output, report, failures):
    baseline = [row for row in report if row["case"] == "main"]
    summary = {
        "baseline": dict(Counter(row["lang"] for row in baseline)),
        "png_pages": sum(len(row["images"]) for row in report),
        "plain_cases": sum(bool(row["text"]) and not row["images"] for row in report),
        "markdown_cases": sum(bool(row["markdown"]) for row in report),
        "button_cases": sum(bool(row["buttons"]) for row in report),
        "failures": len(failures),
        "skips": 0,
        "visible_missing": sum(len(p["missing"]) for row in report for p in row["pages"]),
    }
    (output / "report.json").write_text(
        json.dumps(
            {"summary": summary, "cases": report, "failures": failures},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    manifest = ["route\tlocale\tcase\tpage\toutput"]
    for row in report:
        for i, file in enumerate(row["images"], 1):
            manifest.append(f"{row['route']}\t{row['lang']}\t{row['case']}\t{i}\t{file}")
        if not row["images"]:
            kind = "Markdown" if row["markdown"] else "Plain"
            manifest.append(f"{row['route']}\t{row['lang']}\t{row['case']}\t1\t{kind}")
    (output / "manifest.tsv").write_text("\n".join(manifest) + "\n", encoding="utf-8")


def comparison_samples():
    translated = drops.load()["zh2en"]
    part = next(name for name, key in translated.items() if key.casefold() == "athodai blueprint")
    return {
        "excalibur": ("Excalibur", "Excalibur"),
        "torid": ("托里德", "Torid"),
        "serration": ("膛线", "Serration"),
        "primary-merciless": ("主要·无情", "Primary Merciless"),
        "argon-crystal": ("氩结晶", "Argon Crystal"),
        "lith-b12": ("古纪 B12 遗物", "Lith B12 Relic"),
        "athodai-blueprint": (part, "Athodai Blueprint"),
        "arbitration": ("仲裁", "Arbitration"),
    }


async def compare_images(directory, asset_dir, root):
    records = []
    root.mkdir()
    samples = comparison_samples()
    states = {"A": (), "font": (PACKS[0],), "wiki": (PACKS[1],), "B": PACKS}
    for state, active in states.items():
        work = root / state
        work.mkdir(parents=True)
        renderer = AuditRenderer(work / "cards", True)
        host = AuditHost(work, renderer)
        try:
            for pack_id in active:
                await import_pack(host.asset_packs, asset_dir, pack_id)
            for locale in ("zh", "en"):
                with i18n.use_lang(locale):
                    for sample, names in samples.items():
                        command = "wiki " + names[locale == "en"]
                        dest = directory / sample / locale / state
                        row = await replay(host, "wiki", command, locale, dest, label="comparison")
                        renderer.assert_fonts(PACKS[0] in active)
                        with wiki_intro.use_view(wiki_intro.load_view(host.asset_packs)):
                            kind = (
                                "full" if wiki_intro.intro(names[locale == "en"]) else "structured"
                            )
                        for number, trace in enumerate(row["pages"], 1):
                            original = dest / trace["file"]
                            png = dest / f"{number:02}.png"
                            original.replace(png)
                            records.append(
                                {
                                    "sample": sample,
                                    "locale": locale,
                                    "state": state,
                                    "command": command,
                                    "regular": json.dumps(
                                        trace["fonts"]["regular"], ensure_ascii=False
                                    ),
                                    "bold": json.dumps(trace["fonts"]["bold"], ensure_ascii=False),
                                    "wiki": kind,
                                    "link": row["text"][0].replace("\n", " "),
                                    "page": number,
                                    "pages": len(row["pages"]),
                                    "png": str(png.relative_to(directory)),
                                    "width": trace["size"][0],
                                    "height": trace["size"][1],
                                    "sha256": digest(png.read_bytes()),
                                    "missing": json.dumps(trace["missing"], ensure_ascii=False),
                                }
                            )
        finally:
            await host.damage_engine.close()
            await host.asset_packs.close()
            await host.client._http.aclose()
    for sample in samples:
        for locale in ("zh", "en"):
            folder = directory / sample / locale
            columns = []
            for state in states:
                pages = []
                for path in sorted((folder / state).glob("*.png")):
                    with render.Image.open(path) as src:
                        copy = src.convert("RGB")
                        copy.thumbnail((540, 1700), render.Image.Resampling.LANCZOS)
                        pages.append(copy)
                columns.append(pages)
            width = max(im.width for pages in columns for im in pages)
            height = max(sum(im.height + 8 for im in pages) for pages in columns)
            sheet = render.Image.new("RGB", (width * 2 + 36, (height + 34) * 2 + 12), (27, 30, 35))
            draw = render.ImageDraw.Draw(sheet)
            for n, (state, pages) in enumerate(zip(states, columns, strict=True)):
                x, y = (n % 2) * (width + 12) + 12, (n // 2) * (height + 34) + 12
                labels = {
                    "A": "Regular / Summary",
                    "font": "Enhanced / Summary",
                    "wiki": "Regular / Wiki",
                    "B": "Enhanced / Wiki",
                }
                draw.text((x, y), labels[state], fill=(235, 230, 210))
                y += 22
                for page in pages:
                    sheet.paste(page, (x, y))
                    y += page.height + 8
            sheet.save(folder / "contact.png")
    with (directory / "manifest.tsv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(records)
    missing = [row for row in records if row["missing"] != "[]"]
    assert not missing, [(row["sample"], row["state"], row["missing"]) for row in missing]


async def verify_asset_requests(asset_dir, root, output):
    import httpx

    root.mkdir()
    attempted = []
    transports = []
    entered, release = asyncio.Event(), asyncio.Event()
    clock_value = 0.0
    recovered = False

    class ArchiveStream(httpx.AsyncByteStream):
        def __init__(self, path):
            self.path = path

        async def __aiter__(self):
            with self.path.open("rb") as file:
                while block := file.read(asset_packs.BLOCK):
                    yield block

    async def request(req):
        attempted.append(str(req.url))
        entered.set()
        await release.wait()
        if not recovered:
            return httpx.Response(404)
        return httpx.Response(200, stream=ArchiveStream(asset_dir / req.url.path.split("/")[-1]))

    def transport(private):
        transports.append(private)
        return httpx.MockTransport(request)

    renderer = AuditRenderer(root / "cards", True)
    host = AuditHost(root, renderer)
    manager = host.asset_packs
    manager.transport = transport
    manager.clock = lambda: clock_value
    receipts = {}

    async def seed_render():
        return await replay(host, "wiki", "wiki 膛线", "zh", None)

    async def installed_jobs():
        jobs = [task for _, task in manager._jobs.values()]
        return await asyncio.gather(*jobs)

    try:
        with i18n.use_lang("zh"):
            await seed_render()
            assert not transports and not attempted
            receipts["disabled"] = {"transport": 0, "http": 0, "real_dns": 0, "real_http": 0}
            host.cfg.pop("asset_auto_download")
            pending = asyncio.create_task(seed_render())
            await asyncio.wait_for(entered.wait(), 3)
            first = await asyncio.wait_for(pending, 4)
            assert first["images"] and not release.is_set()
            renderer.assert_fonts(False)
            second = await seed_render()
            assert second["images"] and len(attempted) == 2 and len(transports) == 2
            release.set()
            failures = await installed_jobs()
            assert len(failures) == 2 and all(row.get("error") == "http_error" for row in failures)
            await seed_render()
            assert len(attempted) == 2
            receipts["unavailable"] = {
                "transport": len(transports),
                "simulated_http": len(attempted),
                "real_dns": 0,
                "real_http": 0,
                "first_render_before_release": True,
                "errors": [row["error"] for row in failures],
                "same_version_deduplicated": True,
                "cooldown_suppressed_retries": True,
            }
            clock_value = 61.0
            recovered = True
            release.clear()
            await seed_render()
            jobs = [task for _, task in manager._jobs.values()]
            release.set()
            success = await asyncio.gather(*jobs)
            assert len(success) == 2 and {
                row["pack_id"]: row["active_version"] for row in success
            } == {"fonts-sc-enhanced": "1.0.0", wiki_intro.PACK_ID: "1.0.1"}
            await seed_render()
            renderer.assert_fonts(True)
            assert wiki_intro.load_view(manager) is not None
            receipts["recovered"] = {"simulated_http": len(attempted) - 2, "packs": success}

        system = root / "system"
        system.mkdir()
        import zipfile

        with zipfile.ZipFile(asset_dir / "fonts-sc-enhanced-1.0.0.zip") as archive:
            faces = []
            for name in ("NotoSansCJKsc-Regular.otf", "NotoSansCJKsc-Bold.otf"):
                path = system / name
                path.write_bytes(archive.read(name))
                faces.append(path)
        system_host = AuditHost(system, AuditRenderer(system / "cards", True))
        system_host.cfg.pop("asset_auto_download")
        system_host.asset_packs.transport = transport
        try:
            with patch.object(render._Fonts, "SYSTEM", faces):
                await system_host._prepare_optional_assets()
                assert system_host.renderer.fonts.has_pair
                assert system_host.renderer.font_kind() == "system"
                jobs = list(system_host.asset_packs._jobs)
                assert jobs == [(wiki_intro.PACK_ID, "1.0.1")]
                receipts["system"] = {
                    "eligible": [key[0] for key in jobs],
                    "slots": [
                        system_host.renderer.fonts.slot_info(slot) for slot in ("regular", "bold")
                    ],
                }
        finally:
            await system_host.asset_packs.close()
            await system_host.client._http.aclose()
    finally:
        release.set()
        await manager.close()
        await host.client._http.aclose()
        if output:
            (output / "automatic.json").write_text(
                json.dumps(receipts, ensure_ascii=False, indent=2)
            )


async def audit_tc_samples(args, root):
    from asset_pack_cases import json_out

    results = []
    work = root / "tc"
    work.mkdir()
    renderer = render.ImageRenderer(work / "cards")
    render_card = Mock(wraps=renderer.render)
    renderer.render = render_card
    host = AuditHost(work, renderer)
    host.locales = i18n.LocaleProvider(host.asset_packs)
    host._routes = host._build_routes()
    host.cfg["disabled_commands"] = []
    host.client.fissures = AsyncMock(side_effect=lambda _: de_worldstate._parse_fissures(RAW))
    mesap = {
        "id": "mesa-root",
        "url_name": "mesa_prime_set",
        "en": "Mesa Prime Set",
        "zh": "Mesa Prime 一套",
        "tags": ["set"],
    }
    blueprint = {
        "id": "mesa-bp",
        "url_name": "mesa_prime_blueprint",
        "en": "Mesa Prime Blueprint",
        "zh": "Mesa Prime 蓝图",
        "tags": ["blueprint"],
        "game_ref": "/Lotus/Types/Recipes/WarframeRecipes/MesaPrimeBlueprint",
    }
    del host.client.resolve_wm_item
    host.client.wm_items = AsyncMock(return_value=api_client._WMItems([mesap, blueprint]))
    host.client.wm_item_detail = AsyncMock(
        return_value={
            "set_root": True,
            "set_parts": ["mesa-root", "mesa-bp"],
        }
    )
    commands = {
        "fissures": "fissures -t",
        "relic": CASES["relic"][1] + " -t",
        "wm": 'wm "Mesa Prime Set" 蓝图 -r -t',
        "wiki": CASES["wiki"][1] + " -t",
        "scan": "scan -t",
        "translate": CASES["translate"][1] + " -w",
    }
    try:
        modes = ["uninstalled", args.tc_font_mode]
        for mode in modes:
            if mode != "uninstalled":
                await import_pack(host.asset_packs, args.asset_dir, "locale-tc")
                if mode == "verified":
                    await import_pack(host.asset_packs, args.asset_dir, "fonts-tc")
            for route, command in commands.items():
                if args.route and route not in args.route:
                    continue
                raw = command + " -tc"
                event = Event(platform="fixture", text=raw)
                event.audit_image = route == "scan"
                render_card.reset_mock()
                sent = [result async for result in host.on_message(event)]
                assert event.stopped and sent, (route, mode, "no delivery")
                images = [seg.path for msg in sent for seg in msg.chain if isinstance(seg, Image)]
                literal = [seg.text for msg in sent for seg in msg.chain if isinstance(seg, Plain)]
                row = {
                    "route": route,
                    "state": mode,
                    "command": raw,
                    "literal": literal,
                    "images": [],
                }
                if images:
                    row["card_text"] = [
                        [call.args[0], *call.args[1]] for call in render_card.call_args_list
                    ]
                if mode == "uninstalled":
                    assert not images and literal == [i18n.TC_INSTALL_GUIDE], row
                if mode == "absent":
                    assert not images and literal, row
                if mode == "verified" and route == "translate":
                    assert not images and literal, row
                if mode != "uninstalled" and route == "wm":
                    host.client.wm_item_detail.assert_awaited_with("mesa_prime_set")
                    host.client.wm_orders.assert_awaited_with("mesa_prime_blueprint", "pc")
                    assert "FixtureTrader" in "\n".join(literal), row
                    title = row["card_text"][0][0] if images else literal[0].splitlines()[0]
                    assert "Mesa Prime 藍圖" in title, row
                    unbound = {k: v for k, v in blueprint.items() if k != "game_ref"}
                    host.client.wm_items.return_value = api_client._WMItems([mesap, unbound])
                    try:
                        no_ref = Event(
                            platform="fixture", text=command.removesuffix(" -t") + " -w -tc"
                        )
                        missing = [r async for r in host.on_message(no_ref)]
                        row["missing_binding"] = [
                            seg.text
                            for result in missing
                            for seg in result.chain
                            if isinstance(seg, Plain)
                        ]
                    finally:
                        host.client.wm_items.return_value = api_client._WMItems([mesap, blueprint])
                    assert "官方名稱暫缺" in "\n".join(row["missing_binding"]), row
                if mode != "uninstalled" and route in {"wiki", "scan"}:
                    rendered = row.get("card_text")
                    if route == "wiki":
                        title = (
                            rendered[0][0]
                            if rendered
                            else literal[0].splitlines()[0].removeprefix("【").removesuffix("】")
                        )
                        assert title == "\u819b\u7dda", row
                        assert any(
                            "https://wiki.warframe.com/w/Serration" in text for text in literal
                        ), row
                    else:
                        lines = rendered[0][1:] if rendered else literal[0].splitlines()
                        with i18n.use_registry(await host.locales.request()), i18n.use_lang("tc"):
                            assert_scan_slot(lines)
                for i, path in enumerate(images, 1):
                    raw_png = Path(path).read_bytes()
                    filename = f"{mode}-{route}-{i}.png"
                    if args.artifacts:
                        args.artifacts.mkdir(parents=True, exist_ok=True)
                        (args.artifacts / filename).write_bytes(raw_png)
                    row["images"].append({"path": filename, "sha256": digest(raw_png)})
                results.append(row)
                print(f"[TC] {mode}/{route}: {len(images)} PNG, {len(literal)} 文字段")
    finally:
        await host.damage_engine.close()
        await host.asset_packs.close()
        await host.client._http.aclose()
    if args.artifacts:
        json_out(args.artifacts / "tc-samples.json", results)
    missing = [
        row["route"]
        for row in results
        if row["state"] == "verified" and row["route"] != "translate" and not row["images"]
    ]
    if missing:
        print("已驗證字型仍降級的樣本：", ", ".join(missing))
    return bool(missing)


MESA_SET = {
    "id": "mesa-root",
    "url_name": "mesa_prime_set",
    "en": "Mesa Prime Set",
    "zh": "Mesa Prime 一套",
    "tags": ["set"],
}
MESA_BLUEPRINT = {
    "id": "mesa-bp",
    "url_name": "mesa_prime_blueprint",
    "en": "Mesa Prime Blueprint",
    "zh": "Mesa Prime 蓝图",
    "tags": ["blueprint"],
    "game_ref": "/Lotus/Types/Recipes/WarframeRecipes/MesaPrimeBlueprint",
}


def prepare_player_host(host):
    host.locales = i18n.LocaleProvider(host.asset_packs)
    host._routes = host._build_routes()
    host.cfg["disabled_commands"] = []
    item = dict(ITEM, game_ref="/Lotus/Upgrades/Mods/Rifle/WeaponDamageAmountMod")
    weapon = dict(WEAPON, game_ref="/Lotus/Weapons/Tenno/LongGuns/RubicoPrime/RubicoPrimeWeapon")
    host.client.resolve_wm_item.return_value = item
    host.client.resolve_riven_weapon.return_value = weapon
    host.client.wm_riven_weapons.return_value = api_client._RivenWeapons([weapon], {"rubico_prime"})


def prepare_mesa_market(host, blueprint=MESA_BLUEPRINT):
    if "resolve_wm_item" in vars(host.client):
        del host.client.resolve_wm_item
    host.client.wm_items = AsyncMock(return_value=api_client._WMItems([MESA_SET, blueprint]))
    host.client.wm_item_detail = AsyncMock(
        return_value={"set_root": True, "set_parts": ["mesa-root", "mesa-bp"]}
    )


@contextmanager
def observe_terms(calls):
    """记录真实 handler 解析的每个 DE 字段与参数。"""
    previous = sys.getprofile()

    def returned(frame, event, result):
        if event == "return" and frame.f_code is game_terms.term.__code__ and result:
            if result.requested_locale == "tc":
                calls.append(dict(vars(result), parameters=frame.f_locals.get("parameters")))

    sys.setprofile(returned)
    try:
        yield
    finally:
        sys.setprofile(previous)


async def player_replay(host, route, command, locale, output, *, label="main", qq=False):
    initial = len(host.renderer.pages)
    event = Event(platform="qq_official" if qq else "fixture", text=command)
    event.audit_image = route in {"scan", "scandamage"}
    if route == "dun":
        await host.groups.set_switch(event.unified_msg_origin, "推送", True)
    handler = host._routes[route]
    captured = []
    terms = []
    zone_label = None

    async def observe(parsed, event, platform):
        nonlocal zone_label
        # 取指令执行时的时区，离开 _dispatch 后上下文会恢复。
        if route in {"checklist", "today"}:
            zone_label = display_time.current_zone_label()
        try:
            with observe_terms(terms) if locale == "tc" else nullcontext():
                if locale == "tc":
                    run_in_thread = asyncio.to_thread

                    async def capture_thread(function, /, *args, **kwargs):
                        def observed_call():
                            with observe_terms(terms):
                                return function(*args, **kwargs)

                        return await run_in_thread(observed_call)

                    with patch.object(asyncio, "to_thread", capture_thread):
                        reply = await handler(parsed, event, platform)
                else:
                    reply = await handler(parsed, event, platform)
        except Exception as error:
            captured.append(error)
            raise
        captured.append((reply, parsed, platform, i18n.current_lang()))
        return reply

    host._routes[route] = observe
    if qq:
        host._messaging = new_plugin()._messaging
    try:
        results = [result async for result in host.on_message(event)]
    finally:
        host._routes[route] = handler
        if qq:
            del host._messaging
    assert event.stopped and captured, (route, command, "player handler not reached")
    assert len(captured) == 1
    if isinstance(captured[0], Exception):
        raise captured[0]
    reply, parsed, platform, actual_locale = captured[0]
    assert isinstance(reply, Reply) and actual_locale == locale, (route, actual_locale, reply)
    plain, images = [], []
    for result in results:
        for segment in result.chain:
            if isinstance(segment, Plain):
                plain.append(segment.text)
            if isinstance(segment, Image):
                images.append(segment.path)
    posted = [payload for _, payload in event.deliveries]
    assert images or plain or posted, (route, command, "no delivery")
    pages = host.renderer.pages[initial:]
    assert len(images) == len(pages), (route, len(images), len(pages))
    files = []
    for number, (path, trace) in enumerate(zip(images, pages, strict=True), 1):
        files.append(export_page(path, trace, route, locale, label, number, output))
    lines = [line for _, group in reply.pages for line in group] if reply.pages else reply.lines
    return {
        "route": route,
        "lang": locale,
        "case": label,
        "input": command,
        "platform": platform,
        "zone_label": zone_label,
        "preset_id": parsed.preset_id,
        "content": parsed.content,
        "title": reply.title,
        "lines": lines,
        "footer": reply.footer,
        "images": files,
        "text": plain,
        "pages": pages,
        "markdown": [p["markdown"] for p in posted if "markdown" in p],
        "buttons": [p["keyboard"] for p in posted if "keyboard" in p],
        "actions": [vars(action) for action in host._reply_actions(reply, parsed)],
        "reply_page_count": len(reply.pages) or 1,
        "reply_pages": [{"title": title, "lines": lines} for title, lines in reply.pages],
        "page_position": reply.page_position,
        "output_kind": "image" if images else "plain",
        "semantic_records": [page.records for page in reply.semantic.pages]
        if reply.semantic
        else [],
        "terms": terms,
    }


def verify_tc_draws(row, descriptor):
    expected = {
        (style, weight, descriptor.files[render._TCFonts.PROFILE[slot]])
        for slot, style, weight in (("regular", "Regular", 400), ("bold", "Bold", 700))
    }
    used = set()
    for page in row["pages"]:
        assert page["texts"] and not page["missing"], (row["route"], page["missing"])
        for call in page["texts"]:
            face = call.get("face")
            assert face, (row["route"], page["file"], "missing observed face")
            family, style = face["name"]
            identity = (style, face["weight"], face["member_sha256"])
            assert family == render._TCFonts.FAMILY and identity in expected, (
                "actual font face",
                row["route"],
                page["file"],
                face,
            )
            used.add(identity)
    assert used == expected, (row["route"], "both verified weights must draw", used)


_UNREVIEWED_TC_LABEL = re.compile(
    r"^(?:[◆※⚠·]\s*)?(?:Data unavailable|No active |No data |Next change:|"
    r"Status:|Default platform|Display language|Time Limit|Today.s |This Week|"
    r"Last 48h:|Lowest price:|Lowest online|In Game |Current rotation:|"
    r"Stock |This Chat|All day|Stage\s+Node|Price\s+Qty|Item\s+Price)"
)
_TC_LATIN = re.compile(r"[A-Za-z]{2,}(?:[’'-][A-Za-z]+)*")
_TC_SIMPLIFIED = re.compile(r"[页奖关据显统时点轮数还项请该览仅应离获报内]")
_TC_LITERAL_IDENTIFIERS = re.compile(
    r"https?://[^\s　]+|(?:[a-z0-9-]+\.)+(?:com|market|wiki|wf)(?:/[^\s　]*)?"
    r"|\b(?:Warframe|SDJKBOT|UTC|DE|PC|Wiki|wiki|MOD|WM|API|Lv|QQ|PNG)(?![A-Za-z0-9_])"
    r"|\b(?:DPS|KPM|DoT|MR)(?=\d|\b)"
    r"|-(?:cn|en|tc)\b"
    r"|\b(?:arbtable|arbitration|baro|predict|fissures|relic|wm|wr|rm|xh|trend|tc|cetus)\b"
)


# 限定使用品牌、游戏名和可复制查询名的路由。
_TC_ROUTE_IDENTIFIERS = {
    "help": r"\b(?:Tau|Prime)\b",
    "wr": r"\bWarframe\.Market\b",
    "rm": r"\bWarframe\.Market\b",
    "drops": r"\bWFCD\b",
    "wfplan": r"\bWFCD\b",
    "foundry": r"\bVolt Prime(?: Blueprint)?\b|\bPrime (?=缺件)",
    "mastery": r"\bVolt Prime\b|\bPrime(?= 分開計算)",
}


def tc_field_findings(row, frozen_terms, shared_terms, *, reviewed=None):
    """按可见字段核对字面值，源文豁免只覆盖已解析值所占的字符范围。"""
    pep, tc, en = frozen_terms
    official = set()
    findings = []
    for fact in (*shared_terms, *row["terms"]):
        code = fact["source_key"]
        if fact["resolved_locale"] is None:
            continue
        params = fact.get("parameters") or {}
        source = {
            "pep_tc": pep,
            "pep_only": pep,
            "client_tc": tc,
            "client_en": en,
            "reviewed_tc": reviewed,
        }.get(fact["source"])
        if source is None or code not in source:
            if fact["text"] in " ".join([row["title"], *row["lines"], row["footer"]]):
                findings.append({"kind": "unverified_term", "field": fact["field"], "key": code})
            continue
        exact = i18n.strip_de_icons(source[code])
        if fact["related_source_keys"]:
            table = tc if fact["resolved_locale"] == "tc" else en
            (item_key,) = fact["related_source_keys"]
            params = {
                **params,
                "ITEM": i18n.strip_de_icons(table.get(item_key) or pep.get(item_key) or ""),
            }
        for key, value in params.items():
            exact = exact.replace(f"|{key}|", str(value))
        if exact != fact["text"]:
            findings.append({"kind": "term_value", "field": fact["field"], "key": code})
            continue
        if fact["resolved_locale"] == "en" and (tc_value := tc.get(code) or pep.get(code)):
            tc_value = i18n.strip_de_icons(tc_value)
            for key, value in params.items():
                tc_value = tc_value.replace(f"|{key}|", str(value))
            if (
                tc_value.strip()
                and tc_value.strip() != "[PH]"
                and not re.search(r"\|[A-Z0-9_]+\|", tc_value)
            ):
                findings.append(
                    {"kind": "official_tc_bypassed", "field": fact["field"], "key": code}
                )
        # 对照剥掉图标后的词源，排版还可能去掉字段首尾空白。
        official.add(exact.strip())
    zone_footer = None
    zone = row.get("zone_label") or ""
    if row["route"] in {"checklist", "today"}:
        zone_footer = zone if row["route"] == "checklist" else f"{row['platform'].upper()} · {zone}"
        if not zone or row["footer"] != zone_footer:
            findings.append({"kind": "timezone_mismatch", "field": "footer", "text": row["footer"]})

    fields = [
        ("title", row["title"]),
        ("footer", row["footer"]),
        *((f"line[{i}]", line) for i, line in enumerate(row["lines"])),
        *((f"plain[{i}]", line) for i, line in enumerate(row["text"])),
        *((f"button[{i}].label", action["label"]) for i, action in enumerate(row["actions"])),
    ]
    fields += [
        (f"draw[{p}][{i}]", call["value"])
        for p, page in enumerate(row["pages"])
        for i, call in enumerate(page["texts"])
        if i >= len(page.get("visible_kicker", ""))
    ]
    for i, line in enumerate(row["lines"]):
        if line.startswith("§RANGES"):
            table = json.loads(line.removeprefix("§RANGES"))
            fields.extend(
                (f"ranges[{i}].column[{j}]", label) for j, label in enumerate(table["cols"])
            )
            fields.extend(
                (f"ranges[{i}].row[{j}][{k}]", value)
                for j, cells in enumerate(table["rows"])
                for k, value in enumerate(cells)
            )
    for field, value in fields:
        if value.startswith(("§CHART", "§RANGES", "⟦tents⟧")):
            continue  # 绘制和纯文字字段单独检查展开的内容。
        excluded = [(m.start(), m.end()) for m in _TC_LITERAL_IDENTIFIERS.finditer(value)]
        # 只认可安装清单中的完整水印与标题前缀。正文中的英文仍须逐字检查。
        if field.startswith("draw[") and value == f"{render.CARD_BRAND} {render.WATERMARK_VERSION}":
            excluded.append((0, len(render.CARD_BRAND)))
        if row["route"] in {"help", "status"}:
            brand = PROFILE.get("display_names", {}).get("tc", PROFILE["brand"])
            if (
                value == row["title"]
                and value.startswith(brand + " ")
                and (field == "title" or field.startswith("draw["))
            ):
                excluded.append((0, len(brand)))
            if field.startswith("plain[") and value.startswith(f"【{brand} "):
                excluded.append((1, len(brand) + 1))
        # 仅豁免精确匹配的时区后缀，正文和其余英文仍按原规则检查。
        if (
            zone_footer
            and value == zone_footer
            and (field == "footer" or field.startswith("draw["))
        ):
            excluded.append((len(value) - len(zone), len(value)))
        elif zone_footer and field.startswith("plain["):
            for match in re.finditer(rf"^—— {re.escape(zone_footer)}$", value, re.M):
                excluded.append((match.end() - len(zone), match.end()))
        if pattern := _TC_ROUTE_IDENTIFIERS.get(row["route"]):
            excluded.extend((m.start(), m.end()) for m in re.finditer(pattern, value))
        if row["route"] == "dun":
            excluded.extend(
                (m.start(), m.end())
                for m in re.finditer(
                    r"(?<=[（(])(?:UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)+)(?=[）)])|(?<=#)[0-9a-f]{8}\b",
                    value,
                )
            )
        if field.startswith("plain["):
            for action in row["actions"]:
                payload = action.get("send")
                if action.get("mode") == "copy" and payload and payload.startswith("/w "):
                    excluded.extend(
                        (match.start(), match.end())
                        for match in re.finditer(r"(?m)^" + re.escape(payload) + r"$", value)
                    )
        if row["route"] in {"wm", "wr", "rm", "xh"}:
            for owner in (ORDER["user"]["ingame_name"], AUCTION["owner"]["ingame_name"]):
                excluded.extend(
                    (m.start(), m.end()) for m in re.finditer(rf"\b{re.escape(owner)}\b", value)
                )
        if row["route"] == "help":
            excluded.extend(
                (match.start(), match.end())
                for match in re.finditer(r"(?<!\w)(?:/help|-(?:pc|ps|xb|sw))(?!\w)", value)
            )
        if row["route"] == "primevault":
            excluded.extend(
                (match.start(), match.end())
                for match in re.finditer(r"\bPrime Resurgence\b", value)
            )
        if row["route"] == "translate" and field.startswith("plain[") and "膛線" in value:
            excluded.extend(
                (match.start(), match.end()) for match in re.finditer(r"\bSerration\b", value)
            )
        if row["route"] in {"events", "news"}:
            for records in row["semantic_records"]:
                for item in records:
                    body = item.get("text")
                    if (
                        item.get("field") in {"name", "desc", "message"}
                        and item.get("source") in {"de", "community"}
                        and body
                    ):
                        if item.get("language") in {"en", "unknown"}:
                            message_id = (
                                "language.name.en"
                                if item["language"] == "en"
                                else "news.unknown_language"
                            )
                            note = ui("news.source_language", "tc", language=ui(message_id, "tc"))
                            if note not in row["lines"]:
                                findings.append(
                                    {"kind": "source_language_missing", "field": item["field"]}
                                )
                                continue
                        excluded.extend(
                            (found.start(), found.end())
                            for found in re.finditer(re.escape(body), value)
                        )
                        if field.startswith("draw[") and value.strip():
                            if value in body or value in (item.get("url") or ""):
                                excluded.append((0, len(value)))
        for text in official:
            if text and text in value:
                excluded.extend((m.start(), m.end()) for m in re.finditer(re.escape(text), value))
            if field.startswith("draw[") and value.strip() and value in text:
                source_fields = [row["title"], *row["lines"], row["footer"]]
                if any(text in field_text for field_text in source_fields):
                    excluded.append((0, len(value)))
        excluded.extend((m.start(), m.end()) for m in re.finditer(r"⟦/?[a-z]+(?::[^⟧]*)?⟧", value))
        for regex, kind in ((_TC_LATIN, "english_ui"), (_TC_SIMPLIFIED, "simplified")):
            words = [
                m[0]
                for m in regex.finditer(value)
                if not any(start <= m.start() and m.end() <= end for start, end in excluded)
            ]
            if words:
                findings.append({"kind": kind, "field": field, "text": value, "matches": words})
    return findings


def verify_example_resolution(host, route, row):
    parsed = parse(row["input"])
    assert parsed.command == route and parsed.lang in (None, "tc"), row["input"]
    assert parsed.content == row["content"] and parsed.preset_id == row["preset_id"]
    if route == "wm":
        from core.parser import parse_wm

        query = parse_wm(parsed.content, quoted=parsed.quoted_content)
        assert query.part_id == "blueprint" and parsed.whisper
        assert any(
            fact["entity_id"].casefold().endswith("mesaprimeblueprint") for fact in row["terms"]
        )
    elif route == "valence":
        assert any("57.2%" in line for line in row["lines"]), row
    elif route == "ducats":
        assert parsed.preset_id == "gold", row
    elif route == "parts":
        assert any(
            fact["resolved_locale"] == "tc" and "Wisp Prime" in fact["text"]
            for fact in row["terms"]
        ), row
    elif route == "analysis":
        typed = host._riven_text_input(parsed)
        assert typed.weapon.casefold() == "rubico prime", typed
        assert typed.positive == [("crit_chance", 225.0), ("crit_damage", 178.0)], typed
        assert typed.negative == [("zoom", 36.0)], typed


# 冻结的计算与排名事实。词源另与锁定的客户端导出逐字段核对。
DEEP_TC_FACTS = {
    "damage": (
        "卡拉克",
        "戰雄百夫長",
        "76.0",
    ),
    "scan": (
        "卡拉克",
        "膛線",
        "56/60",
        "84.0",
    ),
    "scandamage": (
        "卡拉克",
        "膛線",
        "戰雄百夫長",
        "84.0",
        "4/60",
    ),
    "loadoutrecommend": (
        "梵魔",
        "戰雄百夫長",
        "膛線",
        "主要無情",
        "1,622,602",
        "4/60",
    ),
    "disposition": (
        "\u7d55\u8def Prime",
        "\u6b65\u69cd",
        "1.20",
        "0.70",
        "\u00d71.71",
        "\u25cf\u25cf\u25cf\u25cf\u25cb",
    ),
    "analysis": (
        "\u7d55\u8def Prime",
        "2 \u6b63 1 \u8ca0",
        "\u66b4\u64ca\u6a5f\u7387 +225%",
        "\u66b4\u64ca\u50b7\u5bb3 +178%",
        "\u8b8a\u7126 -36%",
        "200.46~245.01%",
        "371.3%",
        "\u5f31\u9ede\u66b4\u64ca\u6a5f\u7387",
    ),
    "riventraits": (
        "梵魔",
        "戰雄百夫長",
        "3+1-",
        "400,022",
        "38.6%",
        "腐蝕",
    ),
    "ranges": (
        "\u7d55\u8def Prime",
        "3 \u6b63 1 \u8ca0",
        "+151.9~185.6%",
        "\u2212148.5~\u2212121.5%",
        "\u66b4\u64ca\u6a5f\u7387",
        "\u5f31\u9ede\u66b4\u64ca\u6a5f\u7387",
    ),
    "splice": (
        "\u6b65\u69cd",
        "\u6bd2\u6c23",
        "\u6bd2\u7d20",
        "\u706b\u7130",
        "\u75c5\u6bd2",
        "\u51b0\u51cd",
        "\u5f31\u9ede\u66b4\u64ca\u6a5f\u7387",
    ),
}


def assert_scan_slot(lines):
    first = verified_ocr()["_upgrade_slots"][0]
    assert (first["id"], first["mod_name"], first["rank"]) == ("mod-1-1", "Serration", 0)
    position = ui("scan.card_lines.row_slot", "tc", number=1, column=1)
    name = "\u819b\u7dda"
    rank = ui("market.orders.rank_value", "tc", rank=0)
    expected = f"· {position}　{name}　{rank}"
    assert expected in lines, (expected, lines)
    assert not any("Row 1, slot 1" in line for line in lines), lines


def drawn_field_text(page):
    """相邻的彩色数字或同一单元格的分段沿横向边界拼回。"""
    fields = []
    right = bottom = top = 0
    for call in page["texts"]:
        left, y, new_right, new_bottom = call["bbox"]
        if fields and abs(left - right) <= 2 and min(bottom, new_bottom) > max(top, y):
            fields[-1] += call["value"]
        else:
            fields.append(call["value"])
        right, top, bottom = new_right, y, new_bottom
    return "\n".join(fields)


def verify_deep_tc(row, *, absent, drawn):
    route = row["route"]
    flat = "\n".join([row["title"], *row["lines"]])
    published = "\n".join(row["text"]) if absent else drawn
    for fact in DEEP_TC_FACTS[route]:
        assert fact in flat, (route, "missing Reply fact", fact)
        assert fact in published, (route, "missing published fact", fact)
    if route == "analysis":
        for stat, value, interval, deviation, percentile in (
            ("\u66b4\u64ca\u6a5f\u7387", "+225%", "200.46~245.01%", "+1.0%", "55%"),
            ("\u66b4\u64ca\u50b7\u5bb3", "+178%", "160.38~196.02%", "-0.1%", "49%"),
            ("\u8b8a\u7126", "-36%", "32.07~39.2%", "+1.0%", "55%"),
        ):
            cells = next(line.split("　") for line in row["lines"] if f"{stat} {value}" in line)
            assert cells[1:] == [interval, deviation, percentile], (stat, cells)
    elif route == "ranges":
        positive, fusion, negative = [
            json.loads(line.removeprefix("§RANGES"))
            for line in row["lines"]
            if line.startswith("§RANGES")
        ]
        assert list(map(lambda table: len(table["rows"]), (positive, fusion, negative))) == [
            21,
            14,
            16,
        ]
        assert positive["primary"] == fusion["primary"] == negative["primary"] == 0
        assert positive["rows"][1][1:] == [
            "+151.9~185.6%",
            "+121.5~148.5%",
            "+200.5~245%",
            "+160.4~196%",
        ]
        assert negative["rows"][1][1:] == ["−148.5~−121.5%", "−98~−80.2%"]
    elif route == "splice":
        rows = re.sub(r"⟦/?[a-z]+⟧", "", flat).splitlines()
        assert "· \u6bd2\u6c23　\u6bd2\u7d20　\u706b\u7130" in rows
        assert "· \u75c5\u6bd2　\u6bd2\u7d20　\u51b0\u51cd" in rows
    elif route == "scan":
        first, second = row["reply_pages"]
        assert first["title"] == ui("scan.h_scan.build_scan", "tc")
        assert second["title"] == ui("scan.finish_scan.build_scan_damage_details", "tc")
        assert_scan_slot(first["lines"])
        assert not any("Row 1, slot 1" in value for value in (flat, published))
        if absent:
            first_at, second_at = (published.index(page["title"]) for page in (first, second))
            assert first_at < published.index("56/60") < second_at < published.index("84.0")
        else:
            first_drawn, second_drawn = (
                "\n".join(call["value"] for call in page["texts"]) for page in row["pages"]
            )
            assert first["title"] in first_drawn and "56/60" in first_drawn
            assert ui("scan.card_lines.row_slot", "tc", number=1, column=1) in first_drawn
            assert second["title"] in second_drawn and "84.0" in second_drawn


TC_HISTORICAL_ROWS = {
    # RAW 的 WaterFight/EventNode25、日历覆写、合成目标表以及氏族现金拾取资产。
    "events": ("◆ 三伏天", "· 地點　地球"),
    "calendar": ("開闊眼界　能量球增加技能範圍 10%，持續 10 秒。",),
    "synthtargets": ("異融胞群恐鳥　Armaros",),
    "clanrewards": ("1000 分　50,000 現金 ×1",),
}


def verify_tc_historical_rows(row, *, absent):
    facts = TC_HISTORICAL_ROWS[row["route"]]
    content = "\n".join(row["lines"])
    for fact in facts:
        assert fact in content, (row["route"], fact)
        if absent:
            assert fact in "\n".join(row["text"]), (row["route"], fact)
        else:
            # 章节和列表标记由绘制层处理，保留同一行内的标签与值。
            assert_rendered_fact(row, fact.removeprefix("◆ ").removeprefix("· "))
    if row["route"] == "events":
        assert "\n".join(facts) in content, row["lines"]


def verify_player_tc(row, *, absent):
    assert not any(_ERROR.search(line) for line in row["lines"]), ("error card", row["route"])
    drawn = [call["value"] for page in row["pages"] for call in page.get("texts", ())]
    visible = [row["title"], *row["lines"], row["footer"], *row["text"], *drawn]
    for page in row["pages"]:
        expected = page.get("semantic", {}).get("theme") or page["layout"]["slug"]
        assert page.get("kicker") == expected, (row["route"], "TC kicker", expected)
    missing_label = ui("term.missing", "tc")
    for value in visible:
        assert "\ufffd" not in value, ("replacement glyph", value)
        assert ui("riven.build.effect_unavailable", "tc") not in value, (row["route"], value)
        assert "term.missing" not in value, (row["route"], value)
        assert not re.search(r"\|[A-Z][A-Z0-9_]*\|", value), ("unused DE variable", value)
        assert not _UNREVIEWED_TC_LABEL.search(value), ("unreviewed TC UI", row["route"], value)
        assert missing_label not in value, ("missing official TC term", row["route"], value)
    if row["route"] == "natahgasa":
        assert "娜塔咖薩" in row["title"]
        for label in ("嵌合蒸餾物", "末花飾章", "赤毒", "液壓流體", "巢溺核心"):
            assert any(label in line for line in row["lines"]), label
    if row["route"] == "wfplan":
        assert any("佩麗塔 · 矽石 · 移動防禦" in line for line in row["lines"])
    if row["route"] == "translate":
        assert row["lines"] or row["text"], ("empty TC body", row["route"])
    else:
        assert row["lines"], ("empty TC card lines", row["route"])
    joined = "\n".join([row["title"], *row["lines"], *row["text"]])
    drawn_joined = "\n".join(drawn)
    route = row["route"]
    if not absent and row["case"] == "main":
        colors = {
            "wm": {"遊戲內上線": render.GREEN, "信譽 42": (168, 148, 112)},
            "fissures": {
                "剩餘 不到 1 分鐘": render.AMBER,
                "鋼韌之道": render.RED,
                "虛空風暴": render.CYAN,
                "[古紀]": render.GOLD,
            },
            "relic": {
                "[常見]": render.INK_DIM,
                "[罕見]": render.STEEL,
                "[稀有]": render.GOLD_BRIGHT,
                "100 杜卡德": render.RARITY_GOLD,
            },
            "cetus": {"白晝": (232, 150, 96), "溫暖": (232, 150, 96)},
        }
        painted = {
            (call["value"], tuple(call["color"] or ()))
            for page in row["pages"]
            for call in page["texts"]
        }
        for word, color in colors.get(route, {}).items():
            label = word[1:-1] if MODERN and word.startswith("[") and word.endswith("]") else word
            assert (label, color) in painted, (route, "TC semantic color", label, color)
    if route == "cetus":
        for fact in ("27 分鐘（27m 42s）", "不到 1 分鐘（58s）", "Fass（白晝）"):
            assert fact in joined, (route, fact, joined)
        if not absent:
            for fact in ("27m 42s", "58s", "Fass", "白晝"):
                assert fact in drawn_joined, (route, fact, drawn_joined)
    elif route == "coda":
        for fact in (
            "A/B 兩批輪替",
            "每批 7 把",
            "每 4 天 00:00 UTC",
            "Ergo Glast",
            "晚 24 小時",
            "由外掛後台自動取得",
        ):
            assert fact in joined, (route, fact, joined)
            if not absent:
                assert fact in drawn_joined, (route, fact, drawn_joined)
    if route in DEEP_TC_FACTS:
        verify_deep_tc(
            row, absent=absent, drawn="\n".join(drawn_field_text(page) for page in row["pages"])
        )
    elif route in {"wr", "rm"}:
        for token in ("暴擊機率", "暴擊傷害", "+102%", "+80%"):
            assert token in joined, (route, "missing stat fact", token)
            if not absent:
                assert token in drawn_joined, (route, "missing drawn stat fact", token)
    elif route == "calendar":
        for token in ("75", "6,000", "內融核心"):
            assert token in joined, (route, "missing calendar fact", token)
            if not absent:
                assert token in drawn_joined, (route, "missing drawn calendar fact", token)
    elif route == "wiki":
        for token in ("步槍", "Madurai", "165%"):
            assert token in joined, (route, "missing wiki structured fact", token)
            if not absent:
                assert token in drawn_joined, (route, "missing drawn wiki fact", token)
        assert any("https://wiki.warframe.com/" in t for t in row["text"]), (
            route,
            "missing wiki link",
        )
    elif route == "incarnon":
        assert "Angstrum Prisma" not in joined, (route, "malformed prefix variant")
    elif route == "acrichis":
        assert "Acrithis" in row["title"] and "言錄使" not in row["title"], (route, row["title"])
    elif route == "incursions":
        assert "Lv " not in joined, (route, "leaked English Lv in TC incursions")
        if not absent:
            assert "Lv " not in drawn_joined, (route, "leaked drawn English Lv in TC incursions")
    elif route == "bounty":
        assert "希圖斯（地球）" in joined, (route, "missing official TC bounty location")
    if route == "wm":
        copy = next(action["send"] for action in row["actions"] if action["mode"] == "copy")
        assert (
            copy
            == '/w FixtureTrader Hi! I want to buy: "Mesa Prime Blueprint" for 31 platinum. (warframe.market)'
        )
        assert any(copy in part.splitlines() for part in row["text"]), row["text"]
    if absent:
        notice = ui("font.tc_missing", "tc")
        assert sum(part.count(notice) for part in row["text"]) == int(route != "translate"), route


async def verify_absent_market_pagination(host, output):
    second = {**ORDER, "id": "fixture-second", "platinum": 37}
    second["user"] = {**ORDER["user"], "ingame_name": "FixtureSecond"}
    command = i18n.tc_commands()["wm"].examples[0] + " -tc -t -pc"
    with (
        patch.object(host, "page_size", 1),
        patch.object(
            host.client,
            "resolve_wm_item",
            api_client.WarframeClient.resolve_wm_item.__get__(host.client),
        ),
        patch.object(
            host.client,
            "wm_items",
            AsyncMock(return_value=api_client._WMItems([MESA_SET, MESA_BLUEPRINT])),
        ),
        patch.object(
            host.client,
            "wm_item_detail",
            AsyncMock(return_value={"set_root": True, "set_parts": ["mesa-root", "mesa-bp"]}),
        ),
        patch.object(host.client, "wm_orders", AsyncMock(return_value=([ORDER, second], {}))),
    ):
        first = await player_replay(host, "wm", command, "tc", output, label="page-1", qq=True)
        buttons = [
            button
            for keyboard in first["buttons"]
            for group in keyboard["content"]["rows"]
            for button in group["buttons"]
        ]
        next_label = ui("button.next", "tc")
        next_page = next(
            button["action"] for button in buttons if button["render_data"]["label"] == next_label
        )
        assert next_page["type"] == 2 and not next_page["enter"], next_page
        jump = parse(next_page["data"])
        assert (jump.command, jump.page, jump.lang, jump.platform) == ("wm", 2, "tc", "pc")
        assert any(
            button["action"]["data"] == formatters.build_whisper(ORDER, "Mesa Prime Blueprint")
            for button in buttons
        )
        last = await player_replay(
            host, "wm", next_page["data"], "tc", output, label="page-2", qq=True
        )
    for row, number, seller, price in (
        (first, 1, "FixtureTrader", 31),
        (last, 2, "FixtureSecond", 37),
    ):
        assert row["page_position"] == (number, 2) and not row["images"], row
        assert any(
            seller in line and f"{price}p" in line
            for text in row["text"]
            for line in text.splitlines()
            if not line.startswith("/w ")
        ), row["text"]
    return first, last


def verify_shared_route_numbers(main_rows, routes, failures):
    """对拍固定输入下简中与英文共有的数值，附逐路由回执。"""
    cases = {(row["route"], row["lang"]): row for row in main_rows}
    matrix = {}
    for route in routes:
        number_sets = []
        for locale in ("zh", "en", "tc"):
            row = cases.get((route, locale))
            if row is None:
                break
            text = "\n".join([row["title"], *row["lines"], *row["text"]])
            # 官方繁中商品名不带年份。两个机制说明以中文量词书写。
            text = (
                text.replace("2025 Supporter Pack", "Supporter Pack")
                .replace("各選一件", "各選 1 件")
                .replace("一項融合詞條", "1 項融合詞條")
            )
            number_sets.append(
                {
                    value.replace(",", "")
                    for value in re.findall(
                        r"(?<![A-Za-z0-9_.])\d+(?:,\d{3})*(?:\.\d+)?%?(?!\d)", text
                    )
                }
            )
        if len(number_sets) != 3:
            continue
        zh, en, tc = number_sets
        shared = zh & en
        missing = sorted(shared - tc)
        matrix[route] = {"shared_numbers": sorted(shared), "missing_tc": missing}
        if missing:
            failures.append({"route": route, "cause": "缺少三语对拍数值", "values": missing})
            print(f"[FAIL] tc/{route} 缺少对拍数值 {missing}")
    return matrix


async def audit_player_matrix(args, root, *, forced=False):
    routes = tuple(args.route or (PHASE_1B_1 if args.scope == "1b-1" else CASES))
    output = args.artifacts
    if forced and output:
        output = output / "tc-for-all"
    if output:
        output.mkdir(parents=True, exist_ok=True)
    rows = await collect_player_cases(args, root, routes, output, forced=forced)
    return check_player_matrix(args, routes, output, *rows, forced=forced)


async def collect_player_cases(args, root, routes, output, *, forced=False):
    """按原始入口收集用例。独立语言进程生成的数据仍要汇总后做跨语言对拍。"""
    report, failures, examples = [], [], []
    frozen_terms = None
    reviewed = None
    if "tc" in args.locales.split(","):
        from scripts.build_tc_locale import _read_sources, reviewed_evolutions

        source = Path(os.environ.get("SDJK_TC_SOURCE", ROOT / "kb_src/asset-packs/locale-tc"))
        frozen_terms = _read_sources(source)[:3]
        templates = json.loads((source / "bindings.json").read_bytes())["evolution_effects"]
        evolutions, _ = reviewed_evolutions(paths.PKG_DATA, templates)
        reviewed = {f"/SDJK{identity}": values[2] for identity, values in evolutions.items()}
    for locale in args.locales.split(","):
        work = root / (("forced-" if forced else "native-") + locale)
        work.mkdir()
        renderer = AuditRenderer(work / "cards", args.require_shipped_fonts)
        renderer.observe_font_draws = True
        # 安装后再解析世界状态，因为字段本身受语言快照约束。
        manager = asset_packs.AssetPackManager(
            work, settings=lambda: {"asset_auto_download": False}
        )
        await import_pack(manager, args.asset_dir, "locale-tc")
        if args.tc_font_mode == "verified":
            await import_pack(manager, args.asset_dir, "fonts-tc")
        registry = await i18n.LocaleProvider(manager).request()
        host = None
        try:
            with i18n.use_registry(registry), i18n.use_lang(locale):
                assert i18n.tc_commands().keys() == COMMAND_ALIASES.keys() == CASES.keys()
                shared_terms = []
                with observe_terms(shared_terms) if locale == "tc" else nullcontext():
                    host = AuditHost(work, renderer)
                prepare_player_host(host)
                assert host._routes.keys() == CASES.keys()
                host.cfg["default_language"] = locale
                descriptor = manager._descriptor("fonts-tc")
                if forced:
                    renderer.force_faces = renderer.tc_fonts()
                    assert renderer.force_faces is not None
                elif locale == "zh":
                    renderer.assert_fonts(False)
                for route in routes:
                    command = (
                        i18n.tc_commands()[route].examples[0]
                        if locale == "tc"
                        else CASES[route][locale == "en"]
                    )
                    command += " -w" if route == "translate" else " -t"
                    try:
                        with ExitStack() as context:
                            if locale == "tc" and route == "wm":
                                for method, value in {
                                    "resolve_wm_item": api_client.WarframeClient.resolve_wm_item.__get__(
                                        host.client
                                    ),
                                    "wm_items": AsyncMock(
                                        return_value=api_client._WMItems([MESA_SET, MESA_BLUEPRINT])
                                    ),
                                    "wm_item_detail": AsyncMock(
                                        return_value={
                                            "set_root": True,
                                            "set_parts": ["mesa-root", "mesa-bp"],
                                        }
                                    ),
                                }.items():
                                    context.enter_context(patch.object(host.client, method, value))
                            row = await player_replay(host, route, command, locale, output)
                        report.append(row)
                        absent = locale == "tc" and args.tc_font_mode == "absent"
                        count = 0 if absent or route == "translate" else 2 if route == "scan" else 1
                        assert len(row["images"]) == count, (
                            "player PNG count",
                            route,
                            count,
                            len(row["images"]),
                            row["text"][:1],
                        )
                        if count and (forced or locale == "tc"):
                            verify_tc_draws(row, descriptor)
                        if locale == "zh":
                            verify_zh_structure(row, player=True)
                        if locale == "tc":
                            if not args.route:
                                verify_example_resolution(host, route, row)
                            verify_player_tc(row, absent=absent)
                            if route in TC_HISTORICAL_ROWS:
                                verify_tc_historical_rows(row, absent=absent)
                            if frozen_terms:
                                findings = tc_field_findings(
                                    row, frozen_terms, shared_terms, reviewed=reviewed
                                )
                                row["tc_field_findings"] = findings
                                assert not findings, (
                                    "TC fields",
                                    Counter(item["kind"] for item in findings),
                                    findings[:3],
                                )
                        print(f"[PASS] {locale}/{route} {count} PNG", flush=True)
                    except Exception as error:
                        failures.append(
                            {
                                "route": route,
                                "lang": locale,
                                "cause": str(error),
                                "traceback": traceback.format_exc(),
                            }
                        )
                        print(f"[FAIL] {locale}/{route}: {error}", flush=True)
                if locale == "tc" and not forced and not args.route:
                    for route, command in i18n.tc_commands().items():
                        if route in routes:
                            continue
                        try:
                            row = await player_replay(
                                host,
                                route,
                                command.examples[0] + " -w",
                                locale,
                                output,
                                label="example",
                            )
                            assert not any(_ERROR.search(line) for line in row["lines"]), row[
                                "lines"
                            ]
                            verify_example_resolution(host, route, row)
                            examples.append(row)
                        except Exception as error:
                            failures.append(
                                {"route": route, "case": "example", "cause": str(error)}
                            )
                if locale == "tc" and args.tc_font_mode == "absent" and not args.route:
                    try:
                        report.extend(await verify_absent_market_pagination(host, output))
                    except Exception as error:
                        failures.append(
                            {
                                "route": "wm",
                                "case": "pagination",
                                "cause": str(error),
                                "traceback": traceback.format_exc(),
                            }
                        )
                    system = work / "system-fonts"
                    system.mkdir()
                    system_faces = pack_members(args.asset_dir, "fonts-sc-enhanced")
                    system_paths = []
                    for style in ("Regular", "Bold"):
                        path = system / f"NotoSansCJKsc-{style}.otf"
                        path.write_bytes(system_faces[path.name])
                        system_paths.append(path)
                    with patch.object(render._Fonts, "SYSTEM", system_paths):
                        renderer.fonts = render._Fonts()
                        assert all(
                            renderer.fonts.slot_info(slot)["origin"] == "system"
                            for slot in ("regular", "bold")
                        )
                        row = await player_replay(
                            host,
                            "help",
                            i18n.tc_commands()["help"].examples[0] + " -tc -t",
                            locale,
                            output,
                            label="sc-system-only",
                        )
                        report.append(row)
                        assert not row["images"] and row["text"], row
                    await import_pack(host.asset_packs, args.asset_dir, "fonts-sc-enhanced")
                    with i18n.use_lang("zh"):
                        renderer.refresh_asset_fonts()
                        renderer.assert_fonts(True)
                    row = await player_replay(
                        host,
                        "help",
                        i18n.tc_commands()["help"].examples[0] + " -tc -t",
                        locale,
                        output,
                        label="sc-enhanced-only",
                    )
                    report.append(row)
                    assert not row["images"] and row["text"], row
        finally:
            if host is not None:
                await host.damage_engine.close()
                await host.asset_packs.close()
                await host.client._http.aclose()
            await manager.close()
    return report, failures, examples


def check_player_matrix(args, routes, output, report, failures, examples, *, forced=False):
    main_rows = [row for row in report if row["case"] == "main"]
    numeric_parity = verify_shared_route_numbers(main_rows, routes, failures)
    if {"zh", "tc"} <= set(args.locales.split(",")) and args.tc_font_mode == "verified":
        # 实际表格还会按字宽和画布上限回退。标题与模式判定跨语言对拍。
        layouts = {
            (row["lang"], row["route"]): [
                {key: value for key, value in page["layout"].items() if key != "table"}
                for page in row["pages"]
            ]
            for row in main_rows
        }
        for route in routes:
            zh, tc = (layouts.get((lang, route)) for lang in ("zh", "tc"))
            if zh != tc:
                failures.append({"route": route, "cause": "繁中与简中卡面布局", "zh": zh, "tc": tc})
                print(f"[FAIL] {route} 繁中与简中卡面布局 {zh} / {tc}")
    actual_counts = (
        len(main_rows),
        sum(bool(row["images"]) for row in main_rows),
        sum(len(row["images"]) for row in main_rows),
    )
    locales = args.locales.split(",")
    image_locales = len(locales) - int("tc" in locales and args.tc_font_mode == "absent")
    expected_counts = (
        len(routes) * len(locales),
        sum(route != "translate" for route in routes) * image_locales,
        sum(0 if route == "translate" else 2 if route == "scan" else 1 for route in routes)
        * image_locales,
    )
    faces = "tc-for-all" if forced else "native"
    if actual_counts != expected_counts:
        failures.append(
            {"cause": "main matrix counts", "actual": actual_counts, "expected": expected_counts}
        )
    print(
        f"[{('FAIL' if failures else 'PASS')}] faces={faces} "
        f"main={actual_counts[0]} image_routes={actual_counts[1]} PNG={actual_counts[2]}"
    )
    if output:
        write_report(output, report, failures)
        json_out(
            output / "player-matrix.json",
            {
                "faces": faces,
                "main_cases": actual_counts[0],
                "main_image_routes": actual_counts[1],
                "main_png_pages": actual_counts[2],
                "by_locale": {
                    locale: {
                        "main_cases": sum(row["lang"] == locale for row in main_rows),
                        "main_png_pages": sum(
                            len(row["images"]) for row in main_rows if row["lang"] == locale
                        ),
                    }
                    for locale in locales
                },
                "failures": len(failures),
                "tc_font_mode": args.tc_font_mode,
                "routes": len(routes),
                "numeric_parity": numeric_parity,
                "examples_outside_scope": examples,
            },
        )
    return bool(failures)


BASELINE_STAGES = ("S1", "S2", "S3", "S4", "S6")
FROZEN_VARZIA_INPUT_SHA256 = "148655fbf394411efa4335803970e9ba37c9d3a451573fa2563cea75f488e23f"
VARZIA_RELIC_KEYS = {"lith k5", "lith m7", "meso e5", "neo b6", "axi h5", "axi a12"}
UNRESOLVED_ENTITY = re.compile(
    r"/(?:Lotus|EE)/|\b(?:Sol|Settlement|Event|Clan|CrewBattle)Node\w*\b|"
    r"官方(?:名稱暫缺|名称暂缺)|未知|未命名|[?？]|"
    r"\b(?:unknown|unresolved|unnamed|placeholder|n/a|tbd)\b",
    re.IGNORECASE,
)
NODE_KEY = re.compile(r"(?:SolNode|EventNode|ClanNode|SettlementNode|HubNode)\d+", re.IGNORECASE)
OCR_DIAGNOSTIC_MEANINGS = {
    "provider_unavailable": r"\b(?:unavailable|not (?:available|configured)|no .{0,30}provider)\b",
    "read_failed": r"\b(?:fail(?:ed|ure|s)?|retry|try again)\b",
    "multiple_cards": r"\b(?:multiple|more than one|only one|single)\b.*\bcards?\b",
    "unconfirmed": r"\b(?:confirm(?:ed|ation)?|unconfirmed|manual(?:ly)?|text)\b",
    "panel_conflict": (
        r"(?=.*\b(?:panel|damage|values?|stats?)\b)"
        r"(?=.*\b(?:conflict(?:ing|s)?|inconsistent|mismatch|disagree)\b)"
    ),
}


async def baseline_varzia(host):
    raw_vault = json.dumps(RAW["PrimeVaultTraders"], sort_keys=True, separators=(",", ":"))
    assert digest(raw_vault.encode("utf-8")) == FROZEN_VARZIA_INPUT_SHA256, (
        "DE 原始阿耶夹具发生变化"
    )
    observed = {}
    for locale in ("zh", "en", "tc"):
        with i18n.use_lang(locale):
            vault = de_worldstate.parse_worldstate(copy.deepcopy(RAW), STAMP * 1000)["primeVault"]
            with patch.object(host.client, "prime_vault", AsyncMock(return_value=vault)):
                keys = await host._varzia_relic_keys("pc")
            observed[locale] = {
                "inventory_relics": sum(item["kind"] == "relic" for item in vault["items"]),
                "count": None if keys is None else len(keys),
                "keys": None if keys is None else sorted(keys),
            }
    expected = {"inventory_relics": 6, "count": 6, "keys": sorted(VARZIA_RELIC_KEYS)}
    assert observed["zh"] == expected, observed["zh"]
    return all(row == expected for row in observed.values()), observed


async def baseline_lua(_host):
    value = de_worldstate.planet_name("Lua")
    return value == "月球", {"text": value, "expected": "月球"}


async def baseline_unknown_term(_host):
    result = game_terms.term("asset:/lotus/no_such_asset", "name")
    observed = {"resolved_locale": result.resolved_locale, "text": result.text}
    return observed == {"resolved_locale": None, "text": ""}, observed


async def baseline_relic_coverage(host):
    missing = ui("term.missing")

    def named(value):
        return bool(
            value
            and re.search(r"[^\W\d_]{2}", value)
            and not UNRESOLVED_ENTITY.search(value)
            and (not missing or missing not in value)
        )

    def reward_named(key, identity):
        value = formatters.relic_reward_name(key)
        if not named(value):
            return False
        names = {identity["official_en"]}
        for field, role in (("language_key", "text"), ("asset", "name")):
            if entity := identity.get(field):
                result = game_terms.term(entity, role)
                if result.resolved_locale:
                    names.add(result.text)
        if quantity := identity.get("quantity"):
            names = {f"{quantity}X {name}" for name in names}
        return any(
            "".join(value.casefold().split()) == "".join(name.casefold().split()) for name in names
        )

    def place_name(part):
        return re.split(r"[（(]", part, maxsplit=1)[0].strip().casefold()

    def source_names(sources):
        names = set()
        for source in sources:
            local = source.removeprefix("活动 · ").split(" · ")
            english = drops.place_en(source).removeprefix("Event · ").split(" · ")
            if len(english) == 3:
                region, node, _ = english
                names.update((place_name(region), place_name(node), *map(place_name, local[:2])))
                if key := de_worldstate.node_key_of(node, region):
                    for field in ("name", "system"):
                        term = game_terms.term(f"node:{key}", field)
                        if term.resolved_locale and named(term.text):
                            names.add(place_name(term.text))
            else:
                names.update(map(place_name, (*local, *english)))
        return names - {"", "活動", "活动", "event", "敵人", "敌人", "enemy"}

    identities, rewards = drops.relic_identity_view()
    relics = {
        key: sources for key in identities if (sources := drops.relic_source_lines(f"{key} relic"))
    }
    # 佩里塔节点未绑定旧星图 ID。用冻结词表的英文原名独立反查繁中名称，
    # 同一星区中的不同节点不能只靠区域名通过比对。
    view = i18n.locale_view()
    region_key = "/Lotus/Language/TauHighMoon/"
    perita = view.term_values[region_key + "TauHighMoonName"][0].strip()
    node_names = {
        row[2].strip(): row[0].strip()
        for path, row in view.term_values.items()
        if path.startswith(region_key + "Node") and row[0] and row[2]
    }
    missing_sources = []
    slot_count = 0
    perita_count = 0
    omitted_nodes = []
    for key, sources in sorted(relics.items()):
        reply = await baseline_reply(host, "relic", f"relic {key}")
        page = reply.semantic.pages[0]
        (heading,) = (index for index, role in page.sections.items() if role == "relic_sources")
        lines = [
            line.removeprefix("· ") for line in reply.lines[heading + 1 :] if line.startswith("· ")
        ]
        slot_count += len(lines)
        if not lines:
            missing_sources.append((key, ""))
        names = source_names(sources)
        expected_nodes = {
            node_names[place.node]: place.mission
            for place in drops.relic_source_places(f"{key} relic")
            if place.region == "Perita"
        }
        perita_count += len(expected_nodes)
        for line in lines:
            slots = line.split(" · ")
            if slots[0] == perita:
                expected = expected_nodes.pop(slots[1], None) if len(slots) == 3 else None
                matches = expected is not None and (
                    expected != "Convoy" or place_name(slots[2]) == "車隊護送"
                )
            else:
                matches = not names.isdisjoint(map(place_name, slots))
            if not all(map(named, slots)) or not matches:
                missing_sources.append((key, line))
        omitted_nodes.extend((key, node) for node in expected_nodes)
    missing_rewards = [
        key for key, identity in sorted(rewards.items()) if not reward_named(key, identity)
    ]
    node_tables = [de_worldstate._load_file(f"nodes_{lang}.json") for lang in ("en", "zh")]

    def planet_labels(planet):
        labels = {planet, de_worldstate.PLANET_CN.get(planet, planet)}
        if view and (row := view.term_values.get(f"/Lotus/Language/Locations/{planet}")):
            if row[2] == planet:
                labels.add(row[0])
        return labels

    def node_label(value):
        value = unicodedata.normalize("NFKC", value).casefold()
        return re.sub(r"\s*([()])\s*", r"\1", " ".join(value.split()))

    def node_named(key, record):
        def readable(value):
            return (
                named(value)
                and not NODE_KEY.search(value)
                and key.casefold() not in value.casefold()
            )

        shown = node_label(de_worldstate._node_name(key))
        if not readable(shown):
            return False

        # 逐键从原始节点表及语言包绑定取名，保留合法的同名节点与星球别名。
        raw = unicodedata.normalize("NFKC", record.get("value") or "").strip()
        match = re.fullmatch(r"(.+?)\s*\((.+)\)", raw)
        raw_name, raw_system = match.groups() if match else (raw, "")
        names = {raw_name} if raw_system else planet_labels(raw_name)
        systems = planet_labels(raw_system)
        for table in node_tables:
            row = table.get(key, {})
            names.add(row.get("name", ""))
            systems.add(row.get("system", ""))
        if view:
            fields = view.terms.get(("node", key), {})
            for field, labels in (("name", names), ("system", systems)):
                term = fields.get(field, "")
                if view.term_values:
                    labels.update(view.term_values.get(term, ())[::2])
                else:
                    labels.add(term)

        names = {node_label(name) for name in names if readable(name)}
        systems = {node_label(system) for system in systems if readable(system)}
        return (
            not names
            or shown in names
            or any(shown == f"{name}({system})" for name in names for system in systems)
        )

    nodes = {
        key: value
        for key, value in de_worldstate._load("solNodes.json").items()
        if NODE_KEY.match(key)
    }
    missing_nodes = [key for key, value in sorted(nodes.items()) if not node_named(key, value)]
    observed = {
        "relics_with_sources": len(relics),
        "source_slots": slot_count,
        "perita_sources": perita_count,
        "unmatched_perita_nodes": len(omitted_nodes),
        "unmatched_perita_examples": omitted_nodes[:3],
        "missing_source_slots": len(missing_sources),
        "missing_source_examples": missing_sources[:3],
        "reward_identities": len(rewards),
        "missing_rewards": len(missing_rewards),
        "missing_reward_examples": missing_rewards[:3],
        "node_records": len(nodes),
        "latent_missing_nodes": len(missing_nodes),
        "missing_node_examples": missing_nodes[:3],
    }
    covered = len(relics) >= 40 and slot_count >= 275 and len(rewards) >= 608 and len(nodes) >= 357
    return covered and not (
        missing_sources or omitted_nodes or missing_rewards or missing_nodes
    ), observed


async def baseline_reply(host, route, command):
    parsed = parse(command)
    assert parsed.command == route, (command, parsed)
    return await host._routes[route](parsed, Event(platform="fixture", text=command), "pc")


async def baseline_invasion_credits(host):
    raw = [
        {
            "id": "fixture-credit-invasion",
            "node": "SolNode74",
            "desc": "Fixture invasion",
            "attacker": {"factionKey": "grineer", "reward": {"credits": 50000}},
            "defender": {"factionKey": "corpus"},
            "count": 3,
            "requiredRuns": 10,
        }
    ]
    invasions = de_worldstate.community_invasions(raw, de_worldstate._node_name)
    with patch.object(host.client, "invasions", AsyncMock(return_value=invasions)):
        reply = await baseline_reply(host, "invasions", "invasions")
    (reward,) = [line for line in reply.lines if "50,000" in line]
    return "50,000 Credits" in reward and "现金" not in reward, {"reward": reward}


async def baseline_default_platform(host):
    command = ".defaultplatform pc"
    event = Event(platform="fixture", text=command)
    await host.groups.set_platform(event.unified_msg_origin, "ps")
    reply = await host._handle_admin(event, command)
    assert host.groups.platform(event.unified_msg_origin) == "pc"
    return bool(reply.raw_text and not _CJK.search(reply.raw_text)), {"text": reply.raw_text}


async def baseline_ocr_messages(_host):
    card = "伯斯顿 Acri-testa\n+178.2% 暴击几率\n+106.9% 多重射击\nMR 13"
    attempts = {
        "provider_unavailable": (None, AsyncMock()),
        "read_failed": (object(), AsyncMock(side_effect=OSError("fixture provider failure"))),
        "multiple_cards": (object(), AsyncMock(return_value=f"{card}\n{card}")),
        "unconfirmed": (object(), AsyncMock(return_value="")),
    }
    messages = {}
    for expected, (provider, transcribe) in attempts.items():
        with (
            patch.object(riven_ocr_reader, "transcribe", transcribe),
            patch.object(riven_ocr_reader, "_prepare_original", return_value="fixture:original"),
            patch.object(riven_ocr_reader, "_enhance", return_value=("fixture:enhanced", (1, 1))),
        ):
            data, reason = await riven_ocr_reader.read(
                provider, "fixture:ocr", AsyncMock(return_value=None), "fixture:geometry"
            )
        assert data is None and reason == expected, (expected, data, reason)
        messages[reason] = riven_ocr_reader.reason_message(reason)
    (conflict,) = loadout_ocr._panel_conflict_reasons(
        {"total": "125", "damage_rows": [["总伤害", "250"]]}
    )
    messages[conflict["code"]] = loadout_ocr._quality_message(conflict)
    valid = messages.keys() == OCR_DIAGNOSTIC_MEANINGS.keys() and all(
        isinstance(message, str)
        and 12 <= len(message.strip()) <= 300
        and not _CJK.search(message)
        and re.search(OCR_DIAGNOSTIC_MEANINGS[code], message, re.IGNORECASE)
        for code, message in messages.items()
    )
    if valid:
        valid = len({" ".join(text.casefold().split()) for text in messages.values()}) == 5
    return valid, messages


async def baseline_engine_message(_host):
    service = damage_engine.EngineService(paths._RUN)
    await service.close()
    try:
        with patch.object(service, "installed", return_value=True):
            await service.ensure_running({})
    except damage_engine.EngineError as exc:
        value = str(exc)
        return bool(value and not _CJK.search(value)), {"text": value}
    raise AssertionError("已关闭的引擎管理器仍接受请求")


async def baseline_wiki_modular_note(_host):
    lines = wiki_intro._sanitize(
        [
            "定位：Zaw 部件",
            "数据：暴击几率 0%｜暴击倍率 0×｜触发几率 0%｜射速 0",
        ]
    )
    (note,) = lines[1:]
    return bool(note and not _CJK.search(note)), {"text": note}


async def baseline_damage_help(host):
    zh = await baseline_reply_in_locale(host, "damage", "伤害", "zh")
    en = await baseline_reply(host, "damage", "damage")
    keys = (
        "damage.help.standalone_replay",
        "damage.help.engine_equipment",
        "damage.help.incarnon_base_form",
    )
    assert all(ui(key, "zh") in zh.lines for key in keys), zh.lines
    missing = [key for key in keys if not ui(key, "en") or ui(key, "en") not in en.lines]
    return not missing and not any(_CJK.search(line) for line in en.lines), {
        "line_counts": {"zh": len(zh.lines), "en": len(en.lines)},
        "missing_en": missing,
    }


async def baseline_reply_in_locale(host, route, command, locale):
    with i18n.use_lang(locale):
        return await baseline_reply(host, route, command)


async def baseline_tc_arbitration_wiki(host):
    tc = await baseline_reply(host, "wiki", "百科 仲裁")
    zh = await baseline_reply_in_locale(host, "wiki", "wiki 仲裁", "zh")
    assert zh.title == "仲裁" and "◆ 查询：仲裁" in zh.lines, zh
    has_link = any(
        "wiki.warframe.com/w/Arbitration" in value
        for value in (tc.raw_text or "", tc.extra_text or "", *tc.lines)
    )
    has_concept = bool(
        tc.title
        and any("玩法" in line for line in tc.lines)
        and any("仲裁" in line for line in tc.lines)
    )
    return has_concept and has_link, {
        "title": tc.title,
        "lines": tc.lines,
        "raw_text": tc.raw_text,
        "has_link": has_link,
    }


async def baseline_tc_pagination(host):
    observed = {}
    for route, total in (("primevault", 9), ("flashsales", 2)):
        command = i18n.tc_commands()[route].examples[0] + " -tc -t"
        first = await player_replay(host, route, command, "tc", None, qq=True)
        buttons = [
            button["action"]["data"]
            for keyboard in first["buttons"]
            for group in keyboard["content"]["rows"]
            for button in group["buttons"]
            if button["render_data"]["label"] == ui("button.next", "tc")
        ]
        assert first["page_position"] == (1, total) or re.search(
            rf"第\s*1/{total}\s*頁", "\n".join(first["lines"])
        ), first["lines"]
        destinations = [
            (parsed.command, parsed.page, parsed.lang) for parsed in map(parse, buttons)
        ]
        observed[route] = {
            "total_pages": total,
            "button_count": len(buttons),
            "destinations": destinations,
        }
    return all(
        info["destinations"] == [(route, 2, "tc")] for route, info in observed.items()
    ), observed


async def baseline_tc_summary_rows(host):
    observed = {}
    patterns = {
        "voidtrader": (
            2,
            r"(?:販售清單|庫存|在售)[：:\s]*(?:共\s*)?(\d+)\s*(?:項|件)\s*[（(]([^）)]+)[）)]",
        ),
        "coda": (
            0,
            r"(?:本批為|目前批次|當前批次)[：:\s]*B\s*批\s*[｜|，,]\s*共\s*2\s*批.+?每\s*4\s*天(?:輪替|輪換|更換)",
        ),
        "parts": (0, r"可(?:取得|獲取)[：:\s]*(\d+)\s*把?\s*[｜|，,]\s*已入庫[：:\s]*(\d+)\s*把?"),
    }
    for route, (index, pattern) in patterns.items():
        reply = await baseline_reply(host, route, i18n.tc_commands()[route].examples[0])
        semantic = reply.semantic.pages[0] if reply.semantic else None
        summary = reply.lines[index] if index < len(reply.lines) else ""
        rendered = render.text_card(reply.title, reply.lines, reply.footer, semantic=semantic)
        lines = rendered.splitlines()
        shown = render._SEG_MARK_RE.sub("", summary)
        position = next((i for i, line in enumerate(lines) if line == shown), None)
        facts = re.search(pattern, shown)
        has_facts = facts is not None
        records = semantic.records if semantic else []
        if facts and route == "voidtrader":
            categories = re.findall(
                r"(武器|模組|MOD|外觀|裝飾|遺物|消耗品|組合包|禮包|其他)\s*(\d+)", facts[2]
            )
            counts = {category: int(count) for category, count in categories}
            has_facts = (
                int(facts[1]) == len(BARO_KEYS) == len(records)
                and len(categories) == len(counts)
                and counts == Counter(formatters._baro_group(row["group"]) for row in records)
            )
        elif facts and route == "parts":
            has_facts = len(records) == 8 and tuple(map(int, facts.groups())) == (
                sum(row["state"] in {"drop", "varzia"} for row in records),
                sum(row["state"] == "vaulted" for row in records),
            )
        image_kinds = []
        if has_facts and position is not None:
            with patch.object(render, "_classify_rows", wraps=render._classify_rows) as classify:
                host.renderer._render(reply.title, reply.lines, reply.footer, semantic=semantic)
            if classify.called:
                image_kinds = [
                    row["kind"] for row in classify.call_args.args[0] if row.get("li") == index
                ]
        starts_section = "section" in image_kinds or bool(position and not lines[position - 1])
        observed[route] = {
            "summary": shown,
            "has_facts": has_facts and position is not None and bool(image_kinds),
            "starts_section": starts_section,
            "image_row_kinds": image_kinds,
        }
    return all(
        row["has_facts"] and not row["starts_section"] for row in observed.values()
    ), observed


async def baseline_tc_currency(host):
    reply = await baseline_reply(host, "voidtrader", i18n.tc_commands()["voidtrader"].examples[0])
    table = reply.semantic.pages[0].tables[0]
    values = [
        [render._SEG_MARK_RE.sub("", cell) for cell in cells[index + 1 : index + 3]]
        for _, cells, header in table.members
        if not header
        for index in range(0, len(cells), 3)
        if cells[index]
    ]
    amounts = [str(300 + 25 * index) for index in range(len(BARO_KEYS))]
    assert len(values) == len(amounts), values
    return all(
        bool(re.fullmatch(rf"{amount}(?:\s*杜卡德)?", ducats))
        and bool(re.fullmatch(r"12\s*萬(?:\s*現金)?", credits))
        for amount, (ducats, credits) in zip(amounts, values, strict=True)
    ), {"prices": values}


@dataclass(frozen=True)
class BaselineProbe:
    target_stage: str
    locale: str
    run: Callable[[AuditHost], Awaitable[tuple[bool, dict]]]


BASELINE_PROBES = {
    "varzia-relic-keys": BaselineProbe("S1", "tc", baseline_varzia),
    "lua-planet-name": BaselineProbe("S1", "tc", baseline_lua),
    "unknown-entity-term": BaselineProbe("S1", "tc", baseline_unknown_term),
    "relic-source-reward-node-coverage": BaselineProbe("S1", "tc", baseline_relic_coverage),
    "en-invasion-credits": BaselineProbe("S2", "en", baseline_invasion_credits),
    "en-default-platform": BaselineProbe("S2", "en", baseline_default_platform),
    "en-ocr-diagnostics": BaselineProbe("S2", "en", baseline_ocr_messages),
    "en-engine-diagnostic": BaselineProbe("S2", "en", baseline_engine_message),
    "en-wiki-modular-note": BaselineProbe("S2", "en", baseline_wiki_modular_note),
    "en-damage-help": BaselineProbe("S2", "en", baseline_damage_help),
    "tc-arbitration-wiki": BaselineProbe("S2", "tc", baseline_tc_arbitration_wiki),
    "tc-pagination": BaselineProbe("S3", "tc", baseline_tc_pagination),
    "tc-summary-rows": BaselineProbe("S3", "tc", baseline_tc_summary_rows),
    "tc-compact-currency": BaselineProbe("S3", "tc", baseline_tc_currency),
}


async def audit_baseline_probes(args, root):
    host = AuditHost(root, AuditRenderer(root / "cards", required=True))
    prepare_player_host(host)
    rows, failed = [], False
    try:
        await import_pack(host.asset_packs, args.asset_dir, "locale-tc")
        registry = await host.locales.request()
        for name, probe in BASELINE_PROBES.items():
            enforce = bool(args.enforce_stage) and (
                BASELINE_STAGES.index(probe.target_stage)
                <= BASELINE_STAGES.index(args.enforce_stage)
            )
            try:
                host.cfg["default_language"] = probe.locale
                with i18n.use_registry(registry), i18n.use_lang(probe.locale):
                    green, observed = await probe.run(host)
                status = "GREEN" if green else f"KNOWN_DEFECT(target={probe.target_stage})"
            except Exception as exc:
                green, status = False, "PROBE_ERROR"
                observed = {"error": str(exc), "traceback": traceback.format_exc()}
            hard_failure = status == "PROBE_ERROR" or (enforce and not green)
            failed |= hard_failure
            row = {
                "probe": name,
                "target_stage": probe.target_stage,
                "status": status,
                "enforced": enforce,
                "hard_failure": hard_failure,
                "observed": observed,
            }
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    finally:
        await host.damage_engine.close()
        await host.asset_packs.close()
        await host.client._http.aclose()
    if args.artifacts:
        json_out(args.artifacts / "baseline-probes.json", rows)
    return failed


def reject_probe(error_type, call, required):
    try:
        call()
    except error_type as error:
        assert required in str(error), (required, str(error))
        return {"type": type(error).__name__, "cause": str(error)}
    raise AssertionError(f"fault escaped gate: {required}")


async def probe_missing_frozen_pack(directory, root):
    incomplete = root / "incomplete-frozen-packs"
    incomplete.mkdir()
    names = tuple(FROZEN_PACK_SHA256)
    rejected = {
        "empty": reject_probe(AssertionError, lambda: verify_frozen_packs(incomplete), names[0])
    }
    for omitted in names:
        for name in FROZEN_PACK_SHA256.keys() - {omitted}:
            (incomplete / name).symlink_to((directory / name).resolve())
        rejected[omitted] = reject_probe(
            AssertionError, lambda: verify_frozen_packs(incomplete), omitted
        )
        for child in incomplete.iterdir():
            child.unlink()
    return rejected


def pack_members(directory, name):
    _, filename = PRODUCTION_PACK_RELEASES[name]
    with zipfile.ZipFile(directory / filename) as archive:
        return {entry: archive.read(entry) for entry in archive.namelist()}


def import_probe_pack(manager, name, members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as output:
        for path, data in sorted(members.items()):
            info = zipfile.ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            output.writestr(info, data)
    archive = buffer.getvalue()
    verified = manager._descriptor(name)
    descriptor = replace(
        verified,
        archive_sha256=digest(archive),
        archive_max_bytes=len(archive),
        extracted_max_bytes=sum(map(len, members.values())),
        files={path: digest(data) for path, data in members.items()},
    )

    async def stream():
        for start in range(0, len(archive), asset_packs.BLOCK):
            yield archive[start : start + asset_packs.BLOCK]

    return descriptor, stream


async def probe_missing_ui(host, args, root):
    from scripts.build_tc_locale import locale_members

    key = "help.title"
    source = Path(os.environ.get("SDJK_TC_SOURCE", ROOT / "kb_src/asset-packs/locale-tc"))
    assert source.is_dir(), "building the negative pack requires SDJK_TC_SOURCE"
    locale_members(source, paths.PKG_DATA)
    altered = root / "missing-ui-source"
    shutil.copytree(source, altered)
    path = altered / "ui.reviewed.json"
    reviewed = json.loads(path.read_bytes())
    del reviewed[key]
    json_out(path, reviewed)
    build_rejection = reject_probe(ValueError, lambda: locale_members(altered, paths.PKG_DATA), key)

    members = pack_members(args.asset_dir, "locale-tc")
    contents = json.loads(members["ui.json"])
    del contents[key]
    members["ui.json"] = json.dumps(contents, ensure_ascii=False).encode()
    old = await host.locales.request()
    storage = root / "missing-ui-install"
    storage.mkdir()
    manager = asset_packs.AssetPackManager(storage, settings=lambda: {"asset_auto_download": False})
    try:
        name = "locale-tc"
        desc, stream = import_probe_pack(manager, name, members)
        with patch.object(manager, "_descriptor", return_value=desc):
            try:
                await manager.import_local_archive(name, stream())
            except asset_packs.AssetPackError as exc:
                assert exc.code == "invalid_locale"
                install = {"type": type(exc).__name__, "cause": exc.code}
            else:
                raise AssertionError("the invalid locale was activated")
            assert not any((storage / "assets" / name).iterdir())
            snapshot = asset_packs.PackSnapshot(
                desc.version, {path: io.BytesIO(data) for path, data in members.items()}
            )
            registration = reject_probe(
                ValueError,
                lambda: i18n._decode_locale(name, snapshot),
                key,
            )
            assert "tc" not in (await i18n.LocaleProvider(manager).request()).specs
        with i18n.use_registry(old), i18n.use_lang("tc"):
            assert i18n.format_ui(key, brand="Warframe")
        return {
            "build": build_rejection,
            "install": install,
            "registration": registration,
            "old_snapshot": "pass",
        }
    finally:
        await manager.close()


async def probe_font_decode(host, args, root):
    name = "fonts-tc"
    members = pack_members(args.asset_dir, name)
    sc = pack_members(args.asset_dir, "fonts-sc-enhanced")["NotoSansCJKsc-Bold.otf"]
    members[render._TCFonts.PROFILE["bold"]] = sc
    with host.asset_packs.open_pack_snapshot(name) as snapshot:
        correct = render._TCFonts.decode(snapshot)
    storage = root / "bad-font-install"
    storage.mkdir()
    manager = asset_packs.AssetPackManager(storage, settings=lambda: {"asset_auto_download": False})
    try:
        desc, stream = import_probe_pack(manager, name, members)
        with patch.object(manager, "_descriptor", return_value=desc):
            await manager.import_local_archive(name, stream())
            with manager.open_pack_snapshot(name) as snapshot:
                decode = reject_probe(
                    ValueError, lambda: render._TCFonts.decode(snapshot), "TC font face"
                )
    finally:
        await manager.close()
    command = i18n.tc_commands()["status"].examples[0] + " -tc -t"
    descriptor = host.asset_packs._descriptor(name)
    control = await player_replay(
        host, "status", command, "tc", args.artifacts, label="font-control"
    )
    verify_tc_draws(control, descriptor)
    # The control has already cached TC Bold at these sizes.
    host.renderer.force_faces = replace(
        correct, bold=sc, bold_cmap=render._tc_cmap(sc), _cache=render._FontSizeCache()
    )
    try:
        bad = await player_replay(
            host, "status", command, "tc", args.artifacts, label="font-mutant"
        )
        assert bad["images"], "injected Bold must be drawn before the negative audit is evaluated"
        drawing = reject_probe(
            AssertionError, lambda: verify_tc_draws(bad, descriptor), "actual font face"
        )
        assert "Noto Sans CJK SC" in drawing["cause"], drawing
    finally:
        host.renderer.force_faces = None
    return {"decode": decode, "drawing": drawing}


async def probe_mesa(host, args):
    command = 'wm "Mesa Prime Set" 藍圖 -r -t -tc'
    correct_name = "Mesa Prime 藍圖"
    expected_id = MESA_BLUEPRINT["game_ref"]
    slug = MESA_BLUEPRINT["url_name"]

    def check(row, actual):
        host.client.wm_orders.assert_awaited_with(slug, "pc")
        assert row["images"] and correct_name in row["title"], (
            "wm title identity",
            expected_id,
            actual,
            slug,
            row["images"],
            "title",
            row["title"],
        )

    prepare_mesa_market(host)
    positive = await player_replay(host, "wm", command, "tc", args.artifacts, label="mesa-control")
    check(positive, expected_id)
    mutant_id = "/Lotus/Powersuits/Cowgirl/MesaPrime"
    prepare_mesa_market(host, {**MESA_BLUEPRINT, "game_ref": mutant_id})
    host.client.wm_orders.reset_mock()
    mutant = await player_replay(host, "wm", command, "tc", args.artifacts, label="mesa-mutant")
    return reject_probe(AssertionError, lambda: check(mutant, mutant_id), "wm title identity")


async def probe_timezone_labels():
    """同一套校验兼容地区时区与固定偏移，拒绝错配和正文中的英文串。"""

    def check(row):
        return tc_field_findings(row, ({}, {}, {}), [])

    for zone in ("Etc/UTC", "Asia/Shanghai", "America/Argentina/Buenos_Aires", "UTC+05:30"):
        for route, prefix in (("checklist", ""), ("today", "PC · ")):
            footer = prefix + zone
            row = {
                "route": route,
                "zone_label": zone,
                "platform": "pc",
                "footer": footer,
                "title": "",
                "lines": [],
                "text": [f"任務清單\n\n—— {footer}\n\n文字顯示"],
                "actions": [],
                "terms": [],
                "pages": [{"texts": [{"value": footer}]}],
            }
            assert not check(row), (route, zone)
            wrong = check({**row, "footer": prefix + "UTC"})
            assert any(x["kind"] == "timezone_mismatch" for x in wrong), wrong
            extra = check({**row, "pages": [{"texts": [{"value": footer + " leaked"}]}]})
            assert any(x["kind"] == "english_ui" for x in extra), extra
            plain = check({**row, "text": [f"—— {footer} leaked"]})
            assert any(x["kind"] == "english_ui" for x in plain), plain
            if "/" in zone:
                body = check({**row, "lines": [zone]})
                assert any(x["kind"] == "english_ui" for x in body), body
    watermark = f"{render.CARD_BRAND} {render.WATERMARK_VERSION}"
    invalid = check({**row, "lines": [watermark + " leaked"]})
    assert any(item["kind"] == "english_ui" for item in invalid), invalid
    extra = check({**row, "pages": [{"texts": [{"value": watermark + " leaked"}]}]})
    assert any(item["kind"] == "english_ui" for item in extra), extra
    return "wrong timezone, unrelated English and misplaced zone rejected"


async def probe_perita_node(host):
    # 改成另一个真实节点，词条仍然可读，只有逐项核对来源才能识别错误。
    ok, control = await baseline_relic_coverage(host)
    assert ok and control["perita_sources"], control
    with patch.dict(drops._PERITA_NODE_KEYS, Ooid="NodeMobileDefenseName"):
        ok, observed = await baseline_relic_coverage(host)
    assert not ok and observed["missing_source_slots"] == observed["unmatched_perita_nodes"] > 0, (
        observed
    )
    return observed["missing_source_examples"]


async def probe_quote(host, args):
    key = "/Lotus/Language/Primes/CraftingComponent_AkjagaraPrimeBarrel"
    command = i18n.tc_commands()["relic"].examples[0] + " -tc -t"

    def check(row):
        records = [record for page in row["semantic_records"] for record in page]
        record = next(item for item in records if item["reward"].get("language_key") == key)
        assert record["chance"] == 0, record
        assert any(item["platinum"] is None for item in records), records
        expected, actual = 8, record["platinum"]
        assert actual == expected, f"relic {key} platinum expected={expected}, actual={actual}"
        assert any(
            "8p" in [call["value"] for call in table["drawn"]]
            for table in table_data(row)
            if "0%" in table["cells"]
        ), "8p must also be drawn on the zero-chance row"

    build_card = formatters.fmt_relic_rewards
    chances = {f"/Lotus/Language/{name}": chance for name, _, _, chance in RELIC_REWARDS}

    def fixture_chances(relic, slots, *args, **kwargs):
        return build_card(
            relic,
            [
                {**slot, "chance": chances.get(slot["identity"].get("language_key"))}
                for slot in slots
            ],
            *args,
            **kwargs,
        )

    prices = price_map(stable=True)
    prices.identities[key] = {**prices.identities[key], "plat": 0}
    with patch.object(formatters, "fmt_relic_rewards", fixture_chances):
        control = await player_replay(
            host, "relic", command, "tc", args.artifacts, label="quote-control"
        )
        check(control)
        with patch.object(host.client, "ducats_price_map", AsyncMock(return_value=prices)):
            bad = await player_replay(
                host, "relic", command, "tc", args.artifacts, label="quote-mutant"
            )
    return reject_probe(AssertionError, lambda: check(bad), "expected=8, actual=0")


async def audit_negative_probes(args, root):
    work = root / "probes"
    work.mkdir()
    renderer = AuditRenderer(work / "cards", False)
    renderer.observe_font_draws = True
    manager = asset_packs.AssetPackManager(work, settings=lambda: {"asset_auto_download": False})
    await import_pack(manager, args.asset_dir, "locale-tc")
    await import_pack(manager, args.asset_dir, "fonts-tc")
    registry = await i18n.LocaleProvider(manager).request()
    with i18n.use_registry(registry), i18n.use_lang("tc"):
        host = AuditHost(work, renderer)
        prepare_player_host(host)
        report = {}
        try:
            for name, probe in (
                ("missing_frozen_pack", lambda: probe_missing_frozen_pack(args.asset_dir, root)),
                ("missing_ui", lambda: probe_missing_ui(host, args, root)),
                ("mesa_blueprint", lambda: probe_mesa(host, args)),
                ("bold_face", lambda: probe_font_decode(host, args, root)),
                ("zero_quote", lambda: probe_quote(host, args)),
                ("perita_node", lambda: probe_perita_node(host)),
                ("timezone_labels", probe_timezone_labels),
            ):
                try:
                    report[name] = {"pass": True, "rejection": await probe()}
                except Exception as exc:
                    report[name] = {
                        "pass": False,
                        "cause": str(exc),
                        "traceback": traceback.format_exc(),
                    }
                print(name, json.dumps(report[name], ensure_ascii=False), flush=True)
        finally:
            await host.client._http.aclose()
            await host.damage_engine.close()
            await host.asset_packs.close()
            await manager.close()
    if args.artifacts:
        json_out(args.artifacts / "negative-probes.json", report)
    return not all(row["pass"] for row in report.values())


async def audit(args, root):
    report = []
    failures = []
    output = args.artifacts
    if output:
        output.mkdir(parents=True, exist_ok=True)
    try:
        for index, lang in enumerate(args.locales.split(",")):
            with i18n.use_lang(lang):
                work = root / lang
                work.mkdir()
                renderer = AuditRenderer(work / "cards", args.require_shipped_fonts)
                host = AuditHost(work, renderer)
                try:
                    if args.asset_dir and not args.require_shipped_fonts:
                        await replay(host, "wiki", CASES["wiki"][lang == "en"], lang, None)
                        renderer.assert_fonts(False)
                        renderer.pages.clear()
                        receipts = [
                            await import_pack(host.asset_packs, args.asset_dir, pack)
                            for pack in PACKS
                        ]
                        if output:
                            (output / f"import-{lang}.json").write_text(
                                json.dumps(receipts, indent=2)
                            )
                        await asyncio.to_thread(renderer.refresh_asset_fonts)
                        renderer.assert_fonts(True)
                        view = await asyncio.to_thread(wiki_intro.load_view, host.asset_packs)
                        assert view and tuple(map(len, view.table)) == (13046, 36430, 1414)
                        assert (
                            await asyncio.to_thread(wiki_intro.load_view, host.asset_packs) is view
                        )
                    assert (
                        set(COMMAND_ALIASES)
                        == set(host._build_routes())
                        == set(CASES)
                        == set(BASELINE_EXPECTATIONS)
                    )
                    assert len(CASES) == 66
                    order = [
                        "dun",
                        "scan",
                        *(route for route in CASES if route not in {"dun", "scan"}),
                    ]
                    for route in order:
                        if args.route and route not in {*args.route, "scan", "dun"}:
                            continue
                        cases = {"main": CASES[route], **EXTRA_CASES.get(route, {})}
                        for label, commands in cases.items():
                            try:
                                with (
                                    patch.object(
                                        host.client,
                                        EMPTY_CASES[route][0],
                                        AsyncMock(return_value=[]),
                                    )
                                    if label == "empty"
                                    else nullcontext()
                                ):
                                    row = await replay(
                                        host,
                                        route,
                                        commands[lang == "en"],
                                        lang,
                                        output,
                                        label=label,
                                    )
                                verify_business(row)
                                if lang == "zh" and label == "main":
                                    verify_zh_structure(
                                        row,
                                        player=False,
                                        enhanced=bool(
                                            args.asset_dir and not args.require_shipped_fonts
                                        ),
                                    )
                                report.append(row)
                                print(
                                    f"[PASS] {lang}/{route}/{label} {len(row['images'])} PNG",
                                    flush=True,
                                )
                            except Exception as exc:
                                failures.append(
                                    {
                                        "route": route,
                                        "case": label,
                                        "lang": lang,
                                        "cause": str(exc),
                                        "traceback": traceback.format_exc(),
                                    }
                                )
                                print(
                                    f"[FAIL] {lang}/{route}/{label} {type(exc).__name__}: {exc}",
                                    flush=True,
                                )
                    if not args.route:
                        verify_community(host)
                        pressure_cases(renderer, lang, report, output)
                    if index == 0 and not args.route:
                        await review_regressions(host, failures, output)
                finally:
                    await host.damage_engine.close()
                    await host.asset_packs.close()
                    await host.client._http.aclose()
        compare_locales(report)
        for row in report:
            for page in row["pages"]:
                if page["missing"]:
                    failures.append(
                        {
                            "route": row["route"],
                            "lang": row["lang"],
                            "page": page["file"],
                            "missing": page["missing"],
                        }
                    )
        if args.comparisons:
            await verify_asset_requests(args.asset_dir, root / "auto-assets", output)
            await compare_images(args.comparisons, args.asset_dir, root / "comparisons")
    except Exception as exc:
        failures.append({"route": "gate", "cause": str(exc), "traceback": traceback.format_exc()})
        print(f"[FAIL] gate {type(exc).__name__}: {exc}", flush=True)
    finally:
        if output:
            write_report(output, report, failures)
    scope = Counter(row["lang"] for row in report if row["case"] == "main")
    print("基础路由通过", dict(scope), "用例", len(report), "失败", len(failures), "必测跳过 0")
    return bool(failures)


def seed_rotations(root):
    rotations = json.loads((paths.PKG_DATA / "rotations.json").read_text(encoding="utf-8"))
    for name, rows in [
        ("tenet", rotations["tenet"]["items"]),
        ("coda", [row for batch in rotations["coda"]["batches"] for row in batch]),
    ]:
        rotations[name]["valence_snapshot"] = NOW.isoformat()
        for i, row in enumerate(rows[:-1]):
            row.update(element=("heat", "cold")[i % 2], bonus=31.5 + i)
    (root / "rotations.json").write_text(json.dumps(rotations), encoding="utf-8")


def inventory_callsites(path, *, scope=None):
    """列出工作树的显示候选点及仍需复核的归属，输出保留基线坐标。"""
    from collections import defaultdict, deque
    import subprocess

    from audit_domains import RENDER_DOMAINS, scanned, unit

    phase2_routes = set(CASES) - set(PHASE_1B_1)
    phase2_modules = {
        "damage_calc",
        "damage_engine",
        "loadout_ocr",
        "portable_riven",
        "riven_analysis",
        "riven_ocr_reader",
        "riven_pools",
        "riven_rating",
        "riven_sale",
        "scan",
        "vision",
    }
    file_groups = {
        "natahgasa": ("natahgasa",),
        "plan_cards": ("today",),
        "plan_sources": ("today",),
        "rotation_snapshots": ("tenet", "coda", "acrichis", "natahgasa"),
        "weekly_shops": ("acrichis", "natahgasa"),
        "daily": (
            "cetus",
            "timers",
            "fissures",
            "sortie",
            "archon",
            "voidtrader",
            "dailydeals",
            "alerts",
            "invasions",
            "nightwave",
            "news",
            "synthtargets",
            "construction",
            "voidstorms",
            "events",
            "conclave",
            "primevault",
            "clanrewards",
            "flashsales",
        ),
        "rotations": ("incarnon", "tenet", "coda", "acrichis"),
        "fissure_view": ("fissures",),
        "arbitration": ("arbitration", "arbtable"),
        "arbi": ("arbitration", "arbtable", "timers", "dun"),
        "baro": ("voidtrader",),
        "tents": ("bounty",),
        "dun": ("dun",),
        "progress": (
            "calendar",
            "deeparchimedea",
            "temporalarchimedea",
            "steelpath",
            "slivershop",
            "descendia",
            "incursions",
        ),
        "relic": ("relic", "parts", "openrelic", "farm"),
        "drops": ("relic", "parts", "openrelic", "farm"),
        "market": ("wm", "wr", "rm", "rank", "trend", "ducats"),
        "market_contacts": ("wm", "wr", "rm", "xh"),
        "riven_listings": ("wr", "rm"),
        "riven_quotes": ("wr", "rm", "xh"),
        "riven_limits": ("ranges", "riventraits"),
        "riven_modes": ("analysis", "disposition", "riventraits", "ranges"),
        "trend": ("trend",),
        "player": ("drops", "wfplan", "checklist", "today", "foundry", "mastery"),
        "player_tools": ("drops", "checklist", "today", "foundry", "mastery"),
        "player_cards": ("drops", "checklist", "today"),
        "player_storage": ("checklist", "foundry", "mastery"),
        "digest": ("checklist", "foundry", "mastery"),
        "checklist": ("checklist", "today"),
        "today": ("today",),
        "collection": ("foundry", "mastery"),
        "collection_cards": ("foundry", "mastery"),
        "collection_catalog": ("foundry", "mastery"),
        "collection_links": ("foundry", "mastery"),
        "collection_request": ("foundry", "mastery"),
        "collection_store": ("foundry", "mastery"),
        "drop_display": ("drops",),
        "drop_index": ("drops",),
        "drop_item_names": ("drops",),
        "drop_locations": ("drops",),
        "drop_rates": ("drops",),
        "drop_results": ("drops",),
        "drop_shops": ("drops",),
        "drop_terms": ("drops",),
        "mod_search": ("drops",),
        "directory": ("drops", "wfplan", "checklist", "today", "foundry", "mastery"),
        "inline_session": ("drops", "checklist", "today", "foundry", "mastery"),
        "catalog": ("wfplan",),
        "chat": ("wfplan",),
        "language": ("wfplan",),
        "planner": ("wfplan",),
        "search": ("wiki", "translate"),
        "wiki_intro": ("wiki",),
    }
    public_modules = {
        "card_document",
        "card_fonts",
        "card_text",
        "fissure_snapshot",
        "loadout_session",
        "studio_compare",
        "engine_scope",
        "push",
        "messaging",
        "progenitor_replay",
        "source_network",
        "store",
        "studio_arcanes",
        "studio_builds",
        "studio_catalog",
        "studio_entries",
        "studio_formation",
        "studio_research",
        "studio_rivens",
        "tau_terms",
        "panel_status",
        "webpanel",
        "display_time",
        "ui_messages",
    }
    main_tree = ast.parse((ROOT / "main.py").read_bytes())
    registered = {
        value.attr: key.value
        for table in ast.walk(main_tree)
        if isinstance(table, ast.Dict)
        for key, value in zip(table.keys, table.values)
        if isinstance(key, ast.Constant)
        and key.value in CASES
        and isinstance(value, ast.Attribute)
        and value.attr.startswith("_h_")
    }

    # 具名入口覆盖非路由发送。公共出口也可能被 1B-2 处理器调用。
    public_entrypoints = {
        "on_message",
        "_h_help",
        "_daily_digest",
        "_deliver",
        "_expire_sweep",
        "_flush_pending",
        "_send_once",
        "_send_guarded",
        "_poll",
        "_reply_actions",
        "_action_text",
        "_build_content_results",
        "_handle_admin",
        "_menu_text",
        "send_queue_position",
    }
    # 解析、数据、宿主适配与后台维护模块的实际调用者。跨模块动态注册的服务没有
    # 一条独立玩家路由，清册仍记录它们的消费者。
    infrastructure = {
        "api_client": "WarframeClient：查询处理器、PushDaemon 和运行期刷新任务",
        "asset_packs": "AssetPackManager：locale/font 安装、面板资源导入与缓存",
        "base": "Reply / err_card：查询处理器和 on_message",
        "calculators": "_h_valence 和轮换卡片",
        "data_registry": "数据面板和 scripts/run_checks.py health",
        "diagnostics": "远征运维摘要",
        "feeds": "远征按需市场行情及裂隙查询",
        "de_worldstate": "WarframeClient.worldstate、各路由格式器和 PushDaemon",
        "display_time": "查询卡片和 PushDaemon 的时区格式选项",
        "formatters": "core.commands 下的查询处理器和 PushDaemon",
        "game_terms": "业务字段和命令参数解析器",
        "i18n": "LocaleProvider、插件路由入口和后台推送",
        "matching": "WarframeClient、遗物和 Wiki 查询及深度计算",
        "messaging": "WarframeSDJK.on_message、结果发送和按钮回放",
        "parser": "WarframeSDJK.on_message、订阅筛选和面板填充",
        "paths": "运行期目录、JsonStore 和资源读写入口",
        "push": "PushDaemon.tick、到期提醒与重投队列",
        "qq_media": "Messaging 的 QQ 原生图片发送路径",
        "render": "ImageRenderer 和 Reply 图文发送入口",
        "request_queue": "请求并发保护以及排队提示的调用者",
        "riven": "RivenCommands 的市场和深度计算路由",
        "store": "GroupStore、SubscriptionStore、管理指令和 PushDaemon",
        "ui_messages": "ui、format_ui 和语言资产构建器",
        "panel_status": "本地面板的数据来源、有效期和只读健康检查",
        "webpanel": "本地面板和页面预览入口",
        "wiki_misc": "WikiMiscCommands 的资料、融合和伤害查询",
    }
    phase2_modules.update(
        {
            "local_ocr",
            "local_ocr_install",
            "local_ocr_worker",
            "pips",
            "portable_install",
            "vision_compare",
        }
    )
    files = scanned(ROOT)
    modules = {path.relative_to(ROOT).as_posix(): ast.parse(path.read_bytes()) for path in files}
    definitions = {}
    by_name = defaultdict(set)
    for file, tree in modules.items():
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                site = (file, node.name)
                by_name[node.name].add(site)
                definitions.setdefault(site, node)

    # 归属以注册处理器为起点，沿同文件或唯一名称的实际函数调用传播。无法静态确认的
    # 宿主动态注册点继续按具名消费者登记，避免把共用处理误判成只属于深度计算。
    calls = {}
    for site, node in definitions.items():
        targets = set()
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            references = [child.func]
            if getattr(child.func, "attr", "") in {"to_thread", "create_task", "gather"}:
                references.extend(child.args)
            for expr in references:
                name = getattr(expr, "id", getattr(expr, "attr", None))
                options = by_name.get(name, ())
                local = (site[0], name)
                if local in options:
                    targets.add(local)
                elif len(options) == 1:
                    targets.update(options)
        calls[site] = targets

    origins = defaultdict(set)
    for method, route in registered.items():
        queue = list(by_name[method])
        reached = set()
        while queue:
            site = queue.pop()
            if site in reached:
                continue
            reached.add(site)
            origins[site].add(route)
            queue.extend(calls[site] - reached)

    catalog_keys = set(_FIELDS)

    # 逐表达式绑定调用方，函数内新增的文案仍会进入待复核清单。
    reviewed_consumers = {
        ("plan_cards", "reply", "literal_fstring"): (
            "限时计划标题、分钟合计和复制步骤，均按简英繁三项完整传给 localized",
            {
                "f'{n} 分钟作战计划'": 1,
                "f'{n}-minute mission plan'": 1,
                "f'{n} 分鐘作戰計畫'": 1,
                "f'预计 {used} 分钟 · 余 {left} 分钟'": 1,
                "f'Est. {used} min · {left} min free'": 1,
                "f'預計 {used} 分鐘 · 餘 {left} 分鐘'": 1,
                "f'第 {i} 步'": 2,
                "f'Step {i}'": 1,
            },
        ),
        ("plan_sources", "_linked", "literal_fstring"): (
            "该行的遗物与节点先按玩家语言取名，后按三语模板排列",
            {
                "f'若有{name}，可在 {node} 开启'": 1,
                "f'Open {name} at {node} if owned'": 1,
                "f'若有{name}，可於 {node} 開啟'": 1,
            },
        ),
        ("plan_sources", "_targets", "literal_fstring"): (
            "缺件计数附到三语计划说明，缺件大于零时才显示",
            {
                "f'你关注的目标还缺 {missing} 件，先查遗物来源'": 1,
                "f'{missing} missing on your watchlist. Check relic sources first'": 1,
                "f'關注目標還缺 {missing} 件，先查遺物來源'": 1,
            },
        ),
        ("api_client", "_community_cache_key", "literal_fstring"): (
            "社区 HTTP 缓存内部键，包含可选的来源代次和文件名，不进入消息",
            {"f'community:{generation}:{name}'": 1, "f'community:{name}'": 1},
        ),
        ("api_client", "_match_wm_display_name", "literal_fstring"): (
            "将 DE 英文名称映射到 WM 套装精确查找键",
            {"f'{english} Set'": 1},
        ),
        ("natahgasa", "parse_natahgasa_wares", "literal_fstring"): (
            "英文货单的第二种及后续材料模板参数名，仅用于解析",
            {"f'currency{idx}'": 1, "f'cost{idx}'": 1},
        ),
        ("natahgasa", "correction_conflict.groups", "upstream_name_fallback"): (
            "按上游名比较已知商品的价格列数，不进入卡片",
            {"row.get('en') or row['name']": 1},
        ),
        ("weekly_shops", "natahgasa_document", "upstream_name_fallback"): (
            "快照中保存商品与材料的英文查表键，展示时由 fmt_natahgasa_week 选择语言",
            {"it.get('en') or ''": 1, "c.get('en') or ''": 1},
        ),
        ("natahgasa", "wares_values.name", "upstream_name_fallback"): (
            "内部比较同一期货单，按上游名排序，不用于显示",
            {"row.get('en') or row['name']": 1},
        ),
        ("host/fissure_view", "handle", "language_comparison"): (
            "历史卡动作绑定快照语言，原语言不可用时拒绝操作",
            {"locales.normalize(data['lang']) != data['lang']": 1},
        ),
        ("asset_packs", "_pack_status", "literal_fstring"): (
            "面板按清单匹配的 ZIP 文件名，固定格式供离线导入校验前选择资源",
            {"f'{desc.pack_id}-{desc.version}.zip'": 1},
        ),
        ("asset_packs", "_locale_display", "language_comparison"): (
            "面板语言元数据的资产清单字段校验",
            {
                "row.keys() != {'id', 'config_value', 'html_lang', 'native_name', 'font_pack_id', 'download_hint'}": 1
            },
        ),
        ("game_terms", "_tc_name_lookup", "literal_fstring"): (
            "将繁中 Prime 前缀或简写归一成官方名称索引键",
            {"f'{base} Prime'": 1, "f'{alias} Prime'": 1},
        ),
        ("api_client", "nearmiss_riven_weapons", "upstream_name_fallback"): (
            "用于本地 OCR 近似匹配的候选中文索引，显示使用武器身份",
            {
                "w.get('zh') or ''": 1,
            },
        ),
        ("api_client", "riven_family", "upstream_name_fallback"): (
            "WM 家族查询的英文键，最终显示由 _riven_name 和 weapon_label 取词",
            {
                "weapon.get('en') or ''": 1,
            },
        ),
        ("api_client", "riven_price_reference", "literal_fstring"): (
            "查询回执的内部样本范围元数据，玩家行情用 _riven_analysis_price 的数值结果和审校注脚",
            {
                "f'查询返回样本中的可见、未关闭一口价；非成交价，不代表全市场；中位数取最低{RIVEN_RT_TOP_PRICES}条有效样本。'": 1,
            },
        ),
        ("calculators", "valence_fusion", "literal_fstring"): (
            "旧计算器错误字段，仅 _h_valence 的简中分支读取，TC 错误用 valence.unknown_element",
            {
                "f'无法识别元素：{a_elem}/{b_elem}（支持 {known}）'": 1,
            },
        ),
        ("commands/riven", "_review_riven_lines", "literal_fstring"): (
            "提示中的数值格式符",
            {"f'g'": 1},
        ),
        ("commands/riven", "_riven_analysis_actions", "literal_fstring"): (
            "wr 按钮回放指令",
            {"f\"wr {query_name} {' '.join(words)}\"": 1},
        ),
        ("commands/riven", "_resolve_riven_weapon", "upstream_name_fallback"): (
            "kitgun_mode_class 的本地身份，与显示文案分离",
            {
                "_c.get('en') or _c.get('zh') or ''": 1,
                "weapon.get('en') or weapon.get('zh') or ''": 1,
            },
        ),
        ("commands/riven", "_riven_splice_details", "upstream_name_fallback"): (
            "family_members 按库内英文身份查找",
            {"weapon.get('en') or ''": 1},
        ),
        ("commands/riven", "_h_disposition._row", "literal_fstring"): (
            "倾向家族表的已本地化武器名与数值列",
            {
                "f'.2f'": 2,
            },
        ),
        ("commands/riven", "_h_disposition._scale", "literal_fstring"): (
            "倾向家族表的原倾向与缩放因子",
            {
                "f'.2f'": 2,
            },
        ),
        ("commands/riven", "_h_riven_ranges", "upstream_name_fallback"): (
            "family_members 查裂罅池身份，名称走 _riven_name",
            {
                "item.get('en') or ''": 1,
            },
        ),
        ("commands/riven", "_h_riven_splice", "upstream_name_fallback"): (
            "kitgun_mode_class 查武器类别，名称走 _riven_name",
            {
                "weapon.get('en') or weapon.get('zh') or ''": 1,
            },
        ),
        ("commands/riven", "_riven_analysis_price.query", "upstream_name_fallback"): (
            "riven_market_weapon 的查询键，返回数值行情",
            {
                "weapon.get('zh') or weapon.get('en') or weapon.get('url_name') or ''": 1,
            },
        ),
        ("commands/scan", "_extract_loadout_from_image._one", "literal_fstring"): (
            "传给配装视觉 provider 的会话 ID",
            {
                "f'sdjk-loadout-{_uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_fit_scan_image", "literal_fstring"): (
            "Vision provider 接收的图像 data URL",
            {
                "f'data:image/{fmt.lower()};base64,{new_b64}'": 1,
            },
        ),
        ("commands/scan", "_partial_scan_reply", "literal_fstring"): (
            "用审校标签排出已读面板数值",
            {
                "f'g'": 1,
            },
        ),
        ("commands/scan", "_read_damage_rows", "literal_fstring"): (
            "传给伤害面板补读 provider 的会话 ID",
            {
                "f'sdjk-rows-{_uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_read_equipment_tiles", "literal_fstring"): (
            "传给装备区补读 provider 的会话 ID",
            {
                "f'sdjk-tiles-{uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_read_scan_focus", "literal_fstring"): (
            "effective_vision_prompt 的任务键、provider 会话和调试追踪 ID",
            {
                "f'scan_{part}'": 2,
                "f'sdjk-focus-{uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_read_scan_recovery", "literal_fstring"): (
            "传给补读 provider 的会话 ID",
            {
                "f'sdjk-recovery-{uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_read_slot_capacities", "literal_fstring"): (
            "传给逐槽容量补读 provider 的会话 ID",
            {
                "f'sdjk-capacity-{uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_read_unconfirmed_slots", "literal_fstring"): (
            "传给未确认槽位补读 provider 的会话 ID",
            {
                "f'sdjk-slot-focus-{uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/scan", "_read_weapon_title", "literal_fstring"): (
            "传给武器标题补读 provider 的会话 ID",
            {
                "f'sdjk-title-{_uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/vision", "_extract_riven_from_image", "language_comparison"): (
            "视觉 provider 的属性转录提示词语言",
            {
                "i18n.current_lang() == 'zh'": 1,
            },
        ),
        ("commands/vision", "_first_valid_image", "literal_fstring"): (
            "解码后交给视觉 provider 的 data URL 头部",
            {
                "f'data:{mime};base64,'": 1,
            },
        ),
        ("commands/vision", "_vision_race_json._one", "literal_fstring"): (
            "视觉竞速 provider 的会话 ID",
            {
                "f'sdjk-{tag}-{_uuid.uuid4().hex[:8]}'": 1,
            },
        ),
        ("commands/vision", "riven_json_prompt", "language_comparison"): (
            "从简英内置版本选模型读卡提示词，提示词不经 Reply 返回",
            {
                "i18n.current_lang() == 'zh'": 1,
            },
        ),
        ("commands/wiki_misc", "_damage_reply", "language_comparison"): (
            "按内建语种筛选帮助条目，每个出现在 TC 的帮助行都通过审校 UI ID",
            {
                "i18n.current_lang() != 'en'": 4,
                "i18n.current_lang() == 'en'": 1,
            },
        ),
        ("commands/wiki_misc", "_dmg_en_toks", "literal_fstring"): (
            "伤害子解析器内部归一化等级 token",
            {
                "f'{low}级'": 1,
            },
        ),
        ("damage_calc", "_apply_alt_form", "language_comparison"): (
            "旧简中强制触发状态走 TYPE_ZH，TC 通过 _ty 取 DE 类型",
            {
                "i18n.current_lang() == 'zh'": 1,
            },
        ),
        ("damage_calc", "_apply_incarnon_form", "language_comparison"): (
            "旧简中强制触发状态走 TYPE_ZH，TC 通过 _ty 取 DE 类型",
            {
                "i18n.current_lang() == 'zh'": 1,
            },
        ),
        ("damage_calc", "_apply_panel_overrides", "language_comparison"): (
            "回显进化选择的输入 token，旧列表分隔与模式用词，TC 类型由 _ty 取 DE 字段",
            {
                "i18n.current_lang() == 'zh'": 5,
            },
        ),
        ("damage_calc", "_best_by_name", "upstream_name_fallback"): (
            "同名候选排序的最短名称键，不返回构造字符串",
            {
                "r.get('zh') or r.get('name')": 1,
            },
        ),
        ("damage_calc", "_eligible_mods", "upstream_name_fallback"): (
            "MOD 特例表和装配限制查表键，展示使用 _zh_or_name",
            {
                "mod.get('name') or mod.get('zh')": 1,
            },
        ),
        ("damage_calc", "apply_galvanized_stacks", "literal_fstring"): (
            "镀层展示拼接官方 MOD、属性与数值",
            {
                "f'.1f'": 1,
            },
        ),
        ("damage_calc", "apply_galvanized_stacks", "upstream_name_fallback"): (
            "galv_mods 匹配键",
            {
                "m.get('zh') or m.get('name')": 1,
            },
        ),
        ("damage_calc", "_parse_args", "upstream_name_fallback"): (
            "独立引擎排除的旧 arcane_texts",
            {
                "rec.get('zh') or rec['name']": 1,
            },
        ),
        ("damage_calc", "calculate_for_card", "language_comparison"): (
            "未支持形态的旧简英名称回落及英文射速小写，TC 名称走 _zh_or_name/attack_rate_label",
            {
                "i18n.current_lang() == 'zh'": 4,
            },
        ),
        ("damage_calc", "card_lines", "language_comparison"): (
            "旧简中列排版及镀层比对键，TC 名称和属性由 _zh_or_name、_ty、_seg_name 生成，数值和富文本按列拼接",
            {
                "i18n.current_lang() != 'zh'": 1,
                "i18n.current_lang() == 'zh'": 6,
            },
        ),
        ("damage_calc", "card_lines", "literal_fstring"): (
            "旧简中列排版及镀层比对键，TC 名称和属性由 _zh_or_name、_ty、_seg_name 生成，数值和富文本按列拼接",
            {
                "f'.0f'": 8,
                "f'.2f'": 2,
                "f'g'": 3,
            },
        ),
        ("damage_calc", "card_lines", "upstream_name_fallback"): (
            "旧简中列排版及镀层比对键，TC 名称和属性由 _zh_or_name、_ty、_seg_name 生成，数值和富文本按列拼接",
            {
                "m.get('zh') or m.get('name')": 2,
                "v.get('zh') or v.get('name', '')": 1,
            },
        ),
        ("damage_calc", "find_enemy_exact", "language_comparison"): (
            "把锁定的敌人语言键通过 language_term 转为查询同一实体的匹配值",
            {
                "_norm(language_term(key, 'tc').text) == q": 1,
            },
        ),
        ("damage_engine", "_policy_error", "is_en"): (
            "网络策略错误使用稳定原因码；运行时按语言选择该原因对应的中文或英文提示",
            {"i18n.is_en()": 1},
        ),
        ("damage_engine", "", "literal_fstring"): (
            "独立引擎安装器使用的 release tag 和下载地址常量",
            {
                "f'portable-{PORTABLE_FINGERPRINT}'": 1,
                "f'{REPO}/tree/{PORTABLE_TAG}'": 1,
            },
        ),
        ("damage_engine", "search_request", "literal_fstring"): (
            "独立引擎本机二进制执行路径",
            {
                "f'target/release/{NAME}'": 1,
            },
        ),
        ("damage_engine", "_install", "literal_fstring"): (
            "安装任务诊断与独立引擎本机二进制执行路径",
            {
                "f'{phase}失败（{exc}）'": 1,
                "f'{phase}失败（{type(exc).__name__}）'": 1,
                "f'target/release/{NAME}'": 1,
            },
        ),
        ("damage_engine", "_install_portable", "literal_fstring"): (
            "便携引擎安装诊断写入 EngineService.error，面板按任务阶段显示审校状态",
            {
                "f'完整模拟引擎安装未完成（{exc}）'": 1,
            },
        ),
        ("damage_engine", "_panel_damage_lines", "literal_fstring"): (
            "以已本地化的伤害类型填充伤害量与占比列",
            {
                "f',.1f'": 1,
            },
        ),
        ("damage_engine", "_request", "literal_fstring"): (
            "本机引擎 HTTP Authorization 头值",
            {
                "f'Bearer {token}'": 1,
            },
        ),
        ("damage_engine", "_scan_context_candidates", "literal_fstring"): (
            "识卡复算候选字典使用的进化层级键",
            {
                "f\"tier{code.split('-', 1)[0]}\"": 1,
                "f\"tier{tier['tier']}\"": 1,
            },
        ),
        ("damage_engine", "_target", "literal_fstring"): (
            "custom_enemies 的机器测试靶身份；玩家标签单独由 engine.target.test_target_base_health 或官方名称生成",
            {
                "f'{faction} test target'": 1,
            },
        ),
        ("damage_engine", "binary", "literal_fstring"): (
            "EngineService 的本地编译产物路径",
            {
                "f'target/release/{NAME}'": 1,
            },
        ),
        ("damage_engine", "installed", "literal_fstring"): (
            "判断 EngineService 编译产物是否存在的本地路径",
            {
                "f'target/release/{NAME}'": 1,
            },
        ),
        ("damage_engine", "_portable_http", "literal_fstring"): (
            "本机引擎 HTTP 调用地址",
            {
                "f'http://127.0.0.1:{port}{path}'": 1,
            },
        ),
        ("damage_engine", "portable_target_enemy", "literal_fstring"): (
            "引擎请求目标结构的 faction 枚举值",
            {
                "f\"RK_{target['faction'].upper()}_FACTION\"": 1,
            },
        ),
        ("drops", "relic_source_lines", "literal_fstring"): (
            "合并原始地区、节点、轮次查询记录；TC 由 _h_relic 调 place_tc 解析节点身份及审校轮次",
            {
                "f\"{h}（{'/'.join(rots[h])}轮）\"": 1,
            },
        ),
        ("formatters", "_riven_price_lines._p", "literal_fstring"): (
            "裂罅报价表白金数字单元",
            {
                "f'g'": 1,
                "f'{v:g}p'": 1,
            },
        ),
        ("formatters", "_riven_range_text", "literal_fstring"): (
            "词条范围的区间、百分比和倍率格式",
            {
                "f'.2f'": 4,
            },
        ),
        ("formatters", "_splice_cells", "literal_fstring"): (
            "融合结果表的词条标签强调标记",
            {
                "f'⟦v⟧{out_zh}⟦/v⟧ '": 1,
            },
        ),
        ("formatters", "_splice_num", "literal_fstring"): (
            "融合结果表的数值精度",
            {
                "f'.0f'": 1,
                "f'.1f'": 1,
            },
        ),
        ("formatters", "_splice_value", "literal_fstring"): (
            "融合结果表的派系伤害倍率",
            {
                "f'.2f'": 1,
            },
        ),
        ("formatters", "_timer_when", "literal_fstring"): (
            "简中计时辅助；TC 的 i18n.is_en 分支调用 _in_en，再进入 time.starts_in",
            {
                "f\"{cd} 后{_TIMER_START_WORD.get(name, '开始')}\"": 1,
            },
        ),
        ("formatters", "dps_removal_label", "literal_fstring"): (
            "拆下装备后的 DPS 和百分比变化及颜色标记",
            {
                "f'+.1f'": 1,
                "f',.{decimals}f'": 1,
                "f'{dps} · ⟦n⟧0.0%⟦/n⟧'": 1,
            },
        ),
        ("formatters", "fmt_cetus", "literal_fstring"): (
            "各周期旧简中行；TC 的 i18n.is_en 兼容分支调用已审校 cycles.row",
            {
                "f'· {name}{S}{state}{S}剩余 {left}'": 1,
            },
        ),
        ("formatters", "fmt_riven_analysis", "literal_fstring"): (
            "裂罅分析的已本地化词条标签及偏差、分位、倍率拼接",
            {
                "f'+.1f'": 2,
                "f'g'": 1,
            },
        ),
        ("formatters", "fmt_riven_ranges", "literal_fstring"): (
            "区间列的审校组合与官方词条标签外观，保留数字格式和富文本",
            {
                "f'⟦v⟧{label}⟦/v⟧'": 1,
            },
        ),
        ("formatters", "fmt_riven_splice", "literal_fstring"): (
            "配方表三项已本地化的词条与富文本标记",
            {
                "f'· ⟦v⟧{zh(out, kind)}⟦/v⟧\\u3000⟦w⟧{zh(a, kind)}⟦/w⟧\\u3000⟦w⟧{zh(b, kind)}⟦/w⟧'": 1,
            },
        ),
        ("formatters", "fmt_synth_targets", "literal_fstring"): (
            "旧简中研究变体键；TC 已由 fmt_synth_targets 的官方字段分支返回",
            {
                "f'{_base_zh}·研究版'": 1,
            },
        ),
        ("formatters", "fmt_void_trader", "literal_fstring"): (
            "旧简中到达倒计时；TC 已由 fmt_void_trader 的官方字段分支返回",
            {
                "f\"剩余 {countdown(trader.get('activation', ''))}\"": 1,
            },
        ),
        ("formatters", "riven_type_cn", "is_en"): (
            "_h_disposition._cls 的简英类别表，TC 已走 splice_class_name",
            {
                "i18n.is_en()": 1,
            },
        ),
        ("formatters", "splice_class_name", "is_en"): (
            "旧简英武器类别辅助；TC 在前置分支返回 DE 类别键",
            {
                "i18n.is_en()": 1,
            },
        ),
        ("loadout_ocr", "", "literal_fstring"): (
            "_UPGRADE_MOD_SLOTS 供像素槽位匹配，_NOTE_EN_PATTERNS 由 _display_note 的旧英文分支调用",
            {
                "f'; rank {m[1]} counted from pips'": 1,
                "f'Capacity still has several compatible ranks {m[1]}; awaiting independent pixel evidence'": 1,
                "f'Weapon \"{m[1]}\" was not found in the weapon database'": 1,
                "f'mod-{row}-{col}'": 1,
                "f'{m[1]} pips do not match the capacity candidates {m[2]} (slot ignored)'": 1,
            },
        ),
        ("loadout_ocr", "_effect_text", "literal_fstring"): (
            "旧简中卡片加成辅助，TC 在 card_lines 走 _tc_effect_text",
            {
                "f\"派系×{eff['faction_mul']:g}\"": 1,
                "f\"连续投掷伤害 +{eff['throw_dmg']:g}%/层\"": 1,
                "f\"重击时暴击几率 ×{eff['heavy_crit_mult']:g}\"": 1,
                "f'+g'": 3,
                "f'g'": 3,
                "f'（最多 {_st} 层）'": 1,
            },
        ),
        ("loadout_ocr", "_effect_text_en", "literal_fstring"): (
            "旧英文卡片加成辅助，TC 在 card_lines 走 _tc_effect_text",
            {
                "f\"Faction x{eff['faction_mul']:g}\"": 1,
                "f\"Heavy Attack Critical Chance x{eff['heavy_crit_mult']:g}\"": 1,
                "f\"Throw Damage per stack +{eff['throw_dmg']:g}%\"": 1,
                "f' (max {_st} stacks)'": 1,
                "f'+g'": 4,
                "f'g'": 3,
            },
        ),
        ("loadout_ocr", "_incarnon_names", "upstream_name_fallback"): (
            "_panel_base_weapon 用于判定武器是否具应感形态的检索集合",
            {
                "it.get('en') or ''": 1,
            },
        ),
        ("loadout_ocr", "_mod_summary_names", "language_comparison"): (
            "汇总所用旧名称键；TC 值从 _mod_display_name 取官方词",
            {
                "i18n.current_lang() == 'zh'": 1,
            },
        ),
        ("loadout_ocr", "_mod_totals", "upstream_name_fallback"): (
            "旧名称是统计索引，TC 的 card_lines 从已匹配 MOD 身份显示或单独标为原始辨识",
            {
                "item.get('zh') or item['raw']": 2,
            },
        ),
        ("loadout_ocr", "_panel_base_weapon", "upstream_name_fallback"): (
            "名字用于应感库成员判定；面板补录数字由 scan.panel 审校模板格式化",
            {
                "weapon.get('zh') or ''": 1,
            },
        ),
        ("loadout_ocr", "_panel_conflict_reasons", "literal_fstring"): (
            "面板冲突的诊断串，TC 质检卡由 _quality_message 使用原因码",
            {
                "f'面板{labels.get(field, field)}同指标读数存在冲突'": 1,
            },
        ),
        ("loadout_ocr", "_panel_structure_reasons.inspect", "literal_fstring"): (
            "面板字段结构诊断，_quality_message 从 panel_structure 等原因码获取显示",
            {
                "f'{label}字段{detail}'": 1,
            },
        ),
        ("loadout_ocr", "_pips_rank", "literal_fstring"): (
            "像素与容量不符的识别证据；TC 槽位显示未确认状态与独立原始观察",
            {
                "f'豆子 {n_here} 颗与容量候选 {sorted(set(candidates))} 不符（已忽略该格）'": 1,
            },
        ),
        ("loadout_ocr", "_rank_text", "literal_fstring"): (
            "_card_rank_text 在旧简中分支输出容量和等级；TC 有专用模板",
            {
                "f'{head}→{rank}级'": 1,
            },
        ),
        ("loadout_ocr", "_rank_text_en", "literal_fstring"): (
            "_card_rank_text 在旧英文分支输出容量和等级；TC 有专用模板",
            {
                "f'{head}→Rank {rank}'": 1,
            },
        ),
        ("loadout_ocr", "_slot_arcane", "upstream_name_fallback"): (
            "槽位识别记录保存机器查询名和 name_en，显示交由 _slot_name",
            {
                "rec.get('zh') or rec['name']": 1,
            },
        ),
        ("loadout_ocr", "_slot_label", "language_comparison"): (
            "槽位内部行号；仅简中替换为上/下，TC 取 scan.card_lines.row_slot",
            {
                "i18n.current_lang() == 'zh'": 1,
            },
        ),
        ("loadout_ocr", "_tc_effect_text", "literal_fstring"): (
            "追加官方词条/元素标签后的数值、百分比和单位",
            {
                "f'+g'": 3,
            },
        ),
        ("loadout_ocr", "_verify_scan_coverage", "literal_fstring"): (
            "快照完整度核验使用卡库 Arcane 类别标识",
            {
                "f'{category} Arcane'": 1,
            },
        ),
        ("loadout_ocr", "analyze", "literal_fstring"): (
            "OCR 结构化观察数值和旧诊断串；TC 由 _display_note/_quality_message 映射提示，名称由 _mod_display_name 取词",
            {
                "f\"×{c['max_stacks']}层）\"": 1,
                "f\"⚠️ 互斥家族 {fam}：{'、'.join(zs)} —— 游戏里只能装一张，若截图确实如此请人工核对（加成可能重复计了）\"": 1,
                "f\"名称按代码{how}匹配：「{name}」→「{rec.get('zh') or rec.get('name')}」，请核对原图\"": 1,
                "f\"名称未读全，候选「{rec.get('zh') or rec.get('name')}」尚未确认\"": 1,
                "f\"武器库里没找到「{out['weapon_query']}」\"": 1,
                "f\"；豆子计数 {item['rank']} 级\"": 1,
                "f'g'": 3,
                "f'⚠ 反推基础{_lab} {_v * 100:g}% 与库内基础 {_libv * 100:g}% 差 3 倍以上 —— 面板暴击/触发两行疑似读串，建议重发截图'": 1,
                "f'像素豆数 {_observed_count} 与容量/数字颜色候选 {_color_candidates} 冲突，两路均未定级'": 1,
                "f'容量与豆子一致（{_pr} 级，{_psrc}）'": 1,
                "f'豆子计数 {_pr} 级（{_psrc}）—— 容量反推本为 {rank} 级，已采信豆子（容量有多种解读时以豆子为准）'": 1,
                "f'豆子计数 {_pr} 级（{_psrc}）；容量未唯一定级'": 1,
            },
        ),
        ("loadout_ocr", "analyze", "upstream_name_fallback"): (
            "OCR 结构化观察数值和旧诊断串；TC 由 _display_note/_quality_message 映射提示，名称由 _mod_display_name 取词",
            {
                "item.get('zh') or item.get('raw')": 1,
                "item.get('zh') or item.get('raw') or ''": 1,
                "rec.get('zh') or rec.get('name')": 2,
            },
        ),
        ("loadout_ocr", "card_lines", "language_comparison"): (
            "简中分支使用内建字段，TC 分支从匹配的武器、MOD 和元素身份取词，面板只拼装已审校的字段和数值",
            {
                "i18n.current_lang() == 'zh'": 2,
            },
        ),
        ("loadout_ocr", "card_lines", "literal_fstring"): (
            "简中分支使用内建字段，TC 分支从匹配的武器、MOD 和元素身份取词，面板只拼装已审校的字段和数值",
            {
                "f',.1f'": 1,
                "f'.0f'": 1,
                "f'.2f'": 1,
                "f'g'": 4,
            },
        ),
        ("loadout_ocr", "card_lines", "upstream_name_fallback"): (
            "简中分支使用内建字段，TC 分支从匹配的武器、MOD 和元素身份取词，面板只拼装已审校的字段和数值",
            {
                "(w or {}).get('name') or (w or {}).get('zh')": 1,
                "(w or {}).get('zh') or (w or {}).get('name')": 1,
                "v.get('zh') or v.get('name', '')": 1,
            },
        ),
        ("loadout_ocr", "infer_rank", "literal_fstring"): (
            "容量候选的旧诊断文字；TC 卡面由 _card_rank_text 使用确认状态与数值",
            {
                "f'容量仍有多个兼容等级 {candidates}，等待独立像素证据'": 1,
            },
        ),
        ("loadout_ocr", "verify_coordinate_slots", "upstream_name_fallback"): (
            "像素证据绑定 MOD 识别记录，_slot_name 用已确认实体展示",
            {
                "rec.get('zh') or rec['name']": 1,
            },
        ),
        ("loadout_ocr", "verify_upgrade_slots", "upstream_name_fallback"): (
            "槽位证据绑定 MOD/赋能识别记录供 _slot_name 和引擎复算",
            {
                "arcane.get('zh') or arcane['name']": 1,
                "rec.get('zh') or rec['name']": 1,
            },
        ),
        ("local_ocr", "recognize", "literal_fstring"): (
            "返回本地 OCR 失败诊断；TC 紫卡入口只公开审校的失败原因与资源提示",
            {
                "f'本地 OCR 识别失败：{exc}'": 1,
            },
        ),
        ("local_ocr_install", "_run", "literal_fstring"): (
            "OCR 安装器后台失败细节，面板按安装任务状态显示",
            {
                "f'准备失败：{exc}'": 1,
            },
        ),
        ("local_ocr_install", "_run.prepare", "literal_fstring"): (
            "OCR 安装器验证资源时的后台进度诊断和文件名",
            {
                "f\"校验/准备冻结资源：{entry['filename']}\"": 1,
            },
        ),
        ("local_ocr_install", "start", "literal_fstring"): (
            "模型包清单失败的安装状态，面板按固定安装状态取审校文案",
            {
                "f'冻结清单不可用：{exc}'": 1,
            },
        ),
        ("local_riven_ocr/base_worker", "recognition_state", "literal_fstring"): (
            "OCR 子进程的采信依据，玩家出口按识别状态走审校提示",
            {
                "f'第 {index + 1} 条词名或语义对应证据不满足整名唯一匹配'": 1,
            },
        ),
        ("local_riven_ocr/weapon_identity", "load_catalog", "literal_fstring"): (
            "本地 OCR 身份表装载器的内部结构错误与文件路径清单",
            {
                "f'权威表结构不可用: {type(exc).__name__}: {exc}'": 1,
            },
        ),
        ("local_riven_ocr/weapon_name_normalize", "normalize_weapon_name", "literal_fstring"): (
            "本地 OCR 数值可行性决策树的诊断原因",
            {
                "f'数值校验异常: {type(exc).__name__}'": 1,
            },
        ),
        ("main", "", "literal_fstring"): (
            "AstrBot @register 的插件宿主描述字段",
            {
                "f'{BRAND} · 世界状态、市场行情、遗物规划与配装工具'": 1,
            },
        ),
        ("main", "_run_admin_command", "literal_fstring"): (
            "语言管理旧简中回放指令字符串，TC 使用 TC_LANGUAGE_COMMAND",
            {
                "f'.语言 {value}'": 1,
            },
        ),
        ("matching", "family_of", "upstream_name_fallback"): (
            "去重名键消费于武器家族成员索引，调用者再按身份取显示名",
            {
                "e.get('url_name') or normalize(e.get(zh) or e.get(en) or '')": 1,
            },
        ),
        ("matching", "resolve_weapon_name", "upstream_name_fallback"): (
            "匹配返回身份而非临时 WM slug 比对键",
            {
                "p.get('url_name') or ''": 1,
            },
        ),
        ("pips", "_polarity_templates", "literal_fstring"): (
            "Image.open 读取极性图标训练模板的路径",
            {
                "f'{name}.png'": 1,
            },
        ),
        ("pips", "_render_slot_tiles", "literal_fstring"): (
            "裁图编号报给视觉模型，再由 verify_upgrade_slots 对回原槽",
            {
                "f'T{index + 1}'": 1,
                "f'tile-{index + 1}'": 1,
            },
        ),
        ("pips", "detect_layout", "literal_fstring"): (
            "坐标 OCR 的检测几何和槽位 ID",
            {
                "f'frame-{index}'": 1,
                "f'rank-line-{row_index}-{column_index}'": 1,
                "f'side-frame-{y0}-{a}'": 1,
                "f'upper-rank-slot-{top}-{left}'": 1,
            },
        ),
        ("pips", "upgrade_slots", "literal_fstring"): (
            "供 verify_upgrade_slots/_slot_label 定位的物理槽位 ID",
            {
                "f'mod-{row_number}-{column}'": 1,
            },
        ),
        ("portable_install", "unpack", "literal_fstring"): (
            "独立引擎归档内的清单路径",
            {
                "f'data/export/{data_version}/incarnon_defaults.json'": 1,
            },
        ),
        ("portable_riven", "_attack_mode_name", "is_en"): (
            "_mode_label 的旧简英武器模式名；TC 先用 riven_rating.mode_label",
            {
                "is_en()": 1,
            },
        ),
        ("portable_riven", "_live_trait_summary", "literal_fstring"): (
            "单项裂罅词条推荐的官方名称、百分比和强调样式",
            {
                "f'+.1f'": 1,
                "f'· ⟦w⟧{label}⟦/w⟧  '": 1,
            },
        ),
        ("portable_riven", "_fixed_build_lines", "literal_fstring"): (
            "配卡表槽位序号的两位数格式",
            {
                "f'02d'": 1,
            },
        ),
        ("portable_riven", "_live_trait_rows", "literal_fstring"): (
            "引擎评分字段 shown_、pct_ 加枚举后缀",
            {
                "f'pct_{suffix}'": 1,
                "f'shown_{suffix}'": 1,
            },
        ),
        ("portable_riven", "_mod_gains.fetch", "literal_fstring"): (
            "重复模拟的磁盘缓存名和引擎 unsupported 原因码",
            {
                "f\"weapon-mod-mechanic-unmodeled:{mod['path']}\"": 1,
                "f'{disk_key}.json'": 1,
            },
        ),
        ("portable_riven", "_polarity_label", "literal_fstring"): (
            "给卡面渲染器使用的极性图标标记，名称由官方极性词源选择",
            {
                "f'⟦pol:{key}⟧{name}'": 1,
            },
        ),
        ("portable_riven", "_reference_build", "literal_fstring"): (
            "固定配装参考结果的磁盘路径及内存去重键",
            {
                "f'portable-build:{damage_engine.portable_endpoint_key(port)}:{identity}'": 1,
                "f'{identity}.json'": 1,
            },
        ),
        ("portable_riven", "_reference_traits", "literal_fstring"): (
            "词条参考模拟结果的磁盘路径及内存去重键",
            {
                "f'portable-traits:{damage_engine.portable_endpoint_key(port)}:{identity}'": 1,
                "f'{identity}.json'": 1,
            },
        ),
        ("portable_riven", "_tc_weapon_panel", "literal_fstring"): (
            "官方伤害类型标签的占比和面板数值",
            {
                "f',.1f'": 1,
            },
        ),
        ("portable_riven", "analyze", "literal_fstring"): (
            "配卡模拟结果的 TTL 缓存键",
            {
                "f'portable-result:{damage_engine.portable_endpoint_key(port)}:{identity}'": 1,
            },
        ),
        ("portable_riven", "build_riven", "literal_fstring"): (
            "裂罅模拟配装结果的 TTL 缓存键",
            {
                "f'portable-riven-build:{damage_engine.portable_endpoint_key(port)}:{identity}'": 1,
            },
        ),
        ("portable_riven", "_evolution_identity", "literal_fstring"): (
            "DE 进化特性的资源路径",
            {
                "f'{path}/evolution/{code}'": 1,
            },
        ),
        ("portable_riven", "trait_lines", "literal_fstring"): (
            "词条趋势的审校标签、百分比及颜色标记",
            {
                "f'+.1f'": 1,
                "f'⟦w⟧{label}⟦/w⟧ ⟦{color}⟧{gain:+.1f}%⟦/{color}⟧'": 1,
                "f'⟦w⟧{title}⟦/w⟧'": 1,
            },
        ),
        ("push", "_pause_or_purge", "literal_fstring"): (
            "_purge_umo 的 WARNING 日志理由，不进入订阅消息",
            {
                "f'暂停 {PAUSE_PURGE_SECS // 86400} 天仍发送失败'": 1,
            },
        ),
        ("render", "_fmt_num", "literal_fstring"): (
            "卡片组件的数值精度",
            {
                "f'.1f'": 1,
            },
        ),
        ("render", "_ranges_cells._cell_mark", "literal_fstring"): (
            "区间表单元格的渲染强调标记",
            {
                "f'⟦w⟧{v}⟦/w⟧'": 1,
            },
        ),
        ("riven_analysis", "fmt_value", "literal_fstring"): (
            "裂罅词条数值的距离、时间和百分比单位",
            {
                "f'g'": 4,
                "f'{v:g}m'": 1,
                "f'{v:g}s'": 1,
            },
        ),
        ("riven_pools", "family_entry", "literal_fstring"): (
            "裂罅池的 name: 家族索引键",
            {
                "f'name:{family_root}'": 1,
                "f'name:{low}'": 1,
            },
        ),
        ("riven_rating", "", "literal_fstring"): (
            "伤害词条后缀到引擎伤害类型的模块映射",
            {
                "f'{kind}_damage'": 1,
            },
        ),
        ("riven_rating", "_trait_amount", "literal_fstring"): (
            "词条矩阵的倍率及单位",
            {
                "f'+.1f'": 1,
                "f'.2f'": 1,
            },
        ),
        ("riven_rating", "trait_matrix", "literal_fstring"): (
            "官方词条标签、卡面值、百分比单元和颜色标记",
            {
                "f' ⟦n⟧({amounts[mode]})⟦/n⟧'": 1,
                "f'+.1f'": 2,
                "f'.1f'": 1,
                "f'⟦n⟧{value}⟦/n⟧'": 1,
                "f'⟦w⟧{name}⟦/w⟧'": 1,
                "f'⟦y⟧{change:+.1f}%⟦/y⟧'": 1,
            },
        ),
        ("riven_rating", "weapon_label", "upstream_name_fallback"): (
            "英文名用于同实体 ID/精确索引匹配，TC 只返回官方词或审校缺名",
            {
                "weapon.get('name') or weapon.get('en') or weapon.get('nameEn') or ''": 1,
            },
        ),
        ("search", "wiki_title", "literal_fstring"): (
            "查 Wiki 标题与 URL 的简中索引键，玩家标题由 Wiki 回复本地化",
            {
                "f'{m.group(1)}赋能'": 1,
            },
        ),
        ("vision_compare", "run_comparison", "literal_fstring"): (
            "用于视觉渠道诊断的 provider 会话 ID",
            {
                "f'sdjk-compare-{uuid.uuid4().hex}'": 1,
            },
        ),
    }
    reviewed_consumers = {
        key: (
            reason,
            {
                ast.dump(ast.parse(expr, mode="eval").body): count
                for expr, count in expressions.items()
            },
        )
        for key, (reason, expressions) in reviewed_consumers.items()
    }

    class Visitor(ast.NodeVisitor):
        def __init__(self, file, tree=None):
            self.file = file
            self.unit = unit(file)
            self.stack = []
            self.parents = []
            self.rows = []
            self.reviewed_uses = Counter()
            self.module_key_bindings = defaultdict(set)
            self.func_key_bindings = []
            if tree is not None:
                for stmt in tree.body:
                    if isinstance(stmt, ast.Assign):
                        keys = {
                            c.value
                            for c in ast.walk(stmt.value)
                            if isinstance(c, ast.Constant)
                            and isinstance(c.value, str)
                            and c.value in catalog_keys
                        }
                        if keys:
                            for tgt in stmt.targets:
                                if isinstance(tgt, ast.Name):
                                    self.module_key_bindings[tgt.id].update(keys)
                    elif (
                        isinstance(stmt, ast.AnnAssign)
                        and isinstance(stmt.target, ast.Name)
                        and stmt.value
                    ):
                        keys = {
                            c.value
                            for c in ast.walk(stmt.value)
                            if isinstance(c, ast.Constant)
                            and isinstance(c.value, str)
                            and c.value in catalog_keys
                        }
                        if keys:
                            self.module_key_bindings[stmt.target.id].update(keys)

        def visit(self, node):
            self.parents.append(node)
            try:
                return super().visit(node)
            finally:
                self.parents.pop()

        @staticmethod
        def tc_guard(test):
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
                verdict = Visitor.tc_guard(test.operand)
                return not verdict if verdict is not None else None
            if isinstance(test, ast.Call):
                name = getattr(test.func, "attr", getattr(test.func, "id", ""))
                if name == "uses_tc_pack":
                    return True
            return None

        def legacy_branch(self):
            for parent, child in zip(self.parents, self.parents[1:]):
                if isinstance(parent, ast.IfExp):
                    verdict = self.tc_guard(parent.test)
                    if (verdict is True and child is parent.orelse) or (
                        verdict is False and child is parent.body
                    ):
                        return True
                if isinstance(parent, ast.If):
                    verdict = self.tc_guard(parent.test)
                    if (verdict is True and child in parent.orelse) or (
                        verdict is False and child in parent.body
                    ):
                        return True
                for suite in ("body", "orelse", "finalbody"):
                    siblings = getattr(parent, suite, None)
                    if not isinstance(siblings, list) or child not in siblings:
                        continue
                    if any(
                        isinstance(prior, ast.If)
                        and self.tc_guard(prior.test) is True
                        and isinstance(prior.body[-1], ast.Return)
                        for prior in siblings[: siblings.index(child)]
                    ):
                        return True
            return False

        @staticmethod
        def _is_non_prose_fstring(node: ast.JoinedStr) -> bool:
            """常量段去掉富文本标记、标点与单字母单位后缀后不含自然语言词与汉字。"""
            for part in node.values:
                if not isinstance(part, ast.Constant) or not isinstance(part.value, str):
                    continue
                cleaned = re.sub(r"⟦/?[a-z]+(?::[^⟧]*)?⟧", "", part.value)
                cleaned = re.sub(r"\b(?:px|ms|vs|s|m|h|d|p|X|UTC|PC|HTTP)\b", "", cleaned)
                if re.search(r"[\u3400-\u9fff]|[A-Za-z]{2,}", cleaned):
                    return False
            return True

        @staticmethod
        def _is_protocol_or_key_fstring(node: ast.JoinedStr, file: str) -> bool:
            text = "".join(
                p.value
                for p in node.values
                if isinstance(p, ast.Constant) and isinstance(p.value, str)
            )
            if any(
                tok in text
                for tok in (
                    "http://",
                    "https://",
                    "/Lotus/",
                    "/orders/",
                    "/items/",
                    "/v2/",
                    "wmv1:",
                    "wmv2:",
                    "ws-fallback",
                    "steel-incursions:",
                    "asset:",
                    "challenge:",
                    "bounty:",
                    "node:",
                    "menu_",
                    ".language ",
                    "warframe-sdjk/",
                    "HTTP ",
                    ".json",
                    ".png",
                    ".otf",
                    ".tmp",
                    ".bak-",
                    ".cleanup-",
                    ".install-",
                    "&cb=",
                    "_send_",
                    "_language",
                    "_window",
                    "Cycle",
                    "Tent",
                    "ArchonCrystal",
                    "MissionVariant_",
                    "Condition_",
                    "PersonalMod_",
                    "CoHProtoframe",
                    "LEDGER|",
                    "![Warframe卡片",
                )
            ):
                return True
            if file == "core/push.py" and any(
                text.startswith(prefix)
                for prefix in (
                    "night-",
                    "day-",
                    "vallis-",
                    "cambion-",
                    "earth-",
                    "duviri-",
                    "goal-",
                    "in-",
                    "out-",
                    "sortie-",
                    "archon-",
                    "arbi-",
                    "sp-",
                    "steel-",
                    "sliver-",
                    "bounty-",
                    "rot-",
                    "pv-",
                    "cal-",
                    "nw-",
                    "deal-",
                )
            ):
                return True
            return False

        def internal_consumer(self, node, kind, phase=None):
            if self.legacy_branch():
                return "由繁中资源守卫证明仅供内建简中、英文或未装包兼容路径读取"
            if kind == "L":
                return None
            if kind == "render_text":
                if node.args and not isinstance(node.args[-1], ast.Constant):
                    return "Pillow 绘制接收调用者传入的已格式化字段，逐字绘制另由矩阵取证"
                if (
                    getattr(node.func, "attr", "") == "text"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value == "0"
                ):
                    return "成交量柱状图零基准数字刻度"
                if (
                    getattr(node.func, "attr", "") == "textbbox"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value == "国Ag"
                ):
                    return "Pillow 字体度量样本，仅测量基线与行高，不绘制到画布"
            for parent in reversed(self.parents[:-1]):
                if isinstance(parent, ast.Raise) and kind == "literal_fstring":
                    return "内部异常消息（对外出口经 public_error_text 脱敏与多语映射）"
                if not isinstance(parent, ast.Call):
                    continue
                caller = ast.unparse(parent.func)
                leaf = caller.rsplit(".", 1)[-1]
                if leaf in {
                    "debug",
                    "info",
                    "warning",
                    "error",
                    "exception",
                    "critical",
                } and any(value in caller for value in ("log.", "logger.", "self.log.")):
                    return caller + " 日志"
                if leaf in {
                    "compile",
                    "fullmatch",
                    "search",
                    "sub",
                    "match",
                } and caller.startswith("re."):
                    return caller + " 解析模式"
                if leaf in {
                    "read_path",
                    "load_table",
                    "_fetch_json",
                    "_cached_fetch",
                    "urljoin",
                    "_wm_v2",
                    "worldstate",
                    "_load_file",
                    "urlsplit",
                    "quote",
                    "with_suffix",
                    "with_name",
                    "getattr",
                    "_request",
                    "print",
                }:
                    return caller + " 路径、缓存键或上游协议"
                if kind == "literal_fstring" and leaf in {
                    "ui",
                    "format_ui",
                    "term",
                    "language_term",
                    "game_label",
                    "language_text_zh",
                    "text_cn",
                    "faction_name",
                    "official_item_display",
                    "format_time",
                }:
                    return caller + " 国际化键、官方资源键或模板参数"
            review_key = (
                self.unit.removeprefix("core/").removesuffix(".py"),
                ".".join(self.stack),
                kind,
            )
            if audited := reviewed_consumers.get(review_key):
                reason, expressions = audited
                if limit := expressions.get(expression := ast.dump(node)):
                    usage = (*review_key, expression)
                    self.reviewed_uses[usage] += 1
                    if self.reviewed_uses[usage] <= limit:
                        return reason
            if (
                self.unit == "core/studio_compare.py"
                and kind == "literal_fstring"
                and ".".join(self.stack) in {"compare.describe", "compare.describe_bonus"}
            ):
                return "配卡对比只拼接已翻译的目录名、百分数及层数；见 test_loadout_studio"
            if self.unit == "core/engine_scope.py" and kind == "locale_subscript":
                return "engine_scope.cast_notice 三语能力提示映射"
            if phase != "1b-1":
                return None
            func = self.stack[0] if self.stack else ""
            if kind in {"language_comparison", "locale_subscript", "is_en"}:
                if self.unit in {
                    "core/i18n.py",
                    "core/game_terms.py",
                    "core/ui_messages.py",
                    "host/webpanel.py",
                    "core/wiki_intro.py",
                    *RENDER_DOMAINS,
                    "core/card_document.py",
                    "core/parser.py",
                    "core/drops.py",
                    "core/search.py",
                    "core/display_time.py",
                    "core/store.py",
                    "core/messaging.py",
                    "core/arbi.py",
                    "core/baro.py",
                    "core/calculators.py",
                    "core/checklist.py",
                    "core/collection.py",
                    "core/collection_cards.py",
                    "core/collection_catalog.py",
                    "core/collection_links.py",
                    "core/drop_display.py",
                    "core/drop_index.py",
                    "core/drop_item_names.py",
                    "core/drop_locations.py",
                    "core/drop_results.py",
                    "core/drop_shops.py",
                    "core/drop_terms.py",
                    "core/engine_scope.py",
                    "core/mod_search.py",
                    "core/player_cards.py",
                    "core/player_tools.py",
                    "core/progenitor_replay.py",
                    "core/riven_modes.py",
                    "core/studio_arcanes.py",
                    "core/studio_builds.py",
                    "core/studio_compare.py",
                    "core/studio_catalog.py",
                    "core/studio_entries.py",
                    "core/studio_formation.py",
                    "core/studio_research.py",
                    "core/studio_rivens.py",
                    "core/tau_terms.py",
                    "core/tents.py",
                    "core/today.py",
                }:
                    return f"{self.unit} 基础设施或非 TC 路径语言控制表达式"
                if self.unit == "core/api_client.py":
                    return "WarframeClient 语言选择或非 TC 错误/上游分派（TC 已由 uses_tc_pack 先行分支）"
                if self.unit in {
                    "core/de_worldstate.py",
                    "core/formatters.py",
                    "core/push.py",
                    "main.py",
                } or self.unit.startswith("core/commands/"):
                    return f"{self.unit}:{func} 1B-1 已审语言分派控制（TC 走 uses_tc_pack/ui 分支）"
                return None
            if kind == "upstream_name_fallback":
                if self.unit == "core/api_client.py":
                    return "WarframeClient 上游表构建、模糊匹配索引与内部名称规范化"
                if self.unit == "core/commands/market.py":
                    return "市场查表键、英文私聊指令或已由 tc_wm_display 覆盖的回落名"
                if self.unit == "core/commands/riven.py" and func == "_h_xh":
                    return "玄骸挂单密语英文武器名回退"
                if self.unit == "core/commands/rotations.py":
                    return "轮换条目键提取，最终展示经 official_item_display 走官方多语"
                if self.unit == "core/commands/wiki_misc.py":
                    return "Wiki 查表与链接构造键，展示标题经 _wiki_localize 处理"
                if self.unit == "core/formatters.py" and func in {
                    "_item_name",
                    "rotation_item_name",
                    "fmt_acrichis",
                    "fmt_natahgasa_week",
                }:
                    return (
                        "物品官方键查找，展示经 language_term 或 official_item_display 走官方多语"
                    )
                if self.unit == "core/search.py":
                    return "灰机 Wiki 页面标题查表键"
                if self.unit == "core/wiki_intro.py":
                    return "wiki_intro 仅限 zh/en 路径（TC 由 card_for 与 wiki_misc 守卫隔离）"
                return None
            if kind == "literal_fstring":
                if self._is_non_prose_fstring(node):
                    return "纯数值、单位、标点或富文本标记拼接，无自然语言文案"
                if self._is_protocol_or_key_fstring(node, self.unit):
                    return "URL、资源键、缓存键、事件去重键或协议标识"
                if self.unit == "core/expedition/feeds.py" and func == "read":
                    return "远征只读市场 API 路径，不出现在卡片中"
                if self.unit == "core/expedition/diagnostics.py" and func in {
                    "host_checks",
                    "report",
                }:
                    return "远征控制台健康摘要，只含版本与统计量，不用于聊天卡片"
                if self.unit in {"host/webpanel.py", "host/panel_status.py"}:
                    return "本地管理面板后端路由与管理状态描述，面板 UI 多语另由 panel.json 与 Chrome 验收"
                if self.unit in {
                    "core/data_registry.py",
                    "core/market_contacts.py",
                    "core/riven_listings.py",
                    "core/riven_quotes.py",
                    "core/source_network.py",
                    "core/store.py",
                    "core/arbi.py",
                    "core/tau_terms.py",
                    "core/commands/trend.py",
                    "core/commands/player.py",
                    "core/collection_cards.py",
                    "core/collection_links.py",
                    "core/drop_display.py",
                    "core/drop_index.py",
                    "core/drop_locations.py",
                    "core/drop_shops.py",
                    "core/engine_scope.py",
                    "core/mod_search.py",
                    "core/player_cards.py",
                    "core/progenitor_replay.py",
                    "core/studio_arcanes.py",
                    "core/studio_builds.py",
                    "core/studio_compare.py",
                    "core/studio_catalog.py",
                    "core/studio_entries.py",
                    "core/studio_formation.py",
                    "core/studio_research.py",
                    "core/studio_rivens.py",
                    "core/today.py",
                    "core/expedition/chat.py",
                    "core/expedition/language.py",
                }:
                    return f"{self.unit} 命令行诊断、网络代理、多语玩家工具/挂单/走势文案或双语术语映射表"
                if self.unit == "core/wiki_intro.py":
                    return "wiki_intro 仅限 zh/en 内部辅助（TC 入口已由 uses_tc_pack 守卫隔离）"
                if self.unit in RENDER_DOMAINS and func in {"", "_card_slug"}:
                    return "ImageRenderer 品牌水印常量"
                if self.unit == "core/rotation_snapshots.py" and func in {
                    "_weekly_window_ok",
                    "community_acrithis_ok",
                    "community_natahgasa_ok",
                    "natahgasa_items_ok",
                }:
                    return "轮换输入校验诊断，不作为玩家可见字段"
                if self.unit == "core/api_client.py" and func in {
                    "_public_error_text_en",
                    "_weekly_window_ok",
                    "community_static_ok",
                    "community_acrithis_ok",
                    "community_natahgasa_ok",
                    "natahgasa_items_ok",
                    "parse_natahgasa_wares",
                    "probe_data_source",
                    "_adopt_acrichis_source",
                    "_adopt_natahgasa_source",
                    "refresh_community_static",
                    "localize_variant_en",
                    "_fetch_json",
                    "fetch_via_flaresolver",
                    "_crawl_riven_realtime",
                    "_refresh_valence_locked",
                }:
                    return f"core/api_client.py:{func} 上游探测/英文专用错误或内部校验文本"
                if self.unit == "core/formatters.py" and func in {
                    "",
                    "_dur_en",
                    "_listing_summary",
                    "_pool_name_en",
                    "_pool_key_en",
                    "fmt_ducat_junk",
                    "fmt_rank_table",
                    "fmt_trend",
                    "fmt_void_storms",
                    "fmt_wm_orders",
                    "relic_en_key",
                }:
                    return f"core/formatters.py:{func} 非 TC 英文辅助、三语分支、遗留常量或已封装计时参数"
                if self.unit == "core/drops.py" and func in {"place_en", "relic_reward_lookup"}:
                    return "drops 英文查询别名构造"
                if self.unit == "core/parser.py" and func in {"parse_wm", "describe"}:
                    return "parser 内部指令词形或 TimeWindow 非 TC 时段格式"
                if self.unit == "core/de_worldstate.py" and func in {"", "_solaris_supplement_job"}:
                    return "de_worldstate 英文专用补档或内部映射常量"
                if self.unit == "core/commands/market.py" and func in {
                    "_h_wm",
                    "_h_wr",
                    "_h_rm",
                    "_wr_veiled",
                }:
                    return "市场游戏内 /w 私聊英文模板"
                if self.unit == "core/commands/wiki_misc.py" and func in {
                    "_wiki_reply",
                    "_wiki_local_reply",
                    "_en_wiki_url",
                    "_wiki_tc_structured_lines",
                }:
                    return (
                        "Wiki 链接构造、内部词条键或仅 zh/en 回复模板（TC 走 _wiki_official_reply）"
                    )
                if self.unit == "core/commands/arbitration.py" and func in {
                    "_arb_en_node",
                    "_arb_clock",
                }:
                    return "仲裁时间与节点格式拼接"
                if self.unit == "core/commands/dun.py" and func in {"_h_dun"}:
                    return "订阅非 TC 兼容文案"
                if self.unit == "core/commands/relic.py" and func in {
                    "_h_relic",
                    "_h_parts",
                    "_norm_relic",
                    "_farm_plan",
                }:
                    return "遗物查询内部标识拼接"
                if self.unit == "core/commands/riven.py" and func in {
                    "_lich_slug_by_riven",
                    "_h_xh",
                }:
                    return "玄骸武器内部 slug 构造与三语挂单标题"
                if self.unit == "core/commands/rotations.py" and func in {"_rotation_lines"}:
                    return "轮换变体英文实体名组装（再交由 official_item_display 查官方繁中）"
                if self.unit == "main.py" and func in {
                    "_boot_warm",
                    "_reconcile_boot_recovery",
                    "_dispatch",
                    "_h_translate",
                }:
                    return f"main.py:{func} 启动后台状态、调用栈定位或双语对照行"
            return None

        def visit_FunctionDef(self, node):
            self.stack.append(node.name)
            bindings = defaultdict(set)
            for child in ast.walk(node):
                if isinstance(child, ast.Assign):
                    keys = {
                        c.value
                        for c in ast.walk(child.value)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str)
                        and c.value in catalog_keys
                    }
                    if not keys:
                        for nm in (n.id for n in ast.walk(child.value) if isinstance(n, ast.Name)):
                            keys.update(self.module_key_bindings.get(nm, ()))
                    if keys:
                        for tgt in child.targets:
                            if isinstance(tgt, ast.Name):
                                bindings[tgt.id].update(keys)
                elif isinstance(child, ast.For):
                    keys = {
                        c.value
                        for c in ast.walk(child.iter)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str)
                        and c.value in catalog_keys
                    }
                    if not keys:
                        for nm in (n.id for n in ast.walk(child.iter) if isinstance(n, ast.Name)):
                            keys.update(self.module_key_bindings.get(nm, ()))
                    if keys:
                        for tgt in ast.walk(child.target):
                            if isinstance(tgt, ast.Name):
                                bindings[tgt.id].update(keys)
                elif isinstance(child, ast.comprehension):
                    keys = {
                        c.value
                        for c in ast.walk(child.iter)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str)
                        and c.value in catalog_keys
                    }
                    if not keys:
                        for nm in (n.id for n in ast.walk(child.iter) if isinstance(n, ast.Name)):
                            keys.update(self.module_key_bindings.get(nm, ()))
                    if keys:
                        for tgt in ast.walk(child.target):
                            if isinstance(tgt, ast.Name):
                                bindings[tgt.id].update(keys)
            self.func_key_bindings.append(bindings)
            self.generic_visit(node)
            self.func_key_bindings.pop()
            self.stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def add(self, node, kind, reference=None):
            name = ".".join(self.stack)
            function = self.stack[0] if self.stack else ""
            stem = Path(self.unit).stem
            route = registered.get(function)
            routes = [route] if route else sorted(origins[self.file, function])
            if not routes:
                routes = list(file_groups.get(stem, ()))
            phase, reason = None, None
            if route in phase2_routes or stem in phase2_modules or "/local_riven_ocr/" in self.file:
                phase, reason = "1b-2", "深度计算处理器、OCR 或专用模块"
            elif routes and set(routes) <= phase2_routes:
                phase, reason = "1b-2", "由 1B-2 注册入口引用"
            elif stem in {"formatters", "riven", "wiki_misc"} and not route:
                if function.startswith(("_xh", "_lich", "fmt_lich", "lich_element")):
                    phase, routes = "1b-1", ["xh"]
                elif function.startswith(
                    ("fmt_riven_analysis", "fmt_riven_ranges", "fmt_riven_splice")
                ):
                    phase, reason = "1b-2", "深度计算专用格式器"
            if not phase and (routes or stem in public_modules):
                phase = "1b-1"
            if (
                self.file == "main.py"
                and not phase
                and function.startswith(
                    (
                        "_action",
                        "_reply",
                        "_build_results",
                        "_deliver",
                        "_digest",
                        "_daily_digest",
                        "_render_card",
                        "_handle_admin",
                        "_maintenance_tick",
                        "_push_",
                        "_resolve_lang",
                    )
                )
            ):
                phase, reason = "1b-1", "公共消息、管理、推送或早报出口"
            if not phase and self.unit == "main.py":
                phase, reason = "1b-1", "插件注册、会话管理、消息发送与运行期维护"
            if not phase and (stem, function) == ("vision_prompt_presets", "preset_prompt"):
                phase, reason = "1b-2", "preset_detail 的面板方案与任务标识校验"
            if not phase and (function in public_entrypoints or stem in infrastructure):
                phase, reason = "1b-1", infrastructure.get(stem, function)
            consumer = self.internal_consumer(node, kind, phase)
            if kind in {"ui", "format_ui", "term", "language_term", "game_label"}:
                status = "keyed" if reference else "dynamic_key"
            elif consumer:
                status = "retained"
            else:
                status = "needs_review"
            if not reason:
                reason = "注册入口调用链" if routes else infrastructure.get(stem)
            resolved_keys = []
            if kind in {"ui", "format_ui"}:
                if reference in catalog_keys:
                    resolved_keys = [reference]
                elif node.args:
                    fragments = [
                        x.value
                        for x in ast.walk(node.args[0])
                        if isinstance(x, ast.Constant) and isinstance(x.value, str)
                    ]
                    resolved = {
                        key
                        for key in catalog_keys
                        if any(key.startswith(prefix) for prefix in fragments if "." in prefix)
                    }
                    for nm in (n.id for n in ast.walk(node.args[0]) if isinstance(n, ast.Name)):
                        resolved.update(self.module_key_bindings.get(nm, ()))
                        for scope in reversed(self.func_key_bindings):
                            if nm in scope:
                                resolved.update(scope[nm])
                    if not resolved and self.file == "core/i18n.py" and function == "format_ui":
                        # 通用转发包装器：具体键由各调用方展开。
                        resolved = set(catalog_keys)
                    if (
                        not resolved
                        and self.file == "main.py"
                        and function == "_build_content_results"
                        and isinstance(node.args[0], ast.Name)
                        and node.args[0].id == "tc_notice"
                    ):
                        resolved = {"font.tc_missing", "font.tc_incomplete"} & catalog_keys
                    resolved_keys = sorted(resolved)

            self.rows.append(
                {
                    "file": self.file,
                    "function": name,
                    "line": node.lineno,
                    "column": node.col_offset,
                    "kind": kind,
                    "reference": reference,
                    "catalog_keys": resolved_keys,
                    "consumer": consumer,
                    "routes": routes,
                    "phase": phase,
                    "reason": reason,
                    "status": status,
                    "test": "audit_player_matrix" if routes else None,
                    "_fingerprint": (name, kind, ast.dump(node, include_attributes=False)),
                }
            )

        def visit_Call(self, node):
            function = node.func
            kind = getattr(function, "id", getattr(function, "attr", ""))
            if kind in {"L", "is_en", "ui", "format_ui", "language_term", "term", "game_label"}:
                reference = (
                    node.args[0].value
                    if node.args and isinstance(node.args[0], ast.Constant)
                    else None
                )
                self.add(node, kind, reference)
            if kind in {"text", "textbbox"} and self.unit in RENDER_DOMAINS:
                self.add(node, "render_text")
            self.generic_visit(node)

        def visit_Compare(self, node):
            if any(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops):
                values = [node.left, *node.comparators]
                if any("lang" in ast.unparse(value).casefold() for value in values):
                    self.add(node, "language_comparison")
            self.generic_visit(node)

        def visit_Subscript(self, node):
            if isinstance(node.slice, (ast.Compare, ast.Name, ast.Call)) and any(
                tag in ast.unparse(node.slice).casefold()
                for tag in ("english", "isen", "is_en", "lang")
            ):
                self.add(node, "locale_subscript")
            self.generic_visit(node)

        def visit_JoinedStr(self, node):
            if any(
                isinstance(v, ast.Constant) and re.search(r"[A-Za-z\u3400-\u9fff]", v.value)
                for v in node.values
            ):
                self.add(node, "literal_fstring")
            self.generic_visit(node)

        def visit_BoolOp(self, node):
            if isinstance(node.op, ast.Or) and any(
                isinstance(part, ast.Call)
                and isinstance(part.func, ast.Attribute)
                and part.func.attr == "get"
                and part.args
                and isinstance(part.args[0], ast.Constant)
                and part.args[0].value in {"zh", "en", "slug", "url_name"}
                for part in node.values
            ):
                self.add(node, "upstream_name_fallback")
            self.generic_visit(node)

    rows = []
    unmatched_baseline = []
    baseline = "050a312fd0e62ac83b87407883c7da169e147f02"
    for source in files:
        file = source.relative_to(ROOT).as_posix()
        visitor = Visitor(file, modules[file])
        visitor.visit(modules[file])
        before = subprocess.run(
            ["git", "show", f"{baseline}:{file}"],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        legacy = defaultdict(deque)
        if before.returncode == 0:
            prev_tree = ast.parse(before.stdout)
            previous = Visitor(file, prev_tree)
            previous.visit(prev_tree)
            for row in previous.rows:
                legacy[row.pop("_fingerprint")].append(row)
        for row in visitor.rows:
            existing = legacy[row.pop("_fingerprint")]
            row["baseline_line"] = existing.popleft()["line"] if existing else None
            rows.append(row)
        unmatched_baseline.extend(row for group in legacy.values() for row in group)

    def count_gates(sites):
        return {
            "pending_review": sum(row["status"] == "needs_review" for row in sites),
            "L_count": sum(row["kind"] == "L" for row in sites),
            "empty_dynamic_ui": sum(
                row["kind"] in {"ui", "format_ui"} and not row["catalog_keys"] for row in sites
            ),
        }

    summary = {
        "scope": scope or "all",
        "baseline": baseline,
        "scanned_files": len(files),
        "routes": PHASE_1B_1 if scope == "1b-1" else list(CASES),
        "counts": dict(Counter(row["status"] for row in rows)),
        "unclassified": sum(row["phase"] is None for row in rows),
        **count_gates(rows),
        **{
            f"phase_{phase.replace('-', '')}_{key}": value
            for phase in ("1b-1", "1b-2")
            for key, value in count_gates([row for row in rows if row["phase"] == phase]).items()
        },
        "phases": dict(Counter(row["phase"] or "unresolved" for row in rows)),
        "callsites": rows,
        "changed_or_removed_baseline_callsites": unmatched_baseline,
    }
    json_out(path, summary)
    return summary


def callsites_failed(args, root):
    summary = inventory_callsites((args.artifacts or root) / "callsites.json", scope=args.scope)
    failures = {
        key: summary[key]
        for key in ("unclassified", "pending_review", "L_count", "empty_dynamic_ui")
        if summary[key]
    }
    for key, value in failures.items():
        print(f"[FAIL] callsites gate {key}={value}")
    if not failures:
        print("[PASS] callsites unclassified=0 pending_review=0 L_count=0 empty_dynamic_ui=0")
    return bool(failures)


async def audit_matrix(args, root):
    gate_failed = callsites_failed(args, root)
    native = await audit_player_matrix(args, root)
    forced = False
    if args.tc_font_mode == "verified":
        forced = await audit_player_matrix(args, root, forced=True)
    return native or forced or gate_failed


async def audit_builtin_matrix(args, root):
    gate_failed = callsites_failed(args, root)
    failed = await audit(args, root)
    return failed or gate_failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="巡检全部主指令（默认）")
    parser.add_argument("--scope", choices=("1b-1",))
    parser.add_argument("--negative-probes", action="store_true")
    parser.add_argument("--baseline-probes", action="store_true", help="回放 S0 审计缺陷夹具")
    parser.add_argument(
        "--enforce-stage", choices=BASELINE_STAGES, help="当前及更早阶段的缺陷使探针退出非零"
    )
    parser.add_argument("--tc-samples", action="store_true", help="重放协议兼容的六条繁中样本")
    parser.add_argument(
        "--locales", default="zh,en", choices=("zh,en", "zh", "en", "tc", "zh,en,tc")
    )
    fonts = parser.add_mutually_exclusive_group()
    fonts.add_argument("--require-shipped-fonts", action="store_true")
    fonts.add_argument("--require-enhanced-fonts", action="store_true")
    parser.add_argument("--asset-dir", type=Path)
    parser.add_argument("--tc-font-mode", choices=("absent", "verified"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--comparisons", type=Path)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--route", action="append", choices=CASES, help="诊断单个路由")
    args = parser.parse_args()
    env_dir = Path(value) if (value := os.environ.get("SDJK_AUDIT_PACKS")) else None
    if args.enforce_stage and not args.baseline_probes:
        parser.error("--enforce-stage 要求 --baseline-probes")
    if args.baseline_probes and (
        args.all or args.scope or args.route or args.negative_probes or args.tc_samples
    ):
        parser.error("--baseline-probes 与矩阵、语言样本及负探针分别运行")
    if args.baseline_probes or "tc" in args.locales.split(","):
        args.asset_dir = args.asset_dir or env_dir
    if args.baseline_probes and not args.asset_dir:
        parser.error("--baseline-probes 需要 --asset-dir 或 SDJK_AUDIT_PACKS 中的真实语言包")
    if args.all and args.locales == "zh,en,tc" and not args.tc_font_mode:
        args.tc_font_mode = "absent"
    if (
        args.require_enhanced_fonts
        and not args.asset_dir
        or args.comparisons
        and not args.asset_dir
    ):
        parser.error("增强字体验收与对比图要求 --asset-dir")
    if "tc" in args.locales.split(",") and not (args.asset_dir and args.tc_font_mode):
        parser.error("TC 样本要求 --asset-dir 与 --tc-font-mode")
    if args.negative_probes and (args.locales != "tc" or args.tc_font_mode != "verified"):
        parser.error("--negative-probes 要求 --locales tc --tc-font-mode verified")
    if args.tc_samples and (args.locales != "tc" or args.all or args.scope or args.negative_probes):
        parser.error("--tc-samples 要求 --locales tc，独立于全量矩阵与探针")
    if args.scope and args.all or args.all and args.route:
        parser.error("--all 与 --scope 或 --route 不能同时使用")
    try:
        verify_frozen_packs(args.asset_dir, env_dir)
    except (AssertionError, OSError, ValueError) as error:
        print(f"[FAIL] 冻结资产包校验：{error}", file=sys.stderr)
        return True
    args.require_shipped_fonts = args.require_shipped_fonts or not args.asset_dir
    with tempfile.TemporaryDirectory(prefix="sdjk-card-locale-") as temporary:
        root = Path(temporary)
        seed_rotations(root)
        with (
            offline(),
            patch.object(damage_engine, "portable_response", audit_engine_response),
            deterministic_ids() as fixture_rng,
            patch.object(render._Fonts, "SYSTEM", []),
            patch.object(paths, "_RUN", root),
            patch.object(clock, "datetime", FrozenDateTime),
            patch.object(formatters.display_time, "utc_now", return_value=NOW),
            patch.object(time, "time", return_value=STAMP),
        ):
            args.fixture_rng = fixture_rng
            if args.baseline_probes:
                runner = audit_baseline_probes
            elif args.negative_probes:
                runner = audit_negative_probes
            elif args.tc_samples:
                runner = audit_tc_samples
            elif "tc" in args.locales.split(","):
                runner = audit_matrix
            else:
                runner = audit_builtin_matrix
            return asyncio.run(runner(args, root))


if __name__ == "__main__":
    raise SystemExit(main())
