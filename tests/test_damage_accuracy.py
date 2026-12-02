# -*- coding: utf-8 -*-
"""v1.9 准确性自测：多武器 × 多配卡，逐条对照 wiki 数值。

不是为了「跑通」，是为了**抓算错**。每条断言都写着 wiki 出处与手算期望值，
改公式后必须全绿。跑法：

    python tests/test_damage_accuracy.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import damage_reference as reference  # noqa: E402
from core import damage_calc as dc  # noqa: E402

FAILED: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(
        ("  [PASS] " if ok else "  [FAIL] ") + name + (f"  {detail}" if detail and not ok else "")
    )
    if not ok:
        FAILED.append(name)


def close(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(a - b) <= tol * max(1.0, abs(b))


def run(toks: str):
    spec, name = dc.parse_args(toks.split())
    w, alts = dc.find_weapon(" ".join(name))
    assert w is not None, f"武器没找到：{toks}"
    return w, spec, reference.calculate(spec, w), alts


print("=" * 76)
print("① 狂怒（Blood Rush）—— wiki：CC = 基础 ×[1 + MOD加成 + 狂怒×(连击倍率−1)]")
# wiki 例子口径：20% 基础 + 斩铁(1.2) + 狂怒(0.4) 在连击倍率 4.0 时 → 68%
# 这里用同一式子反推：连击 60 → 倍率 4.0
_w, _s, _r, _ = run("Skana G系 100级 斩铁 急进猛突 连击60")
_exp = 0.05 * (1 + 1.2 + 0.4 * (4.0 - 1.0))
check("Skana 5%×(1+1.2+0.4×3) = 23%", close(_r["crit_cc"], _exp), f"{_r['crit_cc']} vs {_exp}")
_w0, _s0, _r0, _ = run("Skana G系 100级 急进猛突 连击0")
check("0 连击时狂怒不加成（倍率 1.0 → ×0）", close(_r0["crit_cc"], 0.05))

print()
print("② 创口溃烂（Weeping Wounds）—— wiki：SC = 基础×[1+MOD+创口×(连击倍率−1)]")
# 2026-10-09 订正：wfsim fight/resolve.rs:248-253 引用的 wiki 原式与狂怒同构（同一括号、
# 乘「倍率 − 1」）。旧断言把错式 基础×(1+MOD)×(1+创口×倍率) 写成了「wiki」（×2.6）。
_w, _s, _r, _ = run("Skana G系 100级 创口溃烂 连击60")
_base_sc = _w.get("procChance") or 0.0
check(
    f"Skana 触发 {_base_sc:.4f}×(1+0.4×(4−1)) = {_base_sc * 2.2:.4f}",
    close(_r["steady"]["status_chance"], _base_sc * 2.2),
    f"{_r['steady']['status_chance']} vs {_base_sc * 2.2}",
)
_w0, _s0, _r0, _ = run("Skana G系 100级 创口溃烂 连击0")
check(
    "0 连击时创口溃烂不加成（倍率 1.0 → ×0）",
    close(_r0["steady"]["status_chance"], _base_sc),
    f"{_r0['steady']['status_chance']} vs {_base_sc}",
)

print()
print("③ 异况超量（Condition Overload）—— wiki：Total = 基础×[1+伤害MOD+(CO×n)]×(1+元素)")
_wA, _, _rA, _ = run("Skana G系 100级")
_wB, _, _rB, _ = run("Skana G系 100级 异况超量 异常1")
_wC, _, _rC, _ = run("Skana G系 100级 异况超量 异常3")
check(
    "1 种异常 → ×(1+0.8)",
    close(_rB["health"], _rA["health"] * 1.8),
    f"{_rB['health']} vs {_rA['health'] * 1.8}",
)
check(
    "3 种异常 → ×(1+2.4)（线性，不是相乘）",
    close(_rC["health"], _rA["health"] * 3.4),
    f"{_rC['health']} vs {_rA['health'] * 3.4}",
)

print()
print("④ 架势（Stance）—— wiki Module:Stances/data，取站立连招每段平均倍率")
_w, _, _r, _ = run("Skana G系 100级 钢铁凤凰")
check(
    "钢铁凤凰（Iron Phoenix）Neutral 每段 ×2.3333",
    close(_r["stance"]["mult"], 7 / 3, 1e-4),
    str(_r["stance"]),
)
check(
    "架势倍率已折进伤害（裸武器 ×2.3333）",
    close(_r["health"], _rA["health"] * 7 / 3, 1e-4),
    f"{_r['health']} vs {_rA['health'] * 7 / 3}",
)
_w2, _, _r2, _ = run("Skana G系 100级 猎鹰俯击")
check(
    "猎鹰俯击（Swooping Falcon）Neutral 平均 240% + 强制切割",
    close(_r2["stance"]["mult"], 2.4, 1e-4) and "slash" in _r2["stance"]["procs"],
    str(_r2["stance"]),
)

print()
print("⑤ 物理转换 —— wiki：only converts physical damage，总量不变")


def raw_types(toks: str) -> dict[str, float]:
    """MOD 后的原始伤害构成（不含派系倍率/护甲减免）—— 用来验「转换保总量」。

    ⚠️ 不能用 per_type_health 验：转换会改变各类型的占比，而各类型的派系
    倍率不同（G系弱冲击），总值本来就会变 —— 那是正确行为，不是 bug。
    """
    spec, name = dc.parse_args(toks.split())
    w, _ = dc.find_weapon(" ".join(name))
    d = w["damage"]
    # quantize=False：这里验的是「转换只搬物理、总量守恒」的 MOD 算术；量化（1/32 取整）
    # 会让各类型各自取整、总量随构成变（2026-10-10 加量化后 12.0 vs 12.375），另有专测
    pt, _, _, _ = dc._hit_from_damage(
        d,
        float(d.get("total") or 0.0),
        spec,
        dc._load()["fac_table"],
        "Grineer",
        0.0,
        1.0,
        1.0,
        quantize=False,
    )
    return pt


_a = raw_types("Soma G系 100级")
_b = raw_types("Soma G系 100级 撕裂弹头")
check(
    "转换后 MOD 后总伤不变（20% 物理搬去穿刺）",
    close(sum(_a.values()), sum(_b.values()), 1e-6),
    f"{sum(_a.values())} vs {sum(_b.values())}",
)
check(
    "穿刺那一档确实变高了",
    _b.get("puncture", 0) > _a.get("puncture", 0),
    f"{_a.get('puncture')} → {_b.get('puncture')}",
)
check(
    "冲击/切割被按比例扣掉",
    _b.get("impact", 0) < _a.get("impact", 0) and _b.get("slash", 0) < _a.get("slash", 0),
)

print()
print("⑥ 多段判定（同一把武器各段独立算）")
_wx, _, _rx, _ = run("驱魔之刃 对 重机枪手 100级 熔岩冲击 北风 斩铁")
_names = [m["name"] for m in _rx["modes"]]
check("驱魔之刃有多段判定（投掷/爆炸/震地…）", len(_rx["modes"]) >= 5, str(_names))
check(
    "每段都有独立数值且非负",
    all(m["health"] >= 0 and not math.isnan(m["health"]) for m in _rx["modes"]),
)
check(
    "投掷爆炸（电击250）比普通攻击高",
    any("Bounce" in m["name"] and m["health"] > _rx["health"] for m in _rx["modes"]),
)

print()
print("⑦ 跨类别冒烟：不同武器 × 不同配卡都不能崩、不能出非法值")
CASES = [
    "绝路p 对 重机枪手 100级 膛线 分裂膛室 地狱火 关键延迟 弱点感应 锁定目标",
    "赤毒布拉玛 G系 100级 基伤165 多重90 电90 毒90 病毒10",
    "Soma 对 船员 60级 膛线 致命一击 弱点感应 触发150",
    "驱魔之刃 对 重机枪手 100级 熔岩冲击 北风 斩铁 奋力一掷 投掷",
    "Skana 对 重机枪手 100级 钢铁凤凰 异况超量 急进猛突 创口溃烂 连击120",
    "瓦斯托 C系 80级 电90 毒90 磁力10 超宏 超宏5000",
    "布拉玛 低语者 120级 毒90 冰90 适应4 钢路",
    "绝路p 对 Eidolon Teralyst 100级 爆头",
]
for toks in CASES:
    try:
        w, spec, r, _ = run(toks)
    except Exception as exc:  # noqa: BLE001
        check(f"冒烟 {toks[:30]}", False, f"{type(exc).__name__}: {exc}")
        continue
    bad = []
    for k in ("health", "shield", "dps", "armor", "dr", "crit_exp"):
        v = r.get(k)
        if v is None:
            continue
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            bad.append(f"{k}={v}")
    if r.get("health", 0) < 0 or r.get("shield", 0) < 0:
        bad.append("负伤害")
    if r.get("dr") is not None and not (0 <= r["dr"] <= 0.9 + 1e-9):
        bad.append(f"DR越界={r['dr']}")
    if r.get("armor") is not None and not (0 <= r["armor"] <= 2700 + 1e-6):
        bad.append(f"护甲越界={r['armor']}")
    ss = r.get("steady") or {}
    if ss.get("dps_total") is not None and ss["dps_total"] < ss["dps_direct"] - 1e-6:
        bad.append("实战DPS < 直伤")
    check(f"冒烟 {toks[:34]}", not bad, "；".join(bad))

print()
print("⑧ 单调性：加成往上加，伤害不应下降")
_wS, _, _base, _ = run("Soma G系 100级")
prev = _base["health"]
for extra in ("膛线", "膛线 分裂膛室", "膛线 分裂膛室 地狱火"):
    _, _, rr, _ = run(f"Soma G系 100级 {extra}")
    check(f"配卡 {extra} 不低于裸武器", rr["health"] >= prev - 1e-9, f"{rr['health']} vs {prev}")
    prev = max(prev, rr["health"])
_, _, _rlow, _ = run("Soma G系 100级")
_, _, _rhigh, _ = run("Soma G系 200级")
check(
    "同配卡打更高级敌人：护甲更高 → 对血更低（或都顶上限时相等）",
    _rhigh["health"] <= _rlow["health"] + 1e-9,
    f"{_rhigh['health']} vs {_rlow['health']}",
)

print("⑨ 负基伤边界：持续射束、常规步枪、近战")
for name, attack in (("Amprex", ""), ("Braton Prime", ""), ("Skana", "重击 连击120")):
    w, spec, normal, alts = run(f"{name} 对 重机枪手 100级 普通 开火12秒 {attack}")
    check(
        f"{name} 随包卡标明内置估算",
        normal["dps"] > 0
        and any("内置估算" in line for line in reference.card_lines(w, spec, normal, alts)),
    )
    for percentage in (-100, -155):
        _, negative, result, _ = run(
            f"{name} 对 重机枪手 100级 普通 开火12秒 {attack} 基伤{percentage}"
        )
        check(
            f"{name} 基伤{percentage}% 的单发和 DPS 均为零",
            negative["base_dmg"] == percentage
            and result["dps"] == result["per_trigger_health"] == result["shield"] == 0
            and (result["dps_sustained"] or 0) == 0
            and ((result["steady"] or {}).get("dps_total") or 0) == 0,
        )

for _mod in ("Amalgam Furax Body Count", "Fortifying Fire", "Stinging Truth"):
    _record = dc.find_mod_exact(_mod)
    _spec, _ = dc.parse_args([_mod], validate_mods=False)
    check(
        f"{_mod} 可识别并保留等级，未声明伤害效果",
        _record in _spec["mods"] and bool(_record["levels"]) and not _record["numeric"],
    )
check("膛线仍按数值 MOD 加成", dc.find_mod_exact("Serration")["numeric"])

for name, puncture, slash in (
    ("AX-52", 40, 0),
    ("Gotva Prime", 25, 0),
    ("Higasa", 15.6, 10.4),
    ("EFV-5 Jupiter", 31, 23),
    ("EFV-8 Mars", 55, 0),
    ("Argo & Vel", 0, 240),
    ("Coda Caustacyst", 75, 70),
    ("Coda Pathocyst", 55, 65),
    ("Slaytra", 93.24, 166.5),
    ("TnDoppelgangerGrimoire", 7.5, 0),
):
    weapon = dc.find_weapon_exact(name)
    base = dict(weapon["damage"])
    spec, _ = dc.parse_args([])
    effective = reference.calculate(spec, weapon)["weapon_eff"]["damage"]
    check(
        f"{name} 默认开火的穿刺与切割",
        close(effective["puncture"], puncture)
        and close(effective["slash"], slash)
        and close(effective["total"], base["total"])
        and weapon["damage"] == base,
    )
weapon = dc.find_weapon_exact("AX-52")
for fresh in ({"puncture": 40, "slash": 0}, {"puncture": 10, "slash": 30}):
    check("已修正或重新平衡的面板保留原值", dc.panel_damage({**weapon, "damage": fresh}) is fresh)
check(
    "新增攻击段已有独立数据时保留输入",
    dc.panel_damage({**weapon, "attacks": [{"name": "Normal Attack"}]}) is weapon["damage"],
)
for name in ("魔典", "Grimoire"):
    weapon, _, result, _ = run(name)
    check(
        f"{name} 同名查询命中玩家魔典的电击主段",
        dc.find_weapon_exact(name) is weapon
        and weapon["uniqueName"].endswith("/TnGrimoire")
        and result["weapon_eff"]["damage"]["electricity"] == 100,
    )

for _tokens in ("病毒0 腐蚀0 磁力0", "viral0 corrosive0 magnetic0"):
    _, _, _zero, _ = run("Acrid G系 " + _tokens)
    check(
        "零层等于未施加状态 " + _tokens,
        (_zero["strip"], _zero["viral_mult"], _zero["mag_mult"]) == (0, 1, 1),
    )
for _tokens, _strip in (("", 0), ("火剥甲", 0.5), ("腐蚀10", 0.8), ("腐蚀10 火剥甲", 0.9)):
    _, _, _hit, _ = run(f"Acrid G系 病毒10 磁力10 {_tokens}")
    _ss = _hit["steady"]
    check(
        "稳态沿用目标指定层数 " + _tokens,
        close(_ss["strip"], _strip)
        and close(_ss["dr"], _hit["dr"])
        and _ss["viral_mult"] == _ss["mag_mult"] == 4.25,
    )
    check(
        "纯毒直击按同一护甲结算 " + _tokens,
        close(_ss["dps_direct"], _hit["dps"] * _hit["crit_exp"]),
    )
_, _, _heat, _ = run("Ignis G系 火剥甲")
check("已有火异常的目标只剥一次火甲", close(_heat["steady"]["strip"], 0.5))
_, _, _cor, _ = run("Synapse G系 腐蚀10")
check(
    "自身触发与指定腐蚀共用十层上限",
    _cor["steady"]["corrosive_stacks"] == 10 and close(_cor["steady"]["strip"], 0.8),
)


def _status_dps(element, armor):
    return reference.steady_state_dps(
        {element: 100}, 100, 1, {}, "Grineer", 1, 1, 0, 1, 1, 1, 1, {"_armor": armor}
    )["dots_detail"][element]


for _el, _ratio in (("blast", 0.1), ("slash", 1.0)):
    check(
        f"{_el} 异常按自身无视护甲标记结算",
        close(_status_dps(_el, 2700), _status_dps(_el, 0) * _ratio),
    )

print()
if FAILED:
    print(f"失败 {len(FAILED)} 项：{FAILED}")
    sys.exit(1)
print("全部通过 ✔")
