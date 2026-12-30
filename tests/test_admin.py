# -*- coding: utf-8 -*-
"""群管理指令（`.锚点 / .状态 / .默认平台`）回归测试。

直接 import main.py 需要 astrbot 运行环境；本测试在导入前注入轻量 astrbot 桩，
构造 WarframeSDJK 实例（绕过 __init__）后直接调用 `_handle_admin`，覆盖：
  - L-1：`.锚点` 缺失 `is_admin` 校验的回归（应被权限拦截）
  - L-3：`.锚点` 写入路径为运行时目录而非硬编码 `/AstrBot/data/config/...`
"""

from __future__ import annotations

import edition
import asyncio
import json
import sys
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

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

    logger = _Logger()

    class AstrMessageEvent:
        def __init__(self):
            self.unified_msg_origin = "group://admin_test"

        def get_sender_name(self) -> str:
            return "stub_user"

        def get_sender_id(self) -> str:
            return "stub_id"

    class MessageChain:
        def message(self, text):
            self.text = text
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
    api.logger = logger
    sys.modules.setdefault("astrbot", pkg)
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.message_components"] = mc_mod
    sys.modules["astrbot.api.star"] = star_mod


_install_astrbot_stub()

import main as plugin  # noqa: E402
from core.store import CommandStats, GroupStore, Subscription  # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(
        f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail and not cond else "")
    )
    if not cond:
        FAILED.append(name)


class _MemberEvent:
    """普通群成员（role=member）事件。"""

    def __init__(self):
        self.unified_msg_origin = "group://admin_test"
        self.role = "member"

    def get_sender_id(self) -> str:
        return "ordinary_user"

    def get_sender_name(self) -> str:
        return "ordinary"


class _AdminEvent:
    """群管理员（role=admin）事件。"""

    def __init__(self):
        self.unified_msg_origin = "group://admin_test"
        self.role = "admin"

    def get_sender_id(self) -> str:
        return "admin_user"

    def get_sender_name(self) -> str:
        return "admin"


def _make_plugin(tmp: Path):
    obj = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
    edition.enable_fixture_push(obj)
    obj.cfg = {}
    obj.groups = GroupStore(tmp / "groups.json", default_platform="pc")
    return obj


async def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    obj = _make_plugin(tmp)

    # 1) `.锚点` 已废弃（2026-09-18 安全审查）：它写入的锚点**无任何读取方**
    #    （仲裁表改用 arbi.wf.wiki 确定性排期），却会写全局 cfg —— 任何群的
    #    群管都能覆盖。按项目铁律「失效功能必须给出真实可用的替代」，
    #    现在一律返回废弃说明 + 替代指令。
    for ev, who in ((_MemberEvent(), "普通成员"), (_AdminEvent(), "管理员")):
        reply = await obj._handle_admin(ev, ".锚点 Palus")
        txt = reply.raw_text if reply else ""
        check(f"{who} .锚点 得到「已废弃」说明", "已废弃" in txt, repr(txt))
        check(
            f"{who} .锚点 的提示里给出真实替代指令（仲裁 / 仲裁表）",
            "「仲裁」" in txt and "仲裁表" in txt,
            repr(txt),
        )

    # 2) ★ 安全断言：`.锚点` 不再写任何全局状态
    #    （以前会写 cfg["arb_anchor"] 与 runtime/arb_anchor.json）
    #    2026-09-19：运行期数据目录已迁到 data/plugin_data/<插件名>，两个位置都查。
    legacy_path = plugin.PLUGIN_DIR / "runtime" / "arb_anchor.json"
    data_path = Path(plugin._resolve_data_dir()) / "arb_anchor.json"
    before = (
        legacy_path.stat().st_mtime if legacy_path.exists() else None,
        data_path.stat().st_mtime if data_path.exists() else None,
    )
    await obj._handle_admin(_AdminEvent(), ".锚点 Palus")
    after = (
        legacy_path.stat().st_mtime if legacy_path.exists() else None,
        data_path.stat().st_mtime if data_path.exists() else None,
    )
    check(
        "★ .锚点 不再写入 arb_anchor.json（跨租户写入已消除）",
        before == after,
        f"mtime {before} → {after}",
    )
    check(
        "★ .锚点 不再写 cfg['arb_anchor']",
        "arb_anchor" not in obj.cfg,
        str(obj.cfg.get("arb_anchor")),
    )

    # 3) `.状态` 会列出本群订阅明细 → 必须要求管理权限（2026-09-18 新增）
    reply = await obj._handle_admin(_MemberEvent(), ".状态")
    check(
        "普通成员 .状态 被权限拦截（含订阅明细）",
        reply is not None and reply.raw_text is not None and "需要群管理员权限" in reply.raw_text,
        repr(reply.raw_text if reply else None),
    )

    # 4) 管理员仍可用 `.状态`
    obj2 = _make_plugin(tmp)
    obj2.subs = plugin.SubscriptionStore(tmp / "subs.json")
    obj2.client = type(
        "C",
        (),
        {"cache": type("K", (), {"stats": staticmethod(lambda: {"size": 0, "hit_rate": 0.0})})()},
    )()
    reply = await obj2._handle_admin(_AdminEvent(), ".状态")
    check("管理员 .状态 正常返回", reply is not None and reply.raw_text is None, repr(reply))

    # 5) 普通成员也不能 .默认平台 / .开启 / .关闭
    for cmd in (".默认平台 ps", ".开启 推送", ".关闭 推送"):
        reply = await obj._handle_admin(_MemberEvent(), cmd)
        check(
            f"普通成员 {cmd} 被拦截",
            reply is not None
            and reply.raw_text is not None
            and "需要群管理员权限" in reply.raw_text,
            repr(reply.raw_text if reply else None),
        )

    # 6) 主指令「状态」直接委托 .状态（_h_status_cmd）→ 同一道闸门，普通成员
    #    也拿不到；帮助卡里这两处都标了「需群管理员」（tests/test_help_coverage.py
    #    第 4 条锁卡面标注）。2026-09-24 自查补：此前只有 .状态 的断言。
    reply = await obj._h_status_cmd(None, _MemberEvent(), "pc")
    check(
        "普通成员「状态」也被权限拦截（与 .状态 同源）",
        reply is not None and reply.raw_text is not None and "需要群管理员权限" in reply.raw_text,
        repr(reply.raw_text if reply else None),
    )
    reply = await obj2._h_status_cmd(None, _AdminEvent(), "pc")
    check("管理员「状态」正常返回卡片", reply is not None and reply.raw_text is None, repr(reply))

    # 7) 2026-10-11：.关闭 推送 = 该群已有订阅暂停（订阅保留）；重新开启后恢复
    obj3 = _make_plugin(tmp)
    obj3.subs = plugin.SubscriptionStore(tmp / "subs_pause.json")
    for ev in ("夜灵", "裂隙"):
        await obj3.subs.add(Subscription(umo="group://admin_test", platform="pc", event=ev))
    await obj3.subs.add(Subscription(umo="group://other", platform="pc", event="夜灵"))
    await obj3.groups.set_switch("group://admin_test", "push", True)
    reply = await obj3._handle_admin(_AdminEvent(), ".关闭 推送")
    txt = reply.raw_text if reply else ""
    check(
        "★ .关闭 推送 回复写明「已有 2 条订阅暂停」（只数本群）",
        "已有 2 条订阅暂停" in txt and "恢复" in txt,
        repr(txt),
    )
    check(
        "★ .关闭 推送 只改开关：订阅全部保留，群开关为关",
        len(obj3.subs.all()) == 3 and obj3.groups.get("group://admin_test")["push"] is False,
    )
    reply = await obj3._handle_admin(_AdminEvent(), ".开启 推送")
    txt = reply.raw_text if reply else ""
    check(
        "★ .开启 推送 回复写明已有 2 条订阅恢复",
        "已有 2 条订阅恢复推送" in txt and obj3.groups.get("group://admin_test")["push"] is True,
        repr(txt),
    )
    obj7 = _make_plugin(tmp)
    obj7.subs = plugin.SubscriptionStore(tmp / "subs_empty.json")
    reply = await obj7._handle_admin(_AdminEvent(), ".关闭 推送")
    check(
        "护栏：没有订阅时关闭回复不带「暂停」字样",
        reply is not None and "暂停" not in (reply.raw_text or "") and "已关闭" in reply.raw_text,
        repr(reply.raw_text if reply else None),
    )
    reply = await obj7._handle_admin(_AdminEvent(), ".关闭 聊天")
    check(
        "护栏：.关闭 聊天 不带订阅暂停说明",
        reply is not None and "暂停" not in (reply.raw_text or ""),
        repr(reply.raw_text if reply else None),
    )
    import inspect as _inspect

    _init_src = _inspect.getsource(plugin.WarframeSDJK.__init__)
    check(
        "接线：PushDaemon 构造注入 groups 与基线落盘路径；initialize 挂 done-callback",
        "groups=self.groups" in _init_src
        and "push_baseline.json" in _init_src
        and 'self._log_task_death("push_daemon")'
        in _inspect.getsource(plugin.WarframeSDJK.initialize),
    )


