# -*- coding: utf-8 -*-
"""DE 官方 worldstate 适配层离线测试（用真实抓包样例）。"""

import json
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import de_worldstate as dw  # noqa: E402
from core.worldstate import nodes, vendors  # noqa: E402


def _region_names():
    zh, en = dw.nodes_zh(), dw._load("nodes_en.json")
    assert len(zh) == 372 and zh.keys() == en.keys()
    eris = {k for k, v in zh.items() if v["system"] == "死之阋神星"}
    assert len(eris) == 14 and eris == {k for k, v in en.items() if v["system"] == "Eris Mortem"}
    names = {
        "SolNode94": "阿波罗多罗斯号",
        "SolNode130": "神守号",
        "SolNode119": "卡洛里盆地",
        "SolNode12": "埃利翁基地",
        "SolNode108": "托尔斯泰号",
        "SolNode223": "波伊修斯陨石坑",
        "SolNode224": "奥丁号",
        "SolNode225": "水星号",
        "SolNode226": "万神殿号",
        "SolNode30": "奥林匹斯山",
        "SolNode113": "战神区",
        "SolNode46": "战矛基地",
        "SolNode68": "红谷号",
        "SolNode58": "赫拉斯撞击坑",
        "SolNode106": "暗猎区",
        "SolNode41": "祀谷区",
        "SolNode14": "复仇者战场",
        "SolNode16": "战皇区",
        "SolNode45": "祭星区",
        "SolNode36": "军管区",
        "ClanNode8": "卡迪什圣地",
        "SolNode99": "主战区",
        "SolNode65": "荧惑号",
        "ClanNode9": "红沙号",
        "SolNode11": "萨西斯高原",
        "SolNode904": "流沙号",
    }
    assert {k: zh[k]["name"] for k in names} == names
    assert [sum(zh[k]["system"] == system for k in names) for system in ("水星", "火星")] == [9, 17]
    assert dw.source_node_key("Akkad", "Eris") == dw.source_node_key("Akkad", "Eris Mortem") in eris


_region_names()


def _shared_language_keys():
    import os
    from tempfile import TemporaryDirectory
    from core import paths
    from core.commands import wiki_misc

    for prefix in ("name", "languages"):
        zh = dw._load_file(f"{prefix}_zh.json")
        en = dw._load_file(f"{prefix}_en.json")
        keys = {key: key for key in zh}
        common = [key for key in en if key in keys]
        assert common and all(key is keys[key] for key in common)

    key = "/lotus/batch8/language"
    with TemporaryDirectory() as tmp, patch.object(paths, "_RUN", Path(tmp)):
        zh_path = paths.write_path("de/name_zh.json")
        zh_path.write_text(json.dumps({key: "甲"}))
        paths.write_path("de/name_en.json").write_text(json.dumps({key: "English"}))
        with dw.i18n.use_lang("zh"):
            old = dw._load("name_zh.json")
            assert dw.official_item_zh(key) == "甲"
            assert wiki_misc._official_item_names()["甲"] == "English"
            stamp = zh_path.stat()
            zh_path.write_text(json.dumps({key: "乙"}))
            os.utime(zh_path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000_000))
            new = dw._load("name_zh.json")
            assert dw.official_item_zh(key) == "乙" and old[key] == "甲"
            assert wiki_misc._official_item_names() == {"乙": "English"}
        with dw.i18n.use_lang("en"):
            assert dw.official_item_zh(key) == "English"
            assert next(iter(dw._load("name_zh.json"))) is next(iter(new))
        zh_path.write_text("{")
        assert key not in dw._load_file("name_zh.json")
        assert "乙" not in wiki_misc._official_item_names()
    assert key not in dw._load_file("name_en.json")


_shared_language_keys()

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "de_worldstate.json"
raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
b = dw.parse_worldstate(raw, now_ms=1788964350000)


def test_cetus_millisecond_boundaries():
    end = 1789193984656
    source = {"SyndicateMissions": [{"Tag": "CetusSyndicate", "Expiry": end}]}
    night = 3_000_000
    day = 6_000_000
    for now, state, expiry in (
        (end - night - 1, "day", end - night),
        (end - night, "night", end),
        (end - 1, "night", end),
        (end, "day", end + day),
        (end + 1, "day", end + day),
    ):
        bundle = dw.parse_worldstate(source, now_ms=now)
        for key in ("cetusCycle", "earthCycle"):
            assert (bundle[key]["state"], bundle[key]["expiry"]) == (state, dw._iso(expiry))
        assert bundle["cambionCycle"]["expiry"] == dw._iso(expiry)


test_cetus_millisecond_boundaries()

# 节点反查保留同名首条及星球精确命中，源表换新后不沿用旧索引。
with patch.object(nodes, "_load") as _nodes_load:
    _nodes_load.return_value = {
        "first": {"value": "Shared Node (Earth)"},
        "second": {"value": "Shared Node (Mars)"},
        "third": {"value": "Shared Node (Earth)"},
    }
    assert dw.node_key_of("Shared-Node (Unconfirmed)", "Earth") == "first"
    assert dw.node_key_of("Shared Node", "Mars") == "second"
    assert dw.node_key_of("Shared Node", "unknown") == "first"
    _nodes_load.return_value = {"replacement": {"value": "Shared Node (Earth)"}}
    assert dw.node_key_of("Shared Node", "Earth") == "replacement"
    _nodes_load.return_value = {
        "valid": {"value": "Shared Node (Earth)"},
        "bad": {"value": 1},
    }
    assert dw.node_key_of("Shared Node", "Earth") == "valid"
    try:
        dw.node_key_of("Shared Node", "Mars")
    except AttributeError:
        pass  # 原扫描在尚未精确命中时仍报告坏项。
    else:
        raise AssertionError("节点坏项应保留原扫描行为")

# 周期
assert b["cetusCycle"]["state"] in ("day", "night")
assert b["cetusCycle"]["timeLeft"]
# 地球昼夜与夜灵平野**共用同一周期**（browse.wf/live 也是同一行同一个 expiry）。
# ⚠️ 回归护栏：旧实现给地球单算了一个 8 小时循环，导致同卡上
#    「夜灵平野：白天 剩1h8m」和「地球：夜晚 剩3h39m」自相矛盾。
assert b["earthCycle"]["state"] == b["cetusCycle"]["state"]
assert b["earthCycle"]["expiry"] == b["cetusCycle"]["expiry"]
assert b["earthCycle"]["timeLeft"] == b["cetusCycle"]["timeLeft"]
assert b["vallisCycle"]["state"] in ("warm", "cold")
assert b["cambionCycle"]["state"] in ("fass", "vome")
# 魔胎之境与赏金（夜灵）周期同锚：白天 Fass / 夜晚 Vome
assert b["cambionCycle"]["expiry"] == b["cetusCycle"]["expiry"]
assert (b["cambionCycle"]["state"] == "fass") == bool(b["cetusCycle"]["isDay"])
assert b["duviriCycle"]["spiral"][0].isupper()  # 只存状态名（如 Sorrow）
assert b["duviriCycle"]["spiral"] in ("Sorrow", "Fear", "Joy", "Anger", "Envy")

# 扎里曼号派系：由 ZarimanSyndicate.Seed 的**最低位**决定（0 = Grineer / 1 = Corpus），
# 规则来自 browse.wf 的 oracle（{"FC_GRINEER","FC_CORPUS"}[(Seed & 1) + 1]）。
z = b["zarimanCycle"]
assert z["state"] in ("grineer", "corpus") and z["expiry"]
_zexp = dw._ms(
    next(s for s in raw["SyndicateMissions"] if s["Tag"] == "ZarimanSyndicate")["Expiry"]
)
_cet = dw._ms(next(s for s in raw["SyndicateMissions"] if s["Tag"] == "CetusSyndicate")["Expiry"])
assert z["expiry"] == dw._iso(_zexp), "扎里曼 expiry 应直接取 ZarimanSyndicate.Expiry"
# 注意：cetusCycle.expiry 是**期相**结束（白天→夜晚的切换点），不是周期结束，
# 两者差 50 分钟，不要拿来直接比。
assert _zexp == _cet, "实测 ZarimanSyndicate 与 CetusSyndicate 的 Expiry 逐毫秒相同"
# 本 fixture 抓包时 ZarimanSyndicate.Seed = 59621（奇数）-> 应为 Corpus。
# 这条是**真实抓包**校验，能挡住「用错 Seed（如 Cetus 的 59620 -> 会被判成 Grineer）」
# 与「改成周期序号推算（链一断就错）」两类回归。
assert z["state"] == "corpus", f"fixture Seed=59621 应为 corpus，实得 {z['state']}"
assert dw.zariman_cycle(0, 1789193984656, 1789193984656)["state"] == "grineer"
assert dw.zariman_cycle(1, 1789193984656, 1789193984656)["state"] == "corpus"
assert dw.zariman_cycle(34370, 1789193984656, 1789193984656)["state"] == "grineer"

# 裂隙：来自 ActiveMissions + VoidStorms
fiss = b["fissures"]
assert len(fiss) >= 20
storm = [f for f in fiss if f["isStorm"]]
hard = [f for f in fiss if f["isHard"]]
assert storm and hard
f0 = next(f for f in fiss if f["tierNum"] == 6)
assert f0["tier"] == "Omnia" and f0["missionType"]
assert all(f["node"] for f in fiss)

# 突击 / 执刑官
assert b["sortie"]["boss"] and len(b["sortie"]["variants"]) == 3
assert all(v["modifier"] for v in b["sortie"]["variants"])
# ★ 2026-10-11 改断言：首领名改走官方词表（/Lotus/Language/Narmer/ArchonAmar = 执刑官欺谋狼主），
#   不再是「执刑官 Archon Amar」拼接；英文代码移到 bossCode。
assert b["archonHunt"]["bossCode"] == "Amar", b["archonHunt"]
assert b["archonHunt"]["boss"] == "执刑官欺谋狼主", b["archonHunt"]["boss"]
assert [v["level"] for v in b["archonHunt"]["variants"]] == ["130-135级", "135-140级", "145-150级"]

# 奸商（样例抓取时未抵达）
assert b["voidTrader"]["active"] is False
assert "Relay" in b["voidTrader"]["location"] or b["voidTrader"]["location"]
assert b["voidTrader"]["activation"]

# 每日特惠 / 电波 / 入侵 / 新闻 / 建造
assert b["dailyDeals"][0]["salePrice"] == 52
assert b["nightwave"]["season"] == 18
assert len(b["nightwave"]["activeChallenges"]) == 10
inv = b["invasions"][0]
assert inv["attacker"]["faction"] and 0 <= inv["completion"] <= 100
assert b["news"][0]["message"]
con = b["constructionProgress"]
assert isinstance(con.get("projects"), list) and isinstance(con.get("assaults"), list)
# 名称用 DE 官方简中（不是「巴洛巨舰 / 剃刀舰队」）
assert any(p["name"] == "巴罗尔巨人战舰" for p in con["projects"]), con["projects"]
assert all(0 < p["pct"] <= 100 for p in con["projects"])

# 赏金：四个赏金板、Ostrons 有任务
synd = {s["syndicate"]: s for s in b["syndicateMissions"]}
assert set(synd) >= {"Ostrons", "Solaris United", "Entrati"}
job = synd["Ostrons"]["jobs"][0]
assert len(job["enemyLevels"]) == 2 and job["standingStages"]

# 深层 / 时光科研
# v1.1 起 ``missionType`` 走 ``mission_types_zh.json``（DE 官方简中），
# 因此任务类型现在是中文；不再有 ``risk`` 字段，改读 ``difficulties[].tag``。
deep_types = {m["missionType"] for m in b["deepArchimedea"]["missions"]}
assert "中断" in deep_types and all("DT_" not in t for t in deep_types)
assert b["deepArchimedea"]["risks"][0]["name"]
tmp = b["temporalArchimedea"]["missions"][0]
assert tmp["missionType"] == "生存"
assert any(d["tag"] == "硬化" for d in tmp["difficulties"])

# 日历
cal = b["calendar"]
assert cal["days"][0]["date"].startswith("1999-")
assert any(e["name"] for d in cal["days"] for e in d["events"])

# DE 源不包含的外部数据
assert "kuva" not in b and b["arbitration"] is None and b["steelPath"] is None

print("de_worldstate: 全部断言通过")

# ---------------------------------------------------------------------------
# 九重天「剩 0s」修复（2026-09-27 审核 §三）
# ---------------------------------------------------------------------------
# DE 会保留下发**上一批已结束**的 VoidStorms（线上实测 12 条 = 两批、各 6 条、
# 存活 90 分钟、相隔 60 分钟，前一批已过期 8 分钟）。旧实现 ① 不过滤 ⇒ 显示
# 「剩 0s」；② 按**格式化字符串**排序 ⇒ "0s" 排在 "52m 18s" 之前（与用户截图
# 逐项吻合）。现在：过期即过滤、按真实剩余毫秒升序、负值一律「已结束」。
_NOW = 1788964350000
# ⚠️ Expiry 用**线上真实形状**（`$date.$numberLong` 毫秒串）—— `_ms()` 只吃
#   数字/该对象，喂 ISO 串会解析成 None（首版夹具就是这么错的）。
_STORMS = {
    "VoidStorms": [
        {
            "Node": "SolNode10",
            "Expiry": {"$date": {"$numberLong": str(_NOW - 8 * 60 * 1000)}},
            "ActiveMissionTier": "VoidT1",
        },  # 上一批：已过期
        {
            "Node": "SolNode11",
            "Expiry": {"$date": {"$numberLong": str(_NOW + (52 * 60 + 18) * 1000)}},
            "ActiveMissionTier": "VoidT1",
        },  # 本批：剩 52m 18s
        {
            "Node": "SolNode12",
            "Expiry": {"$date": {"$numberLong": str(_NOW + 5 * 60 * 1000)}},
            "ActiveMissionTier": "VoidT2",
        },  # 本批：剩 5m（应最前）
    ]
}
_st = dw._parse_void_storms(_STORMS, _NOW)
assert len(_st) == 2, f"过期条目应被过滤，实得 {len(_st)}"
assert all(x["timeLeft"] != "0s" for x in _st), [x["timeLeft"] for x in _st]
assert all(not x["timeLeft"].startswith("0s") for x in _st)
assert [x["_msLeft"] for x in _st] == sorted(x["_msLeft"] for x in _st), (
    f"应按真实剩余毫秒升序：{[x['timeLeft'] for x in _st]}"
)
assert _st[0]["timeLeft"] == "5m 0s", _st[0]["timeLeft"]
# `_fmt_left` 加固：负值 / 零不再伪装成「0s」
assert dw._fmt_left(-1) == "已结束" and dw._fmt_left(0) == "已结束"
assert dw._fmt_left(1000) == "1s" and dw._fmt_left(65 * 1000) == "1m 5s"
assert dw._fmt_left(3 * 3600 * 1000 + 5 * 60 * 1000) == "3h 5m"
print("九重天 0s 修复：断言通过")

# ---------------------------------------------------------------------------
# §五 汉化链路（2026-09-27）：构建期提取表 + 卡面清洗
# ---------------------------------------------------------------------------
# 根因：18MB 全量简中包（140,264 键）此前**没有任何代码读它**，运行期只有 36,088 键
# 的本地表 ⇒ 沉沦之地复杂化名 / 1999 升级名 / 源力石 / 赋能槽连接器全落英文。
# 修法：构建期提取卡面命名空间 → core/data/de/zh_ext.json（运行期由 language_text_zh 第二顺位查）。
_ext = dw._load("zh_ext.json") or {}
# 2026-10-10 去冗余：与 languages_zh 同键同值的条目运行期永远读不到（先查 languages_zh），
# 构建时已剔除（7,722 → 2,076；CircleOfHell 整段保留，_coh_index 只读 zh_ext）。
# ⇒ 覆盖面改按「两表并集」计（实测 38,135），并守住「非 CoH 段不再有同值冗余」。
_base_zh = dw._load("languages_zh.json") or {}
assert len(set(_base_zh) | set(_ext)) >= 38000, (
    f"两表并集键数异常：{len(set(_base_zh) | set(_ext))}"
)
_shadowed = [
    k
    for k, v in _ext.items()
    if _base_zh.get(k) == v and not k.startswith("/Lotus/Language/CircleOfHell/")
]
assert not _shadowed, f"zh_ext 出现与 languages_zh 同值的冗余键 {len(_shadowed)} 条"
_coh = [k for k in _ext if "cohchallenge" in k.lower()]
assert len(_coh) >= 68, f"zh_ext 覆盖 CoHChallenge* 应 ≥68，实得 {len(_coh)}"
# 抽 6 条与官方值逐字对齐（键/值均经双方独立复算）
_CASES = {
    "/Lotus/Language/CircleOfHell/CoHChallengeNarmerPhobia": "合一众执事",
    "/Lotus/Language/CircleOfHell/CoHChallengeEximusBlitzLeech": "突袭吸血卓越者军团",
    "/Lotus/Language/Narmer/ArchonCrystalOrangeNameNoIcon": "黄玉执刑官源力石",
    "/Lotus/Language/1999/StatusChancePerAmmoSpentName": "累积弹匣",
    "/Lotus/Language/Weapons/WeaponsecondaryArcaneUnlockerName": "次要武器赋能槽连接器",
    "/Lotus/Language/Items/GenericLensOstronBlueprint": "夜灵晶体",
}
for _k, _want in _CASES.items():
    _got = dw.language_text_zh(_k)
    assert _got == _want, f"{_k}: {_got!r} != {_want!r}"
# 卡面清洗：带 `<...>` 占位符的键取出来必须已剥净（否则卡面印出 <SHARD_ORANGE_SIMPLE>）
_cleaned = dw.language_text_zh("/Lotus/Language/Narmer/ArchonCrystalOrangeName")
assert _cleaned == "黄玉执刑官源力石", _cleaned
assert "<" not in _cleaned and "|" not in _cleaned, _cleaned
# 反向：真没有的键仍返回空串（不硬编、不猜）
assert dw.language_text_zh("/Lotus/Language/Items/OrokinCatalystBlueprint") == ""
print("§五 汉化链路：断言通过")

# ---------------------------------------------------------------------------
# §二 沉沦之地：内部代码 -> 官方简中（2026-09-27）
# ---------------------------------------------------------------------------
# 根因同 §五：DE 在 `/Lotus/Language/CircleOfHell/` 有 **268** 键（含 68 个
# `CoHChallenge*`），旧结论「DE 没给这些代码官方中文名」是错的 —— 落英文是因为
# 本地 36k 表没收录这个命名空间。现在主路径走 8 级官方键解析（de_worldstate），
# `_DESCENT_ZH` / `_DESCENT_GOAL_ZH` 两表**降级为兜底**。
from core import formatters as fmt  # noqa: E402

_RE_CJK = dw._CJK_RE

