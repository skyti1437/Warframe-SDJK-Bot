"""Rank-aware WFSim notes for the pinned Tau experiment, separate from DE's card text.

See docs/引擎译名核对.md for the source, date and scope of each observation.
Keep source identities and raw card segments on the host. Never turn a note
or a rounded number from a view into a simulation input.
"""

from __future__ import annotations

from copy import deepcopy

from . import engine_scope

_DARKSHOT = "/lotus/upgrades/cosmeticenhancers/offensive/damageogwhileinvisincreasecrit"
_ACUITY = "/lotus/upgrades/mods/pistol/weaponweakpointcriticalchancemod"
_PRIMARY = "/lotus/upgrades/mods/rifle/weaponweakpointcriticalchancemod"
_REFLEX = "/lotus/upgrades/mods/melee/expert/weaponheavyattackefficiencyspmod"
_DELAY = "/lotus/upgrades/mods/rifle/dualstat/corruptedcritratefireraterifle"
_DECEL = "/lotus/upgrades/mods/shotgun/dualstat/corruptedcritchancefirerateshotgun"
_COMPRESSION = engine_scope.COMPRESSION.casefold()
_CHIPFLIP = engine_scope.CHIPFLIP.casefold()
_KINBOUND = "/lotus/upgrades/mods/sets/alliance/pistolalliancemod"
_WFSIM_ASSETS = {
    _CHIPFLIP: ("Shotgun Chipflip", 5),
    _KINBOUND + "a": ("Kinbound Hornet Strike", 10),
    _KINBOUND + "b": ("Kinbound Gunslinger", 10),
}

# English asset names and caps are checked again here in addition to the
# export join. A future asset with a recycled path must not inherit a rule.
_ASSETS = {
    _DARKSHOT: ("Primary Darkshot", 5),
    _COMPRESSION: ("Primary Compression", 5),
    _ACUITY: ("Pistol Acuity", 10),
    _PRIMARY: ("Primary Acuity", 10),
    _REFLEX: ("Galvanized Reflex", 10),
    _DELAY: ("Critical Delay", 5),
    _DECEL: ("Critical Deceleration", 5),
}


def _values(step, count, denominator):
    return [f"{step * i / denominator:g}" for i in range(1, count + 1)]


def _observation(path, lines, column):
    # Only change a known numeric column. Keep every locale's condition,
    # punctuation, signed units and in-game names from the original export.
    def note(origin, text, effective=None):
        result = {"source": "WFSim · " + origin, "note": text[column]}
        if effective:
            result["effects"] = effective
        return result

    if path == _DARKSHOT:
        duration = ["4", "8", "12", "16", "20", "24"]
        if len(lines) != 1 or lines[0][1] != _values(50, 6, 1) or lines[0][3] != duration:
            return None
        effective = deepcopy(lines)
        effective[0][3] = "4"
        # WFSim primary_darkshot.yaml live_bugs. No numbered measurement.
        return note(
            ("游戏问题", "Live bug", "遊戲問題")[column],
            (
                ["各级均持续 4 秒。"] + [f"卡面写 {t} 秒，试算按 4 秒。" for t in duration[1:]],
                ["All ranks last 4s."]
                + [f"Card says {t}s. The model uses 4s." for t in duration[1:]],
                ["各級均持續 4 秒。"] + [f"卡面寫 {t} 秒，試算依 4 秒。" for t in duration[1:]],
            ),
            effective,
        )
    if path == _COMPRESSION:
        return note(
            "M68 / M104",
            (
                "实测按缩小的实际米数计算，保留小数。加成叠加方式随武器和形态变化。",
                "Tests include fractional metres lost. How the bonus stacks depends on the weapon and form.",
                "實測依縮小的實際公尺數計算，保留小數。加成疊加方式隨武器與型態變化。",
            ),
        )
    if path in (_ACUITY, _PRIMARY):
        rounded = ["32", "64", "95", "127", "159", "191", "223", "254", "286", "318", "350"]
        if len(lines) != 2 or any(row[1] != rounded for row in lines):
            return None
        effective = deepcopy(lines)
        for row in effective:
            row[1] = _values(318, 11, 10)
        return note(
            "M123 / M124" if path == _ACUITY else "M124",
            (
                [f"卡面显示 +{v}%。两项均按每级 31.8% 计算。" for v in rounded],
                [f"Card shows +{v}%. Both bonuses use 31.8% per rank." for v in rounded],
                [f"卡面顯示 +{v}%。兩項均依每級 31.8% 計算。" for v in rounded],
            ),
            effective,
        )
    if path == _REFLEX:
        rounded = ["2", "4", "6", "7", "9", "11", "13", "15", "17", "19", "20"]
        if len(lines) != 3 or lines[2][1] != rounded:
            return None
        effective = deepcopy(lines)
        effective[2][1] = _values(186, 11, 100)
        return note(
            "M124 / M125",
            (
                [f"卡面每层 +{v}，叠层保留小数。" for v in rounded[:-1]]
                + ["卡面每层 +20。实测 4 层显示 81，3 层显示 61。"],
                [f"Card shows +{v} per stack. Fractions accumulate." for v in rounded[:-1]]
                + ["Card shows +20 per stack. The counter read 81 at 4 stacks and 61 at 3."],
                [f"卡面每層 +{v}，疊層保留小數。" for v in rounded[:-1]]
                + ["卡面每層 +20。實測 4 層顯示 81，3 層顯示 61。"],
            ),
            effective,
        )
    if path in (_DELAY, _DECEL):
        if len(lines) != 2 or lines[1][1] != ["3.3", "6.7", "10", "13.3", "16.6", "20"]:
            return None
        # Precision note only. The two lines use different per-rank precision.
        rates = _values(333, 6, 100)
        if path == _DECEL:
            return note(
                "M124",
                (
                    [f"卡面数值经过舍入。射速按 −{v}% 计算。" for v in rates],
                    [f"Rounded card. Fire rate uses −{v}%." for v in rates],
                    [f"卡面數值經過捨入。射速依 −{v}% 計算。" for v in rates],
                ),
            )
        return note(
            "M124",
            (
                [f"卡面数值经过舍入。射速按 −{v}% 计算，弓类加倍。" for v in rates],
                [f"Rounded card. Fire rate uses −{v}%, doubled for bows." for v in rates],
                [f"卡面數值經過捨入。射速依 −{v}% 計算，弓類加倍。" for v in rates],
            ),
        )
    return None