async def terminate_checks() -> None:
    """2026-10-17（v1.2.2 部署实测）：reload 后旧实例的首启预热还在已关闭的 client 上发请求。"""
    from core.api_client import WarframeAPIError, WarframeClient

    tmp = Path(tempfile.mkdtemp())
    obj = _make_plugin(tmp)
    obj.client = WarframeClient()
    events: list[str] = []

    class _Push:
        async def stop(self):
            events.append("push.stop")

    obj.push = _Push()
    obj._panel = None
    real_close = obj.client.close

    async def _close():
        events.append("client.close")
        await real_close()

    obj.client.close = _close

    async def _hanging_warm():
        try:
            await asyncio.sleep(30)  # 模拟预热还在等网络
        except asyncio.CancelledError:
            events.append("boot.cancelled")
            raise

    obj._boot_task = asyncio.create_task(_hanging_warm())
    obj._warm_task = asyncio.create_task(asyncio.sleep(30))  # 线程预热（P08）：纳入统一收尾
    await asyncio.sleep(0)
    await obj.terminate()
    check("terminate 取消首启预热任务（_boot_task）", obj._boot_task.cancelled(), str(events))
    check("terminate 也收尾线程预热任务（_warm_task）", obj._warm_task.cancelled())
    check(
        "预热任务先退出、再关 client（不在已关闭的连接上发请求）",
        "boot.cancelled" in events
        and "client.close" in events
        and events.index("boot.cancelled") < events.index("client.close"),
        str(events),
    )
    try:
        await obj.client._fetch_json("https://example.invalid/x.json", ttl=1, retries=0)
        why = ""
    except WarframeAPIError as exc:
        why = str(exc)
    check("client 关闭后请求直接报「插件已卸载」，不发出", "已关闭" in why, why)


async def dot_status_dispatch_checks() -> None:
    """通过 on_message 验证群管理员的 `.状态` 指令输出图卡。"""
    tmp = Path(tempfile.mkdtemp())
    obj = _make_plugin(tmp)
    obj.subs = types.SimpleNamespace(for_umo=lambda _u: [])
    obj.client = types.SimpleNamespace(
        cache=types.SimpleNamespace(stats=lambda: {"size": 0, "hit_rate": 0.0})
    )
    built: list = []

    async def _fake_build(event, reply, parsed):
        built.append(reply)
        yield event.plain_result(reply.raw_text) if reply.raw_text is not None else "IMG"

    obj._build_results = _fake_build

    class _Ev(_AdminEvent):
        message_str = ".状态"

        def plain_result(self, text):
            return ("TEXT", text)

        def stop_event(self):
            pass

    out = [r async for r in obj.on_message(_Ev())]
    check(
        "★ 管理员 .状态 有输出（图卡走出图流程，不再发空串）",
        out == ["IMG"] and built and built[0].lines and built[0].raw_text is None,
        str(out),
    )
    out2 = [r async for r in obj.on_message(type("E", (_Ev,), {"message_str": ".默认平台"})())]
    check(
        "纯文字管理回复经统一出口仍发文字",
        len(out2) == 1
        and out2[0][0] == "TEXT"
        and out2[0][1]
        and len(built) == 2
        and built[-1].raw_text is not None,
        str(out2),
    )


