"""社区补源的事件、奖励、商人和周常适配。"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from .. import i18n
from ..ui_messages import ui

from .alerts import _ALERT_KEYS_BY_TITLE, _parse_alerts, _parse_invasions, _reward_facts
from .conquests import _parse_archimedea
from .cycles import DUVIRI_STATES, _ZARIMAN_STATES, duviri_mood_cn
from .descendia import _parse_descendia
from .events import (
    PVP_MODE_EN,
    _conclave_asset_path,
    _conclave_language_key,
    _conclave_tc_challenge,
    _conclave_tc_mode,
    conclave_text,
    pvp_mode_name,
)
from .factions import _COMMUNITY_FACTION_CODE
from .items import credits_text, item_name_opt
from .language import _community_text, _prettify, language_text
from .missions import (
    _mission_code_by_name,
    mission_type,
    mission_type_display,
    mission_type_zh_by_name,
)
from .news import _goal_text
from .nightwave import _event_identity, _script_parameters
from .times import _fmt_left, _in_window, _iso, _ms, _oid
from .vendors import _parse_clan_rewards, _parse_flash_sales, _parse_prime_vault


def _community_counted(reward: Any) -> list[dict]:
    """社区奖励 countedItems（uniqueName/count）→ DE 形态（ItemType/ItemCount）。"""
    if not isinstance(reward, dict):
        return []
    return [
        {"ItemType": it["uniqueName"], "ItemCount": it.get("count") or 1}
        for it in reward.get("countedItems") or []
        if isinstance(it, dict) and it.get("uniqueName")
    ]


def community_goals(
    rows: list, node_fn: Callable[[str], str], now_ms: Optional[int] = None
) -> list[dict]:
    """社区 events 的身份和到期时间与官方 Goals 一一对应。"""
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000) if now_ms is None else now_ms
    goals = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("description") or not _ms(row.get("expiry")):
            raise ValueError("社区活动缺少名称或到期时间")
        end = _ms(row["expiry"])
        grace = _ms(row.get("gracePeriod"))
        last = "gracePeriod" if grace is not None and grace > end else "expiry"
        if not _in_window(row, now_ms, "activation", last):
            continue
        tag = row.get("tag") or ""
        text = _goal_text(
            tag,
            row["description"],
            row.get("tooltip") or "",
            "community",
            _script_parameters(row),
            title_key=row.get("language_key") or "",
            description_key=row.get("description_key") or "",
        )
        if row.get("asset_id"):
            text["asset_id"] = row["asset_id"]
        rewards = []
        reward_facts = {"credits": None, "items": [], "counts": []}
        for reward in row.get("rewards") or []:
            if not isinstance(reward, dict):
                continue
            counted = _community_counted(reward)
            facts = _reward_facts(
                {
                    "countedItems": counted,
                    "credits": reward.get("credits"),
                    "items": [
                        name
                        for name in reward.get("items") or []
                        if isinstance(name, str) and name.startswith("/Lotus/")
                    ],
                }
            )
            for path, count in zip(facts["items"], facts["counts"]):
                name = item_name_opt(path) or _prettify(path)
                rewards.append(f"{name} ×{count}" if count > 1 or counted else name)
            if not facts["items"]:
                rewards.extend(_community_text(item) for item in reward.get("items") or [])
            reward_facts["items"].extend(facts["items"])
            reward_facts["counts"].extend(facts["counts"])
            if facts["credits"]:
                reward_facts["credits"] = (reward_facts["credits"] or 0) + facts["credits"]
        if reward_facts["credits"]:
            rewards.append(credits_text(reward_facts["credits"]))
        maximum = row.get("maximumScore")
        goals.append(
            {
                "tag": row.get("tag") or "",
                "faction": _community_text(row.get("faction") or ""),
                "node": node_fn(row["node"]) if row.get("node") else "",
                "count": row.get("currentScore")
                if isinstance(maximum, (int, float)) and maximum > 0
                else None,
                "goal": maximum if isinstance(maximum, (int, float)) and maximum > 0 else None,
                "expiry": _iso(end),
                "grace": _iso(grace),
                "ended": end <= now_ms,
                "timeLeft": _fmt_left(end - now_ms),
                "_endMs": end,
                "rewards": list(dict.fromkeys(filter(None, rewards))),
                "reward": reward_facts,
                **text,
            }
        )
    return sorted(goals, key=lambda row: (row["ended"], row["_endMs"]))


def community_prime_vault(data: dict, now_ms: Optional[int] = None) -> dict:
    """社区 Varzia 的 ducats/credits 字段对应御品/普通阿耶；常驻未下发。"""
    if str(data.get("character") or "").casefold() != "varzia" or not _ms(data.get("expiry")):
        raise ValueError("社区商人不是有效的 Varzia 轮换")
    inventory = data.get("inventory")
    if not isinstance(inventory, list):
        raise ValueError("社区阿耶货单缺失或格式错误")
    manifest = []
    for row in inventory:
        path, prime, regular = row.get("uniqueName"), row.get("ducats"), row.get("credits")
        if not path or (prime is None and regular is None):
            raise ValueError("社区阿耶商品缺少资产键或价格")
        manifest.append({"ItemType": path, "PrimePrice": prime, "RegularPrice": regular})
    raw = {
        "PrimeVaultTraders": [
            {
                "Activation": data.get("activation"),
                "Expiry": data["expiry"],
                "Manifest": manifest,
                "ScheduleInfo": [
                    {"Expiry": row.get("expiry"), "FeaturedItem": row.get("uniqueName")}
                    for row in data.get("schedule") or []
                ],
            }
        ]
    }
    result = _parse_prime_vault(
        raw, int(datetime.now(timezone.utc).timestamp() * 1000) if now_ms is None else now_ms
    )
    result["evergreen_unavailable"] = True
    return result


def community_clan_rewards(data: dict) -> list[dict]:
    # warframestat 的旧键拼作 rewwards；两种结构都复用 DE 渲染契约。
    rewards = data.get("rewards", data.get("rewwards"))
    if not isinstance(rewards, list) or not data.get("regionUniqueName"):
        raise ValueError("社区氏族奖励缺少区域或奖励表")
    weeks = _parse_clan_rewards(
        {
            "WeeklyVaultBonusRewards": [
                {
                    "WeekCount": data.get("week"),
                    "BonusRegion": data["regionUniqueName"],
                    "Rewards": rewards,
                }
            ]
        },
        0,
    )
    weeks[0]["next_unavailable"] = True
    return weeks


def community_alerts(rows: list, node_fn: Callable[[str], str]) -> list[dict]:
    """社区警报 → :func:`_parse_alerts` 的输出结构（奖励保留路径，由客户端解析物品名）。"""
    raw = []
    for row in rows:
        mission = row.get("mission") or {}
        reward = mission.get("reward") or {}
        raw.append(
            {
                "_id": row.get("id"),
                "Activation": row.get("activation"),
                "Expiry": row.get("expiry"),
                "Tag": row.get("tag"),
                "MissionInfo": {
                    "location": "",
                    "missionType": "",
                    "descText": mission.get("language_key")
                    or mission.get("descText")
                    or _ALERT_KEYS_BY_TITLE.get(
                        str(mission.get("description") or "").strip().casefold(), ""
                    ),
                    "description": mission.get("description"),
                    "asset_id": mission.get("asset_id") or row.get("asset_id"),
                    "parameters": _script_parameters(mission) or _script_parameters(row),
                    "faction": _COMMUNITY_FACTION_CODE.get(
                        str(mission.get("faction") or "").lower(), mission.get("faction", "")
                    ),
                    "minEnemyLevel": mission.get("minEnemyLevel"),
                    "maxEnemyLevel": mission.get("maxEnemyLevel"),
                    "missionReward": {
                        "credits": reward.get("credits"),
                        "countedItems": _community_counted(reward),
                        "items": [
                            p
                            for p in reward.get("items") or []
                            if isinstance(p, str) and p.startswith("/Lotus/")
                        ],
                    },
                },
            }
        )
    out = _parse_alerts({"Alerts": raw, "source": "community"})
    for parsed, row in zip(out, rows):
        mission = row.get("mission") or {}
        parsed["mission"]["node"] = node_fn(mission.get("node", ""))
        mtype = str(mission.get("type") or "")
        parsed["mission"]["type"] = mission_type_zh_by_name(mtype) or mission_type(mtype)
        if i18n.is_en():
            parsed["mission"]["type"] = mtype
        elif i18n.uses_tc_pack():
            parsed["mission"]["type"] = mission_type_display(mtype, official_en=mtype)
        reward = parsed["mission"]["reward"]
        if not reward["items"]:
            names = [
                name
                for name in (mission.get("reward") or {}).get("items") or []
                if isinstance(name, str) and not name.startswith("/")
            ]
            if names:
                reward["item_names"] = [_community_text(name) for name in names]
                reward["item"] = reward["item_names"][0]
    return out


def community_invasions(rows: list, node_fn: Callable[[str], str]) -> list[dict]:
    """社区入侵 → :func:`_parse_invasions` 的输出结构（已完成的不显示，与 DE 路径一致）。"""
    raw = []
    kept = []
    for row in rows:
        if row.get("completed"):
            continue
        attacker = row.get("attacker") or {}
        defender = row.get("defender") or {}

        def code(side: dict) -> str:
            name = str(side.get("factionKey") or side.get("faction") or "")
            return _COMMUNITY_FACTION_CODE.get(name.lower(), name)

        def reward(side: dict) -> dict:
            rw = side.get("reward") or {}
            return {
                "countedItems": _community_counted(rw),
                "credits": rw.get("credits"),
                "items": [
                    p
                    for p in rw.get("items") or []
                    if isinstance(p, str) and p.startswith("/Lotus/")
                ],
            }

        raw.append(
            {
                "_id": row.get("id"),
                "Node": "",
                "LocTag": row.get("language_key") or row.get("locTag") or "",
                "asset_id": row.get("asset_id"),
                "parameters": _script_parameters(row),
                "description": str(row.get("desc") or "")
                if i18n.is_en() or i18n.uses_tc_pack()
                else "",
                "Faction": code(attacker),
                "DefenderFaction": code(defender),
                "DefenderMissionInfo": {"faction": code(defender)},
                "AttackerReward": reward(attacker),
                "DefenderReward": reward(defender),
                "Count": row.get("count"),
                "Goal": row.get("requiredRuns"),
                "completion": row.get("completion"),
                "Activation": row.get("activation"),
                "Expiry": row.get("expiry"),
            }
        )
        kept.append(row)
    out = _parse_invasions({"Invasions": raw, "source": "community"})
    by_id = {str(r.get("id")): r for r in kept}
    for parsed in out:
        row = by_id.get(parsed["id"]) or {}
        parsed["node"] = node_fn(row.get("node", ""))
    return out


def community_daily_deals(rows: list) -> list[dict]:
    """社区每日特惠 → 商品名按 uniqueName 取当前语言官方名（取不到保留社区原名）。"""
    out = []
    for row in rows:
        item = dict(row)
        path = row.get("uniqueName") or ""
        if path:
            item["item"] = item_name_opt(path) or row.get("item", "")
        out.append(item)
    return out


def community_cycle(name: str, data: dict) -> dict:
    """社区 duviri / zariman 周期 → 与 DE 路径同一套状态与派系标签。"""
    out = dict(data)
    state = str(out.get("state") or "")
    if name == "duviri":
        mood = next((m for m in DUVIRI_STATES if m.lower() == state.lower()), state)
        out["state"] = out["spiral"] = mood
        out["stateCn"] = duviri_mood_cn(mood)
    elif name == "zariman":
        low = state.lower()
        if low in _ZARIMAN_STATES:
            out["state"] = low
            out["stateCn"] = "Grineer" if low == "grineer" else "Corpus"
    return out


_COMMUNITY_CONCLAVE_PATTERNS = tuple(
    (re.compile(pattern, re.I), translation)
    for pattern, translation in (
        (r"weekly mission", "每周任务"),
        (r"win (\d+) match(?:es)?(?: of any game type)?", r"赢得 \1 场比赛"),
        (r"complete (\d+) daily challenge[s]?", r"完成 \1 项每日挑战"),
        (r"complete (\d+) match(?:es)?(?: of any game type)?", r"完成 \1 场比赛"),
        (r"capture (\d+) cephalons?", r"捕获 \1 个中枢"),
        (r"return (\d+) cephalons?", r"归还 \1 个中枢"),
        (r"get (\d+) warframe ability kills? in a match", r"单场比赛中使用战甲技能击杀 \1 名敌人"),
        (r"get (\d+) warframe ability kills?", r"使用战甲技能击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with your primary weapon", r"用主武器击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with your secondary weapon", r"用副武器击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with (?:your melee weapon|melee)", r"近战击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with headshots?", r"爆头击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) while (?:airborne|in the air)", r"滞空击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) while sliding", r"滑行中击杀 \1 名敌人"),
        (r"steal the (?:ball|lunaro) (\d+) times?", r"抢断月动球 \1 次"),
        (r"strike opponents? carrying the ball (\d+) times?", r"冲撞持球对手 \1 次"),
        (r"score (\d+) goals?", r"射门得分 \1 次"),
        (r"pass the (?:ball|lunaro) (\d+) times?", r"传出月动球 \1 次"),
        (r"intercept (\d+) pass(?:es)?(?: from an enemy)?", r"拦截 \1 次传球"),
        (r"catch the (?:ball|lunaro) (\d+) times?", r"接住月动球 \1 次"),
    )
)


def _community_conclave_text(text: str) -> str:
    phrase = text.strip().rstrip(".")
    localized = conclave_text(phrase)
    if localized != phrase:
        return localized
    for pattern, translation in _COMMUNITY_CONCLAVE_PATTERNS:
        match = pattern.fullmatch(phrase)
        if match:
            return match.expand(translation)
    return text


def community_conclave(rows: list) -> list[dict]:
    """社区武形秘仪挑战 → :func:`_parse_conclave` 的输出结构。

    社区只给英文标题 / 描述（无任务资产路径），模式名按英文名反查 DE 模式代码取当前语言名；
    中文匹配词表及已知挑战句式，未知描述保留英文。
    """
    mode_code = {}
    for code, name in PVP_MODE_EN.items():
        mode_code.setdefault(name.lower(), code)
    mode_code["any mode"] = "PVPMODE_ALL"  # 社区把 DE 的「全部模式」叫 Any Mode
    mode_code["none"] = "PVPMODE_NONE"
    out = []
    for row in rows:
        title = str(row.get("title") or "")
        desc = str(row.get("description") or "")
        ref = _conclave_asset_path(row.get("asset_id") or row.get("uniqueName") or title)
        params = _script_parameters(row)
        amount = row.get("amount")
        if amount is not None:
            params.setdefault("ScriptParamValue", amount)
        value = params.get("ScriptParamValue")
        cat = str(row.get("categoryKey") or row.get("category") or "")
        mode = str(row.get("mode") or "")
        code = row.get("modeKey") or mode_code.get(mode.lower(), "")
        text = desc or title
        shown_value = value if value and not re.search(r"\d", text) else None
        key = _conclave_language_key(ref)
        if ref:
            name, _ = language_text(ref)
            if i18n.uses_tc_pack() and key and value is not None:
                text, shown_value = _conclave_tc_challenge(ref, value), None
            elif name:
                text, shown_value = conclave_text(name), value
        if not ref and not i18n.is_en():
            text = _community_conclave_text(text) if not i18n.uses_tc_pack() else text
        out.append(
            {
                "id": _oid(row.get("id")),
                **_event_identity("community", ref, row.get("language_key") or key, params),
                "desc_source": "client" if ref and text != (desc or title) else "community",
                "mode_code": code,
                "mode": (_conclave_tc_mode(code) if i18n.uses_tc_pack() else pvp_mode_name(code))
                if code
                else mode,
                "text": text,
                "value": shown_value,
                "cat": ui("conclave.category_weekly")
                if "week" in cat.lower()
                else ui("conclave.category_daily"),
                "expiry": str(row.get("expiry") or ""),
            }
        )
    out.sort(key=lambda x: (x["cat"] != ui("conclave.category_daily"), x["mode"]))
    return out


def community_flash_sales(rows: list, now_ms: Optional[int] = None) -> list[dict]:
    """社区商城礼包 → :func:`_parse_flash_sales`（同样只收游戏内商店展示的，名称取当前语言官方名）。"""
    raw = [
        {
            "TypeName": row.get("uniqueName") or "",
            "ShowInMarket": bool(row.get("isShownInMarket")),
            "StartDate": row.get("activation"),
            "EndDate": row.get("expiry"),
        }
        for row in rows
    ]
    now = now_ms or int(datetime.now(timezone.utc).timestamp() * 1000)
    return _parse_flash_sales({"FlashSales": raw}, now)


def community_descendia(data: dict, now_ms: Optional[int] = None) -> dict:
    """社区沉沦之地 → 还原成 DE ``Descents`` 条目，复用 :func:`_parse_descendia`。"""
    entry = {
        "Activation": data.get("activation"),
        "Expiry": data.get("expiry"),
        "Challenges": [
            {
                "Index": c.get("index"),
                "Type": str(c.get("typeKey") or "").replace(" ", ""),
                "Challenge": c.get("challengeKey") or "",
            }
            for c in data.get("challenges") or []
        ],
    }
    now = int(time.time() * 1000) if now_ms is None else now_ms
    return _parse_descendia([entry], now)


_COMMUNITY_ARCH_FACTION = {
    "man in the wall": "FC_MITW",
    "the murmur": "FC_MITW",
    "techrot": "FC_TECHROT",
    "scaldra": "FC_SCALDRA",
    "narmer": "FC_NARMER",
    "orokin": "FC_OROKIN",
    "sentient": "FC_SENTIENT",
}


def community_archimedeas(rows: list) -> dict[str, dict]:
    """社区 ``archimedeas``（CT_LAB / CT_HEX 列表）→ ``{"deepArchimedea", "temporalArchimedea"}``。

    还原成 DE ``Conquests`` 条目后复用 :func:`_parse_archimedea`：偏差 / 风险 / 个人减益按
    社区给的内部键取当前语言官方名（普通档 = 非硬化风险，硬化档 = 全部风险）。
    """
    kinds = {
        "CT_LAB": "deepArchimedea",
        "CT_HEX": "temporalArchimedea",
        "CT_EXPEDITION": "temporalArchimedea",
    }
    out: dict[str, dict] = {}
    for row in rows:
        kind = str(row.get("typeKey") or row.get("type") or "").replace(" ", "")
        field = kinds.get(kind)
        if not field or field in out:
            continue
        kind = "CT_HEX" if field == "temporalArchimedea" else "CT_LAB"
        missions = []
        for m in row.get("missions") or []:
            fac = str(m.get("factionKey") or m.get("faction") or "")
            mt = str(m.get("missionTypeKey") or m.get("missionType") or "")
            dev = (m.get("deviation") or {}).get("key", "")
            risks = [r for r in m.get("risks") or [] if isinstance(r, dict)]
            missions.append(
                {
                    "faction": _COMMUNITY_ARCH_FACTION.get(
                        fac.lower(), _COMMUNITY_FACTION_CODE.get(fac.lower(), fac)
                    ),
                    "missionType": _mission_code_by_name().get(mt.strip().lower(), mt),
                    "difficulties": [
                        {
                            "type": "CD_NORMAL",
                            "deviation": dev,
                            "risks": [r.get("key", "") for r in risks if not r.get("isHard")],
                        },
                        {
                            "type": "CD_HARD",
                            "deviation": dev,
                            "risks": [r.get("key", "") for r in risks],
                        },
                    ],
                }
            )
        entry = {
            "_id": row.get("id"),
            "Activation": row.get("activation"),
            "Expiry": row.get("expiry"),
            "Type": kind,
            "Missions": missions,
            "Variables": [
                v.get("key", "") for v in row.get("personalModifiers") or [] if isinstance(v, dict)
            ],
        }
        out[field] = _parse_archimedea(entry, kind)
    return out
