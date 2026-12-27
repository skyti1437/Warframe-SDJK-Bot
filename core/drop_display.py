"""投影掉落来源，保留原始键供双向跳转、概率和轮次核对。"""

from __future__ import annotations

import re
from dataclasses import replace

from . import drops, i18n
from .drop_locations import LocationNames, bounty, venue
from .drop_terms import BY_NAME, drop_locales, fold, pool_name, split_rotation
from .game_terms import language_term, term
from .tau_terms import mission_name
from .de_worldstate import _REGION_LANGUAGE_KEYS, source_node_key
from .de_worldstate import path_table_index

_ENDLESS = re.compile(r"双衍王境 · Endless: (Tier (\d+)|Repeated Rewards) · (Normal|Hard)")
_EXTRA = re.compile(r"([^/]+)/(.+) \(([^()]+)\) Extra")
_BOUNTY = re.compile(
    r"(霍瓦尼亚|Zariman Ten Zero) \(Level +(\d+) - (\d+) (WF1999|扎里曼号) Bounty\)"
)
_EXTRA_MISSIONS = {
    "Assassination": "Assassination",
    "Skirmish": "Railjack",
    "Survival": "Survival",
    "武形秘仪": "PVP",
    "Follie's Hunt": "PaintFlood",
}


@path_table_index("nodes_en.json", "nodes_zh.json")
def _chart(english, chinese):
    return LocationNames(english, chinese)


def _system(region, lang):
    if lang != "en" and (key := _REGION_LANGUAGE_KEYS.get(region)):
        return language_term("/Lotus/Language/" + key, lang, official_en=region).text
    return region


def _other(base, lang):
    # 旧表将这两类来源整个塞进一个字段。只在完整匹配时拆开。
    if hit := _BOUNTY.fullmatch(base):
        region = {"霍瓦尼亚": "Höllvania", "Zariman Ten Zero": "Zariman"}[hit[1]]
        task = bounty(f"Level {hit[2]} - {hit[3]} Bounty", lang)
        return f"{_system(region, lang)} · {task}"
    match = _EXTRA.fullmatch(base)
    if not match or not (key := _EXTRA_MISSIONS.get(match[3])):
        return ""
    region, node, mode = match.groups()
    region = "Veil Proxima" if region == "面纱比邻星域" else region
    mode = "Conclave" if mode == "武形秘仪" else mode
    if found := _chart().match(region, node, mode):
        region, node = found[:2]
        if lang == "zh":
            node = found[3]
        elif lang == "tc":
            if code := source_node_key(node, region):
                node = term("node:" + code, "name", "tc", official_en=node).text
    if lang != "en":
        mode = language_term(
            "/Lotus/Language/Missions/MissionName_" + key, lang, official_en=mode
        ).text
    extra = {"zh": "额外奖励", "tc": "額外獎勵", "en": "Extra"}[lang]
    return " · ".join((_system(region, lang), venue(node, lang), mode, extra))


def display_place(place, lang=None):
    """只在展示层使用。当前语言和反向索引指定语言可能不同。"""
    lang = lang or i18n.current_lang()
    raw = place if isinstance(place, str) else place.label
    if label := pool_name(*split_rotation(raw), lang):
        return label
    if titles := drop_locales()["sources"].get(raw):
        return titles[{"en": 0, "zh": 1, "tc": 2}.get(lang, 0)]
    if lang != "en" and (stage := _ENDLESS.fullmatch(raw)):
        tc = lang == "tc"
        title = language_term("/Lotus/Language/Duviri/MapNodeEndless", lang).text
        mode = "普通"
        if stage[3] == "Hard":
            name = language_term(
                "/Lotus/Language/Emotes/HardmodeEarthEmoteName", lang, official_en="The Steel Path"
            )
            mode = re.split("[:：]", name.text, maxsplit=1)[0]
        reward = "重複獎勵" if tc else "重复奖励"
        if stage[2]:
            reward = f"第{stage[2]}階" if tc else f"第{stage[2]}阶"
        return " · ".join((_system("Duviri", lang), title, mode, reward))
    if " Extra" in raw or " (Level " in raw:
        label, _, rotation = raw.partition(" · ")
        if other := _other(label, lang):
            if rotation in {"A轮", "B轮", "C轮"}:
                if lang == "en":
                    return f"{other} (Rotation {rotation[0]})"
                return f"{other} · {rotation[0]}" + ("輪" if lang == "tc" else "轮")
            if not rotation:
                return other
    if lang == "zh":
        first = raw.removeprefix("活动 · ").partition(" · ")[0]
        region = BY_NAME.get(fold(first))
        label = _chart().simplified(raw, region=region.zh if region else "")
        parts = label.removeprefix("活动 · ").split(" · ")
        if len(parts) >= 3:
            task, sep, tail = parts[2].partition("（")
            if revised := mission_name(task, lang):
                parts[2] = revised + sep + tail
                return ("活动 · " if label.startswith("活动 · ") else "") + " · ".join(parts)
        return label
    if isinstance(place, str) and raw.startswith("仅"):
        return drops.place_tc(raw) if lang == "tc" else drops.place_en(raw)
    row = drops._place_identity(place)
    if row.region and row.node:
        region, node, task = row.region, row.node, row.mission
        if pair := _chart().match(region, node, task):
            region, node = pair[:2]
        task = mission_name(task, lang) or bounty(task, lang) or task
        if pair and task == node:
            # 保留任务列。旧转换器会把空任务按未知词条处理。
            node = ""
        if lang == "tc":
            if task == "Caches":
                task = "儲藏庫"
            elif task == "Skirmish":
                task = language_term(
                    "/Lotus/Language/Missions/MissionName_Railjack", lang, official_en=task
                ).text
        row = replace(row, region=region, node=venue(node, lang), mission=task)
    return drops.place_tc(row) if lang == "tc" else drops.place_en(row)