async def legacy_switch_precedence_checks() -> None:
    """真实管理入口：规范键优先且显式设置只迁移当前开关，不受旧键顺序影响。"""
    import copy
    import json

    from core.push import PushDaemon
    from core.store import SubscriptionStore

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        event = _AdminEvent()
        umo = event.unified_msg_origin
        for legacy, canonical in (("推送", "push"), ("聊天", "quiet")):
            for canonical_first in (False, True):
                for wanted in (False, True):
                    ordered = [(canonical, not wanted), (legacy, wanted)]
                    if not canonical_first:
                        ordered.reverse()
                    other_keys = (
                        {"quiet": False, "聊天": True}
                        if canonical == "push"
                        else {"push": False, "推送": True}
                    )
                    target = {
                        **dict(ordered),
                        **other_keys,
                        "platform": "ps",
                        "extra": {"kept": [1, 2]},
                        "push_pause": {"since": 1, "next_try": 2, "fails": 5},
                    }
                    original = {
                        umo: target,
                        "other": {"push": True, "推送": False, "extra": [3]},
                        "bad-record": ["preserve"],
                    }
                    path = tmp / "groups.json"
                    path.write_text(json.dumps(original), encoding="utf-8")
                    before_bytes = path.read_bytes()
                    obj = _make_plugin(tmp)
                    obj.subs = SubscriptionStore(tmp / "subs.json")
                    label = f"旧开关{legacy}/{'规范先' if canonical_first else '中文先'}/{wanted}"
                    check(
                        f"{label}：只读始终优先规范键",
                        obj.groups.get(umo)[canonical] is not wanted,
                    )
                    check(f"{label}：只读不改原存档", path.read_bytes() == before_bytes)
                    command = f".{'开启' if wanted else '关闭'} {legacy}"
                    reply = await obj._handle_admin(event, command)
                    check(
                        f"{label}：真实管理回复与读值一致",
                        ("已开启" if wanted else "已关闭") in reply.raw_text
                        and obj.groups.get(umo)[canonical] is wanted,
                    )
                    expected = copy.deepcopy(original)
                    expected[umo][canonical] = wanted
                    expected[umo].pop(legacy)
                    if canonical == "push" and wanted:
                        expected[umo].pop("push_pause")
                    check(
                        f"{label}：只迁移目标键且保留其它字段与会话",
                        json.loads(path.read_text()) == expected,
                    )
                    reread = GroupStore(path)
                    daemon = PushDaemon(None, obj.subs, None, None, groups=reread)
                    check(
                        f"{label}：重载后读值与守护开关保持一致",
                        reread.get(umo)[canonical] is wanted
                        and daemon._group_on(umo) is (wanted if canonical == "push" else False),
                    )

        for legacy, canonical in (("推送", "push"), ("聊天", "quiet")):
            for value in (False, True):
                path = tmp / "groups.json"
                path.write_text(json.dumps({umo: {legacy: value}}), encoding="utf-8")
                before_bytes = path.read_bytes()
                store = GroupStore(path)
                check(
                    f"纯中文旧开关 {legacy}/{value}：继续读取且不静默迁移",
                    store.get(umo)[canonical] is value and path.read_bytes() == before_bytes,
                )


class _QQOfficialGroupEvent(_MemberEvent):
    """QQ 官方群事件形状；只在 raw_data 保留平台原始 author.member_role。"""

    def __init__(
        self,
        *,
        platform="qq_official",
        group_id="test_group_a",
        sender_id="test_member_a",
        raw_data=...,
    ):
        super().__init__()
        self._platform = platform
        self._group_id = group_id
        self._sender_id = sender_id
        self._astrbot_admin = False
        self.unified_msg_origin = f"{platform}:GroupMessage:{group_id}"
        if raw_data is ...:
            raw_data = {
                "group_openid": group_id,
                "author": {"member_openid": sender_id, "member_role": "admin"},
            }
        self.message_obj = types.SimpleNamespace(
            raw_message=types.SimpleNamespace(raw_data=raw_data)
        )

    def get_platform_name(self):
        return self._platform

    def get_group_id(self):
        return self._group_id

    def get_sender_id(self):
        return self._sender_id

    def is_admin(self):
        return self._astrbot_admin


