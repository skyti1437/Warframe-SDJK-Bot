# -*- coding: utf-8 -*-
"""裂隙 / 开核桃的派系与「速刷」标记回归测试（python3 tests/test_fissure_openrelic.py）

覆盖三件在卡面上看得见、且本轮修过的事：

1. **派系必须显示**：``de_worldstate`` 的 fissure 带 ``enemy``（Grineer / Corpus /
   Infested / Sentient / Orokin / The Murmur），显示层要用它 —— 国际服官方简中
   不翻译派系名（Grineer / Corpus / Infested / Sentient 保留英文），只有
   奥罗金 / 低语者 官方有中文；Crossfire 显示多方交战；Tenno / Duviri 不显示。
2. **「速刷」标记在行尾**：旧实现把「速刷」放在行首，紧贴纪元芯片看着像压字。
3. **移动防御不算速刷**：开核桃速刷判定排除移动防御 /
   防御 / 生存 / 拦截（维护者明确反馈「移动防御算不上速刷」）。
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _install_astrbot_stub() -> None:
    if "astrbot" in sys.modules:
        return
    pkg = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    event_mod = types.ModuleType("astrbot.api.event")
    mc_mod = types.ModuleType("astrbot.api.message_components")
    star_mod = types.ModuleType("astrbot.api.star")

    class AstrBotConfig(dict):
        pass

    class _Logger:
        def info(self, *a, **k):
            pass

        def warning(self, *a, **k):
            pass

        def error(self, *a, **k):
            pass

        def exception(self, *a, **k):
            pass

    class AstrMessageEvent:
        def __init__(self, umo: str = "group://test", sender: str = "tester"):
            self.unified_msg_origin = umo
            self._sender = sender

        def get_sender_name(self) -> str:
            return self._sender

    class MessageChain:
        def message(self, text):  # noqa: ANN001
            return text

    class _EventMessageType:
        ALL = "ALL"

    class _Filter:
        EventMessageType = _EventMessageType
        event_message_type = staticmethod(lambda spec: lambda fn: fn)

    event_mod.AstrMessageEvent = AstrMessageEvent
    event_mod.MessageChain = MessageChain
    event_mod.EventMessageType = _EventMessageType
    event_mod.event_message_type = lambda spec: lambda fn: fn
    event_mod.filter = _Filter()

    class Image:
        pass

    class Plain:
        pass

    mc_mod.Image = Image
    mc_mod.Plain = Plain

    class Context:
        pass

    class Star:
        def __init__(self, *a, **k):
            pass

    def register(*a, **k):
        def deco(cls):
            return cls

        return deco

    star_mod.Context = Context
    star_mod.Star = Star
    star_mod.register = register

    api.AstrBotConfig = AstrBotConfig
    api.logger = _Logger()
    sys.modules.setdefault("astrbot", pkg)
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.message_components"] = mc_mod
    sys.modules["astrbot.api.star"] = star_mod


_install_astrbot_stub()

import main as plugin  # noqa: E402
from core import formatters as fmt  # noqa: E402
from core.commands.relic import _fissure_quick  # noqa: E402
from core.parser import parse  # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(
        f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  -> {detail}" if detail and not cond else "")
    )
    if not cond:
        FAILED.append(name)


# ---------------------------------------------------------------------------
# 1) 派系映射
# ---------------------------------------------------------------------------
check("Grineer 保留英文", fmt._fissure_faction({"enemy": "Grineer"}) == "Grineer")
check("Corpus 保留英文", fmt._fissure_faction({"enemy": "Corpus"}) == "Corpus")
check("Infested 保留英文", fmt._fissure_faction({"enemy": "Infested"}) == "Infested")
check("Sentient 保留英文", fmt._fissure_faction({"enemy": "Sentient"}) == "Sentient")
check("Orokin 用官方中文", fmt._fissure_faction({"enemy": "Orokin"}) == "奥罗金")
check("The Murmur 用官方中文", fmt._fissure_faction({"enemy": "The Murmur"}) == "低语者")
check("Tenno 不显示", fmt._fissure_faction({"enemy": "Tenno"}) == "")
check("Crossfire 显示多方交战", fmt._fissure_faction({"enemy": "Crossfire"}) == "多方交战")
check("空值安全", fmt._fissure_faction({}) == "" and fmt._fissure_faction({"enemy": ""}) == "")

# ---------------------------------------------------------------------------
# 2) fmt_fissures 每行都带派系
# ---------------------------------------------------------------------------
_FS = [
    {
        "node": "Pacific（地球）",
        "nodeKey": "SolNode26",
        "missionType": "捕获",
        "tier": "Lith",
        "tierNum": 1,
        "isHard": False,
        "isStorm": False,
        "enemy": "Grineer",
        "expiry": "2030-01-01T00:00:00+00:00",
    },
    {
        "node": "Ananke（木星）",
        "nodeKey": "SolNode115",
        "missionType": "捕获",
        "tier": "Meso",
        "tierNum": 2,
        "isHard": False,
        "isStorm": False,
        "enemy": "Corpus",
        "expiry": "2030-01-01T00:00:00+00:00",
    },
    {
        "node": "死灵塔（虚空）",
        "nodeKey": "SolNode309",
        "missionType": "生存",
        "tier": "Neo",
        "tierNum": 3,
        "isHard": True,
        "isStorm": False,
        "enemy": "Orokin",
        "expiry": "2030-01-01T00:00:00+00:00",
    },
]
_title, flines = fmt.fmt_fissures(_FS)
# ★ 2026-10-11 第二步改版：裂隙行统一为「· [纪元]　类型　节点　派系　标记　剩…」列表行（不再有序号）
_body = [ln for ln in flines if ln.startswith("· ")]
check("裂隙三行都在", len(_body) == 3, str(flines))
check("裂隙带 Grineer", any("Grineer" in ln for ln in _body), str(_body[:1]))
check("裂隙带 Corpus", any("Corpus" in ln for ln in _body), str(_body[1:2]))
check("裂隙 Orokin 显示为奥罗金", any("奥罗金" in ln for ln in _body), str(_body[2:]))
check(
    "裂隙派系在任务类型之后（列序 纪元 / 类型 / 节点 / 派系）",
    all(
        ln[2:].split("　")[3] in ("Grineer", "Corpus", "奥罗金")
        and ln[2:].split("　")[1] in set(fmt.MISSION_CN.values())
        for ln in _body
    ),
    str(_body),
)


# ---------------------------------------------------------------------------
# 3) 开核桃：派系 / 速刷位置 / QUICK 集合
# ---------------------------------------------------------------------------
class _FakeClient:
    async def fissures(self, platform):  # noqa: ANN001
        return list(_FS)


class _StubEvent:
    def __init__(self, umo: str = "group://test"):
        self.unified_msg_origin = umo

    def get_sender_name(self) -> str:
        return "tester"


async def _openrelic_lines(text: str) -> tuple[str, list[str]]:
    obj = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
    obj.client = _FakeClient()
    obj.cfg = {}
    obj._dir = Path(tempfile.mkdtemp())
    obj.page_size = 12
    reply = await obj._h_openrelic(parse(text), _StubEvent(), "pc")
    return reply.title, reply.lines


async def _main() -> None:
    _t, o_lines = await _openrelic_lines("开核桃")
    # 正文行 = 「· 」列表行（★ 2026-10-11 改版：「可掉落 N 种」是纪元级数字，已汇总进卡首
    #   「◆ 各纪元可刷遗物」答案行，不再逐行重复）
    _body = [ln for ln in o_lines if ln.startswith("· ")]
    check("开核桃有三行", len(_body) == 3, str(o_lines))
    check("开核桃带派系 Grineer", any("Grineer" in ln for ln in _body), str(_body[:1]))
    check("开核桃带派系 Corpus", any("Corpus" in ln for ln in _body), str(_body[1:2]))
    check("开核桃 Orokin→奥罗金", any("奥罗金" in ln for ln in _body), str(_body[2:]))
    # 「速刷」只在快节奏任务上（捕获 ✓ / 生存 ✗），且必须落在行尾
    _quick = [ln for ln in _body if "速刷" in ln]
    check("速刷只标快节奏任务（2/3 条）", len(_quick) == 2, str(_body))
    check("生存不算速刷", not any("生存" in ln and "速刷" in ln for ln in _body), str(_body))
    check(
        "速刷在标记列（派系之后）而非行首",
        all(not ln.lstrip("· ").startswith("速刷") for ln in _body)
        and all(
            ln.find("Grineer") < ln.find("速刷") or ln.find("Corpus") < ln.find("速刷")
            for ln in _quick
        ),
        str(_quick),
    )
    check(
        "卡首汇总各类裂隙可开的任务掉落遗物数",
        any(ln.startswith("◆ 各纪元可刷遗物：") and "种" in ln for ln in o_lines),
        str(o_lines[:2]),
    )
    # 行内不得出现「· ·」双点（任务类型为空时的拼接瑕疵）
    check("开核桃无 · ·  双点", not any("· ·" in ln for ln in o_lines), str(o_lines))

    # ★ 2026-09-27 用户口径：**任务类型前移到节点之前**（与裂隙卡同一列序）
    #   [纪元]　任务类型　节点　派系　标记　剩X（改版后按列分格）
    #   判据：纪元芯片后**第一格必须是任务类型**（若列序回退成「节点 任务」，
    #   节点名首词不会落在任务类型词表里 ⇒ 必红）。
    _MT = set(fmt.MISSION_CN.values())
    _bad_seq = [ln for ln in _body if ln[2:].split("　")[1] not in _MT]
    check(
        "★ 开核桃：任务类型前移（[纪元] 后第一个词是任务类型）",
        bool(_body) and not _bad_seq,
        str(_bad_seq or _body),
    )

    # ★ 2026-11-09 维护者：开遗物按无尽优先（同纪元 无尽 → 速刷 → 其它）
    _base = dict(_FS[0])
    _mix = [
        {**_base, "node": "Q（地球）", "missionType": "捕获"},
        {**_base, "node": "M（地球）", "missionType": "移动防御"},
        {**_base, "node": "E（地球）", "missionType": "生存"},
    ]
    _saved = list(_FS)
    _FS[:] = _mix
    try:
        _t2, _l2 = await _openrelic_lines("开核桃")
        _order = [ln[2:].split("　")[2] for ln in _l2 if ln.startswith("· ")]
        check(
            "同纪元：无尽 → 速刷 → 其它",
            _order == ["E（地球）", "Q（地球）", "M（地球）"],
            str(_order),
        )
        check("无尽带「无尽」标记", any("生存" in ln and "无尽" in ln for ln in _l2), str(_l2))
        check("卡首统计无尽场次", any("无尽 1 场" in ln for ln in _l2), str(_l2[:3]))
        _FS[:] = _mix + [
            {**_base, "node": "S（地球比邻星域）", "missionType": "生存", "isStorm": True}
        ]
        _t4, _l4 = await _openrelic_lines("开核桃")
        check(
            "九重天生存同样标无尽（wiki：Void Storm Survival 逐波结算、可开 2 把以上）",
            any("S（地球比邻星域）" in ln and "无尽" in ln for ln in _l4),
            str(_l4),
        )
        check("注脚说明九重天可在导航台接下一场", any("导航台" in ln for ln in _l4), str(_l4[-2:]))
        # 九重天速刷只认地球 / 土星前哨战；Corpus 星域（要登舰）不标速刷
        _FS[:] = [
            {
                **_base,
                "node": "奥加尔星团（地球比邻星域）",
                "missionType": "Skirmish",
                "isStorm": True,
            },
            {**_base, "node": "欧文—哈克（金星比邻星域）", "missionType": "Spy", "isStorm": True},
            {
                **_base,
                "node": "H-2 星云（面纱比邻星域）",
                "missionType": "Skirmish",
                "isStorm": True,
            },
        ]
        _t5, _l5 = await _openrelic_lines("开核桃")
        _r5 = {ln[2:].split("　")[2]: ln for ln in _l5 if ln.startswith("· ")}
        check(
            "地球前哨战九重天标速刷", "速刷" in _r5.get("奥加尔星团（地球比邻星域）", ""), str(_r5)
        )
        check(
            "Corpus 星域九重天间谍不标速刷",
            "速刷" not in _r5.get("欧文—哈克（金星比邻星域）", "x速刷"),
            str(_r5),
        )
        check(
            "面纱前哨战不标速刷（只认地球 / 土星）",
            "速刷" not in _r5.get("H-2 星云（面纱比邻星域）", "x速刷"),
            str(_r5),
        )
        check(
            "注脚写明首选地球 / 土星前哨战",
            any("地球 / 土星前哨战" in ln for ln in _l5),
            str(_l5[-2:]),
        )
        # 九重天单独一节：地面裂隙在前；九重天内 地球前哨战 → 面纱（格里尼尔）→ Corpus（含生存）
        _FS[:] = [
            {
                **_base,
                "node": "W（金星比邻星域）",
                "missionType": "Survival",
                "isStorm": True,
                "enemy": "Corpus",
            },
            {**_base, "node": "Q（地球）", "missionType": "捕获"},
            {
                **_base,
                "node": "H-2 星云（面纱比邻星域）",
                "missionType": "Skirmish",
                "isStorm": True,
                "enemy": "Grineer",
            },
            {
                **_base,
                "node": "奥加尔星团（地球比邻星域）",
                "missionType": "Skirmish",
                "isStorm": True,
                "enemy": "Grineer",
            },
        ]
        _t6, _l6 = await _openrelic_lines("开核桃")
        _o6 = [ln[2:].split("　")[2] for ln in _l6 if ln.startswith("· ")]
        check(
            "开核桃：九重天单独成节、按九重天规则排",
            _o6
            == [
                "Q（地球）",
                "奥加尔星团（地球比邻星域）",
                "H-2 星云（面纱比邻星域）",
                "W（金星比邻星域）",
            ],
            str(_o6),
        )
        check(
            "开核桃：有「九重天裂隙（航道星舰）」小节",
            any(ln.startswith("◆ 九重天裂隙（航道星舰）") for ln in _l6),
            str(_l6),
        )
        check("开核桃：卡首统计九重天场次", any("九重天 3 场" in ln for ln in _l6), str(_l6[:3]))
        _FS[:] = _mix
        _t3, _l3 = await _openrelic_lines("开核桃 无尽")
        _rows3 = [ln for ln in _l3 if ln.startswith("· ")]
        check("「开核桃 无尽」只留无尽", len(_rows3) == 1 and "生存" in _rows3[0], str(_rows3))
    finally:
        _FS[:] = _saved

    # 移动防御 / 站桩类不参与速刷（2026-09-29 D5：_h_openrelic 迁 relic.py）
    for mission in ("移动防御", "防御", "生存", "拦截", "挖掘", "劫持"):
        check(f"旧行 {mission} 不判为速刷", not _fissure_quick({"missionType": mission}))
    for key, name in (("Capture", "捕获"), ("Exterminate", "歼灭"), ("Sabotage", "破坏")):
        check(f"{key} 判为速刷", _fissure_quick({"missionKey": key, "missionType": name}))
        check(f"旧行 {name} 判为速刷", _fissure_quick({"missionType": name}))


async def availability_filters():
    from unittest.mock import AsyncMock, patch
    from core import drops
    from core.i18n import use_lang

    obj = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
    obj._relic_cache = ({name: {} for name in ("中纪 Neo A1", "中纪 Neo B1", "中纪 Neo C1")}, {})
    obj.client = _FakeClient()
    obj.client.fissures = AsyncMock(
        return_value=[dict(_FS[0], tier=tier, node=tier) for tier in ("Neo", "Omnia", "Requiem")]
    )
    obj.client.prime_vault = AsyncMock(
        return_value={"items": [{"kind": "relic", "name": "中纪 C1"}]}
    )
    with patch.object(drops, "droppable_keys", return_value={"neo a1"}):
        for args, expected in (
            ("已入库", 2),
            ("未入库", 2),
            ("中纪 A1 已入库", 0),
            ("中纪 B1 已入库", 2),
            ("中纪 C1 已入库", 0),
            ("中纪 C1 未入库", 2),
        ):
            reply = await obj._h_openrelic(parse("开核桃 " + args), None, "pc")
            rows = [line for line in reply.lines if line.startswith("· ")]
            check(
                args + " 逐把判断并匹配全能",
                len(rows) == expected
                and (not expected or {line.split("　")[2] for line in rows} == {"Neo", "Omnia"}),
                str(rows),
            )
        for word in ("高价", "expensive", "cheap"):
            reply = await obj._h_openrelic(parse("开核桃 " + word), None, "pc")
            check(
                word + " 不再作为收益筛选",
                "未识别" in "".join(reply.lines) and "筛选：" not in reply.title,
            )

    obj._relic_cache = ({"古纪 Lith A1": {}}, {})
    obj.client.fissures.return_value = [
        dict(_FS[0], tier=tier, node=tier) for tier in ("Lith", "Omnia", "Requiem")
    ]
    with patch.object(drops, "droppable_keys", return_value={"lith a1"}):
        for command, nodes in (
            ("开核桃", {"Lith", "Omnia", "Requiem"}),
            ("开核桃 古纪", {"Lith", "Omnia"}),
            ("开核桃 古纪 A1", {"Lith", "Omnia"}),
            ("开核桃 ＬｉｔｈＡ１ 遺物", {"Lith", "Omnia"}),
            ("开核桃 全能", {"Omnia"}),
            ("relicrun Omnia", {"Omnia"}),
            ("开核桃 全能 未入库", {"Omnia"}),
            ("开核桃 全能 已入库", set()),
        ):
            parsed = parse(command)
            assert parsed.command == "openrelic"
            with use_lang("en" if command.startswith("relicrun") else "zh"):
                reply = await obj._h_openrelic(parsed, None, "pc")
            rows = [line.split("　")[2] for line in reply.lines if line.startswith("· ")]
            check(
                command + " 按裂隙档位或遗物兼容纪元筛选",
                len(rows) == len(nodes) and set(rows) == nodes,
                str(rows),
            )
            if command.endswith("未入库"):
                check("开核桃标题按显示语言回显存库筛选", "未入库" in reply.title)


async def s1_partial_varzia_stock():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from core.commands.relic import RelicCommands, _relic_state

    host = RelicCommands()
    client = AsyncMock(return_value={"items": []})
    host.client = SimpleNamespace(prime_vault=client)
    stock = await host._varzia_relic_keys("pc")
    assert stock == set() and _relic_state("Lith K5", set(), stock) == "vaulted"
    client.return_value = {}
    assert await host._varzia_relic_keys("pc") is None
    client.return_value = {
        "items": [
            {"kind": "relic", "relic_key": "lith k5", "name": "無關文字"},
            {"kind": "relic", "relic_key": None, "name": "古紀 M7 遺物"},
            {"kind": "relic", "name": "後紀 A12 遺物"},
        ],
    }
    stock = await host._varzia_relic_keys("pc")
    assert stock == {"lith k5", "axi a12"}
    assert _relic_state("Lith K5", set(), stock) == "varzia"
    assert _relic_state("Lith M7", set(), stock) == "unknown"
    assert _relic_state("Lith M7", {"lith m7"}, stock) == "drop"
    print("[PASS] 阿耶空库存、源不可用与单品身份未知分别处理")


asyncio.run(s1_partial_varzia_stock())


def s1_isolation_vault_sources():
    from core import drops

    key = "meso v18 relic"
    legacy = "火卫二 · 魔胎之境 · Level 30 - 40 隔离库"
    places = [place for place in drops.relic_source_places(key) if place.legacy == legacy]
    assert [(place.mission, place.rotations) for place in places] == [
        ("Level 30 - 40 Arcana Isolation Vault", ("A",)),
        ("Level 30 - 40 Isolation Vault", ("A",)),
    ]
    assert [drops.place_en(place) for place in places] == [
        "Deimos · Cambion Drift · Level 30 - 40 Arcana Isolation Vault (Rotation A)",
        "Deimos · Cambion Drift · Level 30 - 40 Isolation Vault (Rotation A)",
    ]
    assert [line for line in drops.relic_source_lines(key) if line.startswith(legacy)] == [
        legacy + "（A轮）"
    ]
    print("[PASS] Meso V18 的两种隔离库来源各自保留，简中旧行保持原样")


def s1_u45_tau_fissures():
    from core import api_client, de_worldstate, i18n

    # 45.0.1 官方节点与任务类型已入库
    check(
        "TauNode156 简中显示官方译名", de_worldstate._node_name("TauNode156") == "玄武岩（佩里塔）"
    )
    check("TauNode120 简中显示官方译名", de_worldstate._node_name("TauNode120") == "黑产（熔城）")
    check("TauNode112 简中显示官方译名", de_worldstate._node_name("TauNode112") == "作乱（熔城）")
    with i18n.use_lang("en"):
        check(
            "TauNode156 英文显示官方译名",
            de_worldstate._node_name("TauNode156") == "Basalt (Perita)",
        )
        check(
            "未知 TauNode999 英文不泄露原始键",
            de_worldstate._node_name("TauNode999") == "Node name unavailable",
        )
    check(
        "未知 TauNode999 简中不泄露原始键", de_worldstate._node_name("TauNode999") == "节点名称暂缺"
    )
    check(
        "TauNode156 派系泄露已屏蔽",
        fmt._fissure_faction({"enemy": "TauNode156"}) == "",
    )
    check(
        "熔城溺亡党派系译名正确",
        fmt._fissure_faction({"enemy": "Fornax Drowners"}) == "熔城溺亡党",
    )
    check(
        "Convoy_defense 规整为可读模式名",
        de_worldstate.fissure_mission("TauNode156", "Convoy_defense")
        == ("Convoy Defense", "Convoy Defense"),
    )
    check(
        "MT_CONVOY_DEFENSE 命中官方简中护送车队",
        de_worldstate.fissure_mission("TauNode156", "MT_CONVOY_DEFENSE") == ("护送车队", "Convoy"),
    )
    check(
        "MT_RACKET 命中官方简中黑产",
        de_worldstate.fissure_mission("TauNode120", "MT_RACKET") == ("黑产", "Racket"),
    )
    check(
        "MT_MAYHEM 命中官方简中作乱",
        de_worldstate.fissure_mission("TauNode112", "MT_MAYHEM") == ("作乱", "Mayhem"),
    )
    check(
        "社区源 TauNode 键交由 _node_name 兜底",
        api_client.WarframeClient._community_node_key("TauNode156") == "TauNode156",
    )


s1_isolation_vault_sources()
s1_u45_tau_fissures()
asyncio.run(availability_filters())
asyncio.run(_main())

if FAILED:
    print(f"\n失败 {len(FAILED)} 项：{FAILED}")
    sys.exit(1)
print("\n全部通过 ✔")
