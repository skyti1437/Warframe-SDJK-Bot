"""竞技场、虚空风暴和限时活动。"""

from __future__ import annotations

from .. import i18n
from ..game_terms import language_term, term
from ..ui_messages import ui

from .alerts import _reward_facts
from .factions import faction_name
from .items import credits_text, item_name
from .language import _prettify, language_text
from .missions import fissure_mission
from .news import _goal_text
from .nightwave import _event_identity, _script_parameters
from .nodes import _node_name
from .tables import _load
from .tiers import VOIDSTORM_TIER_CN
from .times import _fmt_left, _in_window, _iso, _iso_of, _ms, _oid


# ---------------------------------------------------------------------------
# 九重天 / 活动 / 武形秘仪 / 阿耶兑换 / 氏族奖励 / 商城折扣
# ---------------------------------------------------------------------------

# 武形秘仪模式（DE 内部名 -> 游戏内官方中文）
PVP_MODE_CN = {
    "PVPMODE_SPEEDBALL": "月动球",
    "PVPMODE_LUNARO": "月动球",
    "PVPMODE_CAPTURETHEFLAG": "中枢捕获",
    "PVPMODE_TEAMDEATHMATCH": "团队歼灭",
    "PVPMODE_DEATHMATCH": "歼灭",
    "PVPMODE_ANNIHILATION": "歼灭",
    "PVPMODE_TEAMANNIHILATION": "团队歼灭",
    "PVPMODE_FACEOFF": "对峙",
    "PVPMODE_ALL": "全部模式",
    "PVPMODE_NONE": "不限",
}

PVP_MODE_EN = {
    "PVPMODE_SPEEDBALL": "Lunaro",
    "PVPMODE_LUNARO": "Lunaro",
    "PVPMODE_CAPTURETHEFLAG": "Capture the Cephalon",
    "PVPMODE_TEAMDEATHMATCH": "Team Annihilation",
    "PVPMODE_DEATHMATCH": "Annihilation",
    "PVPMODE_ANNIHILATION": "Annihilation",
    "PVPMODE_TEAMANNIHILATION": "Team Annihilation",
    "PVPMODE_FACEOFF": "Team Annihilation",
    "PVPMODE_ALL": "All Modes",
    "PVPMODE_NONE": "Any Mode",
}


def pvp_mode_name(code: str) -> str:
    table = PVP_MODE_EN if i18n.is_en() else PVP_MODE_CN
    return table.get(code, code)


# 九重天虚空风暴等级（VoidT1..T4 = 面纱/冥王/海王/火卫二 等，按 DE 内部层数）


def conclave_text(en: str) -> str:
    """武形秘仪挑战英文描述 -> 中文（词库没有时回落英文）。"""
    if not en:
        return ""
    return (_load("conclave_zh.json") or {}).get(en, en)


def _parse_void_storms(raw: dict, now_ms: int) -> list[dict]:
    """九重天虚空风暴（已过期条目**过滤**，按真实剩余毫秒排序）。

    ★ 2026-09-27（审核 §三）：DE 会保留下发**上一批已结束**的 VoidStorms
    （线上实测 12 条 = 两批，各 6 条、存活 90 分钟、相隔 60 分钟）。旧实现
    ① 不过滤 ⇒ 过期条目显示「剩 0s」；② 按**格式化字符串**排序 ⇒ `"0s" < "52m 18s"`
    把过期条目排到每组最前（与用户截图逐项吻合）。现在：过期即丢弃，
    排序改按真实剩余毫秒升序。
    """
    out = []
    for s in raw.get("VoidStorms") or []:
        node = s.get("Node") or ""
        end = _ms(s.get("Expiry"))
        if not _in_window(s, now_ms):
            continue
        left_ms = (end or now_ms) - now_ms
        code = s.get("MissionType") or ""
        mission, mission_key = fissure_mission(node, code)
        out.append(
            {
                "node": node,
                "nodeKey": node,
                "nodeCn": _node_name(node) if node else "?",
                "missionType": mission,
                "missionKey": mission_key,
                "missionCode": code,
                "tier": VOIDSTORM_TIER_CN.get(
                    s.get("ActiveMissionTier", ""), s.get("ActiveMissionTier", "")
                ),
                "expiry": _iso(end),
                "timeLeft": _fmt_left(left_ms),
                "_msLeft": left_ms,  # 排序用（真实剩余毫秒，别拿字符串排）
            }
        )
    out.sort(key=lambda x: x["_msLeft"])
    return out


