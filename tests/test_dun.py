# -*- coding: utf-8 -*-
"""蹲（后台推送订阅）handler 回归测试。

直接 import main.py 需要 astrbot 运行环境；本测试在导入前注入轻量 astrbot 桩，
构造 WarframeSDJK 实例（绕过 __init__）后直接调用 `_h_dun`，覆盖：
  - 「蹲 类型」正常订阅（此前因 wired 变量作用域 NameError 直接失效）
  - 「蹲 帮助」类型列表
  - 未识别类型报错（不静默降级）
  - 「蹲 取消」/「蹲 类型 取消」取消逻辑
  - 推送未开启时拒绝订阅
依赖本地 JSON 存储，无网络。
"""

from __future__ import annotations

import edition
import asyncio
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _txt(r) -> str:
    """Reply 的可读文本：raw_text 或 title + lines（报错卡片迁移后断言用）。"""
    if r is None:
        return ""
    return r.raw_text or (r.title + "\n" + "\n".join(r.lines))


def _install_astrbot_stub() -> None:
    """注入最小 astrbot.api 桩，使 main.py 可在无运行环境下 import。"""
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

    logger = _Logger()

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
        # main.py: `from astrbot.api.event import ... filter`
        # 之后用 `filter.event_message_type(...)` / `filter.EventMessageType.ALL`
        EventMessageType = _EventMessageType
        event_message_type = staticmethod(lambda spec: lambda fn: fn)

    event_mod.AstrMessageEvent = AstrMessageEvent
    event_mod.MessageChain = MessageChain
    event_mod.EventMessageType = _EventMessageType
    event_mod.event_message_type = lambda spec: lambda fn: fn  # 装饰器工厂占位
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
        def __init__(self, *a, **k):  # noqa: ANN002, ANN003
            pass

    def register(*a, **k):  # noqa: ANN002, ANN003
        def deco(cls):
            return cls

        return deco

    star_mod.Context = Context
    star_mod.Star = Star
    star_mod.register = register

    api.AstrBotConfig = AstrBotConfig
    api.logger = logger
    sys.modules.setdefault("astrbot", pkg)
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.message_components"] = mc_mod
    sys.modules["astrbot.api.star"] = star_mod


_install_astrbot_stub()

import main as plugin  # noqa: E402
import core  # noqa: E402
from core.parser import parse  # noqa: E402
from core.store import GroupStore, SubscriptionStore  # noqa: E402


def _make_plugin(tmp: Path) -> "plugin.WarframeSDJK":
    """绕过 __init__ 构造实例，仅挂载 _h_dun 需要的存储。"""
    obj = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
    obj.subs = SubscriptionStore(tmp / "subs.json")
    obj.groups = GroupStore(tmp / "groups.json", default_platform="pc")
    obj.push = None
    return edition.enable_fixture_push(obj)


async def _run_one(obj, text: str, umo: str = "group://test", role: str = "admin"):
    parsed = parse(text)
    event = (
        plugin.AstrMessageEvent(umo=umo, sender="tester")
        if hasattr(plugin, "AstrMessageEvent")
        else None
    )
    # 用桩事件：直接构造，避免依赖 stub 名
    event = _StubEvent(umo, role=role)
    return await obj._h_dun(parsed, event, "pc")


class _StubEvent:
    """最小事件桩。

    role="admin"：`.状态` 自 2026-09-18 起要求管理权限（它会列出本群订阅
    明细），本测试要验证的是「出图形卡不崩」，所以按管理员身份调用。
    """

    def __init__(self, umo: str, role: str = "admin"):
        self.unified_msg_origin = umo
        self.role = role

    def get_sender_name(self) -> str:
        return "tester"

    def get_sender_id(self) -> str:
        return "tester_id"


FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(
        f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail and not cond else "")
    )
    if not cond:
        FAILED.append(name)


