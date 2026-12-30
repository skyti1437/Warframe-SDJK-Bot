# -*- coding: utf-8 -*-
"""随包数据登记表与统一健康判据（自维护性评估 §6 第 5 项）。

**用途**：把「每份 ``core/data`` 文件从哪来、由谁生成、什么时候该重建、谁在读」
登记成**一份可执行清单**，让面板、``scripts/run_checks.py health``、打包闸门
读**同一份判据**，把维护经验从口头约定变成代码。

本模块**只读**：不联网、不写盘、不 import astrbot（与 :mod:`core.paths` 同风格）。
单个文件坏 JSON 只影响那一行，不抛异常。

三类判据分开（**不给稳定表硬套日期**）：

* ``rotating``：按轮次/到期判定（效价窗口 ``valence``、货单 ``expiry``）；
* ``max_age``：按**内容时间**判定（``max_age_days`` + ``observed`` 点路径）；
* 其余（``on_upstream_change`` / ``manual_curated`` / ``static_asset`` /
  ``runtime_cache`` / ``unused``）：**不按时间判**，上游变了再重建
  （status = ``no_ttl``）——这正是「别对稳定别名表硬套 7 天 TTL」的落地。

``source`` / ``producer`` 查不到就写 ``None``，判定显示「来源未确认」
（status = ``unknown``，**永远不是 ok**）；不编造。

口径边界：``data_dir`` 默认 ``paths.PKG_DATA``（**只读包内种子**）。运行期覆盖件
（运行目录里的同名刷新件）不在本项范围 —— 那是 :func:`ledger`（**有效数据账本**：
逐份对照「运行目录副本 / 随包种子」、说明插件实际读到哪一份，同样只读）的事。
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import time_ns

from . import asset_packs, paths

# ------------------------------------------------------------------ 枚举（测试与面板共用）
GROUPS = (
    "damage",
    "drops_relics",
    "names_zh",
    "rotation",
    "community",
    "market",
    "world",
    "misc",
    "asset",
    "runtime_cache",
)
POLICIES = (
    "rotating",
    "max_age",
    "on_upstream_change",
    "manual_curated",
    "static_asset",
    "runtime_cache",
    "unused",
)
OVERRIDES = ("seed_only", "community_snapshot", "runtime_refresh", "runtime_only")
RISKS = ("high", "medium", "low")
# 判定结果（evaluate 返回行的 status 取值）
STATUSES = ("ok", "stale", "no_ttl", "unknown", "invalid", "missing", "unregistered", "not_bundled")
# 需要按时间/轮次判定的 policy
TIMED_POLICIES = ("rotating", "max_age")


def _e(
    group: str,
    producer,
    source,
    *,
    source_rev=None,
    observed=None,
    policy: str = "on_upstream_change",
    max_age_days=None,
    readers=(),
    override: str = "seed_only",
    risk: str = "medium",
    game_version=None,
    tracked: bool = True,
    oss: bool = True,
    check=None,
    note: str = "",
) -> dict:
    """构造一条登记项（补齐全部字段，避免各处漏键）。"""
    return {
        "group": group,
        "producer": producer,
        "source": source,
        "source_rev": source_rev,
        "observed": observed,
        "policy": policy,
        "max_age_days": max_age_days,
        "readers": list(readers),
        "override": override,
        "risk": risk,
        "game_version": game_version,
        "tracked": tracked,
        # oss=False：开源 / 市场包不随附（dist/package_release.py::OSS_EXCLUDE_FILES），运行期从社区快照 / 刷新获取。
        #   缺这个文件不是「缺文件」（2026-10-17 v1.2.2 公开仓 CI 红 + 开源用户面板会误报）
        "oss": oss,
        "check": check,
        "note": note,
    }


# 键 = 相对 ``core/data`` 的 posix 路径；字体/图标用通配（fonts/*、icons/**）。
REGISTRY: dict[str, dict] = {
    # ================================================== damage（伤害数值，高风险）
    "weapons_stats.json": _e(
        "damage",
        "build_damage_data.py",
        "WFCD warframe-items（Primary/Secondary/Melee）+ wiki 修正；WFCD 没有的武器（新武器 / 空战枪 / "
        "守护武器）由 scripts/build_weapons_supplement.py 按英文 wiki + DE 导出补",
        readers=["core/damage_calc.py", "core/api_client.py"],
        risk="high",
        note="武器基础面板；--repair-weapons 为幂等离线修正（物理对调 / 主段取值）；"
        "补充条目 source 字段标明生成器，--check 可复现。",
    ),
    "de/loadout_tc_names.json": _e(
        "damage",
        "scripts/build_loadout_tc.py",
        "DE 44.1.4 客户端同键词条、装备导出与应感进化身份",
        readers=["core/loadout_names.py", "core/i18n.py"],
        risk="medium",
    ),
    "mods_stats.json": _e(
        "damage",
        "scripts/build_mod_levels.py",
        "DE 官方 Public Export 等级原文 + 英文 wiki 身份；未重建字段显式沿用旧值",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py", "core/loadout_ocr.py"],
        risk="high",
        note="mods=计算用值（含 _legacy_fields 标注的兼容旧值）；names=沿用识别名，已移出专精节点。",
    ),
    "mods_wfsim_extra.json": _e(
        "damage",
        "scripts/build_mod_rules.py",
        "英文 wiki 直接互斥 + DE 官方条件原文 + PEP 标签交叉武器排除",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py"],
        risk="high",
        note="层数/时长缺证为 null；每条 src 保留来源，Primed Deadly Efficiency 沿用旧值待定。",
    ),
    "arcanes_stats.json": _e(
        "damage",
        "manual",
        "WFCD warframe-items Arcanes.json",
        observed="_meta.retrieved",
        readers=["core/damage_calc.py"],
        risk="high",
        note="只收武器类赋能；数值为满级值。",
    ),
    "enemies.json": _e(
        "damage",
        "scripts/build_enemies.py",
        "英文 wiki Module:Enemies/data + PEP ExportEnemies（wiki 未写的护盾 / 护甲）",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py"],
        risk="high",
        note="只保留常用敌人 19 个（KEEP_ENEMIES）；爆头口径见 _meta.head_note。",
    ),
    "damage_faction.json": _e(
        "damage",
        "build_damage_data.py",
        "wiki Damage/Overview_Table（U36 抗性重构后 ×1.5/×0.5/×1）",
        observed="_meta.retrieved",
        readers=["core/damage_calc.py"],
        risk="high",
        note="与 wfsim 全表 diff 过；U41 新增派系 Anarchs 已补。",
    ),
    "stances_stats.json": _e(
        "damage",
        "build_stances.py",
        "wiki Module:Stances/data",
        observed="_meta.retrieved",
        readers=["core/damage_calc.py"],
        risk="high",
        note="架势决定近战每段倍率与强制异常。",
    ),
    "evolutions.json": _e(
        "damage",
        "scripts/build_evolutions.py",
        "英文 wiki 各武器灵化页（Incarnon Genesis / 天生灵化武器页）的 Evolutions 表",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py", "core/loadout_ocr.py"],
        risk="high",
        note="灵化/进化选项；modellable 标记是否被折算。",
    ),
    "incarnon_forms.json": _e(
        "damage",
        "scripts/build_incarnon_forms.py",
        "英文 wiki Module:Weapons/data（Incarnon 攻击）",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py", "core/loadout_ocr.py"],
        risk="high",
        note="枪械灵化形态基础值。",
    ),
    "lich_valence.json": _e(
        "damage",
        "scripts/build_lich_valence.py",
        "英文 wiki：IsLichWeapon 名单 + Kuva (Variant) / Tenet / Coda 页的元素与 25–60% 范围",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py", "core/loadout_ocr.py"],
        risk="high",
        note="玄骸/信条额外元素加成的合法范围（非当期效价表）。",
    ),
    "co_behavior.json": _e(
        "damage",
        "scripts/build_co_behavior.py",
        "英文 wiki Condition Overload (Mechanic) Attack Catalog（只收默认/灵化形态）",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py"],
        risk="high",
        note="创口溃烂（CO）桶别表。",
    ),
    "weapon_attacks.json": _e(
        "damage",
        "scripts/build_weapon_attacks.py",
        "英文 wiki Module:Weapons/data（Attacks）+ CO 页 Attack Catalog",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py"],
        risk="high",
        note="多段命中实例（segments/main/charge_seconds）。",
    ),
    "weapon_deployments.json": _e(
        "damage",
        "scripts/build_weapon_deployments.py",
        "英文 wiki Module:Weapons/data/archwing（大气 / 空战两条）",
        source_rev="_meta.wiki_snapshot",
        readers=["core/damage_calc.py"],
        risk="high",
        note="Archgun 地面/空战两种部署面板。",
    ),
    "riven_weapon_index.json": _e(
        "damage",
        "manual",
        "紫卡武器目录与已核实的物理词条资格",
        policy="manual_curated",
        readers=["core/riven_rating.py", "core/riven_pools.py"],
        note="仅含武器名称、别名、类别和词条资格证据。",
    ),
    "portable_display_names.json": _e(
        "damage",
        "manual",
        "完整模拟导出的名称键、国际服语言表与进化效果数值",
        source_rev="source.fingerprint",
        policy="manual_curated",
        readers=["core/portable_riven.py"],
        note="按引擎指纹、武器及敌人内部路径匹配。仅提供回图名称和英文进化说明。",
    ),
    # ================================================== drops_relics（掉落/遗物，高风险）
    "drops.json": _e(
        "drops_relics",
        "scripts/build_drops.py",
        "WFCD warframe-drop-data + DE 官方掉落页",
        observed="updated",
        readers=["core/drops.py", "core/wiki_intro.py", "core/search.py", "core/formatters.py"],
        risk="high",
        note="source 指向固定 WFCD commit 的 all.slim.json。",
    ),
    "relic_index.json": _e(
        "drops_relics",
        "scripts/kb/build_relic_index.py",
        "WFCD drop-data 遗物表（遗物 → 部件）",
        readers=["core/formatters.py", "core/wiki_intro.py", "core/commands/relic.py"],
        risk="high",
    ),
    "legacy_term_ids.json": _e(
        "drops_relics",
        "scripts/kb/build_relic_index.py",
        "WFCD Relics.json + DE 官方掉落页",
        readers=["core/drops.py", "core/formatters.py", "core/api_client.py"],
        risk="high",
    ),
    "bounty_pools.json": _e(
        "drops_relics",
        "manual",
        "DE ExportRewards（钢铁补池）+ DE 45.0.1 官方掉落表 tauRewards（熔城三据点 12 档）",
        readers=["core/formatters.py", "core/de_worldstate.py"],
        risk="high",
        note="熔城三据点 12 档取自 DE 45.0.1 tauRewards。",
    ),
    "de/sortie_rewards.json": _e(
        "drops_relics",
        "manual",
        "DE 官方导出 ExportSortieRewards_zh",
        readers=["core/formatters.py"],
        risk="high",
    ),
    # ================================================== names_zh（中文名/语言表，中风险）
    "de/bounty_jobs_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportBounties + dict.zh",
        readers=["core/de_worldstate.py", "core/render.py", "core/tents.py"],
        risk="medium",
    ),
    "de/challenges_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportChallenges + dict.zh",
        readers=["core/de_worldstate.py", "core/formatters.py", "core/push.py"],
        risk="medium",
    ),
    "de/conclave_zh.json": _e(
        "names_zh",
        "manual",
        "DE 官方语言表（dict.zh）",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/de_items_zh.json": _e(
        "names_zh",
        "manual",
        "DE 官方本地化导出（EN↔CN）",
        readers=["core/api_client.py", "core/search.py"],
        risk="medium",
    ),
    "de/events_zh.json": _e(
        "names_zh",
        "manual",
        "DE 官方语言表（dict.zh）",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/languages.json": _e(
        "names_zh",
        "manual",
        "WFCD worldstate 英文语言表",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    # ---- v1.3.1 国际服英文：与中文表同源（PEP dict.en + 同一批 Export*），build_de_data.py --lang en 生成
    "de/languages_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE dict.en + oracle 补充词表（精简 /Lotus/Language/*；--lang en 生成）",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/nodes_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportRegions + dict.en，45.0.2 双语 ExportRegions 定向覆盖节点和星区名称",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/mission_types_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportMissionTypes + dict.en（全大写转首字母大写）",
        readers=["core/de_worldstate.py"],
        risk="low",
    ),
    "de/challenges_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportChallenges + dict.en",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/bounty_jobs_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportBounties + dict.en",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/name_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE Export{Weapons,Warframes,Resources,Upgrades,Arcanes,…} 的 name 键 + dict.en",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/factionsData_en.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportFactions + dict.en",
        readers=["core/de_worldstate.py"],
        risk="low",
    ),
    "de/languages_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE dict.zh + oracle 补充词表（精简 /Lotus/Language/*）",
        readers=["core/de_worldstate.py", "main.py"],
        risk="medium",
    ),
    "de/mission_types_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportMissionTypes + dict.zh",
        readers=["core/de_worldstate.py", "core/formatters.py"],
        risk="medium",
    ),
    "de/mod_names_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportUpgrades + dict.zh",
        readers=["core/formatters.py"],
        risk="medium",
        note="官方 MOD 名集合（列表），供奖励卡类型/名称判定。",
    ),
    "de/name_bilingual.json": _e(
        "names_zh",
        "scripts/build_name_bilingual.py",
        "DE dict.en/zh 同键对（命名空间 Mods/Weapons/Suits/Items）",
        readers=["core/matching.py", "core/commands/wiki_misc.py"],
        risk="medium",
    ),
    "de/name_en_zh.json": _e(
        "names_zh",
        "scripts/build_name_en_zh.py",
        "browse.wf public-export-plus dict.en.json + dict.zh.json",
        observed="_meta.generated",
        readers=["core/api_client.py", "core/search.py"],
        risk="medium",
    ),
    "de/name_zh.json": _e(
        "names_zh",
        "manual",
        "DE 官方导出（物品路径 → 官方简中）",
        readers=["core/de_worldstate.py", "core/formatters.py"],
        risk="medium",
        note="主表；name_zh_wfcd.json 只补其缺键，不覆盖。",
    ),
    "de/name_zh_wfcd.json": _e(
        "names_zh",
        "scripts/build_name_zh_wfcd.py",
        "WFCD warframe-items data/json/i18n/zh.json",
        readers=["core/de_worldstate.py"],
        risk="medium",
        note="只收 name_zh.json 没有的键；生成器支持 --check 可复现校验。",
    ),
    "de/nightwave_zh.json": _e(
        "names_zh",
        "manual",
        "NyxBot 官方导出（DE 语言表）",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "de/nodes_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportRegions + dict.zh，45.0.2 双语 ExportRegions 定向覆盖节点和星区名称",
        readers=["core/de_worldstate.py", "core/formatters.py", "core/push.py"],
        risk="medium",
    ),
    "de/recipe_names_zh.json": _e(
        "names_zh",
        "build_de_data.py",
        "DE ExportRecipes + dict.zh",
        readers=["core/formatters.py"],
        risk="medium",
        note="官方配方名集合（列表）。",
    ),
    "de/storeitems_zh.json": _e(
        "names_zh",
        "scripts/build_storeitems_zh.py",
        "warframe-public-export-plus ExportResources + dict.zh",
        observed="_meta.built",
        readers=["core/api_client.py"],
        risk="medium",
    ),
    "de/zh_ext.json": _e(
        "names_zh",
        "scripts/build_zh_ext.py",
        "DE 官方语言包全量抽取（卡面命名空间）",
        readers=["core/de_worldstate.py"],
        risk="medium",
    ),
    "baro_names_zh.json": _e(
        "names_zh",
        "scripts/build_baro_names.py",
        "DE dict.en/zh（奸商商品名）",
        readers=["core/baro.py", "core/formatters.py"],
        risk="medium",
    ),
    "wiki_effect_zh.json": _e(
        "names_zh",
        "scripts/merge_effect_zh.py",
        "本仓 agent 逐条翻译 + 官方增幅卡整句替换",
        observed="_meta.generated",
        readers=["core/wiki_intro.py", "core/commands/wiki_misc.py"],
        risk="medium",
        note="归一化英文效果文本 → 中文译文；含人工覆盖行。",
    ),
    # ================================================== rotation（轮换/到期，高风险）
    "rotations.json": _e(
        "rotation",
        "runtime",
        "静态轮换骨架 + 运行期自动获取",
        observed="tenet.valence_snapshot",
        policy="rotating",
        check="valence",
        readers=[
            "core/api_client.py",
            "core/formatters.py",
            "core/loadout_ocr.py",
            "core/push.py",
            "core/commands/rotations.py",
            "main.py",
        ],
        override="runtime_refresh",
        risk="high",
        note="包内只校验无值轮换骨架；运行期校验当前批效价完整性，再判快照窗口与数值新鲜度。",
    ),
    "de/acrichis_week.json": _e(
        "rotation",
        "runtime",
        "游戏内言录使货单实拍 + wiki《Acrithis》",
        observed="observed",
        policy="rotating",
        check="expiry",
        readers=["core/api_client.py", "main.py"],
        override="runtime_refresh",
        risk="high",
        note="包内仅静态候选目录；运行期校验商品/价格与每周一 00:00 UTC 到期时间。",
    ),
    "de/natahgasa_week.json": _e(
        "rotation",
        "runtime",
        "wiki《Natahgasa》当期 Wares",
        observed="observed",
        policy="rotating",
        check="natahgasa_expiry",
        readers=["core/api_client.py", "main.py"],
        override="runtime_refresh",
        risk="high",
        note="包内仅静态商品/材料译名目录；运行期按周一 00:00 UTC 划周，强制核对货单更新日期与全部材料消耗。",
    ),
    "de/acrichis_pool.json": _e(
        "rotation",
        "build_de_data.py",
        "DE ExportVendors（言录使货架池） + dict.zh",
        readers=["core/api_client.py"],
        risk="low",
    ),
    "de/palladino_shop.json": _e(
        "rotation",
        "manual",
        "wiki Riven_Sliver + DE 官方 language 表",
        policy="manual_curated",
        readers=["core/formatters.py", "core/commands/progress.py"],
        risk="medium",
        note="常驻、无轮换库存；每周限购，周一 00:00 UTC 重置（重置确定性推算）。",
    ),
    "de/steel_shop.json": _e(
        "rotation",
        "manual",
        "wiki Steel_Essence + DE 官方 language 表",
        policy="manual_curated",
        readers=["core/formatters.py"],
        risk="medium",
        note="商品/轮换顺序按 epoch 推算；规则变更需人工核对。",
    ),
    # ================================================== community（社区快照通道）
    "arb_ratings.json": _e(
        "community",
        "scripts/build_arb_ratings.py",
        "arbi.wf.wiki 排行榜中位数（社区实测，非官方）",
        observed="_updated",
        policy="max_age",
        max_age_days=14,
        readers=["core/arbi.py", "core/api_client.py"],
        override="community_snapshot",
        risk="medium",
        note="客户端每 3 小时检查社区快照。",
    ),
    "baro_history.json": _e(
        "community",
        "scripts/build_baro_history.py",
        "wiki.warframe.com · Module:Baro/data",
        observed="fetched",
        policy="max_age",
        max_age_days=14,
        check="baro_missed",
        readers=["core/baro.py", "core/formatters.py"],
        override="community_snapshot",
        risk="medium",
        note="判据走 core.baro.missed_visits（到访缺失即重建），不单看年龄。",
    ),
    "de/wiki_disp.json": _e(
        "community",
        "scripts/build_disposition.py",
        "wiki Riven_Mods 倾向表（CC BY-NC-SA）",
        observed="snapshot",
        policy="manual_curated",
        readers=["core/api_client.py"],
        override="runtime_refresh",
        risk="low",
        oss=False,
        note="2026-10 DE 取消紫卡倾向后冻结：不再重抓、不进社区快照，只作「倾向取消前的旧截图」判据。"
        "开源 / 市场包不随附（OSS_EXCLUDE_FILES），缺失时只少这条提示。",
    ),
    "dispositions_rivenmirror.json": _e(
        "community",
        "scripts/build_disposition.py",
        "wiki 主源 + riven-mirror 兜底 + WM 类别",
        readers=["core/api_client.py", "core/matching.py"],
        risk="low",
        note="运行期覆盖同名条目并追加缺失；与 wiki_disp 同一次 wiki 解析。2026-10 倾向取消后冻结为"
        "「取消前旧倾向」，只用于倾向卡的数值缩放提示与旧截图判据。",
    ),
    # ================================================== market（市场/紫卡）
    "junk.json": _e(
        "market",
        "manual",
        "人工策展（name 需与 WM url_name 对齐）",
        policy="manual_curated",
        readers=["core/commands/market.py"],
        risk="low",
        note="空池时回落动态采样计算性价比。",
    ),
    "lich_weapons.json": _e(
        "market",
        "scripts/build_lich_names.py",
        "weapons_stats + DE 官方中文 + WM",
        readers=["core/api_client.py", "core/commands/riven.py"],
        risk="medium",
    ),
    "de/riven_families.json": _e(
        "market",
        "scripts/build_riven_families.py",
        "DE ExportWeapons.parentName + wiki 双模式键",
        observed="_generated_at",
        readers=["core/api_client.py", "core/matching.py", "core/commands/market.py"],
        risk="medium",
        note="家族 = 沿 parentName 上溯；mtime 缓存护栏不等于新鲜度。",
    ),
    "de/riven_weapons_tc.json": _e(
        "market",
        "scripts/build_riven_weapons_tc.py",
        "DE 44.1.4 英文与繁中客户端同键名称、紫卡条目与家族表",
        readers=["core/matching.py", "core/local_riven_ocr/weapon_identity.py"],
        risk="medium",
    ),
    "de/riven_tc_ui.json": _e(
        "market",
        "scripts/build_riven_weapons_tc.py",
        "DE 44.1.4 客户端词表与审校繁中界面文案",
        readers=["core/i18n.py"],
        risk="medium",
    ),
    "de/riven_pools.json": _e(
        "market",
        "scripts/build_riven_pools.py",
        "DE 官方 Public Export（ExportUpgrades_en / ExportWeapons_en）+ warframe-public-export-plus"
        "（MIT；词条正负与限制、武器兼容标签）+ 本地抽样覆盖层 de/riven_pools_survey.json",
        observed="_generated_at",
        readers=["core/riven_pools.py", "core/commands/riven.py"],
        risk="medium",
        note="词条池证据表（「词条范围」按武器过滤用）。静态快照：上游改动须重跑生成器，"
        "`--check` 可复现校验；`_inputs` 记四份输入文件的摘要。2026-10-25 起不再使用 wfsim。",
    ),
    "de/riven_pools_survey.json": _e(
        "market",
        "scripts/survey_riven_pools.py",
        "warframe.market /v1/auctions/search 逐词条带过滤计数（本地抽样）",
        observed="_surveyed",
        policy="manual_curated",
        readers=["scripts/build_riven_pools.py"],
        risk="medium",
        note="抽样覆盖层：只被生成器读（运行期不读），合并进 de/riven_pools.json 的 "
        "families[*].survey。WM 速率受限，补抽样要慢跑（脚本内置 2.5s/请求 + 退避）。",
    ),
    # ================================================== world（世界状态/节点）
    "de/solNodes.json": _e(
        "world",
        "manual",
        "WFCD worldstate 字典（节点 → 任务/星球）",
        policy="manual_curated",
        readers=["core/de_worldstate.py", "core/formatters.py"],
        risk="low",
    ),
    "de/missionTypes.json": _e(
        "world",
        "manual",
        "WFCD worldstate 字典（任务类型英文表）",
        policy="manual_curated",
        readers=["core/de_worldstate.py", "core/formatters.py"],
        risk="low",
    ),
    "de/sortieData.json": _e(
        "world",
        "manual",
        "WFCD worldstate 字典（突击首领/词缀）",
        policy="manual_curated",
        readers=["core/de_worldstate.py"],
        risk="low",
    ),
    "de/factionsData.json": _e(
        "world",
        "build_de_data.py",
        "DE ExportFactions + dict.zh",
        readers=["core/de_worldstate.py"],
        risk="low",
    ),
    "bounty_job_names.json": _e(
        "world",
        "manual",
        "旧赏金名称兜底表（DE 导出前的历史表）",
        policy="manual_curated",
        readers=["core/de_worldstate.py", "core/formatters.py"],
        risk="low",
        note="新版完整表见 de/bounty_jobs_zh.json（build_de_data.py 生成）。",
    ),
    "de/eidolon_job_manifest.json": _e(
        "world",
        "manual",
        "github.com/calamity-inc/wf.browse.oracle data/EidolonJobManifest.json（DE /Lotus/Types/Game/EidolonJobManifest 资产的社区镜像；PEP 未收录）",
        readers=["core/tents.py"],
        risk="medium",
        note="小帐篷按「世界种子 + JobManifest」推算点位当前赏金；2026-09-24 人工拷贝落地（3f58319），与 oracle.browse.wf/location-bounties 对拍一致。",
    ),
    "de/venus_job_manifest.json": _e(
        "world",
        "manual",
        "oracle VenusJobManifest（senpai 分支）",
        readers=["core/tents.py"],
        risk="medium",
        note="金星 DE 不下发 manifest，用 oracle 默认分支点位补；on_card=False。",
    ),
    "synth_targets.json": _e(
        "world",
        "manual",
        "WFCD warframe-worldstate-data synthTargets.json（西蒙斯扫描目标出现地点）",
        policy="on_upstream_change",
        readers=["core/de_worldstate.py"],
        risk="low",
        note="西蒙斯扫描目标出现地点表；09-11 接手基线自带的 WFCD 拷贝（格式与 warframe-worldstate-data 一致），上游变了再人工更新。",
    ),
    # ================================================== misc
    "search_rows.tsv.gz": _e(
        "names_zh",
        "scripts/build_search_index.py",
        "随包 DE 中英文名称、物品译名、别名和掉落物名称",
        readers=["core/search.py"],
        risk="low",
        note="仅从包内加载；源表摘要或索引无效时从源表重建。",
    ),
    "aliases.json": _e(
        "misc",
        "manual",
        "人工轻量词库（wm_items / riven_items / wiki / clarify）",
        policy="manual_curated",
        readers=["core/api_client.py", "core/search.py", "core/commands/market.py"],
        risk="medium",
        note="可自由扩充；重启或重载后生效。",
    ),
    # ================================================== asset（字体 / 图标）
    asset_packs.MANIFEST: _e(
        "asset",
        "scripts/build_asset_packs.py",
        "随插件发布的冻结资产包清单",
        policy="static_asset",
        readers=["core/asset_packs.py"],
        risk="high",
        note="仅随包清单授权内容。运行目录的同名文件不参与资产校验。",
    ),
    "local_ocr_assets.json": _e(
        "asset",
        "scripts/lock_ocr_wheels.py",
        "PyPI 官方版本 JSON + RapidOCR 3.10.0 default_models.yaml",
        policy="static_asset",
        readers=["core/local_ocr_install.py"],
        risk="high",
        note="64 位 CPython 3.12：Linux x86_64 / ARM64（glibc 2.28+）、Windows x86_64、"
        "macOS 14+ Apple Silicon。每端冻结 25 个 wheel，四端共用 3 个模型，按字节数和 SHA256 校验。",
    ),
    "fonts/*": _e(
        "asset",
        "scripts/build_font_subset.py",
        "完整 TTC（scripts/fetch_font.py）+ 子集 OTF（scripts/build_font_subset.py）",
        policy="static_asset",
        readers=["core/render.py"],
        risk="low",
        note="按缺字事件/语料变化重建子集；完整字体仅版本/字形需求更新，无日历过期。",
    ),
    "icons/**": _e(
        "asset",
        "manual",
        "Warframe 官方 Fan Kit 极性图标",
        policy="static_asset",
        readers=["core/render.py"],
        risk="low",
        note="按新增极性/视觉资源变更更新，不安排联网刷新。",
    ),
    # ================================================== runtime_cache（运行期缓存，不随包）
    "wm_ranks.json": _e(
        "runtime_cache",
        "runtime",
        "WM warframemarket 价格排行（运行期爬取）",
        policy="runtime_cache",
        readers=["core/api_client.py"],
        override="runtime_only",
        risk="low",
        tracked=False,
        note="被 .gitignore 忽略，只在运行目录；不随包分发。",
    ),
    "riven_weekly.json": _e(
        "runtime_cache",
        "runtime",
        "DE 官方紫卡周报（运行期查询）",
        policy="runtime_cache",
        readers=["core/api_client.py"],
        override="runtime_only",
        risk="low",
        tracked=False,
        note="被 .gitignore 忽略，只在运行目录；不随包分发。",
    ),
    "riven_rt.json": _e(
        "runtime_cache",
        "runtime",
        "紫卡 WM 现价快照（WM 拍卖；2026-10-23 加，10-25 起只手动拉）",
        policy="runtime_cache",
        readers=["core/api_client.py"],
        override="runtime_only",
        risk="low",
        tracked=False,
        note="被 .gitignore 忽略，只在运行目录；不随包分发。游标续跑 + 覆盖率闸门见 crawl_riven_realtime。",
    ),
}


# ------------------------------------------------------------------ 工具
def _dig(obj, path):
    """按 ``a.b.c`` 点路径取值；任一层缺失 / 非对象返回 ``None``。"""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _is_wildcard(key: str) -> bool:
    return "*" in key


def _registered(name: str) -> bool:
    """某个相对路径是否被 REGISTRY 覆盖（含通配键）。"""
    for key in REGISTRY:
        if name == key or (_is_wildcard(key) and fnmatch.fnmatch(name, key)):
            return True
    return False


def _discover_tracked(data_dir: Path):
    """列出 data_dir 下仍存在的 Git 跟踪文件（相对 data_dir）。

    没有可用的跟踪清单时返回 ``None``，调用方退回 ``rglob`` 扫 ``*.json``。
    只读命令，不改工作树。
    """
    try:
        p = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=str(data_dir),
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    # 解压在其他仓库的忽略目录时，Git 会成功返回空清单。仍需检查包内 JSON。
    if p.returncode != 0 or not p.stdout:
        return None
    return [
        name
        for name in p.stdout.decode("utf-8", "replace").split("\0")
        if name and (data_dir / name).is_file()
    ]


def _parse_time(value):
    """把登记到的内容时间解析为 aware datetime；解析不了返回 ``None``。"""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:  # 只写日期的（如 "2026-10-16"）按 UTC 计
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _iter_candidates(data_dir: Path, tracked_files):
    """待核对的相对路径清单（排除 ``_cache/`` 与 tracked=False 的运行期缓存）。"""
    if tracked_files is not None:
        names = [str(x) for x in tracked_files]
    else:
        names = _discover_tracked(data_dir)
        if names is None:
            try:
                names = [p.relative_to(data_dir).as_posix() for p in data_dir.rglob("*.json")]
            except OSError:
                names = []
    out = []
    for raw in names:
        name = raw.replace("\\", "/")
        parts = name.split("/")
        if "_cache" in parts or any(part.startswith("._") for part in parts):
            continue
        if name in REGISTRY and not REGISTRY[name].get("tracked", True):
            continue
        out.append(name)
    return out


def acrithis_seed_problems(data) -> list[str]:
    """包内仅含静态候选价目与周规则，不得携带当前周货单。"""
    if not isinstance(data, dict):
        return ["言录使种子不是对象"]
    problems = []
    for key in ("items", "expiry", "observed", "source"):
        if key in data:
            problems.append(f"言录使种子残留动态字段：{key}")
    catalog = data.get("_en_catalog")
    expected = {
        "Melee Riven Mod",
        "Companion Weapon Riven Mod",
        "Orokin Reactor",
        "Secondary Arcane Adapter",
        "Pistol Riven Mod",
        "Shotgun Riven Mod",
        "Orokin Catalyst",
        "Zaw Riven Mod",
        "Primary Arcane Adapter",
        "Forma",
        "Kitgun Riven Mod",
        "Exilus Warframe Adapter",
        "Exilus Weapon Adapter",
        "Rifle Riven Mod",
        "10,000 Kuva",
    }
    if not isinstance(catalog, dict) or set(catalog) != expected:
        problems.append("言录使候选目录缺项或含未知条目")
    if isinstance(catalog, dict):
        for key, item in catalog.items():
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not item["name"].strip()
                or type(item.get("price")) is not int
                or item["price"] <= 0
                or ("qty" in item and (type(item["qty"]) is not int or item["qty"] <= 0))
            ):
                problems.append(f"言录使候选价目/译名畸形：{key}")
    notes = data.get("_zh_official_notes")
    if (
        not isinstance(notes, dict)
        or set(notes)
        != {
            "Secondary Arcane Adapter",
            "Archgun Arcane Adapter",
            "Primary Arcane Adapter",
            "Melee Arcane Adapter",
            "Amp Arcane Adapter",
        }
        or any(not isinstance(v, str) or not v.strip() for v in notes.values())
    ):
        problems.append("言录使静态官方译名缺项或畸形")
    if data.get("_reset_rule") != "每周一 00:00 UTC 轮换（wiki《Acrithis》页实时口径）":
        problems.append("言录使周轮换规则缺失或畸形")
    if (
        not isinstance(data.get("_catalog_price_source"), str)
        or not data["_catalog_price_source"].strip()
    ):
        problems.append("言录使静态价目来源缺失")
    return problems


def natahgasa_seed_problems(data) -> list[str]:
    """包内仅含静态译名目录与周规则，不得携带当前周货单动态字段。"""
    if not isinstance(data, dict):
        return ["娜塔喀萨种子不是对象"]
    problems = []
    for key in ("items", "expiry", "observed", "updated_label", "source"):
        if key in data:
            problems.append(f"娜塔喀萨种子残留动态字段：{key}")
    catalog = data.get("_en_catalog")
    required_items = {
        "Veiled Riven Cipher",
        "Umbra Forma",
        "3 Day Affinity Booster",
        "Exilus Weapon Adapter",
        "Tauforged Azure Archon Shard",
        "Violet Archon Shard",
        "Vosfor Cache",
        "Kuva",
    }
    if not isinstance(catalog, dict) or not required_items.issubset(set(catalog)):
        problems.append("娜塔喀萨商品译名目录缺项")
    if isinstance(catalog, dict):
        for key, item in catalog.items():
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not item["name"].strip()
            ):
                problems.append(f"娜塔喀萨商品译名畸形：{key}")
    resources = data.get("_resource_catalog")
    required_resources = {
        "Chips",
        "Hive-Drowned Core",
        "Sentient Vitalizer",
        "Distilled Lashali",
        "Hydraulystic Fluid",
        "Lastbloom Signet",
        "Universal Amniotika",
        "Chimeric Distillate",
    }
    if not isinstance(resources, dict) or not required_resources.issubset(set(resources)):
        problems.append("娜塔喀萨材料译名目录缺项")
    if isinstance(resources, dict):
        for key, value in resources.items():
            if not isinstance(value, str) or not value.strip():
                problems.append(f"娜塔喀萨材料译名畸形：{key}")
    if data.get("_reset_rule") != "每周一 00:00 UTC 轮换（wiki《Natahgasa》页 Wares 实时口径）":
        problems.append("娜塔喀萨周轮换规则缺失或畸形")
    return problems


def valence_seed_problems(data) -> list[str]:
    """包内效价仅保留名称与轮换骨架；动态字段即使为空也拒绝。"""
    problems = []
    forbidden = {
        "element",
        "bonus",
        "valence_snapshot",
        "valence_source",
        "valence_values_since",
        "batch_values_since",
    }

    def scan(value, trail):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in forbidden:
                    problems.append(f"效价种子残留动态字段：{trail}.{key}")
                scan(child, f"{trail}.{key}")
        elif isinstance(value, list):
            for i, child in enumerate(value):
                scan(child, f"{trail}[{i}]")

    if not isinstance(data, dict):
        return ["效价种子不是对象"]
    for sec, mode, count in (("tenet", "refresh_only", 5), ("coda", "batch_cycle", 7)):
        d = data.get(sec)
        if not isinstance(d, dict):
            problems.append(f"效价种子缺少 {sec} 骨架")
            continue
        scan(d, sec)
        epoch = _parse_time(d.get("epoch"))
        try:
            raw_epoch = datetime.fromisoformat(d.get("epoch", ""))
            good_epoch = epoch is not None and raw_epoch.tzinfo is not None
        except (TypeError, ValueError):
            good_epoch = False
        if (
            d.get("mode") != mode
            or not good_epoch
            or type(d.get("period_hours")) is not int
            or d["period_hours"] <= 0
        ):
            problems.append(f"效价种子 {sec} 轮换规则畸形")
        if sec == "coda":
            batches = d.get("batches")
            if (
                not isinstance(batches, list)
                or len(batches) != 2
                or d.get("batch_label") != ["A", "B"]
                or type(d.get("anchor_idx")) is not int
                or d["anchor_idx"] not in (0, 1)
            ):
                problems.append("效价种子 coda 批次骨架畸形")
                continue
        else:
            batches = [d.get("items")]
        names = []
        for batch in batches:
            if not isinstance(batch, list) or len(batch) != count:
                problems.append(f"效价种子 {sec} 名称数量不完整")
                continue
            for item in batch:
                if not isinstance(item, dict) or any(
                    not isinstance(item.get(k), str) or not item[k].strip() for k in ("en", "cn")
                ):
                    problems.append(f"效价种子 {sec} 缺少名称")
                else:
                    names.append(item["en"])
        if len(names) != len(set(names)):
            problems.append(f"效价种子 {sec} 名称重复")
    return problems


# ------------------------------------------------------------------ 判定
def _judge_timed(meta: dict, data, now: datetime) -> tuple[str, str, str, dict]:
    """``rotating`` / ``max_age`` 的判定；返回判定、兼容说明、原因码与参数。"""
    if not isinstance(data, dict):
        if meta["policy"] == "max_age":
            return (
                "unknown",
                "没有内容时间，无法判新鲜（文件不可读或非对象）",
                "invalid_timed_data",
                {},
            )
        return "stale", "文件不可读或非对象，无法判定轮次", "invalid_rotation", {}
    check = meta.get("check")
    if check == "valence":
        from .api_client import WarframeClient

        bad = []
        for sec in ("tenet", "coda"):
            d = data.get(sec) or {}
            try:
                if not WarframeClient.valence_data_complete(d, now):
                    bad.append(f"{sec}（当前批效价尚未完整取得）")
                elif WarframeClient.valence_is_stale(d, now):
                    bad.append(sec)
                elif WarframeClient.valence_values_stale(d, now):
                    bad.append(f"{sec}（数值疑似仍是上一轮，wiki 未完整更新）")
            except Exception:  # noqa: BLE001 - epoch 缺失等一律算过期
                bad.append(sec)
        if bad:
            return (
                "stale",
                "效价快照不在本轮窗口（" + "、".join(bad) + " 段）",
                "valence_expired",
                {},
            )
        return "ok", "效价快照在本轮窗口内", "valence_current", {}
    if check == "expiry":
        from .api_client import community_acrithis_ok

        ok, reason = community_acrithis_ok(data, now)
        if not ok:
            return "stale", reason, "acrichis_invalid", {"expiry": data.get("expiry")}
        return (
            "ok",
            f"未到期（expiry={data.get('expiry')!r}）",
            "acrichis_current",
            {"expiry": data.get("expiry")},
        )
    if check == "natahgasa_expiry":
        from .api_client import community_natahgasa_ok

        ok, reason = community_natahgasa_ok(data, now)
        if not ok:
            return "stale", reason, "natahgasa_invalid", {"expiry": data.get("expiry")}
        return (
            "ok",
            f"未到期（expiry={data.get('expiry')!r}）",
            "natahgasa_current",
            {"expiry": data.get("expiry")},
        )
    if check == "baro_missed":
        try:
            from . import baro

            missed = baro.missed_visits(now, grace_hours=baro.STALE_GRACE_HOURS, history=data)
            if missed is None:
                return "unknown", "末次到访日期缺失或无效，无法判定漏访次数", "baro_unknown", {}
            if missed > 0:
                return (
                    "stale",
                    f"快照后已有 {missed} 次到访超过 3 天仍未收录",
                    "baro_missed",
                    {"count": missed},
                )
            recent = baro.missed_visits(now, history=data)
        except Exception as exc:  # noqa: BLE001
            return (
                "stale",
                f"奸商到访判据起不来：{exc!r}",
                "baro_check_failed",
                {"diagnostic": repr(exc)},
            )
        if recent:
            return "ok", "本次到访进行中或刚结束，wiki 通常 1–3 天内收录", "baro_recent", {}
        return "ok", "已含最近一次到访", "baro_current", {}
    obs_path = meta.get("observed")
    obs = _dig(data, obs_path) if obs_path else None
    dt = _parse_time(obs)
    if dt is None:
        return "unknown", "没有内容时间，无法判新鲜", "no_content_time", {}
    days = meta.get("max_age_days")
    if days is not None and now - dt > timedelta(days=days):
        return (
            "stale",
            f"内容时间 {obs} 已超过 {days} 天",
            "content_expired",
            {"time": obs, "days": days},
        )
    return "ok", f"内容时间 {obs}（上限 {days} 天）", "content_current", {"time": obs, "days": days}


# 大表（weapons_stats 等几 MB）只为取一两个字段：按文件身份和修改戳缓存取出的小值，
# 不缓存整份对象（面板每次刷新都会调 evaluate，2GB 机器上不能反复全量解析 / 常驻大对象）。
_FIELD_CACHE: dict[str, tuple[tuple, dict]] = {}


def _cacheable_stat(st) -> bool:
    """小文件直接核对内容，大表跨过文件系统时间戳的同一秒后再复用。"""
    # 低精度文件系统原位等长写入时，设备、inode、mtime、ctime 和长度可能全部不变。
    # 8 KiB 以下的表读取很便宜。其余文件刚更新时既不命中旧结果，也不留下过渡结果。
    return st.st_size >= 8192 and time_ns() - max(st.st_mtime_ns, st.st_ctime_ns) >= 1_000_000_000


def _check_ocr_asset_counts(data):
    from packaging.utils import parse_wheel_filename

    from .local_ocr_install import MODEL_HASHES, PLATFORMS, PURE_WHEEL, WHEEL_COUNT, platform_assets

    for key in PLATFORMS:
        wheels = platform_assets(data, key).get("dependencies")
        if not isinstance(wheels, list) or len(wheels) != WHEEL_COUNT:
            raise ValueError(f"{key} 应有 {WHEEL_COUNT} 个冻结 wheel")
        names = set()
        pure = 0
        for wheel in wheels:
            if not isinstance(wheel, dict) or not isinstance(wheel.get("filename"), str):
                raise ValueError(f"{key} 缺少 wheel 文件名")
            name, _, _, tags = parse_wheel_filename(wheel["filename"])
            names.add(name)
            pure += PURE_WHEEL in tags
        if len(names) != WHEEL_COUNT or pure != 16:
            raise ValueError(f"{key} 应有 16 个通用包和 9 个原生包，包名须唯一")
    models = data.get("models")
    if not isinstance(models, list) or len(models) != len(MODEL_HASHES):
        raise ValueError(f"四端应共用 {len(MODEL_HASHES)} 个冻结模型")


def _fields(path: Path, meta: dict) -> dict:
    """取 observed / source_rev / 顶层类型名（带缓存）；读不了返回 ``{"error": ...}``。

    ``type`` = ``type(data).__name__``（``dict`` / ``list`` / …）—— 有效数据账本用它
    比对「运行副本与随包种子是不是同一种东西」，省得为看类型再整份解析一遍大表。
    """
    try:
        st = path.lstat() if path.name == asset_packs.MANIFEST else path.stat()
        stamp = paths._file_stamp(st)
        if path.name == "search_rows.tsv.gz":
            from .search import _packed_rows, _source_paths

            stamp = (stamp, *(paths._file_stamp(src.stat()) for src in _source_paths(path.parent)))
    except OSError as exc:
        return {"error": repr(exc), "diagnostic": repr(exc), "reason_code": "file_unreadable"}
    key = str(path)
    cacheable = _cacheable_stat(st)
    if cacheable:
        hit = _FIELD_CACHE.get(key)
        if hit is not None and hit[0] == stamp:
            return hit[1]
    _FIELD_CACHE.pop(key, None)
    try:
        # 与面板时效栏及掉落查询共享随包掉落表。空值仍走原读取以保留诊断。
        data = (
            paths.load_json(path) if cacheable and path == paths.PKG_DATA / "drops.json" else None
        )
        if path.name == asset_packs.MANIFEST:
            asset_packs.load_manifest(path.parent)
            data = {"schema": 1}
        elif path.name == "search_rows.tsv.gz":
            if _packed_rows(path) is None:
                raise ValueError("检索索引无效或与源表不符")
            out = {"type": "search_index"}
            if cacheable:
                _FIELD_CACHE[key] = (stamp, out)
            return out
        elif not data:
            data = json.loads(path.read_text(encoding="utf-8"))
        if path.name == "local_ocr_assets.json":
            _check_ocr_asset_counts(data)
    except (OSError, ValueError) as exc:
        return {"error": repr(exc), "diagnostic": repr(exc), "reason_code": "file_unreadable"}
    out = {"type": type(data).__name__}
    if meta["risk"] == "high" and meta["policy"] not in TIMED_POLICIES:
        required = {
            "damage_faction.json": ("table",),
            "mods_stats.json": ("mods", "names"),
            "arcanes_stats.json": ("arcanes",),
            "enemies.json": ("enemies",),
            "stances_stats.json": ("stances",),
            "co_behavior.json": ("weapons",),
            "sortie_rewards.json": ("tiers",),
            "drops.json": ("items", "places"),
        }.get(path.name, ())
        if not isinstance(data, dict) or not any(not key.startswith("_") for key in data):
            out.update(error="高风险静态表缺少有效数据", reason_code="empty_static_data")
        elif missing := [k for k in required if not isinstance(data.get(k), dict) or not data[k]]:
            out.update(
                error="缺少非空数据对象：" + "、".join(missing),
                reason_code="missing_objects",
                params={"fields": missing},
            )
        elif path.name == "mods_stats.json" and not all(
            any(isinstance(row, dict) and row for row in data[k].values()) for k in required
        ):
            out.update(error="mods 和 names 必须包含有效的记录", reason_code="invalid_mod_rows")
        elif path.name == "weapons_stats.json" and not any(
            isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"].strip()
            for key, row in data.items()
            if not key.startswith("_")
        ):
            out.update(error="缺少带名称的武器记录", reason_code="missing_weapon_names")
    if isinstance(data, dict):
        for f in ("observed", "source_rev"):
            if meta.get(f):
                out[f] = _dig(data, meta[f])
    if cacheable:
        _FIELD_CACHE[key] = (stamp, out)
    return out


def _eval_one(
    key: str, meta: dict, data_dir: Path, now: datetime, resolve=None, context="auto"
) -> dict:
    row = {
        "file": key,
        "group": meta["group"],
        "policy": meta["policy"],
        "risk": meta["risk"],
        "status": "unknown",
        "detail": "",
        "observed": None,
        "source_rev": None,
    }

    def finish(status, detail, code, **params):
        return {
            **row,
            "status": status,
            "detail": detail,
            "verdict": status,
            "reason_code": code,
            "params": params,
            "observed_at": row["observed"],
            "action_code": {
                "invalid": "check_data",
                "missing": "restore_seed",
                "stale": "refresh",
                "unknown": "check_source",
            }.get(status, "none"),
        }

    known = bool(meta.get("producer")) and bool(meta.get("source"))
    tracked = bool(meta.get("tracked", True))
    wildcard = _is_wildcard(key)
    if wildcard:
        try:
            pattern = key + "/*" if key.endswith("/**") else key
            present = any(
                p.is_file()
                and not any(part.startswith("._") for part in p.relative_to(data_dir).parts)
                for p in data_dir.glob(pattern)
            )
        except OSError:
            present = False
    else:
        fpath = data_dir / key
        if resolve is not None and meta.get("override") in (
            "community_snapshot",
            "runtime_refresh",
        ):
            fpath = Path(resolve(key))  # 面板：看实际生效的那份（运行期刷新 / 社区快照优先）
        present = fpath.is_file()
    if tracked and not present:
        if not meta.get("oss", True):
            return finish(
                "not_bundled",
                "开源 / 市场包不随附，运行期首次从社区快照或刷新获取",
                "runtime_fetch",
            )
        return finish(
            "missing", f"缺文件：{key} 不在 {data_dir}", "missing", file=key, path=str(data_dir)
        )
    data = None
    if not wildcard and present:
        if meta["policy"] in TIMED_POLICIES:
            # 轮换 / 年龄类都是小文件，判据要整份对象：直接读，不缓存
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:  # 单个坏文件不拖垮整表
                row["diagnostic"] = repr(exc)
            if isinstance(data, dict):
                for f in ("observed", "source_rev"):
                    if meta.get(f):
                        row[f] = _dig(data, meta[f])
        elif meta["risk"] == "high" or meta.get("observed") or meta.get("source_rev"):
            got = _fields(fpath, meta)
            row["observed"] = got.get("observed")
            row["source_rev"] = got.get("source_rev")
            if meta["risk"] == "high":
                row["integrity"] = "invalid" if "error" in got else "ok"
                row["freshness_status"] = "no_ttl"
                if "error" in got:
                    row["diagnostic"] = got.get("diagnostic")
                    return finish(
                        "invalid",
                        got["error"],
                        got.get("reason_code", "file_unreadable"),
                        **got.get("params", {}),
                    )
    if meta["policy"] in TIMED_POLICIES:
        seed = context == "seed" or (
            context == "auto"
            and resolve is None
            and paths.run_dir().resolve() == paths.PKG_DATA.resolve()
            and fpath.resolve() == (paths.PKG_DATA / key).resolve()
        )
        if key == "de/acrichis_week.json" and seed:
            problems = acrithis_seed_problems(data)
            status = "stale" if problems else "ok"
            detail = (
                "；".join(problems) if problems else "包内仅含静态候选目录，周货单由运行期自动获取"
            )
            code = "acrichis_seed_invalid" if problems else "acrichis_seed"
            params = {}
        elif key == "de/natahgasa_week.json" and seed:
            problems = natahgasa_seed_problems(data)
            status = "stale" if problems else "ok"
            detail = (
                "；".join(problems) if problems else "包内仅含静态译名目录，周货单由运行期自动获取"
            )
            code = "natahgasa_seed_invalid" if problems else "natahgasa_seed"
            params = {}
        elif meta.get("check") == "valence" and seed:
            problems = valence_seed_problems(data)
            status = "stale" if problems else "ok"
            detail = "；".join(problems) if problems else "包内仅含轮换骨架，效价由运行期自动获取"
            code = "valence_seed_invalid" if problems else "valence_seed"
            params = {}
        else:
            status, detail, code, params = _judge_timed(meta, data, now)
        if status != "ok" or known:
            return finish(status, detail, code, **params)
    elif known:
        return finish("no_ttl", "不按时间判，上游变了再重建", "upstream_revision")
    return finish("unknown", "来源未确认：producer/source 缺一", "source_incomplete")


def evaluate(
    data_dir: Path | None = None,
    now: datetime | None = None,
    *,
    tracked_files: list[str] | None = None,
    resolve=None,
    context: str = "auto",
) -> list[dict]:
    """逐条判定登记项；返回行 ``{file, group, policy, risk, status, detail, observed, source_rev}``。

    * ``context``：auto 仅真实包内路径按无值种子校验；seed 显式检查包内投影；
      runtime 保持运行期新鲜度判据，不把缺值当正常。
    * ``data_dir`` 默认 ``paths.PKG_DATA``（只读包内种子）；
    * ``tracked_files`` 给出「应有」的相对路径清单（测试用）；缺省先试 ``git ls-files``，
      不可用或结果为空则 ``rglob`` 扫 ``*.json``（排除 ``_cache/`` 与 tracked=False 项）；
    * ``resolve``：可选 ``name -> Path``（面板传 ``paths.read_path``）——override 为
      ``community_snapshot`` / ``runtime_refresh`` 的文件改看实际生效的那份，免得把已刷新的
      运行期副本按旧种子报「过期」；其余文件仍读 ``data_dir``；
    * 单个坏 JSON 在对应行记录错误。高风险静态表单列 ``integrity`` 和 ``freshness_status``。
    """
    data_dir = Path(data_dir) if data_dir is not None else paths.PKG_DATA
    now = now or datetime.now(timezone.utc)
    if context not in ("auto", "seed", "runtime"):
        raise ValueError("context 必须是 auto / seed / runtime")
    rows = [_eval_one(key, meta, data_dir, now, resolve, context) for key, meta in REGISTRY.items()]
    for name in _iter_candidates(data_dir, tracked_files):
        if _registered(name):
            continue
        rows.append(
            {
                "file": name,
                "group": "unregistered",
                "policy": "unregistered",
                "risk": "high",
                "status": "unregistered",
                "verdict": "unregistered",
                "reason_code": "unregistered",
                "params": {"file": name},
                "observed_at": None,
                "action_code": "register",
                "detail": f"未登记：{name} 不在 core/data_registry.REGISTRY",
                "observed": None,
                "source_rev": None,
            }
        )
    return rows


def integrity_problems(rows) -> list[str]:
    """列出未登记、缺文件及高风险静态表损坏的文件与原因。

    供打包闸门（``dist/package_release.py``）与测试用。
    """
    out = []
    for r in rows:
        if r.get("status") == "unregistered":
            out.append(f"未登记：{r.get('file')}（{r.get('detail')}）")
        elif r.get("status") == "missing":
            out.append(f"缺文件：{r.get('file')}（{r.get('detail')}）")
        elif r.get("integrity") == "invalid":
            out.append(f"静态表损坏：{r['file']}（{r['detail']}）")
    return out


# ------------------------------------------------------------------ 有效数据账本（只读）
# 口径：:func:`evaluate` 判的是**包内种子**该不该重建；本项判的是「插件此刻实际读到
# 哪一份」—— 运行目录（``data/plugin_data/<插件名>/``）里的同名副本会**遮蔽**随包种子
# （``core.paths.read_path`` 运行目录优先），而副本只按「存在」被选中：
#   · 能解析但结构异常的副本仍会遮蔽种子，解析失败则回落种子；
#   · 升级后新种子比旧副本新，也照样用旧的。
# 本账本把这两类隐患摊开成一行行结论（只读：不改名 / 不删除 / 不写任何数据文件）。
LEDGER_VERDICTS = (
    "seed_in_use",  # 运行目录没有副本，用随包种子（正常）
    "seed_invalid",  # 生效的种子损坏
    "run_ok",  # 用运行目录副本，且不比种子旧（正常）
    "run_only",  # 运行期缓存（override=runtime_only），本就不随包（正常）
    "run_bad",  # 副本坏 / 校验不过 —— 坏 JSON 已回落种子（active=seed），校验不过仍在读它
    "run_unexpected",  # override=seed_only 却有副本（这个文件插件不会自己写）
    "run_older",  # 副本比随包种子旧（多半是升级前留下的）
    "none",  # 两边都没有（tracked=True ⇒ 随包种子缺失）
    "not_yet",  # 运行期缓存还没生成过（tracked=False）
)
# 需要处理的结论（面板「需要处理」/ CLI 退出码 / 测试用）
LEDGER_PROBLEMS = ("seed_invalid", "run_bad", "run_unexpected", "run_older")

_COMMUNITY_LOCAL: dict[str, str] | None = None


def _community_locals() -> dict[str, str]:
    """本地相对路径 → 社区快照名（反查 ``core/api_client.COMMUNITY_STATIC``）。

    反查失败（缺依赖 / 导入出错）⇒ 空表：这些文件退回通用结构校验，绝不因为
    反查失败而报错或误判。
    """
    global _COMMUNITY_LOCAL
    if _COMMUNITY_LOCAL is None:
        mapping: dict[str, str] = {}
        try:
            from .api_client import COMMUNITY_STATIC

            for name, spec in COMMUNITY_STATIC.items():
                local = spec.get("local") if isinstance(spec, dict) else None
                if local:
                    mapping[str(local)] = str(name)
        except Exception:  # noqa: BLE001 - 反查失败只影响校验精度，不该抛
            mapping = {}
        _COMMUNITY_LOCAL = mapping
    return _COMMUNITY_LOCAL


def _community_checker():
    """社区快照结构判据；拿不到时退回通用判据。"""
    try:
        from .api_client import community_static_issue

        return community_static_issue
    except Exception:  # noqa: BLE001 - 同上
        return None


def _content_issue(key: str, data, seed_type: str | None = None) -> tuple[str, str, dict] | None:
    """社区快照复用运行校验，其余副本检查根类型及非空。"""
    if isinstance(data, (dict, list)) and not data:
        return "empty_content", "内容为空", {}
    if remote := _community_locals().get(key):
        if checker := _community_checker():
            return checker(remote, data)
    if not isinstance(data, (dict, list)):
        return "invalid_root", "顶层不是对象或数组", {}
    actual = type(data).__name__
    if seed_type and actual != seed_type:
        return (
            "root_type_mismatch",
            f"顶层类型与随包种子不同（{actual} ≠ {seed_type}）",
            {"actual": actual, "expected": seed_type},
        )
    return None


def _blank_side() -> dict:
    """账本里「一份文件」的字段（不存在时 ``valid=None``）。"""
    return {
        "exists": False,
        "valid": None,
        "why": "",
        "reason_code": None,
        "params": {},
        "diagnostic": None,
        "observed": None,
        "size": None,
        "mtime": None,
    }


def _seed_side(path: Path, meta: dict) -> tuple[dict, str | None]:
    """随包种子那份：**只走 ``_fields`` 缓存**（不整份解析大表），返回 ``(side, 类型名)``。

    因此种子的 ``valid`` 是轻校验：能解析 + 顶层是对象/数组即算可用（种子本身由测试与
    打包闸门把关，账本不该为了判它把几 MB 的表再解析一遍）。
    """
    side = _blank_side()
    try:
        st = path.lstat() if path.name == asset_packs.MANIFEST else path.stat()
    except OSError:
        return side, None
    side["exists"] = True
    side["size"] = st.st_size
    side["mtime"] = st.st_mtime
    got = _fields(path, meta)
    if "error" in got:
        side.update(
            valid=False,
            why=f"读不了或解析失败：{got['error']}",
            reason_code=got.get("reason_code", "file_unreadable"),
            params=got.get("params", {}),
            diagnostic=got.get("diagnostic"),
        )
        return side, None
    side["observed"] = got.get("observed")
    kind = got.get("type")
    if kind in ("dict", "list", "search_index"):
        side["valid"] = True
    else:
        side.update(
            valid=False,
            why=f"顶层不是对象或数组（{kind}）",
            reason_code="seed_invalid_root",
            params={"type": kind},
        )
    return side, kind


# 运行副本校验结果按文件身份、修改戳和种子类型缓存：面板每次刷新都会调 ledger，
# wm_ranks 之类的副本不小，内容没变就不重新解析。
_RUN_CACHE: dict[str, tuple[tuple, dict]] = {}


def _run_side(path: Path, meta: dict, key: str, seed_type: str | None) -> dict:
    """运行目录副本那份：整份解析后校验（结果带缓存）。"""
    try:
        st = path.stat()
    except OSError:
        return _blank_side()
    ck = str(path)
    if not _cacheable_stat(st):
        _RUN_CACHE.pop(ck, None)
        return _run_side_parse(path, meta, key, seed_type, st)
    stamp = (paths._file_stamp(st), seed_type)
    hit = _RUN_CACHE.get(ck)
    if hit is not None and hit[0] == stamp:
        return dict(hit[1])
    side = _run_side_parse(path, meta, key, seed_type, st)
    _RUN_CACHE[ck] = (stamp, dict(side))
    return side


def _run_side_parse(path: Path, meta: dict, key: str, seed_type: str | None, st) -> dict:
    side = _blank_side()
    side["exists"] = True
    side["size"] = st.st_size
    side["mtime"] = st.st_mtime
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        side.update(
            valid=False, why=f"读不了：{exc}", reason_code="file_unreadable", diagnostic=str(exc)
        )
        return side
    except ValueError as exc:
        side.update(
            valid=False,
            why=f"JSON 解析失败：{exc}",
            reason_code="invalid_json",
            diagnostic=str(exc),
        )
        return side
    issue = _content_issue(key, data, seed_type)
    side["valid"] = issue is None
    if issue:
        side["reason_code"], side["why"], side["params"] = issue
    if meta.get("observed") and isinstance(data, dict):
        side["observed"] = _dig(data, meta["observed"])
    return side


def _verdict(meta: dict, seed: dict, run: dict, active: str) -> tuple[str, str]:
    """按顺序取第一个命中的结论（顺序即优先级，改顺序等于改口径）。"""
    if active == "none":
        if not meta.get("oss", True):
            return "not_yet", "开源 / 市场包不随附，还没从社区快照取到：插件会自己获取，不用管"
        if meta.get("tracked", True):
            return "none", "随包种子缺失：这个文件本该随包分发，重新安装或补齐随包数据"
        return "not_yet", "还没生成过（运行期缓存）：插件用到时会自己生成，不用管"
    if active == "seed":
        if seed["valid"] is False:
            return "seed_invalid", seed["why"]
        return "seed_in_use", ""
    # —— 以下都是「运行目录里有副本」——
    if not run["valid"]:
        return "run_bad", (
            f"运行目录副本损坏或校验不过（{run['why']}），插件正在读它、不会回落随包种子；"
            "建议移走该副本（插件会回落种子，下次刷新再生成）"
        )
    if meta.get("override") == "seed_only":
        return "run_unexpected", (
            "运行目录里有同名文件遮蔽了随包种子（这个文件插件不会自己写）；确认来历后移走"
        )
    run_obs, seed_obs = _parse_time(run["observed"]), _parse_time(seed["observed"])
    if run_obs is not None and seed_obs is not None and run_obs < seed_obs:
        return "run_older", (
            f"运行副本（{run['observed']}）比随包种子（{seed['observed']}）旧，"
            "多半是升级前留下的；等下次刷新或移走即用新种子"
        )
    if meta.get("override") == "runtime_only":
        return "run_only", ""
    return "run_ok", ""


def _ledger_one(key: str, meta: dict, run_root: Path, pkg_root: Path) -> dict:
    """单条账本行（只读；任何一步失败都只影响这一行）。"""
    seed, seed_type = _seed_side(pkg_root / key, meta)
    package_only = key in (asset_packs.MANIFEST, "search_rows.tsv.gz")
    if package_only:
        run = _blank_side()
        run["exists"] = (run_root / key).exists()
        if run["exists"]:
            run["why"] = "运行目录同名文件已忽略"
    else:
        run = _run_side(run_root / key, meta, key, seed_type)
    active = "run" if run["exists"] else ("seed" if seed["exists"] else "none")
    if package_only:
        active = "seed" if seed["exists"] else "none"
    verdict, advice = _verdict(meta, seed, run, active)
    if key == asset_packs.MANIFEST and seed["valid"] is False:
        active, verdict, advice = "none", "seed_invalid", seed["why"]
    if package_only and run["exists"]:
        advice = "运行目录同名文件已忽略" + (f"。{advice}" if advice else "")
    reason_code = verdict
    if verdict == "not_yet":
        reason_code = "runtime_fetch" if not meta.get("oss", True) else "runtime_generate"
    if (
        verdict == "run_bad"
        and seed["exists"]
        and run["reason_code"] in {"invalid_json", "file_unreadable"}
    ):
        # 与 paths.read_path 同口径（P07）：坏 JSON 副本插件已自动回落随包种子
        active = "seed"
        reason_code = "run_json_fallback"
        advice = (
            f"运行目录副本 JSON 无法读取（{run['why']}），插件已自动回落随包种子；"
            "建议移走该副本（下次刷新再生成）"
        )
    fault = run if verdict == "run_bad" else seed if verdict == "seed_invalid" else {}
    if verdict == "run_ok" and _parse_time(run["observed"]) is None:
        run["why"] = "无内容时间，未比新旧"  # 比不了新旧，但副本结构是好的
    return {
        "file": key,
        "override": meta.get("override"),
        "tracked": bool(meta.get("tracked", True)),
        "seed": seed,
        "run": run,
        "active": active,
        "verdict": verdict,
        "reason_code": (
            "manifest_override_ignored"
            if key == asset_packs.MANIFEST and run["exists"] and verdict == "seed_in_use"
            else reason_code
        ),
        "params": {"file": key, "run_time": run["observed"], "seed_time": seed["observed"]},
        "detail_code": fault.get("reason_code"),
        "detail_params": fault.get("params", {}),
        "observed_at": (run if active == "run" else seed)["observed"] if active != "none" else None,
        "action_code": {
            "none": "restore_seed",
            "seed_invalid": "restore_seed",
            "run_bad": "check_runtime_copy",
            "run_unexpected": "check_runtime_copy",
            "run_older": "refresh_or_remove",
        }.get(verdict, "none"),
        "advice": advice,
    }


def asset_pack_status(manager: asset_packs.AssetPackManager) -> dict:
    """单独投影资产状态，保持有效数据账本与安装生命周期独立。"""
    result = manager.status()
    manifest = result["manifest_status"]
    if manifest != "ok":
        result["code"] = "assets.catalog_unavailable"
        result["params"] = {"cause": manifest}
    for row in result["packs"]:
        if code := row["last_error"]:
            row["code"] = f"assets.{code}"
            row["params"] = {"pack_id": row["pack_id"]}
    return result


def ledger(run_dir: Path | None = None, pkg_dir: Path | None = None, now=None) -> list[dict]:
    """**有效数据账本**：逐份对照「运行目录副本」与「随包种子」，说明插件实际读到哪一份。

    * 只读：不写盘、不改名、不删除任何数据文件（隔离恢复是运维动作，不在本模块）；
    * 只看 :data:`REGISTRY` 的**非通配键**（含 ``tracked=False`` 的运行期缓存）：运行目录里
      还有订阅 / 群配置等用户存档（``JsonStore``），账本**不得**列出或读取它们；
    * ``run_dir`` 默认 ``paths.run_dir()``、``pkg_dir`` 默认 ``paths.PKG_DATA``；
      两者相同（未注入运行目录的离线场景）⇒ 没有覆盖层可言，返回 ``[]``；
    * ``now`` 只为与 :func:`evaluate` 的签名对齐，账本不按时间判定；
    * 单个文件 stat/读失败只影响那一行，不抛。

    行：``{file, override, tracked, seed, run, active, verdict, advice}``，其中
    ``seed`` / ``run`` 各为 ``{exists, valid, why, observed, size, mtime}``
    （不存在时 ``valid=None``）；``active`` 与 ``paths.read_path`` 语义一致
    （``run`` 存在 ⇒ 用 ``run``；否则种子存在 ⇒ ``seed``；都没有 ⇒ ``none``）。
    """
    run_root = Path(run_dir) if run_dir is not None else paths.run_dir()
    pkg_root = Path(pkg_dir) if pkg_dir is not None else paths.PKG_DATA
    try:
        if run_root.resolve() == pkg_root.resolve():
            return []
    except OSError:  # pragma: no cover - 路径解析不了就按「不同目录」继续
        pass
    rows = []
    for key, meta in REGISTRY.items():
        if _is_wildcard(key):  # 字体 / 图标是通配资产，没有「一份文件」可言
            continue
        try:
            rows.append(_ledger_one(key, meta, run_root, pkg_root))
        except Exception:  # noqa: BLE001 - 单行出问题不拖垮整本账
            blank = _blank_side()
            rows.append(
                {
                    "file": key,
                    "override": meta.get("override"),
                    "tracked": bool(meta.get("tracked", True)),
                    "seed": dict(blank),
                    "run": dict(blank),
                    "active": "none",
                    "verdict": "none",
                    "reason_code": "row_unavailable",
                    "params": {"file": key},
                    "observed_at": None,
                    "action_code": "check_logs",
                    "advice": "这一行读取出错（不影响其它行）；详见日志",
                }
            )
    return rows


def ledger_problems(rows) -> list[dict]:
    """需要处理的账本行，包括无效资产清单、运行副本问题和缺失的随包种子。"""
    out = []
    for r in rows:
        v = r.get("verdict")
        if v in LEDGER_PROBLEMS or (
            v == "none" and r.get("tracked", True)
        ):  # oss=False 缺文件已归 not_yet
            out.append(r)
    return out


def _main(argv=None) -> int:
    """CLI：只读打印某运行目录的有效数据账本（给运维在服务器上对拍用）。"""
    import argparse

    ap = argparse.ArgumentParser(
        prog="python -m core.data_registry",
        description="随包数据登记表 / 有效数据账本（只读，不写任何文件）",
    )
    ap.add_argument("--ledger", metavar="RUN_DIR", help="打印该运行目录的有效数据账本")
    args = ap.parse_args(argv)
    if not args.ledger:
        ap.print_help()
        return 0
    rows = ledger(Path(args.ledger))
    for r in rows:
        print(f"{r['verdict']}\t{r['active']}\t{r['file']}\t{r['advice']}")
    problems = ledger_problems(rows)
    print(f"LEDGER|rows={len(rows)}|problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(_main())


def _release_cached_data():
    global _FIELD_CACHE, _RUN_CACHE
    _FIELD_CACHE = {}
    _RUN_CACHE = {}