_coh_ns = {
    k: v
    for k, v in (dw._load("zh_ext.json") or {}).items()
    if k.startswith("/Lotus/Language/CircleOfHell/")
}
assert len(_coh_ns) == 268, f"CircleOfHell 应 268 键，实得 {len(_coh_ns)}"

# 「运行期只能传完整路径」：两张表里**无斜杠键均为 0** ⇒ 传 tail 永远查不到
# （`language_text_zh` 里那段 tail 回退是死代码，跨命名空间回退必须显式枚举全路径）
for _tb in ("languages_zh.json", "zh_ext.json"):
    _bare = [k for k in (dw._load(_tb) or {}) if isinstance(k, str) and "/" not in k]
    assert not _bare, f"{_tb} 出现无斜杠键 {len(_bare)} 条，tail 回退不再是死代码"
assert dw.language_text_zh("Wisp") == "", "裸尾段不应命中任何键"

# 夹具里的全部代码：50 个 Challenge + 21 个 DT_* 类型 = 71
_codes, _types = set(), set()
for _e in raw.get("Descents") or []:
    for _c in _e.get("Challenges") or []:
        _codes.add((_c.get("Challenge") or "").strip())
        _types.add((_c.get("Type") or "").strip())
assert len(_codes) == 50 and len(_types) == 21, (len(_codes), len(_types))

# 对照官方译文核验卡面用语，共 13 行、16 个代码。
_DESCENT_GOAL_EXPECT = {
    "HardShell": "冰封卓越者军团",
    "PowerHouse": "力量贪婪卓越者军团",
    "JumpSmash": "跺头者",
    "SpicyKnife": "拆弹",
    "BasicLootCreatures": "贪囤断肢劫掠",
    "JadeGuardian": "翠玉卓越者军团",
    "GiantRealm": "巨人症",
    "Sentients": "Tau 的复仇",
    "HordeWeakpoints": "弱点敌群",
    "UnseenFoes": "潜在威胁",
    "FieryTrail": "防火道",
    "HorseCombatOnly": "绝灵骥战斗",
    "BasicLoot": "掠夺",
    "BasicRace": "时间试炼",
    "BasicMimics": "打开容器",
}
_DESCENT_TYPE_EXPECT = {"DT_LOOT_CREATURES": "贪囤断肢劫掠"}
# 这 8 个代码在该轮卡面曾回落为英文。
_DESCENT_LIVE8 = {
    "ToxicFire": "毒焰卓越者军团",
    "NarmerPhobia": "合一众执事",
    "BlitzLeech": "突袭吸血卓越者军团",
    "RocketsOnly": "易受火箭炮攻击的敌人",
    "PoisonGas": "化学战",
    "FireChain": "烈焰枷锁",
    "Wisp": "玛丽的圣所",
}
for _c, _want in _DESCENT_GOAL_EXPECT.items():
    _got, _ok = fmt.descent_goal_label(_c)
    assert _ok and _got == _want, f"{_c}: 卡面 {_got!r} != 官方 {_want!r}"
for _c, _want in _DESCENT_LIVE8.items():
    _got, _ok = fmt.descent_goal_label(_c)
    assert _ok and _got == _want, f"{_c}: 卡面 {_got!r} != 官方 {_want!r}"
    assert _c in _codes, f"{_c} 不在夹具代码集里，期望值可能过期"
for _t, _want in _DESCENT_TYPE_EXPECT.items():
    _got, _ok = fmt.descent_type_label(_t)
    assert _ok and _got == _want, f"{_t}: 卡面 {_got!r} != 官方 {_want!r}"

# ★ 正向举证「该有中文却落英文 ⇒ 必红」：Wisp 不在手译表里，旧路径必落英文
assert "Wisp" not in fmt._DESCENT_GOAL_ZH
assert not _RE_CJK.search(fmt._pretty_code("Wisp"))
assert fmt.descent_goal_label("Wisp") == ("玛丽的圣所", True)

# 正例：凡官方有键者，卡面必为**官方值本身**（不是手译、不是英文）
# 值一律回**原始词表**核对：CoH 键走 zh_ext，其他命名空间（如 `Conquest/Condition_*`）
# 走 languages_zh —— 所以按完整路径逐表查，而不是只认 CircleOfHell 一张表。
_RAW_ZH = {**(dw._load("languages_zh.json") or {}), **(dw._load("zh_ext.json") or {})}


def _raw_zh(path: str) -> str:
    v = _RAW_ZH.get(path)
    return v if isinstance(v, str) else ""


for _c in sorted(_codes):
    _k, _zh = dw.descent_goal_official(_c)
    if not _k:
        continue
    assert _zh and _raw_zh(_k) == _zh, f"{_c}: {_k} 的值与官方表不符"
    if _k.startswith(dw._COH_NS):
        assert _coh_ns.get(_k) == _zh, f"{_c}: {_k} 不在 CircleOfHell 官方表里"
    _txt, _ok = fmt.descent_goal_label(_c)
    assert _ok and _txt == _zh, f"{_c}: 卡面 {_txt!r} != 官方 {_zh!r}"
for _t in sorted(_types):
    _k, _zh = dw.descent_type_official(_t)
    if not _k:
        continue
    assert _zh and _raw_zh(_k) == _zh, f"{_t}: {_k} 的值与官方表不符"
    if _k.startswith(dw._COH_NS):
        assert _coh_ns.get(_k) == _zh, f"{_t}: {_k} 不在 CircleOfHell 官方表里"
    _txt, _ok = fmt.descent_type_label(_t, dw.DESCENT_TYPES.get(_t, ""))
    assert _ok and _txt == _zh, f"{_t}: 卡面 {_txt!r} != 官方 {_zh!r}"

# 反例：官方无键者 —— 目标列必须落**英文原文**（出现 CJK 即判失败）
# ★ 2026-09-28 §三：目标族的无键清单已**清空**（VoidAberration 一族接到官方键
#   `Conquest/Condition_VoidAberration`），所以这里改成空集断言 + 逐条仍须落英文。
_nokey = {_c for _c in _codes if not dw.descent_goal_official(_c)[0]}
assert _nokey == set(dw.DESCENT_GOAL_NO_KEY) == set(), f"无键目标代码集变化：{_nokey}"
assert "VoidAberration" not in fmt._DESCENT_GOAL_ZH, "无键代码不得留在手译兜底表"

# 类型列：官方确认无键的（2026-09-28 后只剩 DT_UNIQUE）-> 英文原文
assert dw.DESCENT_TYPE_NO_KEY == frozenset({"DT_UNIQUE"})
for _t in sorted(dw.DESCENT_TYPE_NO_KEY):
    _txt, _ok = fmt.descent_type_label(_t, dw.DESCENT_TYPES.get(_t, ""))
    assert not _ok and not _RE_CJK.search(_txt), f"{_t}: 无键却给了 {_txt!r}"
# 本轮新接入官方键的 4 条（原先 2 条吐英文、2 条错槽）—— 逐条钉住
for _t, _want in (
    ("DT_SABOTAGE_DEFENSE", "防御"),
    ("DT_NETRACELLS", "消灭目标"),
    ("DT_MIMICS", "掠夺轮盘"),
    ("DT_INTERCEPTION", "移动拦截"),
):
    assert fmt.descent_type_label(_t, dw.DESCENT_TYPES[_t]) == (_want, True), _t
# 保留手译的两条：必须**真的**没有官方键（否则就是该删的手编）
for _t in fmt._DESCENT_TYPE_KEEP_CN:
    assert not dw.descent_type_official(_t)[0], f"{_t} 其实有官方键，手译应删"
assert fmt._DESCENT_ZH["DT_PROTOFRAME"] == "战甲祈运"

# 手译表一致性：**每条要么与官方一致、要么显式标为无键**（只作兜底，不并列）
for _c, _cn in fmt._DESCENT_GOAL_ZH.items():
    _k, _zh = dw.descent_goal_official(_c)
    assert _k and _zh == _cn, f"兜底表 {_c}: {_cn!r} != 官方 {_zh!r}"
for _t, _cn in fmt._DESCENT_ZH.items():
    _k, _zh = dw.descent_type_official(_t)
    if _k:
        assert _zh == _cn, f"兜底表 {_t}: {_cn!r} != 官方 {_zh!r}"
    else:
        assert _t in fmt._DESCENT_TYPE_KEEP_CN, f"{_t} 无官方键却未登记为保留手译"

# 卡面：本期 21 层逐行核对 + 注脚
_dt_title, _dt_lines = fmt.fmt_descendia(b["descendia"])
assert _dt_title == "沉沦之地 · 炼狱塔"
_rows = [_ln for _ln in _dt_lines if _ln.startswith("· 炼狱 [")]
assert len(_rows) == 21, f"应 21 行，实得 {len(_rows)}"
for _row, _ch in zip(_rows, b["descendia"]["challenges"]):
    _cells = _row.split("　")
    _mech = fmt._PROTOFRAME_FLOOR.get(_ch["code"]) if _ch["Type"] == "DT_PROTOFRAME" else None
    if _mech:
        # ★ 7/14/21 检查点层（2026-09-29 拍板）：主标 = 官方圣所名，右侧 = 机制
        _main, _right = _cells[1], _cells[2]
        _want, _ok = fmt.descent_goal_label(_ch["code"])
        assert _main == _want and _ok, (_ch["code"], _main, _want)
        assert _right == _mech, (_ch["code"], _right, _mech)
        assert "<" not in _right and "|" not in _right
        continue
    _goal = _row.rsplit("　", 1)[-1]
    _want, _ = fmt.descent_goal_label(_ch["code"])
    assert _goal == _want, (_ch["code"], _goal, _want)
    assert "<" not in _goal and "|" not in _goal and "\r" not in _goal
# ★ 弃用自编「战甲祈运」：卡面文本里不得再出现（与官方「祈运坛防御」撞词的混淆源）
_dt_txt = "\n".join(_dt_lines)
assert "战甲祈运" not in _dt_txt, "检查点层应显示官方圣所名，不再出现自编类型名"
assert "玛丽的圣所　祝福二选一" in _dt_txt and "里昂的圣所　祝福二选一·附代价" in _dt_txt, _dt_txt
_nokey_live = {
    _ch["code"]
    for _ch in b["descendia"]["challenges"]
    if not dw.descent_goal_official(_ch["code"])[0]
}
_nokey_live |= {
    _ch["Type"] for _ch in b["descendia"]["challenges"] if _ch["Type"] in dw.DESCENT_TYPE_NO_KEY
}
if _nokey_live:
    _foot = [ln for ln in _dt_lines if "官方无简中" in ln]
    assert _foot and all(c in _foot[0] for c in _nokey_live), _foot
else:
    assert not [ln for ln in _dt_lines if "官方无简中" in ln]
print("§二 沉沦之地汉化链路：断言通过")

# ---------------------------------------------------------------------------
# §三 1999 日历：奖励/覆写 -> 官方简中（2026-09-27）
# ---------------------------------------------------------------------------
# 本期线上 **17** 条路径（9 奖励 + 8 覆写，2026-09-27 抓 worldstate 实测）。
# 语言键必须使用与上游导出一致的命名空间。
#   · `AffinityBoosterThreeDayName` / `ResourceDropChanceBoosterThreeDayName`
#     在 **Items** 命名空间（不在 1999）
#   · `WeaponsecondaryArcaneUnlockerName` 在 **Weapons**（且键里 "secondary" 是小写 s）
#   · `ArchonCrystalOrangeNameNoIcon` 在 **Narmer**（优先 `…NameNoIcon`，无图标占位符）
_CAL_EXPECT = [
    ("/Lotus/StoreItems/Types/BoosterPacks/CalendarArtifactPack", "赋能助力", False),
    ("/Lotus/StoreItems/Types/BoosterPacks/CalendarMajorArtifactPack", "赋能助力：双重组合", False),
    (
        "/Lotus/StoreItems/Types/Gameplay/NarmerSorties/ArchonCrystalOrange",
        "黄玉执刑官源力石",
        False,
    ),
    (
        "/Lotus/StoreItems/Types/Items/MiscItems/WeaponSecondaryArcaneUnlocker",
        "次要武器赋能槽连接器",
        False,
    ),
    ("/Lotus/StoreItems/Types/Recipes/Components/OrokinReactorBlueprint", "奥罗金反应堆蓝图", True),
    (
        "/Lotus/StoreItems/Upgrades/Mods/FusionBundles/CircuitSilverSteelPathFusionBundle",
        "6000 内融核心",
        True,
    ),
    ("/Lotus/Types/StoreItems/Boosters/AffinityBooster3DayStoreItem", "3 天经验值加成", False),
    (
        "/Lotus/Types/StoreItems/Boosters/ResourceDropChance3DayStoreItem",
        "3 天资源掉落几率加成",
        False,
    ),
    ("/Lotus/Types/StoreItems/Packages/Calendar/CalendarVosforPack", "荧尘储藏箱", False),
    ("/Lotus/Upgrades/Calendar/StatusChancePerAmmoSpent", "累积弹匣", False),
    ("/Lotus/Upgrades/Calendar/AttackAndMovementSpeedOnCritMelee", "快刀斩乱麻", False),
    ("/Lotus/Upgrades/Calendar/EnergyRestoration", "特浓咖啡", False),
    ("/Lotus/Upgrades/Calendar/FinisherChancePerComboMultiplier", "杀意连段", False),
    ("/Lotus/Upgrades/Calendar/AbilityStrength", "力量飙升", False),
    ("/Lotus/Upgrades/Calendar/ElectricStatusDamageAndChance", "瓶装闪电", False),
    ("/Lotus/Upgrades/Calendar/MagazineCapacity", "重型弹匣", False),
    ("/Lotus/Upgrades/Calendar/MeleeCritChance", "熟能生巧", False),
]
assert len(_CAL_EXPECT) == 17, len(_CAL_EXPECT)
_UPG_PFX = "/Lotus/Upgrades/Calendar/"
for _spec, _want, _synth in _CAL_EXPECT:
    if _spec.startswith(_UPG_PFX):
        _got, _is_synth = dw._calendar_upgrade_zh(_spec), False
    else:
        _got, _is_synth = dw._calendar_reward_name(_spec)
    assert _got == _want, f"{_spec}: {_got!r} != {_want!r}"
    assert _is_synth == _synth, f"{_spec}: 合成标记 {_is_synth} != {_synth}"
    assert _RE_CJK.search(_got), f"{_spec}: 产出不含中文"
    for _bad in ("<", "|COLOR_", "\r", "\n"):
        assert _bad not in _got, f"{_spec}: 产出含未清洗标记 {_bad!r}"

# 覆写兜底表：每条都必须与官方查表结果**逐字一致**（15 条订正后的成果）
for _ref, _cn in dw.CAL_UPGRADE_CN.items():
    assert _ref.startswith(_UPG_PFX), _ref
    _zh = dw._calendar_upgrade_zh(_ref)
    assert _zh == _cn, f"兜底表 {_ref}: {_cn!r} != 官方 {_zh!r}"
# 补漏的 4 条必须在表内（旧手编表没有它们）
for _tail in (
    "RadialJavelinOnHeavy",
    "ElectricalDamageOnBulletJump",
    "MeleeSlideFowardMomentumOnEnemyHit",
    "StatusChancePerAmmoSpent",
):
    _ref = _UPG_PFX + _tail
    assert _ref in dw.CAL_UPGRADE_CN and dw._calendar_upgrade_zh(_ref), _tail
# 夹具整季：产出名一律无未清洗标记；官方中文不得再被 `_cal_name` 重排
for _d in b["calendar"]["days"]:
    for _e in _d["events"]:
        _nm = _e.get("name") or ""
        assert _nm, (_d["day"], _e)
        for _bad in ("<", "|COLOR_", "\r", "\n"):
            assert _bad not in _nm, _nm
        _shown = fmt._cal_name(_nm)
        if _RE_CJK.search(_nm):
            assert _shown == _nm, f"官方中文被重排：{_nm!r} -> {_shown!r}"
# 反例：英文兜底值仍走老重排（否则「赤毒 ×6000」这类会退化）
assert fmt._cal_name("6,000 Endo") == "内融核心 ×6,000"
assert fmt._cal_name("2000 x Kuva") == "赤毒 ×2000"
# 正例：含前导数字的官方中文**不得**被拆成「… ×N」
assert fmt._cal_name("3 天经验值加成") == "3 天经验值加成"
assert fmt._cal_name("6000 内融核心") == "6000 内融核心"
print("§三 1999 日历汉化链路：断言通过")

# ---------------------------------------------------------------------------
# §四 入侵卡「蓝图」类奖励：官方只有基名 ⇒ 基名 + 「蓝图」（合成，卡面注脚）
# ---------------------------------------------------------------------------
_CAT = "/Lotus/Types/Recipes/Components/OrokinCatalystBlueprint"
assert dw.language_text_zh("/Lotus/Language/Items/OrokinCatalystBlueprint") == ""
assert dw.language_text_zh("/Lotus/Language/Items/OrokinCatalyst") == "奥罗金催化剂"
assert dw.item_name_opt_ex(_CAT) == ("奥罗金催化剂蓝图", True)
assert dw.item_name_opt_ex("/Lotus/StoreItems/Types/Recipes/Components/OrokinReactorBlueprint") == (
    "奥罗金反应堆蓝图",
    True,
)
# 反向：基名拿不到官方中文时**不许**硬拼「蓝图」（英文基名 + 蓝图 = 编）
assert dw.item_name_opt_ex("/Lotus/Types/Recipes/Components/NopeBlueprint") == (None, False)
assert dw.item_name_opt_ex("/Lotus/Types/Items/Research/ChemComponent") == ("爆燃喷射器", False)
# 卡面：合成译名必须自曝（注脚），且入侵卡本身仍能出
_inv_title, _inv_lines = fmt.fmt_invasions(b["invasions"])
assert _inv_title == "入侵"
print("§四 入侵卡蓝图合成：断言通过")

# ---------------------------------------------------------------------------
# §一 `[PH]` 占位符护栏（2026-09-28）
# ---------------------------------------------------------------------------
# DE 的开发中占位符 `[PH] …` **不是可用文案**。实测：官方全量包 140,264 键里
# **1508** 条值以 `[PH]` 开头（严格大写；大小写不敏感 **1509** —— 多出的那条写作
# `[ph]`，所以判据必须大小写不敏感）。其中落在**运行期卡面表**的有 zh_ext 与
# languages_zh 两张（下面按表实测，不写死数字）。
# ⚠️ 全量包在 `core/data/_cache/`（**未跟踪 / 只作构建期缓存**）⇒ 主断言必须只靠
#    仓内两张运行期表；全量包若在，再跑一遍加强版。
_rt_ph: dict[str, str] = {}
for _tbn in ("languages_zh.json", "zh_ext.json"):
    for _k, _v in (dw._load(_tbn) or {}).items():
        if isinstance(_v, str) and dw._is_placeholder(_v):
            _rt_ph[_k] = _v