async def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    obj = _make_plugin(tmp)
    # 订阅类用例需要先开启本群推送（测试 5/7 单独验证“未开启”拒绝逻辑）
    await obj.groups.set_switch("group://test", "push", True)

    # 1) 正常订阅「蹲 裂隙」——此前会因 NameError 直接失效
    reply = await _run_one(obj, "蹲 裂隙")
    check(
        "「蹲 裂隙」成功返回订阅卡片",
        reply is not None and "订阅成功" in (reply.title or ""),
        repr(reply.title if reply else None),
    )
    check(
        "「蹲 裂隙」写入了订阅",
        len(obj.subs.all()) == 1,
        str([s.to_dict() for s in obj.subs.all()]),
    )
    if obj.subs.all():
        check("订阅事件类型为 裂隙", obj.subs.all()[0].event == "裂隙")

    # 2) 带筛选+时长+窗口
    reply = await _run_one(obj, "蹲 裂隙 钢铁虚空生存 永久 22到8")
    check(
        "「蹲 裂隙 钢铁... 永久 22到8」成功",
        reply is not None and "订阅成功" in (reply.title or ""),
        repr(reply.title if reply else None),
    )
    check("带筛选的订阅总数=2", len(obj.subs.all()) == 2)

    # 2b) 档位词自动判裂隙（2026-10-03 口径：T1–T6 本身就含裂隙语义）
    reply = await _run_one(obj, "蹲 钢铁t5歼灭")
    check(
        "「蹲 钢铁t5歼灭」漏写类型词也成功（档位词自动判裂隙）",
        reply is not None and "订阅成功" in (reply.title or ""),
        repr(reply.title if reply else None),
    )
    check(
        "自动判定的订阅 event=裂隙、rule 原样落库",
        len(obj.subs.all()) == 3
        and obj.subs.all()[-1].event == "裂隙"
        and obj.subs.all()[-1].rule == "钢铁t5歼灭",
        str([(s.event, s.rule) for s in obj.subs.all()]),
    )
    check(
        "回执 describe 含「安魂（T5）」编号",
        any("安魂（T5）" in ln for ln in (reply.lines or [])),
        str(reply.lines if reply else None),
    )
    reply = await _run_one(obj, "蹲 钢铁")
    check(
        "「蹲 钢铁」仍不静默降级（地点/修饰词不推断），且给正确写法提示",
        reply is not None
        and "未识别为可蹲类型" in _txt(reply)
        and "像是裂隙筛选词" in _txt(reply)
        and "怎么改" in _txt(reply),
        repr(_txt(reply)),
    )

    # 3) 帮助（2026-09-21 起卡片化：实现侧有意移除祖传 text_only=True，与其它
    #    指令输出一致，渲染失败由 _build_results 自动降级文字——测试跟进对齐）
    reply = await _run_one(obj, "蹲 帮助")
    check(
        "「蹲 帮助」返回类型卡片（2026-09-21 改卡片化）",
        reply is not None and not reply.text_only and "可蹲类型" in (reply.title or ""),
        repr(reply.title if reply else None),
    )

    # 4) 未识别类型（不静默降级）
    reply = await _run_one(obj, "蹲 火星")
    check(
        "「蹲 火星」报错而非静默降级",
        reply is not None and "未识别为可蹲类型" in _txt(reply),
        repr(_txt(reply)),
    )

    # 5) 推送未开启时拒绝
    obj2 = _make_plugin(Path(tempfile.mkdtemp()))
    # 确保 push=False（默认）
    reply = await _run_one(obj2, "蹲 突击")
    check(
        "推送未开启时拒绝订阅",
        reply is not None and "推送功能未开启" in _txt(reply) and ".开启 推送" in _txt(reply),
        repr(_txt(reply)),
    )
    check("未开启时不应写入订阅", len(obj2.subs.all()) == 0)

    # 6) 开启后正常订阅
    await obj2.groups.set_switch("group://test", "push", True)
    reply = await _run_one(obj2, "蹲 突击")
    check(
        "开启推送后「蹲 突击」成功",
        reply is not None and "订阅成功" in (reply.title or ""),
        repr(reply.title if reply else None),
    )

    # 7) 取消全部
    reply = await _run_one(obj2, "蹲 取消")
    check(
        "「蹲 取消」清空订阅",
        reply is not None and "已取消" in _txt(reply) and len(obj2.subs.all()) == 0,
        repr(_txt(reply)) + f" | left={len(obj2.subs.all())}",
    )

    # 8) 「蹲 类型 取消」
    await obj2.groups.set_switch("group://test", "push", True)
    await _run_one(obj2, "蹲 夜灵")
    await _run_one(obj2, "蹲 奸商")
    reply = await _run_one(obj2, "蹲 夜灵 取消")
    check(
        "「蹲 夜灵 取消」只取消夜灵",
        len(obj2.subs.all()) == 1 and obj2.subs.all()[0].event == "奸商",
        str([s.event for s in obj2.subs.all()]),
    )

    # 9) A1（2026-10-03 用户批准的特例，解除 L-2 自发脱敏）：仅「蹲」订阅
    #    记录发起人 id（用于命中时 @）；默认空、绝不硬编码；公开包此位恒空。
    # ★ 2026-09-19：警报在 DE 数据里恒为空（系统停用）已被标为不可订阅，
    #   本组断言改用「新闻」（可订阅、无筛选）。
    reply = await _run_one(obj2, "蹲 新闻")
    last = obj2.subs.all()[-1]
    check(
        "A1 created_by 记录发起人 id（特例：仅蹲订阅；stub 返回 tester_id）",
        last.created_by == "tester_id",
        repr(last.created_by),
    )

    # 10) L-4: 单 umo 蹲订阅上限（默认 60）
    obj3 = _make_plugin(Path(tempfile.mkdtemp()))
    await obj3.groups.set_switch("group://limit", "push", True)
    from core.store import Subscription

    await obj3.subs.sync([Subscription("group://limit", "pc", "新闻") for _ in range(59)])
    await _run_one(obj3, "蹲 新闻", umo="group://limit")
    r61 = await _run_one(obj3, "蹲 裂隙", umo="group://limit")
    n = len(obj3.subs.for_umo("group://limit"))
    # ★ C3（2026-10-03）：常规警报停用、但**活动型警报**（Tag=LotusGift）会
    #   下发（线上实测 3 条）⇒ 已接线，订阅应成功（旧断言「被拒」随之作废）。
    obj4 = _make_plugin(Path(tempfile.mkdtemp()))
    await obj4.groups.set_switch("group://x", "push", True)
    r_al = await _run_one(obj4, "蹲 警报", umo="group://x")
    check(
        "★ 蹲 警报 可订阅（C3：活动型警报已接线）",
        r_al is not None and "订阅成功" in (r_al.title or ""),
        repr(getattr(r_al, "title", None) or _txt(r_al)),
    )
    check(
        "L-4 第 60 条仍允许，第 61 条提示全群共享上限",
        n == 60 and r61 is not None and "全群共享 60 条" in _txt(r61),
        f"n={n}, r61={_txt(r61)!r}",
    )

    # —— 状态卡回归（2026-09-14 修「.状态 platform 未定义」崩溃）——
    from core.store import Subscription as _Sub

    # 11) 取消权限（2026-10-10 安全审查）：普通成员只能删自己发起的订阅，
    #     管理员可删全群；created_by 为空的旧订阅只有管理员能删
    obj5 = _make_plugin(Path(tempfile.mkdtemp()))
    for ev, who in (("新闻", "tester_id"), ("奸商", "other_id"), ("夜灵", "")):
        await obj5.subs.add(_Sub("group://perm", "pc", ev, created_by=who))
    r_m = await _run_one(obj5, "蹲 取消", umo="group://perm", role="member")
    check(
        "★ 普通成员「蹲 取消」只删自己发起的",
        sorted(s.event for s in obj5.subs.all()) == ["夜灵", "奸商"]
        and "你在本群发起的" in _txt(r_m),
        f"{[s.event for s in obj5.subs.all()]} | {_txt(r_m)!r}",
    )
    r_m2 = await _run_one(obj5, "蹲 奸商 取消", umo="group://perm", role="member")
    check(
        "★ 普通成员不能按筛选词删他人订阅",
        len(obj5.subs.all()) == 2 and "没有" in _txt(r_m2),
        f"{[s.event for s in obj5.subs.all()]} | {_txt(r_m2)!r}",
    )
    await _run_one(obj5, "蹲 取消", umo="group://perm", role="admin")
    check("管理员「蹲 取消」可清空全群（含旧订阅）", len(obj5.subs.all()) == 0)

    class _CacheStub:
        def stats(self):
            return {"size": 3, "hit_rate": 0.5}

    obj4 = _make_plugin(tmp)
    obj4.client = type("C", (), {"cache": _CacheStub()})()
    await obj4.subs.add(_Sub("group://test", "pc", "裂隙", rule="虚空捕获"))
    rep = await obj4._handle_admin(_StubEvent("group://test"), ".状态")
    # 品牌名从 core.__brand__ 派生（不写死）：2026-09-19 改名时踩过 —— 写死品牌名
    # 的断言在换品牌时会连带崩，而「Warframe SDJK」还会被「Warframe SDJKBOT」前缀命中
    # 而假装通过。主次版本同样从 core.__version__ 派生（v1.1.0 抬版时这里写死 "1.0"
    # 连带红过一次，同病同治）。
    _ver2 = ".".join(str(core.__version__).split(".")[:2])
    check(
        "「.状态」出图形卡不崩（platform 未定义回归）",
        rep is not None
        and not rep.raw_text
        and rep.title.startswith(f"{plugin.BRAND} {_ver2}")
        and any("虚空捕获" in ln for ln in rep.lines),
        f"title={getattr(rep, 'title', None)}",
    )

    # 时间窗口径：0到24 为全天，22到8 在 8 点整结束，跨午夜按起始日。
    obj6 = _make_plugin(tmp)
    await obj6.groups.set_switch("group://tw", "push", True)
    r_all = await _run_one(obj6, "蹲 夜灵 永久 0到24", umo="group://tw")
    sub_all = obj6.subs.all()[-1]
    check(
        "★ 蹲 夜灵 永久 0到24：回执当全天、不存窗口",
        "时间　全天" in _txt(r_all) and sub_all.windows == {},
        f"{_txt(r_all)!r} {sub_all.windows}",
    )
    r_night = await _run_one(obj6, "蹲 夜灵 永久 22到8", umo="group://tw")
    check(
        "★ 蹲 夜灵 永久 22到8：回执写明 22:00-次日8:00",
        "22:00-次日8:00" in _txt(r_night),
        _txt(r_night),
    )
    r_fri = await _run_one(obj6, "蹲 夜灵 永久 周5 22到8", umo="group://tw")
    sub_fri = obj6.subs.all()[-1]
    check(
        "蹲 … 周5 22到8：解析为周五起始的跨午夜窗口",
        sub_fri.windows.get("days") == [5]
        and sub_fri.windows.get("start") == 22
        and sub_fri.windows.get("end") == 8,
        f"{sub_fri.windows} {_txt(r_fri)!r}",
    )
    r_h = await _run_one(obj6, "蹲 夜灵 永久 每天19点", umo="group://tw")
    check(
        "护栏：每天19点 回执仍是整点小时口径",
        "每天19点" in _txt(r_h) and "19:59" in _txt(r_h),
        _txt(r_h),
    )

    # ★ 2026-10-16：带档位语义的连写别名（钢铁裂隙 / 裂缝 系）不得把筛选词吃掉。
    #   修前「蹲 钢铁裂隙」落库 rule=""（=订阅全部裂隙），九重天裂隙 / 钢铁裂缝 直接不认识。
    for _word, _rule in (
        ("钢铁裂隙", "钢铁"),
        ("虚空裂隙", "普通"),
        ("九重天裂隙", "九重天"),
        ("钢铁裂缝", "钢铁"),
        ("虚空裂缝", "普通"),
        ("九重天裂缝", "九重天"),
        ("裂缝", ""),
    ):
        _tmp7 = Path(tempfile.mkdtemp())
        obj7 = _make_plugin(_tmp7)
        await obj7.groups.set_switch("group://pre", "push", True)
        r7 = await _run_one(obj7, f"蹲 {_word}", umo="group://pre")
        _subs7 = obj7.subs.all()
        check(
            f"蹲 {_word} ⇒ 裂隙订阅、筛选「{_rule or '（全部）'}」",
            len(_subs7) == 1 and _subs7[0].event == "裂隙" and _subs7[0].rule == _rule,
            f"{[(x.event, x.rule) for x in _subs7]} {_txt(r7)!r}",
        )
    # 预设筛选词与用户自写筛选并存（不覆盖用户写的）
    _tmp8 = Path(tempfile.mkdtemp())
    obj8 = _make_plugin(_tmp8)
    await obj8.groups.set_switch("group://pre2", "push", True)
    await _run_one(obj8, "蹲 钢铁裂隙 生存", umo="group://pre2")
    _s8 = obj8.subs.all()
    check(
        "蹲 钢铁裂隙 生存 ⇒ 筛选同时含 钢铁 与 生存",
        len(_s8) == 1 and "钢铁" in _s8[0].rule and "生存" in _s8[0].rule,
        str([(x.event, x.rule) for x in _s8]),
    )

    # 六种写法都须匹配「钢铁 且 古纪」。显式逗号仍为「或」。
    # 连写事件名时应消费「裂隙」，避免把它当作节点筛选。
    from core.parser import parse_fissure_filter as _pff

    _lith_steel = {"tier": "Lith", "isHard": True, "node": "某节点（土星）", "missionType": "生存"}
    _req_steel = {"tier": "Requiem", "isHard": True, "node": "Taveuni（赤毒要塞）"}
    _lith_norm = {"tier": "Lith", "isHard": False, "node": "某节点（火星）"}
    for _w in (
        "钢铁裂隙 古纪",
        "钢铁裂隙古纪",
        "裂隙 钢铁 古纪",
        "裂隙 古纪 钢铁",
        "裂隙 钢铁古纪",
        "钢铁古纪 裂隙",
        "钢铁裂缝 古纪",
    ):
        _tmp9 = Path(tempfile.mkdtemp())
        obj9 = _make_plugin(_tmp9)
        await obj9.groups.set_switch("group://and", "push", True)
        r9 = await _run_one(obj9, f"蹲 {_w}", umo="group://and")
        _s9 = obj9.subs.all()
        _f9 = _pff(_s9[0].rule) if _s9 else None
        check(
            f"蹲 {_w} ⇒ 钢铁且古纪：古纪钢铁命中、安魂钢铁 / 古纪普通都不命中",
            len(_s9) == 1
            and _s9[0].event == "裂隙"
            and _f9.match(_lith_steel)
            and not _f9.match(_req_steel)
            and not _f9.match(_lith_norm),
            f"{[(x.event, x.rule) for x in _s9]} {_txt(r9)!r}",
        )
        check(
            f"蹲 {_w} 确认卡：筛选描述为「钢铁古纪（T1）」且无节点名提示",
            "钢铁古纪（T1）" in _txt(r9) and "按节点" not in _txt(r9),
            _txt(r9),
        )
    # 显式逗号仍是或，且确认卡写明「或」
    _tmp10 = Path(tempfile.mkdtemp())
    obj10 = _make_plugin(_tmp10)
    await obj10.groups.set_switch("group://or", "push", True)
    r10 = await _run_one(obj10, "蹲 裂隙 钢铁,古纪", umo="group://or")
    _f10 = _pff(obj10.subs.all()[0].rule)
    check(
        "蹲 裂隙 钢铁,古纪 ⇒ 或：安魂钢铁与古纪普通都命中，确认卡写「或」",
        _f10.match(_req_steel) and _f10.match(_lith_norm) and "钢铁 或 古纪（T1）" in _txt(r10),
        _txt(r10),
    )
    # 识别不了的残余（按节点名匹配）当场提示
    _tmp11 = Path(tempfile.mkdtemp())
    obj11 = _make_plugin(_tmp11)
    await obj11.groups.set_switch("group://sub", "push", True)
    r11 = await _run_one(obj11, "蹲 裂隙 钢铁 赛德娜", umo="group://sub")
    check(
        "节点名残余：确认卡提示「按节点 / 星球名匹配」",
        "按节点 / 星球名匹配" in _txt(r11) and "赛德娜" in _txt(r11),
        _txt(r11),
    )