async def qq_official_group_admin_checks() -> None:
    """真实管理入口验证 QQ 原始角色的群、发送者绑定与撤权，不修改事件全局角色。"""
    import copy

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        case_index = 0

        async def run_case(label, event, allowed, *, config=None):
            nonlocal case_index
            case_index += 1
            case_dir = tmp / str(case_index)
            case_dir.mkdir()
            obj = _make_plugin(case_dir)
            obj.cfg = config or {}
            edition.enable_fixture_push(obj, "qq_official")
            obj.subs = types.SimpleNamespace(for_umo=lambda _u: [])
            await obj.groups.set_switch(event.unified_msg_origin, "推送", False)
            if edition.MODERN:
                await obj.groups.set_switch(event.unified_msg_origin, "聊天", False)
            before_bytes = (case_dir / "groups.json").read_bytes()
            before_raw = copy.deepcopy(event.message_obj.raw_message.raw_data)
            before_role = event.role
            reply = await obj._handle_admin(event, ".开启 推送")
            switch = "推送"
            if edition.MODERN:
                check(
                    f"QQ 官方权限：{label} 仍不能开启主动发送",
                    reply is not None
                    and ("仅支持被动回复" in (reply.raw_text or "")) == allowed
                    and (case_dir / "groups.json").read_bytes() == before_bytes,
                )
                switch = "聊天"
                reply = await obj._handle_admin(event, ".开启 聊天")
            opened = reply is not None and f"{switch}功能已开启" in (reply.raw_text or "")
            push = obj.groups.get(event.unified_msg_origin)["quiet" if edition.MODERN else "push"]
            unchanged = (case_dir / "groups.json").read_bytes() == before_bytes
            check(
                f"QQ 官方权限：{label}",
                (opened and push is True)
                if allowed
                else (reply is not None and not opened and push is False and unchanged),
                repr(reply),
            )
            check(
                f"QQ 官方权限：{label}不提升事件全局角色或改原始事件",
                event.role == before_role and event.message_obj.raw_message.raw_data == before_raw,
            )
            return obj

        for role in ("admin", "owner"):
            event = _QQOfficialGroupEvent()
            event.message_obj.raw_message.raw_data["author"]["member_role"] = role
            await run_case(f"当前群当前发送者 {role} 可操作会话开关", event, True)

        for role in ("member", None, "", "administrator", "ADMIN", " owner ", 1, True, ["owner"]):
            event = _QQOfficialGroupEvent()
            event.message_obj.raw_message.raw_data["author"]["member_role"] = role
            await run_case(f"角色 {role!r} 不授权", event, False)

        event = _QQOfficialGroupEvent()
        del event.message_obj.raw_message.raw_data["author"]["member_role"]
        await run_case("缺少角色不授权", event, False)

        for field in ("group_openid", "member_openid"):
            event = _QQOfficialGroupEvent()
            data = event.message_obj.raw_message.raw_data
            del (data if field == "group_openid" else data["author"])[field]
            await run_case(f"缺少 {field} 不授权", event, False)

        for field in ("group_openid", "member_openid"):
            event = _QQOfficialGroupEvent()
            data = event.message_obj.raw_message.raw_data
            (data if field == "group_openid" else data["author"])[field] = "other_scope"
            await run_case(f"{field} 不匹配当前事件不授权", event, False)

        for raw_data in (None, [], "invalid", {"group_openid": "test_group_a", "author": []}):
            await run_case(
                f"原始载荷 {raw_data!r} 非法不授权",
                _QQOfficialGroupEvent(raw_data=raw_data),
                False,
            )

        for platform in ("aiocqhttp", "discord", ""):
            await run_case(
                f"平台 {platform!r} 不借用 QQ 原始角色授权",
                _QQOfficialGroupEvent(platform=platform),
                False,
            )

        for kwargs in ({"group_id": ""}, {"sender_id": ""}):
            await run_case(
                f"事件身份 {kwargs!r} 为空不授权", _QQOfficialGroupEvent(**kwargs), False
            )

        original = _QQOfficialGroupEvent().message_obj.raw_message.raw_data
        for kwargs in ({"group_id": "test_group_b"}, {"sender_id": "test_member_b"}):
            await run_case(
                f"原事件跨群或跨用户重放 {kwargs!r} 不授权",
                _QQOfficialGroupEvent(raw_data=copy.deepcopy(original), **kwargs),
                False,
            )

        event = _QQOfficialGroupEvent()
        data = event.message_obj.raw_message.raw_data
        data["author"]["member_role"] = "member"
        data["message_reference"] = {"message": copy.deepcopy(original)}
        data["message_reference"]["message"]["author"]["member_role"] = "owner"
        await run_case("引用消息中的 owner 不能授权当前普通成员", event, False)

        event = _QQOfficialGroupEvent()
        obj = await run_case("撤权前 admin 可操作", event, True)
        event = _QQOfficialGroupEvent()
        event.message_obj.raw_message.raw_data["author"]["member_role"] = "member"
        switch = "聊天" if edition.MODERN else "推送"
        reply = await obj._handle_admin(event, f".关闭 {switch}")
        check(
            "QQ 官方权限：角色撤销后的下一条管理指令立即拒绝，不缓存旧权限",
            reply is not None
            and f"{switch}功能已关闭" not in (reply.raw_text or "")
            and obj.groups.get(event.unified_msg_origin)["quiet" if edition.MODERN else "push"]
            is True
            and event.role == "member",
            repr(reply),
        )

        for kwargs in ({"sender_id": "test_member_b"}, {"group_id": "test_group_b"}):
            event = _QQOfficialGroupEvent(**kwargs)
            event.message_obj.raw_message.raw_data["author"]["member_role"] = "member"
            before = copy.deepcopy(obj.groups.get(event.unified_msg_origin))
            reply = await obj._handle_admin(event, ".开启 推送")
            check(
                f"QQ 官方权限：同一插件实例不将旧管理员权限借给 {kwargs!r}",
                reply is not None
                and "推送功能已开启" not in (reply.raw_text or "")
                and obj.groups.get(event.unified_msg_origin) == before
                and event.role == "member",
                repr(reply),
            )

        event = _QQOfficialGroupEvent(raw_data=None)
        event._astrbot_admin = True
        await run_case("既有 AstrBot 超管在无群角色时仍可操作", event, True)
        event = _QQOfficialGroupEvent(raw_data=None)
        await run_case(
            "既有插件 super_admins 仍精确匹配 sender_id",
            event,
            True,
            config={"super_admins": [event.get_sender_id()]},
        )
        await run_case(
            "插件 super_admins 不匹配 sender_id 时仍拒绝",
            _QQOfficialGroupEvent(raw_data=None),
            False,
            config={"super_admins": ["test_other_member"]},
        )