# 实测基线（2026-09-28）：languages_zh 16 条 + zh_ext 87 条，交集 4 ⇒ 并集 **99**。
# 用下限而不是等号，避免将来官方刷新数据时把测试判成红。
assert len(_rt_ph) >= 90, f"运行期两表里的 [PH] 值应 ≥90 条，实得 {len(_rt_ph)}"
for _k in sorted(_rt_ph):
    assert dw.language_text_zh(_k) == "", f"{_k} 仍返回占位符：{dw.language_text_zh(_k)!r}"
print(f"§一 [PH] 运行期两表参数化：{len(_rt_ph)} 条键全部返回空串")

# 对照五个卡面语言键，完整键名包含 Name 后缀。
# ⚠️ 其中 `[ph]` 小写那条**只存在于 18MB 全量包**（`Upgrades` 命名空间不在运行期两表里）
#    ⇒ 原始值核对只在「该表里确实有这条」时进行；查询返回空串是**恒定要求**。
_RAW_TBL = {**(dw._load("languages_zh.json") or {}), **(dw._load("zh_ext.json") or {})}
for _k, _ph in (
    ("/Lotus/Language/1999/Wf99SurvivalInfestedCloudName", "[PH] TECHROT CLOUD"),
    (
        "/Lotus/Language/1999/LASxEntertechmentLootCrateUltraRareName",
        "[PH] Techrot Infested Entertechment Unit",
    ),
    (
        "/Lotus/Language/1999/LASxMilitaryLootCrateRareName",
        "[PH] Techrot Infested Scaldra Supplies",
    ),
    # 大小写变体（`[ph]` 小写）—— 判据必须大小写不敏感，否则漏这一条
    (
        "/Lotus/Language/Upgrades/AntiqueHeatStatusProcOnUltimateKillName",
        "[ph] Heat Status Effect On Tauron Strike Kill",
    ),
    # CircleOfHell 命名空间里也有一条（会直接上沉沦之地卡）
    ("/Lotus/Language/CircleOfHell/CohLavaSurviveTimer", "[PH] Avoid the Lava"),
):
    if _k in _RAW_TBL:
        assert _RAW_TBL.get(_k) == _ph, f"{_k} 的原始值应为 {_ph!r}，实得 {_RAW_TBL.get(_k)!r}"
    assert dw.language_text_zh(_k) == "", _k
    assert dw._is_placeholder(_ph)
print("§一 [PH] 点名键：5/5 查询返回空串（4 条在运行期表内，原始值已逐条核对）")

# 反例：值**中间/尾部**含 PH 的合法文案不受影响（大小写敏感地只认「开头」）
_RT_CASES = {
    "/Lotus/Language/Challenges/Challenge_KillPhorid_Description": "击败 Phorid 并赶到撤离点",
    "/Lotus/Language/Bundles/ZephyrDeluxeSkinBundleName": "Zephyr 鹞式组合包",
    "/Lotus/Language/Cosmetics/TenguDeluxeNobleAnims": "Zephyr 鹞式尊贵站姿",
}
for _k, _want in _RT_CASES.items():
    assert dw.language_text_zh(_k) == _want, f"{_k}: {dw.language_text_zh(_k)!r} != {_want!r}"
assert not dw._is_placeholder("击中 Phorid 后撤离")
assert not dw._is_placeholder("[PHX] 不是占位符前缀")  # `[PH]` 必须是完整方括号段
print("§一 反例：值中/尾部含 PH 的合法文案照常返回（3/3）")

# 卡面索引侧（收口②）：占位符不进索引 ⇒ 跨命名空间/后缀回退会继续找下一个候选
_ph_tail = "Wf99SurvivalInfestedCloudName"
assert dw._card_lang_by_tail(_ph_tail) == ("", ""), dw._card_lang_by_tail(_ph_tail)
assert dw._card_lang_by_tail("ArchonCrystalOrange")[1] == "黄玉执刑官源力石"  # 正常键不受影响

# 加强版（可选）：全量包里全部 `[PH]` 键 —— 存在才跑（该目录未跟踪）
_FULL = dw.DATA_DIR.parent / "_cache" / "languages_zh_full.json"
if _FULL.exists():
    _full = json.loads(_FULL.read_text(encoding="utf-8")) or {}
    _ph_all = {
        k: v
        for k, v in _full.items()
        if isinstance(k, str) and dw._is_placeholder(v.get("value") if isinstance(v, dict) else v)
    }
    for _k in _ph_all:
        assert dw.language_text_zh(_k) == "", f"{_k} 仍返回占位符"
    print(
        f"§一 占位符加强版（全量包在）：{len(_ph_all)} 条「不可用」值全部返回空串"
        f"（其中严格大写 [PH] 前缀 {sum(1 for v in _ph_all.values() if str(v).strip().startswith('[PH]'))} 条，"
        f"其余为变量槽 |val| 一族）"
    )
else:
    print("§一 [PH] 加强版：跳过（core/data/_cache/ 未跟踪，本机无全量包）")

# ---------------------------------------------------------------------------
# §二 沉沦之地任务类型：DESCENT_TYPES 英文名订正 + 官方键接入（2026-09-28）
# ---------------------------------------------------------------------------
# ★ 端到端验收（最强的一条）：本周 21 层 × 逐层期望值（来源 = wiki `The Descendia`
#   2026-09-23 当周表与官方简中全量包）。
#   任何一层回退成英文或错槽 ⇒ 本断言必须变红。
_DESCENT_WEEK21 = [
    ("DT_SHRINE_DEFENSE", "FreezeInShoot", "祈运坛防御", "冰封之光卓越者军团"),
    ("DT_SABOTAGE_HIVE", "RangedArcadiaOnly", "清巢", "泡泡枪"),
    ("DT_INFESTED_SALVAGE", "ToxicFire", "净化", "毒焰卓越者军团"),
    ("DT_SABOTAGE_DEFENSE", "NarmerPhobia", "防御", "合一众执事"),
    ("DT_CAPTURE", "BlitzLeech", "传承种捕获", "突袭吸血卓越者军团"),
    ("DT_DEFENSE", "RocketsOnly", "防御", "易受火箭炮攻击的敌人"),
    ("DT_PROTOFRAME", "Wisp", "战甲祈运", "玛丽的圣所"),
    ("DT_PRESURE_GAUGE", "HardShell", "压力锅", "冰封卓越者军团"),
    ("DT_NETRACELLS", "PoisonGas", "消灭目标", "化学战"),
    ("DT_BREAK_TARGETS", "NC_VoidAberration", "摧毁全息球", "吸血界影"),
    ("DT_MIMICS", "BasicMimics", "掠夺轮盘", "打开容器"),
    ("DT_INFESTED_SALVAGE", "FireChain", "净化", "烈焰枷锁"),
    ("DT_INTERCEPTION", "FireAndIce", "移动拦截", "冰火卓越者军团"),
    ("DT_PROTOFRAME", "Harrow", "战甲祈运", "里昂的圣所"),
    ("DT_SHRINE_DEFENSE", "JumpSmash", "祈运坛防御", "跺头者"),
    ("DT_DEFENSE", "VeryToxic", "防御", "毒蛭吸血卓越者军团"),
    ("DT_RACE", "BasicRace", "时间试炼", "时间试炼"),
    ("DT_LOOT_CREATURES", "BasicLootCreatures", "贪囤断肢劫掠", "贪囤断肢劫掠"),
    ("DT_ALCHEMY", "JadeGuardian", "元素转换", "翠玉卓越者军团"),
    ("DT_COLLECTION", "NC_SecuritySpin", "收集", "激光炼狱"),
    ("DT_PROTOFRAME", "Devil", "战甲祈运", "罗瑟的遗忘"),
]
assert len(_DESCENT_WEEK21) == 21
for _i, (_tc, _gc, _want_t, _want_g) in enumerate(_DESCENT_WEEK21, 1):
    _got_t, _ok_t = fmt.descent_type_label(_tc, dw.DESCENT_TYPES.get(_tc, ""))
    _got_g, _ok_g = fmt.descent_goal_label(_gc)
    assert _ok_t and _got_t == _want_t, f"第{_i}层类型：{_got_t!r} != {_want_t!r}（{_tc}）"
    assert _ok_g and _got_g == _want_g, f"第{_i}层目标：{_got_g!r} != {_want_g!r}（{_gc}）"
print("§二 端到端：本周 21 层 × 类型+目标 = 42 项逐层等于期望值")

# 全部 DESCENT_TYPES（订正后 24 条）：产出**不得是裸 `DT_` 代码**
assert len(dw.DESCENT_TYPES) == 24, len(dw.DESCENT_TYPES)
# ★ 2026-10-11 改断言：DT_UNIQUE（官方无键、wiki 未收录）不再编造「Assassination」，
#   类型列写内部代码 —— 与卡面注脚「官方无简中、保留内部代码：DT_UNIQUE」一致；
#   其余 23 条仍不得是裸代码。
for _c, _eng in dw.DESCENT_TYPES.items():
    _txt, _ok = fmt.descent_type_label(_c, _eng)
    if _c in dw.DESCENT_TYPE_NO_KEY:
        assert _txt == _c and _ok is False, f"{_c} 应原样保留内部代码：{_txt!r}"
        continue
    assert _txt and not _txt.startswith("DT_"), f"{_c} 产出裸代码或空：{_txt!r}"
# `DESCENT_TYPE_NO_KEY` 命中数 4 → ≤1（只允许 DT_UNIQUE）
assert dw.DESCENT_TYPE_NO_KEY == frozenset({"DT_UNIQUE"}), dw.DESCENT_TYPE_NO_KEY
assert len(dw.DESCENT_TYPE_NO_KEY) <= 1
# 官方键命中数：24 条里 **20** 条走 CircleOfHell 官方键，其余 4 条的来源各自钉住：
#   DT_BOSS → 官方任务类型表（刺杀）｜DT_PROTOFRAME / DT_DEFENSE_PROTECT → 手译保留（无键）
#   ｜DT_UNIQUE → 英文（无键）
_zofficial = [c for c in dw.DESCENT_TYPES if dw.descent_type_official(c)[0]]
assert len(_zofficial) == 20, len(_zofficial)
assert fmt.descent_type_label("DT_BOSS", "Assassination") == ("刺杀", True)
for _c in ("DT_PROTOFRAME", "DT_DEFENSE_PROTECT"):
    assert _c in fmt._DESCENT_TYPE_KEEP_CN
    assert fmt.descent_type_label(_c, dw.DESCENT_TYPES[_c]) == (fmt._DESCENT_ZH[_c], True), _c
assert len(_zofficial) + 3 + 1 == len(dw.DESCENT_TYPES)
print(
    f"§二 DESCENT_TYPES：24 条无一裸代码；官方键命中 {len(_zofficial)}"
    f" + 官方任务表 1(刺杀) + 手译保留 2 + 英文 1(DT_UNIQUE)"
)

# 反例：专防本轮两个错槽 + 一个英文残留
assert fmt.descent_type_label("DT_MIMICS", dw.DESCENT_TYPES["DT_MIMICS"])[0] != "歼灭"
assert (
    fmt.descent_type_label("DT_SABOTAGE_DEFENSE", dw.DESCENT_TYPES["DT_SABOTAGE_DEFENSE"])[0]
    != "Sabotage"
)
assert fmt.descent_type_label("DT_INTERCEPTION", dw.DESCENT_TYPES["DT_INTERCEPTION"])[0] != "拦截"
assert fmt.descent_type_label("DT_NETRACELLS", "Targeted Elimination")[0] != "Recovery"
# DT_BOSS 走**官方任务类型表**（不是手编 MISSION_CN）：assassination = 刺杀
assert dw.mission_type_zh_by_name("Assassination") == "刺杀"
assert fmt.descent_type_label("DT_BOSS", "Assassination") == ("刺杀", True)
# DT_UNIQUE 官方无键 ⇒ 保持英文 + 注脚（唯一允许项）
assert fmt.descent_type_label("DT_UNIQUE", "Assassination") == ("Assassination", False)
print("§二 反例：歼灭/ Sabotage / 拦截 / Recovery 四种错槽均已被防住")

# 两表同步（§2.3.4）：手译表不得有 DESCENT_TYPES 里没有的代码（本轮不同步的根因）；
# 反方向：不在手译表里的代码必须**能自解析**，唯一例外 DT_UNIQUE（官方无键留英文）。
assert set(fmt._DESCENT_ZH) <= set(dw.DESCENT_TYPES), set(fmt._DESCENT_ZH) - set(dw.DESCENT_TYPES)
for _c in set(dw.DESCENT_TYPES) - set(fmt._DESCENT_ZH):
    assert _c == "DT_UNIQUE" or fmt.descent_type_label(_c, dw.DESCENT_TYPES[_c])[1], (
        f"{_c} 既不在手译表、又不能自解析"
    )
print("§二 两表同步：手译表 ⊆ 代码表；差集内除 DT_UNIQUE 外全部可自解析")

# ---------------------------------------------------------------------------
# §三 `VoidAberration` 采纳官方名（吸血界影，带来源注脚）
# ---------------------------------------------------------------------------
_VA = "/Lotus/Language/Conquest/Condition_VoidAberration"
assert dw.language_text_zh(_VA) == "吸血界影"
for _c in ("VoidAberration", "NC_VoidAberration"):
    _k, _zh = dw.descent_goal_official(_c)
    assert _k == _VA and _zh == "吸血界影", (_c, _k, _zh)
    assert fmt.descent_goal_label(_c) == ("吸血界影", True)
# 剥 `NC_` 后同值
assert fmt.descent_goal_label("VoidAberration") == fmt.descent_goal_label("NC_VoidAberration")
# 反例：目标族无键清单已清空（两个代码都接到官方键了）
assert dw.DESCENT_GOAL_NO_KEY == frozenset(), sorted(dw.DESCENT_GOAL_NO_KEY)
assert "VoidAberration" not in fmt._DESCENT_GOAL_ZH
# 注脚：不再把 NC_VoidAberration 列为「无简中」，改为**标明来源存疑**
_st3_title, _st3 = fmt.fmt_descendia(b["descendia"])
_nokey_foot = [ln for ln in _st3 if "官方无简中" in ln]
assert all("VoidAberration" not in ln for ln in _nokey_foot), _nokey_foot
print("§三 VoidAberration：两代码同值 吸血界影；GOAL_NO_KEY 清空；不再进无简中注脚")

# ---------------------------------------------------------------------------
# §四 1999 覆写池 38 条参数化夹具 + 手编表一致性（2026-09-28）
# ---------------------------------------------------------------------------
# 数据源：`1999取证-20260928/1999覆写池-38条-code与官方简中.md`
# （英文名来自 wiki 1999_Calendar，官方简中来自 DE `/Lotus/Language/1999/<code>Name`）。
_OVERRIDE_POOL38 = {
    "ElectricStatusDamageAndChance": "瓶装闪电",
    "EnergyOrbToAbilityRange": "极限拓展",
    "HealingEffects": "应急特效药",
    "EnergyRestoration": "特浓咖啡",
    "CompanionDamage": "好兄弟",
    "OvershieldCap": "硬质化",
    "MagazineCapacity": "重型弹匣",
    "MeleeAttackSpeed": "毫不留情",
    "AbilityStrength": "力量飙升",
    "MeleeCritChance": "熟能生巧",
    "RadiationProcOnTakeDamage": "精神反击",
    "PunchToPrimary": "打孔纸带",
    "Armor": "硬化装甲",
    "GasChanceToPrimaryAndSecondary": "毒气弹头",
    "ExplodingHealthOrbs": "劣质医疗",
    "FinisherChancePerComboMultiplier": "杀意连段",
    "EnergyWavesOnCombo": "波动连段",
    "CloneActiveCompanionForEnergySpent": "复制粘贴",
    "StatusChancePerAmmoSpent": "累积弹匣",
    "ElectricalDamageOnBulletJump": "电能飞跃",
    "RefundBulletOnStatusProc": "随意开火",
    "SpeedBuffsWhenAirborne": "航班常客",
    "CompanionsRadiationChance": "辐射支援",
    "MagnetStatusPull": "吸引力",
    "BlastEveryXShots": "爆炸派对",
    "RadialJavelinOnHeavy": "重型标枪",
    "AttackAndMovementSpeedOnCritMelee": "快刀斩乱麻",
    "GenerateOmniOrbsOnWeakKill": "强制输血",
    "MagnitizeWithinRangeEveryXCasts": "磁场威胁",
    "CompanionsBuffNearbyPlayer": "人多势众",
    "PowerStrengthAndEfficiencyPerEnergySpent": "能量过载",
    "EnergyOrbsGrantShield": "充能护盾",
    "ReviveEnemyAsSpectreOnKill": "救赎契机",
    "SharedFreeAbilityEveryXCasts": "有福同享",
    "MeleeSlideFowardMomentumOnEnemyHit": "斩筋断骨",
    "ElectricDamagePerDistance": "电势积累",
    "OrbsDuplicateOnPickup": "靶向治疗",
    "RicochetChance": "射击戏法",
}
assert len(_OVERRIDE_POOL38) == 38, len(_OVERRIDE_POOL38)
_unresolved = []
for _code, _want in _OVERRIDE_POOL38.items():
    _got = dw._calendar_upgrade_zh(f"{_UPG_PFX}{_code}")
    if _got != _want:
        _unresolved.append((_code, _got, _want))
assert not _unresolved, f"覆写池未解出/不符：{_unresolved}"
print("§四 固定样本 38/38 与简中查表逐条相等")

# 手编表一致性：存在即必须等于官方查表值（不一致即红）——上一批已有，这里补逆向覆盖
assert len(dw.CAL_UPGRADE_CN) == 31, len(dw.CAL_UPGRADE_CN)
_in_pool = [c for c in dw.CAL_UPGRADE_CN if c.replace(_UPG_PFX, "") in _OVERRIDE_POOL38]
# 手编表 31 条里 31 条都在固定样本。
assert len(_in_pool) == 31, len(_in_pool)
print("§四 手编表 31 条都在 38 条样本内，且与简中查表逐字一致")

# ---------------------------------------------------------------------------
# §五 2026-11-11 资产路径复核：简中保留可核实的英文旧标题。
# ---------------------------------------------------------------------------
_GMC = f"{_UPG_PFX}GuidingMissilesChance"
assert dw._calendar_upgrade_zh(_GMC) == ""
assert _GMC not in dw.CAL_UPGRADE_CN
_ev = dw._parse_calendar(
    {"Days": [{"day": 1, "events": [{"type": "CET_UPGRADE", "upgrade": _GMC}]}]}, 0
)
_nm = _ev["days"][0]["events"][0]["name"]
assert _nm == "Tickshots" and _ev["noKey"] == ["Tickshots"], _ev
print("§五 GuidingMissilesChance：简中卡保留 Tickshots 和回退注脚")

