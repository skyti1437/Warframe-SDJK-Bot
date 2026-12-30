"""新闻、限时目标与建造进度。"""

from __future__ import annotations

import json
from typing import Optional

from .. import i18n
from ..game_terms import language_term, term
from ..ui_messages import ui

from .items import _CJK_RE
from .language import (
    _DT_TAG_SUB,
    _EVENT_TEXT_ZH,
    _community_text,
    _prettify,
    _tc_event_text,
    language_text,
    language_text_zh,
    text_cn,
)
from .nightwave import _bind_script_text, _event_identity
from .nodes import _node_name
from .tables import _load
from .times import _in_window, _iso, _iso_of, _ms, _oid


def _news_message(msgs: dict) -> str:
    """从 Events.Messages 里挑出可读文案：官方简中 > 英文 > 语言键解析。

    ⚠️ 只接受 zh / zh-hans / en 三种语言：DE 的社区公告会同时下发十几种语言的
    全句（波兰语、法语、西语…），旧实现「取不到 en 就取任意一种」，
    于是界面上一半是看不懂的欧洲语言。宁可少一条，也不要乱码。
    """
    # 英文模式只取英文：没有英文的公告（如只面向中文玩家的通知）宁可不显示，也不夹中文
    order = ("en",) if i18n.is_en() else ("zh", "zh-hans", "en")
    for code in order:
        raw = (msgs.get(code) or "").strip()
        if not raw:
            continue
        if not raw.startswith("/Lotus/"):
            return raw
        zh = language_text_zh(raw)
        if zh:
            return zh
        en = language_text(raw)[0]
        if en:
            return en
    return ""


def _parse_news(raw: dict) -> list[dict]:
    out = []
    for e in raw.get("Events") or []:
        msgs = {m.get("LanguageCode"): m.get("Message") for m in e.get("Messages") or []}
        provenance = {}
        if i18n.uses_tc_pack():
            text, actual = _tc_news_message(msgs)
            provenance = {"message_language": actual, "message_source": "de"}
        else:
            text = _news_message(msgs)
        if not text:
            continue
        out.append(
            {
                "id": _oid(e.get("_id")),
                "message": text,
                "link": e.get("Prop", ""),
                "date": _iso_of(e, "Date"),
                "priority": bool(e.get("Priority")),
                "community": bool(e.get("Community")),
                **provenance,
            }
        )
    out.sort(key=lambda n: (n["date"], n["priority"]), reverse=True)
    return out


def _tc_news_message(messages, original=""):
    for language in ("tc", "zh-hant", "zh-tw", "en"):
        raw = messages.get(language)
        if not isinstance(raw, str) or not (raw := raw.strip()):
            continue
        if raw.startswith("/Lotus/Language/"):
            localized = term(raw, "text")
            if localized.resolved_locale:
                return localized.text, localized.resolved_locale
        else:
            return raw, "en" if language == "en" else "tc"
    return original.strip(), "unknown"


_GOAL_KEYS = {
    "HeatFissure": (
        "/Lotus/Language/G1Quests/HeatFissuresEventName",
        "/Lotus/Language/G1Quests/HeatFissuresEventDesc",
    ),
    "GhoulEmergence": (
        "/Lotus/Language/GameModes/RecurringGhoulAlert",
        "/Lotus/Language/GameModes/RecurringGhoulAlertDesc",
    ),
    "WaterFight": ("/Lotus/Language/Alerts/TacAlertWaterFight", ""),
    "RoadToTauEvent": (
        "/Lotus/Language/TauPrologue/RoadToTauEventName",
        "/Lotus/Language/TauPrologue/RoadToTauShortEventDesc",
    ),
}


