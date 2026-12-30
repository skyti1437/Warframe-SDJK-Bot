"""赏金目标、节点与等级。"""

from __future__ import annotations

import json
import re

from .. import de_worldstate, i18n, paths
from ..game_terms import language_term, term
from ..sources.bounties import ORACLE_REGIONS


# ---------------------------------------------------------------------------
# 赏金：任务名 / 任务目标 的数据来源
# ---------------------------------------------------------------------------
#   · 地球 / 金星 / 火卫二：DE 的 worldState 直接下发 Jobs（含 jobType）
#     → 任务名查 core/data/bounty_job_names.json
#   · 扎里曼 / 解剖圣所 / 1999：DE 侧 Jobs **恒为空**，只有 browse.wf 的 oracle
#     给出本轮节点（SolNode###）与挑战（/Lotus/Types/Challenges/…）
#     → 节点名查 nodes_zh.json、挑战名与目标查 challenges_zh.json


def de_zh(table: str) -> dict:
    """DE 简中表访问器（nodes_zh / challenges_zh …）——卡面与推送共用同源。"""
    return _de_zh(table)


# pool 键 → oracle 的 SyndicateMissions Tag（DE 地区不进这张表）
_ORACLE_TAGS: dict[str, str] = {k: t for k, t, _ in ORACLE_REGIONS}

# 赏金地区的**剧情推进顺序**（从最早的夜灵平野到最新的 1999）。
# DE 的 SyndicateMissions 数组顺序**不保证**（实测会把火卫二排在金星前面），
# 所以一览与详情都按这张显式表排列，不再依赖数据源顺序。
_BOUNTY_REGION_ORDER: tuple[str, ...] = (
    "Ostrons",  # 夜灵平野（地球，2017）
    "Solaris United",  # 奥布山谷（金星，2018）
    "Entrati",  # 魔胎之境（火卫二，2020）
    "Holdfasts",  # 羽化之穹（扎里曼，2022）
    "EntratiLab",  # 解剖圣所（实验室，2023）
    "HexCity",  # 霍瓦尼亚（1999，2024）
    "TauFornax",  # 熔城（熔城联盟，2026）
)

_DE_ZH_CACHE: dict[str, dict] = {}

# 赏金末阶段遭遇战（ExportBounties.stages[-1]）-> 显示用任务类型。
#
# 为什么拿「末阶段」当任务类型：DE 下发的 job 只有 ``jobType`` 资产路径与
# 奖励表，**不带节点**，所以开放世界赏金没有节点级 missionType 可查；
# ExportBounties 的 stages 末项就是这条赏金的收官任务，实测与官方赏金名
# 一一吻合（核心样本→挖掘、粉碎邪教→歼灭、猎人杀手→歼灭、尘土部队→资源回收）。
# 名字尽量取官方 MT 译名（歼灭/刺杀/捕获/挖掘/防御/破坏/救援/间谍/劫持），
# 官方没有对应 MT 的（伏击 / 资源回收 / 物资回收 / 净化）沿用赏金里的叫法。
_BOUNTY_ENC_EN = {
    "DynamicExterminate": "Exterminate",
    "DynamicCaveExterminate": "Exterminate",
    "DynamicExterminateDrones": "Exterminate",
    "DynamicExterminateMoas": "Exterminate",
    "DynamicAssassinate": "Assassinate",
    "DynamicCapture": "Capture",
    "DynamicExcavation": "Excavation",
    "DynamicExcavationEndless": "Excavation",
    "DynamicDefend": "Defense",
    "DynamicAreaDefense": "Defense",
    "DynamicDroneDefense": "Defense",
    "DynamicSabotage": "Sabotage",
    "DynamicRescue": "Rescue",
    "DynamicBaseSpy": "Spy",
    "DynamicCaches": "Sabotage",
    "DynamicCachesAirDrop": "Sabotage",
    "HiddenResourceCaches": "Sabotage",
    "HiddenResourceCachesCave": "Sabotage",
    "DynamicCorpusSurvivors": "Survival",
    "DynamicGrineerSurvivors": "Survival",
    "DynamicHijack": "Hijack",
    "DynamicRecovery": "Recovery",
    "DynamicResourceCapture": "Resource Recovery",
    "DynamicResourceTheft": "Resource Recovery",
    "DynamicKeyPieces": "Supply Recovery",
    "DynamicPurify": "Purify",
    "DynamicAmbush": "Ambush",
}