# ---------------------------------------------------------------------------
# §六 `MISSION_CN` 与官方任务类型表零冲突
# ---------------------------------------------------------------------------
from core.parser import MISSION_CN as _MCN  # noqa: E402

_mt_en = json.loads((dw.DATA_DIR / "missionTypes.json").read_text(encoding="utf-8"))
_mt_zh = json.loads((dw.DATA_DIR / "mission_types_zh.json").read_text(encoding="utf-8"))
_by_en = {}
for _code, _rec in _mt_en.items():
    _nmz = _rec.get("value") if isinstance(_rec, dict) else _rec
    if isinstance(_nmz, str) and _code in _mt_zh:
        _by_en.setdefault(_nmz.strip().lower(), _mt_zh[_code])
_matched = {k: v for k, v in _MCN.items() if k.strip().lower() in _by_en}
_conflicts = [
    (k, v, _by_en[k.strip().lower()]) for k, v in _matched.items() if v != _by_en[k.strip().lower()]
]
assert not _conflicts, f"MISSION_CN 与官方表仍有冲突：{_conflicts}"
assert len(_matched) == 28, f"能与官方表对上的应有 28 条，实得 {len(_matched)}"
assert _MCN["infested salvage"] == "INFESTED 资源回收"
# 反查：旧叫法仍可筛（`FissureFilter` 用 _CN_TO_MISSION）
from core.parser import _CN_TO_MISSION  # noqa: E402

assert _CN_TO_MISSION["INFESTED 资源回收"] == "infested salvage"
assert _CN_TO_MISSION["感染打捞"] == "infested salvage"
print(f"§六 MISSION_CN：与官方任务类型表对齐 {len(_matched)} 条 / 冲突 0（原 1：infested salvage）")

# ---------------------------------------------------------------------------
# §二 `|val|` / `<>` 模板标记清洗（2026-09-28）
# ---------------------------------------------------------------------------
# 缺陷（审核线上实测）：深层科研卡出现一行「嗜睡护盾：护盾充能延迟增加 |val|%。」
# 来源 `/Lotus/Language/Conquest/PersonalMod_ShieldDelay_Desc` —— 官方原文自带**变量槽** `|val|`。
# 修法：把两类语义**集中在同一处定义**（`de_worldstate` 顶部「占位符/模板标记单一真源」块）：
#   ① 不可用（`_is_placeholder`：`[PH]` 前缀 + **小写变量槽**）⇒ 视同无键走回落；
#   ② 可清洗（`_clean_lang_text`：`<>` 图标占位符 + `|COLOR_*|` 富文本）⇒ 剥标记、**留正文**。
_PH_K = "/Lotus/Language/Conquest/PersonalMod_ShieldDelay_Desc"
assert dw._load("languages_zh.json").get(_PH_K) == "护盾充能延迟增加 |val|%。", "原始值应自带 |val|"
assert dw.language_text_zh(_PH_K) == "", "含 |val| 的值必须视为无键（不许上卡半成品）"
assert dw._card_lang_by_tail("PersonalMod_ShieldDelay_Desc") == ("", "")

# 判据正例（两类「不可用」）
for _s in (
    "[PH] TECHROT CLOUD",
    "[ph] Heat Status Effect",
    "护盾充能延迟增加 |val|%。",
    "增加 |duplicate_num| 层额外异常状态层数。",
    "|val|% 电击伤害",
):
    assert dw._is_placeholder(_s), _s
assert not dw._is_placeholder("")
# 判据反例（**不得误伤**）—— 大写槽 / 富文本 / 数字段 / 含 PH 的普通词
for _s in (
    "|COLOR_POS|100%|COLOR_END|",
    "|COUNT| 名敌人",
    "|STAT1|% 技能强度",
    "|1| 项操作",
    "奖励：<CREDITS>105,000",
    "（英文：PHAEDRA）",
    "PHAGE 是一种感染体",
    "PHANTASMA 幻影",
    "击中 Phorid 后撤离",
    "[PHX] 不是占位符前缀",
):
    assert not dw._is_placeholder(_s), _s
print("§二 判据：5 条正例 + 10 条反例（COLOR/COUNT/STAT1/数字段/PHAGE/PHAEDRA）全部符合预期")

# ★ 反例 2 条：**含标记但正文必须保留**
assert (
    dw.language_text_zh("/Lotus/Language/CircleOfHell/CoHHarrowEximusDamageBoost_Desc")
    == "卓越者单位不再掉落球体，但是受到的伤害增加 100%。"
)
assert dw.language_text_zh("/Lotus/Language/Narmer/ArchonCrystalOrangeName") == "黄玉执刑官源力石"
assert (
    dw.language_text_zh("/Lotus/Language/Narmer/ArchonCrystalOrangeNameNoIcon")
    == "黄玉执刑官源力石"
)
print("§二 反例护栏：|COLOR_POS|100%|COLOR_END| 剥标记后保留「…100%。」；<SHARD…> 剥后保留全名")

# ★ 最小夹具（§二.3）：走**真实泄露链路**（_conquest_text → fmt_archimedea），
#   断言产出**不含** `|val|`（回落成「纯名称」或英文名均可，但不许是带标记的半成品）。
_nm, _desc = dw._conquest_text("PersonalMod_ShieldDelay", "CT_LAB")
assert _nm, "名称应仍可取到（不能因为描述坏掉把整条丢掉）"
assert _desc == "", f"含 |val| 的描述应落空，实得 {_desc!r}"
# `fmt_archimedea` 在 missions 为空时会提前返回 ⇒ 夹具必须带一个最小任务，
# 否则变量段根本不渲染（第一版夹具就是踩了这个，断言「名称仍在」直接红）。
_arch = {
    "expiry": "",
    "risks": [],
    "missions": [
        {
            "missionType": "防御",
            "faction": "",
            "difficulties": [{"tag": "普通", "deviation": "密闭装甲", "risks": []}],
        }
    ],
    "variables": [{"name": _nm, "description": _desc}],
}
_arch_title, _arch_lines = fmt.fmt_archimedea(_arch, "深层科研")
_joined = "\n".join(_arch_lines)
for _bad in ("|val|", "<DT_", "[PH]"):
    assert _bad not in _joined, f"深层科研卡残留 {_bad}：{_joined!r}"
assert _nm in _joined, f"个人减益名称应仍在卡上：{_joined!r}"
print(f"§二 最小夹具：PersonalMod_ShieldDelay → 产出 {_arch_lines[-2:]!r}（无 |val|）")

# ★ 全局残留断言（§二.4，三类模式；上一批的 [PH] 版在这里扩成三类）
_RES_RE = (re.compile(r"\|[A-Za-z_]{1,24}\|"), re.compile(r"<[A-Z_]{3,40}>"), re.compile(r"\[PH\]"))
_CARD_NS = (
    "/Lotus/Language/1999/",
    "/Lotus/Language/Items/",
    "/Lotus/Language/Weapons/",
    "/Lotus/Language/Narmer/",
    "/Lotus/Language/CircleOfHell/",
    "/Lotus/Language/Conquest/",
)


def _residue(text: str) -> str:
    for _r in _RES_RE:
        _m = _r.search(text or "")
        if _m:
            return _m.group(0)
    return ""


# ① **数据面**（完整）：卡面命名空间里每个键的查询结果都不得带残留
_n_res = 0
for _tbn in ("languages_zh.json", "zh_ext.json"):
    for _k in dw._load(_tbn) or {}:
        if not (isinstance(_k, str) and _k.startswith(_CARD_NS)):
            continue
        _out = dw.language_text_zh(_k)
        assert not _residue(_out), f"{_k} 产出带残留：{_out!r}"
        _n_res += 1
print(f"§二 数据面残留扫描：{_n_res} 个卡面键，产出零残留（三类模式）")

# ② **卡面面**：把能用冻结夹具驱动的 fmt_* 全渲染一遍，任何产出行都不得带残留
_B = b  # 顶部已解析的夹具 bundle
_SWEEP = [
    (
        "fmt_timers",
        (
            [
                ("夜灵平野", _B["cetusCycle"]),
                ("魔胎之境", _B["cambionCycle"]),
                ("地球", _B["earthCycle"]),
                ("金星", _B["vallisCycle"]),
                ("双衍王境", _B["duviriCycle"]),
                ("扎里曼号", _B["zarimanCycle"]),
            ],
        ),
    ),
    ("fmt_cetus", (_B["cetusCycle"], _B["vallisCycle"], _B["cambionCycle"], _B["earthCycle"])),
    ("fmt_sortie", (_B["sortie"],)),
    ("fmt_archon", (_B["archonHunt"],)),
    ("fmt_invasions", (_B["invasions"],)),
    ("fmt_fissures", (_B["fissures"],)),
    ("fmt_duviri_dummy", None),  # 占位：下面按需跳过
    ("fmt_nightwave", (_B["nightwave"],)),
    ("fmt_void_storms", (_B["voidStorms"],)),
    ("fmt_void_trader", (_B["voidTrader"],)),
    ("fmt_synth_targets", (_B["synthTargets"],)),
    ("fmt_daily_deals", (_B["dailyDeals"],)),
    ("fmt_flash_sales", (_B["flashSales"],)),
    ("fmt_news", (_B["news"],)),
    ("fmt_conclave", (_B["conclaveChallenges"],)),
    ("fmt_clan_rewards", (_B["clanRewards"],)),
    ("fmt_construction", (_B["constructionProgress"],)),
    ("fmt_events", (raw.get("Events") if isinstance(raw.get("Events"), list) else [],)),
    ("fmt_prime_vault", (_B["primeVault"],)),
    ("fmt_descendia", (_B["descendia"],)),
    ("fmt_calendar", (_B["calendar"],)),
    ("fmt_archimedea", (_B["deepArchimedea"], "深层科研")),
    ("fmt_archimedea", (_B["temporalArchimedea"], "时光科研")),
    ("fmt_steel_essence_shop", ()),
    ("fmt_bounties", (_B["syndicateMissions"],)),
    ("fmt_alerts", (_B["alerts"],)),
    ("fmt_steel_path", (None,)),
    ("fmt_incursions", (None,)),
]
_n_lines = 0
for _name, _args in _SWEEP:
    _fn = getattr(fmt, _name, None)
    if _fn is None or _args is None:
        continue
    _r = _fn(*_args)
    _out_lines = _r[1] if isinstance(_r, tuple) else _r
    if isinstance(_out_lines, str):
        _out_lines = [_out_lines]
    for _ln in _out_lines or []:
        _n_lines += 1
        assert not _residue(str(_ln)), f"{_name} 产出带残留：{_ln!r}"
print(
    f"§二 卡面面残留扫描：{len([x for x in _SWEEP if x[1] is not None])} 个 fmt_* 调用，"
    f"共 {_n_lines} 行产出，零残留"
)
print("§二 模板标记清洗：断言通过")

# ---------------------------------------------------------------------------
# §一 卡面数据源改 `read_path()`（2026-09-28 裁定）
# ---------------------------------------------------------------------------
# 背景：卡面原读**包内**常量 ⇒ 自动刷新回写到不了卡面、换批只能靠发版。
# 现在两个读点（时效汇总 / 轮换卡）都走 `core_paths.read_path("rotations.json")`：
# **运行期副本（plugin_data）优先 → 包内种子回退**。
# 断言分两级：源码级（防回归）+ 行为级（注入临时运行目录，验证「优先」与「回退」两侧）。
# 结构优化 D1 起读点随 handler 分域：时效汇总在 core/commands/daily.py、
# 轮换卡（_rotation_lines）暂在 main.py —— 扫描集 = main.py + core/commands/*.py。
_SRC_ROOT = Path(__file__).resolve().parent.parent
_SRC_FILES = [_SRC_ROOT / "main.py"] + sorted((_SRC_ROOT / "core" / "commands").glob("*.py"))
_MAIN_SRC = "\n".join(p.read_text(encoding="utf-8") for p in _SRC_FILES)
assert "ROTATION_FILE" not in _MAIN_SRC, "源码仍引用已删除的包内常量（应只留注释说明）"
_code_hits = [
    ln
    for ln in _MAIN_SRC.splitlines()
    if 'core_paths.read_path("rotations.json")' in ln and not ln.lstrip().startswith("#")
]  # 排除注释里提到的那一处
assert len(_code_hits) == 2, f"两个读点都应改走 read_path（非注释行），实得 {len(_code_hits)} 处"


def _install_astrbot_stub() -> None:
    """最小 astrbot.api 桩（与 tests/test_dun.py 同款），使 main.py 可在离线环境 import。"""
    import types

    if "astrbot" in sys.modules:
        return
    pkg = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    ev = types.ModuleType("astrbot.api.event")
    mc = types.ModuleType("astrbot.api.message_components")
    st = types.ModuleType("astrbot.api.star")

    class _F:
        EventMessageType = type("X", (), {"ALL": 1, "GROUP_MESSAGE": 2, "PRIVATE_MESSAGE": 3})

        @staticmethod
        def event_message_type(*a, **k):
            return lambda f: f

        @staticmethod
        def command(*a, **k):
            return lambda f: f

        @staticmethod
        def platform(*a, **k):
            return lambda f: f

    ev.AstrMessageEvent = object
    ev.MessageChain = list
    ev.filter = _F
    mc.Image = object
    mc.Plain = object
    st.Context = object
    st.Star = type("Star", (), {"__init__": lambda self, *a, **k: None})
    st.register = lambda *a, **k: lambda cls: cls
    api.AstrBotConfig = dict
    api.logger = type(
        "L", (), {n: (lambda *a, **k: None) for n in ("info", "warning", "error", "debug")}
    )()
    api.event, api.message_components, api.star = ev, mc, st
    pkg.api = api
    sys.modules.update(
        {
            "astrbot": pkg,
            "astrbot.api": api,
            "astrbot.api.event": ev,
            "astrbot.api.message_components": mc,
            "astrbot.api.star": st,
        }
    )


import tempfile  # noqa: E402

_install_astrbot_stub()  # ★ 必须在 import main 之前
import main as _main  # noqa: E402
from core import paths as _core_paths  # noqa: E402

_MARK_BONUS = 37.7  # 运行期副本里独有的哨兵值（包内种子不含效价）
_RUNTIME_ROT = {
    "tenet": {
        "mode": "refresh_only",
        "epoch": "2026-09-12T00:00:00+00:00",
        "period_hours": 96,
        "valence_snapshot": "2026-09-28T01:06:28+00:00",
        "items": [
            {"en": "Tenet Probe", "cn": "信条·探针", "element": "Heat", "bonus": _MARK_BONUS}
        ],
    },
}
_orig_run = _core_paths._RUN  # noqa: SLF001  —— 复原用（离线未注入时为 None）
_tmp_runtime = tempfile.mkdtemp(prefix="wf_rot_runtime_")
(Path(_tmp_runtime) / "rotations.json").write_text(
    json.dumps(_RUNTIME_ROT, ensure_ascii=False), encoding="utf-8"
)
_tmp_empty = tempfile.mkdtemp(prefix="wf_rot_empty_")

_m_inst = _main.WarframeSDJK.__new__(_main.WarframeSDJK)
try:
    _core_paths.set_run_dir(_tmp_runtime)
    _txt = "\n".join(_m_inst._rotation_lines("tenet", "Ergo 信条武器轮换").lines)
    assert "信条·探针" in _txt and f"{_MARK_BONUS}%" in _txt, (
        f"卡面应读到**运行期副本**的值，实得：{_txt!r}"
    )
    assert "信条·集议" not in _txt, "不该回落到包内种子（运行期副本优先）"
    # 回退侧：运行期副本不存在 ⇒ 必须回落到**包内种子**（防把回退改丢）
    _core_paths.set_run_dir(_tmp_empty)
    _txt2 = "\n".join(_m_inst._rotation_lines("tenet", "Ergo 信条武器轮换").lines)
    assert "信条·集议" in _txt2, f"缺运行期副本时应回退包内种子，实得：{_txt2!r}"
finally:
    _core_paths.set_run_dir(_orig_run)
assert "信条·探针" not in "\n".join(_m_inst._rotation_lines("tenet", "Ergo 信条武器轮换").lines), (
    "临时目录泄漏到后续用例"
)
print(
    "§一 数据源：源码级（常量零引用 / 两读点走 read_path）+ 行为级"
    "（运行期副本优先 + 缺文件回退种子）通过"
)

# ---------------------------------------------------------------------------
# §二 数字槽（`|STAT1|` 类）并入「可清洗」+ `|COUNT|` 顺序陷阱（2026-09-28 二批）
# ---------------------------------------------------------------------------
# 裁定：数字槽与 `|COUNT|` 同族（调用方可能填数）⇒ **剥掉留正文**，**不**升级为「不可用」。
_DIGIT_SLOT = re.compile(r"\|[A-Z_]*\d[A-Z_]*\|")
_SLOT_KEYS = {
    "/Lotus/Language/1999/AbilityStatusProcsGiveAbilityStrengthAndEfficiencyDesc": "每使用技能造成一种异常状态可增加 % 技能强度和 % 技能效率，持续 秒。",
    "/Lotus/Language/1999/MessengerStoreBuyConfirm": "您确定要将 x 寄送给吗？",
    "/Lotus/Language/Items/CatbrowReflectPreceptDesc": "镜像型库娃有 % 几率将伤害倍化 % 后反射给一名敌人。",
    "/Lotus/Language/Items/WarframeModFallingImpactDesc": "从高处着地将会产生 米的范围震波，造成 伤害并震倒敌人。",
    "/Lotus/Language/Weapons/LasGooSicklesUpgradeDesc": "：获得 和 ，持续 秒。最多叠加到 层。",
}
for _k, _want in _SLOT_KEYS.items():
    _out = dw.language_text_zh(_k)
    assert _out == _want, f"{_k}\n  期望 {_want!r}\n  实得 {_out!r}"
    assert not _DIGIT_SLOT.search(_out), f"{_k} 仍有数字槽残留：{_out!r}"
    assert not dw._is_placeholder(_want), "数字槽**不**升级为不可用（剥掉留正文）"
print(f"§二 数字槽：{len(_SLOT_KEYS)} 个卡面键剥净（残留 0），且未被判「不可用」")

