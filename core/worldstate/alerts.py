"""警报、入侵与奖励。"""

from __future__ import annotations

import math
import re
from typing import Optional

from .. import i18n
from ..game_terms import term

from .factions import faction_name
from .items import _credits_asset, credits_text, item_name_opt_ex, warframe_blueprint
from .language import (
    _clean_lang_text,
    _community_text,
    _is_placeholder,
    _prettify,
    _tc_event_text,
    language_text,
    language_text_zh,
    text_cn,
)
from .missions import mission_type
from .nightwave import _bind_script_text, _event_identity, _script_parameters
from .nodes import _node_name
from .times import _in_window, _iso_of, _oid


# 2026-11-09 快照中按警报 ID 对拍 DE 的 descText 与社区接口的英文 description。
_ALERT_TITLES_EN = {
    "/Lotus/Language/Alerts/TennoUnitedAlert": "Tenno United Alert",
    "/Lotus/Language/Alerts/LotusGiftDesc": "Gift From The Lotus",
    "/Lotus/Language/TauPrologue/EventAlertTitle": "Moonflesh Locus Detected",
}

_ALERT_KEYS_BY_TITLE = {text.casefold(): key for key, text in _ALERT_TITLES_EN.items()}


def _reward_facts(reward):
    reward = reward if isinstance(reward, dict) else {}
    pairs = []
    known = set()
    for item in reward.get("countedItems") or []:
        if isinstance(item, dict) and (path := item.get("ItemType")):
            count = item.get("ItemCount")
            pairs.append((path, int(count) if isinstance(count, (int, float)) and count > 0 else 1))
            known.add(path)
    for item in reward.get("items") or []:
        path = item.get("ItemType") if isinstance(item, dict) else item
        count = item.get("ItemCount") if isinstance(item, dict) else 1
        if isinstance(path, str) and path and path not in known:
            pairs.append((path, int(count) if isinstance(count, (int, float)) and count > 0 else 1))
    return {
        "credits": reward.get("credits"),
        "items": [p for p, _ in pairs],
        "counts": [c for _, c in pairs],
    }


def _alert_title(key: str, parameters=None) -> str:
    if i18n.uses_tc_pack() and key:
        return _tc_event_text(key, "", parameters)[0] or _ALERT_TITLES_EN.get(key, "")
    text = language_text_zh(key)
    if text or not i18n.is_en():
        return text
    en = language_text(key)[0]
    if en and not _is_placeholder(en):
        return _clean_lang_text(en)
    return _ALERT_TITLES_EN.get(key, "")


def tc_alert_rewards(reward: dict) -> list[str]:
    """按警报奖励路径取官方显示名，数量来自同一条奖励记录。"""
    names = []
    counts = reward.get("counts") or []
    for index, path in enumerate(reward.get("items") or []):
        result = term(path, "name")
        name = (
            _credits_asset(path, alert=True)
            or warframe_blueprint(path)
            or (result.text if result.resolved_locale else _prettify(path))
        )
        count = counts[index] if index < len(counts) else 1
        names.append(f"{name} ×{count}" if count > 1 else name)
    return names


def _parse_alerts(raw: dict) -> list[dict]:
    """警报解析（★ C3 2026-10-03 重写）。

    DE 官方字段是 **MissionInfo**（旧实现读 "Mission" ⇒ 全空 ⇒ 卡面「奖励：?」，
    线上实证：3 条 LotusGift 活动型警报的 loc/type/faction/奖励全丢）。本函数
    兼容两源形态（DE MissionInfo / 社区 Mission）并富化：
    location→中文节点、missionType→中文类型、faction→中文派系、等级区间、
    missionReward.credits、items（保留**路径**，由客户端经 WM gameRef 索引解析
    中文名，见 api_client._resolve_alert_items）、descText→当前语言标题。
    """
    out = []
    for a in raw.get("Alerts") or []:
        mission = a.get("MissionInfo") or a.get("Mission") or {}
        reward = mission.get("missionReward") or mission.get("Reward") or {}
        reward = _reward_facts(reward)
        paths = reward["items"]
        source = raw.get("source", "de")
        key = mission.get("descText") or ""
        params = _script_parameters(mission) or _script_parameters(a)
        title = _bind_script_text(_alert_title(key, params), params)
        title_source = "client" if title else ""
        if not title and (original := mission.get("description")):
            localized = _community_text(original)
            if i18n.is_en() or i18n.uses_tc_pack() or localized != original:
                title = localized
                title_source = source
        out.append(
            {
                "id": _oid(a.get("_id")),
                "active": True,
                "activation": _iso_of(a, "Activation"),
                "expiry": _iso_of(a, "Expiry"),
                "tag": a.get("Tag") or "",
                "mission": {
                    "node": _node_name(mission.get("location") or mission.get("node", "")),
                    "type": mission_type(mission.get("missionType") or mission.get("type", "")),
                    "faction": faction_name(mission.get("faction", "")),
                    "min_level": mission.get("minEnemyLevel"),
                    "max_level": mission.get("maxEnemyLevel"),
                    "desc": title,
                    "title_source": title_source,
                    "reward": dict(reward, item=_prettify(paths[0]) if paths else None),
                },
                **_event_identity(source, mission.get("asset_id") or key, key, params),
            }
        )
    return out


