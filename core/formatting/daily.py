"""每日目标与建造进度。"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from .. import i18n
from ..card_document import CardPage, DisplayRows
from ..de_worldstate import faction_name
from ..game_terms import language_term, term
from ..ui_messages import ui

from .common import _left, countdown, mission_cn


# 结合仪式目标的官方简中名（静态表，**39/39 全覆盖**）。
#
# 译名是 **DE 游戏内官方文本**（Simaris 商店 / 图鉴里显示的简中名词），
# 本表为人工转录的事实清单：远古干扰者=Ancient Disruptor、行刑者=Hellion、
# 恶徒=Trooper、禁卫军=Guardsman、痈裂者=Boiler…（英文侧来自 DE 公开导出
# 与结合仪式目标池；DE 导出里没有成套的单位名表，故手工整理）。
# 目标清单本身是静态的（39 种），不会过期。
_SYNTH_ZH = {
    "Ancient Disruptor": "远古干扰者",
    "Ancient Healer": "远古治愈者",
    "Boiler": "痈裂者",
    "Brood Mother": "病变虫母",
    "Charger": "疾冲者",
    "Crawler": "爬行者",
    "Leaper": "奔跳者",
    "Runner": "狂奔者",
    "Swarm-Mutalist MOA": "异融胞群恐鸟",
    "Anti MOA": "逆进恐鸟",
    "Crewman": "船员",
    "Elite Crewman": "精英船员",
    "Nullifier Crewman": "虚能船员",
    "MOA": "恐鸟",
    "Fusion MOA": "熔岩恐鸟",
    "Arid Eviscerator": "沙漠开膛者",
    "Ballista": "弩炮",
    "Bombard": "轰击者",
    "Butcher": "屠夫",
    "Commander": "指挥官",
    "Drahk Master": "爪喀驯兽师",
    "Eviscerator": "开膛者",
    "Guardsman": "禁卫军",
    "Heavy Gunner": "重型机枪手",
    "Hellion": "行刑者",
    "Lancer": "枪兵",
    "Napalm": "火焰轰击者",
    "Scorch": "怒焚者",
    "Scorpion": "天蝎",
    "Seeker / Frontier Seeker": "追踪者/前线追踪者",
    "Shield Lancer": "盾枪兵",
    "Trooper": "骑兵",
    "Corrupted Ancient": "远古堕落者",  # INTL
    "Corrupted Bombard": "堕落轰击者",  # INTL
    "Corrupted Butcher": "堕落屠夫",  # INTL
    "Corrupted Crewman": "堕落船员",  # INTL
    "Corrupted Heavy Gunner": "堕落重型机枪手",  # INTL
    "Corrupted Lancer": "堕落枪兵",  # INTL
    "Corrupted Nullifier": "堕落虚能者",  # INTL
}


def fmt_synth_targets(
    targets: Iterable[dict], *, semantic: CardPage | None = None
) -> tuple[str, list[str]]:
    """结合仪式目标。

    Args:
        targets: ``_parse_synth`` 的产物。
    """
    lines = []
    for t in targets or []:
        if not t.get("active"):
            continue
        place = t.get("node") or t.get("mission", "")
        mtype = mission_cn(t.get("type") or t.get("mission", ""))
        fac = t.get("faction", "")
        name = (t.get("name") or "?").strip()
        zh = None if i18n.is_en() else _SYNTH_ZH.get(name)
        if not zh and not i18n.is_en():
            # 「XXX [Research]」是 Simaris 结合扫描器里的**研究变体**标记，
            # 静态库里存的是基底名（Anti MOA / Lancer / Crewman …），
            # 所以剥掉后缀再查一次、并把标记译作「研究版」。
            # 不这样处理时这 7 条会整条回落成英文（维护者 2026-09-17 反馈
            # 「汉化缺失」的根因）。
            _m = re.match(r"^(?P<base>.+?)\s*\[Research\]$", name)
            if _m:
                _base_zh = _SYNTH_ZH.get(_m.group("base").strip())
                if _base_zh:
                    zh = f"{_base_zh}·研究版"
        # 英文原名仅用于列表检索。查不到译名的目标仍展示原名。
        shown = zh or name
        # ★ 2026-09-27 列对齐：第二格原来把「节点·类型（派系）」整块当一列 ⇒
        #   节点列左边界随名称长短抖动（用户截图实证）。拆成
        #   「名称 / 节点 / 类型（派系）」三列，进渲染层的列对齐。
        if i18n.uses_tc_pack():
            base = name.removesuffix(" [Research]")
            shown = ui("common.list_separator").join(
                term("asset:synthesis/" + member.casefold(), "name", official_en=member).display()
                for member in base.split(" / ")
            )
            if base != name:
                shown += ui("synthesis.research")
        tail = ui("synthesis.mission_faction", mission=mtype, faction=fac) if fac else mtype
        lines.append(((shown, place, tail), name))
    title = ui("synthesis.title")
    if not lines:
        return (title, [ui("synthesis.empty")])
    card = semantic or CardPage("synthtargets", "synthesis", "SIMARIS TARGETS")
    out = []
    card.summary(out, ui("synthesis.count", v1=len(lines)))
    card.heading(out, ui("synthesis.list"))
    table = card.table(
        out, ("name", "node", "mission_faction"), ui("synthesis.columns").lstrip("　").split("　")
    )
    for cells, alias in lines:
        if alias != cells[0] and i18n.current_lang() == "zh":
            card.search_terms[len(out)] = alias
        table.append(out, cells)
    return title, out


_CONSTRUCTION_KEYS = {
    "Balor Fomorian": (
        "/Lotus/Language/G1Quests/FomorianRevengeBattleName",
        "/Lotus/Language/Menu/Profile_SabotageEvent",
    ),
    "Razorback Armada": (
        "/Lotus/Language/Menu/CorpusRazorbackProject",
        "/Lotus/Language/Menu/CorpusRazorbackProject",
    ),
}


def fmt_construction(data: Optional[dict]) -> tuple[str, list[str]]:
    """舰队建造进度 + 当前态势。

    只说百分比没有意义 —— 需要交代「这意味着什么、到 100% 会发生什么、现在有没有在打」。

    Args:
        data: ``_parse_construction`` 的产物。
    """
    title = ui("construction.title")
    if not data:
        return (title, [ui("construction.unavailable")])
    projects = data.get("projects") or []
    assaults = data.get("assaults") or []
    S = "　"
    lines: list[str] = []
    notes: list[str] = []

    if assaults:
        lines.append(ui("construction.active", v1=len(assaults)))
        for a in assaults:
            extra = []
            if a.get("health") is not None:
                extra.append(ui("construction.health", v1=f"{a['health'] * 100:.0f}"))
            if a.get("expiry"):
                extra.append(_left(countdown(a["expiry"])))
            assault_name = a["name"]
            if i18n.uses_tc_pack():
                project_key = _CONSTRUCTION_KEYS.get(a.get("en"), ())
                if project_key:
                    assault_name = language_term(project_key[0]).text
            notes.append(
                ui(
                    "construction.assault_line",
                    name=assault_name,
                    victim=a["victim"] or ui("construction.relay_fallback"),
                )
                + ("｜" + "｜".join(extra) if extra else "")
            )
    elif data.get("assaults_unknown"):
        lines.append(ui("construction.status_unknown"))
    else:
        lines.append(ui("construction.inactive"))

    display = DisplayRows("construction", intro=list(lines))
    if projects:
        lines += [
            ui("construction.projects"),
            ui("construction.columns"),
        ]
    for p in projects:
        fac = faction_name(
            {"Grineer": "FC_GRINEER", "Corpus": "FC_CORPUS"}.get(p["faction"], p["faction"])
        )
        if i18n.uses_tc_pack():
            project_key = _CONSTRUCTION_KEYS.get(p.get("en"), ())
            name, event = (
                (language_term(key).text for key in project_key)
                if project_key
                else (p["name"], p["event"])
            )
            lines.append(
                ui(
                    "construction.project",
                    name=name,
                    faction=fac,
                    progress=f"{p['pct']:.0f}",
                    event=event,
                )
            )
        else:
            name = (p["en"] or p["name"]) if i18n.is_en() else (p["name"] or p["en"])
            event = (
                f'"{p["event"]}" Tactical Alert' if i18n.is_en() else f"「{p['event']}」战术警报"
            )
            lines.append(
                (
                    f'· {p["en"] or p["name"]}{S}{fac}{S}{p["pct"]:.0f}%{S}"{p["event"]}" Tactical Alert'
                    if i18n.is_en()
                    else f"· {p['name'] or p['en']}{S}{fac}{S}{p['pct']:.0f}%{S}「{p['event']}」战术警报"
                )
            )

        display.items.append(dict(name=name, faction=fac, progress=f"{p['pct']:.0f}%", event=event))
    end = len(lines)
    if (
        any(p.get("source") == "de" and not p["en"] for p in projects)
        and i18n.current_lang() != "zh"
    ):
        lines.append(ui("construction.unnamed_source"))
    if not projects and not assaults:
        lines.append(ui("construction.zero"))

    lines += notes
    lines.append(
        ui("construction.progress_note")
        if i18n.uses_tc_pack()
        else (
            "※ Progress is server-wide: supporting Grineer in invasions builds the Balor Fomorian, "
            "supporting Corpus builds the Razorback Armada; during the Tactical Alert that faction "
            "attacks a relay and it ends when hull integrity reaches 0%, then progress resets and accumulates again"
            if i18n.is_en()
            else "※ 建造进度为全服累计：入侵任务中支持 Grineer 计入巴罗尔巨人战舰、"
            "支持 Corpus 计入利刃豺狼舰队；战术警报期间该阵营攻击一座中继站，把舰体完整度打到 0% "
            "即结束，进度归零重新累积"
        )
    )
    display.notes = lines[end:]
    return (title, display.attach(lines) if display.items else lines)