async def group_policy_checks() -> None:
    class Event:
        def __init__(self, text, group="one", admin=True):
            self.message_str = text
            self.unified_msg_origin = f"test:GroupMessage:{group}"
            self.group = group
            self.role = "admin" if admin else "member"
            self.stopped = False

        def get_group_id(self):
            return self.group

        def stop_event(self):
            self.stopped = True

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "groups.json"
        obj = edition.enable_fixture_push(object.__new__(plugin.WarframeSDJK))
        obj.cfg = {}
        obj.groups = GroupStore(path)

        async def route(parsed, event, platform):
            return plugin.Reply(raw_text=f"route:{parsed.command} {parsed.content_str}".strip())

        async def results(event, reply, parsed):
            yield reply.raw_text

        obj._routes = {key: route for key in ("wr", "farm", "help", "status")}
        obj._build_results = results

        async def send(text, group="one", admin=True):
            return [v async for v in obj.on_message(Event(text, group, admin))]

        def isolated_event(text, sender, admin):
            event = Event(text, "squad", admin)
            event.get_platform_id = lambda: "test"
            event.get_sender_id = lambda: sender
            event.unified_msg_origin = f"test:GroupMessage:{sender}_squad"
            event.message_obj = types.SimpleNamespace(session_id="squad")
            return event

        admin_event = isolated_event(".禁用 wr", "admin", True)
        member_event = isolated_event("wr 绝路", "member", False)
        _ = [v async for v in obj.on_message(admin_event)]
        check(
            "隔离群的禁用策略对同群其他成员生效",
            not [v async for v in obj.on_message(member_event)],
        )
        await send(".禁用 wr", admin=False)
        check("普通成员不能修改禁用列表", await send("wr 绝路") == ["route:wr 绝路"])
        await send(".禁用 wr")
        check("群禁用屏蔽带参命令", await send("wr 绝路") == [])
        check("仅发送禁用指令词会提示", await send("wr") == ["本群已关闭该指令"])
        check("禁用仅影响当前群", await send("wr 绝路", "two") == ["route:wr 绝路"])
        await send(".禁用 帮助 状态")
        check(
            "帮助和状态不可禁用",
            await send("帮助") == ["route:help"] and await send("状态") == ["route:status"],
        )
        await send(".启用 wr")
        check("重新启用后恢复", await send("wr 绝路") == ["route:wr 绝路"])

        check("禁止覆盖英文全局别名", "冲突" in (await send(".别名 添加 farm 刷"))[0])
        await send(".别名 添加 刷取路线 farm")
        obj.groups = GroupStore(path)
        check("群别名持久化并路由", await send("刷取路线 Wisp Prime") == ["route:farm Wisp Prime"])
        check(
            "别名不会串群或误触发句中词",
            await send("刷取路线 Wisp Prime", "two") == []
            and await send("今天 刷取路线 什么") == [],
        )
        await send(".别名 删除 刷取路线")
        check("删除别名后停止路由", await send("刷取路线 Wisp Prime") == [])

        check(
            "管理指令的语言与文字后缀不占用参数",
            await send(".禁用 wr -w -en") == ["Disabled: wr"]
            and await send("wr") == ["本群已关闭该指令"],
        )
        await send(".启用 wr -w")
        check(
            "缺失的语言包先提示安装",
            await send(".禁用 wr -tc") == [plugin.i18n.install_guide("tc")]
            and await send("wr") == ["route:wr"],
        )
        check("未识别的点号指令放行", await send(".unknown wr -tc") == [])
        for command in (".禁用 wr", ".别名 添加 查卡 wr", ".早报 开启"):
            check(
                f"私聊不能修改群设置 {command}",
                await send(command, group="") == [plugin.i18n.format_ui("admin.group_only")],
            )

        umo = Event("").unified_msg_origin
        before = obj.groups.get(umo)
        for command in (".平台 ps extra", ".开启 推送 extra", ".语言 en extra"):
            reply = await send(command)
            check(f"多余参数不写群配置 {command}", bool(reply) and obj.groups.get(umo) == before)
        with (
            plugin.i18n.use_lang("en"),
            patch.object(obj.groups, "_write_atomic", side_effect=OSError()),
        ):
            for command in (".平台 ps", ".语言 en", ".开启 推送", ".禁用 wr", ".别名 添加 查卡 wr"):
                reply = await send(command + " -en")
                check(
                    f"写盘失败返回本地化提示 {command}",
                    reply == [plugin.i18n.format_ui("admin.save_failed")]
                    and obj.groups.get(umo) == before,
                )
            direct = await obj._handle_admin(Event(""), ".禁用 wr")
            check(
                "直接管理入口返回相同写盘错误",
                direct.raw_text == plugin.i18n.format_ui("admin.save_failed"),
            )
        check("写盘失败后群设置仍可重载", GroupStore(path).get(umo) == before)

        member = Event("", admin=False)
        member.get_sender_id = lambda: "7"
        for malformed in ("17", {"7": True}, ["17"]):
            obj.cfg["super_admins"] = malformed
            check(f"超管名单须整项匹配 {malformed!r}", not obj._is_admin(member))
        obj.cfg["super_admins"] = [7]
        check("数字超管 ID 整项匹配", obj._is_admin(member))