def _parse_goals(raw: dict, now_ms: int) -> list[dict]:
    """限时活动（Thermia Fractures / 三伏天 / 尸鬼净化 / 瘟疫之星 …）。

    DE 的 Goal 有 ``GracePeriod``（结算宽限期）：活动本体 ``Expiry`` 到期后，
    宽限期内仍会下发该条目。旧实现一律按 ``Expiry`` 过滤，于是刚结束的三伏天
    直接从列表里消失（玩家反馈「活动是不是漏了三伏天」）。现在保留宽限期内的
    条目并标记 ``ended``，由显示层写「已结束」。
    """
    out = []
    for g in raw.get("Goals") or []:
        end = _ms(g.get("Expiry"))
        grace = _ms(g.get("GracePeriod"))
        last = "GracePeriod" if grace is not None and (end is None or grace > end) else "Expiry"
        if not _in_window(g, now_ms, end_key=last):
            continue
        text = _goal_text(
            g.get("Tag") or "",
            g.get("Desc") or "",
            g.get("ToolTip") or "",
            "de",
            _script_parameters(g),
        )
        rw = g.get("Reward") or {}
        reward = _reward_facts(rw)
        rewards = [item_name(i) for i in (rw.get("items") or [])]
        for ci in rw.get("countedItems") or []:
            rewards.append(f"{item_name(ci.get('ItemType', ''))} ×{ci.get('ItemCount', '')}")
        if reward["credits"]:
            rewards.append(credits_text(reward["credits"]))
        rewards = [r for r in rewards if r and r != "?"]
        out.append(
            {
                "tag": g.get("Tag") or "",
                "faction": faction_name(g.get("Faction") or "") if g.get("Faction") else "",
                "node": _node_name(g.get("Node") or "") if g.get("Node") else "",
                "count": g.get("Count"),
                "goal": g.get("Goal"),
                "expiry": _iso(end),
                "grace": _iso(grace) if grace else "",
                "ended": end is not None and end <= now_ms,
                "timeLeft": _fmt_left((end or now_ms) - now_ms),
                "_endMs": end or 0,
                "rewards": rewards,
                "reward": reward,
                **text,
            }
        )
    # 进行中的排前面，其余按剩余时间
    # ★ 2026-10-11：按**真实到期毫秒**排序（旧写法拿 timeLeft 字符串排，"254h" < "54m"）
    out.sort(key=lambda e: (e["ended"], e["_endMs"] or float("inf")))
    return out


_CONCLAVE_CHALLENGE_KEYS = {
    "GameModeWins": "GameModeWins",
    "GameModeComplete": "GameModeComplete",
    "OtherChallengeCompleteANY": "OtherChallengeCompleteANY",
    "MatchCompleteEASY": "GameModeWins",
    "FlagCaptureMEDIUM": "FlagCapture",
    "KillsStreakHARD": "KillStreak",
    "KillsHeadShotsEASY": "KillsHeadShots",
    "KillsPrimaryEASY": "KillsPrimary",
    "KillsPowerHARD": "KillsPower_AtOnce",
    "SpeedballStealsHARD": "SpeedballStealsHARD",
}

_CONCLAVE_MODE_KEYS = {
    "PVPMODE_SPEEDBALL": "SB_Title",
    "PVPMODE_LUNARO": "SB_Title",
    "PVPMODE_CAPTURETHEFLAG": "CTF_Title",
    "PVPMODE_TEAMDEATHMATCH": "TDM_Title",
    "PVPMODE_TEAMANNIHILATION": "TDM_Title",
    "PVPMODE_DEATHMATCH": "DM_Title",
    "PVPMODE_ANNIHILATION": "DM_Title",
}


def _conclave_tc_mode(code: str) -> str:
    if key := _CONCLAVE_MODE_KEYS.get(code):
        return language_term("/Lotus/Language/Game/" + key).text
    return ui("conclave.mode_all" if code == "PVPMODE_ALL" else "conclave.mode_any")


def _conclave_language_key(path):
    ref = path.rsplit("/", 1)[-1].removeprefix("PVPTimedChallenge")
    key = _CONCLAVE_CHALLENGE_KEYS.get(ref)
    return f"/Lotus/Language/Challenges/Challenge_PVPTimedChallenge_{key}_Desc" if key else ""


def _conclave_asset_path(value):
    title = str(value or "").replace(" ", "")
    if title.startswith("/Lotus/PVPChallengeTypes/"):
        return title
    return "/Lotus/PVPChallengeTypes/" + title if title.startswith("PVPTimedChallenge") else ""


def _conclave_tc_challenge(path: str, value) -> str:
    ref = path.rsplit("/", 1)[-1].removeprefix("PVPTimedChallenge")
    if key := _conclave_language_key(path):
        return term(
            key,
            "text",
            parameters={"ScriptParamValue": value},
        ).display()
    if ref in {"SpeedballGoalsEASY", "WeeklyStandardSet"}:
        return ui("conclave.challenge_" + ("goals" if ref == "SpeedballGoalsEASY" else "weekly"))
    return ui("term.missing")


def _parse_conclave(raw: dict, now_ms: int) -> list[dict]:
    """武形秘仪每日/每周挑战。"""
    out = []
    for c in raw.get("PVPChallengeInstances") or []:
        ref = c.get("challengeTypeRefID") or ""
        en, _ = language_text(ref)
        params = _script_parameters(c)
        val = params.get("ScriptParamValue")
        cat = (c.get("Category") or "").upper()
        out.append(
            {
                "id": _oid(c.get("_id")),
                **_event_identity("de", ref, _conclave_language_key(ref), params),
                "desc_source": "client" if _conclave_language_key(ref) or en else "asset",
                "mode_code": c.get("PVPMode") or "",
                "mode": _conclave_tc_mode(c.get("PVPMode", ""))
                if i18n.uses_tc_pack()
                else pvp_mode_name(c.get("PVPMode", "")),
                "text": _conclave_tc_challenge(ref, val)
                if i18n.uses_tc_pack()
                else conclave_text(en)
                if en
                else _prettify(ref),
                "value": None
                if i18n.uses_tc_pack()
                and ref.rsplit("/", 1)[-1].removeprefix("PVPTimedChallenge")
                in _CONCLAVE_CHALLENGE_KEYS
                else val,
                "cat": ui(
                    "conclave.category_weekly" if "WEEKLY" in cat else "conclave.category_daily"
                ),
                "expiry": _iso_of(c, "endDate"),
            }
        )
    out.sort(key=lambda x: (x["cat"] != ui("conclave.category_daily"), x["mode"]))
    return out