async def hit_count_checks() -> None:
    """2026-10-17 用户需求：「蹲 裂隙 钢铁阋神星生存 2次」。原先「2次」落进筛选词 ⇒ 永不命中且不提示。"""
    from core.parser import parse_fissure_filter as _pff
    from core.parser import parse_hit_count as _phc

    check("次数解析：2次 / 两次 / 10 次", (_phc("2次"), _phc("两次"), _phc("10 次")) == (2, 2, 10))
    check(
        "次数解析：0次 / 100次 / 次 / 2 不算",
        [_phc(x) for x in ("0次", "100次", "次", "2")] == [None] * 4,
    )

    tmp = Path(tempfile.mkdtemp())
    obj = _make_plugin(tmp)
    await obj.groups.set_switch("group://hits", "push", True)
    r = await _run_one(obj, "蹲 裂隙 钢铁阋神星生存 2次", umo="group://hits")
    s = obj.subs.all()
    check(
        "用户原句：订阅成功、剩 2 次、不限时、不是一次性",
        len(s) == 1 and s[0].hits_left == 2 and s[0].until == -1 and s[0].once is False,
        str([(x.rule, x.hits_left, x.until, x.once) for x in s]),
    )
    check("「2次」不再混进筛选词", s and "次" not in s[0].rule, str([x.rule for x in s]))
    check("回执写明「命中 2 次后取消」", "命中 2 次后取消" in _txt(r), _txt(r))
    _f = _pff(s[0].rule) if s else None
    updated = {"node": "Xini（死之阋神星）", "missionType": "生存", "isHard": True}
    check(
        "历史订阅匹配新星区并保留钢铁限制",
        _f.match(updated) and not _f.match(dict(updated, isHard=False)),
    )
    _hit = {"tier": "Neo", "isHard": True, "node": "某节点（阋神星）", "missionType": "生存"}
    _miss = {"tier": "Neo", "isHard": False, "node": "某节点（阋神星）", "missionType": "生存"}
    check(
        "筛选「钢铁阋神星生存」= 钢铁 且 阋神星 且 生存",
        bool(_f) and _f.match(_hit) and not _f.match(_miss),
        _f.describe() if _f else "",
    )
    # 命中计数：第 1 次保留，第 2 次后取消
    check(
        "consume：第 1 次后仍保留、第 2 次后取消", (s[0].consume(), s[0].consume()) == (True, False)
    )

    r2 = await _run_one(obj, "蹲 裂隙 钢铁生存 7天 3次", umo="group://hits")
    s2 = [x for x in obj.subs.all() if x.hits_left == 3]
    check(
        "时长 + 次数：剩 3 次且 7 天后到期（先到为准）",
        len(s2) == 1 and s2[0].until > 0 and s2[0].once is False,
        str([(x.hits_left, x.until) for x in obj.subs.all()]),
    )
    check("回执写明「先到为准」", "先到为准" in _txt(r2), _txt(r2))
    r3 = await _run_one(obj, "蹲 帮助", umo="group://hits")
    check("「蹲 帮助」写了次数用法", "次数" in _txt(r3) and "2次" in _txt(r3), _txt(r3))


