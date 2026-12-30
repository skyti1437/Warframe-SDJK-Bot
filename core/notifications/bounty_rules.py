"""赏金任务词表、规则与命中判定。"""

from __future__ import annotations

import re

from .. import arbi, i18n
from ..formatters import ORACLE_REGIONS
from ..parser import locale_filter


# ---------------------------------------------------------------------------
# ★ C2（2026-10-03）：赏金订阅的筛选 —— 地区词 + 挑战名/任务类型词。
#   地区词 → oracle tag：与 formatters.ORACLE_REGIONS 同源（扎里曼/实验室/1999，
#   DE 三地区的 Jobs 不带节点/挑战，本轮订阅只覆盖 oracle 三地区）。
#   任务类型映射来源：challenge 路径族命名（ZarimanExterminateFastComplete →
#   歼灭、ZarimanSurvivalAbove50 → 生存 …，DE 官方导出/挑战表实查，自建并注释）。
# ---------------------------------------------------------------------------
_BOUNTY_REGION_WORDS: tuple[tuple[str, str, str], ...] = (
    ("扎里曼", "ZarimanSyndicate", "羽化之穹（扎里曼）"),
    ("羽化之穹", "ZarimanSyndicate", "羽化之穹（扎里曼）"),
    ("实验室", "EntratiLabSyndicate", "解剖圣所（实验室）"),
    ("圣所", "EntratiLabSyndicate", "解剖圣所（实验室）"),
    ("1999", "HexSyndicate", "霍瓦尼亚（1999）"),
    ("霍瓦尼亚", "HexSyndicate", "霍瓦尼亚（1999）"),
    ("熔城", "TauFornaxSyndicate", "熔城（熔城联盟）"),
    ("熔城联盟", "TauFornaxSyndicate", "熔城（熔城联盟）"),
    ("焚市", "TauFornaxSyndicate", "熔城（熔城联盟）"),
    ("焚市聯盟", "TauFornaxSyndicate", "熔城（熔城联盟）"),
    ("焚市联盟", "TauFornaxSyndicate", "熔城（熔城联盟）"),
)

# challenge 路径子串 → 任务类型（玩家口径）。
# 来源：core/data/de/challenges_zh.json 的 Zariman*/EntratiLab*/Hex*/Tau* 挑战族命名
# （如 ZarimanExterminateFastComplete=高效歼灭、ZarimanSurvivalAbove50、
#  EntratiLabAlchemy…=炼金），逐族人工核对（2026-10-03）。
_BOUNTY_TYPE_HINTS: tuple[tuple[str, str], ...] = (
    ("Exterminate", "歼灭"),
    ("Survival", "生存"),
    ("MobDef", "移动防御"),
    ("Assassination", "刺杀"),
    ("Assassinate", "刺杀"),
    ("Cascade", "级联"),
    ("Flood", "洪流"),
    ("Corruption", "腐化"),
    ("DefeatVoidAngel", "天使"),
    ("Alchemy", "炼金"),
    ("Defense", "防御"),
    ("Defend", "防御"),
    ("Excavation", "挖掘"),
    ("Capture", "捕获"),
    ("Sabotage", "破坏"),
    ("Rescue", "救援"),
    ("Spy", "间谍"),
    ("Disruption", "中断"),
    ("Racket", "黑产"),
    ("Mayhem", "作乱"),
    ("Void", "虚空"),
)


def bounty_type_of(challenge_path: str) -> str:
    """challenge 路径 → 任务类型（无命中返回空串）。"""
    p = challenge_path or ""
    for token, zh in _BOUNTY_TYPE_HINTS:
        if token in p:
            return zh
    return ""


_BOUNTY_TYPE_EN = {
    "MobDef": "Mobile Defense",
    "DefeatVoidAngel": "Void Angel",
    "Defend": "Defense",
}


def _bounty_type_label(challenge_path: str) -> str:
    """赏金任务类型的展示名（匹配规则仍用 bounty_type_of 的中文内部写法）。"""
    if not i18n.is_en():
        return bounty_type_of(challenge_path)
    p = challenge_path or ""
    for token, _zh in _BOUNTY_TYPE_HINTS:
        if token in p:
            return _BOUNTY_TYPE_EN.get(token, token)
    return ""


_BOUNTY_REGION_IDS = {
    **{word: tag for word, tag, _ in _BOUNTY_REGION_WORDS},
    "zariman": "ZarimanSyndicate",
    "chrysalith": "ZarimanSyndicate",
    "lab": "EntratiLabSyndicate",
    "laboratory": "EntratiLabSyndicate",
    "laboratories": "EntratiLabSyndicate",
    "sanctum": "EntratiLabSyndicate",
    "hex": "HexSyndicate",
    "hollvania": "HexSyndicate",
    "höllvania": "HexSyndicate",
    "fornax": "TauFornaxSyndicate",
    "fornax alliance": "TauFornaxSyndicate",
    "tau": "TauFornaxSyndicate",
}