_BOUNTY_ENC_ZH = {
    "DynamicExterminate": "歼灭",
    "DynamicCaveExterminate": "歼灭",
    "DynamicExterminateDrones": "歼灭",
    "DynamicExterminateMoas": "歼灭",
    "DynamicAssassinate": "刺杀",
    "DynamicCapture": "捕获",
    "DynamicExcavation": "挖掘",
    "DynamicExcavationEndless": "挖掘",
    "DynamicDefend": "防御",
    "DynamicAreaDefense": "防御",
    "DynamicDroneDefense": "防御",
    "DynamicSabotage": "破坏",
    "DynamicRescue": "救援",
    "DynamicBaseSpy": "间谍",
    "DynamicCaches": "破坏",
    "DynamicCachesAirDrop": "破坏",
    "HiddenResourceCaches": "破坏",
    "HiddenResourceCachesCave": "破坏",
    "DynamicCorpusSurvivors": "生存",
    "DynamicGrineerSurvivors": "生存",
    "DynamicHijack": "劫持",
    "DynamicRecovery": "回收",
    "DynamicResourceCapture": "资源回收",
    "DynamicResourceTheft": "资源回收",
    "DynamicKeyPieces": "物资回收",
    "DynamicPurify": "净化",
    "DynamicAmbush": "伏击",
}

_BOUNTY_ENC_TC_KEY = {
    "Purify": "/Lotus/Language/InfestedMicroplanet/PurifyName",
    "Ambush": "/Lotus/Language/SolarisJobs/EncounterAmbushTitle",
    "Recovery": "/Lotus/Language/InfestedMicroplanet/DeimosBountyKeysName",
    "Resource Recovery": "/Lotus/Language/SolarisJobs/EncounterResourceCaptureTitle",
    "Supply Recovery": "/Lotus/Language/EidolonPlains/CachesName",
}


def _bounty_type(job: dict) -> str:
    """DE 侧赏金的任务类型（来自末阶段遭遇战；拿不到就返回空串）。

    ``NarmerDynamicXxx`` 先剥掉 ``Narmer`` 前缀再查表；末阶段若是多选
    （无尽赏金会有 4 种可能），取第一个——那个才是这一档实际的收官任务。
    """
    codes = job.get("_jobFinal") or []
    if isinstance(codes, str):
        codes = [codes]
    for code in codes:
        key = code[len("Narmer") :] if code.startswith("Narmer") else code
        zh = (_BOUNTY_ENC_EN if i18n.is_en() else _BOUNTY_ENC_ZH).get(key) or (
            _BOUNTY_ENC_EN if i18n.is_en() else _BOUNTY_ENC_ZH
        ).get(code)
        if zh:
            if i18n.uses_tc_pack():
                if lang_key := _BOUNTY_ENC_TC_KEY.get(zh):
                    return language_term(lang_key).text
                return de_worldstate.mission_type_display(zh)
            return zh
    return ""


def _tier_of(job: dict) -> tuple[int, int]:
    """档位排序键：敌人等级区间下限（无数据排最后）。"""
    lv = job.get("enemyLevels") or []
    lo = lv[0] if len(lv) >= 1 and isinstance(lv[0], int) else -1
    hi = lv[1] if len(lv) >= 2 and isinstance(lv[1], int) else lo
    return (lo, hi)


def _top_tiers(jobs: list[dict], n: int) -> list[dict]:
    """一览/详情用的「等级最高的 N 档」，返回时按等级升序。

    ⚠️ 不能用 ``jobs[-N:]``：DE 下发的顺序里，火卫二的 3 个隔离库档是**追加在
    末尾**的（等级只有 30-60），直接取末尾会把高等级档挤掉；参考版式选的是
    「核心样本 40-60 + 蛮暴之力 100-100」这类高等级档。按等级取前 N 再升序排列，
    地球 / 金星 / 火卫二三处的结果都与参考版式一致。
    """
    if not jobs:
        return []
    picked = sorted(jobs, key=_tier_of, reverse=True)[:n]
    return sorted(picked, key=_tier_of)


_DE_EN_FILE = {"nodes_zh.json": "nodes_en.json", "challenges_zh.json": "challenges_en.json"}


def _de_zh(filename: str) -> dict:
    """惰性读取 core/data/de 下的官方简中表（nodes_zh / challenges_zh …）；英文模式换成同名 _en 表。"""
    if i18n.is_en() and filename in _DE_EN_FILE:
        filename = _DE_EN_FILE[filename]
    if filename not in _DE_ZH_CACHE:
        try:
            _DE_ZH_CACHE[filename] = json.loads(
                (paths.PKG_DATA / "de" / filename).read_text(encoding="utf-8")
            )
        except Exception:  # noqa: BLE001
            _DE_ZH_CACHE[filename] = {}
    return _DE_ZH_CACHE[filename]