# ★ 顺序陷阱实测：`|COUNT|` 是**调用方填数槽**，两条填数链路各断言一次
_ch = dw._challenge_table()
_cnt_keys = [
    k for k, v in _ch.items() if isinstance(v, dict) and "|COUNT|" in (v.get("desc") or "")
]
assert len(_cnt_keys) >= 100, f"含 |COUNT| 的挑战应很多，实得 {len(_cnt_keys)}"
_cal_probe = {
    "season": "CST_WINTER",
    "yearIteration": 23,
    "expiry": "",
    "days": [
        {
            "day": 1,
            "date": "1999-01-01",
            "events": [
                {
                    "type": "CHALLENGE",
                    "name": "探针",
                    "count": 42,
                    "desc": "摧毁 |COUNT| 个储存容器",
                }
            ],
        }
    ],
}
_cal_txt = "\n".join(fmt.fmt_calendar(_cal_probe)[1])
assert "42" in _cal_txt and "|COUNT|" not in _cal_txt, f"|COUNT| 未被填数：{_cal_txt!r}"
assert (
    fmt._nw_desc("使用<DT_FIRE>火焰伤害击杀 |COUNT| 名敌人", 150) == "使用火焰伤害击杀 150 名敌人"
)
print("§二 顺序陷阱：`|COUNT|` 两条填数链路都产出数字（1999 日历 = 42；电波 = 150），清洗层未抢剥")

# ★ 残留断言扩成**四模式**，两层都重扫一遍（数据面 + 卡面面；与上一批同源，不另起炉灶）
_RES_RE = (
    re.compile(r"\|[A-Za-z_]{1,24}\|"),
    re.compile(r"\|[A-Z_]*\d[A-Z_]*\|"),
    re.compile(r"<[A-Z_]{3,40}>"),
    re.compile(r"\[PH\]"),
)
_res_n = 0
for _tbn in ("languages_zh.json", "zh_ext.json"):
    for _k in dw._load(_tbn) or {}:
        if not (isinstance(_k, str) and _k.startswith(_CARD_NS)):
            continue
        assert not _residue(dw.language_text_zh(_k)), f"{_k} 产出带四模式残留"
        _res_n += 1
_card_n = 0
for _name, _args in _SWEEP:
    _fn = getattr(fmt, _name, None)
    if _fn is None or _args is None:
        continue
    _r = _fn(*_args)
    _out_lines = _r[1] if isinstance(_r, tuple) else _r
    if isinstance(_out_lines, str):
        _out_lines = [_out_lines]
    for _ln in _out_lines or []:
        _card_n += 1
        assert not _residue(str(_ln)), f"{_name} 产出带四模式残留：{_ln!r}"
print(f"§二 四模式残留：数据面 {_res_n} 个卡面键 + 卡面面 {_card_n} 行，零残留")
print("§二 数字槽清洗：断言通过")

# ---------------------------------------------------------------------------
# §三 C3 警报解析（2026-10-03）：DE 字段是 MissionInfo（旧实现读 Mission ⇒ 全空
#   ⇒ 卡面「奖励：?」）。本段用**线上实抓的原始形态**做夹具对拍。
# ---------------------------------------------------------------------------
_ALERT_RAW = {
    "Alerts": [
        {
            "_id": {"$oid": "6abdec7a31ca47b57807bccd"},
            "Activation": {"$date": {"$numberLong": "1790863200000"}},
            "Expiry": {"$date": {"$numberLong": "1792087200000"}},
            "MissionInfo": {
                "location": "SolNode87",
                "missionType": "MT_ARTIFACT",
                "faction": "FC_CORPUS",
                "missionReward": {
                    "credits": 10000,
                    "items": ["/Lotus/StoreItems/Types/Items/ShipDecos/Plushies/Plushy2021QTCC"],
                },
                "minEnemyLevel": 20,
                "maxEnemyLevel": 30,
                "descText": "/Lotus/Language/Alerts/TennoUnitedAlert",
            },
            "Tag": "LotusGift",
        }
    ]
}
_al = dw._parse_alerts(_ALERT_RAW)
_m = (_al[0].get("mission") or {}) if _al else {}
assert (
    _al
    and _m.get("node") == "Ganymede（木星）"
    and _m.get("type") == "中断"
    and _m.get("faction") == "Corpus"
    and _m.get("min_level") == 20
    and _m.get("max_level") == 30
    and _m.get("desc") == "Tenno 联合警报"
), str(_m)
assert (_m.get("reward") or {}).get("credits") == 10000 and (_m.get("reward") or {}).get("items"), (
    str(_m.get("reward"))
)
with dw.i18n.use_lang("en"):
    assert dw._parse_alerts(_ALERT_RAW)[0]["mission"]["desc"] == "Tenno United Alert"
    assert dw._alert_title("/Lotus/Language/Alerts/LotusGiftDesc") == "Gift From The Lotus"
    assert (
        dw._alert_title("/Lotus/Language/TauPrologue/EventAlertTitle") == "Moonflesh Locus Detected"
    )
    assert not dw._alert_title("/Lotus/Language/Alerts/UnknownAlert")
_alert_community = dw.community_alerts(
    [{"id": "test-alert", "mission": {"description": "Tenno United Alert"}}], lambda n: n
)
assert _alert_community[0]["mission"]["desc"] == "Tenno 联合警报"
assert dw._alert_title("/Lotus/Language/TauPrologue/EventAlertTitle") == "探测到月华脯位置"
_news_community = [
    {
        "id": "news-both",
        "message": "Latest update",
        "translations": {"zh": "最新更新", "en": "Latest update"},
    },
    {"id": "news-en", "message": "Known Issues List", "translations": {"en": "Known Issues List"}},
]
assert [row["message"] for row in dw.community_news(_news_community)] == [
    "最新更新",
    "Known Issues List",
]
with dw.i18n.use_lang("en"):
    assert [row["message"] for row in dw.community_news(_news_community)] == [
        "Latest update",
        "Known Issues List",
    ]
_t3, _l3 = fmt.fmt_alerts(_al)
# ★ 2026-10-11 第二步改版：警报行改为「· 节点　类型　等级　奖励　剩…」表格行（卡首另有摘要行），
#   断言对象由 _l3[0] 改为首条「· 」数据行；语义不变（奖励不再「?」、四项信息都在）。
_l3 = [ln for ln in _l3 if ln.startswith("· ")]
assert (
    _l3
    and "?" not in _l3[0]
    and "Ganymede" in _l3[0]
    and "中断" in _l3[0]
    and "20-30级" in _l3[0]
    and "1万现金" in _l3[0]
), str(_l3)
_l4 = fmt.fmt_alerts(
    [{**_al[0], "mission": {**_m, "reward": {**_m["reward"], "item_names": ["2021 年 QTCC 玩偶"]}}}]
)[1]
_l4 = [ln for ln in _l4 if ln.startswith("· ")]
assert _l4 and "2021 年 QTCC 玩偶" in _l4[0], str(_l4)
print("§三 C3 警报解析：MissionInfo 补全 / 奖励不再「?」/ 中文名优先 —— 断言通过")

# ============================================================================
# §四 警报奖励中文名（2026-10-04）：StoreItems 反查表 + 路径归一 + 三级回落
# ============================================================================
import asyncio  # noqa: E402

from core.api_client import (  # noqa: E402
    WarframeClient,
    store_item_zh,
    store_items_path_variants,
)

# ① 反查表：线上实测三条（QTCC 玩偶；键名不规则 —— Plush2021QTCCName 掉 y、
#    PlushyVirminkQTCCDecoName 多 Deco，绝不能用「末段 + Name」硬拼）
for _p, _zh in (
    ("/Lotus/StoreItems/Types/Items/ShipDecos/Plushies/Plushy2021QTCC", "征服库阿卡玩偶"),
    ("/Lotus/StoreItems/Types/Items/ShipDecos/Plushies/Plushy2022QTCC", "征服梭歌玩偶"),
    ("/Lotus/StoreItems/Types/Items/ShipDecos/Plushies/PlushyVirminkQTCC", "征服弗鸣克玩偶"),
):
    assert store_item_zh(_p) == _zh, (_p, store_item_zh(_p))
# ② 导出键形态（无 StoreItems 段）直接命中；未知路径返回空（绝不造名）
assert store_item_zh("/Lotus/Types/Items/ShipDecos/Plushies/Plushy2021QTCC") == "征服库阿卡玩偶"
assert store_item_zh("/Lotus/StoreItems/Types/Items/Nope/Unknown") == ""
# ③ 路径归一三态
_vs = store_items_path_variants("/Lotus/StoreItems/Types/Items/ShipDecos/Plushies/Plushy2021QTCC")
assert "/Lotus/Types/Items/ShipDecos/Plushies/Plushy2021QTCC" in _vs, _vs


# ④ 三级回落整链：新表 → WM gameRef → 未收录（WM 装饰品为空，模拟其返回 []）
async def _resolve_probe():
    c = WarframeClient()

    async def _wm():
        return []

    c.wm_items = _wm  # type: ignore[method-assign]
    data = [
        {
            "mission": {
                "reward": {
                    "item": "Plushy2021 QTCC",
                    "items": [
                        "/Lotus/StoreItems/Types/Items/ShipDecos/Plushies/Plushy2021QTCC",
                        "/Lotus/StoreItems/Types/Items/Nope/Unknown",
                    ],
                }
            }
        }
    ]
    rw = (await c._resolve_alert_items(data))[0]["mission"]["reward"]
    assert rw["item_names"] == ["征服库阿卡玩偶"], rw
    assert rw["item"] == "征服库阿卡玩偶" and rw["item_unknown"] == ["Unknown"], rw
    d2 = [
        {
            "mission": {
                "reward": {
                    "item": "Unknown",
                    "items": ["/Lotus/StoreItems/Types/Items/Nope/Unknown"],
                }
            }
        }
    ]
    rw2 = (await c._resolve_alert_items(d2))[0]["mission"]["reward"]
    assert rw2["item"] == "Unknown（未收录）" and rw2["item_names"] == [], rw2
    return rw


rw_ok = asyncio.run(_resolve_probe())
print("§四 警报奖励中文名：反查表（三条玩偶）/ 路径归一 / 三级回落不造名 —— 断言通过")


# ⑤ 《奔赴 Tau 星系》活动警报 countedItems ×50。
#    修前：卡面「RoadToTauEventResource（未收录）」且数量丢失。
#    官方名在 WFCD i18n 补充表（de/name_zh_wfcd.json，DE 官方导出尚无此条）。
_TAU = "/Lotus/Types/Gameplay/Events/RoadToTauEvent/RoadToTauEventResource"
assert dw.official_item_zh(_TAU) == "月华脯", dw.official_item_zh(_TAU)
assert dw.official_item_zh("/Lotus/Types/Nope/Unknown") is None  # 查不到不造名、不回落英文
_raw_tau = {
    "Alerts": [
        {
            "_id": {"$oid": "tau1"},
            "Expiry": {"$date": {"$numberLong": "4102444800000"}},
            "MissionInfo": {
                "location": "SolNode1",
                "missionType": "MT_EXTERMINATION",
                "faction": "FC_INFESTATION",
                "minEnemyLevel": 50,
                "maxEnemyLevel": 50,
                "descText": "/Lotus/Language/TauPrologue/EventAlertTitle",
                "missionReward": {
                    "credits": 17000,
                    "items": None,
                    "countedItems": [
                        {"ItemType": _TAU, "ItemCount": 50},
                        {"ItemType": "/Lotus/Types/Nope/UnknownThing", "ItemCount": 3},
                    ],
                },
            },
        }
    ]
}
_al_tau = dw._parse_alerts(_raw_tau)
assert _al_tau[0]["mission"]["reward"]["counts"] == [50, 3], _al_tau[0]["mission"]["reward"]


async def _tau_probe(rows):
    c = WarframeClient()

    async def _wm():
        return []

    c.wm_items = _wm  # type: ignore[method-assign]
    try:
        return await c._resolve_alert_items(rows)
    finally:
        await c.close()


def _test_region_enemies_and_blueprints():
    from collections import Counter

    raw = dw._load_file("solNodes.json")
    regions = {k: v["factionIndex"] for k, v in dw.nodes_zh().items() if "factionIndex" in v}
    assert len(regions) == 281
    assert all(dw._load_file("nodes_en.json")[k]["factionIndex"] == v for k, v in regions.items())
    missing = [key for key in regions if not raw.get(key, {}).get("enemy")]
    rows = dw._parse_fissures({"ActiveMissions": [{"Node": key} for key in missing]})
    assert Counter(r["enemy"] for r in rows) == {
        "Infested": 1,
        "Orokin": 7,
        "Scaldra": 6,
        "Techrot": 3,
        "Fornax Drowners": 6,
        "Sump Dazannah": 6,
    }
    assert all(dw.sol_node(k)["enemy"] == v["enemy"] for k, v in raw.items() if v.get("enemy"))
    root = "/lotus/types/recipes/warframerecipes/"
    recipes = [
        k.removesuffix("chassiscomponent") + "blueprint"
        for k in dw._load_file("name_en.json")
        if k.startswith(root) and k.endswith("chassiscomponent")
    ]
    assert len(recipes) >= 120
    assert dw.item_name_opt(root + "AnimaBlueprint") == "Equinox 黑夜 蓝图"
    assert dw.item_name_opt(root + "AnimusBlueprint") == "Equinox 白昼 蓝图"
    for lang, suffix in (("zh", "蓝图"), ("en", "Blueprint")):
        with dw.i18n.use_lang(lang):
            assert all(dw.item_name_opt(p) for p in recipes)
            for stem, name in (("Sentient", "Caliban"), ("Ash", "Ash"), ("Brysko", "Brysko")):
                path = f"/Lotus/StoreItems/Types/Recipes/WarframeRecipes/{stem}Blueprint"
                reward = {"items": [path]}
                asyncio.run(_tau_probe([{"mission": {"reward": reward}}]))
                assert reward["item"] == dw.item_name(path) == f"{name} {suffix}", reward
            assert dw.item_name_opt(root + "unknownblueprint") is None


_test_region_enemies_and_blueprints()
_al_tau = asyncio.run(_tau_probe(_al_tau))
_rw_tau = _al_tau[0]["mission"]["reward"]
assert _rw_tau["item_names"] == ["月华脯 ×50"], _rw_tau
_t_tau, _l_tau = fmt.fmt_alerts(_al_tau)
assert any("月华脯 ×50" in ln and "1.7万现金" in ln for ln in _l_tau), _l_tau
assert not any("RoadToTauEventResource" in ln for ln in _l_tau), _l_tau
with dw.i18n.use_lang("en"):
    _tau_en = asyncio.run(_tau_probe(dw._parse_alerts(_raw_tau)))
    assert _tau_en[0]["mission"]["reward"]["item_names"] == ["Moonflesh ×50"]
    _, _lines_tau_en = fmt.fmt_alerts(_tau_en)
    assert any("Moonflesh Locus Detected" in ln for ln in _lines_tau_en), _lines_tau_en
    assert any("Moonflesh ×50" in ln for ln in _lines_tau_en), _lines_tau_en
# 全部未收录时：末段 + （未收录）+ 数量（不造名字）
_rw_u = asyncio.run(
    _tau_probe([{"mission": {"reward": {"items": ["/Lotus/Types/Nope/X"], "counts": [7]}}}])
)[0]["mission"]["reward"]
assert _rw_u["item"] == "X（未收录） ×7" and _rw_u["item_names"] == [], _rw_u
print("§四⑤ 警报 countedItems 数量保留 + WFCD i18n 补充表命中「月华脯 ×50」—— 断言通过")


# ---------------------------------------------------------------------------
# §B11（2026-10-11）世界状态解析审计修复：逐项回归（内嵌桩，不联网）
# ---------------------------------------------------------------------------
def _ld(ms: int) -> dict:
    return {"$date": {"$numberLong": str(ms)}}


_NOW = 1791680400000  # 2026-10-11T01:00:00Z（毫秒）