_BOUNTY_TASK_IDS = {
    alias.casefold(): (
        "Defense" if key == "Defend" else "Assassinate" if key == "Assassination" else key
    )
    for key, zh in _BOUNTY_TYPE_HINTS
    for alias in (zh, key, _BOUNTY_TYPE_EN.get(key, key))
}

_BOUNTY_POOL_TAGS = {pool: tag for pool, tag, _ in ORACLE_REGIONS}

_BOUNTY_TASK_IDS.update(
    mobile_defense="MobDef",
    void_cascade="Cascade",
    void_flood="Flood",
    assassination="Assassinate",
    虚空覆涌="Cascade",
    追討="Racket",
    搗毀="Mayhem",
)

_BOUNTY_MT_TO_TASK = {
    "MT_EXTERMINATION": "Exterminate",
    "MT_SURVIVAL": "Survival",
    "MT_MOBILE_DEFENSE": "MobDef",
    "MT_ASSASSINATION": "Assassinate",
    "MT_VOID_CASCADE": "Cascade",
    "MT_CORRUPTION": "Flood",
    "MT_ALCHEMY": "Alchemy",
    "MT_DEFENSE": "Defense",
    "MT_EXCAVATE": "Excavation",
    "MT_CAPTURE": "Capture",
    "MT_SABOTAGE": "Sabotage",
    "MT_RESCUE": "Rescue",
    "MT_INTEL": "Spy",
    "MT_ARTIFACT": "Disruption",
    "MT_RACKET": "Racket",
    "MT_MAYHEM": "Mayhem",
}

_BOUNTY_TASK_PHRASES = re.compile(
    r"(?<!\S)(?:"
    + "|".join(
        re.escape(word).replace(r"\ ", r"\s+")
        for word in sorted(_BOUNTY_TASK_IDS, key=len, reverse=True)
        if " " in word
    )
    + r")(?!\S)|\S+",
    re.I,
)


def parse_bounty_rule(rule: str) -> dict:
    """用地区 tag、挑战路径和任务键表达赏金条件，保留未知原词。"""
    tags, tasks, challenges, qualifiers, words = set(), set(), set(), set(), []
    for tok in _BOUNTY_TASK_PHRASES.findall(re.sub(r"[,，]", " ", rule or "")):
        low = " ".join(tok.casefold().split())
        if tag := _BOUNTY_REGION_IDS.get(low) or _BOUNTY_POOL_TAGS.get(
            locale_filter("bounty", "region", tok)
        ):
            tags.add(tag)
        elif low.startswith("/lotus/types/challenges/"):
            challenges.add(low)
        elif low in {"efficient", "高效"}:
            qualifiers.add("efficient")
        elif task := _BOUNTY_TASK_IDS.get(low.removeprefix("高效")) or _BOUNTY_TASK_IDS.get(
            arbi.mission_id(low.removeprefix("高效"))
        ):
            tasks.add(task)
            if low.startswith("高效"):
                qualifiers.add("efficient")
        else:
            words.append(tok)
    return {
        "tags": sorted(tags),
        "tasks": sorted(tasks),
        "challenges": sorted(challenges),
        "qualifiers": sorted(qualifiers),
        "words": words,
    }


def bounty_rule_hit(
    rule: str | dict,
    tag: str,
    challenge_name: str,
    challenge_path: str,
    *,
    mission_key: str = "",
) -> bool:
    """匹配地区、同路径挑战、任务与历史自由词。"""
    r = parse_bounty_rule(rule) if isinstance(rule, str) else rule
    if (r["tags"] and tag not in r["tags"]) or (
        r["challenges"] and challenge_path.casefold() not in r["challenges"]
    ):
        return False
    task = next((key for key, _ in _BOUNTY_TYPE_HINTS if key in challenge_path), "")
    if task == "Defend":
        task = "Defense"
    elif task == "Assassination":
        task = "Assassinate"
    if not task and mission_key:
        task = _BOUNTY_MT_TO_TASK.get(mission_key, "")
    if r["tasks"] and any(value != task for value in r["tasks"]):
        return False
    if not r["words"] and not r["qualifiers"]:
        return True

    from ..de_worldstate import _load_file

    names = {challenge_name.casefold()}
    for lang in ("zh", "en"):
        row = _load_file(f"challenges_{lang}.json").get(challenge_path) or {}
        if name := row.get("name"):
            names.add(name.casefold())
    if "efficient" in r["qualifiers"] and not (
        "FastComplete" in challenge_path
        or any("高效" in name or "efficient" in name for name in names)
    ):
        return False
    aliases = {
        word.casefold()
        for key, word in _BOUNTY_TYPE_HINTS
        if ("Defense" if key == "Defend" else "Assassinate" if key == "Assassination" else key)
        == task
    }
    return all(any(word.casefold() in alias for alias in names | aliases) for word in r["words"])
