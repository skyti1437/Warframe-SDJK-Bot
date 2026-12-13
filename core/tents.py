# -*- coding: utf-8 -*-
"""夜灵平野「小帐篷」赏金推算（TentA/B/C）。

背景：``CetusSyndicate`` 只下发 7 档赏金（Konzu 5 档 + 合一众 + 钢铁之路），
**不下发**平野三处小帐篷（TentA/B/C）当前挂的是哪几条链（全库实测无
camp/tent 字段，``Nodes`` 为空）。但该归属是**确定性**的：

  · 数据：``core/data/de/eidolon_job_manifest.json`` —— DE 的
    ``/Lotus/Types/Game/EidolonJobManifest`` 资产（每个帐篷一份 13 条链的
    候选表 + ``NumJobsToShow=3``）。PEP 未收录该文件；本副本取自社区镜像
    github.com/calamity-inc/wf.browse.oracle 的 ``data/EidolonJobManifest.json``。
  · 算法：同仓库 ``location-bounties.pluto`` 对游戏脚本 ``SRandomInt`` /
    ``SeededShuffleTable`` 的公开复刻（PCG 型 64 位 LCG）：以 worldstate 的
    ``CetusSyndicate.Seed`` 为种子，把「前 N 个 True」的布尔数组洗牌，再按
    清单原顺序取出命中的链。种子在清单各点位之间**连续推进**、不重置。

验证（2026-09-24 两路独立对拍）：
  · W4 窗口 seed=45267 与沃沃截图（17:10 CST）**9/9 格**逐格一致；
  · W5 窗口 seed=69703 与 oracle.browse.wf/location-bounties 的独立实现
    **15/15 点位**（地球 3 + 金星 7 + 火卫二 5）逐格一致。

金星 7 点位 / 火卫二 5 点位的算法同样验证通过；两者**都不上卡**（2026-09-26 定稿）：
金星点位名 7 个里只有 5 个有官方译名、且维护者要求金星卡改列深矿钢铁档奖励，火卫二则
0/5 无译名。补名/要开时只需把 :data:`REGIONS` 里对应那段取消注释。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import i18n
from .game_terms import term
from .ui_messages import ui

DATA_DIR = Path(__file__).resolve().parent / "data" / "de"

# 地区（SyndicateMissions 的显示名）-> 点位清单配置。
# ``labels`` 把 DE 的内部 LocationTag 换成卡面显示名；缺省用原名。
REGIONS: dict[str, dict] = {
    "Ostrons": {
        "syndicate_key": "CetusSyndicate",
        "prefix": "/Lotus/Types/Gameplay/Eidolon/Jobs/",
        "manifest": "eidolon_job_manifest.json",
        "labels": {"TentA": "小帐篷 A", "TentB": "小帐篷 B", "TentC": "小帐篷 C"},
        "labels_en": {"TentA": "Small Tent A", "TentB": "Small Tent B", "TentC": "Small Tent C"},
    },
    # ★ 金星：推算能力与点位名**保留**（测试仍覆盖），2026-09-26 起**不上卡**
    #   （用户口径：金星卡改列深矿钢铁档奖励）。`on_card=False` 只挡卡面出块，
    #   不影响 `region_locations()` 取值 —— 要重新上卡把这里改回 True 即可。
    #   点位与任务链取自 oracle 的 `data/VenusJobManifest.json`（构建期抽成随包文件
    #   `venus_job_manifest.json`，见 `scripts/build_venus_points.py`），7 个点位与
    #   种子推算口径已在 2026-09-24 与 oracle 独立实现对拍 **15/15 一致**；
    #   点位中文名取自**官方简中表** `/Lotus/Language/SolarisVenus/MapLabel_*`
    #   （7 个里 5 个有名字；Warehouse / DigSite 官方未译 → 显示「未定名」，**不硬编**）。
    #   链名走 `bounty_jobs_zh.json`（同表 27 条金星任务链，如 VenusArtifactJobAmbush=伏击信使）。
    "Solaris United": {
        "syndicate_key": "SolarisSyndicate",
        "prefix": "/Lotus/Types/Gameplay/Venus/Jobs/",
        "manifest": "venus_job_manifest.json",
        "on_card": False,
        "labels": {
            "BountyNefsHead": "殿宇建造地",
            "BountyRepairBay": "中央维修点",
            "BountySunDial": "反应器控制点",
            "BountyPufferFarm": "生长地点",
            "BountyCoolantCoil": "珍珠",
            "BountyWarehouse": "未定名",
            "BountyDigSite": "未定名",
        },
    },
    # 火卫二：官方简中表里 **0/5** 点位名（ChamberA/B/C、TentA/B 都无 MapLabel）→
    # 按用户口径**暂不上卡**，等官方补译（补名后照上面加一项即可）。
}


def on_card(region: str) -> bool:
    """该地区是否上卡（配置项 ``on_card``，缺省 True）。

    与「有没有配置」分开：金星有完整配置（推算 + 点位名 + 测试）但当前不上卡。
    """
    return bool((REGIONS.get(region or "") or {}).get("on_card", True))


_MASK64 = (1 << 64) - 1
_MULT = 0x5851F42D4C957F2D  # SRandomInt 的 LCG 常量（PCG 同款）
_INCR = 0x14057B7EF767814F


@lru_cache(maxsize=None)
def _manifest(filename: str) -> dict:
    path = DATA_DIR / filename
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("data") or {}
    except Exception:  # noqa: BLE001
        return {}


@lru_cache(maxsize=2)
def _job_names_file(filename: str) -> dict:
    try:
        return json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _job_names() -> dict:
    """链资产路径（小写）-> 官方链名（与 de_worldstate 同一份表；英文模式读 bounty_jobs_en.json）。"""
    return _job_names_file("bounty_jobs_en.json" if i18n.is_en() else "bounty_jobs_zh.json")


def _chain_name(path: str) -> str:
    if i18n.uses_tc_pack():
        return term(f"bounty:{path}", "name").display()
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    return _job_names().get(path.lower(), {}).get("name") or tail


def _sri(seed: int, lo: int, hi: int) -> tuple[int, int]:
    """SRandomInt：返回 (新种子, [lo, hi] 内的取样)。"""
    diff = hi - lo
    if diff:
        seed = (_MULT * seed + _INCR) & _MASK64
        lo += (((seed >> 32) & 0xFFFFFFFF) & 0x3FFFFFFF) % (diff + 1)
    return seed, lo


def _shuffle(seed: int, flags: list) -> tuple[int, list]:
    """SeededShuffleTable：就地洗牌（Fisher–Yates 走法，rand 取 [1, size]）。"""
    size = len(flags)
    while size >= 2:
        seed, rand = _sri(seed, 1, size)
        i, j = rand - 1, size - 1
        flags[i], flags[j] = flags[j], flags[i]
        size -= 1
    return seed, flags


def _pick(seed: int, jobs: list, num: int) -> tuple[int, list]:
    """从候选链里按种子选出 ``num`` 条（保持清单原顺序）。"""
    flags = [i < num for i in range(len(jobs))]
    seed, flags = _shuffle(seed, flags)
    return seed, [jobs[i] for i in range(len(jobs)) if flags[i]]


def region_locations(
    region: str, seed: Optional[int], oracle_data: Optional[dict] = None
) -> list[tuple[str, list[str]]]:
    """某地区各点位的当前赏金：``[(显示名, [链名, ...]), ...]``。

    有种子时本地推算，无种子时使用 Oracle 当前轮次的点位赏金。
    """
    cfg = REGIONS.get(region or "")
    if not cfg:
        return []
    labels = cfg["labels"]
    if seed is None:
        locations = (oracle_data or {}).get(cfg["syndicate_key"]) or {}
        rows = [(tag, locations[tag]) for tag in labels if locations.get(tag)]
    else:
        try:
            s = int(seed)
        except (TypeError, ValueError):
            return []
        rows = []
        for loc in _manifest(cfg["manifest"]).get("LocationSpecificJobs") or []:
            s, picked = _pick(s, loc.get("Jobs") or [], int(loc.get("NumJobsToShow") or 0))
            rows.append((loc.get("LocationTag") or "", [cfg["prefix"] + p for p in picked]))
    if i18n.uses_tc_pack():
        return [
            (
                ui("bounty.camp", letter=tag[-1])
                if region == "Ostrons" and tag in labels
                else ui("term.missing"),
                [_chain_name(path) for path in entries],
            )
            for tag, entries in rows
        ]
    labels_en = (cfg.get("labels_en") or {}) if i18n.is_en() else {}
    return [
        (labels_en.get(tag) or labels.get(tag, tag), [_chain_name(path) for path in paths])
        for tag, paths in rows
    ]


def seed_of(syndicates) -> Optional[int]:
    """只用希图斯当前赏金板的整数种子。"""
    for s in syndicates or []:
        if isinstance(s, dict) and s.get("syndicateKey") == "CetusSyndicate":
            seed = s.get("seed")
            if type(seed) is int:
                return seed
            if isinstance(seed, str):
                try:
                    return int(seed)
                except ValueError:
                    continue
    return None


# ---------------------------------------------------------------------------
# 熔城（TauFornaxSyndicate）三据点 12 档赏金确定性推算（Update 45.0.1）
#
# 数据来源：DE 45.0.1 客户端 /Lotus/Types/TauFornax/Jobs/
#   Tau{Docks,Junkyard,Casino}JobManifest（三个据点各自以 TauFornaxSyndicate.Seed
#   独立运行 GenerateChallengeMissions：SeededShuffleTable 洗牌 4 个节点，
#   按 4 个难度档抽取挑战并跳过同族已出现挑战）。
# 关闭路线偏移时：Seed=90304 与 2026-12-10 实测轮次三据点 12/12 逐格一致。
# ---------------------------------------------------------------------------

_TAU_CHALLENGE_PREFIX = "/Lotus/Types/Challenges/Tau/"
_FORNAX_LEVEL_RANGES: tuple[tuple[int, int], ...] = (
    (70, 75),
    (80, 85),
    (90, 95),
    (100, 105),
)

FORNAX_HUB_META: dict[str, tuple[str, str, str]] = {
    "docks": ("/Lotus/Language/TauMafia/HubDocksName", "万生巢 90-BF", "Manifold 90-BF"),
    "junkyard": ("/Lotus/Language/TauMafia/HubJunkyardName", "长者锈园", "Elder Rustgarden"),
    "casino": ("/Lotus/Language/TauMafia/HubCasinoName", "终绽休息室", "Lastbloom Lounge"),
}

_FORNAX_HUBS: tuple[tuple[str, str, tuple[str, ...], tuple], ...] = (
    (
        "docks",
        "万生巢",
        ("TauNode113", "TauNode122", "TauNode125", "TauNode120"),
        (
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillBlackRainEnemiesEasyChallenge",
                    ),
                ),
                (
                    "TauNode113",
                    (
                        "TauMayhemHighValueDestructiblesEasyChallenge",
                        "TauFastCompleteEasyChallenge",
                        "TauKillEximusEasyChallenge",
                    ),
                ),
                (
                    "TauNode122",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteEasyChallenge",
                        "TauDestroyDecorationEasyChallenge",
                    ),
                ),
                (
                    "TauNode125",
                    (
                        "TauSurvivalAboveHalfEasyChallenge",
                        "TauKillEximusEasyChallenge",
                        "TauDestroyDecorationEasyChallenge",
                    ),
                ),
                (
                    "TauNode120",
                    (
                        "TauRacketKillThievesEasyChallenge",
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauFastCompleteEasyChallenge",
                        "TauKillEximusEasyChallenge",
                        "TauDestroyDecorationEasyChallenge",
                    ),
                ),
            ),
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillBlackRainEnemiesChallenge",
                    ),
                ),
                (
                    "TauNode113",
                    (
                        "TauMayhemHighValueDestructiblesChallenge",
                        "TauFastCompleteChallenge",
                        "TauKillEximusChallenge",
                    ),
                ),
                (
                    "TauNode122",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteChallenge",
                        "TauDestroyDecorationChallenge",
                    ),
                ),
                (
                    "TauNode125",
                    (
                        "TauSurvivalAboveHalfChallenge",
                        "TauKillEximusChallenge",
                        "TauDestroyDecorationChallenge",
                    ),
                ),
                (
                    "TauNode120",
                    (
                        "TauRacketKillThievesChallenge",
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauFastCompleteChallenge",
                        "TauKillEximusChallenge",
                        "TauDestroyDecorationChallenge",
                    ),
                ),
            ),
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillBlackRainEnemiesHardChallenge",
                    ),
                ),
                (
                    "TauNode113",
                    (
                        "TauMayhemHighValueDestructiblesHardChallenge",
                        "TauFastCompleteHardChallenge",
                        "TauKillEximusHardChallenge",
                    ),
                ),
                (
                    "TauNode122",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteHardChallenge",
                        "TauDestroyDecorationHardChallenge",
                    ),
                ),
                (
                    "TauNode125",
                    (
                        "TauSurvivalAboveHalfHardChallenge",
                        "TauKillEximusHardChallenge",
                        "TauDestroyDecorationHardChallenge",
                    ),
                ),
                (
                    "TauNode120",
                    (
                        "TauRacketKillThievesHardChallenge",
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauFastCompleteHardChallenge",
                        "TauKillEximusHardChallenge",
                        "TauDestroyDecorationHardChallenge",
                    ),
                ),
            ),
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillBlackRainEnemiesVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode113",
                    (
                        "TauMayhemHighValueDestructiblesVeryHardChallenge",
                        "TauFastCompleteVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode122",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteVeryHardChallenge",
                        "TauDestroyDecorationVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode125",
                    (
                        "TauSurvivalAboveHalfVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                        "TauDestroyDecorationVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode120",
                    (
                        "TauRacketKillThievesVeryHardChallenge",
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauFastCompleteVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                        "TauDestroyDecorationVeryHardChallenge",
                    ),
                ),
            ),
        ),
    ),
    (
        "junkyard",
        "长者锈园",
        ("TauNode121", "TauNode123", "TauNode103", "TauNode105"),
        (
            (
                ("", ("TauKillBlackRainEnemiesEasyChallenge",)),
                (
                    "TauNode121",
                    (
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauRacketKillThievesEasyChallenge",
                        "TauFastCompleteEasyChallenge",
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillEximusEasyChallenge",
                    ),
                ),
                (
                    "TauNode123",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteEasyChallenge",
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                    ),
                ),
                ("TauNode103", ("TauAssassinationFastCompleteEasyChallenge",)),
                (
                    "TauNode105",
                    (
                        "TauCascadeBelowHalfEasyChallenge",
                        "TauCascadeProtectPillarsEasyChallenge",
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillEximusEasyChallenge",
                    ),
                ),
            ),
            (
                ("", ("TauKillBlackRainEnemiesChallenge",)),
                (
                    "TauNode121",
                    (
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauRacketKillThievesChallenge",
                        "TauFastCompleteChallenge",
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillEximusChallenge",
                    ),
                ),
                (
                    "TauNode123",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteChallenge",
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                    ),
                ),
                ("TauNode103", ("TauAssassinationFastCompleteChallenge",)),
                (
                    "TauNode105",
                    (
                        "TauCascadeBelowHalfChallenge",
                        "TauCascadeProtectPillarsChallenge",
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillEximusChallenge",
                    ),
                ),
            ),
            (
                ("", ("TauKillBlackRainEnemiesHardChallenge",)),
                (
                    "TauNode121",
                    (
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauRacketKillThievesHardChallenge",
                        "TauFastCompleteHardChallenge",
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillEximusHardChallenge",
                    ),
                ),
                (
                    "TauNode123",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteHardChallenge",
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                    ),
                ),
                ("TauNode103", ("TauAssassinationFastCompleteHardChallenge",)),
                (
                    "TauNode105",
                    (
                        "TauCascadeBelowHalfHardChallenge",
                        "TauCascadeProtectPillarsHardChallenge",
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillEximusHardChallenge",
                    ),
                ),
            ),
            (
                ("", ("TauKillBlackRainEnemiesVeryHardChallenge",)),
                (
                    "TauNode121",
                    (
                        "TauRacketLoseChipsOnDamageChallenge",
                        "TauRacketKillThievesVeryHardChallenge",
                        "TauFastCompleteVeryHardChallenge",
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode123",
                    (
                        "TauSpyAvoidHackingWrongVaultChallenge",
                        "TauFastCompleteVeryHardChallenge",
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                    ),
                ),
                ("TauNode103", ("TauAssassinationFastCompleteVeryHardChallenge",)),
                (
                    "TauNode105",
                    (
                        "TauCascadeBelowHalfVeryHardChallenge",
                        "TauCascadeProtectPillarsVeryHardChallenge",
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                    ),
                ),
            ),
        ),
    ),
    (
        "casino",
        "终绽休息室",
        ("TauNode102", "TauNode104", "TauNode112", "TauNode124"),
        (
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillBlackRainEnemiesEasyChallenge",
                    ),
                ),
                (
                    "TauNode102",
                    (
                        "TauAssassinationFastCompleteEasyChallenge",
                        "TauDestroyDecorationEasyChallenge",
                    ),
                ),
                (
                    "TauNode104",
                    (
                        "TauCascadeBelowHalfEasyChallenge",
                        "TauCascadeProtectPillarsEasyChallenge",
                        "TauCascadeCompleteWavesEasyChallenge",
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillEximusEasyChallenge",
                        "TauDestroyDecorationEasyChallenge",
                    ),
                ),
                (
                    "TauNode112",
                    (
                        "TauMayhemHighValueDestructiblesEasyChallenge",
                        "TauFastCompleteChallenge",
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillEximusEasyChallenge",
                    ),
                ),
                (
                    "TauNode124",
                    (
                        "TauSurvivalAboveHalfEasyChallenge",
                        "TauKillWithSlotMachineWeaponEasyChallenge",
                        "TauCasinoUseSlotMachineEasyChallenge",
                        "TauKillEximusEasyChallenge",
                        "TauDestroyDecorationEasyChallenge",
                    ),
                ),
            ),
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillBlackRainEnemiesChallenge",
                    ),
                ),
                (
                    "TauNode102",
                    (
                        "TauAssassinationFastCompleteChallenge",
                        "TauDestroyDecorationChallenge",
                    ),
                ),
                (
                    "TauNode104",
                    (
                        "TauCascadeBelowHalfChallenge",
                        "TauCascadeProtectPillarsChallenge",
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillEximusChallenge",
                        "TauDestroyDecorationChallenge",
                    ),
                ),
                (
                    "TauNode112",
                    (
                        "TauMayhemHighValueDestructiblesChallenge",
                        "TauFastCompleteChallenge",
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillEximusChallenge",
                    ),
                ),
                (
                    "TauNode124",
                    (
                        "TauSurvivalAboveHalfChallenge",
                        "TauKillWithSlotMachineWeaponChallenge",
                        "TauCasinoUseSlotMachineChallenge",
                        "TauKillEximusChallenge",
                        "TauDestroyDecorationChallenge",
                    ),
                ),
            ),
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillBlackRainEnemiesHardChallenge",
                    ),
                ),
                (
                    "TauNode102",
                    (
                        "TauAssassinationFastCompleteHardChallenge",
                        "TauDestroyDecorationHardChallenge",
                    ),
                ),
                (
                    "TauNode104",
                    (
                        "TauCascadeBelowHalfHardChallenge",
                        "TauCascadeProtectPillarsHardChallenge",
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillEximusHardChallenge",
                        "TauDestroyDecorationHardChallenge",
                    ),
                ),
                (
                    "TauNode112",
                    (
                        "TauMayhemHighValueDestructiblesHardChallenge",
                        "TauFastCompleteHardChallenge",
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillEximusHardChallenge",
                    ),
                ),
                (
                    "TauNode124",
                    (
                        "TauSurvivalAboveHalfHardChallenge",
                        "TauKillWithSlotMachineWeaponHardChallenge",
                        "TauCasinoUseSlotMachineHardChallenge",
                        "TauKillEximusHardChallenge",
                        "TauDestroyDecorationHardChallenge",
                    ),
                ),
            ),
            (
                (
                    "",
                    (
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillBlackRainEnemiesVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode102",
                    (
                        "TauAssassinationFastCompleteVeryHardChallenge",
                        "TauDestroyDecorationVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode104",
                    (
                        "TauCascadeBelowHalfVeryHardChallenge",
                        "TauCascadeProtectPillarsVeryHardChallenge",
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                        "TauDestroyDecorationVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode112",
                    (
                        "TauMayhemHighValueDestructiblesVeryHardChallenge",
                        "TauFastCompleteVeryHardChallenge",
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                    ),
                ),
                (
                    "TauNode124",
                    (
                        "TauSurvivalAboveHalfVeryHardChallenge",
                        "TauKillWithSlotMachineWeaponVeryHardChallenge",
                        "TauCasinoUseSlotMachineVeryHardChallenge",
                        "TauKillEximusVeryHardChallenge",
                        "TauDestroyDecorationVeryHardChallenge",
                    ),
                ),
            ),
        ),
    ),
)


def _norm_challenge(name: str) -> str:
    tail = name.rsplit("/", 1)[-1]
    for marker in ("Easy", "VeryHard", "Hard", "Challenge"):
        pos = tail.find(marker)
        if pos != -1:
            return tail[:pos]
    return tail


def fornax_seed_of(syndicates) -> tuple[Optional[int], str]:
    """提取 TauFornaxSyndicate 的整数种子与到期时间（ISO）。"""
    for s in syndicates or []:
        if isinstance(s, dict) and s.get("syndicateKey") == "TauFornaxSyndicate":
            seed = s.get("seed")
            expiry = s.get("expiry") or ""
            if type(seed) is int:
                return seed, expiry
            if isinstance(seed, str):
                try:
                    return int(seed), expiry
                except ValueError:
                    continue
    return None, ""


_FORNAX_ROUTE_OFFSETS = {"docks": (0,), "junkyard": (30,), "casino": (0, 15)}


def _advance_lcg(seed: int, steps: int) -> int:
    for _ in range(steps):
        seed = (_MULT * seed + _INCR) & _MASK64
    return seed


def fornax_bounties(seed: int) -> list[dict]:
    """按世界种子确定性推算熔城三据点各路线（共用 12 档奖励池）当前赏金。"""
    try:
        base_seed = int(seed)
    except (TypeError, ValueError):
        return []
    out: list[dict] = []
    for hub_id, pool_prefix, raw_nodes, tiers in _FORNAX_HUBS:
        offsets = _FORNAX_ROUTE_OFFSETS.get(hub_id, (0,))
        for route, steps in enumerate(offsets, 1):
            s, nodes = _shuffle(_advance_lcg(base_seed, steps), list(raw_nodes))
            seen: set[str] = set()
            for tier_idx, entries in enumerate(tiers):
                if tier_idx < len(nodes):
                    node = nodes[tier_idx]
                else:
                    s, pick_idx = _sri(s, 1, len(nodes))
                    node = nodes[pick_idx - 1]
                interesting: list[str] = []
                uninteresting: list[str] = []
                for entry_node, chals in entries:
                    if entry_node in ("", node):
                        for ch in chals:
                            norm = _norm_challenge(ch)
                            (uninteresting if norm in seen else interesting).append(ch)
                pool = interesting or uninteresting
                if not pool:
                    continue
                s, pick_idx = _sri(s, 1, len(pool))
                chosen = pool[pick_idx - 1]
                seen.add(_norm_challenge(chosen))
                lo, hi = _FORNAX_LEVEL_RANGES[tier_idx]
                out.append(
                    {
                        "node": node,
                        "challenge": _TAU_CHALLENGE_PREFIX + chosen,
                        "hub": hub_id,
                        **({"route": route} if len(offsets) > 1 else {}),
                        "tier": tier_idx,
                        "pool_tier": f"{pool_prefix} {lo}-{hi}",
                        "source": "de",
                    }
                )
    return out