# ⑨ _ms 兼容 {"$date": ISO 串} / {"$date": 数字} / 嵌套 $numberLong / 秒级
assert dw._ms({"$date": "2026-10-11T01:00:00Z"}) == _NOW
assert dw._ms({"$date": "2026-10-11T01:00:00.000+00:00"}) == _NOW
assert dw._ms({"$date": _NOW}) == _NOW
assert dw._ms(_ld(_NOW)) == _NOW and dw._ms(_NOW // 1000) == _NOW
assert dw._ms({"$date": "not-a-date"}) is None and dw._ms({"$date": None}) is None

# ⑨ 单段失败不拖垮整包：坏掉的 section 置空，其余照常
_bad = dict(raw)
_bad["VoidTraders"] = "x"
_bad["Invasions"] = [None]
_bad["SeasonInfo"] = ["x"]
_bb = dw.parse_worldstate(_bad, now_ms=1788964350000)
assert not _bb["voidTrader"].get("active") and not _bb["voidTrader"].get("inventory")
assert _bb["invasions"] == [] and _bb["nightwave"] == {}, (_bb["invasions"], _bb["nightwave"])
assert _bb["fissures"] and _bb["sortie"], "其余 section 必须照常解析"
# ★ P09（2026-10-21）：解析失败的段记进 _failed（与「真没事件」区分），好的段不进；干净包为空
assert _bb["_failed"] and set(_bb["_failed"]) <= {"voidTrader", "invasions", "nightwave"}, _bb[
    "_failed"
]
assert "fissures" not in _bb["_failed"] and "sortie" not in _bb["_failed"], _bb["_failed"]
assert dw.parse_worldstate(raw, now_ms=1788964350000)["_failed"] == [], "干净包不得有失败段"
print("P09 失败段：", _bb["_failed"])
import asyncio as _aio09  # noqa: E402

from core import api_client as _AC09  # noqa: E402

_c09 = _AC09.WarframeClient.__new__(_AC09.WarframeClient)
_c09.worldsource = "de"


async def _bundle09():
    return _bb


async def _resilient_bundle09(platform):
    return await _bundle09()


_c09._resilient_de_bundle = _resilient_bundle09
try:
    _aio09.run(_c09.worldstate("pc", "invasions"))
    raise AssertionError("失败段必须报错，不能回空列表冒充「当前没有入侵」")
except _AC09.WarframeAPIError as _e09:
    assert "解析失败" in str(_e09), _e09
assert _aio09.run(_c09.worldstate("pc", "fissures")), "好段照常返回"
_bad2 = dict(raw)
_bad2["Sorties"] = [{"Activation": {"$date": "2026-10-11T00:00:00Z"}, "Boss": "SORTIE_BOSS_HEK"}]
assert dw.parse_worldstate(_bad2, now_ms=_NOW)["sortie"]["activation"].startswith("2026-10-11")

# ⑦ 希图斯：DE 包过期未轮换时按 150 分钟周期前滚（不再伪造「剩 3600s」）
_c = dw.cetus_cycle(_NOW - 600_000, _NOW)  # 过期 10 分钟 ⇒ 新周期剩 140 分钟 ⇒ 白天剩 90 分钟
assert _c["state"] == "day" and _c["expiry"] == dw._iso(_NOW + 90 * 60_000), _c
_c2 = dw.cetus_cycle(_NOW - 9000_000 - 6000_000, _NOW)  # 过期 1 周期 + 100 分钟 ⇒ 夜晚剩 50 分钟
assert _c2["state"] == "night" and _c2["expiry"] == dw._iso(_NOW + 50 * 60_000), _c2
# ⑦ 扎里曼：没有 Seed ⇒「未知」，不再默认 grineer
_zu = dw.zariman_cycle(None, _NOW + 60_000, _NOW)
assert _zu["state"] == "unknown" and _zu["stateCn"] == "未知", _zu
assert dw.zariman_cycle(3, _NOW + 60_000, _NOW)["state"] == "corpus"

# ⑤ 九重天风暴：VoidStorms 无 MissionType ⇒ 回落节点表类型
_fs = dw._parse_fissures(
    {
        "VoidStorms": [
            {
                "Node": "CrewBattleNode519",
                "ActiveMissionTier": "VoidT1",
                "Activation": _ld(_NOW),
                "Expiry": _ld(_NOW + 3600_000),
            }
        ]
    }
)
assert (
    _fs
    and _fs[0]["isStorm"]
    and _fs[0]["missionType"] == "前哨战"
    and _fs[0]["missionKey"] == "Skirmish"
), _fs
assert _fs[0]["missionType"], "风暴任务类型不得为空"

for _lang, _missing in (("zh", "节点名称暂缺"), ("en", "Node name unavailable")):
    with dw.i18n.use_lang(_lang):
        for _node in ("SolNode0", "SolNode413"):
            assert dw.sol_node(_node)["type"] == "Ancient Retribution"
            assert not dw.legacy_node_field(_node, "name")[0]
            (_row,) = dw._parse_fissures({"ActiveMissions": [{"Node": _node}]})
            assert _row["node"].startswith(_missing), _row
            assert _node not in _row["node"] and "Ancient Retribution" not in _row["node"]
            assert _row["missionKey"] == "Ancient Retribution", _row
            if _node == "SolNode413":
                assert ("虚空" if _lang == "zh" else "Void") in _row["node"], _row

# ③ 执刑官：官方词表名 + bossCode + wiki 固定档位等级
_ar = dw._parse_sortie(
    {
        "Boss": "SORTIE_BOSS_NIRA",
        "Missions": [
            {"missionType": "MT_EXTERMINATION", "node": "SolNode126"},
            {"missionType": "MT_SURVIVAL", "node": "SolNode74"},
            {"missionType": "MT_ASSASSINATION", "node": "SolNode53"},
        ],
    },
    archon=True,
)
assert _ar["boss"] == "执刑官混沌蛇主" and _ar["bossCode"] == "Nira", _ar
assert "Archon" not in _ar["boss"] and not _ar["boss"].startswith("执刑官 ")
assert [v["level"] for v in _ar["variants"]] == list(dw.ARCHON_STAGE_LEVELS)
assert dw.archon_name("SORTIE_BOSS_BOREAL") == "执刑官诡文枭主"
assert dw.archon_name("SORTIE_BOSS_AMAR") == "执刑官欺谋狼主"
# 突击不受影响：仍是节点等级
_so = dw._parse_sortie(
    {"Boss": "SORTIE_BOSS_HEK", "Variants": [{"node": "SolNode126", "missionType": "MT_DEFENSE"}]},
    archon=False,
)
assert _so["bossCode"] == "" and _so["variants"][0]["level"] == dw.node_level("SolNode126")

# ⑥ 午夜电波：/WeeklyHard/ 路径判精英
_nw = dw._parse_nightwave(
    {
        "ActiveChallenges": [
            {
                "Challenge": "/Lotus/Types/Challenges/Seasons/WeeklyHard/SeasonWeeklyHardEliteSanctuaryOnslaught"
            },
            {"Challenge": "/Lotus/Types/Challenges/Seasons/Weekly/SeasonWeeklyCompleteRace"},
        ]
    }
)
assert [c["isElite"] for c in _nw["activeChallenges"]] == [True, False], _nw

# ⑩ 入侵：Infested 口径 = (1 + Count/Goal) × 100（WFCD Invasion.ts）；Grineer/Corpus 不变
_iv = dw._parse_invasions(
    {
        "Invasions": [
            {
                "Faction": "FC_INFESTATION",
                "DefenderFaction": "FC_CORPUS",
                "DefenderMissionInfo": {"faction": "FC_INFESTATION"},
                "Count": -23632,
                "Goal": 30000,
                "Node": "SettlementNode20",
            },
            {
                "Faction": "FC_CORPUS",
                "DefenderFaction": "FC_GRINEER",
                "DefenderMissionInfo": {"faction": "FC_CORPUS"},
                "Count": -18866,
                "Goal": 47000,
                "Node": "SolNode146",
            },
        ]
    }
)
_inf = next(i for i in _iv if i["vsInfestation"])
_gc = next(i for i in _iv if not i["vsInfestation"])
assert abs(_inf["attacker_pct"] - (1 - 23632 / 30000) * 100) < 1e-6, _inf["attacker_pct"]
assert abs(_gc["attacker_pct"] - (47000 - 18866) / (2 * 47000) * 100) < 1e-6

# ⑧ Prime 重生：词表缺名的组合包不丢弃，美化名 +「（未收录）」并计数
_pv = dw._parse_prime_vault(
    {
        "PrimeVaultTraders": [
            {
                "Expiry": _ld(_NOW + 86400_000),
                "Manifest": [
                    {
                        "ItemType": "/Lotus/Types/StoreItems/Packages/MegaPrimeVault/"
                        "MPVZzzTestPrimeSinglePack",
                        "PrimePrice": 3,
                    }
                ],
                "EvergreenManifest": [],
            }
        ]
    },
    _NOW,
)
assert len(_pv["items"]) == 1 and _pv["items"][0]["name"].endswith("（未收录）"), _pv["items"]
assert _pv["unnamed"] == [_pv["items"][0]["name"]]

# 冻结 DE 货单走生产入口，遗物名字、身份、品质与货币字段分别验证。
_s1_raw = json.loads((Path(__file__).parent / "fixtures/de_worldstate.json").read_bytes())
_s1_expected = {"axi a12", "axi h5", "lith k5", "lith m7", "meso e5", "neo b6"}
for _lang, _label in (("zh", "古纪 K5 遗物"), ("en", "Lith K5 Relic")):
    with dw.i18n.use_lang(_lang):
        _vault = dw.parse_worldstate(_s1_raw, dw._ms(_s1_raw["Time"]))["primeVault"]
        _relics = {it["relic_key"]: it for it in _vault["items"] if it["kind"] == "relic"}
        assert _relics.keys() == _s1_expected, _relics
        _k5 = _relics["lith k5"]
        assert (_k5["era"], _k5["category"], _k5["quality"]) == ("Lith", "K5", "Intact")
        assert (_k5["name"], _k5["prime"], _k5["prime_currency"]) == (_label, 1, False)
        assert _label not in _vault["unnamed"]
        assert dw.planet_name("Lua") == ("月球" if _lang == "zh" else "Lua")
print("[PASS] DE 货单遗物身份、名称、品质、价格与区域")

_eterna = "/Lotus/Types/Game/Projections/T5VoidProjectionImmortalOmniA"
for _lang, _label in (("zh", "安魂 永恒 遗物"), ("en", "Requiem Eterna Relic")):
    with dw.i18n.use_lang(_lang):
        _vault = dw._parse_prime_vault(
            {"PrimeVaultTraders": [{"Manifest": [{"ItemType": _eterna, "RegularPrice": 1}]}]},
            _NOW,
        )
        (_item,) = _vault["items"]
        assert (_item["era"], _item["category"], _item["quality"]) == ("Requiem", "Eterna", "")
        assert _item["name"] == _label and not _vault["unnamed"], _vault
        assert _item["relic_key"] == fmt.relic_en_key(_label) == "requiem eterna"
        assert any(_label in _line for _line in fmt.fmt_prime_vault(_vault)[1])

with dw.i18n.use_lang("zh"):
    with patch.object(dw.drops, "relic_asset_identity", return_value={}):
        _vault = dw._parse_prime_vault(
            {"PrimeVaultTraders": [{"Manifest": [{"ItemType": _eterna}]}]}, _NOW
        )
    (_item,) = _vault["items"]
    assert _item["relic_key"] is None and _item["name"] == "安魂 永恒 遗物"
    assert not _vault["unnamed"]
    assert dw.ui("resurgence.unnamed_note", count=1) not in fmt.fmt_prime_vault_list(_vault)[1]

    _k5_path = _s1_raw["PrimeVaultTraders"][0]["Manifest"]
    _k5_row = next(_it for _it in _k5_path if "BansheeMirageVaultABronze" in _it["ItemType"])
    for _bad in ({}, {"ItemType": ""}, {"ItemType": "/Lotus/"}, {"ItemType": None}):
        for _manifest in ([_bad], [_k5_row, _bad]):
            _vault = dw._parse_prime_vault({"PrimeVaultTraders": [{"Manifest": _manifest}]}, _NOW)
            assert _vault["items"][-1]["kind"] == "unknown", _vault
            assert len(_vault["unnamed"]) == 1, _vault
            if len(_manifest) == 2:
                assert _vault["items"][0]["relic_key"] == "lith k5", _vault
print("[PASS] 无精炼档安魂永恒、词表单独命中和无效阿耶路径")

# ⑪ 商城礼包 / 活动：按到期时间戳排序（不是 timeLeft 字符串）
_fl = dw._parse_flash_sales(
    {
        "FlashSales": [
            {"TypeName": "/A", "ShowInMarket": True, "EndDate": _ld(_NOW + 9 * 60_000)},
            {"TypeName": "/B", "ShowInMarket": True, "EndDate": _ld(_NOW + 1000 * 3600_000)},
            {"TypeName": "/C", "ShowInMarket": True, "EndDate": _ld(_NOW + 23 * 3600_000)},
        ]
    },
    _NOW,
)
assert [x["_endMs"] for x in _fl] == sorted(x["_endMs"] for x in _fl), [x["timeLeft"] for x in _fl]
_gl = dw._parse_goals(
    {
        "Goals": [
            {"Tag": "A", "Expiry": _ld(_NOW + 254 * 3600_000)},
            {"Tag": "B", "Expiry": _ld(_NOW + 54 * 60_000)},
        ]
    },
    _NOW,
)
assert [g["tag"] for g in _gl] == ["B", "A"], [g["tag"] for g in _gl]

# ⑫ 翻译 / 文案
assert dw.DESCENT_TYPES["DT_UNIQUE"] == "", "DT_UNIQUE 不得编造 Assassination"
assert dw._conquest_text("DullBlades", "CT_LAB")[0] == "钝重兵刃"
assert dw._node_name("EventNode35") == "地球", dw._node_name("EventNode35")
assert (
    dw._cal_desc_clean("有 10% 的几率触发 250 伤害、 5 米范围的 辐射爆炸。")
    == "有 10% 的几率触发 250 伤害、5 米范围的辐射爆炸。"
)
print(
    "§B11 世界状态解析修复（_ms/分段兜底/希图斯前滚/扎里曼未知/风暴类型/执刑官/精英/入侵/出库/排序/译名）—— 断言通过"
)

# ---------------------------------------------------------------------------
# §B11 卡面（formatters）回归
# ---------------------------------------------------------------------------
from datetime import datetime as _dt  # noqa: E402
from datetime import timedelta as _td  # noqa: E402
from datetime import timezone as _tz  # noqa: E402


def _in(**kw) -> str:
    return (_dt.now(_tz.utc) + _td(**kw)).isoformat()


# ③ 执刑官卡：首领官方名、wiki 档位、源力石按 code 匹配
_t, _al = fmt.fmt_archon(
    {
        "boss": "执刑官混沌蛇主",
        "bossCode": "Nira",
        "expiry": _in(days=1),
        "variants": [
            {"node": "Metis（木星）", "level": "130-135级", "missionType": "歼灭"},
            {"node": "Carme（木星）", "level": "135-140级", "missionType": "生存"},
            {"node": "Themisto（木星）", "level": "145-150级", "missionType": "刺杀"},
        ],
    }
)
# ★ 2026-10-11 第二步改版：首行改为 KV「◆ 本周执刑官：…」，三阶段做成「· 阶段　节点　类型　等级」表行
assert _al[0].startswith("◆ 本周执刑官：执刑官混沌蛇主"), _al[0]
_arows = [ln for ln in _al if ln.startswith("· ")]
assert len(_arows) == 3 and "Metis（木星）" in _arows[0] and "130-135级" in _arows[0], _al
assert "145-150级" in _arows[2], _al
assert any("琥珀执刑官源力石（黄）" in ln for ln in _al), _al
assert not any("Archon" in ln for ln in _al)

# ⑩/⑫ 入侵卡：Infestation 统一显示 Infested
_t, _il = fmt.fmt_invasions(
    [
        {
            "node": "Iliad（火卫一）",
            "attacker": {"faction_code": "FC_INFESTATION", "items": []},
            "defender": {"faction_code": "FC_CORPUS", "items": ["x"]},
            "attacker_pct": 21.2,
            "defender_pct": 78.8,
            "vsInfestation": True,
        }
    ]
)
# ★ 改版后：_il[0] 是「◆ 进行中」摘要，节点标题 / 进度行各占一行（进度行是「· 进度　…」）
assert any("Infested（攻）" in ln for ln in _il) and not any("Infestation" in ln for ln in _il), _il
assert any("Infested 21% vs 79% Corpus" in ln for ln in _il), _il

# ⑪ 每日特惠：余量 = 总量 − 已售
_t, _dl = fmt.fmt_daily_deals(
    [
        {
            "item": "野马",
            "salePrice": 133,
            "originalPrice": 190,
            "total": 200,
            "sold": 63,
            "expiry": _in(hours=9),
        }
    ]
)
assert any("余量137/200" in ln for ln in _dl), _dl

# ⑪/⑫ 九重天 / 活动 / 出库：按 expiry 现算，统一「X天X小时 / X小时X分 / X分钟」
_t, _sl = fmt.fmt_void_storms(
    [
        {
            "tier": "T1",
            "nodeCn": "本达尔星团（地球比邻星域）",
            "missionType": "Skirmish",
            "expiry": _in(minutes=46, seconds=50),
            "timeLeft": "46m 43s",
        }
    ]
)
_srow = [ln for ln in _sl if ln.startswith("· ")]  # 改版后末行是注脚，取最后一条列表行
assert _srow and _srow[-1].endswith("剩余 46分钟") and "m " not in _srow[-1], _sl
_t, _el = fmt.fmt_events(
    [
        {
            "name": "热美亚裂缝",
            "expiry": _in(hours=254, minutes=58),
            "timeLeft": "254h 56m",
            "ended": False,
        }
    ]
)
assert any(ln.endswith("剩余 10天14小时") for ln in _el), _el  # 改版：「· 时限　剩…」行
_active_goals = dw._parse_goals(raw, raw["Time"] * 1000)
_, _goal_lines = fmt.fmt_events(_active_goals)
for _desc in ("封印奥布山谷的裂缝", "帮助 Konzu 消灭平野上的 Grineer 尸鬼"):
    assert any(line.startswith("· 说明") and _desc in line for line in _goal_lines), _goal_lines

_vault_names = {
    "MPVIctusPrimeSentAccessories": "扬音 Prime 守护配件",
    "MPVVayasPrimeAccessories": "指挥官盛年 Prime 配件",
    "MPVAviaPrimeArmorSet": "飞空 Prime 护甲套装",
    "MPVVervSentrexSentAccessories": "热忱圣塔斯守护配件",
    "PrimeColorPackA": "颜料包 Prime",
    "MPVIridosArmorSet": "炫彩护甲套装",
    "MPVVoidTraceBundle": "虚空光体组合包",
}
_vault = dw._parse_prime_vault(raw, dw._ms(raw["Time"]))
_vault_rows = {
    row["path"].rsplit("/", 1)[-1]: row["name"] for row in _vault["items"] + _vault["evergreen"]
}
assert {key: _vault_rows[key] for key in _vault_names} == _vault_names, _vault_rows

with dw.i18n.use_lang("en"):
    _storm = dw._parse_void_storms(
        {"VoidStorms": [{"Node": "CrewBattleNode516", "ActiveMissionTier": "VoidT2"}]}, 0
    )
    assert any("Nu-gua Mines (Neptune Proxima)" in line for line in fmt.fmt_void_storms(_storm)[1])
    assert fmt._cal_name("PRIMARY ARCANE ADAPTER") == "Primary Arcane Adapter"
_t, _vl = fmt.fmt_prime_vault_list(
    {"expiry": _in(hours=448, minutes=58), "timeLeft": "448h 56m", "items": []}
)
assert _vl[0] == "◆ 本期剩余：剩余 18天16小时", _vl[0]  # 改版：KV 答案行替代「⏳ 本期剩余」

# ★ 2026-10-16（维护者要求）：「出库」列本期出库遗物 + 每个遗物的全部部件（稀有 → 罕见 → 常见）。
#   名字取自 2026-10-16 实时 worldstate：新出库遗物简中词表常缺，回落英文「Lith B12 Relic」。
from core import wiki_intro as _wi  # noqa: E402

assert _wi.relic_rewards("Lith B12 Relic") == _wi.relic_rewards("古纪 B12 遗物") is not None
assert _wi.relic_rewards("Lith B12 Relic")["稀有"] == ["苍鹰 Prime 枪托"]
assert _wi.relic_rewards("Lith Z99 Relic") is None and _wi.relic_rewards("Foo B1") is None  # 不猜
_vr_items = [
    {"name": "Protea Prime", "kind": "frame"},
    {"name": "Axi A23 Relic", "kind": "relic", "prime": 1, "prime_currency": False},
    {"name": "Lith B12 Relic", "kind": "relic", "prime": 1, "prime_currency": False},
    {"name": "Neo Q99 Relic", "kind": "relic", "prime": 1, "prime_currency": False},
    {"name": "Ivara Prime 组合包", "kind": "pack"},
]
_t, _vr = fmt.fmt_prime_vault_list(
    {"expiry": _in(days=3), "items": _vr_items},
    relic_parts={
        it["name"]: _wi.relic_rewards(it["name"]) for it in _vr_items if it["kind"] == "relic"
    },
)
assert "◆ 出库遗物（3，瓦奇娅处用阿耶精华兑换）" in _vr, _vr
_i_lith, _i_axi = _vr.index("◆ 古纪 B12　1 阿耶精华"), _vr.index("◆ 后纪 A23　1 阿耶精华")
assert _i_lith < _i_axi, _vr  # 古纪在前、后纪在后
assert _vr[_i_lith + 1] == "· 稀有　苍鹰 Prime 枪托", _vr[_i_lith + 1]
assert _vr[_i_lith + 2].startswith("· 罕见　") and _vr[_i_lith + 3].startswith("· 常见　Forma 蓝图")
assert "· 部件　遗物表未收录（发「遗物 名称」查询）" in _vr, _vr  # 查不到不造部件
# ★ 部件按**杜卡德价值**金 / 银 / 铜上色（不按槽位稀有度）：前纪 I3 的罕见槽「Protea Prime 系统蓝图」值 100 ⇒ 金
#   （10-16 实测 WM 杜卡德榜单）；无价格（Forma）与价格源不可用时都不染色。
assert fmt.ducat_span(100, "X") == "⟦g⟧X⟦/g⟧" and fmt.ducat_span(65, "X") == "⟦s⟧X⟦/s⟧"
assert fmt.ducat_span(45, "X") == "⟦s⟧X⟦/s⟧" and fmt.ducat_span(25, "X") == "⟦b⟧X⟦/b⟧"
assert fmt.ducat_span(0, "Forma 蓝图") == "Forma 蓝图"
_i3 = [{"name": "Meso I3 Relic", "kind": "relic", "prime": 1, "prime_currency": False}]
_px = {"Protea Prime 系统蓝图": {"ducats": 100}, "苍鹰Prime蓝图": {"ducats": 65}}
_t, _vi3 = fmt.fmt_prime_vault_list(
    {"expiry": _in(days=3), "items": _i3},
    relic_parts={"Meso I3 Relic": _wi.relic_rewards("Meso I3 Relic")},
    prices=_px,
)
_row = next(ln for ln in _vi3 if ln.startswith("· 罕见"))
assert "⟦g⟧Protea Prime 系统蓝图⟦/g⟧" in _row and "⟦s⟧苍鹰 Prime 蓝图⟦/s⟧" in _row, _row
assert all("⟦" not in ln for ln in _vr), _vr  # 未给价格 ⇒ 全部不染色（不拿稀有度冒充价值）
_t, _rr = fmt.fmt_relic_rewards(
    "古纪 Lith B12",
    [{"rarity": "罕见", "name": "Protea Prime 系统蓝图"}],
    {"Protea Prime 系统蓝图": {"ducats": 100, "plat": 10, "dpp": 10.0}},
)
assert any("⟦g⟧Protea Prime 系统蓝图⟦/g⟧" in ln and "100杜" in ln for ln in _rr), _rr
_note = next(ln for ln in _vr if ln.startswith("※ 另有装饰"))
assert "Relic" not in _note and "Ivara Prime 组合包" in _note, _note  # 遗物不再被说成装饰品
_t, _vl2 = fmt.fmt_prime_vault(
    {
        "expiry": _in(days=3),
        "items": [
            {"name": "MPV Zzz（未收录）", "prime": 3, "prime_currency": True, "kind": "pack"}
        ],
        "evergreen": [],
        "unnamed": ["MPV Zzz（未收录）"],
    }
)
assert any("MPV Zzz（未收录）" in ln for ln in _vl2) and any(
    "1 件官方简中词表未收录" in ln for ln in _vl2
), _vl2

from core import render as _render  # noqa: E402
from core.commands.daily import DailyCommands  # noqa: E402
from core.commands.relic import RelicCommands  # noqa: E402
from core.parser import parse as _parse_command  # noqa: E402

with dw.i18n.use_lang("en"):
    _daily = DailyCommands()
    _daily.client = AsyncMock()
    _daily.client.prime_vault.return_value = {"items": [{"kind": "relic", "name": "Lith A1 Relic"}]}
    _daily.client.ducats_price_map.return_value = {"Akstiletto Prime Blueprint": {"ducats": 100}}
    _card = asyncio.run(_daily._h_primevault(_parse_command("primevault -en"), None, "pc"))
    assert any("Lith A1" in line for line in _card.lines), _card.lines
    assert "· Rare　⟦g⟧Akstiletto Prime Blueprint⟦/g⟧" in _card.lines, _card.lines
    assert any(
        "Forma Blueprint, Braton Prime Barrel, Vasto Prime Receiver" in line for line in _card.lines
    )
    assert not any(re.search(r"[一-鿿]", line) for line in _card.lines), _card.lines
    with patch.object(_wi, "relic_rewards", return_value={"罕见": ["未收录的原型 枪管"]}):
        _card = asyncio.run(_daily._h_primevault(_parse_command("primevault -en"), None, "pc"))
    assert "· Uncommon　Official name unavailable" in _card.lines

    _daily.client.prime_vault.return_value = {"items": [{"kind": "relic", "name": "Lith F1 Relic"}]}
    _daily.client.ducats_price_map.return_value = {
        "Odonata Prime Blueprint": {"ducats": 45, "plat": 9}
    }
    _vault = asyncio.run(_daily._h_primevault(_parse_command("primevault -en"), None, "pc"))
    _relic = RelicCommands()
    _relic.client = _daily.client
    _relic.client._aliases = {}
    _reward = asyncio.run(_relic._h_relic(_parse_command("relic Lith F1 -en"), None, "pc"))
    for _lines in (_vault.lines, _reward.lines):
        assert any("⟦s⟧Odonata Prime Blueprint⟦/s⟧" in ln for ln in _lines)
        assert all("<ARCHWING>" not in ln for ln in _lines)
    assert any("45 Ducats" in ln and "9p" in ln for ln in _reward.lines)

# 真实 DE 夹具从 Conquests 走到文字卡与 PNG，逐项核对完整说明（包括折行后的句尾）。
with dw.i18n.use_lang("en"), tempfile.TemporaryDirectory() as _cache:
    _renderer = _render.ImageRenderer(Path(_cache))
    _world = dw.parse_worldstate(raw, now_ms=1788964350000)
    for key, title, risk, ending in (
        ("deepArchimedea", "Deep Archimedea", "Entanglement", "and Parkour Velocity."),
        ("temporalArchimedea", "Temporal Archimedea", "Dense Fog", "a temporary reprieve."),
    ):
        data = _world[key]
        description = next(r["description"] for r in data["risks"] if r["name"] == risk)
        assert description.endswith(ending)
        # 复用同一份长文覆盖个人减益的独立说明分支，并验证剥去富文本标记。
        data = {
            **data,
            "variables": [{"name": "Personal modifier", "description": f"<b>{description}</b>"}],
        }
        _, body = fmt.fmt_archimedea(data, title)
        text = _render.text_card(title, body, "")
        assert text.count(description) == 2 and "<b>" not in text, text
        draws = []
        draw_text = _render.ImageDraw.ImageDraw.text

        def record_text(draw, xy, text, *args, **kwargs):
            draws.append(text)
            return draw_text(draw, xy, text, *args, **kwargs)

        with patch.object(_render.ImageDraw.ImageDraw, "text", record_text):
            png = _renderer.render(title, body)
        assert png and Path(png).is_file()
        assert "".join("".join(draws).split()).count("".join(description.split())) == 2, draws

# ⑤/⑭ 裂隙卡：风暴类型与九重天卡同译表；0 结果时给明确提示
_t, _fl2 = fmt.fmt_fissures(
    [
        {
            "tier": "Lith",
            "missionType": "Skirmish",
            "node": "本达尔星团",
            "isStorm": True,
            "expiry": _in(minutes=30),
        }
    ]
)
assert any(ln.startswith("· ") and "前哨战" in ln for ln in _fl2), (
    _fl2
)  # 改版：数据行是「· 纪元　类型　节点…」
_t, _fl3 = fmt.fmt_fissures([], flt=lambda f: False)
assert _fl3 == ["◆ 结果：当前筛选条件下没有进行中的裂隙"], _fl3  # 改版：0 结果也是 KV 答案行

# ① 时效卡：虚空商人未到 ⇒「X 后抵达」；扎里曼 Corpus / Grineer；双衍中文；标签 ≤10 字
_t, _tl = fmt.fmt_timers(
    [
        ("虚空奸商", {"activation": _in(days=5, hours=12), "expiry": _in(days=7, hours=12)}),
        ("扎里曼派系", {"expiry": _in(hours=1)}),
        ("双衍王境", {"expiry": _in(hours=1)}),
    ]
)
# ★ 2026-10-11 第二步改版：时效卡分「开放世界 / 每日 / 每周 / 其它周期」四段，行为「· 名称　内容　计时」；
#   双衍的「悲伤/恐惧/…」情绪全名单从说明列移出（卡面只写「情绪轮换」，当前情绪看「夜灵」卡）。
_trow = {ln.split("　")[0][2:]: ln for ln in _tl if ln.startswith("· ")}
assert _trow["虚空商人"].endswith("后抵达") and "剩余" not in _trow["虚空商人"], _trow
assert "Corpus / Grineer" in _trow["扎里曼号"] and "先锋" not in _trow["扎里曼号"], _trow
assert "情绪轮换" in _trow["双衍王境"] and "Sorrow" not in _trow["双衍王境"], _trow
assert all(len(v[1]) <= 10 for v in fmt._TIMER_DESC.values())
print("§B11 卡面（执刑官/入侵/特惠/九重天/活动/出库/裂隙/时效）—— 断言通过")


# 社区后备：真实抓包同形字段，走现有赏金卡格式化入口。
import copy  # noqa: E402

_community_bounties = [
    {
        "syndicate": "Ostrons",
        "jobs": [
            {
                "id": "ReclamationBountyTheft1793378461440",
                "uniqueName": "/Lotus/Types/Game/MissionDecks/EidolonJobMissionRewards/TierATableARewards",
                "type": "Reclaim the Stolen Artifact",
                "enemyLevels": [5, 15],
            }
        ],
    },
    {
        "syndicate": "Solaris United",
        "jobs": [
            {
                "id": "VenusHelpingJobCaches1793378461440",
                "uniqueName": "/Lotus/Types/Game/MissionDecks/VenusJobMissionRewards/VenusTierATableARewards",
                "type": "Seems Legit",
                "enemyLevels": [5, 15],
            }
        ],
    },
    {
        "syndicate": "Entrati",
        "jobs": [
            {
                "id": "DeimosCrpSurvivorBounty1793378461440",
                "uniqueName": "/Lotus/Types/Game/MissionDecks/DeimosMissionRewards/TierATableARewards",
                "type": "For Science!",
                "enemyLevels": [5, 15],
            }
        ],
    },
]
_community_before = copy.deepcopy(_community_bounties)
_adapted_bounties = dw.adapt_community_syndicate_missions(_community_bounties)
assert _community_bounties == _community_before
for _kw, _expected in [("地球", "取回被偷的器物"), ("金星", "鹰嘴板"), ("火卫二", "为了科学！")]:
    _ct, _cl = fmt.fmt_bounties(_adapted_bounties, _kw)
    assert any(_expected in _ln for _ln in _cl), (_kw, _cl)
    assert any(_ln.startswith("　　") for _ln in _cl), (_kw, _cl)
_unknown_bounties = copy.deepcopy(_community_bounties[:1])
_unknown_bounties[0]["jobs"][0].update(id="UnknownTask1793378461440", type="Readable unknown task")
_unknown_adapted = dw.adapt_community_syndicate_missions(_unknown_bounties)
assert _unknown_adapted[0]["jobs"][0]["_jobFinal"] == []
assert any("Readable unknown task" in _ln for _ln in fmt.fmt_bounties(_unknown_adapted, "地球")[1])
# 标识前缀相似、地区错误、同名合一众分支均不得误用普通任务名。
for _bad_id, _bad_synd, _table in [
    ("ReclamationBountyTheftExtra1793378461440", "Ostrons", "TierATableARewards"),
    ("ReclamationBountyTheft1793378461440", "Entrati", "TierATableARewards"),
    ("ReclamationBountyTheft1793378461440", "Ostrons", "NarmerTableARewards"),
]:
    _probe = [
        {
            "syndicate": _bad_synd,
            "jobs": [{"id": _bad_id, "uniqueName": _table, "type": "Original"}],
        }
    ]
    _got = dw.adapt_community_syndicate_missions(_probe)[0]["jobs"][0]
    if "Narmer" in _table:
        assert _got["_jobName"] == "夺取资源", _got
    else:
        assert _got["_jobName"] == "Original" and _got["_jobFinal"] == [], _got
_adapted_bounties[0]["jobs"][0]["enemyLevels"].append(999)
assert _community_bounties == _community_before
print("社区赏金后备：三地区名称/奖励、未知任务、分支匹配与输入不可变——断言通过")


def _community_parity():
    from core.api_client import WarframeClient, _WORLDSTATE_BUNDLE_SECTIONS

    assert _WORLDSTATE_BUNDLE_SECTIONS == b.keys() - {"arbitration", "steelPath", "_failed"}

    early = "2026-11-25T10:00:00+00:00"
    later = "2026-11-25T11:00:00+00:00"
    news = [
        {"message": "earlier", "date": early, "priority": 1},
        {"message": "regular", "date": later},
        {"message": "highlight", "date": later, "priority": 1, "isCommunity": True},
        {"message": "undated"},
    ]
    de_news = {
        "Events": [
            {
                "Messages": [{"LanguageCode": "en", "Message": row["message"]}],
                "Date": row.get("date"),
                "Priority": row.get("priority"),
                "Community": row.get("isCommunity"),
            }
            for row in news
        ]
    }
    fields = ("message", "date", "priority", "community")
    assert [tuple(row[key] for key in fields) for row in dw.community_news(news)] == [
        tuple(row[key] for key in fields) for row in dw._parse_news(de_news)
    ]
    assert [r["message"] for r in dw.community_news(news)] == [
        "highlight",
        "regular",
        "earlier",
        "undated",
    ]

    challenges = [
        ("Weekly Mission", "每周任务"),
        ("Win 6 matches of any Game Type", "赢得 6 场比赛"),
        ("Win 1 match", "赢得 1 场比赛"),
        ("Complete 3 Daily Challenges", "完成 3 项每日挑战"),
        ("Complete 6 matches of any Game Type", "完成 6 场比赛"),
        ("Complete 1 match", "完成 1 场比赛"),
        ("Capture 3 Cephalons", "捕获 3 个中枢"),
        ("Return 1 Cephalon", "归还 1 个中枢"),
        ("Get 2 Warframe Ability kills", "使用战甲技能击杀 2 名敌人"),
        ("Get 1 Warframe Ability kill in a match", "单场比赛中使用战甲技能击杀 1 名敌人"),
        ("Kill 3 enemies with your Primary Weapon", "用主武器击杀 3 名敌人"),
        ("Kill 3 enemies with your Secondary Weapon", "用副武器击杀 3 名敌人"),
        ("Kill 3 enemies with your Melee Weapon", "近战击杀 3 名敌人"),
        ("Kill 3 enemies with headshots", "爆头击杀 3 名敌人"),
        ("Kill 3 enemies while airborne", "滞空击杀 3 名敌人"),
        ("Kill 3 enemies while sliding", "滑行中击杀 3 名敌人"),
        ("Steal the ball 3 times", "抢断月动球 3 次"),
        ("Strike opponents carrying the ball 3 times", "冲撞持球对手 3 次"),
        ("Score 3 goals", "射门得分 3 次"),
        ("Pass the ball 3 times", "传出月动球 3 次"),
        ("Intercept 3 passes", "拦截 3 次传球"),
        ("Catch the ball 3 times", "接住月动球 3 次"),
        ("Win a match", "赢得一场比赛"),
        ("Unknown challenge 3", "Unknown challenge 3"),
    ]
    rows = [
        {
            "description": en,
            "mode": "Any Mode",
            "categoryKey": "week_root",
            "amount": int(match[0]) if (match := re.search(r"\d+", en)) else None,
        }
        for en, _ in challenges
    ]
    converted = dw.community_conclave(rows)
    assert [r["text"] for r in converted] == [zh for _, zh in challenges]
    assert all(r["value"] is None and r["cat"] == "每周" for r in converted)
    assert "×" not in "\n".join(fmt.fmt_conclave(converted)[1])
    with dw.i18n.use_lang("en"):
        assert [r["text"] for r in dw.community_conclave(rows)] == [en for en, _ in challenges]

    ref_base = "/Lotus/Upgrades/Calendar/"
    events = [
        {"type": "oVeRRide", "upgrade": {"title": "Heavy Javelin"}},
        {
            "type": "renamed",
            "challenge": None,
            "upgrade": {"title": "Electric Damage Per Distance"},
        },
        {"challenge": {"title": "Null and Void", "description": "Kill 100 Techrot with Abilities"}},
        {
            "type": "bonus",
            "uniqueName": "/Lotus/Types/StoreItems/Packages/Calendar/CalendarVosforPack",
        },
    ]
    for lang, names in (
        ("zh", ["重型标枪", "电势积累"]),
        ("en", ["Heavy Javelin", "Static Buildup"]),
    ):
        with dw.i18n.use_lang(lang):
            calendar = dw.community_calendar({"days": [{"date": "1999-01-01", "events": events}]})
            rows = calendar["days"][0]["events"]
            official = dw._parse_calendar(
                {
                    "Days": [
                        {
                            "day": 1,
                            "events": [
                                {"type": "CET_UPGRADE", "upgrade": ref_base + tail}
                                for tail in ("RadialJavelinOnHeavy", "ElectricDamagePerDistance")
                            ],
                        }
                    ]
                },
                0,
            )["days"][0]["events"]
            assert [dict(r, source="de") for r in rows[:2]] == official
            assert all(r["desc"] for r in rows[:2])
            assert [r["name"] for r in rows[:2]] == names
            assert [r["type"] for r in rows] == ["UPGRADE", "UPGRADE", "CHALLENGE", "REWARD"]
            assert calendar["noKey"] == []

    region_names = ["Ostrons", "Solaris United", "Entrati", "The Holdfasts", "Cavia", "The Hex"]
    region_keys = [
        "CetusSyndicate",
        "SolarisSyndicate",
        "EntratiSyndicate",
        "ZarimanSyndicate",
        "EntratiLabSyndicate",
        "HexSyndicate",
    ]
    syndicates = [{"syndicate": name, "jobs": []} for name in region_names]
    syndicates[1]["jobs"] = [{"type": "Existing job"} for _ in range(7)]
    syndicates[2].update(
        syndicate="英择谛",
        syndicateKey="Entrati",
        jobs=[
            {
                "type": f"Isolation Vault Chamber {c}",
                "rewardTable": f"VaultBountyTier{c}TableARewards",
            }
            for c in "ABC"
        ],
    )
    for lang in ("zh", "en"):
        with dw.i18n.use_lang(lang):
            adapted = dw.adapt_community_syndicate_missions(syndicates)
            assert [row["syndicateKey"] for row in adapted] == region_keys
            assert [row["syndicate"] for row in adapted] == [
                "英择谛" if name == "Entrati" else name for name in region_names
            ]
            solaris = adapted[1]["jobs"]
            assert len(solaris) == 8
            official = dw._parse_syndicate_missions(
                {"SyndicateMissions": [{"Tag": "SolarisSyndicate"}]}
            )[0]["jobs"][0]
            assert solaris[-1] == official
            assert dw.adapt_community_syndicate_missions(adapted)[1]["jobs"] == solaris
            supplied = {
                "id": "NokkoColonyEnterpriseSP1793378461440",
                "type": "Nokko",
                "uniqueName": "/Lotus/Types/Game/NokkoColonyRewardsSteelB",
            }
            upstream = dict(syndicates[1], jobs=[*syndicates[1]["jobs"], supplied])
            assert len(dw.adapt_community_syndicate_missions([upstream])[0]["jobs"]) == 8
            card = "\n".join(fmt.fmt_bounties(adapted, "vault")[1])
            assert "Chamber" not in card
            assert all(
                dw.i18n.L(f"{i} 级隔离库赏金", f"Isolation Vault Tier {i}") in card
                for i in (1, 2, 3)
            ), card

    now_ms = 1788964350000
    expiry = dw._iso(now_ms + 90_000)
    payload = {
        "timestamp": dw._iso(now_ms),
        "fissures": [],
        "cetusCycle": {"state": "night", "expiry": expiry},
        "earthCycle": {"state": "day"},
        "vallisCycle": {"state": "upstream"},
        "duviriCycle": {"state": "upstream"},
        "cambionCycle": {"state": "vome", "expiry": expiry},
        "zarimanCycle": {"state": "Corpus", "expiry": expiry},
    }
    client = object.__new__(WarframeClient)
    client.worldstate_base = "https://community.test"
    bad_calendar, _ = client._convert_community_ws(
        dict(payload, calendar={"days": [{"events": [{"type": "unknown"}, {"type": "override"}]}]}),
        False,
        now_ms / 1000,
    )
    assert bad_calendar["calendar"] is None and "calendar" in bad_calendar["_failed"]
    bundle, valid_until = client._convert_community_ws(payload, False, now_ms / 1000)
    assert bundle["earthCycle"] == dw.earth_cycle(bundle["cetusCycle"])
    assert bundle["earthCycle"]["state"] == "night" and not bundle["earthCycle"]["isDay"]
    de = dw.parse_worldstate(raw, now_ms=now_ms)
    assert bundle["vallisCycle"] == de["vallisCycle"]
    assert bundle["duviriCycle"] == de["duviriCycle"]
    assert valid_until == min(
        dw._ms(de[k]["expiry"]) / 1000 for k in ("vallisCycle", "duviriCycle")
    )
    with patch("core.api_client.time.time", return_value=now_ms / 1000 + 30):
        for endpoint in ("cetusCycle", "earthCycle", "cambionCycle", "zarimanCycle"):
            assert client._community_value(bundle, endpoint)["timeLeft"] == dw._fmt_left(60_000)
        for endpoint in ("vallisCycle", "duviriCycle"):
            left = dw._ms(de[endpoint]["expiry"]) - now_ms - 30_000
            assert client._community_value(bundle, endpoint)["timeLeft"] == dw._fmt_left(left)
    for cetus in (None, {}, {"state": "unknown"}):
        fallback, _ = client._convert_community_ws(
            dict(payload, cetusCycle=cetus), False, now_ms / 1000
        )
        assert fallback["earthCycle"] == payload["earthCycle"]


_community_parity()
print("社区与 DE 对拍通过：新闻、武形秘仪、日历覆写、赏金与开放世界周期")


def _s2_worldstate_identity():
    from core import formatters

    def match(de, community, fields):
        assert de["source"] == "de" and community["source"] == "community"
        for field in ("asset_id", "language_key", "parameters", *fields):
            assert de[field] == community[field], (field, de[field], community[field])

    with dw.i18n.use_lang("en"):
        faction = {"Faction": "FC_GRINEER", "DefenderFaction": "FC_CORPUS"}
        de = dw._parse_invasions(
            {"Invasions": [dict(faction, _id="credit", AttackerReward={"credits": 50000})]}
        )[0]
        community = dw.community_invasions(
            [
                {
                    "id": "credit",
                    "attacker": {"factionKey": "grineer", "reward": {"credits": 50000}},
                    "defender": {"factionKey": "corpus"},
                }
            ],
            dw._node_name,
        )[0]
        match(de, community, ("attacker", "defender"))
        assert de["attacker"]["reward"]["credits"] == 50000
        assert de["attacker"]["items"] == ["50,000 Credits"]
        assert "50,000 Credits" in "\n".join(formatters.fmt_invasions([de])[1])
    with dw.i18n.use_lang("zh"):
        assert dw._parse_invasions(
            {"Invasions": [dict(faction, AttackerReward={"credits": 50000})]}
        )[0]["attacker"]["items"] == ["50,000 现金"]

    cash = "/Lotus/StoreItems/Types/PickUps/Credits/50000Credits"
    title = "/Lotus/Language/Alerts/TennoUnitedAlert"
    with dw.i18n.use_lang("en"):
        de_alert = dw._parse_alerts(
            {
                "Alerts": [
                    {
                        "_id": "alert",
                        "MissionInfo": {
                            "descText": title,
                            "location": "SolNode74",
                            "missionType": "MT_EXTERMINATION",
                            "faction": "FC_CORPUS",
                            "minEnemyLevel": 15,
                            "maxEnemyLevel": 25,
                            "missionReward": {
                                "credits": 24000,
                                "items": [cash],
                                "countedItems": [{"ItemType": cash, "ItemCount": 2}],
                            },
                        },
                    }
                ]
            }
        )[0]
        community_alert = dw.community_alerts(
            [
                {
                    "id": "alert",
                    "mission": {
                        "description": "Tenno United Alert",
                        "node": "SolNode74",
                        "type": "Exterminate",
                        "faction": "Corpus",
                        "minEnemyLevel": 15,
                        "maxEnemyLevel": 25,
                        "reward": {
                            "credits": 24000,
                            "items": [cash],
                            "countedItems": [{"uniqueName": cash, "count": 2}],
                        },
                    },
                }
            ],
            dw._node_name,
        )[0]
        match(de_alert, community_alert, ("mission",))
        assert de_alert["mission"]["reward"]["counts"] == [2]

        path = "/Lotus/Types/Challenges/Seasons/Daily/SeasonDailyAimGlide"
        de_nw = dw._parse_nightwave(
            {
                "ActiveChallenges": [
                    {"Challenge": path, "params": [{"n": "COUNT", "v": 15}], "Daily": True}
                ]
            }
        )["activeChallenges"][0]
        community_nw = dw.community_nightwave(
            {
                "activeChallenges": [
                    {"id": "123SeasonDailyAimGlide", "title": "Glider", "reputation": 1000}
                ]
            }
        )["activeChallenges"][0]
        match(
            de_nw,
            community_nw,
            (
                "title",
                "desc",
                "description_key",
                "standing",
                "isDaily",
                "required",
                "title_source",
                "desc_source",
            ),
        )
        assert de_nw["desc"] == "Kill 15 Enemies while Aim Gliding"

        de_goal = dw._parse_goals(raw, raw["Time"] * 1000)
        heat = next(row for row in de_goal if row["tag"] == "HeatFissure")
        community_heat = dw.community_goals(
            [
                {
                    "tag": heat["tag"],
                    "description": "Thermia Fractures",
                    "tooltip": "Seal fractures across the Orb Vallis",
                    "expiry": heat["expiry"],
                }
            ],
            dw._node_name,
            0,
        )[0]
        match(
            heat,
            community_heat,
            ("name", "desc", "description_key", "expiry", "title_source", "desc_source"),
        )

        de_calendar = dw._parse_calendar(
            {"Days": [{"day": 1, "events": [{"type": "CET_REWARD", "reward": cash}]}]}, 0
        )["days"][0]["events"][0]
        community_calendar = dw.community_calendar(
            {
                "days": [
                    {
                        "date": "1999-01-01",
                        "events": [
                            {"type": "big prize!", "uniqueName": cash, "reward": "50,000 Credits"},
                        ],
                    }
                ]
            }
        )["days"][0]["events"][0]
        match(de_calendar, community_calendar, ("name", "ref"))
        assert de_calendar["name"] == "50,000 Credits"

    for suffix, amount, zh, en in (
        ("FlagCaptureMEDIUM", 4, "夺取中枢", "Capture Cephalons"),
        ("KillsPowerHARD", 3, "单场比赛中使用战甲技能击杀敌人", "Get Ability kills in a match"),
    ):
        fixture = next(
            c for c in raw["PVPChallengeInstances"] if c["challengeTypeRefID"].endswith(suffix)
        )
        for locale, expected in (("zh", zh), ("en", en)):
            with dw.i18n.use_lang(locale):
                de = dw._parse_conclave({"PVPChallengeInstances": [fixture]}, 0)[0]
                community = dw.community_conclave(
                    [
                        {
                            "uniqueName": fixture["challengeTypeRefID"],
                            "amount": amount,
                            "modeKey": fixture["PVPMode"],
                            "category": "daily",
                        }
                    ]
                )[0]
                match(de, community, ("mode", "text", "value", "cat"))
                assert de["text"] == expected and de["parameters"] == {"ScriptParamValue": amount}
                assert f"{expected} ×{amount}" in "\n".join(formatters.fmt_conclave([de])[1])

    with dw.i18n.use_lang("en"):
        project = dw._parse_construction({"ProjectPct": [0, 0, 7]})["projects"][0]
        assert (project["name"], project["project_number"], project["pct"], project["source"]) == (
            "Project 3",
            3,
            7,
            "de",
        )


_s2_worldstate_identity()
print("S2 双源对拍通过：入侵现金、警报奖励、电波参数、活动说明、日历奖励及武形秘仪")


def _rotation_boundaries():
    now = raw["Time"] * 1000
    for remaining, phase, end in (
        (3_000_001, "day", now + 1),
        (3_000_000, "night", now + 3_000_000),
        (1, "night", now + 1),
        (0, "day", now + 6_000_000),
        (-1, "day", now + 5_999_999),
    ):
        cycle = dw.cetus_cycle(now + remaining, now)
        assert (cycle["state"], cycle["expiry"]) == (phase, dw._iso(end)), cycle

    empty = dw.parse_worldstate({}, now)
    assert all(
        empty[k].get("state") not in {"day", "night", "fass", "vome"}
        for k in ("cetusCycle", "earthCycle", "cambionCycle")
    )
    assert not empty["voidTrader"] and not empty["calendar"]
    old = {"Activation": (now - 60_000) // 1000, "Expiry": _ld(now), "_id": "old"}
    live = {"Activation": _ld(now), "Expiry": (now + 60_000) // 1000, "_id": "live"}
    future = {"Activation": _ld(now + 60_000), "Expiry": _ld(now + 120_000), "_id": "future"}
    entries = [future, old, live]
    ws = {
        "Sorties": entries,
        "LiteSorties": entries,
        "Conquests": [dict(e, Type=t) for t in ("CT_LAB", "CT_HEX") for e in entries],
        "Descents": entries,
        "KnownCalendarSeasons": entries,
        "ActiveMissions": entries,
        "VoidStorms": entries,
        "VoidTraders": entries,
        "SyndicateMissions": [
            dict(e, Tag=tag, Seed=i)
            for tag in ("CetusSyndicate", "ZarimanSyndicate")
            for i, e in enumerate(entries)
        ],
    }
    world = dw.parse_worldstate(ws, now)
    for key in ("sortie", "archonHunt", "deepArchimedea", "temporalArchimedea", "voidTrader"):
        assert world[key]["id"] == "live", (key, world[key])
    for key in ("calendar", "descendia", "zarimanCycle", "cetusCycle"):
        assert world[key]["expiry"] == dw._iso(now + 60_000), (key, world[key])
    assert [
        r["id"] for r in world["syndicateMissions"] if r["syndicateKey"] == "CetusSyndicate"
    ] == ["live"]
    with patch.object(
        fmt.display_time,
        "utc_now",
        return_value=dw.datetime.fromtimestamp(now / 1000, dw.timezone.utc),
    ):
        assert (
            len(world["fissures"]) == 6
            and "2" in fmt.fmt_fissures(world["fissures"], all_rows=True)[0]
        )
    assert [r["expiry"] for r in world["voidStorms"]] == [dw._iso(now + 60_000)]
    expired = dw.parse_worldstate({"Descents": [old], "Sorties": [future]}, now)
    assert all(not expired[k] for k in ("descendia", "deepArchimedea", "sortie"))
    assert not dw.parse_worldstate({"Descents": raw["Descents"]}, now)["deepArchimedea"]
    assert dw.parse_worldstate({"VoidTraders": [old, future]}, now)["voidTrader"]["id"] == "future"
    goal = dict(old, Tag="Example", GracePeriod=_ld(now + 60_000))
    assert dw._parse_goals({"Goals": [future, goal]}, now)[0]["ended"]
    assert not dw._parse_goals({"Goals": [goal]}, now + 60_000)
    community = {
        "description": "Example",
        "activation": dw._iso(now - 60_000),
        "expiry": dw._iso(now),
        "gracePeriod": dw._iso(now + 60_000),
    }
    assert dw.community_goals([community], str, now)[0]["ended"]
    assert not dw.community_goals([community], str, now + 60_000)
    assert dw._ms({"$date": {"$numberLong": "946684800123"}}) == 946684800123
    assert dw._ms(raw["Time"] + 0.5) == now + 500
    assert dw._ms("1970-01-01T00:00:00.999999Z") == 999
    assert fmt.bounty_expiry(raw["Time"]) == fmt.bounty_expiry(now)
    assault = dict(live, Tag="BalorFomorian", VictimNode="SolNode1")
    with_assault = dw.parse_worldstate({"Goals": [assault, dict(assault, **old)]}, now)
    assert [entry["health"] for entry in with_assault["constructionProgress"]["assaults"]] == [None]
    progress = dw.parse_worldstate(
        {"ProjectPct": ["bad", 87, 0], "Goals": [dict(assault, HealthPct=0)]}, now
    )
    assert [entry["pct"] for entry in progress["constructionProgress"]["projects"]] == [87]
    assert progress["constructionProgress"]["assaults"][0]["health"] == 0
    assert dw._parse_goals({"Goals": [dict(live, GracePeriod=_ld(now - 1))]}, now)
    vault = {
        "Expiry": now + 60_000,
        "Manifest": [],
        "ScheduleInfo": [
            {"Expiry": now + 360_000, "FeaturedItem": "later"},
            {"Expiry": now + 180_000, "FeaturedItem": ""},
        ],
    }
    with patch.object(vendors, "item_name_opt", side_effect=lambda path: path):
        upcoming = dw._parse_prime_vault({"PrimeVaultTraders": [vault]}, now)
    assert upcoming["next_unannounced"] and not upcoming["next"]
    item = {"ItemType": "/Lotus/Types/Items/MiscItems/OrokinCatalyst", "RegularPrice": 1}
    previous = dict(old, Manifest=[item], EvergreenManifest=[item])
    next_visit = dict(future, Manifest=[dict(item, RegularPrice=3)])
    assert not dw._parse_prime_vault({"PrimeVaultTraders": [next_visit]}, now)
    stable = dw._parse_prime_vault({"PrimeVaultTraders": [previous]}, now)
    assert not stable["items"] and stable["evergreen"][0]["prime"] == 1
    refreshed = dw._parse_prime_vault({"PrimeVaultTraders": [previous, next_visit]}, now + 60_000)
    assert refreshed["items"][0]["prime"] == 3
    inv = {
        "Faction": "FC_GRINEER",
        "DefenderFaction": "FC_CORPUS",
        "AttackerReward": {"credits": 2500},
    }
    entries = dw.parse_worldstate(
        {
            "Invasions": [
                dict(inv, _id="future", Activation=future["Activation"]),
                dict(inv, _id="partial", Goal=0),
                dict(inv, _id="tied", Count=0, Goal=20),
                dict(inv, _id="broken", Count="?", Goal=30),
            ]
        },
        now,
    )["invasions"]
    assert [(r["id"], r["completion"]) for r in entries] == [
        ("tied", 50),
        ("partial", None),
        ("broken", None),
    ]
    lines = fmt.fmt_invasions(entries)[1]
    assert any("2,500" in line for line in lines) and not any("领先" in line for line in lines)
    stats = dw.community_invasions([{"id": "only-percent", "completion": 37.5}], str)
    assert stats[0]["attacker_pct"] == 37.5 and stats[0]["defender_pct"] == 62.5


async def _cached_rotation_boundary():
    from core import api_client

    now = raw["Time"]
    data = {"VoidTraders": [{"Activation": now, "Expiry": now + 10}]}
    client = api_client.WarframeClient()
    try:
        with patch("time.time", return_value=now - 0.001):
            upcoming = await client._parsed_ws_bundle(data, "de", fallback=None)
        with patch("time.time", return_value=now):
            current = await client._parsed_ws_bundle(data, "de", fallback=None)
        assert not upcoming["voidTrader"]["active"] and current["voidTrader"]["active"]
        active = {"activation": dw._iso(now * 1000), "expiry": dw._iso((now + 1) * 1000)}
        later = dict(active, activation=active["expiry"], expiry=dw._iso((now + 60) * 1000))
        feed = {
            "timestamp": active["activation"],
            "fissures": [],
            "sortie": dict(active, id="sortie"),
            "cetusCycle": dict(active, state="night"),
            "cambionCycle": dict(active, state="vome"),
            "voidTrader": {"activation": now, "expiry": (now + 1) * 1000},
            "archonHunt": dict(active, id="hunt"),
            "calendar": dict(active, days=[]),
            "archimedeas": [
                dict(later, id="next", typeKey="CT_LAB"),
                dict(active, id="live", typeKey="CT_LAB"),
            ],
        }
        with patch("time.time", return_value=now):
            first = await client._parsed_ws_bundle(feed, "fixture-community", fallback=True)
        with patch("time.time", return_value=now + 1):
            second = await client._parsed_ws_bundle(feed, "fixture-community", fallback=True)
        assert first["sortie"]["id"] == "sortie" and first["deepArchimedea"]["id"] == "live"
        assert not second["sortie"] and not second["archonHunt"] and not second["calendar"]
        assert second["deepArchimedea"]["id"] == "next"
        assert first["voidTrader"]["active"] and not second["voidTrader"]["active"]
        assert first["cetusCycle"]["state"] == "night" and second["cetusCycle"]["state"] == "day"
        assert second["earthCycle"]["expiry"] == second["cetusCycle"]["expiry"]
        assert second["cambionCycle"]["state"] == "fass"
        with patch("time.time", return_value=now):
            for stamp in (now, now * 1000, _ld(now * 1000), dw._iso(now * 1000)):
                client._validate_de_ws(dict(data, Time=stamp))
                client._validate_community_ws(
                    dict(feed, timestamp=stamp, nightwave={}, constructionProgress={})
                )
            for stamp in (str(now - 601), _ld((now - 601) * 1000), "invalid"):
                try:
                    client._validate_de_ws(dict(data, Time=stamp))
                except api_client.WarframeAPIError:
                    continue
                raise AssertionError("失效或不可解析的 DE 时间戳应触发回退")
    finally:
        await client.close()


_rotation_boundaries()
_aio09.run(_cached_rotation_boundary())
print("[PASS] 世界状态按毫秒选取当前窗口，缓存到边界重算并校验官方快照时间")
