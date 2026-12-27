"""星图名称与掉落表字段的对应。生成远征目录也使用这一份，不依赖宿主或网络。"""

from __future__ import annotations

import re
from collections import defaultdict

_SEP = " · "
_LEVEL = re.compile(r"Level +(\d+) - (\d+) (.+)")
_BOUNTY = {
    "Bounty": ("赏金", "賞金"),
    "Ghoul Bounty": ("尸鬼赏金", "屍鬼賞金"),
    "Isolation Vault": ("隔离库", "隔離庫"),
    "Plague Star": ("瘟疫之星", "瘟疫之星"),
}
_JOB_ALIASES = {
    "希图斯 Bounty": "Bounty",
    "奥布山谷 Bounty": "Bounty",
    "Cetus Bounty": "Bounty",
    "Orb Vallis Bounty": "Bounty",
    "赏金": "Bounty",
    "隔离库": "Isolation Vault",
    "实验室赏金": "Bounty",
    "Entrati Lab Bounty": "Bounty",
    "瘟疫之星": "Plague Star",
}
# 特殊场地没有独立星图节点。游戏内 ConclaveCTF/DM/TDM/SB、
# EntratiLabDogTagCommonDesc 和 1999NodeD/E 词条可核对实际用字。
_VENUES = {
    "Annihilation": ("歼夺", "殲奪"),
    "Team Annihilation": ("团队歼夺", "團隊殲奪"),
    "Cephalon Capture": ("中枢争夺", "中樞爭奪"),
    "Lunaro Arena": ("LUNARO 竞技场", "LUNARO 競技場"),
    "Lunaro": ("月动球", "月動球"),
    "Albrecht's Laboratories": ("阿尔布雷希特的实验室", "阿爾布雷希特的實驗室"),
    "Exterminate: Scaldra": ("歼灭：炽蛇军", "殲滅：清剿隊"),
    "Exterminate: Techrot": ("歼灭：科腐者", "殲滅：科腐者"),
    "Antivirus Bounty": ("杀毒赏金", "防毒賞金"),  # 1999Echoes/1999NodeJ
}
_EN_VENUE = {v[0]: k for k, v in _VENUES.items()}
_EN_VENUE.update(
    {
        "歼灭: Scaldra": "Exterminate: Scaldra",
        "歼灭: Techrot": "Exterminate: Techrot",
        "月动球竞技场": "Lunaro Arena",
        "月動球競技場": "Lunaro Arena",
    }
)


def venue(name, lang):
    plain = name.removeprefix("(Variant) ").removeprefix("Variant ")
    en = _EN_VENUE.get(plain, plain)
    if en not in _VENUES:
        return name
    if lang == "en":
        return ("(Variant) " if name != plain else "") + en
    title = _VENUES[en][lang == "tc"]
    if name != plain:
        title += "（變體）" if lang == "tc" else "（变体）"
    return title


def bounty(label, lang):
    if not (level := _LEVEL.fullmatch(label)):
        return ""
    task = _JOB_ALIASES.get(level[3], level[3])
    step = re.fullmatch("PROFIT-TAKER - PHASE ([1-4])", task, re.I)
    if step:
        en = f"Profit-Taker Phase {step[1]}"
        local = f"利潤收割者 第{step[1]}階段" if lang == "tc" else f"利润收割者 第{step[1]}阶段"
    elif task in _BOUNTY:
        en = task
        local = _BOUNTY[task][lang == "tc"]
    else:
        return ""
    levels = f"{level[1]}–{level[2]}"
    if lang == "en":
        return f"{en} Lv. {levels}"
    return f"{local} {levels} " + ("級" if lang == "tc" else "级")


def _mission(label):
    # 只接受任务列。冲刺也是 MOD 名，不能对整行替换。
    return bounty(label, "zh") or {"冲刺": "突袭", "遭遇战": "前哨战"}.get(label, label)


def _key(name):
    return " ".join(name.casefold().replace("-", " ").split())


class LocationNames:
    """按同一节点 ID 关联两种语言。星区内重名且译名不一致时保留源文。"""

    def __init__(self, english, chinese):
        pairs = defaultdict(set)
        for code, en in english.items():
            zh = chinese.get(code)
            if not zh or not all(r.get(k) for r in (en, zh) for k in ("name", "system")):
                continue
            identity = (en["system"], en["name"], zh["system"], zh["name"])
            for region in (en["system"], zh["system"]):
                for node in (en["name"], zh["name"]):
                    pairs[_key(region), _key(node)].add(identity)
        self.pairs = {key: next(iter(v)) for key, v in pairs.items() if len(v) == 1}

    def match(self, region, node, mission):
        pair = self.pairs.get((_key(region), _key(node)))
        # 掉落表把部分比邻星域挂在行星下。仅前哨战或储藏库可用同名行星的比邻节点。
        if not pair and mission in ("遭遇战", "储藏库", "Skirmish", "Caches"):
            for suffix in (" Proxima", "比邻星域"):
                if candidate := self.pairs.get((_key(region + suffix), _key(node))):
                    return candidate
        return pair

    def simplified(self, label, *, region=""):
        prefix = "活动 · " if label.startswith("活动 · ") else ""
        parts = label.removeprefix(prefix).split(_SEP)
        if len(parts) < 2:
            return label
        parts[0] = region or parts[0]
        if len(parts) >= 3:
            # 简版来源把轮次附在任务名上，完整掉落表单列轮次，两种都要保留。
            task, sep, tail = parts[2].partition("（")
            found = self.match(parts[0], parts[1], task)
            if found:
                parts[:2] = found[2:]
            parts[1] = venue(parts[1], "zh")
            task = _mission(task)
            if found and task == parts[1]:
                parts.pop(2)
                parts[1] += sep + tail
            else:
                parts[2] = task + sep + tail
        return prefix + _SEP.join(parts)