def _parse_invasions(raw: dict, now_ms: Optional[int] = None) -> list[dict]:
    """入侵：按「双方占比」解析。

    DE 的 ``Count`` 是**攻击方**的净推进点数，可为负（被反推）。游戏内的两条进度条
    显示的其实是双方占比：``攻击方 = (Goal + Count) / (2·Goal)``、防御方为其补数。
    旧实现只输出 ``Count/Goal``（负数直接夹成 0%），把「48% vs 52%」显示成
    「攻击方 0%（被反推 4%）」，与游戏内完全对不上。

    ★ 2026-10-11 **Infested 入侵口径不同**：玩家只能协助防御方，``Count`` 从 0
    单向走到 ``-Goal``（实测已完成条目 Count=-41368 / Goal=41000）⇒ 攻击方
    （Infested）起点 100%、防御方起点 0%，``攻击方 = (1 + Count/Goal) × 100``。
    依据：WFCD warframe-worldstate-parser ``lib/models/Invasion.ts``
    （``completion = (1 + Count/Goal) * (vsInfestation ? 100 : 50)``，
    「Grineer vs. Corpus invasions start at 50, Infested invasions start at 100」）；
    判据同该实现：``DefenderMissionInfo.faction`` 含 infest（兼认攻方 ``Faction``）。
    旧口径对 Infested 一律按 50 起算，把「21% vs 79%」显示成「11% vs 89%」。
    """
    out = []
    for inv in raw.get("Invasions") or []:
        if not isinstance(inv, dict):
            raise ValueError("入侵条目格式错误")
        if inv.get("Completed") or (now_ms is not None and not _in_window(inv, now_ms)):
            continue
        count = inv.get("Count")
        goal = inv.get("Goal")
        vs_infested = bool(
            re.search(
                r"infest", str((inv.get("DefenderMissionInfo") or {}).get("faction", "")), re.I
            )
            or re.search(r"infest", str(inv.get("Faction", "")), re.I)
        )
        at_pct = None
        if type(count) in (int, float) and type(goal) in (int, float) and goal > 0:
            ratio = count / goal
            if math.isfinite(ratio):
                at_pct = max(0.0, min(100.0, (1 + ratio) * (100 if vs_infested else 50)))
        reported = inv.get("completion")
        if at_pct is None and type(reported) in (int, float) and 0 <= reported <= 100:
            at_pct = reported
        vs_pct = 100.0 - at_pct if at_pct is not None else None
        synth: list[str] = []

        def _side(faction_key: str, reward_key: str) -> dict:
            reward = inv.get(reward_key) or {}
            if isinstance(reward, list):  # 无奖励时 DE 给 [] 而不是 {}
                reward = {}
            facts = _reward_facts(reward)
            parts: list[str] = []
            for path, cnt in zip(facts["items"], facts["counts"]):
                name, _synth = item_name_opt_ex(path)
                if name is None:
                    name = _prettify(path)
                elif _synth:
                    synth.append(name)
                if not name:
                    continue
                parts.append(f"{name}" + (f" ×{cnt}" if cnt > 1 else ""))
            credits = reward.get("credits")
            if credits:
                parts.append(credits_text(credits))
            code = inv.get(faction_key, "")
            # 同时留一份原始代码：显示层要按平台（国际服/国服）换译名体系
            return {
                "faction": faction_name(code),
                "faction_code": code,
                "items": parts,
                "reward": facts,
            }

        key = inv.get("LocTag") or ""
        params = _script_parameters(inv)
        source = raw.get("source", "de")
        localized = _tc_event_text(key, "", params)[0] if i18n.uses_tc_pack() else text_cn(key)
        original = inv.get("description") or ""
        out.append(
            {
                "id": _oid(inv.get("_id")),
                "node": _node_name(inv.get("Node", "")),
                "desc": _bind_script_text(localized or original or _prettify(key), params),
                "desc_source": "client"
                if localized
                else source
                if original
                else "asset"
                if key
                else "",
                **_event_identity(source, inv.get("asset_id") or key, key, params),
                "attacker": _side("Faction", "AttackerReward"),
                "defender": _side("DefenderFaction", "DefenderReward"),
                "attacker_pct": at_pct,
                "defender_pct": vs_pct,
                "completion": at_pct,
                "count": count,
                "goal": goal,
                "vsInfestation": vs_infested,
                "activation": _iso_of(inv, "Activation"),
                "expiry": "",
                # 合成译名清单（如「奥罗金催化剂蓝图」）：卡面据此加注脚
                "synthetic": sorted(set(synth)),
            }
        )
    # 与游戏内一致：按「争夺最激烈」排序（越接近 50/50 越靠前）
    out.sort(
        key=lambda x: abs(x["attacker_pct"] - 50) if x["attacker_pct"] is not None else math.inf
    )
    return out