# DE 挑战文案里的富文本标记：|COUNT| 要换成实际数量，|OPEN_COLOR| 之类直接去掉。
def _clean_challenge_desc(desc: str, count) -> str:
    txt = desc or ""
    if i18n.uses_tc_pack():
        txt = re.sub(r"^\|OPEN_COLOR\|.*?\|CLOSE_COLOR\|\s*", "", txt)
    txt = txt.replace("|COUNT|", str(count) if count not in (None, "") else "N")
    txt = re.sub(r"\|[A-Z_]+\|", "", txt)
    txt = re.sub(r"^[^。\s　]*赏金任务[\s　]*", "", txt)  # 「…的赏金任务」前缀
    return re.sub(r"\s+", " ", txt).strip()


def oracle_bounty_facts(row):
    """同一赏金轮次的节点、任务类型和挑战原始参数，供详情与推送消费。"""
    node_key = row.get("node") or ""
    path = row.get("challenge") or ""
    node = _de_zh("nodes_zh.json").get(node_key) or {}
    challenge = _de_zh("challenges_zh.json").get(path) or {}
    params = de_worldstate._script_parameters(row)
    if challenge.get("count") is not None:
        params.setdefault("COUNT", challenge["count"])
    if row.get("ally"):
        params.setdefault("ALLY", row["ally"])

    name = (challenge.get("name") or "").strip()
    desc = challenge.get("desc") or ""
    node_name = node.get("name") or de_worldstate._node_name(node_key) or node_key
    mission = (node.get("type") or "").strip()
    if i18n.locale_view():
        en_node = _de_zh("nodes_en.json").get(node_key) or {}
        if node_key and i18n.uses_tc_pack():
            localized_node = term(f"node:{node_key}", "name", official_en=en_node.get("name") or "")
            if localized_node.resolved_locale:
                node_name = localized_node.text
        if node.get("mt"):
            mission = (
                term(node["mt"], "name", official_en=en_node.get("type") or "").text or mission
            )
        if path:
            english = _de_zh("challenges_en.json").get(path) or {}
            bound = {
                "OPEN_COLOR": "|OPEN_COLOR|",
                "CLOSE_COLOR": "|CLOSE_COLOR|",
                "ALLY": "",
                **params,
            }
            title = term(
                f"challenge:{path}", "name", parameters=bound, official_en=english.get("name") or ""
            )
            body = term(
                f"challenge:{path}", "desc", parameters=bound, official_en=english.get("desc") or ""
            )
            if title.resolved_locale:
                name = title.text
            if body.resolved_locale:
                desc = body.text
    if not params.get("ALLY") and i18n.current_lang() != "zh":
        desc = re.sub(r"^\|OPEN_COLOR\|.*?\|CLOSE_COLOR\|\s*", "", desc)
    elif params.get("ALLY"):
        desc = desc.replace("|ALLY|", str(params["ALLY"]))
        desc = desc.replace("|OPEN_COLOR|", "").replace("|CLOSE_COLOR|", " · ")
    return {
        "node": node_name,
        "node_key": node_key,
        "node_known": bool(node.get("name")),
        "mission": mission,
        "mission_key": node.get("mt") or "",
        "name": name,
        "filter_name": (challenge.get("name") or "").strip(),
        "desc": _clean_challenge_desc(desc, params.get("COUNT")),
        "title_source": "client" if name else "",
        "desc_source": "client" if desc else "",
        **de_worldstate._event_identity(
            row.get("source") or "oracle", path, f"challenge:{path}" if path else "", params
        ),
    }


# 赏金「档位行」的行首块标记（★ 2026-09-27）：渲染层据此在**块与块之间**画分隔线。
# 为什么用**显式标记**而不是内容启发式：同一张卡上「档位行 / 奖励行（　　）/ 点位行
# （　点位：…）」混排，靠内容猜（如「含 ｜N-M级」）会漏掉 oracle 与退路两条路径；
# 显式标记让**新增地区自动生效**（这正是审核 §1.3 选方案 A 的理由）。
# ⚠️ 行首那个全角空格是原有缩进（渲染层按 `raw` 数它算 indent_lv），别去掉。
# 发射点共 5 处（跨 3 个函数）：`_bounty_head`（覆盖 DE 地区详情 + 一览）、
# `_oracle_summary` 两处、`_oracle_region_block` 两处 —— 改这里请**全部**同步。
_BOUNTY_HEAD_PREFIX = "　▸ "


def release_bounty_nodes() -> None:
    _DE_ZH_CACHE.clear()