async def combined_cancel():
    for cmd, removed in (
        ("蹲 取消 裂隙 钢铁 生存", "钢铁 生存"),
        ("subscribe cancel fissures steel path survival", "钢铁 生存"),
        ("subscribe cancel fissures survival", "生存"),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            obj = _make_plugin(Path(tmp))
            await obj.groups.set_switch("group://test", "push", True)
            for rule in ("钢铁", "生存", "钢铁 生存"):
                await _run_one(obj, f"蹲 裂隙 {rule}")
            before = {s.sid: s.rule for s in obj.subs.all()}
            reply = await _run_one(obj, cmd, role="member")
            after = {s.sid: s.rule for s in obj.subs.all()}
            check(
                cmd + " 精确删除且保留其余规则",
                set(before.values()) == {"钢铁", "生存", "钢铁 生存"}
                and after == {sid: rule for sid, rule in before.items() if rule != removed}
                and "1" in _txt(reply),
            )
            if removed == "生存":
                await _run_one(obj, "蹲 裂隙 普通 生存")
                before = obj.subs.all()
                reply = await _run_one(obj, cmd)
                check(
                    "模糊取消多候选逐条提示并保留全部订阅",
                    obj.subs.all() == before
                    and all(rule in _txt(reply) for rule in ("普通 生存", "钢铁 生存")),
                )
            if removed == "钢铁 生存":
                reply = await _run_one(obj, "蹲 取消 裂隙 钢铁 生存")
                check(
                    "两条单条件只作为候选，不能被组合条件误删",
                    {s.sid: s.rule for s in obj.subs.all()} == after
                    and all("蹲 取消 裂隙 " + rule in _txt(reply) for rule in ("钢铁", "生存")),
                )


async def subscription_limit_and_cancel_candidate():
    from core import i18n
    from core.store import Subscription

    with tempfile.TemporaryDirectory() as tmp:
        obj = _make_plugin(Path(tmp))
        umo = "group://test"
        await obj.groups.set_switch(umo, "push", True)
        await obj.subs.sync([Subscription(umo, "pc", "新闻") for _ in range(59)])
        async with obj.subs._lock:
            tasks = [
                asyncio.create_task(_run_one(obj, f"蹲 裂隙 {rule}")) for rule in ("生存", "捕获")
            ]
            await asyncio.sleep(0)
        replies = await asyncio.gather(*tasks)
        check(
            "59 条订阅并发新增两笔只接受一笔，重读仍为 60",
            sum("上限" in _txt(reply) for reply in replies) == 1
            and len(obj.subs.for_umo(umo))
            == len(SubscriptionStore(obj.subs.path).for_umo(umo))
            == 60,
        )
        winner = obj.subs.all()[-1]
        repeat = await _run_one(obj, f"蹲 裂隙 {winner.rule} 永久")
        check(
            "群满后先匹配本人等价规则，回执显示原 SID",
            len(obj.subs.all()) == 60
            and winner.sid in _txt(repeat)
            and "已更新订阅" in _txt(repeat)
            and not obj.subs.all()[-1].once,
        )
        await obj.subs.sync([])
        same = await asyncio.gather(*(_run_one(obj, "蹲 钢铁裂隙 古纪") for _ in range(2)))
        (only,) = SubscriptionStore(obj.subs.path).all()
        check(
            "同人同规则并发只占一位，两份回执使用同一 SID",
            all(only.sid in _txt(r) for r in same)
            and sum("已更新订阅" in _txt(r) for r in same) == 1,
        )
        await obj.subs.sync([])
        with i18n.use_lang("en"):
            for rule in ("钢铁,古纪", "普通,古纪"):
                await _run_one(obj, f"蹲 裂隙 {rule}")
            legacy, _ = obj.subs.for_umo(umo)
            legacy.rule = "钢铁, 古纪"
            await obj.subs.update(legacy)
            choice = await _run_one(obj, "subscribe cancel fissures Lith")
            commands = [line.removeprefix("· ") for line in choice.lines]
            command = "subscribe cancel fissures Steel Path,Lith"
            check("英文模糊取消给出保留 OR 和多词条件的命令", command in commands)
            if command in commands:
                reply = await _run_one(obj, command)
                check(
                    "英文候选原样执行即精确取消",
                    "1" in _txt(reply) and [s.rule for s in obj.subs.for_umo(umo)] == ["普通,古纪"],
                )


async def chat_quota_and_identity():
    from core.store import Subscription

    with tempfile.TemporaryDirectory() as tmp:
        bot = _make_plugin(Path(tmp))
        scope = "group://quota"
        await bot.groups.set_switch(scope, "push", True)
        event = _StubEvent(scope, role="member")
        legacy = Subscription(scope, "pc", "新闻")
        await bot.subs.add(legacy)
        for name in ("新闻", "奸商", "夜灵", "突击", "裂隙"):
            await bot._h_dun(parse(f"蹲 {name}"), event, "pc")
        limit = await bot._h_dun(parse("蹲 赏金"), event, "pc")
        assert "你在本群" in _txt(limit) and "5" in _txt(limit)
        event.get_sender_id = lambda: "peer"
        await bot._h_dun(parse("蹲 新闻"), event, "pc")
        assert len(bot.subs.all()) == 7
        assert bot.subs.all()[0] == legacy
        before = bot.subs.path.read_bytes()
        for invalid in ("", "  ", None, {}, False):
            event.get_sender_id = lambda: invalid
            assert "无法确认发送者" in _txt(await bot._h_dun(parse("蹲 新闻"), event, "pc"))

        def missing():
            raise RuntimeError

        event.get_sender_id = missing
        assert "无法确认发送者" in _txt(await bot._h_dun(parse("蹲 新闻"), event, "pc"))
        assert (
            await bot.subs.upsert_chat(Subscription(scope, "pc", "新闻"))
        ).status == "missing_owner"
        assert bot.subs.path.read_bytes() == before
        print("[PASS] 个人满额后同群他人可建，历史空 owner 保留，无法归属的请求零写入")

        other = _StubEvent("group://other", role="member")
        await bot.groups.set_switch(other.unified_msg_origin, "push", True)

        async def run(text, platform="pc"):
            return await bot._h_dun(parse(text), other, platform)

        await run("蹲 钢铁裂缝 古纪")
        sid = bot.subs.all()[-1].sid
        assert sid in _txt(await run("subscribe fissures Lith steel path"))
        await run("蹲 裂隙 钢铁,古纪")
        or_sid = bot.subs.all()[-1].sid
        assert or_sid != sid and or_sid in _txt(await run("蹲 裂隙 古纪,钢铁,钢铁"))
        await run("蹲 裂隙 钢铁,古纪 每天6点")
        await run("蹲 裂隙 钢铁,古纪", "ps4")
        assert len(bot.subs.for_umo(other.unified_msg_origin)) == 4
        print("[PASS] 跨语言别名与 OR 重排复用 SID，AND、其他窗口和平台各自独立")


async def push_policy_races():
    """等锁时撤销应拒绝登记，写入已经发生则保留记录并明确暂停。"""
    with tempfile.TemporaryDirectory() as folder:
        bot = _make_plugin(Path(folder))
        origin = "group://test"
        await bot.groups.set_switch(origin, "push", True)
        policy = {"block": None}
        bot._push_restriction = lambda _target: policy["block"]
        first_check = asyncio.Event()
        normal_upsert = bot.subs.upsert_chat

        async def observe(sub, **kwargs):
            first_check.set()
            return await normal_upsert(sub, **kwargs)

        bot.subs.upsert_chat = observe
        command = "蹲 裂隙 生存 1小时"
        for updating in (False, True):
            policy["block"] = None
            if updating:
                await _run_one(bot, command)
            before = [s.to_dict() for s in bot.subs.all()]
            first_check.clear()
            async with bot.subs._lock:
                job = asyncio.create_task(_run_one(bot, "蹲 裂隙 生存 2小时"))
                await asyncio.wait_for(first_check.wait(), timeout=3)
                policy["block"] = "push.disabled"
            response = await job
            check(
                f"等锁时关闭推送不写入订阅，续订={updating}",
                "插件推送已关闭" in _txt(response)
                and before == [s.to_dict() for s in bot.subs.all()],
            )

        policy["block"] = None

        async def revoke_after_save(sub, **kwargs):
            result = await normal_upsert(sub, **kwargs)
            policy["block"] = "push.disabled"
            return result

        bot.subs.upsert_chat = revoke_after_save
        response = await _run_one(bot, "蹲 新闻 1小时")
        check(
            "落盘后停用推送明确提示记录暂停",
            "已保存，当前暂停推送" in _txt(response)
            and "订阅成功" not in _txt(response)
            and len(bot.subs.all()) == 2,
        )
        await _run_one(bot, "蹲 取消")
        check("停用推送仍可撤销订阅", not bot.subs.all())


async def chat_upsert_and_consumption():
    from dataclasses import replace
    from unittest.mock import patch
    from core.store import Subscription

    with tempfile.TemporaryDirectory() as tmp:
        store = SubscriptionStore(Path(tmp) / "subs.json")
        old = Subscription(
            "old-delivery",
            "pc",
            "新闻",
            group_key="group",
            rule="Alpha",
            windows={"start": 0, "end": 0},
            created_by="owner",
            hits_left=3,
            once=False,
        )
        new = Subscription(
            "new-delivery",
            "pc",
            "新闻",
            group_key="group",
            rule="alpha",
            created_by="owner",
            hits_left=3,
            once=False,
            until=-1,
            lang="en",
        )
        for consume_first in (False, True):
            await store.sync([old])
            consume = store.consume_batch([store.all()[0]], "sent", 123)
            update = store.upsert_chat(new)
            async with store._lock:
                tasks = [
                    asyncio.create_task(op)
                    for op in ((consume, update) if consume_first else (update, consume))
                ]
                await asyncio.sleep(0)
            results = await asyncio.gather(*tasks)
            reply = results[int(consume_first)]
            (row,) = SubscriptionStore(store.path).all()
            assert (reply.status, reply.sid) == ("updated", old.sid)
            assert (row.umo, row.created_at, row.notified, row.hits_left, row.lang) == (
                old.umo,
                old.created_at,
                {"sent": 123},
                2,
                "en",
            )
            assert (await store.upsert_chat(new)).hits_left == 2
        assert (
            await store.upsert_chat(replace(new, rule="Beta", sid="different"))
        ).status == "created"
        print(
            "[PASS] 消费与更新两种锁顺序均保留投递地址、创建时间、去重及剩余次数，不同文本条件分别创建"
        )
        before = store.path.read_bytes()
        memory = store.all()
        with patch.object(store, "_write_atomic", side_effect=OSError("无法写盘")):
            for attempt in (replace(new, until=456), replace(new, rule="Gamma")):
                try:
                    await store.upsert_chat(attempt)
                except OSError:
                    pass
                else:
                    raise AssertionError("应报告写盘失败")
                assert store.all() == memory and store.path.read_bytes() == before
        print("[PASS] 原子更新及新增写盘失败均保持内存与磁盘原样")

        await store.sync([old, *(replace(old, rule=str(i), sid=str(i)) for i in range(61))])
        assert (await store.upsert_chat(new)).status == "updated"
        assert (
            len(store.all()) == 62
            and (await store.upsert_chat(replace(new, rule="new"))).status == "owner_limit"
        )
        assert await store.remove(lambda sub: sub.sid == old.sid) == 1
        print("[PASS] 历史超额记录全数保留，仍可更新或取消本人订阅")


async def cancel_ambiguous_event_and_bounty_filter():
    from core import i18n
    from core.push import bounty_rule_hit, decoded_rule

    with tempfile.TemporaryDirectory() as tmp:
        obj = _make_plugin(Path(tmp))
        umo = "group://test"
        await obj.groups.set_switch(umo, "push", True)
        for cmd in ("蹲 仲裁 生存", "subscribe fissures survival"):
            await _run_one(obj, cmd, role="member")
        before = {s.sid for s in obj.subs.all()}
        choice = await _run_one(obj, "蹲 取消 生存", role="member")
        assert {s.sid for s in obj.subs.all()} == before
        assert all(f"蹲 取消 {ev} 生存" in _txt(choice) for ev in ("裂隙", "仲裁"))
        await _run_one(obj, "蹲 取消 仲裁 生存", role="member")
        assert [s.event for s in obj.subs.all()] == ["裂隙"]
        with i18n.use_lang("en"):
            reply = await _run_one(obj, "subscribe bounties zariman exterminate")
            sub = obj.subs.all()[-1]
            assert bounty_rule_hit(decoded_rule(sub), "ZarimanSyndicate", "", "ZarimanExterminate")
            assert (
                i18n.format_ui(
                    "subscription.filter_unsupported",
                    event="Bounties",
                    rule="Zariman + Exterminate",
                )
                not in reply.lines
            )
            assert not any("does not support" in s.lower() for s in reply.lines)
        print("[PASS] 跨事件同名筛选先列候选，赏金订阅回执与实际匹配一致")


async def isolated_group_checks():
    def group_event(user, *, group="squad", instance="bot", session=None, raw=None, role="member"):
        session = session or f"{user}_{group}"
        event = _StubEvent(f"{instance}:GroupMessage:{session}", role=role)
        event.message_obj = types.SimpleNamespace(session_id=raw or group)
        event.get_platform_name = lambda: "aiocqhttp"
        event.get_platform_id = lambda: instance
        event.get_group_id = lambda: group
        event.get_sender_id = lambda: user
        return event

    with tempfile.TemporaryDirectory() as directory:
        bot = _make_plugin(Path(directory))
        admin = group_event("admin", role="admin")
        member = group_event("member")
        peer = group_event("peer")
        scope = plugin.group_scope(admin)
        await bot._handle_admin(admin, ".开启 推送")
        await bot._h_dun(parse("蹲 裂隙"), member, "pc")
        stored = SubscriptionStore(bot.subs.path).for_umo(scope)
        check(
            "隔离群共享推送开关，重载订阅保留原投递 UMO",
            len(stored) == 1
            and stored[0].umo == member.unified_msg_origin
            and stored[0].created_by == "member",
        )
        await bot._h_dun(parse("蹲 取消"), peer, "pc")
        check("隔离群成员不能取消他人订阅", len(bot.subs.all()) == 1)
        await bot._h_dun(parse("蹲 取消"), admin, "pc")
        check("隔离群管理员可取消本群订阅", not bot.subs.all())
        await bot._h_dun(parse("蹲 裂隙"), member, "pc")
        await bot._h_dun(parse("蹲 裂隙"), peer, "pc")
        calls = []

        async def send(target, text, at=None):
            calls.append((target, at))

        daemon = plugin.PushDaemon(None, bot.subs, send, plugin.logger, groups=bot.groups)
        await daemon._deliver(scope, "裂隙", "rotation", "裂隙更新", bot.subs.all(), time.time())
        check(
            "合并隔离群订阅后仅向真实事件 UMO 投递一次",
            calls == [(member.unified_msg_origin, ["member", "peer"])] and not bot.subs.all(),
        )
        from core.store import Subscription

        archived = Subscription(
            umo=member.unified_msg_origin, platform="pc", event="裂隙", created_by="member"
        )
        await bot.subs.add(archived)
        await bot._h_dun(parse("蹲 取消 裂隙"), member, "pc")
        check("共享群键与旧隔离订阅并存时原发起人可精确取消", not bot.subs.all())
        old = group_event("old", group="legacy")
        await bot.groups.set_switch(old.unified_msg_origin, "push", True)
        check(
            "可核对群归属的旧设置优先于空白群档",
            plugin.group_scope(old, bot.groups) == old.unified_msg_origin,
        )
        await bot._h_dun(parse("蹲 新闻"), old, "pc")
        (row,) = bot.subs.all()
        assert row.umo == old.unified_msg_origin and row.scope == old.unified_msg_origin
        assert row.quota_scope == plugin.group_scope(old)
        await bot.subs.sync(
            [
                Subscription(
                    f"bot:GroupMessage:archived{i}_legacy", "pc", "夜灵", created_by=f"archived{i}"
                )
                for i in range(59)
            ]
            + [row]
        )
        peer_old = group_event("peer", group="legacy")
        await bot.groups.set_switch(peer_old.unified_msg_origin, "push", True)
        assert "本群蹲订阅已达上限" in _txt(await bot._h_dun(parse("蹲 新闻"), peer_old, "pc"))
        assert row.sid in _txt(await bot._h_dun(parse("蹲 新闻"), old, "pc"))
        check("旧成员级推送设置下共用同一群配额，历史其他成员行计入总量", len(bot.subs.all()) == 60)
        old.get_platform_name = lambda: "dingtalk"
        old.unified_msg_origin = "bot:GroupMessage:old"
        await bot.groups.set_switch(old.unified_msg_origin, "push", True)
        check(
            "仅含发送者的旧隔离键不能跨群授权",
            plugin.group_scope(old, bot.groups) == "bot:GroupMessage:legacy",
        )
        check(
            "实例、群和原生话题各自隔离",
            len(
                {
                    scope,
                    plugin.group_scope(group_event("member", group="other")),
                    plugin.group_scope(group_event("member", instance="other")),
                    plugin.group_scope(group_event("member", session="squad#5", raw="squad#5")),
                }
            )
            == 4,
        )
        check(
            "私聊沿用原 UMO",
            plugin.group_scope(_StubEvent("bot:FriendMessage:member"))
            == "bot:FriendMessage:member",
        )


async def zero_duration_rejected():
    """零时长（0小时/0h/0天0小时）必须拒绝，不能静默落盘成永久不限次订阅。"""
    with tempfile.TemporaryDirectory() as td:
        p = _make_plugin(Path(td))
        ev = _StubEvent("g:zero")
        await p.groups.set_switch("g:zero", "push", True)
        for cmd in ("蹲 裂隙 0小时", "蹲 裂隙 0天0小时", "subscribe fissures 0h"):
            rep = await p._h_dun(parse(cmd), ev, "pc")
            txt = "\n".join(rep.lines or ()) + (rep.raw_text or "")
            check(
                f"零时长拒绝：{cmd}",
                ("大于 0" in txt or "greater than 0" in txt) and len(p.subs.all()) == 0,
                f"subs={len(p.subs.all())} txt={txt!r}",
            )


async def cancel_by_receipt_id_checks():
    """#<8-hex> 回执编号精确取消：只删目标条、格式错误拒删、跨作用域和非本人保护。"""
    with tempfile.TemporaryDirectory() as td:
        p = _make_plugin(Path(td))

        def _ev(umo: str, sender: str):
            ev = _StubEvent(umo, role="member")
            ev.get_sender_id = lambda: sender
            return ev

        ev_a = _ev("bot:GroupMessage:rid", "u1")
        ev_b = _ev("bot:GroupMessage:rid", "u2")
        ev_other = _ev("bot:GroupMessage:other", "u1")
        await p.groups.set_switch("bot:GroupMessage:rid", "push", True)
        await p.groups.set_switch("bot:GroupMessage:other", "push", True)
        r1 = await p._h_dun(parse("蹲 裂隙 捕获"), ev_a, "pc")
        r2 = await p._h_dun(parse("蹲 裂隙 歼灭"), ev_a, "pc")
        rows = p.subs.all()
        check(
            "创建两条裂隙订阅且回执带 #sid",
            len(rows) == 2 and f"#{rows[0].sid}" in _txt(r1) and f"#{rows[1].sid}" in _txt(r2),
        )
        sid1, sid2 = rows[0].sid, rows[1].sid

        bad = _txt(await p._h_dun(parse("蹲 取消 #xyz"), ev_a, "pc"))
        check("非法 #编号拒绝且不删任何订阅", "格式不正确" in bad and len(p.subs.all()) == 2, bad)

        cross = _txt(await p._h_dun(parse(f"蹲 取消 #{sid1}"), ev_other, "pc"))
        check(
            "跨作用域 #编号不可删除",
            len(p.subs.all()) == 2 and ("未找到" in cross or "No matching" in cross),
            cross,
        )

        other_user = _txt(await p._h_dun(parse(f"蹲 取消 #{sid1}"), ev_b, "pc"))
        check(
            "群内非本人不可用 #编号删他人订阅",
            len(p.subs.all()) == 2 and ("未找到" in other_user or "No matching" in other_user),
            other_user,
        )

        ok = _txt(await p._h_dun(parse(f"蹲 取消 #{sid1}"), ev_a, "pc"))
        rem = p.subs.all()
        check(
            "本人 #编号精确只删一条", len(rem) == 1 and rem[0].sid == sid2 and f"#{sid1}" in ok, ok
        )


if __name__ == "__main__":
    asyncio.run(isolated_group_checks())
    asyncio.run(main())
    asyncio.run(hit_count_checks())
    asyncio.run(combined_cancel())
    asyncio.run(cancel_ambiguous_event_and_bounty_filter())
    asyncio.run(subscription_limit_and_cancel_candidate())
    asyncio.run(chat_quota_and_identity())
    asyncio.run(push_policy_races())
    asyncio.run(chat_upsert_and_consumption())
    asyncio.run(zero_duration_rejected())
    asyncio.run(cancel_by_receipt_id_checks())
    print()
    if FAILED:
        print(f"共 {len(FAILED)} 项失败：{FAILED}")
        sys.exit(1)
    print("蹲订阅回归测试全部通过 ✔")