def _goal_text(tag, title, description, source, parameters, *, title_key="", description_key=""):
    key, desc_key = _GOAL_KEYS.get(tag, ("", ""))
    key = title_key or key
    desc_key = description_key or desc_key
    if title.startswith("/Lotus/Language/"):
        key = title
    if description.startswith("/Lotus/Language/"):
        desc_key = description
    title_source = desc_source = source
    original = (title if key != title else "", description if desc_key != description else "")
    if i18n.uses_tc_pack():
        name, name_language = _tc_event_text(key, "", parameters)
        desc, desc_language = _tc_event_text(desc_key, "", parameters)
        if name:
            title_source = "client"
        else:
            name, name_language = _tc_event_text(
                original[0], "en" if source == "community" else "unknown"
            )
        if desc:
            desc_source = "client"
        else:
            desc, desc_language = _tc_event_text(
                original[1], "en" if source == "community" else "unknown"
            )
        if not name:
            name = desc or _prettify(tag) or ui("term.missing")
            name_language = desc_language if desc else ""
            title_source = desc_source if desc else "asset"
    else:
        if source == "de":
            name = text_cn(title or key)
            desc = text_cn(description or desc_key)
            title_source = "client" if key and name else "asset"
            desc_source = "client" if desc_key and desc else ""
            raw_name = name or desc or _prettify(tag) or ("Event" if i18n.is_en() else "活动")
            name = (_load("events_zh.json") or {}).get(raw_name) or raw_name
        else:
            name, desc = _community_text(title), _community_text(description)
            if i18n.is_en() or tag == "RoadToTauEvent":
                if localized_title := text_cn(key):
                    name, title_source = localized_title, "client"
                if localized_desc := text_cn(desc_key):
                    desc, desc_source = localized_desc, "client"
        if not i18n.is_en() and desc_key:
            if localized_desc := language_text_zh(desc_key):
                desc, desc_source = localized_desc, "client"
            elif desc_key in _EVENT_TEXT_ZH and not _CJK_RE.search(desc or ""):
                desc, desc_source = _EVENT_TEXT_ZH[desc_key], "reviewed"
        lang = i18n.current_lang()
        name_language, desc_language = lang, lang if desc else ""
    name = _bind_script_text(name, parameters)
    desc = _DT_TAG_SUB.sub("", _bind_script_text(desc, parameters)).strip()
    if name and desc.startswith(name):
        desc = desc[len(name) :].strip(" ：:")
        if source == "de":
            desc = desc.split("获取地点")[0].strip()
    return {
        "name": name,
        "desc": desc,
        "name_language": name_language,
        "desc_language": desc_language,
        "title_source": title_source,
        "desc_source": desc_source if desc else "",
        "description_key": desc_key,
        **_event_identity(source, key or tag, key, parameters),
    }


def community_news(rows: list) -> list[dict]:
    """优先选社区整包附带的当前语言文案，保留只有英文的公告。"""
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        translations = row.get("translations")
        msgs = {
            code: value
            for code, value in (translations.items() if isinstance(translations, dict) else ())
            if isinstance(value, str)
        }
        provenance = {}
        if i18n.uses_tc_pack():
            original = row.get("message")
            message, actual = _tc_news_message(msgs, original if isinstance(original, str) else "")
            provenance = {"message_language": actual, "message_source": "community"}
        elif not msgs.get("en", "").strip() and isinstance(row.get("message"), str):
            msgs["en"] = row["message"]
        if not i18n.uses_tc_pack():
            message = _news_message(msgs)
        if message:
            out.append(
                dict(
                    row,
                    message=message,
                    date=row.get("date") or "",
                    priority=bool(row.get("priority")),
                    community=bool(row.get("community") or row.get("isCommunity")),
                    **provenance,
                )
            )
    out.sort(key=lambda n: (n.get("date") or "", bool(n.get("priority"))), reverse=True)
    return out


