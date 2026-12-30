# -*- coding: utf-8 -*-
"""裂隙筛选匹配 + 「不翻页单卡」守卫：python3 tests/test_fissure_filter.py

两件事，都是 2026-09-14 玩家报障：

**①「蹲 裂隙」设置了永远不触发。** 根因是字段口径不一致：
`de_worldstate._parse_fissures()` 写进字典的 `missionType` 是 **DE 官方简中**
（「捕获」「救援」「元素转换」…），而 `parse_fissure_filter()` 产出的是
**英文标准键**（capture / rescue / alchemy），`FissureFilter._match_one()`
却拿中文名去比英文键 —— 且**静默失败**（不报错、不写日志），于是
「蹲 裂隙 捕获」「蹲 裂隙 虚空歼灭」这类订阅一条都命中不了。
修法：`_CN_TO_MISSION` 补齐 DE 官方简中，`_match_one` 用
`FissureFilter._mission_keys()` 双向解析。

本文件第 1 组把「官方简中 → 英文键」的覆盖率冻成哨兵 —— DE 一旦加新任务类型，
这里立刻失败，逼着补表。

**② 裂隙卡不再翻页。** 维护者要求「别做翻页了，直接那几页内容都放一张截图上」，
`fmt_fissures(all_rows=True)` 一次输出全部；标题里不能再有「第 x/y 页」
（渲染层靠这个正则抽右上角页码芯片）。
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from unittest.mock import AsyncMock, patch
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import de_worldstate, i18n, render  # noqa: E402
from core.commands.daily import DailyCommands  # noqa: E402
from core.commands.dun import _en_rule_toks  # noqa: E402
from core.formatters import fmt_fissures  # noqa: E402
from core.push import PushDaemon  # noqa: E402
from core.store import Subscription  # noqa: E402
from core.parser import (  # noqa: E402
    _CN_TO_MISSION,
    parse,
    parse_fissure_filter,
)

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    print(
        f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  -> {detail}" if detail and not cond else "")
    )
    if not cond:
        FAILED.append(name)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _fix(
    node: str,
    mt: str,
    tier: str = "Lith",
    *,
    hard: bool = False,
    storm: bool = False,
    mins: int = 40,
) -> dict:
    """生产口径的裂隙字典：missionType 是**中文**（DE 官方简中）。"""
    return {
        "id": f"{node}-{mt}",
        "node": node,
        "missionType": mt,
        "tier": tier,
        "tierNum": 1,
        "isHard": hard,
        "isStorm": storm,
        "expiry": _iso(datetime.now(timezone.utc) + timedelta(minutes=mins)),
    }


# ---------------------------------------------------------------- ① 官方简中覆盖
_de = ROOT / "core" / "data" / "de"
_zh_tbl = json.loads((_de / "mission_types_zh.json").read_text(encoding="utf-8"))
_missing = sorted(
    {cn for cn in _zh_tbl.values() if isinstance(cn, str) and cn and cn not in _CN_TO_MISSION}
)
# ⚠️ 回归守卫（2026-09-17 线上事故）：core/formatters.py 里曾有**两个同名模块级
# 变量 `_TIER_ORDER`** —— 一个是本文件用的「英文纪元 → 序号」字典，另一个是
# 遗物按纪元分组用的中文元组；后者定义在后面，把前者**覆盖成元组**，于是
# fmt_fissures 在 `_TIER_ORDER.get(...)` 处崩 `'tuple' object has no attribute 'get'`，
# 线上「裂隙」指令直接报错。这里把两者类型焊死，并强制它们不同名。
from core import formatters as _F  # noqa: E402

check(
    "_TIER_ORDER 仍是「英文纪元→序号」字典（未被同名变量覆盖）",
    isinstance(_F._TIER_ORDER, dict) and _F._TIER_ORDER.get("Lith") == 0,
    f"type={type(_F._TIER_ORDER).__name__} value={_F._TIER_ORDER!r}",
)
check(
    "遗物分组顺序另立名字（元组），不再占用 _TIER_ORDER",
    isinstance(getattr(_F, "_RELIC_TIER_ORDER", None), tuple),
    f"={getattr(_F, '_RELIC_TIER_ORDER', None)!r}",
)


from core import display_values, parser  # noqa: E402
from core.worldstate import tiers as era  # noqa: E402

check(
    "先锋保留遗物名和排序，既不占用 T7 也不扩入九重天",
    _F._TIER_ORDER is era.ERA_ORDER
    and parser.TIER_CN is display_values.TIER_CN
    and parser.TIER_CN.get("Vanguard") == "先锋"
    and parser.TIER_CN.get("先锋") == "Vanguard"
    and de_worldstate.fissure_tier("VoidT7") == ("VoidT7", 0)
    and "t7" not in parser.TIER_T_ALIAS
    and list(era.STORM_TIERS) == ["T1", "T2", "T3", "T4"]
    and list(era.VOIDSTORM_TIER_CN.values()) == list(era.STORM_TIERS),
)


# 端到端冒烟：真实构造一条裂隙行，确认 fmt_fissures 能跑完（不只是导入不报错）
def _one_row() -> dict:
    return {
        "id": "smoke",
        "node": "Ananke（木星）",
        "missionType": "捕获",
        "tier": "Meso",
        "tierNum": 1,
        "isHard": False,
        "isStorm": False,
        "expiry": (datetime.now(timezone.utc) + timedelta(minutes=40)).isoformat(),
    }


try:
    _t_smoke, _l_smoke = fmt_fissures([_one_row()])
    _smoke_ok = "Ananke" in " ".join(_l_smoke)
except Exception as _exc:  # noqa: BLE001
    _t_smoke, _l_smoke, _smoke_ok = "", [], False
    check(f"fmt_fissures 端到端可跑（异常：{type(_exc).__name__}: {_exc}）", False)
else:
    check("fmt_fissures 端到端可跑且渲染出节点名", _smoke_ok, str(_l_smoke[:2]))


check("DE 官方简中任务名全部能反查回英文键", not _missing, str(_missing))


# 生产实测出现过的任务类型（抓自线上 33 条活跃裂隙）
_LIVE = [
    "捕获",
    "歼灭",
    "生存",
    "防御",
    "拦截",
    "破坏",
    "挖掘",
    "间谍",
    "救援",
    "移动防御",
    "中断",
    "虚空洪流",
    "虚空覆涌",
    "元素转换",
]
_unknown = [cn for cn in _LIVE if cn not in _CN_TO_MISSION]
check("线上出现过的任务类型全部可反查", not _unknown, str(_unknown))

# ---------------------------------------------------------------- ② 匹配（核心）
_CAP = _fix("Ananke（木星）", "捕获", "Meso")
_EXT = _fix("Xini（阋神星）", "歼灭")
_SUR = _fix("Tiwaz（谷神星）", "生存")
_RES = _fix("Odin（水星）", "救援", "Neo")
_ALC = _fix("Yuvarium（扎里曼）", "元素转换", "Axi")
_VCA = _fix("Circulus（月球）", "虚空覆涌", "Omnia")
_HARD_CAP = _fix("V（火星）", "捕获", hard=True)
_STORM = _fix("虚天神殿（地球比邻星域）", "", "Neo", storm=True)

for shown, terms in [
    ("Alator（火星）", ("暗猎区", "Alator")),
    ("Odin（水星）", ("奥丁号", "Odin")),
    ("Xini（阋神星）", ("Eris Mortem", "死之阋神星")),
    ("Akkad (Eris Mortem)", ("阋神星", "Eris")),
]:
    for query in terms:
        check(f"{shown} 无键跨语筛选 {query}", parse_fissure_filter(query).match({"node": shown}))
check("玩家报障规则「捕获」能命中捕获裂隙", parse_fissure_filter("捕获").match(_CAP))
_VOID_CAP = _fix("Ukko（虚空）", "捕获", "Meso")
check(
    "「虚空捕获」只收虚空星系（2026-09-14 二次报障后加地区限定）",
    parse_fissure_filter("虚空捕获").match(_VOID_CAP)
    and not parse_fissure_filter("虚空捕获").match(_CAP),
)
check(
    "「虚空歼灭」只收虚空星系歼灭",
    parse_fissure_filter("虚空歼灭").match(_fix("Belenus（虚空）", "歼灭"))
    and not parse_fissure_filter("虚空歼灭").match(_EXT),
)
check(
    "「虚空,捕获」两组任一命中（虚空或捕获均可）",
    parse_fissure_filter("虚空,捕获").match(_CAP)
    and parse_fissure_filter("虚空,捕获").match(_VOID_CAP),
)
check("「救援」能命中救援裂隙（DE 官方名，旧表写作营救）", parse_fissure_filter("救援").match(_RES))
check("旧叫法「营救」仍能命中救援裂隙", parse_fissure_filter("营救").match(_RES))
check("「元素转换」能命中（DE 官方名，旧表写作炼金）", parse_fissure_filter("元素转换").match(_ALC))
check(
    "「虚空覆涌」能命中（DE 官方名，旧表写作虚空级联）",
    parse_fissure_filter("虚空覆涌").match(_VCA),
)
check("旧叫法「虚空级联」仍能命中虚空覆涌裂隙", parse_fissure_filter("虚空级联").match(_VCA))
check(
    "带纪元的规则「古纪捕获」纪元也对得上",
    parse_fissure_filter("古纪捕获").match(_fix("Ananke（木星）", "捕获", "Lith"))
    and not parse_fissure_filter("古纪捕获").match(_CAP),
)
check(
    "「钢铁虚空生存」命中钢铁+虚空的生存（虚空是地区限定）",
    parse_fissure_filter("钢铁虚空生存").match(_fix("S（虚空）", "生存", hard=True))
    and not parse_fissure_filter("钢铁虚空生存").match(_SUR),
)
check(
    "「虚空覆涌」是任务名，不误触发虚空地区限定",
    parse_fissure_filter("虚空覆涌").match(_VCA)
    and parse_fissure_filter("虚空洪流").match(_fix("D（火卫二）", "虚空洪流")),
)
check("「普通捕获」不命中钢铁捕获", not parse_fissure_filter("普通捕获").match(_HARD_CAP))
check(
    "「九重天」只命中九重天裂隙",
    parse_fissure_filter("九重天").match(_STORM) and not parse_fissure_filter("九重天").match(_CAP),
)
# 反向
check("「捕获」不命中生存裂隙", not parse_fissure_filter("捕获").match(_SUR))
check("空规则命中全部", parse_fissure_filter("").match(_SUR))
# 英文口径（历史 fixture / 兜底路径）仍要能用
check(
    "英文 missionType 仍可匹配",
    parse_fissure_filter("捕获").match(
        {
            "node": "Teshub",
            "missionType": "Capture",
            "tier": "Lith",
            "isHard": False,
            "isStorm": False,
        }
    ),
)
check(
    "带 missionKey 的字典也认",
    parse_fissure_filter("捕获").match(
        {
            "node": "Teshub",
            "missionKey": "capture",
            "missionType": "捕获",
            "tier": "Lith",
            "isHard": False,
            "isStorm": False,
        }
    ),
)


_handler = DailyCommands()
_handler.page_size = 12
_handler.client = AsyncMock()
_daemon = PushDaemon(None, None, None, None)
_hepit = {
    "Node": "SolNode401",
    "MissionType": "MT_CAPTURE",
    "Modifier": "VoidT1",
    "Expiry": {"$date": _iso(datetime.now(timezone.utc) + timedelta(hours=1))},
}
for lang, query, display in (
    ("zh", "裂隙 虚空捕获", "神后塔（虚空）"),
    ("en", "fissure void capture -en", "Hepit (Void)"),
):
    with i18n.use_lang(lang):
        (row,) = de_worldstate._parse_fissures({"ActiveMissions": [_hepit]})
        _handler.client.fissures.return_value = [row]
        reply = asyncio.run(_handler._h_fissures(parse(query), None, "pc"))
        check(
            f"{lang} 查询命中 DE 虚空捕获",
            any(display in x for x in reply.lines if x.startswith("· ")),
        )
        rule = " ".join(_en_rule_toks("裂隙", parse(query).content))
        sub = Subscription("test", "pc", "裂隙", rule=rule, lang=lang)
        match = _daemon.filter_for(sub).match
        check(f"{lang} 订阅按节点星系匹配", match(row) and match(dict(row, node="Hepit")))
        check(f"{lang} 旧记录按节点后缀匹配", match(dict(row, nodeKey="")))
        (event_row,) = de_worldstate._parse_fissures(
            {"ActiveMissions": [{**_hepit, "Node": "EventNode27"}]}
        )
        assert event_row["node"] == ("虚空" if lang == "zh" else "Void")
        assert match(event_row) and not match(dict(event_row, node="Void Flood"))
        _handler.client.fissures.return_value = [event_row]
        event_reply = asyncio.run(_handler._h_fissures(parse(query), None, "pc"))
        assert any(event_row["node"] in line for line in event_reply.lines if line.startswith("· "))

_void = parse_fissure_filter("虚空")
for mission in ("Void Cascade", "Void Flood", "Void Armageddon"):
    check(
        f"{mission} 不代表虚空星系",
        not _void.match(
            {
                "node": "Test (Zariman)",
                "missionKey": mission.lower(),
                "missionType": mission,
            }
        ),
    )
check("节点表星系优先于显示后缀", not _void.match({"nodeKey": "SolNode1", "node": "Test (Void)"}))


# ---------------------------------------------------------------- ③ 不翻页单卡
def _many(n: int) -> list[dict]:
    tiers = ["Lith", "Meso", "Neo", "Axi", "Requiem", "Omnia"]
    mts = ["捕获", "歼灭", "生存", "防御", "拦截", "破坏"]
    return [
        _fix(f"节点{i}", mts[i % len(mts)], tiers[i % len(tiers)], mins=10 + i) for i in range(n)
    ]


_rows = _many(34)
_title, _lines = fmt_fissures(_rows, all_rows=True)
check("单卡模式标题不带页码", "第" not in _title and "/" not in _title, _title)
check("单卡模式标题给出总条数", "共34条" in _title, _title)
check(
    "单卡模式 34 条全在一张卡（+1 条排序说明）",
    # ★ 2026-10-11 第二步改版：裂隙行不再带序号「N.」，统一为「· 纪元　类型　节点…」列表行；
    #   护栏改为「34 条列表行 + 首尾节点都在」，语义不变（一条不少、都在同一张卡）。
    len([x for x in _lines if x.startswith("· ")]) == 34
    and any("节点0" in x for x in _lines if x.startswith("· "))
    and any("节点33" in x for x in _lines if x.startswith("· ")),
    str(len(_lines)),
)
check("单卡模式不写「-2 翻页」类提示", all("翻页" not in x for x in _lines))

_t2, _l2 = fmt_fissures(_rows, all_rows=True, flt=parse_fissure_filter("捕获").match, page=2)
check(
    "单卡模式下 page 参数被忽略（筛选仍在）",
    all("捕获" in x for x in _l2 if x and x[0].isdigit())
    and len([x for x in _l2 if x.startswith("· ")]) > 0,
    str(_l2[:3]),
)

# 用真实 PNG 绘制调用核对数据行、截断说明和 handler 的翻页提示。
with tempfile.TemporaryDirectory() as _folder:
    _renderer = render.ImageRenderer(Path(_folder))
    _original_text = render.ImageDraw.ImageDraw.text
    for total, cmd, shown in ((85, "裂隙", 85), (86, "裂隙", 84), (91, "裂隙 -2", 83)):
        _handler.client.fissures.return_value = _many(total)
        reply = asyncio.run(_handler._h_fissures(parse(cmd), None, "pc"))
        drawn = []

        def record_text(draw, xy, text, *args, **kwargs):
            drawn.append(text)
            return _original_text(draw, xy, text, *args, **kwargs)

        with patch.object(render.ImageDraw.ImageDraw, "text", record_text):
            png = _renderer.render(reply.title, reply.lines, reply.footer)
        body = "".join(drawn)
        rows = [line for line in reply.lines if line.startswith("· ")]
        expected_note = f"本卡只列前 {shown} 条"
        check(
            f"{cmd} · {total} 条：实际绘出 {shown} 行及对应提示",
            bool(png)
            and len(reply.lines) == render.MAX_BODY_LINES
            and len(rows) == shown
            and all(row.split("　")[2] in drawn for row in rows)
            and ((expected_note in body) if total > shown else ("本卡只列前" not in body))
            and ("无需翻页" in body) == ("-2" in cmd),
            repr((len(rows), drawn[-12:])),
        )

# 分页模式（默认）不受影响：其他列表类指令仍走翻页
_t4, _l4 = fmt_fissures(_many(34), page=2, page_size=12)
check("默认分页模式仍是第2/3页", "第2/3页" in _t4, _t4)
check("默认分页模式只出 12 条", len([x for x in _l4 if x.startswith("· ")]) == 12)


# ------------------------------------------------- T1–T6 档位别名（2026-10-03）
# 验收（硬标准 = 等价性）：T 写法与中文写法 groups 必须完全相等；
# 越界编号必须提示（不静默）；describe 档位段统一「中文名（Tn）」。
from core.de_worldstate import (  # noqa: E402
    _parse_fissures as _pf6,
    fissure_tier as _ft6,
)
from core.parser import (  # noqa: E402
    FISSURE_TIER_WORDS,
    TIER_T_ALIAS,
    contains_fissure_tier,
    fissure_tier_hint,
)

# 档位词判定（「蹲」用它自动判裂隙；口径：T1–T6 本身含裂隙语义）
check(
    "档位词判定：钢铁t5歼灭/T5/安魂/古纪/Ｔ５ ⇒ True；钢铁/火星/歼灭 ⇒ False",
    contains_fissure_tier("钢铁t5歼灭")
    and contains_fissure_tier("T5")
    and contains_fissure_tier("安魂")
    and contains_fissure_tier("古纪")
    and contains_fissure_tier("Ｔ５")
    and not contains_fissure_tier("钢铁")
    and not contains_fissure_tier("火星")
    and not contains_fissure_tier("歼灭"),
)

# ② T1..T6 ↔ fissure_tier 单一真源对拍
_ok6 = True
for _n, _en in enumerate(("Lith", "Meso", "Neo", "Axi", "Requiem", "Omnia"), 1):
    if not (
        _ft6(f"VoidT{_n}")[0] == _en
        and TIER_T_ALIAS[f"t{_n}"] == _en
        and f"t{_n}" in FISSURE_TIER_WORDS
    ):
        _ok6 = False
check("② T1..T6 ↔ fissure_tier 对拍（Lith/Meso/Neo/Axi/Requiem/Omnia）", _ok6)

# ① T 写法 ≡ 中文写法（groups 完全相等）
_p6a, _p6b = parse_fissure_filter("T5歼灭"), parse_fissure_filter("安魂歼灭")
check(
    "① 「T5歼灭」≡「安魂歼灭」（groups 完全相等）",
    _p6a.groups == _p6b.groups,
    f"{_p6a.groups} vs {_p6b.groups}",
)
_p6c, _p6d = parse_fissure_filter("钢铁T1生存"), parse_fissure_filter("钢铁古纪生存")
check(
    "① 「钢铁T1生存」≡「钢铁古纪生存」（groups 完全相等）",
    _p6c.groups == _p6d.groups,
    f"{_p6c.groups} vs {_p6d.groups}",
)

# ③ 回归：安魂/全能/T 不再退化成节点子串
check(
    "③ 安魂/全能/T 不再落 substr（曾静默永不命中）",
    "substr" not in parse_fissure_filter("安魂歼灭").groups[0]
    and "substr" not in parse_fissure_filter("全能歼灭").groups[0]
    and "substr" not in parse_fissure_filter("钢铁T1生存").groups[0],
)

# ④ 大小写 / 全角等价
check(
    "④ T5 / t5 / Ｔ５ 三者 groups 相等",
    parse_fissure_filter("T5歼灭").groups
    == parse_fissure_filter("t5歼灭").groups
    == parse_fissure_filter("Ｔ５歼灭").groups,
)

# ⑤ 越界编号 / 孤立 t ⇒ 明确提示（铁律 A：不静默）；合法 ⇒ 空串
_bad6 = ("T0歼灭", "T7歼灭", "T9歼灭", "t歼灭", "T5x歼灭", "5T歼灭", "T05歼灭", "t55歼灭")
_legal6 = (
    "T1歼灭",
    "T6捕获",
    "钢铁T3生存",
    "安魂歼灭",
    "全能歼灭",
    "t5歼灭",
    "Ｔ５歼灭",
    "钢铁防御",
)
check(
    "⑤ 越界/孤立 t 全部有提示（T0/T7/T9/t/T5x/5T/T05/t55）",
    all(fissure_tier_hint(x) for x in _bad6),
    str({x: fissure_tier_hint(x) for x in _bad6}),
)
check(
    "⑤ 合法输入提示为空串",
    all(not fissure_tier_hint(x) for x in _legal6),
    str({x: fissure_tier_hint(x) for x in _legal6}),
)

# ⑦ describe 档位段「中文名（Tn）」；不含档位规则输出保持原样
# ★ 2026-10-11 改断言：未写难度的组不再补「普通」（实际匹配不限难度，旧注脚与结果不符）；
#   显式写「普通」才输出「普通」。
check(
    "⑦ describe 输出「安魂（T5）」形式",
    parse_fissure_filter("T5歼灭").describe() == "歼灭安魂（T5）"
    and parse_fissure_filter("T6捕获").describe() == "捕获全能（T6）"
    and parse_fissure_filter("钢铁T1生存").describe() == "钢铁生存古纪（T1）",
    parse_fissure_filter("T5歼灭").describe(),
)
check(
    "⑦ 不含档位的规则输出：组内连写、组间写「或」（2026-10-16：旧「，」读着像「且」）",
    parse_fissure_filter("钢铁防御").describe() == "钢铁防御"
    and parse_fissure_filter("钢铁,防御").describe() == "钢铁 或 防御",
    parse_fissure_filter("钢铁,防御").describe(),
)
check(
    "⑦c 筛选串里的「裂隙 / 裂缝」不当节点名（连写不再变成永不命中的死订阅）",
    parse_fissure_filter("钢铁裂隙古纪").groups == [{"tiers": {"Lith"}, "hard": True}]
    and parse_fissure_filter("九重天裂缝").groups == [{"storm": True}]
    and parse_fissure_filter("虚空裂隙生存").describe() == "普通生存"
    and parse_fissure_filter("热美亚裂缝").groups == [{"substr": "热美亚"}],
    str(parse_fissure_filter("钢铁裂隙古纪").groups),
)
check(
    "⑦b 注脚与条件一致：未写难度不写「普通」，显式「普通」才写",
    parse_fissure_filter("生存").describe() == "生存"
    and parse_fissure_filter("普通生存").describe() == "普通生存"
    and parse_fissure_filter("普通 中断").describe() == "普通中断"
    and parse_fissure_filter("生存").match({"isHard": True, "missionType": "生存"}),
    parse_fissure_filter("生存").describe(),
)

# ⑥ 真实夹具对拍（tests/fixtures/de_worldstate.json 的 20 条 ActiveMissions）
_raw6 = json.loads((ROOT / "tests" / "fixtures" / "de_worldstate.json").read_text(encoding="utf-8"))
_fs6 = [f for f in _pf6(_raw6) if not f.get("isStorm")]
check(
    "⑥ 夹具 ActiveMissions 恰 20 条 / 钢铁 7 条",
    len(_fs6) == 20 and sum(1 for f in _fs6 if f.get("isHard")) == 7,
    f"{len(_fs6)} 条 / 钢铁 {sum(1 for f in _fs6 if f.get('isHard'))}",
)
_a6 = [f.get("node") for f in _fs6 if parse_fissure_filter("钢铁T1生存").match(f)]
_b6 = [f.get("node") for f in _fs6 if parse_fissure_filter("钢铁古纪生存").match(f)]
check("⑥ 「钢铁T1生存」≡「钢铁古纪生存」命中集合逐条相同", _a6 == _b6, f"{_a6} vs {_b6}")
# 夹具里真实存在的非空等价对（T3 有钢铁生存、T5 有防御、T6 有生存）
for _t6, _cn6, _lab6 in (
    ("钢铁T3生存", "钢铁中纪生存", "钢铁生存"),
    ("T5防御", "安魂防御", "防御"),
    ("T6生存", "全能生存", "生存"),
):
    _x6 = [f.get("node") for f in _fs6 if parse_fissure_filter(_t6).match(f)]
    _y6 = [f.get("node") for f in _fs6 if parse_fissure_filter(_cn6).match(f)]
    check(
        f"⑥ 「{_t6}」≡「{_cn6}」且命中非空（{_lab6}）", _x6 == _y6 and bool(_x6), f"{_x6} vs {_y6}"
    )
# 合成一条「钢铁古纪生存」：两种写法都必须命中（覆盖字面组合，夹具无此条）
_syn6 = _fix("S（虚空）", "生存", "Lith", hard=True)
check(
    "⑥ 合成钢铁古纪生存条：T1/中文两种写法都命中",
    parse_fissure_filter("钢铁T1生存").match(_syn6)
    and parse_fissure_filter("钢铁古纪生存").match(_syn6),
)

print()
if FAILED:
    print(f"共 {len(FAILED)} 项失败：{FAILED}")
    sys.exit(1)
print("全部通过 ✔")