async def digest_checks() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "groups.json"
        obj = edition.enable_fixture_push(object.__new__(plugin.WarframeSDJK))
        obj.cfg = {"default_language": "en", "display_timezone": "UTC+10:00"}
        obj.groups = GroupStore(path)
        obj.render_mode = "text"
        umo = "test:GroupMessage:one"
        sender = AsyncMock(return_value=True)
        obj.context.send_message = sender
        obj.client = types.SimpleNamespace(
            sortie=AsyncMock(return_value={"boss": "Vay Hek", "expiry": "2026-11-11T17:00:00Z"}),
            archon_hunt=AsyncMock(side_effect=plugin.WarframeAPIError("offline")),
            nightwave=AsyncMock(return_value={"season": 1, "expiry": "2026-11-12T00:00:00Z"}),
            void_trader=AsyncMock(return_value={"active": True, "location": "Relay"}),
            daily_deals=AsyncMock(
                return_value=[
                    {"item": "Deal A", "expiry": "2026-11-11T17:00:00"},
                    {"item": "Deal B", "expiry": {"invalid": 1}},
                ]
            ),
            events=AsyncMock(
                return_value=[{"name": "Live event", "expiry": "2026-11-11T12:00:00Z"}]
            ),
        )
        denied = await obj._digest_command(umo, ["on"])
        check(
            "早报开启前要求群推送",
            "Enable group push" in denied.raw_text or "开启 推送" in denied.raw_text,
        )
        await obj.groups.set_switch(umo, "push", True)
        await obj._digest_command(umo, ["on"])
        now = datetime(2026, 11, 11, tzinfo=timezone.utc).timestamp()  # 北京时间 08:00
        await obj._daily_digest_tick(now - 1)
        check("早报未到点不取数", obj.client.sortie.await_count == 0 and sender.await_count == 0)
        await obj._daily_digest_tick(now)
        obj.groups = GroupStore(path)
        await obj._daily_digest_tick(now + 60)
        check(
            "早报到点发一次，重载后不重复",
            sender.await_count == 1 and obj.groups.get(umo)["digest"]["last"] == "2026-11-11",
        )
        await obj._digest_command(umo, ["off"])
        await obj._digest_command(umo, ["on"])
        await obj._daily_digest_tick(now + 120)
        check("同日关闭后开启不重复发", sender.await_count == 1)
        await obj._daily_digest_tick(now + 86400 + 3600)
        check("早报重启补发窗口两小时内", sender.await_count == 2)
        await obj._daily_digest_tick(now + 2 * 86400 + 7200)
        check("早报超过补发窗口不发", sender.await_count == 2)
        await obj.groups.set_switch(umo, "push", False)
        await obj._daily_digest_tick(now + 3 * 86400)
        check("关闭群推送后早报暂停", sender.await_count == 2)
        await obj.groups.set_switch(umo, "push", True)
        sender.return_value = False
        await obj._daily_digest_tick(now + 3 * 86400)
        sender.return_value = True
        await obj._daily_digest_tick(now + 3 * 86400 + 60)
        check("明确未发送可在窗口内重试", sender.await_count == 4)
        first_body = sender.await_args_list[0].args[1].text
        check(
            "早报单项失败仍成卡，按群语言列活动到期",
            "Live event　12h left" in first_body
            and "11-11 22:00 UTC+10:00" not in first_body
            and "Unavailable this time: Archon Hunt" in first_body,
            first_body,
        )

        check(
            "特惠到期字段异常时早报仍发送两件商品及其他栏目",
            all(text in first_body for text in ("Deal A", "Deal B", "Vay Hek", "Live event")),
        )
        with (
            patch.object(
                obj.client, "nightwave", AsyncMock(return_value={"activeChallenges": [None]})
            ),
            patch.object(plugin.fmt.logger, "warning") as warning,
            plugin.i18n.use_lang("en"),
        ):
            _, partial = await obj._build_digest_card("pc", "2026-11-11", now, "text")
        check(
            "单栏目格式错误有日志和缺项注脚，保留特惠与活动到期",
            "Unavailable this time: Archon Hunt / Nightwave" in partial
            and "Deal A" in partial
            and "Live event" in partial
            and any("Nightwave" in call.args for call in warning.call_args_list),
            partial,
        )

        class DigestChain:
            def __init__(self):
                self.chain = []
                self.text = ""

            def message(self, text):
                self.text = text
                return self

            def use_markdown(self, enabled):
                self.markdown = enabled

        obj.groups = GroupStore(Path(folder) / "digest-platforms.json")
        obj.render_mode = "image"
        obj._render_card = AsyncMock(return_value="digest.png")
        cleaned = []
        obj._schedule_card_cleanup = cleaned.append
        obj.context.get_platform_inst = lambda pid: types.SimpleNamespace(
            meta=lambda: types.SimpleNamespace(name=pid)
        )
        sender.reset_mock()
        for chat in ("slack:GroupMessage:one", "discord:GroupMessage:one"):
            await obj.groups.set_switch(chat, "push", True)
            await obj._digest_command(chat, ["on"])
        with (
            patch.object(plugin, "MessageChain", DigestChain),
            patch.object(
                plugin,
                "Image",
                types.SimpleNamespace(fromFileSystem=lambda value: ("image", value)),
            ),
        ):
            await obj._daily_digest_tick(now)
            sent = {call.args[0]: call.args[1] for call in sender.await_args_list}
            slack = sent.get("slack:GroupMessage:one")
            discord = sent.get("discord:GroupMessage:one")
            check(
                "混合群早报按平台发送，Slack 文字和 Discord 图片各一份",
                sender.await_count == 2
                and slack is not None
                and slack.text
                and not slack.chain
                and discord is not None
                and discord.chain == [("image", "digest.png")],
            )
            check(
                "混合群只绘制一张图片并安排清理",
                obj._render_card.await_count == 1 and cleaned == ["digest.png"],
            )
            await obj.groups.set_switch("discord:GroupMessage:one", "push", False)
            await obj._daily_digest_tick(now + 86400)
            check(
                "只有默认文字平台时早报跳过图片渲染",
                sender.await_count == 3
                and sender.await_args.args[1].text
                and obj._render_card.await_count == 1,
            )


async def digest_permission_checks() -> None:
    """用真实群存档验证早报的取数、认领、投递和撤销边界。"""
    with tempfile.TemporaryDirectory() as folder:
        obj = edition.enable_fixture_push(object.__new__(plugin.WarframeSDJK))
        obj.cfg = {"digest_timezone": "Asia/Shanghai"}
        obj.groups = GroupStore(Path(folder) / "groups.json")
        obj.render_mode = "text"
        scope = "fixture:GroupMessage:group"
        target = scope + ":topic"
        sender = AsyncMock(return_value=True)
        obj.context.send_message = sender
        now = datetime(2026, 12, 28, tzinfo=timezone.utc).timestamp()
        await obj.groups.set_switch(scope, "push", True)
        # 先前已开启的早报，投递目标和策略作用域不同。
        await obj._digest_command(scope, ["on"], origin=target)
        original = obj.groups.get(scope)["digest"]
        obj._build_digest_card = AsyncMock(return_value=(None, "sample"))
        blocked = {target}

        def policy(host, address):
            return "push.replies_only" if address in blocked else None

        with patch.object(plugin.BUNDLE, "push_restriction", side_effect=policy):
            await obj._daily_digest_tick(now)
            check(
                "按实际早报投递地址检查权限，拒绝时不取数", obj._build_digest_card.await_count == 0
            )
            reply = await obj._digest_command(scope, ["on", "07:30"], origin=target)
            check(
                "不可投递时不覆盖旧计划",
                bool(reply.raw_text) and obj.groups.get(scope)["digest"] == original,
            )

            async def withdraw_during_build(*_args):
                blocked.add(target)
                return None, "sample"

            blocked.clear()
            obj._build_digest_card.side_effect = withdraw_during_build
            await obj._daily_digest_tick(now)
            check("成卡时停用不认领日期", obj.groups.get(scope)["digest"] == original)
            obj._build_digest_card.side_effect = None
            edit = obj.groups.edit_option

            for mode in ("disable", "cancel"):
                blocked.clear()

                async def after_claim(umo, key, apply, outcome=mode):
                    result = await edit(umo, key, apply)
                    if isinstance(result, dict) and result.get("last") == "2026-12-28":
                        if outcome == "cancel":
                            raise asyncio.CancelledError()
                        blocked.add(target)
                    return result

                with patch.object(obj.groups, "edit_option", side_effect=after_claim):
                    try:
                        await obj._daily_digest_tick(now)
                    except asyncio.CancelledError:
                        assert mode == "cancel"
                    else:
                        assert mode == "disable"
                check(
                    "认领后未交给平台仍可重试 " + mode,
                    sender.await_count == 0
                    and GroupStore(obj.groups.path).get(scope)["digest"] == original,
                )
            sender.return_value = False
            await obj._daily_digest_tick(now)
            check("平台明确拒绝时归还早报日期", obj.groups.get(scope)["digest"] == original)
            sender.return_value = True
            sender.side_effect = TimeoutError("late")
            await obj._daily_digest_tick(now + 10)
            await obj._daily_digest_tick(now + 20)
            check("早报回执未知时不重复投递", sender.await_count == 2)
            sender.side_effect = None
            await obj._daily_digest_tick(now + 86400)
            check(
                "下一日按原始地址正常送达",
                sender.await_count == 3 and sender.await_args.args[0] == target,
            )
            blocked.add(target)
            await obj._digest_command(scope, ["off"], origin=target)
            check("仅被动通道仍能取消原有早报", obj.groups.get(scope)["digest"]["time"] is None)


