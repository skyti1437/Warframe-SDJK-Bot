# -*- coding: utf-8 -*-
"""奸商（Baro Ki'Teer）预测：数据、口径与卡片排版。

维护者 2026-09-18 反馈「奸商预测好像没汉化」+「排版可以借鉴、注意颜色运用」，
本测试守住三件事：

1. 预测口径 —— `score = 已静默次数 ÷ 历史平均间隔`，且**必须剔除早停售的**
   （第一版按纯比值排序，第一名是「均隔 1 次却静默 23 次」的皮肤 —— 那是
   不会再来了，不是快来了）。
2. 汉化 —— 物品名走 DE 官方双语词表（`core/data/baro_names_zh.json`），
   覆盖率必须有底线；大类（MOD/武器/装饰…）必须全中文。
3. 排版/颜色 —— 每行 `序号 + [大类] + 名称 + 杜卡德`；大类标签必须是
   `render.GROUP_CHIP_COLOR` 认识的（否则渲染时不会被染成芯片色）；
   正文里不能出现 markdown 的 `**`（卡片不吃 markdown，会原样显示）。
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import baro, formatters as fmt  # noqa: E402
from core import render as R  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(f"  {'✓' if cond else '✗'} {name}" + (f"   {extra}" if extra and not cond else ""))
    if not cond:
        _fails.append(name)


print("=== 一、数据完整性 ===")
db = json.loads((ROOT / "core/data/baro_history.json").read_text(encoding="utf-8"))
vs, items = db.get("visits") or [], db.get("items") or {}
check("baro_history.json 有到访记录", len(vs) > 100, f"visits={len(vs)}")
check("baro_history.json 有物品（>400）", len(items) > 400, f"items={len(items)}")
check("到访日期升序", vs == sorted(vs), f"{vs[:2]}…{vs[-2:]}")
check(
    "每件物品的上架索引都在 visits 范围内",
    all(all(0 <= i < len(vs) for i in (r.get("v") or [])) for r in items.values()),
)

print("\n=== 二、预测口径 ===")
rows = baro.predict(8)
check("predict 返回结果", len(rows) >= 5, f"rows={len(rows)}")
check(
    "score = silent / gap（可复算）",
    all(abs(r["score"] - round(r["silent"] / r["gap"], 2)) < 0.03 for r in rows),
    str([(r["silent"], r["gap"], r["score"]) for r in rows[:3]]),
)
check(
    "候选都带了 max_gap（停售判据可复算）",
    all(isinstance(r.get("max_gap"), int) and r["max_gap"] > 0 for r in rows),
)
check(
    "停售嫌疑（静默 > 历史最长间隔×2 且 score>3）已被剔除",
    all(not (r["silent"] > r["max_gap"] * 2 and r["score"] > 3.0) for r in rows),
    str([(r["name"], r["silent"], r["max_gap"], r["score"]) for r in rows[:3]]),
)
check(
    "候选中不含已停售的超长静默项（silent/gap 不应远大于 1）",
    all(r["score"] <= 3.0 for r in rows),
    str([(r["name"], r["score"]) for r in rows[:5]]),
)
# 排序口径：|score - 1| 升序（越接近 1 越「按自己的节奏该来了」），
# 同分时更常上架的优先 —— 不是简单地按 score 降序
check(
    "按 |score-1| 升序（越接近 1 越该来）",
    [round(abs(r["score"] - 1), 2) for r in rows]
    == sorted(round(abs(r["score"] - 1), 2) for r in rows),
)
check(
    "每行带 last/silent/gap/ducats 字段",
    all({"name", "last", "silent", "gap", "ducats", "group"} <= set(r) for r in rows),
)

print("\n=== 三、汉化 ===")
zh = json.loads((ROOT / "core/data/baro_names_zh.json").read_text(encoding="utf-8"))
hit = sum(1 for n in items if zh.get(n))
rate = hit * 100 // max(len(items), 1)
check("官方简中名覆盖率 ≥ 90%", rate >= 90, f"{hit}/{len(items)} = {rate}%")
check("映射里没有空值", all(v.strip() for v in zh.values()))
check(
    "映射的中文名不含未替换的英文占位（除专名）",
    all(sum(c.isascii() and c.isalpha() for c in v) < len(v) for v in list(zh.values())[:50]),
)
cand_zh = [r for r in baro.predict(60) if zh.get(r["name"])]
check(
    "预测候选的中文覆盖 ≥ 90%",
    len(cand_zh) * 100 // max(len(baro.predict(60)), 1) >= 90,
    f"{len(cand_zh)}/{len(baro.predict(60))}",
)
# 大类只允许这几种（MOD 官方简中就是写 "MOD"，属例外，不是没汉化）
check(
    "大类名都在既定集合内（MOD 是官方写法，非残留英文）",
    {r["group"] for r in rows} <= {"MOD", "武器", "遗物", "装饰", "外观", "其他"},
    str([r["group"] for r in rows]),
)
check(
    "type_cn 已中文化（Primed Mod → 主要 MOD）",
    baro.type_cn("Primed Mod (Rifle)") == "主要 MOD（步枪）",
    baro.type_cn("Primed Mod (Rifle)"),
)

# ★ 2026-10-16（第十五批 B3）：历史库里出现的每种类型都要有中文名（缺则卡面露英文）；空战武器归武器组
import json as _json  # noqa: E402

_hist_types = {
    v.get("t")
    for v in _json.loads(
        (ROOT / "core" / "data" / "baro_history.json").read_text(encoding="utf-8")
    )["items"].values()
    if v.get("t")
}
_unmapped = sorted(t for t in _hist_types if t not in baro.TYPE_CN)
check("历史库全部类型都有中文名（wiki 新增类型时这里会报）", not _unmapped, str(_unmapped))
check(
    "Weapon (Archwing) → 空战武器、归武器组",
    baro.type_cn("Weapon (Archwing)") == "空战武器"
    and baro.group_of("Weapon (Archwing)") == "武器",
)

print("\n=== 四、卡片排版与颜色 ===")
title, lines = fmt.fmt_baro_predict(
    rows, "2026-09-25", len(vs), baro.last_visit() or "", names_zh=zh
)
check("标题标注「推测」", "推测" in title, title)
check("首行给出来访节奏与样本量", any("次到访" in ln for ln in lines), str(lines[:2]))
check(
    "每件物品两行（主行 + 缩进取据行）",
    len(lines) >= len(rows) * 2,
    f"lines={len(lines)} rows={len(rows)}",
)
# ★ 2026-10-11 第二步改版：主行不再带序号「N.」（序号会让斑马纹/列对齐判成编号行），
#   改为「· [大类]　名称　杜卡德」的列表项；护栏改为「每件物品都有一条含杜卡德的主行」。
check(
    "主行含大类芯片与杜卡德（每件一条）",
    sum(1 for ln in lines if ln.startswith("· [") and "杜卡德" in ln) == len(rows),
    str(lines[:6]),
)
check("末尾声明「不是官方预测」", any("不是官方预测" in ln for ln in lines), str(lines[-3:]))
check(
    "正文不含 markdown 星号（卡片会原样显示）",
    not any("**" in ln for ln in lines),
    str([ln for ln in lines if "**" in ln][:2]),
)

groups_in_lines = set()
for ln in lines:
    for g in R.GROUP_CHIP_COLOR:
        if f"[{g}]" in ln:
            groups_in_lines.add(g)
check(
    "大类标签都是渲染层认识的颜色芯片",
    groups_in_lines and groups_in_lines <= set(R.GROUP_CHIP_COLOR),
    str(groups_in_lines),
)

# 颜色规则要能命中（否则等于没上色）
tok = R._TOKEN_RE
check("渲染层能把「75 杜卡德」切成 token（金色价格）", "杜卡德" in tok.pattern)
check("渲染层能把行首序号切成 token（暗金弱化）", r"\d+\." in tok.pattern)
check(
    "「杜卡德」token 命中金色规则",
    any(p.match("75 杜卡德") for p, _ in [(R.re.compile(r"^\d+\s*杜卡德$"), R.GOLD_BRIGHT)]),
)
check("序号 token 命中暗金规则", R.re.compile(r"^\d+\.$").match("8.") is not None)

print("\n=== 五、边界 ===")
t2, l2 = fmt.fmt_baro_predict([], "", 0, "", names_zh={})
check(
    "无数据时给可操作提示（不静默）",
    any("不可用" in ln for ln in l2) and any("build_baro_history" in ln for ln in l2),
    str(l2),
)
rows_en = [{key: value for key, value in r.items() if key != "name_cn"} for r in rows]
t3, l3 = fmt.fmt_baro_predict(rows_en, "", 0, "", names_zh={})
check(
    "缺中文映射时回落英文原名，不崩",
    bool(rows_en) and all(f"⟦w⟧{r['name']}⟦/w⟧" in "\n".join(l3) for r in rows_en),
)

print("\n=== 六、B11（2026-10-11）下次到访前推 + 静默同步 + 快照日期 ===")
from datetime import datetime as _dt, timezone as _tz  # noqa: E402

_last = baro.last_visit()
_now = _dt.fromisoformat(_last).replace(tzinfo=_tz.utc) + baro._period() * 1.6
_est = baro.next_visit_est(now=_now)
check(
    "快照过旧时下次到访按周期前推、不早于今天",
    _est is not None and _est >= _now.strftime("%Y-%m-%d"),
    f"{_est} vs {_now:%Y-%m-%d}",
)
for _dates in ([], ["坏日期"], [None], [123]):
    check(
        f"末次日期 {_dates!r} 无效时漏访次数未知",
        baro.missed_visits(_now, history={"visits": _dates}) is None,
    )
check("快照后已发生的到访计数（1.6 个周期 ⇒ 1 次）", baro.missed_visits(_now) == 1)
# 2026-10-17 宽限：到访开始后 3 天内不算「未收录」（健康提示用），卡片静默计数不受影响
from datetime import timedelta as _td  # noqa: E402

_start = _dt.fromisoformat(_last).replace(tzinfo=_tz.utc) + baro._period()  # 下一次到访开始
_g = baro.STALE_GRACE_HOURS
check("到访开始 1 天：不带宽限计 1 次", baro.missed_visits(_start + _td(days=1)) == 1)
check(
    "到访开始 1 天：带 3 天宽限计 0 次（wiki 还没来得及收录）",
    baro.missed_visits(_start + _td(days=1), grace_hours=_g) == 0,
)
check(
    "到访开始 4 天：带宽限也计 1 次（该提示了）",
    baro.missed_visits(_start + _td(days=4), grace_hours=_g) == 1,
)
check(
    "worldstate Activation 优先（DE 官方排期）",
    baro.next_visit_est(now=_now, activation="2099-01-02T13:00:00Z") == "2099-01-02",
)
check(
    "过去的 Activation（>48h 前）不采用，回落周期推算",
    baro.next_visit_est(now=_now, activation="2000-01-01T13:00:00Z") == _est,
)
_r0 = {r["name"]: r for r in baro.predict(60, extra_silent=0)}
from unittest.mock import patch  # noqa: E402

for bad_period in (0, -1, "bad", True):
    assert (
        baro.missed_visits(_now, history={"visits": ["2026-01-01"], "period_days": bad_period})
        is None
    )
with patch.object(baro, "_DB", {"visits": ["2026-01-01"], "period_days": 999_999_999}):
    assert baro.next_visit_est(_now) is None
with patch.object(
    baro,
    "_DB",
    {
        "visits": [f"2026-01-{i:02}" for i in range(1, 12)],
        "items": {
            "good": {"t": "Mod", "v": [0, 2, 4, 6]},
            "bad": {"t": "Mod", "v": [-1, 0, 2, 14]},
            "empty": None,
        },
    },
):
    assert [row["name"] for row in baro.predict(extra_silent=3)] == []
    assert [row["name"] for row in baro.predict(extra_silent=0)] == ["good"]
_r1 = {r["name"]: r for r in baro.predict(60, extra_silent=1)}
_both = [n for n in _r0 if n in _r1]
check(
    "静默次数同步 +N（快照后到访视为未上架）",
    _both and all(_r1[n]["silent"] == _r0[n]["silent"] + 1 for n in _both),
    str(_both[:3]),
)
_t6, _l6 = fmt.fmt_baro_predict(
    rows, "2026-10-16", len(vs), _last or "", names_zh=zh, snapshot="2026-09-24", missed=1
)
check(
    "卡面注明历史快照日期与未入库次数",
    any("历史记录快照：2026-09-24" in ln and "1 次到访未入库" in ln for ln in _l6),
    str(_l6[-2:]),
)

print()
if _fails:
    print(f"✗ {len(_fails)} 项失败: {_fails}")
    raise SystemExit(1)
print("✓ 奸商预测全部通过")