def _wfsim_observation(path, column):
    if path == _CHIPFLIP:
        notes = [
            (
                f"同一枪打同一目标，弱点和非弱点分开计数。0.25 秒内从第 {n} 颗起每颗记 1 次。累计 {n} 次后，下一颗开始享受加成。计数可跨枪。",
                f"Count each part separately per target and shot. Within 0.25s, pellet {n} and later pellets each count once. After {n} counts across shots, the next pellet benefits.",
                f"同一槍打同一目標，弱點和非弱點分開計數。0.25 秒內從第 {n} 顆起每顆記 1 次。累計 {n} 次後，下一顆開始享有加成。計數可跨槍。",
            )[column]
            for n in range(8, 2, -1)
        ]
    else:
        notes = (
            "派系加成适用于 Sentient、TauSentient 和 RainMad，各目标只计一次。",
            "The faction bonus applies once per target to Sentient, TauSentient and RainMad.",
            "派系加成適用於 Sentient、TauSentient 和 RainMad，每個目標只計一次。",
        )[column]
    return {"source": "WFSim · 9480c660", "note": notes}


def _u45_note(path, identity, column):
    if path == _CHIPFLIP and identity == _WFSIM_ASSETS[_CHIPFLIP]:
        return [
            (
                f"每枪每靶按弱点和非弱点分开计数。0.25 秒内从第 {n} 次起，每次直击记 1。各部位、各靶跨枪合计 {n} 次，最后一击的部位决定增益，下一击起生效。",
                f"Count weak and other hits per shot and target within 0.25s. Each hit from {n} on contributes 1. At {n} across parts, targets and shots, the final part selects the buff for subsequent hits.",
                f"每槍每靶按弱點和非弱點分開計數。0.25 秒內從第 {n} 次起，每次直擊記 1。各部位、各靶跨槍合計 {n} 次，最後一擊的部位決定增益，下一擊起生效。",
            )[column]
            for n in range(8, 2, -1)
        ]
    if path == engine_scope.INFLUENCE.casefold() and identity == ("Melee Influence", 5):
        return (
            "普罗沃·破坏者装备 R5 侵染，338 次传播均未返回来源靶。同一刀命中的两只靶可以互相传播。",
            "Prova Vandal with R5 Influence. None of 338 spreads returned to its source. Two targets struck together could spread to each other.",
            "普羅沃 破壞者裝備 R5 近戰濡染，338 次傳播均未返回來源靶。同一刀命中的兩隻靶可以互相傳播。",
        )[column]
    return None


def observations(cat, effects, lang, engine):
    if not engine_scope.radial_option(engine):
        return {}
    column = {"zh": 0, "en": 1, "tc": 2}[lang]
    result = {}
    for idx, lines in effects.items():
        path = cat.paths[idx].casefold().rstrip("/")
        row = cat.book["items"][idx]
        identity = (row[1] or row[0], row[2])
        if engine_scope.mixed_option(engine):
            note = _u45_note(path, identity, column)
            if note:
                result[idx] = {"source": "OpenWF · U45 2026.12.17", "note": note}
                continue
        if (
            engine_scope.formation_option(engine)
            and path == engine_scope.INFLUENCE.casefold()
            and identity == ("Melee Influence", 5)
        ):
            result[idx] = {
                "source": "WFSim · M74",
                "note": (
                    "装备电击触点实测，扩散也命中原目标。群体试算里的单靶和群体都计入此效果。",
                    "Tested with Shocking Touch. The struck enemy also receives the spread in both WFSim runs.",
                    "裝備電擊觸點實測，擴散也命中原目標。群體試算中的單靶與群體都計入此效果。",
                )[column],
            }
            continue
        if engine_scope.wfsim_rules(engine) and _WFSIM_ASSETS.get(path) == identity:
            result[idx] = _wfsim_observation(path, column)
            continue
        if _ASSETS.get(path) != identity:
            continue
        try:
            entry = _observation(path, lines, column)
        except (IndexError, TypeError):
            continue
        if entry:
            if path == _REFLEX and engine_scope.formation_option(engine):
                entry["note"][-1] += (
                    " 掉层时已有点数保留一个连击持续时间，武器基础为 5 秒时，5 秒后降到 61。",
                    " A drop holds the current count for one combo duration (5 s on an unmodified Magistar).",
                    " 掉層時已有點數保留一個連擊持續時間，武器基礎為 5 秒時，5 秒後降到 61。",
                )[column]
            result[idx] = entry
    return result