async def group_store_failure_checks() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "groups.json"
        umo = "test:GroupMessage:one"
        original = {
            umo: {
                "platform": "pc",
                "lang": "zh",
                "push": False,
                "推送": False,
                "push_pause": {"reason": "fixture"},
                "legacy_null": None,
            }
        }
        path.write_text(json.dumps(original), encoding="utf-8")
        for label, method, args in (
            ("语言", "set_lang", ("en",)),
            ("平台", "set_platform", ("ps",)),
            ("推送开关", "set_switch", ("push", True)),
            ("清除暂停", "set_pause", (None,)),
            ("旧空值", "edit_option", ("legacy_null", lambda old: True)),
        ):
            store = GroupStore(path)
            raised = False
            with patch.object(store, "_write_atomic", side_effect=OSError("fixture")):
                try:
                    await getattr(store, method)(umo, *args)
                except OSError:
                    raised = True
            check(
                f"群配置 {label} 写盘失败保持内存和存档一致",
                raised and store.all() == original and json.loads(path.read_text()) == original,
            )
        store = GroupStore(path)
        writer = store._write_atomic
        writes = 0

        def fail_first(snapshot):
            nonlocal writes
            writes += 1
            if writes == 1:
                raise OSError("fixture")
            writer(snapshot)

        with patch.object(store, "_write_atomic", side_effect=fail_first):
            results = await asyncio.gather(
                store.set_lang(umo, "en"),
                store.set_switch(umo, "push", True),
                return_exceptions=True,
            )
        expected = {umo: {**original[umo], "push": True}}
        expected[umo].pop("推送")
        expected[umo].pop("push_pause")
        check(
            "并发群设置保留失败项原值，成功项落盘并解除暂停",
            isinstance(results[0], OSError)
            and results[1] is None
            and store.all() == expected
            and json.loads(path.read_text()) == expected,
        )
        for record in ({}, {umo: "legacy"}):
            before = {"other": {"push": True}, **record}
            path.write_text(json.dumps(before), encoding="utf-8")
            store = GroupStore(path)
            with patch.object(store, "_write_atomic", side_effect=OSError("fixture")):
                try:
                    await store.set_lang(umo, "en")
                except OSError:
                    pass
            unchanged = store.all() == before and json.loads(path.read_text()) == before
            await store.set_lang(umo, "en")
            check(
                f"群记录 {record!r} 写失败可恢复，成功设置仅修复当前群",
                unchanged
                and store.lang(umo) == "en"
                and store.all()["other"] == before["other"]
                and GroupStore(path).lang(umo) == "en",
            )


async def group_store_cancelled_write_checks() -> None:
    from threading import Event

    loop = asyncio.get_running_loop()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "groups.json"
        umo = "group://write"
        store = GroupStore(path)
        await store.set_switch(umo, "push", False)
        writer = store._write_atomic
        before = path.read_bytes()
        for fail in (True, False):
            started, release = asyncio.Event(), Event()

            def blocked_write(snapshot):
                loop.call_soon_threadsafe(started.set)
                if not release.wait(5):
                    raise AssertionError("测试未解除写盘阻塞")
                if fail:
                    raise OSError("写盘失败")
                writer(snapshot)

            with patch.object(store, "_write_atomic", side_effect=blocked_write):
                task = asyncio.create_task(store.set_switch(umo, "push", True))
                try:
                    await asyncio.wait_for(started.wait(), timeout=5)
                    task.cancel()
                    await asyncio.sleep(0)
                    check(
                        "取消中的原子写盘尚未完成，读者仍见旧值",
                        not task.done()
                        and not store.get(umo)["push"]
                        and path.read_bytes() == before,
                    )
                finally:
                    release.set()
                result = (await asyncio.gather(task, return_exceptions=True))[0]
            if fail:
                check(
                    "取消叠加写盘失败时传播线程异常并保留原快照",
                    isinstance(result, OSError)
                    and not store.get(umo)["push"]
                    and path.read_bytes() == before,
                )
                with patch.object(store, "_write_atomic", wraps=writer) as retry:
                    await store.set_switch(umo, "push", True)
                check(
                    "失败后再次提交同值确实落盘",
                    retry.call_count == 1
                    and store.get(umo)["push"]
                    and GroupStore(path).get(umo)["push"],
                )
                await store.set_switch(umo, "push", False)
            else:
                check(
                    "取消期间写盘成功时发布新快照并向调用者传播取消",
                    isinstance(result, asyncio.CancelledError)
                    and store.get(umo)["push"]
                    and GroupStore(path).get(umo)["push"],
                )