# ProjectPct 三个分量：0=巴罗尔巨人战舰(Grineer) 1=利刃豺狼舰队(Corpus)
#                    2=DE 从未公开说明的第三项（恒为 0）
# 名称取自 DE 官方简中（「巴罗尔巨人战舰即将来袭」/「获取地点：利刃豺狼舰队活动期间木星和海王星」）。
# 机制：入侵任务的胜方会累积全服「建造进度」，Grimeer 计入巴罗尔巨人战舰、Corpus 计入利刃豺狼舰队；
#      满 100% 触发 3 天的战术警报，该阵营会攻击一座中继站；全服把舰体完整度打到 0% 即结束，
#      建造进度随之归零。
_PROJECT_EVENT_EN = {"战舰破坏": "Fomorian Sabotage", "利刃豺狼舰队": "Razorback Armada"}

_PROJECT_KEYS = [
    ("巴罗尔巨人战舰", "Balor Fomorian", "Grineer", "战舰破坏"),
    ("利刃豺狼舰队", "Razorback Armada", "Corpus", "利刃豺狼舰队"),
    ("未知项目", "", "", ""),
]

_PROJECT_LANG_KEYS = {
    "Balor Fomorian": (
        "/Lotus/Language/G1Quests/FomorianRevengeBattleName",
        "/Lotus/Language/Menu/Profile_SabotageEvent",
    ),
    "Razorback Armada": (
        "/Lotus/Language/Menu/CorpusRazorbackProject",
        "/Lotus/Language/Menu/CorpusRazorbackProject",
    ),
}


def _construction_project_name(en: str, zh: str) -> str:
    if i18n.uses_tc_pack():
        pair = _PROJECT_LANG_KEYS.get(en)
        return language_term(pair[0]).text if pair else ui("term.missing")
    return en or zh if i18n.is_en() else zh


def _construction_project_event(en: str, event: str) -> str:
    if i18n.uses_tc_pack():
        pair = _PROJECT_LANG_KEYS.get(en)
        return language_term(pair[1]).text if pair else ui("term.missing")
    return _PROJECT_EVENT_EN.get(event, event) if i18n.is_en() else event


def _parse_construction(raw: dict, now_ms: Optional[int] = None) -> dict:
    """舰队建造进度 + 进行中的袭击事件。

    Returns:
        ``{"projects": [{name, en, faction, event, pct}], "assaults": [...]}``；
        无数据时返回 ``{}``。
    """

    def percent(value, maximum):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if not isinstance(value, bool) and 0 <= number <= maximum else None

    pct = raw.get("ProjectPct")
    pct = pct if isinstance(pct, list) else []
    projects = []
    for i, (name, en, faction, event) in enumerate(_PROJECT_KEYS):
        if i >= len(pct):
            break
        val = percent(pct[i], 100)
        if not val:
            continue  # 进度为 0 的项没有展示价值
        projects.append(
            {
                "name": _construction_project_name(en, name)
                if en or i18n.current_lang() == "zh"
                else ui("construction.unnamed_project", number=i + 1),
                "en": en,
                "faction": faction,
                "event": _construction_project_event(en, event)
                if en or i18n.current_lang() == "zh"
                else ui("construction.unnamed_event"),
                "pct": val,
                "project_number": i + 1,
                "source": "de",
            }
        )

    # 进行中的袭击：DE 在这些事件里下发带 HealthPct/VictimNode 的 Goal
    assaults = []
    for g in raw.get("Goals") or []:
        if not isinstance(g, dict) or "VictimNode" not in g:
            continue
        if now_ms is not None and not _in_window(g, now_ms):
            continue
        tag = json.dumps(g, ensure_ascii=False)
        hit = next(
            (
                p
                for p in _PROJECT_KEYS
                if p[1] and p[1].lower().replace(" ", "") in tag.lower().replace(" ", "")
            ),
            None,
        )
        if hit is None:
            continue
        assaults.append(
            {
                "name": _construction_project_name(hit[1], hit[0]),
                "en": hit[1],
                "victim": _node_name(g.get("VictimNode") or ""),
                "health": percent(g.get("HealthPct"), 1),
                "expiry": _iso(_ms(g.get("Expiry"))),
            }
        )
    return {"projects": projects, "assaults": assaults} if pct or assaults else {}
