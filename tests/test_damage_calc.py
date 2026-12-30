# -*- coding: utf-8 -*-
"""伤害计算器 v1 离线测试：python3 tests/test_damage_calc.py

钉住的是公式本身（护甲缩放 / DR 上限 / 暴击期望 / 元素合成 / 派系倍率）
和解析器的基本行为——这些一旦悄悄变了，卡面上的数就全不可信了。
公式基准：U36 抗性重构后（2026-09-16 对英文 wiki 核对）。
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import damage_reference as reference  # noqa: E402
from core import damage_calc as dc  # noqa: E402

FAILED: list[str] = []


def _panel_row(lines: list[str]) -> str:
    """卡面「· 面板　基伤…｜暴击…｜射速…」行（2026-10-11 改版前是 lines[1] 的「　基伤…」缩进行）。"""
    return next(x for x in lines if x.startswith("· 面板"))


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


def close(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(a - b) <= tol


# ---------------------------------------------------------------------------
# 1) 护甲缩放（Enemy Level Scaling, U36）
# ---------------------------------------------------------------------------
check(
    "d<70 用 f1：level 50、基准甲 150",
    close(reference.armor_multiplier(50, 1), 1 + 0.005 * 49**1.75),
)
check(
    "d>80 用 f2：level 100、基准甲 150",
    close(reference.current_armor(100, 150), min(150 * (1 + 0.4 * 99**0.75), 2700)),
)
check(
    "护甲上限 2700（90% DR）",
    close(reference.current_armor(9999, 5000), 2700.0)
    and close(reference.damage_reduction(2700.0), 0.9),
)
check("护甲下限 200", close(reference.current_armor(1, 10), 200.0))
check(
    "70-80 区间在 f1/f2 之间（smoothstep）",
    min(1 + 0.005 * 75**1.75, 1 + 0.4 * 75**0.75)
    <= reference.armor_multiplier(76, 1)
    <= max(1 + 0.005 * 75**1.75, 1 + 0.4 * 75**0.75),
)

# ---------------------------------------------------------------------------
# 2) 暴击期望
# ---------------------------------------------------------------------------
# wiki「Critical Hit → Average Damage」：平均倍率 = 1 + 总暴率 × (总暴伤 − 1)
# ★ 这条对超过 100% 的多段暴击同样成立；旧实现写成 CM×CC 会高估（2026-09-16 修）
check(
    "CC<=100%：1+CC(CM-1)（wiki Paris 例 30%×2.0 → 1.3）",
    close(reference.crit_expectation(0.3, 2.0), 1.3),
)
check("CC=100%：等于 CM", close(reference.crit_expectation(1.0, 2.0), 2.0))
check("CC=200% 橙暴：×3（不是 CM×2=4）", close(reference.crit_expectation(2.0, 2.0), 3.0))
check("CC=250%：×3.5（橙暴全中 + 50% 概率超暴）", close(reference.crit_expectation(2.5, 2.0), 3.5))
check(
    "CC=238% × CM6.6：×14.328（绝路P + 关键延迟）",
    close(reference.crit_expectation(2.38, 6.6), 1 + 2.38 * 5.6, 1e-9),
)
check("CC=0 无暴击", close(reference.crit_expectation(0.0, 3.0), 1.0))

# 2024-10-21 骨葬 Prime 坚韧连结开关实拍 BV1BYyzYfEjJ 约 01:12。
# 模型算暴击档位的未舍入值。实拍整数为无连结 138/249/363、有连结 168/310/453。
_gotva = dc.find_weapon_exact("骨葬 Prime")
for _flat_arg, _expected_cm, _expected_tiers in (
    ([], 5.5, (137.5, 250.0, 362.5)),
    (["最终暴伤1.2"], 6.7, (167.5, 310.0, 452.5)),
    (["flatcrit1.2"], 6.7, (167.5, 310.0, 452.5)),
):
    _gotva_spec, _ = dc.parse_args(["弱点感应", "超宏", *_flat_arg])
    _gotva_hit = reference.calculate(_gotva_spec, _gotva)
    _gotva_cm = _gotva_hit["crit_cm"]
    _gotva_damage = _gotva_hit["overguard"]["damage"]
    _gotva_tiers = tuple(
        _gotva_damage * reference.crit_expectation(k, _gotva_cm) for k in (1, 2, 3)
    )
    check(
        f"骨葬 Prime {_flat_arg or '无连结'}：军械库暴伤与三档单弹直击",
        close(_gotva_cm, _expected_cm)
        and all(close(calc, expected) for calc, expected in zip(_gotva_tiers, _expected_tiers)),
        str(_gotva_tiers),
    )

# ---------------------------------------------------------------------------
# 3) 元素合成（HCET 顺序）
# ---------------------------------------------------------------------------
pools = dc.compose_elements({"electricity": 90, "toxin": 90})
check("电+毒 → 腐蚀180%", pools == {"corrosive": 180.0}, str(pools))
pools = dc.compose_elements({"heat": 60, "cold": 60, "toxin": 60})
check(
    "火冰毒 → 爆炸120 + 毒60",
    close(pools.get("blast", 0), 120.0) and close(pools.get("toxin", 0), 60.0),
    str(pools),
)
pools = dc.compose_elements({"heat": 60})
check("单火不合成", pools == {"heat": 60.0}, str(pools))

# ---------------------------------------------------------------------------
# 4) 派系倍率表（U36 后按派系 ±50%）
# ---------------------------------------------------------------------------
table = dc._load()["fac_table"]
check("冲击 对 G系 ×1.5", table.get("impact", {}).get("Grineer") == 1.5)
check("腐蚀 对 G系 ×1.5", table.get("corrosive", {}).get("Grineer") == 1.5)
check("磁力 对 C系 ×1.5", table.get("magnetic", {}).get("Corpus") == 1.5)
check("病毒 对 奥罗金 ×1.5", table.get("viral", {}).get("Orokin") == 1.5)
check("无弱点的组合默认 ×1", table.get("impact", {}).get("Corpus", 1.0) == 1.0)
check("表覆盖 13+ 伤害类型", len([k for k in table if k != "_meta"]) >= 13, str(sorted(table)))

# ---------------------------------------------------------------------------
# 5) 武器查询
# ---------------------------------------------------------------------------
w, _ = dc.find_weapon("布拉玛")
check(
    "中文名子串命中：布拉玛 → 赤毒布拉玛",
    bool(w) and "布拉玛" in (w.get("zh") or ""),
    str(w and w.get("zh")),
)
w2, _ = dc.find_weapon("kuva bramma")
check("英文名命中", bool(w2) and w2.get("name") == "Kuva Bramma")
w3, _ = dc.find_weapon("不存在的武器xyz")
check("查不到返回 None", w3 is None)

# ---------------------------------------------------------------------------
# 6) 解析器
# ---------------------------------------------------------------------------
spec, name = dc.parse_args(
    ["赤毒", "布拉玛", "G系", "100级", "爆头", "基伤165", "多重90", "电90", "毒60", "基甲300"]
)
check("等级解析", spec["level"] == 100)
check("派系解析", spec["faction"] == "Grineer")
check("爆头解析", spec["headshot"] is True)
check("基伤解析", spec["base_dmg"] == 165.0)
check("多重解析", spec["multishot"] == 90.0)
check(
    "元素解析（电90 毒60）",
    spec["singles"] == {"electricity": 90.0, "toxin": 60.0},
    str(spec["singles"]),
)
check("基甲覆盖", spec["base_armor"] == 300.0)
check("武器名 token 保持完整（赤毒 布拉玛）", " ".join(name) == "赤毒 布拉玛", str(name))

spec2, name2 = dc.parse_args(["基础形态", "Soma", "C系", "60级", "派系30"])
check("独立数字参数（派系 30）", spec2["faction_dmg"] == 30.0, str(spec2))
check("C系解析", spec2["faction"] == "Corpus")

# 标准靶默认与两个独立防御开关
_default, _tokens = dc.parse_args(["Soma"])
_soma = dc.find_weapon_exact("Soma")
_default_hit = reference.calculate(_default, _soma)
check(
    "无靶标参数时用 170 级钢路百夫长、躯干 30 秒、去超宏和原生无盾",
    _tokens == ["Soma"]
    and _default["enemy"]["name"] == "Thrax Centurion"
    and _default["level"] == 170
    and _default["steel_path"] is True
    and _default["headshot"] is False
    and _default["fire_seconds"] == 30
    and _default_hit["overguard"] is None
    and _default_hit["shield_hp"] == 0,
)
check(
    "标准靶扎里曼只吃虚空易伤，普通派系卡不生效",
    _default_hit["fac_weak"] == ["void"]
    and not _default_hit["fac_resist"]
    and reference.calculate(dc.parse_args(["Soma", "灭亡 Grineer", "灭亡 Corpus"])[0], _soma)[
        "health"
    ]
    == _default_hit["health"],
)
for _alias in ("三靶", "标准靶", "百夫长", "benchmark"):
    _preset, _ = dc.parse_args([_alias])
    check(f"{_alias} 预设显式去盾", _preset["shield_mode"] == "off" and _preset["level"] == 170)
for _alias in ("百夫长9999", "9999靶", "9999百夫长", "sp9999"):
    _rank, _ = dc.parse_args([_alias])
    check(
        f"{_alias} 预设 9999 级、带超宏、爆头瞄准、180 秒",
        _rank["level"] == 9999
        and _rank["headshot"] is True
        and _rank["steel_path"] is True
        and _rank["fire_seconds"] == 180
        and _rank["overguard_mode"] == "on"
        and _rank["shield_mode"] == "off"
        and _rank["combat_options"]["weaponAiming"] is True,
    )
_og, _ = dc.parse_args(["百夫长9999"])
_og_hit = reference.calculate(_og, _soma)
_og_normal = reference.calculate({**_og, "steel_path": False}, _soma)
check(
    "9999 级超宏按绝对等级缩放，不吃钢路倍率，计入破超宏发数",
    close(_og_hit["overguard"]["pool"], 15 * (1 + 260 * 9998**0.9))
    and _og_hit["overguard"] == _og_normal["overguard"]
    and any("发打穿" in line for line in reference.card_lines(_soma, _og, _og_hit)),
)
_og_body = reference.calculate({**_og, "headshot": False}, _soma)
check(
    "排行榜爆头计入稳态直伤和破超宏段的命中期望",
    _og_hit["steady"]["dps_direct"] > _og_body["steady"]["dps_direct"]
    and _og_hit["overguard"]["crit"] > _og_body["overguard"]["crit"]
    and _og_hit["shots"] < _og_body["shots"],
)
_shielded, _ = dc.parse_args(["百夫长9999", "有盾", "去超宏", "普通", "170级", "躯干"])
_shielded_hit = reference.calculate(_shielded, _soma)
check(
    "百夫长模拟盾以 3600 按标准曲线缩放，和超宏开关独立",
    _shielded_hit["overguard"] is None
    and _shielded_hit["shield_override"] == 3600
    and close(_shielded_hit["shield_hp"], 3600 * (1 + 1.6 * 169**0.75))
    and reference.calculate({**_shielded, "steel_path": True}, _soma)["shield_hp"]
    == _shielded_hit["shield_hp"] * 2.5
    and _shielded_hit["shield_shots"] > 0
    and any("模拟有盾" in line for line in reference.card_lines(_soma, _shielded, _shielded_hit)),
)
_crew, _ = dc.parse_args(["对", "船员", "有盾", "带超宏"])
_noshield, _ = dc.parse_args(["对", "船员", "无盾"])
_crew_hit = reference.calculate(_crew, _soma)
check(
    "船员有盾保留原生值，去盾清池，无原生超宏只显示该段伤害",
    _crew_hit["shield_hp"] > 0
    and _crew_hit["shield_override"] is None
    and _crew_hit["overguard"]["pool"] is None
    and reference.calculate(_noshield, _soma)["shield_hp"] == 0,
)
_select, _name = dc.parse_args(["Soma", "对", "凶魂百夫长", "9999级", "普通"])
_corpus, _ = dc.parse_args(["C系", "120级"])
check(
    "显式敌人或派系保留，普通 9999 级不自动启用排行榜预设",
    _name == ["Soma"]
    and _select["enemy"]["name"] == "Thrax Centurion"
    and _select["level"] == 9999
    and not _select["steel_path"]
    and not _select["headshot"]
    and _select["overguard_mode"] == "off"
    and _corpus["enemy"] is None
    and _corpus["faction"] == "Corpus"
    and _corpus["level"] == 120,
)

# ---------------------------------------------------------------------------
# 7) 端到端：Soma 打 G系 30 级（基准甲 100）
# ---------------------------------------------------------------------------
w4, _ = dc.find_weapon("Soma")
spec3, _ = dc.parse_args(["基础形态", "G系", "30级"])
res = reference.calculate(spec3, w4)
# 30 级（d=29<70）：甲 = 默认基准甲150 ×(1+0.005×29^1.75)，再夹到 [200,2700]
ar_expect = min(max(150 * (1 + 0.005 * 29**1.75), 200.0), 2700.0)
check("端到端护甲值", close(res["armor"], ar_expect, 1e-4), f"{res['armor']} vs {ar_expect}")
check("打血 < 打盾（有甲）", res["health"] < res["shield"])
check("打盾剔除毒素", close(res["per_type_shield"].get("toxin", 0.0), 0.0))
# 基伤不加成时：血量总伤 = 面板总伤 ×(1-DR)×(各类型派系倍率)
raw_total = w4["damage"]["total"]
# 2026-10-10：伤害先量化（各类型取整到 总伤/32 的整数倍，wiki Damage/Calculation
# §Quantization）—— Soma 12 = 1.2/6/4.8 ⇒ 刻度 0.375：3.2→3、16→16、12.8→13 单位
# ⇒ 1.125 / 6 / 4.875（原式直接用 1.2 / 6 / 4.8）
_q = dc.quantize_damage({"impact": 1.2, "slash": 6.0, "puncture": 4.8}, raw_total)
check(
    "Soma 量化分量 = 1.125 / 6 / 4.875",
    close(_q["impact"], 1.125) and close(_q["slash"], 6.0) and close(_q["puncture"], 4.875),
    str(_q),
)
_half_step_below = math.nextafter(2.5, -math.inf)
_q_boundary = dc.quantize_damage(
    {
        "impact": _half_step_below,
        "puncture": math.nextafter(_half_step_below, -math.inf),
        "slash": -_half_step_below,
        "heat": 2.5,
        "cold": math.nextafter(2.5, math.inf),
        "electricity": 0.49,
    },
    32.0,
)
check(
    "半步允许一个浮点间隔，更低的值向下取整，零项省略",
    _q_boundary == {"impact": 3.0, "puncture": 2.0, "slash": -3.0, "heat": 3.0, "cold": 3.0},
    str(_q_boundary),
)

# 2026-09-05 赤毒·鳄神配置。+60% 电击是显式复算输入，首发值按公式验算。
_sobek_tie, _sobek_unknown = dc.parse_args(
    [
        "赤毒电60",
        "抵近射击Prime",
        "充电弹头Prime",
        "电冲弹药",
        "电60",
        "185级",
        "钢路",
        "堕落重型机枪手",
    ]
)
_sobek_tie_hit = reference.calculate(_sobek_tie, dc.find_weapon_exact("Kuva Sobek"))
check(
    "赤毒·鳄神 2.5 步的穿刺、切割进到 3 步，对 185 级堕落重型机枪手白字 128.041375",
    not _sobek_unknown
    and close(_sobek_tie_hit["health"], 128.041375)
    and close(_sobek_tie_hit["per_type_health"]["puncture"], 4.591125)
    and close(_sobek_tie_hit["per_type_health"]["slash"], 3.06075),
    str(_sobek_tie_hit["per_type_health"]),
)

mult_expect = (_q["impact"] * 1.5 + _q["slash"] * 1.0 + _q["puncture"] * 1.0) / raw_total
check(
    "端到端：打血 = Σ量化后类型×(1-DR)",
    close(res["health"], raw_total * (1 - res["dr"]) * mult_expect, 1e-4),
    f"{res['health']} vs {raw_total * (1 - res['dr']) * mult_expect}",
)
check("DPS 为正", res["dps"] > 0)

# 加基伤后总伤按比例放大
spec4, _ = dc.parse_args(["基础形态", "G系", "30级", "基伤100"])
res2 = reference.calculate(spec4, w4)
check(
    "基伤+100% → 打血翻倍（元素未合成时）",
    close(res2["health"], res["health"] * 2, 1e-4),
    f"{res2['health']} vs {res['health'] * 2}",
)

# ---------------------------------------------------------------------------
# 8) v1.1：异常状态（玩家反馈「不同元素算出来一个数」）
# ---------------------------------------------------------------------------
# 病毒：对血 +100%（1 层）→ +325%（10 层）
spec_v1, _ = dc.parse_args(["基础形态", "G系", "30级", "病毒1"])
spec_v10, _ = dc.parse_args(["基础形态", "G系", "30级", "病毒10"])
check(
    "病毒1层 → 对血 ×2", close(reference.calculate(spec_v1, w4)["health"], res["health"] * 2, 1e-4)
)
check(
    "病毒10层 → 对血 ×4.25",
    close(reference.calculate(spec_v10, w4)["health"], res["health"] * 4.25, 1e-4),
)
check("病毒不影响对盾", close(reference.calculate(spec_v10, w4)["shield"], res["shield"], 1e-4))
check("病毒层数上限 10", dc.parse_args(["病毒99"])[0]["viral"] == 10)

# 磁力：对盾/超宏 ×(1+100%+25%×(N-1))
spec_m10, _ = dc.parse_args(["基础形态", "G系", "30级", "磁力10"])
check(
    "磁力10层 → 对盾 ×4.25",
    close(reference.calculate(spec_m10, w4)["shield"], res["shield"] * 4.25, 1e-4),
)

# 腐蚀剥甲：10 层 −80% → 护甲降到 20%，DR 随之下降；毒 DoT 走血量
spec_c10, _ = dc.parse_args(["基础形态", "G系", "30级", "腐蚀10"])
rc = reference.calculate(spec_c10, w4)
check(
    "腐蚀10层剥甲 80%",
    close(rc["strip"], 0.80, 1e-9) and close(rc["armor_eff"], rc["armor"] * 0.2, 1e-9),
    f"{rc['armor_eff']} vs {rc['armor'] * 0.2}",
)
check("剥甲后伤害更高", rc["health"] > res["health"])
spec_hs, _ = dc.parse_args(["基础形态", "G系", "30级", "火剥甲"])
check("火剥甲 −50%", close(reference.calculate(spec_hs, w4)["strip"], 0.5, 1e-9))

# DoT（v1.5 起口径）：每秒 = ratio × MOD后基伤 × 派系MOD² × 类型弱点
#              × 状态伤害加成 × 暴击期望（× 爆头倍率，指定爆头时）
# 切割 35%/s 且**无视护甲**；电击 50%/s 吃护甲减免
spec_slash, _ = dc.parse_args(["基础形态", "G系", "30级"])
r_slash = reference.calculate(spec_slash, w4)
base_after = w4["damage"]["total"] * 1.0
# DoT 累加器起点为 1（wfsim 实测 M58）：(基伤+1)×系数
_exp_bleed = (base_after + 1.0) * 0.35 * 6 * r_slash["crit_exp"]
check(
    "切割 DoT = 0.35×(基伤+1)×6×暴击期望（无视护甲）",
    close(r_slash["dots"].get("slash", 0.0), _exp_bleed, 1e-4),
    f"{r_slash['dots'].get('slash')} vs {_exp_bleed}",
)

spec_ele, _ = dc.parse_args(["基础形态", "G系", "30级", "电90"])
re_ele = reference.calculate(spec_ele, w4)
# 2026-10-09 B1：电 / 火 / 毒 DoT 再乘本元素 MOD 括号（wfsim procs.rs elem_bracket）⇒ 电90 ×1.9
_exp_ele = (base_after + 1.0) * 0.5 * 6 * re_ele["crit_exp"] * (1 - re_ele["dr"]) * 1.9
check(
    "电击 DoT = 0.5×(基伤+1)×6×暴击期望×(1-DR)×(1+电MOD 90%)",
    close(re_ele["dots"].get("electricity", 0.0), _exp_ele, 1e-4),
    f"{re_ele['dots'].get('electricity')} vs {_exp_ele}",
)

# 状态伤害 MOD 只影响 DoT，不动直伤（wiki 的 Bleed per tick 公式里那一项）
spec_sd, _ = dc.parse_args(["基础形态", "G系", "30级"])
spec_sd["status_dmg"] = 100.0
r_sd = reference.calculate(spec_sd, w4)
check("状态伤害 +100% → DoT 翻倍", close(r_sd["dots"].get("slash", 0.0), _exp_bleed * 2, 1e-4))
check("状态伤害不影响直伤", close(r_sd["health"], r_slash["health"], 1e-9))


# 派系弱点提示：G系 弱 冲击/腐蚀
spec_g, _ = dc.parse_args(["基础形态", "G系", "30级"])
rg = reference.calculate(spec_g, w4)
check(
    "G系弱点含冲击/腐蚀",
    "impact" in rg["fac_weak"] and "corrosive" in rg["fac_weak"],
    str(rg["fac_weak"]),
)
check("本配卡吃到加成的类型被列出", rg["hit_weak"] == ["impact"], str(rg["hit_weak"]))

# 关键回归：火/冰/电三种单元素在 G系 上数值应当**相同**（都不在弱点里），
# 而腐蚀/冲击不同 —— 这正是「不是 bug，是 U36 后只有派系弱点」的证据
_g = dc.parse_args(["基础形态", "G系", "30级"])[0]
vals = {}
for tok in ("火90", "冰90", "电90", "毒90"):
    s, _ = dc.parse_args(["基础形态", "G系", "30级", tok])
    vals[tok] = round(reference.calculate(s, w4)["health"], 3)
check("火/冰/电 在 G系 同值（均非弱点）", len(set(vals.values())) == 1, str(vals))
s_cor, _ = dc.parse_args(["基础形态", "G系", "30级", "电90", "毒90"])
check(
    "腐蚀(电+毒) 比 单电 高（弱点 ×1.5）", reference.calculate(s_cor, w4)["health"] > vals["电90"]
)


# ---------------------------------------------------------------------------
# 9) v1.2：敌人基准数值（极镜数据）+ MOD 名输入 + 击杀发数
# ---------------------------------------------------------------------------
_l = dc.find_enemy("重型机枪手")
check(
    "敌人精确匹配：重型机枪手",
    bool(_l) and _l["base_armor"] == 500 and _l["base_health"] == 300 and _l["base_level"] == 8,
    str(_l),
)
check(
    "敌人模糊匹配：重机枪手 → 重型机枪手",
    (dc.find_enemy("重机枪手") or {}).get("zh") == "重型机枪手",
)
check("敌人英文名：Lancer", (dc.find_enemy("Lancer") or {}).get("zh") == "枪兵")
check("不知道的敌人返回 None", dc.find_enemy("米老鼠") is None)

check(
    "Grineer 血量缩放 f1",
    close(reference.health_multiplier("Grineer", 50, 1), 1 + 0.015 * 49**2.12),
)
check(
    "Corpus 血量缩放 f1", close(reference.health_multiplier("Corpus", 50, 1), 1 + 0.015 * 49**2.12)
)
check(
    "Infested 血量缩放 f1（系数 0.0225）",
    close(reference.health_multiplier("Infested", 50, 1), 1 + 0.0225 * 49**2.12),
)
check(
    "Corpus 护盾缩放 f1", close(reference.shield_multiplier("Corpus", 50, 1), 1 + 0.02 * 49**1.76)
)
check(
    "基准等级参与计算（重型机枪手基准 8 级）",
    close(reference.health_multiplier("Grineer", 50, 8), 1 + 0.015 * 42**2.12),
)

spec_e, wt_e = dc.parse_args(["基础形态", "Soma", "对", "重型机枪手", "60级", "普通", "开火12秒"])
check("敌人参数被识别", (spec_e["enemy"] or {}).get("zh") == "重型机枪手")
check("「对」被当介词丢掉", wt_e == ["Soma"], str(wt_e))
check("给了敌人就不再吃默认甲", spec_e["base_armor"] is None)
w_soma, _ = dc.find_weapon("Soma")
r_e = reference.calculate(spec_e, w_soma)
check(
    "敌人护甲用真实基准值（500）",
    close(r_e["armor"], min(max(500 * reference.armor_multiplier(60, 8), 200), 2700), 1e-6),
    f"{r_e['armor']}",
)
check("敌人派系取自表（Grineer）", r_e["faction"] == "Grineer")
check(
    "血量按敌人基准值+基准等级缩放",
    close(r_e["hp"], 300 * reference.health_multiplier("Grineer", 60, 8), 1e-6),
    f"{r_e['hp']}",
)
check(
    "击杀发数 = 血段（向上取整，含暴击期望）",
    r_e["shots"] == math.ceil(r_e["hp"] / (r_e["health"] * r_e["crit_exp"])),
    f"{r_e['shots']}",
)
spec_c, _ = dc.parse_args(["基础形态", "Soma", "船员", "60级", "普通", "开火12秒"])
r_c = reference.calculate(spec_c, w_soma)
check("船员无护甲 → DR 0", r_c["dr"] == 0)
check(
    "护盾段被计入击杀发数", r_c["shots"] > math.ceil(r_c["hp"] / (r_c["health"] * r_c["crit_exp"]))
)

check("膛线 = 基伤 +165%", (dc.resolve_mod("膛线") or {}).get("effects") == {"base_dmg": 165.0})
check(
    "分裂膛室 = 多重 +90%", (dc.resolve_mod("分裂膛室") or {}).get("effects") == {"multishot": 90.0}
)
check(
    "地狱火 = 火 +90%",
    (dc.resolve_mod("地狱火") or {}).get("effects", {}).get("elements") == {"heat": 90.0},
)
check(
    "灭亡 Grineer = 派系 ×1.3",
    (dc.resolve_mod("灭亡Grineer") or {}).get("effects", {}).get("faction_mul") == 1.3,
)
check("武器名不会被误当 MOD", dc.resolve_mod("布拉玛") is None)

spec_m, wt_m = dc.parse_args(["基础形态", "Soma", "G系", "30级", "膛线", "分裂膛室"])
check("MOD 名不污染武器名", wt_m == ["Soma"], str(wt_m))
check(
    "MOD 折算出预期值",
    spec_m["base_dmg"] == 165.0 and spec_m["multishot"] == 90.0,
    f"{spec_m['base_dmg']} / {spec_m['multishot']}",
)
spec_h, _ = dc.parse_args(["基础形态", "Soma", "G系", "30级", "基伤165", "多重90"])
r_mod = reference.calculate(spec_m, w_soma)
r_hand = reference.calculate(spec_h, w_soma)
check(
    "MOD 名 ≡ 手写百分比（数值完全一致）",
    close(r_mod["health"], r_hand["health"], 1e-9) and close(r_mod["dps"], r_hand["dps"], 1e-9),
    f"{r_mod['health']} vs {r_hand['health']}",
)
check(
    "MOD 记录被保留（卡面要显示乘区）", [m.get("zh") for m in r_mod["mods"]] == ["膛线", "分裂膛室"]
)

spec_sp, _ = dc.parse_args(["基础形态", "Soma", "船员", "60级", "钢路", "开火12秒"])
r_sp = reference.calculate(spec_sp, w_soma)
# 2026-10-16：wiki《The Steel Path》Enemy Health / Shield 250%（原先按 ×2 算错）
check("钢路血量 ×2.5", close(r_sp["hp"], r_c["hp"] * 2.5, 1e-6))
check("钢路护盾 ×2.5", close(r_sp["shield_hp"], r_c["shield_hp"] * 2.5, 1e-6))

# ★ 2026-10-16（wfsim 引擎对照）：Arbucep 一次扣扳机齐射 6 枚火箭、耗 6 发（wiki Codex + wfsim M112）
w_arb, _ = dc.find_weapon("Arbucep")
spec_arb, _ = dc.parse_args(["Arbucep"])
r_arb = reference.calculate(spec_arb, w_arb)
_cyc = (36 / 6) / r_arb["fire_rate_eff"]  # 一个弹匣 6 次齐射
check("Arbucep 每次扣扳机耗 6 发", r_arb["ammo_cost"] == 6, str(r_arb.get("ammo_cost")))
check(
    "★ Arbucep 持续 DPS 按弹匣 4 s + 装填算（原先按 24 s，高估约 38%）",
    close(r_arb["dps_sustained"] / r_arb["dps"], _cyc / (_cyc + r_arb["reload"]), 1e-3),
    f"{r_arb['dps_sustained'] / r_arb['dps']:.3f} vs {_cyc / (_cyc + r_arb['reload']):.3f}",
)

# ★ 2026-10-16：分裂飞行卡面「(Non-AOE Bows)」—— 装到 Lenz（范围弓）上整卡不计入并说明
w_lenz, _ = dc.find_weapon("Lenz")
spec_l0, _ = dc.parse_args(["Lenz"])
spec_l1, _ = dc.parse_args(["Lenz", "分裂飞行", "满层"])
r_l0, r_l1 = reference.calculate(spec_l0, w_lenz), reference.calculate(spec_l1, w_lenz)
check(
    "★ 分裂飞行不适用于 Lenz：多重不变且注明原因",
    close(r_l0["multishot_total"], r_l1["multishot_total"], 1e-9)
    and any("不适用" in str(n) for n in (spec_l1.get("notes") or [])),
    str(spec_l1.get("notes")),
)
w_cer, _ = dc.find_weapon("Cernos Prime")
spec_c1, _ = dc.parse_args(["Cernos Prime", "分裂飞行", "满层"])
check(
    "分裂飞行在普通弓（Cernos Prime）上照常生效",
    not any("不适用" in str(n) for n in (spec_c1.get("notes") or [])),
    str(spec_c1.get("notes")),
)


# ---------------------------------------------------------------------------
# 10) v1.3：整串配卡粘贴（未识别词不污染武器名）+ 物理MOD + 爆头倍率 + 射速
# ---------------------------------------------------------------------------
# 维护者 2026-09-16 实测报「显示不出来」的那条指令：锁定目标当时不在名表里，
# 于是混进武器名 → 武器查不到 → 无输出。这条必须钉死。
FULL_BUILD = (
    "绝路p 半自动步枪炮轰 镀层分裂膛室 暴风使者 地狱火 关键延迟 弱点感应 锁定目标 膛线"
).split()
spec_fb, name_fb = dc.parse_args(FULL_BUILD)
check("整串配卡：武器名干净（只剩绝路p）", name_fb == ["绝路p"], str(name_fb))
check("整串配卡：没有未识别词", spec_fb["unknown"] == [], str(spec_fb["unknown"]))
check(
    "整串配卡：8 张卡全部认出",
    len(spec_fb["mods"]) == 8,
    str([m.get("zh") for m in spec_fb["mods"]]),
)
check("锁定目标 = 爆头倍率 +60%", spec_fb["headshot_bonus"] == 60.0)
check("火炮弹幕 → 射速不可修改标记", spec_fb["no_fire_rate_mod"] is True)
check(
    "Cannonade 的使用限制被带出",
    any("射速不可修改" in n or "Fire Rate cannot be modified" in n for n in spec_fb["notes"]),
    str(spec_fb["notes"]),
)
w_rp, _ = dc.find_weapon("绝路p")
check("绝路p 能查到绝路 Prime", (w_rp or {}).get("name") == "Rubico Prime")
res_fb = reference.calculate(spec_fb, w_rp)
check("整串配卡能算出结果", res_fb.get("ok") is True)
# Cannonade：射速回到默认值（wiki 明确「连负面效果都忽略」）
check(
    "Cannonade 在场 → 射速 = 武器默认（忽略关键延迟 −20%）",
    close(res_fb["fire_rate"], w_rp["fireRate"], 1e-6),
    f"{res_fb['fire_rate']} vs {w_rp['fireRate']}",
)
# 2026-10-10 爆头口径批：加成放大整个部位倍率（wiki Enemy_Body_Parts 15.9375x 例 / wfsim pellet.rs:561）
check("爆头倍率 3.0 ×(1+60%) → 4.8", close(res_fb["head_mult"], 3.0 * 1.6))
spec_nc, _ = dc.parse_args(["绝路p", "关键延迟"])
res_nc = reference.calculate(spec_nc, w_rp)
check(
    "无 Cannonade → 关键延迟 −20% 射速生效",
    close(res_nc["fire_rate"], w_rp["fireRate"] * 0.8, 1e-6),
    f"{res_nc['fire_rate']}",
)
check("不配 Cannonade 时爆头仍是人形 3.0", close(res_nc["head_mult"], 3.0))

# 完全没进名表的词：不能毁掉整条指令，要单独报出来
spec_u, name_u = dc.parse_args(["绝路p", "假装这是张卡"])
check("未识别词不影响武器名", name_u == ["绝路p"], str(name_u))
check("未识别词被单独记录", spec_u["unknown"] == ["假装这是张卡"], str(spec_u["unknown"]))
res_u = reference.calculate(spec_u, w_rp)
check("有未识别词也照常出结果", res_u.get("ok") is True)
check(
    "卡面写明未识别项",
    any(
        "未识别" in ln and "假装这是张卡" in ln for ln in reference.card_lines(w_rp, spec_u, res_u)
    ),
)

# 武器本身在库里不存在：返回 ok=False（而不是抛异常）
res_bad = reference.calculate(spec_u, None)
check("武器为 None → ok=False 且带错误文案", res_bad.get("ok") is False and res_bad.get("error"))
check("武器为 None 时卡面不抛异常且非空", len(reference.card_lines(None, spec_u, res_bad)) >= 2)

# 物理 MOD：只加同类型基础值（wiki Damage「Physical Damage」）
w_br, _ = dc.find_weapon("布拉玛")  # Kuva Bramma：纯冲击，切割基础 0
check("样例武器 布拉玛 没有切割基础", w_br["damage"]["slash"] == 0)
spec_ph, _ = dc.parse_args(["布拉玛", "G系", "100级", "切90"])
res_ph = reference.calculate(spec_ph, w_br)
check("缺该类型基础的武器：切割MOD 不产生切割项", not res_ph["per_type_health"].get("slash"))
check("但其它的项不为 0（说明整体没算崩）", res_ph["health"] > 0)
# 有切割基础的武器（绝路 Prime，切割 28.05）→ 只放大那一项
w_rp2, _ = dc.find_weapon("绝路p")
spec_rp, _ = dc.parse_args(["绝路p", "切90"])
res_rp = reference.calculate(spec_rp, w_rp2)
plain = reference.calculate(dc.parse_args(["绝路p"])[0], w_rp2)
ratio = res_rp["per_type_health"]["slash"] / plain["per_type_health"]["slash"]
# 2026-10-10 加量化后：比值 = 量化(9.3×1.9) / 量化(9.3)（刻度 187/32：3 单位 / 2 单位 = 1.5；
# 量化前恰为 1.9）。若错吃总基伤（9.3+90%×187）会是 30/2 = 15，仍能区分
_sl = float(w_rp2["damage"]["slash"])
_tot = float(w_rp2["damage"]["total"])
_r_exp = (
    dc.quantize_damage({"slash": _sl * 1.9}, _tot)["slash"]
    / dc.quantize_damage({"slash": _sl}, _tot)["slash"]
)
check(
    "切割MOD 让切割项 ×1.9（只吃同类型基础值；量化后 = 1.5）",
    close(ratio, _r_exp, 1e-6) and close(_r_exp, 1.5),
    f"{ratio} vs {_r_exp}",
)
check(
    "切割MOD 不动冲击项",
    close(res_rp["per_type_health"]["impact"], plain["per_type_health"]["impact"], 1e-9),
)
w_phy0 = {
    "damage": {"total": 100.0, "impact": 100.0, "slash": 0.0},
    "criticalChance": 0.0,
    "criticalMultiplier": 1.0,
    "fireRate": 1.0,
}
spec_p0, _ = dc.parse_args(["G系", "切90"])
res_p0 = reference.calculate(spec_p0, w_phy0)
check(
    "没有切割基础的武器：切割MOD 无效",
    "slash" not in res_p0["per_type_health"]
    or close(res_p0["per_type_health"].get("slash", 0.0), 0.0),
)
spec_p1, _ = dc.parse_args(["G系", "切90"])
w_phy1 = {
    "damage": {"total": 100.0, "impact": 50.0, "slash": 50.0},
    "criticalChance": 0.0,
    "criticalMultiplier": 1.0,
    "fireRate": 1.0,
}
res_p1 = reference.calculate(spec_p1, w_phy1)
check(
    # 2026-10-10 加量化：95 再取整到 100/32 的整数倍 = 30 单位 = 93.75（错算的 140 → 140.625）
    "切割基础 50 + 90% → 95（量化后 93.75；不是 50+90%×100=140）",
    close(res_p1["per_type_health"]["slash"] / (1 - res_p1["dr"]), 93.75, 1e-6),
    str(res_p1["per_type_health"]),
)


# ---------------------------------------------------------------------------
# 11) v1.4：每次扳机 / DPS 必须体现暴击（维护者 2026-09-16 实测反馈）
#     「去掉关键延迟，单次扳机还是一样」⇒ 卡面要给「含暴击」口径
# ---------------------------------------------------------------------------
_sA, _nA = dc.parse_args(
    "绝路p 半自动步枪炮轰 镀层分裂膛室 暴风使者 地狱火 弱点感应 锁定目标 膛线".split()
)
_sB, _nB = dc.parse_args(
    "绝路p 半自动步枪炮轰 镀层分裂膛室 暴风使者 地狱火 关键延迟 弱点感应 锁定目标 膛线".split()
)
_wR, _ = dc.find_weapon("绝路p")
_rA = reference.calculate(_sA, _wR)
_rB = reference.calculate(_sB, _wR)
check("两套卡的无暴击单发相同（暴率不影响白字）", close(_rA["health"], _rB["health"]))
check("无暴击的每次扳机也相同", close(_rA["per_trigger_health"], _rB["per_trigger_health"]))
check(
    "含暴击的每次扳机必须不同（关键延迟 +200% 暴率）",
    _rA["per_trigger_health"] * _rA["crit_exp"] < _rB["per_trigger_health"] * _rB["crit_exp"],
)
_linesA = reference.card_lines(_wR, _sA, _rA)
_linesB = reference.card_lines(_wR, _sB, _rB)
# 2026-10-11 卡片改版：「◆ DPS 爆发/持续」→ 卡首 KV「◆ 爆发 DPS / ◆ 持续 DPS」
_dpsA = [ln for ln in _linesA if ln.startswith("◆ 爆发 DPS")]
_dpsB = [ln for ln in _linesB if ln.startswith("◆ 爆发 DPS")]
check(
    "DPS 爆发行同时给出「含暴击」与「无暴击」",
    _dpsA and "含暴击" in _dpsA[0] and "无暴击" in _dpsA[0],
    str(_dpsA),
)
check(
    "DPS 持续行给出弹匣+装填循环",
    any(ln.startswith("◆ 持续 DPS") and "装填" in ln for ln in _linesA),
    str([ln for ln in _linesA if "DPS" in ln]),
)
check(
    "两套卡的含暴击 DPS 确实不同", _dpsA and _dpsB and _dpsA[0] != _dpsB[0], f"{_dpsA} vs {_dpsB}"
)
check(
    "每次扳机 / 单发（对血行已并入时）也带「含暴击」",
    any(ln.startswith(("· 每次扳机", "· 单发", "· 对血")) and "含暴击" in ln for ln in _linesA),
)
check("对血行标注「无暴击」", any(ln.startswith("· 对血") and "无暴击" in ln for ln in _linesA))


# ---------------------------------------------------------------------------
# 12) v1.6：连击 / 异常覆盖率 / 超宏 / 适应 —— 断言直接锚定 wiki 原文数值
# ---------------------------------------------------------------------------
# wiki《Melee Combo》表：层数 T 需要 (T−1)×20 连击；重击吃满倍率，普通近战吃 1/4 那列
for _hits, _h, _n in (
    (0, 1.0, 1.0),
    (19, 1.0, 1.0),
    (20, 2.0, 1.25),
    (40, 3.0, 1.5),
    (100, 6.0, 2.25),
    (220, 12.0, 3.75),
    (999, 12.0, 3.75),
):
    _hm, _nm = dc.combo_multiplier(_hits)
    check(
        f"连击 {_hits} → 重击 ×{_h}/普通 ×{_n}",
        close(_hm, _h) and close(_nm, _n),
        f"得到 {_hm}/{_nm}",
    )
check(
    "Venka Prime 240 连击 → ×13（wik i 表第 13 层）",
    close(dc.combo_multiplier(240, venka=True)[0], 13.0),
)

# 连击影响：同一把近战，120 连击的重击是 0 连击的 7 倍
_sA, _ = dc.parse_args(["Skana", "G系", "100级", "重击"])
_sB, _ = dc.parse_args(["Skana", "G系", "100级", "重击", "连击120"])
_wS, _ = dc.find_weapon("Skana")
_hA = reference.calculate(_sA, _wS)["heavy"]
_hB = reference.calculate(_sB, _wS)["heavy"]
check(
    "Skana 120 连击重击 = 0 连击 ×7",
    close(_hB["health"], _hA["health"] * 7.0, 1e-6),
    f"{_hB['health']} vs {_hA['health'] * 7}",
)
check("重击基础伤害取武器的 heavyAttackDamage", close(_hB["base"], _wS["heavyAttackDamage"]))
_wGun, _ = dc.find_weapon("Soma")
check("非近战不给重击数据（步枪）", reference.calculate(_sB, _wGun)["heavy"] is None)

# 异常层数上限与倍率（wiki《Status Effect》主表）
_sV, _ = dc.parse_args(["基础形态", "Soma", "G系", "100级", "触发200", "毒90", "冰90"])
_wSo, _ = dc.find_weapon("Soma")
_rV = reference.calculate(_sV, _wSo)
check(
    "病毒层数封顶 10（不会超过）",
    _rV["steady"]["viral_stacks"] <= 10.0,
    str(_rV["steady"]["viral_stacks"]),
)
check("病毒 10 层 → 对血 ×4.25（=1+325%）", close(reference._stack_multiplier(1.0, 0.25, 10), 4.25))
check("磁力 10 层 → 对盾/超宏 ×4.25", close(reference._stack_multiplier(1.0, 0.25, 10), 4.25))
check(
    "腐蚀 10 层剥甲 80%",
    close(
        min(reference.CORROSIVE_BASE + reference.CORROSIVE_STEP * 9, reference.CORROSIVE_MAX), 0.80
    ),
)
check(
    "冰 1 层 +0.1 暴伤、9 层 +0.5 封顶（wiki 原文）",
    close(min(0.5, 0.1 + 0.05 * 0), 0.1) and close(min(0.5, 0.1 + 0.05 * 8), 0.5),
)
# 触发率越高 → proc 越多 → 病毒层数越高（单调）
_sLow, _ = dc.parse_args(["基础形态", "Soma", "G系", "100级", "触发0", "毒90", "冰90"])
_rLow = reference.calculate(_sLow, _wSo)
check(
    "触发率高 → 每秒 proc 更多", _rV["steady"]["procs_per_sec"] > _rLow["steady"]["procs_per_sec"]
)
check(
    "没有任何 proc 时稳态模型返回空（卡面不显示实战行）",
    reference.status_procs_per_sec(15, 1, 0.0) == 0.0
    and reference.steady_state_dps(
        {"impact": 100.0}, 100.0, 1.0, {}, "Grineer", 0.0, 1.0, 0.0, 1.0, 2.0, 1.0, 10.0, {}
    ).get("dps_total")
    is None,
)
check("DoT 占比随触发率上升", _rV["steady"]["dps_dot"] > _rLow["steady"]["dps_dot"])

# 超宏（wiki《Overguard》）：不吃护甲与派系弱点；虚空 +50%；磁力加伤；免疫异常
_sO, _ = dc.parse_args(["基础形态", "Soma", "G系", "100级", "超宏"])
_rO = reference.calculate(_sO, _wSo)["overguard"]
_sO2, _ = dc.parse_args(["基础形态", "Soma", "G系", "100级", "超宏", "磁力10"])
_rO2 = reference.calculate(_sO2, _wSo)["overguard"]
check(
    "磁力 10 层 → 超宏伤害 ×4.25",
    close(_rO2["damage"], _rO["damage"] * 4.25, 1e-6),
    f"{_rO2['damage']} vs {_rO['damage'] * 4.25}",
)
check("超宏伤害不含护甲减免（>0 且与 DR 无关）", _rO["damage"] > 0)
_vg = reference.overguard_damage(0.0, 1.0, {"void": 100.0})
check("只有虚空伤害时超宏吃 +50%", close(_vg, 100.0 * 1.5), f"{_vg}")

# 2026-10-27 伯斯顿 Prime 普通三连发 BV16MHF6WEnS P2 00:32.9。
# 主要·堡垒 +500%、膛线 +165%、卑劣加速 −15%，合计 +650%。
_burston_video, _ = dc.parse_args(
    [
        "伯斯顿 Prime",
        "220级",
        "钢路",
        "爆头",
        "超宏",
        "进化基伤",
        "进化暴击",
        "基伤500",
        "膛线",
        "弱点感应",
        "镀层 分裂膛室",
        "镀层 氩晶瞄具",
        "低温弹头 Prime",
        "关键延迟",
        "致命火力",
        "卑劣加速",
    ]
)
_burston_hit = reference.calculate(_burston_video, dc.find_weapon_exact("伯斯顿 Prime"))
_burston_head_body = _burston_hit["overguard"]["damage"] * _burston_hit["head_mult"]
_burston_head_cm = _burston_hit["crit_cm"] * (2 if _burston_hit["head_crit"] else 1)
_burston_yellow = _burston_head_body * reference.crit_expectation(1, _burston_head_cm)
_burston_orange = _burston_head_body * reference.crit_expectation(2, _burston_head_cm)
check(
    "伯斯顿首轮对超宏的单弹爆头：黄暴 51K、橙暴 96K，进化基伤计一次",
    not _burston_video["unknown"]
    and close(_burston_video["base_dmg"], 650.0)
    and close(_burston_hit["crit_cc"], 1.20)
    and close(_burston_hit["multishot_total"], 1.8)
    and close(_burston_yellow, 51455.25)
    and close(_burston_orange, 96413.625),
    str((_burston_yellow, _burston_orange)),
)

# 适应（wiki《Sentient》）：1~4 层抗性依次 90/80/75/70%
check("适应抗性表 = 90/80/75/70%", reference.ADAPT_RESIST == (0.90, 0.80, 0.75, 0.70))
_sAd, _ = dc.parse_args(["基础形态", "Soma", "G系", "100级", "适应1"])
_ad1 = reference.calculate(_sAd, _wSo)["adapt"]
_sAd4, _ = dc.parse_args(["基础形态", "Soma", "G系", "100级", "适应4"])
_ad4 = reference.calculate(_sAd4, _wSo)["adapt"]
check("适应层数越多、有效伤害越低", _ad4["factor"] < _ad1["factor"])
check("适应 1 层只抗 1 个类型", len(_ad1["resisted"]) == 1)
check(
    "适应 4 层最多抗 4 个类型、且不超过实际伤害类型数",
    len(_ad4["resisted"]) == min(4, len(_ad4["resisted"]))
    and len(_ad4["resisted"]) >= len(_ad1["resisted"]),
)
check(
    "适应抗性永远是 90/80/75/70 的前缀（wiki 顺序）",
    list(_ad4["resisted"].values()) == list(reference.ADAPT_RESIST[: len(_ad4["resisted"])]),
    str(list(_ad4["resisted"].values())),
)
check("首个被抗的类型是最高的伤害类型（90%）", list(_ad1["resisted"].values()) == [0.90])


# ---------------------------------------------------------------------------
# 13) v1.7：暴击率 MOD 是**相对基础值**的加成
#     这条是配卡截图识别时暴露的：写成加法会让 20% 变成 140%，
#     暴击期望从 ×2.58 虚高到 ×5.98，整套参考伤害全错。
# ---------------------------------------------------------------------------
_sCrit, _ = dc.parse_args(["驱魔之刃", "G系", "100级", "暴率120"])
_wCrit, _ = dc.find_weapon("驱魔之刃")
_rCrit = reference.calculate(_sCrit, _wCrit)
check(
    "暴率 +120% 相对加成：20% → 44%（不是 140%）",
    close(_rCrit["crit_cc"], 0.44, 1e-9),
    f"{_rCrit['crit_cc']}",
)
# 武器数据里暴伤是 2.4000001（float 精度），容差给 1e-6
check(
    "暴率加成后暴击期望 = 1 + 0.44×(2.4−1) = ×1.616",
    close(_rCrit["crit_exp"], 1 + 0.44 * (2.4 - 1), 1e-6),
    f"{_rCrit['crit_exp']}",
)
_sCrit0, _ = dc.parse_args(["驱魔之刃", "G系", "100级"])
_rCrit0 = reference.calculate(_sCrit0, _wCrit)
check(
    "无暴率 MOD 时期望 ×1.28（20%×2.4）",
    close(_rCrit0["crit_exp"], 1 + 0.2 * (2.4 - 1), 1e-6),
    f"{_rCrit0['crit_exp']}",
)
check(
    "暴伤 MOD 同样是相对基础值（肢解 +90% → 2.4×1.9）",
    close(
        reference.calculate(dc.parse_args(["驱魔之刃", "G系", "100级", "暴伤90"])[0], _wCrit)[
            "crit_cm"
        ],
        2.4 * 1.9,
        1e-6,
    ),
)


# ---------------------------------------------------------------------------
# 14) v1.8：斩铁「重击时 x2」与奋力一掷「连续投掷伤害」
#     wiki：True Steel「120% Critical Chance (x2 for Heavy Attack)」；
#           Power Throw 满级 +100% Throw Damage、最多 3 层
# ---------------------------------------------------------------------------
_wX, _ = dc.find_weapon("驱魔之刃")
_sX1, _ = dc.parse_args(["驱魔之刃", "G系", "100级", "斩铁"])
_rX1 = reference.calculate(_sX1, _wX)
check(
    "斩铁只加普通暴击：20%×(1+1.2) = 44%", close(_rX1["crit_cc"], 0.44, 1e-6), f"{_rX1['crit_cc']}"
)
check(
    "★ 重击时斩铁翻倍：20%×(1+2.4) = 68%",
    close(_rX1["crit_cc_heavy"], 0.68, 1e-6),
    f"{_rX1['crit_cc_heavy']}",
)
check(
    "重击暴击期望用加倍后的暴率（1+0.68×1.4）",
    close(_rX1["crit_exp_heavy"], 1 + 0.68 * (2.4 - 1), 1e-4),
    f"{_rX1['crit_exp_heavy']}",
)
check("普通与重击的暴击期望不同（重击更高）", _rX1["crit_exp_heavy"] > _rX1["crit_exp"])

_sX2, _ = dc.parse_args(["驱魔之刃", "G系", "100级", "肢解"])
_rX2 = reference.calculate(_sX2, _wX)
check(
    "暴伤 MOD 不享用「重击翻倍」（只有暴击几率类有）",
    close(_rX2["crit_cc_heavy"], _rX2["crit_cc"], 1e-9),
)

_sX3, _ = dc.parse_args(["驱魔之刃", "G系", "100级", "奋力一掷", "投掷"])
_rX3 = reference.calculate(_sX3, _wX)
check("奋力一掷 + 3 层 → 投掷伤害 ×4", close(_rX3["throw"]["mult"], 4.0), str(_rX3["throw"]))
check("投掷基数取武器的 Throw 攻击伤害（Xoris = 120）", close(_rX3["throw"]["base"], 120.0))
check("投掷伤害 = 单发对血 × 投掷倍率", close(_rX3["throw"]["health"], _rX3["health"] * 4.0, 1e-6))
check(
    "未配投掷 MOD 时不给投掷数据",
    reference.calculate(dc.parse_args(["驱魔之刃", "G系", "100级"])[0], _wX)["throw"] is None,
)
_sX4, _ = dc.parse_args(["驱魔之刃", "G系", "100级", "奋力一掷", "连投1"])
check("连投层数可手写：1 层 → ×2", close(reference.calculate(_sX4, _wX)["throw"]["mult"], 2.0))
_sX5, _ = dc.parse_args(["驱魔之刃", "G系", "100级", "奋力一掷", "连投99"])
check("层数封顶在卡片上限（99 → 3 层）", reference.calculate(_sX5, _wX)["throw"]["stacks"] == 3)


# ---------------------------------------------------------------------------
# v1.11：wfsim 条件堆叠（镀层N / 满镀层）
# ---------------------------------------------------------------------------
_g1, _ = dc.parse_args(["镀层 分裂膛室", "满镀层"])
check("满镀层：镀层 分裂膛室 多重 = 80+30×5", close(_g1["multishot"], 230.0), str(_g1["multishot"]))
_g2, _ = dc.parse_args(["镀层 分裂膛室", "镀层3"])
check("镀层3 → 170", close(_g2["multishot"], 170.0))
_g3, _ = dc.parse_args(["镀层 分裂膛室", "镀层9"])
check("镀层9 封顶 5 层 → 230", close(_g3["multishot"], 230.0))
_g4, _ = dc.parse_args(["镀层 分裂膛室"])
check("未指定层数 → 条件不计入", close(_g4["multishot"], 80.0) and not _g4["galv_applied"])
_g5, _ = dc.parse_args(["异况超量", "镀层 准确射手", "异常3", "满镀层"])
check(
    "镀层 准确射手进 CO 桶（80+40×3=200）",
    close(_g5["dmg_per_status"], 200.0),
    str(_g5["dmg_per_status"]),
)

# 2026-10-09：条件叠层 field="fire_rate" 必须落到 spec["fire_rate_pct"]（修前写进无人读取的
# spec["fire_rate"]，卡面写「+90%」而射速纹丝不动）。5 张 MOD 逐张验 + 端到端射速。
for _fr_mod, _fr_want in (
    ("Archgun Ace", 50.0),
    ("Spring-Loaded Chamber", 75.0),
    ("Berserker Fury", 70.0),  # 35% × 2 层
    ("Pressurized Magazine", 90.0),
    ("Repeater Clip", 105.0),
):
    _gf, _ = dc.parse_args([_fr_mod, "满镀层"])
    check(
        f"满镀层：{_fr_mod} 射速 → fire_rate_pct {_fr_want:g}",
        close(_gf["fire_rate_pct"], _fr_want) and "fire_rate" not in _gf,
        f"{_gf['fire_rate_pct']} / leak={_gf.get('fire_rate')}",
    )
    _gn, _ = dc.parse_args([_fr_mod])
    check(f"未指定层数：{_fr_mod} 射速不计入", close(_gn["fire_rate_pct"], 0.0))
_w_lex, _ = dc.find_weapon("Lex")
_s_pm0, _ = dc.parse_args(["Pressurized Magazine"])
_s_pm1, _ = dc.parse_args(["Pressurized Magazine", "满镀层"])
_fr0 = reference.calculate(_s_pm0, _w_lex)["fire_rate"]
_fr1 = reference.calculate(_s_pm1, _w_lex)["fire_rate"]
check("端到端：增压弹匣 满镀层 射速 ×1.9", close(_fr1, _fr0 * 1.9, 1e-9), f"{_fr0} → {_fr1}")

# 赋能折算循环的同名隐患：效果键 fire_rate 原写法 spec["fire_rate"] += … 会 KeyError。
# 现有数据里没有能走到这里的赋能（54 条的 effects 只有 conditional/headshot_bonus/
# reload_pct），故临时注入一条**合成**赋能覆盖该分支，用完还原。
_arc_pool = dc.arcanes_payload()
_arc_pool["__test_fr__"] = {
    "name": "Test Fire Rate Arcane",
    "zh": "测试射速赋能",
    "text": "+10% fire rate",
    "effects": {"fire_rate": 10.0},
}
try:
    _sa, _ = dc.parse_args(["赋能", "测试射速赋能"])
    check(
        "赋能折算：fire_rate 映射到 fire_rate_pct（不再 KeyError）",
        close(_sa["fire_rate_pct"], 10.0),
    )
finally:
    _arc_pool.pop("__test_fr__", None)

for _name, _words in (
    ("Braton Prime", ["主要·死首", "5级"]),
    ("Braton Prime", ["Primary", "Deadhead", "5"]),
    ("Braton Prime", ["主要·死首"]),
    ("Vasto", ["次要·死首@5"]),
):
    _base, _ = dc.parse_args([_name, "爆头"])
    _mounted, _parts = dc.parse_args([_name, "爆头", "赋能", *_words, "170级"])
    _base["level"] = 170
    _weapon = dc.find_weapon_exact(_name)
    _before = copy.deepcopy(_mounted)
    _plain, _result = reference.calculate(_base, _weapon), reference.calculate(_mounted, _weapon)
    _lines = reference.card_lines(_weapon, _mounted, _result)
    check(
        f"{_name} 赋能 {' '.join(_words)}：实际等级、仅常驻爆头加成、参数可复用",
        _parts == [_name]
        and _mounted["level"] == 170
        and _mounted["arcanes"][0]["rank"] == 5
        and _mounted == _before
        and _result == reference.calculate(_mounted, _weapon)
        and _result["steady"]["dps_total"] > _plain["steady"]["dps_total"]
        and any("5 级" in line and "赋能" in line for line in _lines)
        and any("常驻爆头加成 +30%" in line for line in _lines)
        and any("条件触发和叠层未计入" in line for line in _lines),
    )

for _name, _arcane in (("Braton Prime", "主要·无情"), ("Vasto", "次要·无情")):
    _weapon = dc.find_weapon_exact(_name)
    _empty, _third, _full = (
        reference.calculate(dc.parse_args([_name, *suffix])[0], _weapon)
        for suffix in ([], ["赋能", _arcane + "@3"], ["赋能", _arcane])
    )
    check(
        f"{_arcane} 的装填常驻值取对应等级，满级提升持续 DPS",
        _third["arcanes"][0]["rank"] == 3
        and _empty["dps_sustained"] == _third["dps_sustained"] < _full["dps_sustained"]
        and _empty["dps"] == _full["dps"],
    )
    _bad, _ = dc.parse_args([_name, "赋能", _arcane + "@6"])
    check(f"{_arcane} 拒绝超满等级", bool(_bad["errors"]) and not _bad["arcanes"])


# ---------------------------------------------------------------------------
# 形态：默认原型，写「灵化」才切灵化形态
# （2026-10-09 维护者定改回，推翻 2026-09-17「默认开灵化」：wfsim 74 个可转灵化的
#  原型条目全部 default_form: true，灵化是充能后临时切入的形态）
# ⚠ 断言读实际计算面板 weapon_eff，不靠 note 文本：默认 note「该武器有灵化形态」
#   本身含「灵化形态」四字，旧的文本断言在改默认后仍会假通过。
# ---------------------------------------------------------------------------
_w_lat, _ = dc.find_weapon("拉特昂 Prime")
_s_def, _ = dc.parse_args([])
_r_def = reference.calculate(_s_def, _w_lat)
check(
    "拉特昂 Prime 默认 = 原型（基伤 90 / 射速 4.17，非灵化 50 / 3.33）",
    close(_r_def["weapon_eff"]["damage"]["total"], 90.0)
    and close(_r_def["weapon_eff"]["fireRate"], 4.166667, 1e-6)
    and not _r_def["modes"],
    f"{_r_def['weapon_eff']['damage'].get('total')} / {_r_def['weapon_eff'].get('fireRate')}"
    f" / modes={[m['name'] for m in _r_def['modes']]}",
)
check(
    "默认原型 note 提示可切灵化",
    any("默认" in n and "灵化" in n for n in _r_def["notes"]),
    str(_r_def["notes"])[:120],
)
_s_inc, _ = dc.parse_args(["灵化"])
_r_inc = reference.calculate(_s_inc, _w_lat)
check(
    "「灵化」切灵化形态（基伤 50 / 射速 3.33）",
    close(_r_inc["weapon_eff"]["damage"]["total"], 50.0)
    and close(_r_inc["weapon_eff"]["fireRate"], 3.33),
    f"{_r_inc['weapon_eff']['damage'].get('total')} / {_r_inc['weapon_eff'].get('fireRate')}",
)
# 2026-10-10 生成器批：wfsim @8267f09 删掉了拉特昂家族灵化的 ricochet（latron_prime_incarnon.yaml
# :54-58「THE BOUNCES ARE NOT MODELLED (MEASUREMENTS M103)… this entry declares none」）⇒ 不再标弹跳
check(
    "灵化形态 note 带范围段标注、不再标弹跳（wfsim 已撤 ricochet）",
    any("范围段 140" in n for n in _r_inc["notes"])
    and not any("弹跳" in n for n in _r_inc["notes"]),
    str(_r_inc["notes"])[:200],
)
# 2026-10-09 C 批：灵化形态的弹匣 / 装填按 wfsim pseudo_reload（灵化弹池，非弹匣）
# latron_prime_incarnon.yaml：pseudo_reload {magazine: 40, reload_seconds: 3.4}（切出 1.0 + 切入 2.4）
check(
    "灵化形态弹池：拉特昂 Prime 40 发 / 3.4s（原型 15 发 / 2.4s）",
    close(_r_inc["magazine"], 40.0)
    and close(_r_inc["reload"], 3.4)
    and close(_r_def["magazine"], 15.0)
    and abs(_r_def["reload"] - 2.4) < 1e-6,
    f"灵化 {_r_inc['magazine']}/{_r_inc['reload']} 原型 {_r_def['magazine']}/{_r_def['reload']}",
)
_mt_inc = 40.0 / _r_inc["fire_rate"]
check(
    "灵化持续 DPS = 爆发 × 弹池时间 /(弹池时间 + 3.4s)",
    close(_r_inc["dps_sustained"], _r_inc["dps"] * _mt_inc / (_mt_inc + 3.4), 1e-9),
    f"{_r_inc['dps_sustained']}",
)
_inc_all = {
    k
    for k, v in dc._load_incarnon_forms().items()
    if k != "_meta" and v.get("kind") not in {"melee_buff", "melee_native"}
}
check(
    "incarnon_forms.json：69 条全部带 pseudo_reload（弹池上限 / 装填 > 0）",
    len(_inc_all) == 69
    and all(
        (dc._load_incarnon_forms()[k].get("pseudo_reload") or {}).get("magazine", 0) > 0
        and dc._load_incarnon_forms()[k]["pseudo_reload"].get("reload_seconds", 0) > 0
        for k in _inc_all
    ),
)
_s_base, _ = dc.parse_args(["基础形态"])
_r_base = reference.calculate(_s_base, _w_lat)
check("基础形态参数回退（90 基伤）", any("基础形态" in n for n in _r_base["notes"]))
check(
    "灵化 vs 基础：基础形态单发更高（90 > 50 基伤口径）",
    _r_base["health"] > _r_inc["health"],
    f"{_r_base['health']} vs {_r_inc['health']}",
)

# 2026-10-09「射速像被折算两次」：拉特昂 Prime + 关键延迟（−20% 射速）。
# 游戏截图（普通形态升级界面）「射击速度 4.17 ▸ 3.33」。当时伤害指令默认开灵化，
# 灵化基础射速 3.33（incarnon_forms.json 与 weapons_stats.json 的 attacks「Incarnon
# Form」speed 两源一致）⇒ 2.664；同日两处修正：卡面头部改读实际面板 + 默认改回原型。
_s_cd_def, _ = dc.parse_args(["关键延迟"])
_r_cd_def = reference.calculate(_s_cd_def, _w_lat)
check(
    "拉特昂 Prime + 关键延迟（默认）⇒ 射速 3.3333（截图 4.17 ▸ 3.33）",
    abs(_r_cd_def["fire_rate"] - 3.3333) <= 0.001,
    str(_r_cd_def["fire_rate"]),
)
_s_cd_base, _ = dc.parse_args(["关键延迟", "基础形态"])
_r_cd_base = reference.calculate(_s_cd_base, _w_lat)
check(
    "拉特昂 Prime + 关键延迟（基础形态）⇒ 射速 3.3333（截图 4.17 ▸ 3.33）",
    abs(_r_cd_base["fire_rate"] - 3.3333) <= 0.001,
    str(_r_cd_base["fire_rate"]),
)
_s_cd_inc, _ = dc.parse_args(["关键延迟", "灵化"])
_r_cd_inc = reference.calculate(_s_cd_inc, _w_lat)
check(
    "拉特昂 Prime + 关键延迟 + 灵化 ⇒ 射速 3.33×0.8 = 2.664，只乘一次",
    abs(_r_cd_inc["fire_rate"] - 3.33 * 0.8) <= 0.001
    and close(_r_cd_inc["weapon_eff"]["fireRate"], 3.33),
    f"{_r_cd_inc['fire_rate']} / eff {_r_cd_inc['weapon_eff'].get('fireRate')}",
)
_hdr_inc = _panel_row(reference.card_lines(_w_lat, _s_cd_inc, _r_cd_inc, []))
_hdr_base = _panel_row(reference.card_lines(_w_lat, _s_cd_base, _r_cd_base, []))
check(
    "卡面头部（灵化）按实际计算面板：基伤 50 / 暴击 44% ×3.4 / 射速 3.33 → 2.66",
    "基伤 50" in _hdr_inc and "暴击 44% ×3.4" in _hdr_inc and "射速 3.33 → 2.66" in _hdr_inc,
    _hdr_inc,
)
check(
    "卡面头部（基础形态）与游戏面板同口径：基伤 90 / 射速 4.17 → 3.33",
    "基伤 90" in _hdr_base and "射速 4.17 → 3.33" in _hdr_base,
    _hdr_base,
)
check(
    "无射速 MOD 时头部不出现箭头",
    "→" not in _panel_row(reference.card_lines(_w_lat, _s_def, _r_def, [])),
)

# 灵化形态 + 进化暴击（EVO IV 临界平行 +24% cc / +0.2x cd）
_inc = dc._load_incarnon_forms()[str(_w_lat["uniqueName"]).lower()]
check(
    "灵化形态数据：50 冲击 / cc 44% / cm 3.4 / sc 30%",
    _inc["damage"]["total"] == 50
    and close(_inc["criticalChance"], 0.44)
    and close(_inc["criticalMultiplier"], 3.4)
    and close(_inc["procChance"], 0.30),
)
_s_evo, _ = dc.parse_args(
    ["灵化", "进化", "暴击", "镀层 氩晶瞄具", "关键延迟", "满镀层", "弱点感应", "致命火力"]
)
reference.calculate(_s_evo, _w_lat)
check(
    "灵化 + 进化暴击：wfsim 对拍值 421.6%",
    close((_inc["criticalChance"] + 0.24) * (1 + _s_evo["crit_chance"] / 100) * 100, 421.6, 0.5),
    str((_inc["criticalChance"] + 0.24) * (1 + _s_evo["crit_chance"] / 100) * 100),
)
check(
    "灵化 + 弱感：暴伤 ×7.92（wfsim 7.9）",
    close((_inc["criticalMultiplier"] + 0.2) * (1 + _s_evo["crit_dmg"] / 100), 7.92, 0.02),
)


# ---------------------------------------------------------------------------
# 多段合计：主段 + 额外段（范围/火箭爆炸…）各吃同一套 MOD 乘区
# ---------------------------------------------------------------------------
_w_og, _ = dc.find_weapon("Kuva Ogris")
_s_og, _ = dc.parse_args(["膛线", "镀层 分裂膛室"])
_r_og = reference.calculate(_s_og, _w_og)
_st_og = _r_og.get("segments_total") or {}
check(
    "食人女魔：段合计 = 主段 + 爆炸（直击段与主段相同，不再重复计）",
    # 2026-10-09 订正：旧断言要求「主段 + 直击 + 爆炸」3 项，而「直击」与主段同签名，
    # 正是被重复加的那一段（wfsim：每发 = 直击 → 范围各一次）
    _st_og.get("main", 0) > 0
    and _st_og.get("segments", 0) > 0
    and _st_og.get("total", 0) > _st_og.get("main", 0)
    and _st_og.get("n_segments", 0) == 1
    and not any(m.get("same_as_main") and m.get("in_total") for m in _r_og.get("modes") or []),
    str({k: round(v, 1) if isinstance(v, float) else v for k, v in _st_og.items()}),
)
check(
    "食人女魔：段让每次扳机显著高于主段（特殊机制不可忽略）",
    _st_og.get("total", 0) > _st_og.get("main", 0) * 1.5,
)

_w_l2, _ = dc.find_weapon("拉特昂 Prime")
_s_l2, _ = dc.parse_args(["膛线", "灵化"])
_r_l2 = reference.calculate(_s_l2, _w_l2)
_st_l2 = _r_l2.get("segments_total") or {}
check(
    "灵化形态：段不含重复的灵化主段（只留范围段）",
    _st_l2.get("n_segments", 0) == 1,
    str(_st_l2),
)
check(
    "灵化武器的段名不含「灵化形态」主段",
    all("灵化形态" != (m.get("name") or "") for m in _r_l2.get("modes") or []),
)
_s_l3, _ = dc.parse_args(["基础形态", "膛线"])
_r_l3 = reference.calculate(_s_l3, _w_l2)
check(
    "基础形态参数下不计灵化段",
    not (_r_l3.get("segments_total") or {}).get("n_segments"),
    str(_r_l3.get("segments_total")),
)


# ---------------------------------------------------------------------------
# Archgun 双部署（空战 / 地面·大气）+ 武器库补全（9/17）
# ---------------------------------------------------------------------------
_w_ay, _ = dc.find_weapon("Kuva Ayanga")
check("空战枪已在武器库（赤毒·怒雷）", bool(_w_ay and _w_ay.get("name")))
if _w_ay:
    _s_atm, _ = dc.parse_args([])
    _r_atm = reference.calculate(_s_atm, _w_ay)
    _s_aw, _ = dc.parse_args(["空战"])
    _r_aw = reference.calculate(_s_aw, _w_ay)
    check(
        "简中只标明空战部署一次",
        "部署：空战面板；另有空战范围伤害段" in _r_aw["notes"]
        and all("（Archwing）" not in n for n in _r_aw["notes"]),
        str(_r_aw["notes"]),
    )
    check(
        "空战/地面两套面板数值不同",
        _r_atm["per_trigger_health"] != _r_aw["per_trigger_health"],
        f"{_r_atm['per_trigger_health']:.1f} vs {_r_aw['per_trigger_health']:.1f}",
    )
    check(
        "空战范围伤害作为独立段计入", (_r_aw.get("segments_total") or {}).get("n_segments", 0) >= 1
    )

# ---------------------------------------------------------------------------
# 9) 三处折算修正回归（2026-10-06）：物理双写 / 派系卡分桶 / 扳机限制卡
# ---------------------------------------------------------------------------
dc.warmup()
_w_rub, _ = dc.find_weapon("绝路 Prime")
_w_lex, _ = dc.find_weapon("Lex Prime")
_w_boar, _ = dc.find_weapon("Boar Prime")

# 9a) 物理加成 MOD 只走 physical 通道（旧数据在 elements 里也有一份，
#     折算循环两份都吃 → 「破裂 +90% 冲击」实测 DPS×3.3，正确 ≈×1.7）
_s_r0 = dc.parse_args(["绝路"])[0]
_s_r1 = dc.parse_args(["绝路", "破裂"])[0]
check("破裂：impact 不进元素通道（无双写）", "impact" not in _s_r1["singles"])
check(
    "破裂：physical.impact = +150（U45 物理卡改版）",
    close(_s_r1["physical"].get("impact", 0.0), 150.0),
)
_rr0 = reference.calculate(_s_r0, _w_rub)
_rr1 = reference.calculate(_s_r1, _w_rub)
# 2026-10-10 加量化 + U45 物理卡改版 (+150% 冲击)：比值 = 量化(149.6×2.5)/量化(149.6) = 64/26
_im = float(_w_rub["damage"]["impact"])
_im_t = float(_w_rub["damage"]["total"])
_r_im = (
    dc.quantize_damage({"impact": _im * 2.5}, _im_t)["impact"]
    / dc.quantize_damage({"impact": _im}, _im_t)["impact"]
)
check(
    "破裂：impact 对血值 ×2.5（无双份；量化后 = 64/26）",
    close(_rr1["per_type_health"]["impact"] / _rr0["per_type_health"]["impact"], _r_im)
    and close(_r_im, 64 / 26),
    f"{_rr1['per_type_health']['impact'] / _rr0['per_type_health']['impact']} vs {_r_im}",
)
_s_ab = dc.parse_args(["绝路", "加速冲击"])[0]
check("加速冲击：puncture 不进元素通道（无双写）", "puncture" not in _s_ab["singles"])

# 9b) 派系卡（faction_of）按派系分桶：打别的派系不生效，混用手输对G照旧
_s_f = dc.parse_args(["雷克斯", "驱逐 Corpus", "对G10"])[0]
check(
    "驱逐 Corpus：进分桶、通用桶只留手输对G",
    close(_s_f["faction_dmg"], 10.0)
    and len(_s_f["faction_dmg_of"]) == 1
    and _s_f["faction_dmg_of"][0][0] == "Corpus",
)
_sA = dc.parse_args(["雷克斯", "C系", "100级", "普通", "开火12秒", "对G10"])[0]
_sB = dc.parse_args(["雷克斯", "C系", "100级", "普通", "开火12秒", "驱逐 Corpus", "对G10"])[0]
check(
    "打 Corpus：驱逐生效（fac_mod 1.4 vs 1.1）",
    close(
        reference.calculate(_sB, _w_lex)["dps"] / reference.calculate(_sA, _w_lex)["dps"], 1.4 / 1.1
    ),
)
_sC = dc.parse_args(["雷克斯", "G系", "100级", "普通", "开火12秒", "驱逐 Corpus", "对G10"])[0]
_sA2 = dc.parse_args(["雷克斯", "G系", "100级", "普通", "开火12秒", "对G10"])[0]
check(
    "打 Grineer：驱逐 Corpus 不生效（比值=1）",
    close(reference.calculate(_sC, _w_lex)["dps"] / reference.calculate(_sA2, _w_lex)["dps"], 1.0),
)

# 9c) 扳机限制卡（Cannonade 系「仅限半自动扳机」）：Semi 折算、非 Semi 拒绝并注明。
#     点射（Burst）不算半自动 —— wiki Cannonade 表逐武器核对（Burston 不吃）。
_s_sc = dc.parse_args(["绝路", "半自动步枪炮轰"])[0]  # Rubico Prime: Semi
check("绝路(Semi)：半自动炮轰折算 +240% 基伤", close(_s_sc["base_dmg"], 240.0))
_s_v = dc.parse_args(["Vinquibus", "Semi-Rifle Cannonade"])[0]
check(
    "Vinquibus(Semi-Auto)：半自动步枪炮轰计入基伤和穿透",
    close(_s_v["base_dmg"], 240.0) and close(_s_v["punch_through"], 1.5),
)
_s_bc = dc.parse_args(["野猪", "半自动霰弹枪炮轰"])[0]  # Boar Prime: Auto
check("野猪(Auto)：半自动炮轰不折算", close(_s_bc["base_dmg"], 0.0))
check("野猪(Auto)：卡面注明拒绝原因", any("仅兼容半自动" in n for n in _s_bc["notes"]))
check(
    "拒绝的卡仍列在 mods（卡面可见）",
    any(m.get("name") == "Semi-Shotgun Cannonade" for m in _s_bc["mods"]),
)

# ---------------------------------------------------------------------------
# 2026-10-10 第三批 #12：火焰单例累加（wfsim data/debuffs/ignite.yaml:14-22,26-32）
#   开火 T 秒、火触发率 r：r×6 ≥ 1 时平均 r×T/2 层；否则 r×6。
_w_ig = dc.find_weapon("Ignis Wraith")[0]


def _ss_ig(args):
    s = dc.parse_args(["对", "重机枪手", "100级", "普通", *args])[0]
    return s, reference.calculate(s, _w_ig)["steady"]


_s_def, _ss_def = _ss_ig(["火90", "多重100"])
_s_12, _ss_12 = _ss_ig(["火90", "多重100", "开火12秒"])
_s_30, _ss_30 = _ss_ig(["火90", "多重100", "开火30秒"])
_s_3, _ss_3 = _ss_ig(["火90", "多重100", "开火3秒"])
check("开火N秒：默认 fire_seconds = 30", _s_def["fire_seconds"] == 30.0)
check(
    "开火30秒 → fire_seconds 30；开火3秒 → 3",
    _s_30["fire_seconds"] == 30.0 and _s_3["fire_seconds"] == 3.0,
)
_r_heat = _ss_def["procs_per_sec"]  # Ignis Wraith 火 100% ⇒ 火触发率 = 总触发率
check(
    "显式 T=12 时火层数 = 触发率 × 6，与原稳态公式逐位相同",
    _ss_12["heat_stacks"] == _r_heat * 6.0 and _ss_12["heat_refreshed"],
    f"{_ss_12['heat_stacks']} vs {_r_heat * 6.0}",
)
check(
    "显式「开火30秒」与默认逐位相同（层数 / 火 DoT / 总 DPS）",
    _ss_30["heat_stacks"] == _ss_def["heat_stacks"]
    and _ss_30["dots_detail"]["heat"] == _ss_def["dots_detail"]["heat"]
    and _ss_30["dps_total"] == _ss_def["dps_total"],
)
check(
    "开火30秒：火层数 = 触发率 × 15（单例累加线性爬升的窗口平均），火 DoT 按层数线性放大 ×2.5",
    close(_ss_30["heat_stacks"], _r_heat * 15.0)
    and close(_ss_30["dots_detail"]["heat"], _ss_12["dots_detail"]["heat"] * 2.5),
    f"{_ss_30['heat_stacks']} / {_ss_30['dots_detail']['heat']}",
)
check(
    "开火3秒：火层数 = 触发率 × 1.5；直伤部分不受 T 影响",
    close(_ss_3["heat_stacks"], _r_heat * 1.5) and _ss_3["dps_direct"] == _ss_def["dps_direct"],
)
check(
    "其它 DoT 不受 T 影响（Braton Prime 毒90：毒 DoT 开火 3 秒 = 默认）",
    reference.calculate(dc.parse_args(["毒90", "开火3秒"])[0], dc.find_weapon("Braton Prime")[0])[
        "steady"
    ]["dots_detail"].get("toxin")
    == reference.calculate(dc.parse_args(["毒90"])[0], dc.find_weapon("Braton Prime")[0])["steady"][
        "dots_detail"
    ].get("toxin"),
)
# 触发间隔 > 6s（r×6 < 1）：单例会过期，每层独立 ⇒ 仍是 r×6，与 T 无关
_ss_slow = reference.steady_state_dps(
    {"heat": 100.0},
    100.0,
    1.0,
    {},
    "Grineer",
    0.1,
    1.0,
    0.1,
    2.0,
    3.0,
    1.0,
    1.0,
    {"fire_seconds": 30.0, "_armor": 0.0},
)
check(
    "触发率 0.1/s（间隔 10s > 6s）：火层数 = 0.6，不随 T 累加",
    close(_ss_slow["heat_stacks"], 0.6) and not _ss_slow["heat_refreshed"],
    str(_ss_slow["heat_stacks"]),
)
_lines_ig = reference.card_lines(_w_ig, _s_30, reference.calculate(_s_30, _w_ig), [])
check(
    "卡面显示火焰平均层数对应的实际开火时长",
    any("开火 30 秒平均" in ln and "层" in ln for ln in _lines_ig),
)
_s_clamp = dc.parse_args(["开火0秒"])[0]
check(
    "开火0秒 夹到 1 秒并注明",
    _s_clamp["fire_seconds"] == 1.0 and any("输出时长" in n for n in _s_clamp["notes"]),
)

# 名称索引保留原匹配语义，并随整表替换/缓存重置重建。
_m1 = {"name": "Alpha One", "zh": "Alpha-One"}
_m2 = {"name": "Alpha Two", "zh": "Alpha_Two"}
_m3 = {"name": "Alpha_One", "zh": "重复名"}
_e1 = {"name": "Decoy", "aliases": ["Real Enemy", "Shared Alias"]}
_e2 = {"name": "Real Enemy", "aliases": ["Shared Alias", "Only Alias"]}
_fixture = {"mods": {"a": _m1, "b": _m2, "c": _m3}, "enemies": {"a": _e1, "b": _e2}}
with patch.object(dc, "_load", return_value=_fixture):
    check("索引：归一撞名仍取首记录", dc.find_mod_exact("ALPHA ONE") is _m1)
    check("索引：不同记录的子串仍不唯一", dc.find_mod_sub_unique("Alpha") is None)
    check("索引：一条记录双语命中只算一次", dc.find_mod_sub_unique("Two") is _m2)
    check("索引：重复名字不被去重成唯一记录", dc.find_mod_sub_unique("One") is None)
    check(
        "索引：短子串与空词仍不命中",
        dc.find_mod_sub_unique("A") is None and dc.find_mod_exact(" _ ") is None,
    )
    check("索引：敌人全表主名优先于别名", dc.find_enemy_exact("Real_Enemy") is _e2)
    check(
        "索引：别名首命中及独有别名",
        dc.find_enemy_exact("Shared Alias") is _e1 and dc.find_enemy_exact("Only Alias") is _e2,
    )
    with patch.object(dc, "_norm", wraps=dc._norm) as _norm_probe:
        dc.find_mod_exact("Alpha One")
        dc.find_mod_sub_unique("Two")
        dc.find_enemy_exact("Only Alias")
        check(
            "索引：热查询只归一输入词，不重复归一全表",
            _norm_probe.call_count == 3,
            str(_norm_probe.call_count),
        )
    _replacement = {"name": "Replacement", "zh": "替换"}
    _fixture["mods"] = {"a": _replacement, "b": _m2, "c": _m3}
    check("索引：同长度整表替换重建", dc.find_mod_exact("Replacement") is _replacement)
    _fixture["enemies"] = {"a": _e2}
    check("索引：敌人整表替换后旧名不残留", dc.find_enemy_exact("Decoy") is None)
    _fixture.clear()
    _fixture.update(mods={"new": _replacement}, enemies={"new": _e1})
    check(
        "索引：清缓存后不沿用旧 MOD",
        dc.find_mod_exact("Alpha Two") is None and dc.find_mod_exact("替换") is _replacement,
    )
    check("索引：清缓存后不沿用旧敌人", dc.find_enemy_exact("Only Alias") is None)
with patch.object(dc, "_load", return_value={"mods": {"new": _m2}, "enemies": {"new": _e2}}):
    check(
        "索引：替换整个缓存后重新建表",
        dc.find_mod_exact("Alpha Two") is _m2 and dc.find_enemy_exact("Decoy") is None,
    )

# 用真实 MOD 经过 parse_args，覆盖当前七种条件效果的卡面名称。
for _mod, _label in (
    ("Archgun Ace", "射速"),
    ("Argon Scope", "暴击几率"),
    ("Bladed Rounds", "暴击伤害"),
    ("Catalyzer Link", "触发几率"),
    ("Clip Delegation", "多重射击"),
    ("Deadly Efficiency", "基础伤害"),
    ("Galvanized Aptitude", "每种异常状态伤害"),
):
    _spec, _ = dc.parse_args([_mod, "满镀层"])
    check(
        f"镀层效果名：{_mod} → {_label}",
        any(f" {_label} +" in line for line in _spec["galv_applied"]),
        str(_spec["galv_applied"]),
    )
_pm_card = reference.card_lines(_w_lex, _s_pm1, reference.calculate(_s_pm1, _w_lex), [])
check(
    "镀层真实卡面显示射速且不漏内部字段",
    any("射速 +90.0%" in line for line in _pm_card)
    and not any("fire_rate" in line for line in _pm_card),
)
with patch.object(
    dc,
    "mod_extra",
    return_value={
        "conditionals": [
            {
                "mappable": True,
                "field": "base_dmg",
                "grants": "future_effect",
                "value": 3,
                "max_stacks": 1,
            }
        ]
    },
):
    _unknown_grant, _ = dc.parse_args(["Serration", "满镀层"])
    check(
        "未知镀层效果名原文回落，不丢数值",
        any("future_effect +3.0%" in line for line in _unknown_grant["galv_applied"])
        and close(_unknown_grant["base_dmg"], 168),
    )


# 近战 Genesis EVO I 是基伤 MOD 桶 +100%，不替换普通攻击面板。
# 必须经过用户参数解析与真实武器查询，不能只直接调用内部形态函数。
def _melee_calc(*words):
    spec, name = dc.parse_args(list(words))
    weapon, _ = dc.find_weapon(" ".join(name))
    return spec, weapon, reference.calculate(spec, weapon)


_melee_words = ("棱晶·空刃", "对", "重型机枪手", "100级", "狂暴", "重击", "钢路", "超宏1000")
_melee_spec, _melee_weapon, _melee_result = _melee_calc(*_melee_words)
_melee_text = "\n".join(reference.card_lines(_melee_weapon, _melee_spec, _melee_result))
check(
    "近战伤害使用攻击速度及命中次数，覆盖普通段、重击、超宏与攻击段表",
    all(
        term in _melee_text
        for term in (
            "平均命中",
            "◆ 单次命中",
            "攻击速度 1 → 1.3",
            "· 重击　连击 0 → ×1.0｜单次命中",
            "超宏池 1000 → 命中",
            "　段　单次命中　含暴击",
        )
    )
    and all(term not in _melee_text for term in ("射速", "单发", "击杀发数", "发打穿")),
)
_lang_token = dc.i18n.set_lang("en")
try:
    _melee_spec, _melee_weapon, _melee_result = _melee_calc(*_melee_words)
    _melee_text = "\n".join(
        reference.card_lines(_melee_weapon, _melee_spec, _melee_result)
    ).casefold()
    check(
        "英文近战伤害使用 attack speed 和 per hit",
        all(term in _melee_text for term in ("attack speed 1 → 1.3", "per hit", "hits to break"))
        and all(term not in _melee_text for term in ("fire rate", "per shot", "shots to break")),
    )
finally:
    dc.i18n.reset_lang(_lang_token)


_guns = {k: dc._load_incarnon_forms()[k] for k in _inc_all}
check(
    "原 69 条枪械灵化逐值不变（稳定 JSON SHA256）",
    hashlib.sha256(
        json.dumps(_guns, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    == "22d22651ebe31bb46bc619d3d48a6dea0df11ed7d03aecae055d05efd280a4c3",
)
_melee_forms = {
    k: v
    for k, v in dc._load_incarnon_forms().items()
    if k != "_meta" and v.get("kind") == "melee_buff"
}
check(
    "24 条近战分型：仅能力加成与来源，不伪造完整面板或枪械弹池",
    len(_melee_forms) == 24
    and all(
        rec.get("damage_mod_pct") == 100
        and rec.get("evo1_description")
        and {"wiki_page", "sha256", "snapshot"} <= set(rec.get("source") or {})
        and not {
            "damage",
            "criticalChance",
            "criticalMultiplier",
            "procChance",
            "fireRate",
            "pseudo_reload",
        }.intersection(rec)
        for rec in _melee_forms.values()
    ),
)
_ms0, _mw0, _mr0 = _melee_calc("Skana")
_ms1, _mw1, _mr1 = _melee_calc("Skana", "灵化")
check("Skana 裸装灵化普通命中为基础的 2 倍", close(_mr1["health"], _mr0["health"] * 2))
check(
    "近战灵化保留原始伤害与暴击/触发/攻速面板",
    all(
        _mr1["weapon_eff"].get(k) == _mw1.get(k)
        for k in ("damage", "criticalChance", "criticalMultiplier", "procChance", "fireRate")
    ),
)
_msp, _mwp, _mrp = _melee_calc("Skana", "压迫点")
_mspi, _mwpi, _mrpi = _melee_calc("Skana", "压迫点", "灵化")
check(
    "压迫点 +120 与灵化 +100 同桶：倍率 3.2/2.2",
    close(_msp["base_dmg"], 120) and close(_mrpi["health"] / _mrp["health"], 3.2 / 2.2),
)
_mse, _mwe, _mre = _melee_calc("Skana", "压迫点", "进化基伤", "灵化")
check(
    "EVO2 平坦基伤 +100 先改面板，再乘 EVO1 与压迫点合成的 3.2",
    close(_mre["weapon_eff"]["damage"].get("total", 0), 220)
    and close(_mre["health"] / _mr0["health"], 220 / 120 * 3.2),
)

# 同为“灵化”参数，近战能力不能套用枪械替换形态的 CO 桶。
with patch.object(
    reference,
    "_load_co_behavior",
    return_value={str(_mw0["uniqueName"]).lower(): {"incarnon": "independent"}},
):
    _, _, _mco0 = _melee_calc("Skana", "异况超量", "异常2")
    _, _, _mco1 = _melee_calc("Skana", "异况超量", "异常2", "灵化")
    check(
        "近战灵化 CO 保持普通攻击加算桶：+160%异常与+100%灵化合成3.6",
        close(_mco1["health"] / _mco0["health"], 3.6 / 2.6),
    )

_saved_spec, _saved_weapon = copy.deepcopy(_mse), copy.deepcopy(_mwe)
_repeat1, _repeat2 = reference.calculate(_mse, _mwe), reference.calculate(_mse, _mwe)
check(
    "同一份近战进化 spec 重算不累计且原武器/spec 均不变",
    _repeat1 == _repeat2 and _mse == _saved_spec and _mwe == _saved_weapon,
)
for _form_words in ([], ["基础形态"]):
    _, _, _mrb = _melee_calc("Skana", *_form_words)
    check(
        f"Skana {_form_words or '默认'} 不自动获得灵化增伤", close(_mrb["health"], _mr0["health"])
    )
_keep = copy.deepcopy(_ms0)
_keep["form"] = "keep"
check(
    "识卡 keep 不再追加灵化增伤", close(reference.calculate(_keep, _mw0)["health"], _mr0["health"])
)
_expected_melee = {
    "Ack & Brunt",
    "Anku",
    "Bo",
    "Bo Prime",
    "Ceramic Dagger",
    "Destreza",
    "Destreza Prime",
    "Dual Ichor",
    "Furax",
    "Furax Wraith",
    "Hate",
    "Magistar",
    "Mk1-Bo",
    "Mk1-Furax",
    "Nami Solo",
    "Obex",
    "Okina",
    "Okina Prime",
    "Prisma Obex",
    "Prisma Skana",
    "Sancti Magistar",
    "Sibear",
    "Skana",
    "Skana Prime",
}
check(
    "Genesis 24 变体精确覆盖，不用家族名推挂其他变体",
    {dc._load()["weapons"][k]["name"] for k in _melee_forms} == _expected_melee,
)
_melee_bad = []
for _key in _melee_forms:
    # 显式 uniqueName 必须对应独立变体，再走真实名称解析入口计算。
    _weapon = dc._load()["weapons"].get(_key)
    if not _weapon:
        _melee_bad.append((_key, "未落入武器表"))
        continue
    _conditions = ("对", "重机枪手", "100级", "普通", "开火12秒", "基甲0")
    _, _actual, _ri = _melee_calc(_weapon["name"], *_conditions, "灵化")
    _, _, _rb = _melee_calc(_weapon["name"], *_conditions)
    if str(_actual.get("uniqueName") or "").lower() != _key or not close(
        _ri["health"], _rb["health"] * 2
    ):
        _melee_bad.append((_key, "命中或倍率错误"))
check("24 条近战各自查询到正确变体并获得普通命中 +100%", not _melee_bad, str(_melee_bad))
for _missing in ("Kronen Prime",):
    _, _missw, _missi = _melee_calc(_missing, "灵化")
    _, _, _missb = _melee_calc(_missing)
    check(
        f"{_missing} 未收录时保留基础伤害与未收录提示",
        close(_missi["health"], _missb["health"])
        and any("未收录" in n or "没有已收录" in n or "没有灵化" in n for n in _missi["notes"]),
    )
_, _, _mh0 = _melee_calc("Skana", "重击")
_, _, _mh1 = _melee_calc("Skana", "重击", "灵化")
check(
    "近战能力形态保留普通重击和震地附带段，均吃同桶加成",
    dc.selected_form(_ms1, _mw1)[0] == "default"
    and close(_mh1["heavy"]["health"], _mh0["heavy"]["health"] * 2)
    and bool(_mh0["modes"])
    and {m["name"] for m in _mh0["modes"]} == {m["name"] for m in _mh1["modes"]}
    and all(close(i["health"], b["health"] * 2) for i, b in zip(_mh1["modes"], _mh0["modes"])),
)

# 边界夹具只补实际库中暂缺的结构化默认段，武器与入口仍用真实 Skana。
# selected_form 若把 buff 当成替换形态，此段会静默丢失。
_melee_segment = {
    "name": "常规附带段边界夹具",
    "damage": {"heat": 37.0},
    "takes_condition_overload": True,
}
with patch.object(reference, "_weapon_attacks_rec", return_value={"segments": [_melee_segment]}):
    _, _, _msb = _melee_calc("Skana")
    _, _, _msi = _melee_calc("Skana", "灵化")
    _segb = [m for m in _msb["modes"] if m["name"] == _melee_segment["name"]]
    _segi = [m for m in _msi["modes"] if m["name"] == _melee_segment["name"]]
    check(
        "近战 buff 保留结构化默认附带段并应用 +100% 基伤",
        len(_segb) == len(_segi) == 1 and close(_segi[0]["health"], _segb[0]["health"] * 2),
    )
# 名称明确为 Incarnon 的特殊攻击只属未建模能力，不得借普通基伤增幅进入卡面。
_special_weapon = copy.deepcopy(_mw1)
_special_weapon["attacks"].append(
    {"name": "Incarnon Special Projectile", "damage": {"heat": 51}, "shot_type": "Projectile"}
)
_special_result = reference.calculate(_ms1, _special_weapon)
check(
    "近战灵化命名特殊攻击不混入常规伤害分段",
    not any("Incarnon Special" in m["name"] for m in _special_result["modes"]),
)


# Hate 的上游攻击名不含 Incarnon，必须验证真实名称，避免只通过字符串夹具。
_, _hatew, _hater = _melee_calc("Hate", "灵化")
check(
    "Hate 真实灵化飞刃与爆炸未建模，不继承普通命中增伤出现在分段",
    {a["name"] for a in _hatew["attacks"]} >= {"Spectral Blade", "Spectral Blade Explosion"}
    and not any("Spectral Blade" in m["name"] for m in _hater["modes"]),
    str([m["name"] for m in _hater["modes"]]),
)

_mcard = "\n".join(reference.card_lines(_mw1, _ms1, _mr1, []))
check(
    "近战灵化卡面明确已激活基伤加成与未计入能力边界",
    all(
        word in _mcard
        for word in ("已激活", "仅计基伤", "额外攻击", "触发", "范围", "移动", "持续时间", "未计入")
    ),
    _mcard,
)

# 原生近战 EVO I 的 +40% 只在不叠加其它攻速时计算。
for _native_speed in ("Innodem", "Praedos", "Thalys"):
    _, _nw, _nb = _melee_calc(_native_speed)
    _, _, _ni = _melee_calc(_native_speed, "灵化")
    _, _, _ns = _melee_calc(_native_speed, "灵化", "狂暴")
    check(
        f"{_native_speed} 原生灵化普通攻击保持原伤害，攻速 +40%",
        _ni["ok"]
        and _ni["weapon_eff"]["damage"] == _nw["damage"]
        and close(_ni["fire_rate"], _nb["fire_rate"] * 1.4)
        and not _ni["modes"],
    )
    check(f"{_native_speed} 未知攻速叠加明确拒绝", not _ns["ok"] and "叠加" in _ns["error"])

# 原生 Ruvox 仅支持普通主攻击；不向未验证的 IPS MOD、重击或震地外推。
_rns, _rnw, _rnb = _melee_calc("Ruvox")
_rnis, _, _rni = _melee_calc("Ruvox", "灵化")
_rnkey = str(_rnw["uniqueName"]).lower()
_rnrec = dc._load_incarnon_forms().get(_rnkey) or {}
check(
    "Ruvox 原生灵化独立分型：仅普通攻击、冲击转穿刺100%、独立攻速×0.65",
    _rnrec.get("kind") == "melee_native"
    and _rnrec.get("damage_conversion") == {"from": "impact", "to": "puncture", "ratio": 1.0}
    and _rnrec.get("attack_speed_multiplier") == 0.65
    and _rnrec.get("range_bonus_m") == 3.0
    and _rnrec.get("supported_attacks") == ["Normal Attack"]
    and "damage_mod_pct" not in _rnrec,
)
check(
    "真实 parse→find→calculate：Ruvox 仅170冲击改170穿刺，基伤总量与暴击触发不变",
    _rni["ok"]
    and close(_rni["weapon_eff"]["damage"].get("impact", 0), 0)
    and close(_rni["weapon_eff"]["damage"].get("puncture", 0), 170)
    and close(_rni["weapon_eff"]["damage"]["total"], 170)
    and all(
        _rni["weapon_eff"].get(k) == _rnw.get(k)
        for k in ("criticalChance", "criticalMultiplier", "procChance")
    )
    and close(_rni["fire_rate"], _rnb["fire_rate"] * 0.65)
    and not _rni["modes"]
    and dc.selected_form(_rnis, _rnw) == ("incarnon", {}),
)
for _rnwords in ([], ["基础形态"]):
    _, _, _rnplain = _melee_calc("Ruvox", *_rnwords)
    check(
        f"Ruvox {_rnwords or '默认'} 不启用原生灵化转换和降速",
        _rnplain["weapon_eff"]["damage"] == _rnw["damage"]
        and close(_rnplain["fire_rate"], _rnb["fire_rate"]),
    )
_rnkeep = copy.deepcopy(_rnis)
_rnkeep["form"] = "keep"
_rnk = reference.calculate(_rnkeep, _rnw)
check(
    "Ruvox 识卡 keep 不重新转换面板或附加攻速×0.65",
    _rnk["weapon_eff"]["damage"] == _rnw["damage"] and close(_rnk["fire_rate"], _rnb["fire_rate"]),
)
_rnms, _, _rnm = _melee_calc("Ruvox", "灵化", "压迫点", "狂暴", "熔岩冲击")
check(
    "Ruvox 基伤/元素/攻速原MOD各自保留：2.2倍基伤、90%火、1.3×0.65攻速",
    _rnms["base_dmg"] == 120
    and _rnms["fire_rate_pct"] == 30
    and _rnms["singles"] == {"heat": 90}
    and close(_rnm["fire_rate"], _rnb["fire_rate"] * 1.3 * 0.65)
    and close(sum(_rnm["per_type_health"].values()), _rnm["health"])
    and close(_rnm["weapon_eff"]["damage"]["total"], 170),
)
_rnmodbase = copy.deepcopy(_rnms)
_rnmodbase["form"] = "base"
_rnconverted = copy.deepcopy(_rnw)
_rnconverted["damage"]["impact"] = 0.0
_rnconverted["damage"]["puncture"] = 170.0
_rncontrol = reference.calculate(_rnmodbase, _rnconverted)
check(
    "Ruvox 基伤与元素MOD数值等于同分布普通面板，灵化不额外增加伤害桶",
    _rnm["per_type_health"] == _rncontrol["per_type_health"]
    and _rnm["crit_cc"] == _rncontrol["crit_cc"]
    and _rnm["crit_cm"] == _rncontrol["crit_cm"],
)
with patch.object(
    reference, "_load_co_behavior", return_value={_rnkey: {"incarnon": "independent"}}
):
    _, _, _rnco = _melee_calc("Ruvox", "灵化", "压迫点", "异况超量", "异常2")
    _, _, _rnnomod = _melee_calc("Ruvox", "灵化")
    check(
        "Ruvox 灵化CO仍用普通攻击base桶：压迫点120+CO160合成3.8",
        close(_rnco["health"], _rnnomod["health"] * 3.8),
    )
_rnsaved, _rnwsaved = copy.deepcopy(_rnms), copy.deepcopy(_rnw)
check(
    "Ruvox 灵化同份spec重复复算不累计，入参spec和原武器逐值不变",
    reference.calculate(_rnms, _rnw) == reference.calculate(_rnms, _rnw)
    and _rnms == _rnsaved
    and _rnw == _rnwsaved,
)
with patch.object(reference, "_weapon_attacks_rec", return_value={"segments": [_melee_segment]}):
    _, _, _rnseg = _melee_calc("Ruvox", "灵化")
    check("Ruvox 灵化不混入结构化附带段、震地或重击震地", not _rnseg["modes"])


def _native_rejected(result):
    return (
        result.get("ok") is False
        and bool(result.get("error"))
        and any("\u4e00" <= c <= "\u9fff" for c in result["error"])
        and not {"health", "shield", "dps", "fire_rate", "weapon_eff", "modes"}.intersection(result)
    )


for _rnarg in ("冲击90", "穿刺90", "切割90", "重创", "螺钻打击", "败兴虐杀"):
    _rnps, _, _rnpr = _melee_calc("Ruvox", "灵化", _rnarg)
    check(
        f"Ruvox 灵化真实解析物理输入 {_rnarg} 明确拒绝且不输出伤害数字",
        any(_rnps["physical"].values()) and _native_rejected(_rnpr),
        str(_rnpr),
    )
for _rnarg, _rnfield in (
    ("平衡配重", "physical_convert"),
    ("重击", "heavy"),
    ("进化射速", "evo_keys"),
):
    _rnxspec, _, _rnx = _melee_calc("Ruvox", "灵化", _rnarg)
    check(
        f"Ruvox 灵化不支持 {_rnarg} 时友好拒绝，不退回基础输出",
        bool(_rnxspec[_rnfield]) and _native_rejected(_rnx),
        str(_rnx),
    )
for _rnphys in ({"impact": -30.0}, {"puncture": -30.0}, {"slash": -30.0}):
    _rnriven = copy.deepcopy(_rnis)
    _rnriven["physical"] = _rnphys
    check(
        f"Ruvox 紫卡等价负物理spec {_rnphys} 同样拒绝",
        _native_rejected(reference.calculate(_rnriven, _rnw)),
    )
_rnzero = copy.deepcopy(_rnis)
_rnzero["physical"] = {"impact": 0, "puncture": 0, "slash": 0}
check("Ruvox 零物理词条不误拒绝", reference.calculate(_rnzero, _rnw)["ok"])
_rncard = "\n".join(reference.card_lines(_rnw, _rnis, _rni, []))
check(
    "Ruvox 灵化卡注明已激活与普通攻击/物理词条/重击/震地/尖刺/进化攻速/时长边界",
    all(
        word in _rncard
        for word in (
            "已激活",
            "普通攻击",
            "物理",
            "重击",
            "震地",
            "尖刺",
            "进化",
            "攻速",
            "持续时间",
        )
    ),
    _rncard,
)
check(
    "Ruvox 灵化卡面主段明确普通攻击，不误报含多段合并",
    "灵化普通攻击" in _rncard and "含多段合并" not in _rncard,
    _rncard,
)
_arrow_spec, _arrow_w, _arrow_r = _melee_calc("Ruvox", "灵化", "狂暴")
_arrow_card = "\n".join(reference.card_lines(_arrow_w, _arrow_spec, _arrow_r, []))
check(
    "射速比较采用随包字体已有箭头，避免缺字方框",
    "0.65 → 0.85" in _arrow_card and "▸" not in _arrow_card,
    _arrow_card,
)

# 2026-10-31 前端收尾：卡面不漏游戏富文本标记；来源写 wiki 页面标题（无下划线）⇒ 可走 QQ Markdown
from core.render import card_markdown  # noqa: E402

for _q in ("伊格尼斯 幻纹 毒气", "绝路 对 重机枪手 150级 爆头", "Lex Prime 爆头 病毒10 剥甲"):
    _sp, _tk = dc.parse_args(_q.split())
    _w, _a = dc.find_weapon(" ".join(_tk))
    _res = reference.calculate(_sp, _w)
    _ls = reference.card_lines(_w, _sp, _res, _a)
    check(
        f"卡面无 <DT_…> 标记与下划线页名：{_q}",
        not any("<DT_" in x or "_" in x for x in _ls),
        str(_ls),
    )
    check(
        f"伤害卡可转 QQ Markdown：{_q}",
        card_markdown("伤害", _ls, reference.card_footer(_w, _res)) is not None,
    )

for _alias, _expected in (
    ("布莱顿 \uff30版", "Braton Prime"),
    ("Braton P", "Braton Prime"),
    ("棱镜 空刃", "Prisma Skana"),
    ("弧电离子枪 Tenet", "Tenet Arca Plasmor"),
):
    _spec, _name = dc.parse_args(_alias.split() + ["对", "重型机枪手", "膛线"])
    _weapon, _ = dc.find_weapon(" ".join(_name))
    check(
        f"分词保留武器变体：{_alias}",
        (_weapon or {}).get("name") == _expected and not _spec["unknown"],
        str((_name, _spec["unknown"])),
    )
_miss, _name = dc.parse_args(["安培克斯", "P", "膛线"])
check(
    "显式指定不存在的 Prime，保留完整名称用于报错",
    _name == ["安培克斯 P"] and dc.find_weapon(" ".join(_name))[0] is None and not _miss["unknown"],
    str(_name),
)

from core.commands.wiki_misc import WikiMiscCommands  # noqa: E402
from core.i18n import use_lang  # noqa: E402
from core.parser import parse  # noqa: E402

for _lang, _command, _heading, _examples in (
    (
        "zh",
        "伤害",
        "◆ 其它",
        ("距离20米", "散布", "关闭散布", "剥甲40%", "元素剥甲50%", "连击档位3"),
    ),
    (
        "en",
        "damage",
        "◆ Other",
        (
            "distance=20m",
            "modelSpread=true",
            "modelSpread=false",
            "armourStrip=40%",
            "elementalArmourStrip=50%",
            "comboTier=3",
        ),
    ),
):
    with use_lang(_lang):
        _help = WikiMiscCommands()._damage_reply(parse(_command), can_actions=True)
    _start = _help.lines.index(_heading)
    _other = "\n".join(_help.lines[_start:])
    for _example, _expected in zip(
        _examples,
        (
            ("distance", 20.0),
            ("modelSpread", True),
            ("modelSpread", False),
            ("armourStrip", 0.4),
            ("elementalArmourStrip", 0.5),
            ("comboTier", 3),
        ),
    ):
        _placeholder = re.sub(r"\d+(?:\.\d+)?", "N", _example)
        check(
            f"伤害帮助 {_lang} 给出可解析的 {_placeholder}",
            _placeholder in _other and dc.combat_option(_example.casefold()) == _expected,
            _other,
        )
    check(f"伤害帮助 {_lang} 保留示例按钮", len(_help.actions) == 1)


def _cold_load_checks():
    import threading
    from concurrent.futures import ThreadPoolExecutor

    reading, release, lookup_started = threading.Event(), threading.Event(), threading.Event()
    read = Path.read_text
    loads = []

    def slow_read(path, *args, **kwargs):
        if path.name == "damage_faction.json":
            loads.append(path.name)
            reading.set()
            assert release.wait(3)
        return read(path, *args, **kwargs)

    def lookup_mods():
        lookup_started.set()
        return dc._load()["mods"]

    with (
        patch.object(dc, "_cache", {}),
        patch.object(Path, "read_text", slow_read),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        first = pool.submit(dc._load)
        try:
            assert reading.wait(2)
            second = pool.submit(lookup_mods)
            assert lookup_started.wait(1)
            check("两线程首次读取期间全局缓存保持空", dc._cache == {})
        finally:
            release.set()
        check(
            "交错预热只加载一次且两线程拿到同一完整 MOD 表",
            second.result(2) is first.result(2)["mods"]
            and bool(dc._cache["mods"])
            and len(loads) == 1,
        )

    def failed_read(path, *args, **kwargs):
        if path.name == "damage_faction.json":
            raise OSError("派系表暂时不可读")
        return read(path, *args, **kwargs)

    with patch.object(dc, "_cache", {}):
        with patch.object(Path, "read_text", failed_read):
            try:
                dc._load()
            except OSError:
                check("必需表失败后未发布半成品", dc._cache == {})
            else:
                check("必需表读取失败应传给调用方", False)
        tables = dc._load()
        check(
            "下一次重读恢复全部表",
            all(tables[k] for k in ("weapons", "fac_table", "mods", "enemies", "mods_extra")),
        )


_cold_load_checks()


def _shared_damage_tables():
    from tempfile import TemporaryDirectory
    from core import api_client, loadout_ocr, paths, riven_pools

    weapon = dc.find_weapon_exact("Braton")
    seed = paths.load_table("weapons_stats.json")
    assert dc._load()["weapons"] is seed
    assert weapon is seed[weapon["uniqueName"].lower()] is riven_pools._load_weapons()["braton"][0]
    raw = paths.load_table("mods_stats.json")
    assert loadout_ocr.mods_payload()["mods"] is raw["mods"]
    assert dc.find_mod_exact("膛线")["levels"] is loadout_ocr.match_mod("膛线")[0]["levels"]
    assert (
        "numeric" not in raw["mods"]["serration"] and "calculable" not in raw["mods"]["serration"]
    )
    with TemporaryDirectory() as tmp:
        for revision in ("first", "second"):
            with patch.object(paths, "_RUN", Path(tmp) / revision):
                path = paths.write_path("weapons_stats.json")
                old = None
                for name in (revision, revision + " replaced"):
                    paths.atomic_write_text(
                        path, json.dumps({"asset": {"name": name, "zh": "测试枪"}})
                    )
                    row = dc.find_weapon_exact(name)
                    assert (
                        row
                        is dc._load()["weapons"]["asset"]
                        is riven_pools._family_weapons([name])[0]
                    )
                    assert api_client._en_name_of_zh("测试枪") == name
                    if old:
                        assert dc.find_weapon_exact(old) is None
                    old = name
                mod_path = paths.write_path("mods_stats.json")
                mod_path.write_text(
                    json.dumps({"mods": {"fixture": {"name": name, "effects": {"reload_pct": 5}}}})
                )
                effect = dc.find_mod_exact(name)["effects"]
                assert effect is loadout_ocr.match_mod(name)[0]["effects"]
                assert effect == {"reload_pct": 5}
                mod_path.write_text("{")
                assert dc.find_mod_exact(name) is None
                assert loadout_ocr.mods_payload()["mods"] is raw["mods"]
                path.unlink()
                assert dc.find_weapon_exact("Braton") is weapon


def _card_readonly_results():
    weapon = dc.find_weapon_exact("Braton")
    spec, _ = dc.parse_args(["Braton", "膛线", "灵化"])
    saved = copy.deepcopy(spec)
    result = reference.calculate_for_card(spec, weapon)
    assert result["mods"][0] is spec["mods"][0]
    assert result == reference.calculate(spec, weapon) == reference.calculate_for_card(spec, weapon)
    assert (
        result["form_kind"]
        != reference.calculate_for_card({**spec, "form": "base"}, weapon)["form_kind"]
    )
    assert spec == saved
    public = reference.calculate(spec, weapon)
    public["mods"][0]["levels"].clear()
    public["mods"][0]["effects"].clear()
    public["weapon_eff"]["attacks"].clear()
    public["notes"].append("调用方注释")
    assert spec == saved and reference.calculate_for_card(spec, weapon) == result
    assert dc.find_mod_exact("膛线")["levels"] and dc.find_weapon_exact("Braton")["attacks"]
    assert "调用方注释" not in result["notes"]
    # 全部随包 MOD 元数据逐张对拍公开和内部结果，包括只能识名的卡。
    for mod in dc._load()["mods"].values():
        trial, _ = dc.parse_args([mod["name"]])
        assert trial["mods"][0] is mod
        assert reference.calculate_for_card(trial, weapon) == reference.calculate(trial, weapon), (
            mod["name"]
        )


def _named_mod_validation():
    from core.commands.wiki_misc import WikiMiscCommands
    from core.parser import parse

    owner = WikiMiscCommands()
    for cards, note, bonus in (
        (["压迫点"], "不适用", 0),
        (["膛线", "Serration"], "重复", 165),
        (["膛线", "并合 膛线"], "互斥", 165),
        (["Metamorphic Magazine"], "不适用", 0),
    ):
        spec, _ = dc.parse_args(["布莱顿", *cards, "基伤25"])
        assert spec["base_dmg"] == 25 + bonus
        assert any(note in line for line in spec["notes"])
        weapon, request = owner._damage_reply(parse("伤害 布莱顿 " + " ".join(cards)))
        assert weapon["name"] == "Braton"
        assert len(request["mods"]) == len(cards)
    for name, mod in (
        ("MK1-Braton", "膛线"),
        ("Kohm", "抵近射击"),
        ("Kohmak", "Hornet Strike"),
        ("Fang Prime", "Amar's Contempt"),
        ("Karyst Prime", "Covert Lethality"),
        ("Prisma Gorgon", "Metamorphic Magazine"),
        ("Paris Prime", "Bhisaj-bal"),
    ):
        spec, _ = dc.parse_args([name, mod])
        assert [m["name"] for m in spec["mods"]] == [dc.resolve_mod(mod)["name"]], (name, mod)
    spec, _ = dc.parse_args(["Paris", "Bhisaj-bal"])
    assert not spec["mods"]
    spec, _ = dc.parse_args(["Skana", "Covert Lethality"])
    assert not spec["mods"]
    spec, _ = dc.parse_args(["Lenz", "Split Flights", "Split Chamber", "满镀层"])
    assert spec["multishot"] == 90 and not spec["galv_applied"]


def _named_cycle_mods():
    weapon = dc.find_weapon_exact("Braton")
    for cards, mag, reload, elements in (
        (["爆发装填", "弹匣增幅"], 59, 2 / 1.30, {}),
        (["腐败弹匣"], 75, 2 / 0.67, {}),
        (["野火", "辐能装填"], 54, 2 / 1.40, {"heat": 60, "radiation": 60}),
        (["爆发装填", "弹匣增幅", "赋能", "主要·无情"], 59, 2 / 1.60, {}),
    ):
        spec, _ = dc.parse_args(["布莱顿", *cards])
        result = reference.calculate(spec, weapon)
        assert result["pools"] == elements
        assert result["magazine"] == mag and close(result["reload"], reload)
        firing = mag / result["fire_rate_eff"]
        assert close(result["dps_sustained"], result["dps"] * firing / (firing + reload))
        lines = "\n".join(reference.card_lines(weapon, spec, result))
        assert "弹匣容量" in lines and "装填速度" in lines
        assert "爆发装填（未计入）" not in lines and "弹匣增幅（未计入）" not in lines


def _u45_tau_and_data_updates():
    from core import damage_engine as de_mod
    from core import i18n as _i18n

    # 1. 45.0.2 新武器可检索
    for q, expect_en in (
        ("锐铁 Prime", "Rauta Prime"),
        ("金璃剑 Prime", "Vitrica Prime"),
        ("万噩", "Vondar"),
        ("达博姆", "Dabormu"),
        ("阴晴", "Rain & Shine"),
        ("破核", "Corecracker"),
    ):
        w, _ = dc.find_weapon(q)
        check(
            f"U45 新武器 {q} -> {expect_en}", w is not None and w.get("name") == expect_en, repr(w)
        )

    # 2. 45.0.2 物理 MOD 改版与新 MOD
    pc = dc.resolve_mod("穿甲口径")
    cc = dc.resolve_mod("连续冲击")
    ff = dc.resolve_mod("尖牙连射")
    sr = dc.resolve_mod("感知弹壳")
    ci = dc.resolve_mod("腐蚀扳机")
    check(
        "U45 物理卡改版数值（穿甲口径 180%/+1层、连续冲击 180%+60%基伤、尖牙连射 180%+45%持续）",
        pc["effects"]["physical"]["puncture"] == 180.0
        and any("Puncture Status by +1" in c for c in pc["effects"].get("conditional") or ())
        and cc["effects"]["physical"]["impact"] == 180.0
        and cc["effects"]["base_dmg"] == 60.0
        and ff["effects"]["physical"]["slash"] == 180.0
        and ff["effects"]["status_duration"] == 45.0,
    )
    check(
        "U45 新卡（感知弹壳 Tau 90%、腐蚀扳机 腐蚀 60% + 射速 40%）",
        sr["effects"]["elements"]["tau"] == 90.0
        and ci["effects"]["elements"]["corrosive"] == 60.0
        and ci["effects"]["fire_rate"] == 40.0,
    )

    # 3. 45.0.2–45.0.5 新武器赋能（含 45.0.3 改名与旧名兼容、45.0.4 Shotgun Chipflip 重做）
    for arc_q in (
        "主要·影击",
        "霰弹·逆转",
        "霰弹枪逆转",
        "主要·衰变",
        "主要·衰弱",
        "次要·英勇",
        "近战·灾祸",
    ):
        a = dc.find_arcane(arc_q)
        check(f"U45 新赋能 {arc_q}", a is not None, repr(a))
    chipflip = dc.find_arcane("霰弹·逆转")
    check(
        "Shotgun Chipflip 45.0.4/45.0.5 重做为 +150% 暴率/暴伤 5s（新旧中文名均命中）",
        chipflip is not None
        and chipflip["name"] == "Shotgun Chipflip"
        and chipflip["zh"] == "霰弹·逆转"
        and dc.find_arcane("霰弹枪逆转", exact=True) == chipflip
        and "+150% Critical Hit Chance for 5s." in chipflip["effects"]["conditional"][0]
        and "+150% Critical Hit Damage for 5s" in chipflip["effects"]["conditional"][1]
        and len(chipflip["levels"]) == 6
        and all(
            f"with {8 - rank} pellets: +150% Critical Hit Chance for 5s." in level["conditional"][0]
            for rank, level in enumerate(chipflip["levels"])
        ),
        repr(chipflip),
    )

    from core import portable_riven
    from unittest.mock import patch

    darkshot = dc.find_arcane("主要·影击")
    # 45.0.2 发行说明 portable-rust-e2aef55bf17e5ade，按实测全等级固定 4 秒。
    engine_seconds = (4, 4, 4, 4, 4, 4)
    check(
        "Primary Darkshot 官方满级 24s，独立引擎全等级按实测 4s 模拟",
        darkshot["name"] == "Primary Darkshot"
        and "24 seconds" in darkshot["effects"]["conditional"][0]
        and len(darkshot["levels"]) == len(engine_seconds)
        and all(
            f"for {duration * (rank + 1)} seconds." in level["conditional"][0]
            for rank, (level, duration) in enumerate(zip(darkshot["levels"], engine_seconds))
        ),
    )
    for lang, labels in (
        ("zh", ["束缚", "穿骨", "撕裂"]),
        ("en", ["Bind", "Marrow", "Rend"]),
        ("tc", ["束縛", "鑽鑿", "撕裂"]),
    ):
        with _i18n.use_lang(lang), patch.object(_i18n, "uses_tc_pack", return_value=lang == "tc"):
            for labeler in (dc._ty, portable_riven.damage_type_label):
                check(
                    lang + " " + labeler.__name__ + " Tau 复合元素",
                    [labeler(k) for k in ("tau_impact", "tau_puncture", "tau_slash")] == labels,
                )
    # 4. Tau-物理复合规则（对齐 wfsim 29e9957b8）
    base_ips = {"impact": 20.0, "puncture": 30.0, "slash": 50.0}
    spec_pure_tau, _ = dc.parse_args(["Braton", "感知弹壳"])
    pt_pure, _, _, _ = dc._hit_from_damage(
        base_ips, 100.0, spec_pure_tau, {}, "Grineer", 0.0, 1.0, 1.0, quantize=False
    )
    check(
        "U45 Tau 复合：只装感知弹壳无物理卡时保留纯 Tau",
        "tau" in pt_pure and close(pt_pure["tau"], 90.0) and "tau_slash" not in pt_pure,
        repr(pt_pure),
    )

    spec_rend, _ = dc.parse_args(["Braton", "感知弹壳", "尖牙连射"])
    pt_rend, _, _, _ = dc._hit_from_damage(
        base_ips, 100.0, spec_rend, {}, "Grineer", 0.0, 1.0, 1.0, quantize=False
    )
    check(
        "U45 Tau 复合：感知弹壳 + 尖牙连射 -> 撕裂（tau_slash = 50*(1+1.8) + 90 = 230）",
        "tau_slash" in pt_rend
        and "tau" not in pt_rend
        and "slash" not in pt_rend
        and close(pt_rend["tau_slash"], 230.0),
        repr(pt_rend),
    )

    spec_order, _ = dc.parse_args(["Braton", "连续冲击", "尖牙连射", "感知弹壳"])
    pt_order, _, _, _ = dc._hit_from_damage(
        base_ips, 100.0, spec_order, {}, "Grineer", 0.0, 1.0, 1.0, quantize=False
    )
    # 连续冲击自带 +60% 基伤 -> after_base = 1.6; impact = 20*1.6*2.8 = 89.6; tau = 100*1.6*0.9 = 144.0 -> tau_impact = 233.6
    check(
        "U45 Tau 复合：多张物理卡按槽位顺序取第一张（连续冲击先于尖牙连射 -> 束缚 + 纯切割）",
        "tau_impact" in pt_order
        and "slash" in pt_order
        and "tau" not in pt_order
        and close(pt_order["tau_impact"], 233.6),
        repr(pt_order),
    )

    spec_no_phys, _ = dc.parse_args(["Ignis", "尖牙连射", "感知弹壳"])
    pt_no_phys, _, _, _ = dc._hit_from_damage(
        {"heat": 100.0}, 100.0, spec_no_phys, {}, "Grineer", 0.0, 1.0, 1.0, quantize=False
    )
    check(
        "U45 Tau 复合：武器无对应基础物理时保留纯 Tau",
        "tau" in pt_no_phys and "tau_slash" not in pt_no_phys and close(pt_no_phys["tau"], 90.0),
        repr(pt_no_phys),
    )

    # 5. 引擎面板支持束缚 / 穿骨 / 撕裂多语言展示
    zh_lines = de_mod._panel_damage_lines(
        {"DT_TAU_IMPACT": 100.0, "DT_TAU_PUNCTURE": 200.0, "DT_TAU_SLASH": 300.0}, 600.0, 1.0
    )
    check(
        "U45 引擎面板中文展示 束缚 / 穿骨 / 撕裂",
        any("束缚" in ln and "穿骨" in ln and "撕裂" in ln for ln in zh_lines),
        repr(zh_lines),
    )
    with _i18n.use_lang("en"):
        en_lines = de_mod._panel_damage_lines(
            {"DT_TAU_IMPACT": 100.0, "DT_TAU_PUNCTURE": 200.0, "DT_TAU_SLASH": 300.0}, 600.0, 1.0
        )
        check(
            "U45 引擎面板英文展示 Bind / Marrow / Rend",
            any("Bind" in ln and "Marrow" in ln and "Rend" in ln for ln in en_lines),
            repr(en_lines),
        )


_shared_damage_tables()
_card_readonly_results()
_named_mod_validation()
_named_cycle_mods()
_u45_tau_and_data_updates()

if FAILED:
    print(f"\n失败 {len(FAILED)} 项：{FAILED}")
    sys.exit(1)
print("\n全部通过 ✔")