async def command_stats_checks() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "command_stats.json"
        now = datetime(2026, 11, 11, 8, tzinfo=timezone.utc).timestamp()
        with patch("core.store.time.time", return_value=now):
            stats = CommandStats(path, {"wr", "farm"})
            for outcome, ms in (
                ("success", 20),
                ("api_error", 95),
                ("error", 1200),
                ("no_reply", 6),
            ):
                stats.record("wr", outcome, ms)
            stats.record("test_group_secret", "success", 10)
            await stats.flush(force=True)
            loaded = CommandStats(path, {"wr", "farm"})
            rows = loaded.summary(7)
            check(
                "统计按指令聚合并重载，延迟分桶",
                [{**row, "p95_ms": round(row["p95_ms"], 3)} for row in rows]
                == [
                    {
                        "command": "wr",
                        "count": 4,
                        "success": 1,
                        "error": 1,
                        "api_error": 1,
                        "no_reply": 1,
                        "avg_ms": 330.25,
                        "p50_ms": 20.0,
                        "p95_ms": 1175.0,
                    }
                ],
            )
            check("统计不写入未知指令或会话标识", "test_group_secret" not in path.read_text())
        legacy_path = Path(folder) / "legacy_stats.json"
        legacy_path.write_text(
            json.dumps({"2026-11-10": {"wr": {"counts": [2, 0, 0, 0], "hist": [0] * 17 + [2]}}})
        )
        with patch("core.store.time.time", return_value=now):
            legacy = CommandStats(legacy_path, {"wr"})
            old = legacy.summary(7)[0]
            check(
                "旧 18 桶保留计数、可估算分位数，平均留空",
                old["count"] == 2 and old["p50_ms"] == 4000 and old["avg_ms"] is None,
            )
            legacy.record("wr", "success", 12500.25)
            check("新桶准确累计耗时", legacy.summary(1)[0]["avg_ms"] == 12500.25)
            await legacy.flush(force=True)
            mixed = CommandStats(legacy_path, {"wr"})
            check(
                "旧桶迁移落盘后仍可与新桶汇总，混合期间平均留空",
                mixed.summary(7)[0]["count"] == 3 and mixed.summary(7)[0]["avg_ms"] is None,
            )
            check(
                "10–30 秒桶内单样本分位数取中点",
                mixed.summary(1)[0]["p95_ms"] == 20000,
            )
        with patch("core.store.time.time", return_value=now + 86400):
            mixed.record("wr", "success", 2000.5)
            check("多日汇总按样本计算平均", mixed.summary(2)[0]["avg_ms"] == 7250.375)
        with patch("core.store.time.time", return_value=now + 30 * 86400):
            check("统计按 30 日留存清除旧桶", CommandStats(path, {"wr", "farm"}).summary(30) == [])
        for force, at in ((False, 3601), (True, 30)):
            retry_path = Path(folder) / f"stats-retry-{force}.json"
            with patch("core.store.time.monotonic", return_value=0):
                stats = CommandStats(retry_path, {"wr"})
                stats.record("wr", "success", 20)
            with (
                patch("core.store.time.monotonic", return_value=at),
                patch.object(stats, "_write_atomic", side_effect=OSError("fixture")),
            ):
                await stats.flush(force=force)
            with patch("core.store.time.monotonic", return_value=at + 45):
                await stats.flush()
            check(
                f"统计临时落盘失败在下一轮重试 force={force}",
                retry_path.exists()
                and CommandStats(retry_path, {"wr"}).summary(7)[0]["count"] == 1,
            )


async def s2_default_platform_names():
    from core import i18n

    with tempfile.TemporaryDirectory() as folder, i18n.use_lang("en"):
        host = _make_plugin(Path(folder))
        event = _AdminEvent()
        for code, name in (
            ("pc", "PC"),
            ("ps", "PlayStation"),
            ("xb", "Xbox"),
            ("sw", "Nintendo Switch"),
        ):
            updated = await host._handle_admin(event, f".defaultplatform {code}")
            current = await host._handle_admin(event, ".defaultplatform")
            assert host.groups.platform(event.unified_msg_origin) == code
            check(
                f"S2 默认平台英文 {code}",
                name in updated.raw_text
                and name in current.raw_text
                and not any(
                    "\u3400" <= ch <= "\u9fff" for ch in updated.raw_text + current.raw_text
                ),
            )
        menu = await host._handle_admin(event, ".menu")
        check(
            "S2 英文管理菜单命令及说明",
            "Void fissures" in menu.raw_text
            and not any("\u3400" <= ch <= "\u9fff" for ch in menu.raw_text),
        )
        install = await host._handle_admin(event, ".language tc")
        check(
            "S2 英文管理命令语言包安装提示",
            "Traditional Chinese (install language pack)" in install.raw_text
            and "admin panel" in install.raw_text
            and not any("\u3400" <= ch <= "\u9fff" for ch in install.raw_text),
            repr(install.raw_text),
        )
    with tempfile.TemporaryDirectory() as folder, i18n.use_lang("zh"):
        current = await _make_plugin(Path(folder))._handle_admin(_AdminEvent(), ".默认平台")
        check("S2 默认平台简中沿用国际服", current.raw_text == "当前默认平台：国际服")


if __name__ == "__main__":
    asyncio.run(main())
    asyncio.run(s2_default_platform_names())
    asyncio.run(terminate_checks())
    asyncio.run(dot_status_dispatch_checks())
    asyncio.run(legacy_switch_precedence_checks())
    asyncio.run(qq_official_group_admin_checks())
    asyncio.run(group_policy_checks())
    asyncio.run(digest_checks())
    asyncio.run(digest_permission_checks())
    asyncio.run(group_store_failure_checks())
    asyncio.run(group_store_cancelled_write_checks())
    asyncio.run(command_stats_checks())
    print()
    if FAILED:
        print(f"共 {len(FAILED)} 项失败：{FAILED}")
        sys.exit(1)
    print("管理指令回归测试全部通过 ✔")
