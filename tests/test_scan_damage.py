# -*- coding: utf-8 -*-
"""识卡快照、指令参数与独立引擎回放回归。内嵌视觉和引擎回执，无需联网。"""

from __future__ import annotations

import asyncio
import base64
import copy
import io
import re
import sys
import time
import types
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from core import damage_calc as dc  # noqa: E402
from core import damage_engine as de  # noqa: E402
from core import loadout_ocr as lo  # noqa: E402
from core import pips  # noqa: E402
from core.commands.scan import ScanCommands  # noqa: E402
from core.commands.vision import VisionCommands  # noqa: E402
from core.i18n import use_lang  # noqa: E402
from core.parser import parse  # noqa: E402

FAILED: list[str] = []
FIXTURE_ENGINE_URL = "https://engine.example.test"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else f"  —— {detail}"))
    if not cond:
        FAILED.append(name)


def _scan_cache(weapon: str, mods: list[dict]) -> tuple[dict, dict]:
    """参数/复算用手工配卡快照，不证明截图布局完整。"""
    an = lo.analyze({"weapon": weapon, "mods": mods, "panel": {}})
    assert an["ok"], an.get("errors")
    return an["weapon"], lo.to_damage_spec({k: v for k, v in an.items() if k != "quality"})


async def _fixture_replay(_host, _endpoint, weapon, spec, _overrides):
    return [f"{dc._zh_or_name(weapon)} {spec['level']}级"]


async def _fixture_health(_endpoint):
    return {"ok": True, "schemaVersion": 3, **de.LEGACY_PORTABLE_IDENTITY.fields()}


def _run(weapon: dict, cached: dict, text: str):
    host = types.SimpleNamespace(
        cfg={"damage_engine_url": FIXTURE_ENGINE_URL},
        _last_scan={("umo", "u1"): (time.time(), weapon, cached)},
        _safe_sender=lambda _e: "u1",
    )
    event = types.SimpleNamespace(unified_msg_origin="umo")
    parsed = parse(text)
    assert parsed.command == "scandamage", parsed.command
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        reply = asyncio.run(ScanCommands._h_scan_damage(host, parsed, event, "pc"))
    return reply.lines, replay.await_args.args[3]


async def _check_experimental_help():
    host = types.SimpleNamespace(
        cfg={"damage_engine_url": FIXTURE_ENGINE_URL},
        _event_has_image=lambda _: False,
        _safe_sender=lambda _: "u1",
    )
    event = types.SimpleNamespace(unified_msg_origin="umo")
    for language, terms in (
        ("zh", ("实验功能", "默认关闭")),
        ("en", ("experimental", "off by default")),
    ):
        with use_lang(language):
            scan = await ScanCommands._h_scan(host, parse("识卡"), event, None)
            damage = await ScanCommands._h_scan_damage(host, parse("识卡伤害"), event, None)
        for reply in (scan, damage):
            check(
                f"{language} {reply.title} 用法标注实验阶段和默认关闭",
                any(all(term in line for term in terms) for line in reply.lines),
            )


asyncio.run(_check_experimental_help())


print("识卡伤害将手填工况传给独立引擎")
_w_mel, _c_mel = _scan_cache("迦伦提恩", [{"name": "压迫点", "drain": "9", "color": "白"}])
_lines, _spec = _run(_w_mel, _c_mel, "识卡伤害 对 重机枪手 150级 爆头 重击")
check(
    "完整解析敌人、等级、爆头、重击，保留截图配卡",
    (
        _spec["level"] == 150
        and _spec["enemy"]["name"] == "Heavy Gunner"
        and _spec["headshot"]
        and _spec["heavy"]
        and _spec["mods"] == _c_mel["mods"]
        and not _spec["unknown"]
    ),
    str(_spec),
)
_, _plain = _run(_w_mel, _c_mel, "识卡伤害")
check(
    "默认 170 级钢路百夫长去超宏无盾",
    (
        _plain["level"] == 170
        and _plain["enemy"]["name"] == "Thrax Centurion"
        and _plain["steel_path"]
        and _plain["overguard_mode"] == "off"
        and _plain["shield_mode"] is None
    ),
    str(_plain),
)

_cached_rank, _ = dc.parse_args(["百夫长9999", "有盾", "普通"])
_cached_rank["combat_options"]["distance"] = 10.0
_before_rank = copy.deepcopy(_cached_rank)
_, _reset = _run(_w_mel, _cached_rank, "识卡伤害 标准靶 有超宏")
check(
    "预设覆盖缓存，单项开关继续覆盖且缓存不变",
    (
        _reset["level"] == 170
        and _reset["steel_path"]
        and not _reset["headshot"]
        and _reset["overguard_mode"] == "on"
        and _reset["shield_mode"] == "off"
        and _cached_rank == _before_rank
    ),
    str(_reset),
)
_, _changed = _run(_w_mel, _cached_rank, "识卡伤害 C系 去超宏 无盾")
check(
    "显式派系清除缓存的具名敌人",
    (
        _changed["faction"] == "Corpus"
        and _changed["enemy"] is None
        and _changed["overguard_mode"] == _changed["shield_mode"] == "off"
    ),
    str(_changed),
)

_w_gun, _c_gun = _scan_cache("雷克斯", [{"name": "黄蜂蛰刺", "drain": "14", "color": "白"}])
_snap = copy.deepcopy(_c_gun)
_l1, _s1 = _run(_w_gun, _c_gun, "识卡伤害 150级")
_l2, _s2 = _run(_w_gun, _c_gun, "识卡伤害 150级")
check("连续复算的工况与显示一致，识卡缓存未改动", _l1 == _l2 and _s1 == _s2 and _c_gun == _snap)

# ④ 识卡「认不全」回显（2026-10-10 L3）：只回显白名单结构化字段并截断，
#    视觉输出里被图中文字注入的其它字段/换行不得原样进群
print("④ 识卡回显：白名单 + 截断")
_echo = ScanCommands._ocr_echo(
    {
        "weapon": "绝路 [30]\n@全体成员 " + "注" * 80,
        "capacity": "60/70",
        "mods": [{"name": "膛线", "drain": 12, "color": "绿", "polarity": "V"}] * 20,
        "panel": {"total": ["注入文本panel", "x"]},
        "evil": "注入文本evil",
    }
)
check("回显不含非白名单字段", "注入文本" not in _echo, _echo)
check("回显不含换行", "\n" not in _echo, _echo)
check("回显总长 ≤ 301", len(_echo) <= 301, str(len(_echo)))
check("回显含武器与 MOD 摘要", "绝路" in _echo and "膛线(12绿)" in _echo, _echo)


class _ScanHost(ScanCommands, VisionCommands):
    """仅桩视觉输入与平台能力；识卡、参数解析、计算、格式化走真实入口。"""

    def __init__(self, mode="auto", buttons=True):
        self.cfg = {
            "scan_detail_mode": mode,
            "scan_cooldown": 0,
            "disabled_commands": [],
            "damage_engine_url": FIXTURE_ENGINE_URL,
        }
        self.buttons = buttons
        self._ocr_busy = set()
        self._ocr_last = {}
        self.verified_layout_fixture = False
        self.ocr = {
            "weapon": "雷克斯",
            "mods": [{"name": "黄蜂蛰刺", "drain": "14", "color": "白"}],
            "panel": {},
        }

    @staticmethod
    def _safe_sender(event):
        return event.sender

    @staticmethod
    def _event_has_image(event):
        return True

    @staticmethod
    async def _image_data_urls(event):
        return ["离线识别产物"]

    async def _extract_loadout_validated(self, _image):
        return copy.deepcopy(self.ocr)

    def _can_send_actions(self, event):
        if isinstance(self.buttons, Exception):
            raise self.buttons
        return self.buttons


class _BusinessScanHost(_ScanHost):
    """只用于缓存/按钮业务隔离的已许可快照桩；不是布局检测证据。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.verified_layout_fixture = True


def _business_snapshot(an):
    # 测试边界：保留质量失败，显式许可字段自洽快照进入缓存业务。
    # 不修改 layout_complete，不宣称 analyze 已能证明截图完整。
    an["quality"]["calculation_allowed"] = an["quality"]["snapshot_safe"]
    an["quality"]["layout_reasons"] = []
    return an


def _event(sender="u1", umo="qq_official:GroupMessage:group"):
    return types.SimpleNamespace(sender=sender, unified_msg_origin=umo)


async def _scan(host, event=None):
    if not host.verified_layout_fixture:
        return await host._h_scan(parse("识卡"), event or _event(), "pc")
    analyze = lo.analyze

    def permitted_business_snapshot(*args, **kwargs):
        return _business_snapshot(analyze(*args, **kwargs))

    with patch.object(lo, "analyze", side_effect=permitted_business_snapshot):
        return await host._h_scan(parse("识卡"), event or _event(), "pc")


async def _damage(host, text="识卡伤害", event=None, *, platform="pc"):
    parsed = parse(text)
    assert parsed.command == "scandamage", parsed.command
    return await host._h_scan_damage(parsed, event or _event(), platform)


def _denied(reply):
    return any(line.startswith("◆ 原因：") for line in reply.lines)


@patch.object(de, "portable_fixed_lines", new=_fixture_replay)
async def _entry_checks():
    print("⑤ 已许可快照桩：按能力延迟详情；真实未知布局另验拒绝")
    unknown_layout = _ScanHost("lazy")
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        rejected = await _scan(unknown_layout)
    check("真实分析未知布局不计算", replay.await_count == 0)
    check("真实分析未知布局不发按钮或详情", not rejected.actions and not rejected.pages)
    check(
        "真实分析未知布局不写任何伤害快照",
        not getattr(unknown_layout, "_last_scan", {})
        and not getattr(unknown_layout, "_scan_records", {}),
    )
    check("真实分析未知布局仍保留可见识别清单", any("黄蜂蛰刺" in line for line in rejected.lines))
    baseline = lo.card_lines(
        _business_snapshot(lo.analyze(_BusinessScanHost().ocr)), simulation_ready=True
    )
    reference_calls = {}
    modes = [
        ("auto", True, True),
        ("auto", False, False),
        ("lazy", True, True),
        ("lazy", False, True),
        ("eager", True, False),
        ("eager", False, False),
        ("非法配置", True, True),
        ("非法配置", False, False),
        (None, True, True),
        (42, False, False),
    ]
    for mode, buttons, lazy in modes:
        host = _BusinessScanHost(mode, buttons)
        with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
            reply = await _scan(host)
        label = f"{mode!r}/按钮{buttons}"
        check(label + "：页数", not reply.pages if lazy else len(reply.pages) == 2)
        first_lines = reply.lines if lazy else reply.pages[0][1]
        check(label + "：保留原识别首屏", first_lines[: len(baseline)] == baseline)
        check(label + "：仅详情按需计算", replay.await_count == (0 if lazy else 1))
        if mode in {"auto", "eager"} and buttons:
            reference_calls[mode] = replay.await_count
        if lazy:
            check(label + "：手动详情入口", any("识卡伤害 #" in x for x in reply.lines))
            check(label + "：按钮按能力输出", len(reply.actions) == (2 if buttons else 0))
            if buttons:
                check(label + "：按钮标记本人限制", all(x.owner_only for x in reply.actions))
                check(label + "：改目标是填入操作", reply.actions[1].mode == "fill")
            else:
                command = re.search(r"识卡伤害 #[A-Za-z0-9_-]+", "\n".join(reply.lines))
                check(label + "：手动入口能复算", not _denied(await _damage(host, command[0])))
        else:
            check(label + "：保留旧两页输出", not reply.actions)
    check(
        "延迟模式仅少一次详情计算",
        reference_calls["eager"] == reference_calls["auto"] + 1,
        str(reference_calls),
    )
    unconfirmed = _BusinessScanHost("auto", RuntimeError("平台能力不可确认"))
    failed_bridge = await _scan(unconfirmed)
    check("能力查询异常时auto保留两页", len(failed_bridge.pages) == 2)
    missing_bridge = _BusinessScanHost("auto")
    missing_bridge._can_send_actions = None
    check("没有按钮桥接时auto保留两页", len((await _scan(missing_bridge)).pages) == 2)

    changing = _BusinessScanHost("eager")
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        await _scan(changing)
        changing.cfg["scan_detail_mode"] = "lazy"
        changed_reply = await _scan(changing)
    check("详情模式读取运行时配置", not changed_reply.pages and replay.await_count == 1)

    print("⑥ 缓存：完整会话+发送者隔离，按钮只读当时的卡")
    host = _BusinessScanHost("lazy")
    first = await _scan(host)
    first_command = first.actions[0].send
    first_weapon = copy.deepcopy(_w_gun)
    host.ocr = {
        "weapon": "迦伦提恩",
        "mods": [{"name": "压迫点", "drain": "9", "color": "白"}],
        "panel": {},
    }
    second = await _scan(host)
    check("连续识卡获得独立按钮", first_command != second.actions[0].send)
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        old_reply = await _damage(host, first_command)
    check("旧按钮仍计算上一张卡", replay.await_args.args[2] == first_weapon)
    check("旧按钮可正常查看详情", not _denied(old_reply))
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        await _damage(host)
    check("手输无token使用本人最新卡", replay.await_args.args[2] == _w_mel)
    overridden = await _damage(host, first_command + " 对 重机枪手 150级 爆头")
    check("token后参数仍有效", any("150级" in line for line in overridden.lines))

    bob = _event("u2")
    await _scan(host, bob)
    other_room = _event(umo="aiocqhttp:GroupMessage:group")
    await _scan(host, other_room)
    other_group = _event(umo="qq_official:GroupMessage:another_group")
    await _scan(host, other_group)
    before_denied = copy.deepcopy((host._last_scan, host._scan_records))
    denied_cases = [
        ("本人无记录不借别人", "识卡伤害", _event("u3")),
        ("他人token不借本人最新卡", first_command, bob),
        ("跨平台会话token拒绝", first_command, other_room),
        ("同平台跨群token拒绝", first_command, other_group),
        ("未知token不借本人最新卡", "识卡伤害 #不存在", _event()),
        ("空token不借本人最新卡", "识卡伤害 #", _event()),
        ("空sender不借用token", first_command, _event("")),
        ("空sender不借用最新卡", "识卡伤害", _event("")),
        ("空会话不借用token", first_command, _event(umo="")),
    ]
    for name, command, event in denied_cases:
        with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
            reply = await _damage(host, command, event)
        check(name, _denied(reply) and replay.await_count == 0)
    check("拒绝访问不改变有效缓存", (host._last_scan, host._scan_records) == before_denied)
    collision_a = _event("c", "a|b")
    collision_b = _event("b|c", "a")
    isolated = _BusinessScanHost("lazy")
    collide_button = (await _scan(isolated, collision_a)).actions[0].send
    check(
        "拼接分隔符不能伪造同一身份", _denied(await _damage(isolated, collide_button, collision_b))
    )
    check("拼接分隔符不能借最近记录", _denied(await _damage(isolated, event=collision_b)))
    anonymous = _BusinessScanHost("lazy")
    anonymous_reply = await _scan(anonymous, _event(""))
    check("匿名识卡不生成可共享按钮", not anonymous_reply.actions)
    check("匿名识卡不写缓存", not getattr(anonymous, "_last_scan", {}))
    check("匿名识卡说明手动计算入口", any("手动配卡计算" in x for x in anonymous_reply.lines))

    print("⑦ 缓存深拷贝：原识别产物与下游计算均不能污染快照")
    pristine = copy.deepcopy((host._last_scan, host._scan_records))

    async def mutate_replay(host, endpoint, weapon, spec, overrides):
        spec.setdefault("notes", []).append("测试下游原地修改")
        weapon["_test_mutation"] = {"nested": [1]}
        return await _fixture_replay(host, endpoint, weapon, spec, overrides)

    with patch.object(de, "portable_fixed_lines", side_effect=mutate_replay):
        await _damage(host, first_command)
        await _damage(host)
    check("计算器原地改动不污染两种缓存", (host._last_scan, host._scan_records) == pristine)
    captured_analysis = []
    captured_specs = []
    real_analyze = lo.analyze
    real_to_spec = lo.to_damage_spec

    def capture_analyze(*args, **kwargs):
        an = copy.deepcopy(real_analyze(*args, **kwargs))
        an["weapon"]["_test_nested"] = {"values": [1]}
        captured_analysis.append(an)
        return an

    def capture_spec(*args, **kwargs):
        spec = real_to_spec(*args, **kwargs)
        if spec is not None:
            spec["_test_nested"] = {"values": [1]}
            captured_specs.append(spec)
        return spec

    detached = _BusinessScanHost("lazy")
    with patch.object(lo, "analyze", side_effect=capture_analyze):
        with patch.object(lo, "to_damage_spec", side_effect=capture_spec):
            await _scan(detached)
    detached_snapshot = copy.deepcopy((detached._last_scan, detached._scan_records))
    captured_analysis[0]["weapon"]["_test_nested"]["values"].append(2)
    for spec in captured_specs:
        spec["_test_nested"]["values"].append(2)
    check(
        "识别产物后续修改不影响快照",
        (detached._last_scan, detached._scan_records) == detached_snapshot,
    )

    print("⑧ 过期与容量：只清过期项，旧按钮不切到新卡")
    expiring = _BusinessScanHost("lazy")
    clock = [10000.0]
    with patch("core.commands.scan.time.time", side_effect=lambda: clock[0]):
        expired_command = (await _scan(expiring)).actions[0].send
        clock[0] += 60
        bob_command = (await _scan(expiring, bob)).actions[0].send
        clock[0] = 11800.0
        check("本人记录满30分钟后失效", _denied(await _damage(expiring)))
        check("本人过期不删别人的新记录", not _denied(await _damage(expiring, bob_command, bob)))
        await _scan(expiring)
        check("旧token过期不借新卡", _denied(await _damage(expiring, expired_command)))
        check("过期按钮不清本人新记录", not _denied(await _damage(expiring)))
        check("过期按钮不清别人记录", not _denied(await _damage(expiring, event=bob)))

    bounded = _BusinessScanHost("lazy")
    seed_analysis = lo.analyze(bounded.ocr)
    with patch.object(lo, "analyze", side_effect=lambda *a: copy.deepcopy(seed_analysis)):
        oldest_command = (await _scan(bounded, _event("user0"))).actions[0].send
        for index in range(1, 130):
            await _scan(bounded, _event(f"user{index}"))
    check(
        "最近记录与按钮快照都最多128项",
        len(bounded._last_scan) == len(bounded._scan_records) == 128,
    )
    check(
        "容量淘汰后旧按钮不能借用", _denied(await _damage(bounded, oldest_command, _event("user0")))
    )
    check("容量淘汰保留最新记录", not _denied(await _damage(bounded, event=_event("user129"))))

    print("⑥ 识卡前端收尾：记录号、详情后续按钮、无按钮降级")
    tokens = set()
    for index in range(40):
        command = (await _scan(_BusinessScanHost("lazy"), _event(f"t{index}"))).actions[0].send
        tokens.add(command.split("#", 1)[1])
    check(
        "记录号只含字母数字（不让 _ / - 触发 Markdown 整卡退回）",
        all(t.isalnum() for t in tokens) and len(tokens) == 40,
        str(tokens),
    )
    host = _BusinessScanHost("lazy")
    command = (await _scan(host)).actions[0].send
    detail = await _damage(host, command)
    check(
        "详情结果带「换目标复算」填入按钮，仅本人、绑定同一记录",
        [(a.label, a.send, a.mode, a.owner_only) for a in detail.actions]
        == [("换目标复算", command + " 对 ", "fill", True)],
        str(detail.actions),
    )
    recalc = await _damage(host, command + " 对 重机枪手 150级")
    check(
        "换目标后的结果再给「默认目标」执行按钮",
        [(a.label, a.send, a.mode, a.owner_only) for a in recalc.actions]
        == [
            ("换目标复算", command + " 对 ", "fill", True),
            ("默认目标", command, "run", True),
        ],
        str(recalc.actions),
    )
    latest = await _damage(host, "识卡伤害 对 重机枪手 150级")
    check(
        "不带记录号的复算按钮也不伪造记录号",
        [a.send for a in latest.actions] == ["识卡伤害 对 ", "识卡伤害"],
        str(latest.actions),
    )
    host.buttons = False
    plain = await _damage(host, command)
    check(
        "平台不支持按钮时详情不带按钮，正文不变", not plain.actions and plain.lines == detail.lines
    )
    expired = await _damage(_BusinessScanHost("lazy"), "识卡伤害 #nope")
    check("过期 / 不属于本人：只给原因与用法，不给按钮", _denied(expired) and not expired.actions)

    print("⑩ 低质量识别只保留清单，不借用上一张的伤害记录")
    safe = _BusinessScanHost("lazy")
    old_command = (await _scan(safe)).actions[0].send
    bob_command = (await _scan(safe, bob)).actions[0].send
    records = copy.deepcopy(safe._scan_records)
    safe.ocr["mods"] = [{"name": "9", "drain": 6}]
    partial = await _scan(safe)
    check("未知卡仍显示识别清单", any("9" in line for line in partial.lines))
    check("不可信识别不发详情或复算按钮", not partial.actions and not partial.pages)
    check("不可信识别明确说明", any("不生成识卡伤害记录" in line for line in partial.lines))
    check("失败新图不借上一张最近记录", _denied(await _damage(safe)))
    check("失败不删除旧卡专属token", not _denied(await _damage(safe, old_command)))
    check("失败不删除别人的最近记录", not _denied(await _damage(safe, event=bob)))
    check("失败不删除历史token", safe._scan_records == records)
    safe.ocr = copy.deepcopy(_BusinessScanHost().ocr)
    safe.ocr["panel"] = {"total": ["2倍", "70%", "90%"]}
    corrupt = await _scan(safe)
    check("面板量纲冲突不生成可信详情", not corrupt.actions and _denied(await _damage(safe)))
    rows = ScanCommands._parse_damage_rows(
        '{"rows":[{"行名":"冲击","数值":"2 > 6"},{"label":"切割","value":4}]}'
    )
    check("聚焦补读兼容字典行且保留左右值", rows == [["冲击", "2 > 6"], ["切割", 4]], str(rows))


asyncio.run(_entry_checks())


async def _engine_checks():
    host = _BusinessScanHost("lazy")
    host.cfg["damage_engine_mode"] = "builtin"
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        scan = await _scan(host)
        command = scan.actions[0].send
        reply = await _damage(host, command + " 对 重机枪手 150级")
        endpoint = replay.await_args.args[1]
        check(
            "旧 builtin 配置仍按自定义远程独立引擎端点复算",
            (
                endpoint == de.portable_endpoint(host.cfg)
                and any("150级" in item for item in reply.lines)
            ),
        )
        host.cfg["disabled_commands"] = ["scandamage"]
        scan = await _scan(host)
        check(
            "识卡伤害全局关闭，识卡首图保留装备并省略复算按钮",
            (
                not scan.actions
                and any("黄蜂蛰刺" in line for line in scan.lines)
                and replay.await_count == 1
            ),
        )
    for failure, expected in (
        (de.EngineUnreachable("远程服务离线"), ["远程服务离线", de.install_hint()]),
        (de.EngineTimeout("等待服务超时"), ["等待服务超时"]),
        (de.EngineBuildError("配装不受支持"), ["配装不受支持"]),
    ):
        with patch.object(de, "portable_fixed_lines", AsyncMock(side_effect=failure)):
            failed = await _damage(host, command)
        check(f"复算显示对应引擎诊断 {failure}", failed.lines == expected and not failed.actions)


asyncio.run(_engine_checks())


def _confirmed_dps_scan_fixture(names=None, rank=0):
    if names is None:
        names = [("膛线", 4), ("地狱火", 6), ("低温弹头", 6), ("弹匣增幅", 4)]
    fields = {
        "weapon": "卡拉克",
        "capacity": f"{60 - sum(drain for _, drain in names)}/60",
        "mods": [{"name": name, "drain": drain} for name, drain in names],
    }
    tiles, reads = [], []
    for index, slot_id in enumerate(
        [f"mod-{row}-{col}" for row in (1, 2) for col in range(1, 5)] + ["exilus", "arcane"]
    ):
        label = f"T{index + 1}"
        kind = "regular" if slot_id.startswith("mod-") else slot_id
        x, y = 0.30 + index % 4 * 0.12, 0.35 + index // 4 * 0.20
        tile = {"id": slot_id, "label": label, "kind": kind, "box": [x, y, x + 0.1, y + 0.1]}
        if index < len(names):
            name, drain = names[index]
            tiles.append(
                {
                    **tile,
                    "rank_observation": {
                        "count": rank,
                        "maxed": rank == lo.match_mod(name)[0]["max_rank"],
                    },
                    "capacity_badge": {"color": "白"},
                }
            )
            reads.append({"tile": label, "state": "installed", "name": name, "drain": drain})
        else:
            tiles.append(tile)
            state, mark = ("empty", "empty_frame") if kind == "regular" else ("locked", "padlock")
            reads.append({"tile": label, "state": state, "mark": mark})
    fields["_upgrade_slots"] = lo.verify_upgrade_slots(fields, {"slots": reads}, tiles, None)
    return fields


@patch.object(de, "portable_fixed_lines", new=_fixture_replay)
async def _confirmed_scan_effect_checks():
    comet = dc.find_mod_exact("Comet Rounds")
    rank = comet["max_rank"]
    host = _ScanHost("lazy")
    host.ocr = _confirmed_dps_scan_fixture([(comet["name"], comet["base_drain"] + rank)], rank)
    await _scan(host)
    _, weapon, cached = next(iter(host._last_scan.values()))
    expected, _ = dc.parse_args([weapon["name"], comet["name"]])
    check(
        "识卡槽位与手填配卡使用同一物理转换数据",
        (
            len(cached["loadout_slots"]) == 10
            and cached["physical_convert"] == expected["physical_convert"] == {"impact": 20}
        ),
    )
    changed_base = {"impact": 20, "puncture": 30, "slash": 50, "total": 100}
    displayed = lo._panel_damage_types({**weapon, "damage": changed_base}, expected)
    derived, _ = lo._panel_base_weapon(
        weapon,
        {"damage_rows": [[dc.TYPE_ZH[kind], value] for kind, value in displayed.items()]},
        cached,
    )
    check(
        "含物理转换的面板反推先复原基础，避免下一次结算重复转换",
        derived is not None
        and derived["damage"] == changed_base
        and lo._panel_damage_types(derived, cached) == displayed,
    )

    host = _ScanHost("lazy")
    host.ocr = _confirmed_dps_scan_fixture()
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        reply = await _scan(host)
        cached = next(iter(host._last_scan.values()))[2]
    check(
        "延迟详情保留原图已确认装备和默认靶条件",
        (
            replay.await_count == 0
            and bool(reply.actions)
            and all(
                name in "\n".join(reply.lines)
                for name in ("膛线", "地狱火", "低温弹头", "弹匣增幅")
            )
            and cached["level"] == 170
            and cached["steel_path"]
            and cached["fire_seconds"] == 30
            and cached["enemy"]["name"] == "Thrax Centurion"
            and not cached["headshot"]
            and [entry["rank"] for _, entry in cached["confirmed_replay_slots"]] == [0, 0, 0, 0]
        ),
    )
    host.cfg["scan_detail_mode"] = "eager"
    host.ocr["capacity"] = "41/60"
    with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
        reply = await _scan(host)
    check(
        "容量冲突时保留识别清单且不请求回放",
        (
            any("膛线" in line for line in reply.lines)
            and not reply.actions
            and not reply.pages
            and replay.await_count == 0
        ),
    )


asyncio.run(_confirmed_scan_effect_checks())


def _manual_and_scan_cycle():
    from damage_reference import calculate

    for with_arcane in (False, True):
        ocr = _confirmed_dps_scan_fixture([("爆发装填", 7), ("弹匣增幅", 9)], rank=5)
        args = ["卡拉克", "爆发装填", "弹匣增幅"]
        if with_arcane:
            ocr["_upgrade_slots"][-1].update(name="主要·无情", state="installed", rank=5)
            ocr["arcanes"] = [{"name": "主要·无情"}]
            args.extend(("赋能", "主要·无情"))
        an = lo.analyze(ocr)
        scan = lo.to_damage_spec(an)
        assert scan is not None and len(scan["mods"]) == 2
        manual, _ = dc.parse_args(args)
        w = an["weapon"]
        scanned = calculate(scan, w)
        typed = calculate(manual, w)
        for key in ("magazine", "reload", "dps", "dps_sustained"):
            assert scanned[key] == typed[key], (key, scanned[key], typed[key])
        assert scanned["magazine"] == 39
        assert abs(scanned["reload"] - w["reloadTime"] / (1.60 if with_arcane else 1.30)) < 1e-9
        # 识卡分析交给调用方的武器面板和已确认等级的效果可独立修改。
        w["damage"].clear()
        an["mods"][0]["effect"].clear()
        assert dc.find_weapon_exact("Karak")["damage"]
        assert lo.effect_at(lo.match_mod("爆发装填")[0], 5)["reload_pct"] == 30


_manual_and_scan_cycle()


async def _portable_scan_checks():
    print("⑭ 独立引擎识卡复算：实际槽位、面板与进化")
    ocr = _confirmed_dps_scan_fixture()
    exilus, arcane = ocr["_upgrade_slots"][-2:]
    exilus.update(
        name="私法 补给",
        mod_name="Vigilante Supplies",
        state="installed",
        rank=5,
        drain=5,
        color="绿",
    )
    arcane.update(name="主要·无情", state="installed", rank=5)
    ocr["mods"].append({"name": exilus["name"], "drain": 5})
    ocr["arcanes"] = [{"name": arcane["name"]}]
    ocr["capacity"] = "35/60"
    ocr["panel"] = {"crit_chance": "50% > 20%", "status_chance": "20%"}
    analysis = lo.analyze(ocr)
    spec = lo.to_damage_spec(analysis)
    check(
        "普通与特殊槽分别传递，截取当前配装列",
        (
            spec["scan_capacity"] == (25, 60)
            and [i for i, _ in spec["confirmed_replay_slots"]] == list(range(4))
            and spec["scan_panel"]["crit_chance"] == 20
        ),
    )
    utility = {"path": "/Exilus", "maxRank": 5, "drain": 9, "polarity": "AP_TACTIC"}
    arc = {"path": "/Arcane", "maxRank": 5}
    equipment = {
        "utilityMods": {"Vigilante Supplies": [utility]},
        "arcanes": {"Primary Merciless": [arc]},
    }
    request, drains = de._scan_replay_equipment(spec, equipment)
    check(
        "扩展槽与赋能使用实际等级，普通槽保留0级",
        (
            request["exilus"] == {"path": "/Exilus", "rank": 5}
            and request["arcanes"] == [{"path": "/Arcane", "rank": 5}]
            and request["specialSlotPolarities"] == {"exilus": "AP_TACTIC"}
            and drains == {0: 4, 1: 6, 2: 6, 3: 4, 8: 5}
        ),
    )
    check(
        "红槽只接受可解释的向上取整差异",
        (de._scan_slot_polarity(11, 9, "AP_DEFENSE") == ("AP_ATTACK", 12)),
    )
    for invalid in (None, -1, 6):
        bad = copy.deepcopy(spec)
        bad["loadout_slots"][-1]["rank"] = invalid
        try:
            de._scan_replay_equipment(bad, equipment)
        except de.ScanReplayUnconfirmed:
            refused = True
        else:
            refused = False
        check(f"不猜赋能等级 {invalid}", refused)

    modes = [
        {"index": 0, "available": True},
        {"index": 1, "isIncarnonForm": True, "available": True},
    ]
    catalog = {
        "fireModes": modes,
        "incarnon": [{"tier": 2, "selectable": True, "options": [{"id": "2-1"}, {"id": "2-2"}]}],
    }
    same_panel = False

    def panel_result(_, _path, body, **kwargs):
        crit = (
            0.2
            if body["fireMode"] == 1 and (same_panel or body["incarnonChoices"]["tier2"] == "2-2")
            else 0.1
        )
        return {
            "buildLabel": de.PORTABLE_DATA,
            "selection": {"fireMode": body["fireMode"]},
            "incarnonChoices": body["incarnonChoices"],
            "moddedStats": {"critChance": crit, "statusChance": 0.2, "magazine": 10},
        }

    with TemporaryDirectory() as tmp:
        service = de.EngineService(Path(tmp))
        with patch.object(de, "portable_request", AsyncMock(side_effect=panel_result)) as send:
            mode, route, context = await de._resolve_scan_context(
                service, 18764, request, catalog, spec
            )
            check(
                "同图面板唯一确定灵化及进化",
                mode["index"] == 1 and route == {"tier2": "2-2"} and context == "panel",
            )
            check(
                "换靶时复用与敌人无关的面板匹配",
                (
                    (
                        await de._resolve_scan_context(
                            service, 18764, {**request, "enemy": "/Second"}, catalog, spec
                        )
                    )[1]
                    == route
                    and send.await_count == 4
                ),
            )
            same_panel = True
            ambiguous = {**spec, "scan_panel": {**spec["scan_panel"], "magazine": 10}}
            best_mode, alternatives, basis = await de._resolve_scan_context(
                service, 18764, request, catalog, ambiguous
            )
            check(
                "面板相同的进化全部交给同靶输出比较",
                (
                    best_mode["index"] == 1
                    and alternatives == [{"tier2": "2-1"}, {"tier2": "2-2"}]
                    and basis == "optimized"
                ),
            )
            called = send.await_count
            manual = {**ambiguous, "form": "incarnon", "evo_keys": ["2-1"]}
            mode, route, context = await de._resolve_scan_context(
                service, 18764, request, catalog, manual
            )
            check(
                "显式模式和进化直接复算",
                mode["index"] == 1
                and route == {"tier2": "2-1"}
                and context == "explicit"
                and send.await_count == called,
            )
            same_panel = False
            split_panel = {
                **spec,
                "scan_panel": {
                    "_section": "primary_fire",
                    "crit_chance": 10,
                    "status_chance": 20,
                    "_sections": [
                        {
                            "_section": "incarnon",
                            "crit_chance": 20,
                            "status_chance": 20,
                        }
                    ],
                },
            }
            mode, route, context = await de._resolve_scan_context(
                service, 18764, request, catalog, split_panel
            )
            check(
                "灵化分段收窄进化后，主射仍用它自己的面板与形态",
                mode["index"] == 0 and route == {"tier2": "2-2"} and context == "panel",
            )
        await service.close()

    check(
        "面板分项的同比比例可核对，显著的总量偏差仍拒绝",
        (
            de._matches_scan_panel(
                {**spec["scan_panel"], "damage_types": {"impact": 33, "slash": 27}},
                {
                    "critChance": 0.2,
                    "statusChance": 0.2,
                    "damageTypes": {"DT_IMPACT": 30, "DT_SLASH": 25},
                },
            )
            and not de._matches_scan_panel(
                {**spec["scan_panel"], "damage_types": {"impact": 60, "slash": 50}},
                {
                    "critChance": 0.2,
                    "statusChance": 0.2,
                    "damageTypes": {"DT_IMPACT": 30, "DT_SLASH": 25},
                },
            )
        ),
    )


asyncio.run(_portable_scan_checks())


async def _evolution_output_checks():
    print("⑮ 面板无法区分的进化：按同靶输出选最高")
    first = {"tier2": "2-1", "tier4": "4-2"}
    second = {"tier2": "2-2", "tier4": "4-2"}
    request = {
        "enemy": "target",
        "fireMode": 0,
        "windowSeconds": 12,
        "mods": [{"slot": 0, "path": "mod", "rank": 0}],
    }
    calls = []

    def replay(_, path, body):
        calls.append((path, body))
        return {
            "incarnonChoices": body["incarnonChoices"],
            "value": 90 if body["incarnonChoices"] == second else 20,
        }

    def validate(result, body):
        assert body["incarnonChoices"] == result["incarnonChoices"]
        return {"windowDps": result["value"]}, {"assignments": [{"slot": 0, "drain": 4}]}

    with (
        patch.object(de, "portable_request", AsyncMock(side_effect=replay)),
        patch.object(de, "validate_fixed_replay", side_effect=validate),
    ):
        selected, reply = await de._best_scan_replay(18764, request, [first, second], {0: 4})
        check(
            "独立引擎比较全部兼容进化并取最高窗口 DPS",
            (
                selected["incarnonChoices"] == second
                and reply["value"] == 90
                and calls
                == [
                    ("/api/simulate", {**request, "incarnonChoices": route})
                    for route in (first, second)
                ]
            ),
        )

    burston = dc.find_weapon_exact("Burston Prime")
    options, _ = dc.parse_args([])
    panel = dc._apply_panel_overrides(
        {**options, "form": "base", "evo_keys": ["2-2", "3-3", "4-2"]}, burston
    )
    check(
        "识卡进化面板使用实际分支，只加一次武器基础属性",
        (
            abs(panel["damage"]["total"] - 88) < 1e-4
            and abs(panel["criticalChance"] - 0.40) < 1e-6
            and panel["magazineSize"] == 45
        ),
    )


asyncio.run(_evolution_output_checks())


# 拉特昂装备、极性及面板取自 2026-11-01 三图验收中的图 3。
# 伯斯顿沿用同一套实体槽位，主射伤害行对应随包回归中的 1,364.2 面板。
# 像素与 OCR 回执在内存中复现，测试不依赖本机的旧截图或视觉渠道。
_UPGRADE_CARDS = (
    ("镀层 氩晶瞄具", 10, 6),
    ("关键延迟", 5, 5),
    ("低温弹头 Prime", 10, 8),
    ("猎人 战备", 5, 5),
    ("镀层 分裂膛室", 10, 8),
    ("膛线", 10, 7),
    ("弱点感应", 5, 5),
    ("致命火力", 3, 7),
    ("私法 补给", 0, 5),
)
_UPGRADE_ARCANE = "主要·无情"
_UPGRADE_ARCANE_PATH = "/Fixture/PrimaryMerciless"
_UPGRADE_EXILUS_PATH = "/Fixture/VigilanteSupplies"
_UPGRADE_PANEL = {
    "伯斯顿": (120, 3.96, 48, 4, 45, 1.54, (70, 70, 93.3, 524.7), 1364.2),
    "拉特昂": (138, 6.6, 41.6, 3.33, 30, 1.85, (25.4, 203.5, 25.4, 572.4), 1488.3),
}


def _upgrade_image(first_visible):
    image = Image.new("RGB", (1920, 1080), (18, 18, 22))
    draw = ImageDraw.Draw(image)
    for index, (name, rank, _) in enumerate(_UPGRADE_CARDS):
        if index == 0 and not first_visible:
            continue
        x, y = (1692, 517) if index == 8 else (712 + index % 4 * 245, 450 + index // 4 * 134)
        draw.rectangle((x - 76, y - 98, x + 76, y + 13), fill=(32, 32, 36))
        color = (191, 38, 36) if index == 8 else (238, 238, 238) if index == 7 else (72, 215, 65)
        draw.rectangle((x + 76, y - 84, x + 88, y - 72), fill=color)
        lit = (143, 191, 229)
        if rank == dc.find_mod_exact(name)["max_rank"]:
            draw.rectangle((x - 76, y, x + 76, y + 1), fill=lit)
        for p in range(rank):
            px = x + 12 * p - 6 * (rank - 1)
            draw.polygon([(px, y - 5), (px + 4, y), (px, y + 5), (px - 4, y)], fill=lit)
    for p in range(5):
        x, y = 1643 + p * 25, 381 + p % 2 * 2
        draw.polygon(
            [(x, y - 10), (x + 9, y), (x, y + 10), (x - 9, y)],
            outline=(61, 55, 50),
            width=2,
        )
        draw.polygon([(x, y - 6), (x + 6, y), (x, y + 6), (x - 6, y)], fill=(67, 61, 54))
    return image


def _upgrade_ocr(weapon, omitted_first, *, wrong_capacity=False):
    crit, multiplier, status, rate, magazine, reload, amounts, total = _UPGRADE_PANEL[weapon]
    lines = [
        f"105,55,80,22,0,升级/{weapon}",
        "173,55,48,22,0,Prime",
        "30,130,40,18,0,容量",
        "235,130,40,18,0," + ("5/60" if wrong_capacity else "4/60"),
        "45,200,70,18,0,Primary",
    ]
    fields = (
        ("暴击几率", f"{crit}%"),
        ("暴击倍率", f"{multiplier}倍"),
        ("触发几率", f"{status}%"),
        ("射击速度", rate),
        ("弹匣", magazine),
        ("装填", reload),
        ("多重射击", 1.8),
        *zip(("冲击", "穿刺", "切割", "病毒"), amounts),
        ("总计", total),
    )
    for index, (label, value) in enumerate(fields):
        y = 222 + 22 * index
        lines += [f"50,{y},72,18,0,{label}", f"220,{y},72,18,0,{value}"]
    if weapon == "伯斯顿":
        lines += [
            "45,525,70,18,0,次要射击",
            "50,550,70,18,0,暴击几率",
            "220,550,70,18,0,50%",
            "45,600,70,18,0,灵化",
            "50,625,70,18,0,暴击几率",
            "220,625,70,18,0,99%",
            "50,650,70,18,0,总计",
            "220,650,70,18,0,500",
        ]
    for index, (name, _, _) in enumerate(_UPGRADE_CARDS):
        if index == 0 and omitted_first:
            continue
        x, y = (880, 428) if index == 8 else (371 + index % 4 * 128, 375 + index // 4 * 124)
        if index == 2:
            lines += [f"{x - 14},{y},62,19,0,低温弹头", f"{x + 39},{y + 3},38,19,0,Prime"]
        else:
            lines.append(f"{x},{y},65,19,0,{name}")
    lines += [f"881,331,54,18,0,{_UPGRADE_ARCANE}", "720,795,50,19,0,所有"]
    return "\n".join(lines)


class _UpgradeFixtureProvider:
    def __init__(self, image, *, omit_first, first_visible):
        rows = pips.detect_pips(image)
        self.tiles = pips.equipment_tiles(image, rows, {}, melee=False)[1]
        self.focus_tiles = pips.equipment_tiles(image, rows, {}, melee=False, slot_ids={"mod-1-1"})[
            1
        ]
        self.omit_first = omit_first
        self.first_visible = first_visible
        self.focus_calls = 0

    @staticmethod
    def meta():
        return types.SimpleNamespace(id="offline-upgrade-fixture")

    async def text_chat(self, *, prompt, image_urls, session_id):
        focus = session_id.startswith("sdjk-slot-focus-")
        if focus:
            self.focus_calls += 1
        tiles = self.focus_tiles if focus else self.tiles
        if not tiles:
            raise AssertionError("未定位到离线升级槽位")
        with Image.open(io.BytesIO(base64.b64decode(image_urls[0].split(",", 1)[1]))) as sheet:
            assert sheet.size == tiles[0]["sheet_size"]
        lines = []
        for index, tile in enumerate(tiles):
            left, top, right, bottom = tile["sheet_box"]
            w, h = tile["sheet_size"]

            def add(x, y, text, width=60, height=15):
                cx, cy = left + (right - left) * x, top + (bottom - top) * y
                lines.append(
                    f"{1000 * cx / w},{1000 * cy / h},{1000 * width / w},{1000 * height / h},0,{text}"
                )

            if tile["kind"] == "arcane":
                add(0.53, 0.62, _UPGRADE_ARCANE, height=19)
                continue
            name, _, drain = _UPGRADE_CARDS[index]
            if index == 0 and not self.first_visible:
                continue
            add(0.80, 0.26, drain, width=14)
            if index == 0 and self.omit_first and not focus:
                continue
            if index == 2:
                add(0.41, 0.59, "低温弹头", width=86)
                add(0.62, 0.60, "Prime", width=65)
            elif tile["kind"] == "exilus":
                add(0.50, 0.65, "私法", width=36)
                add(0.47, 0.75, "补给", width=36)
            else:
                add(0.21 if index == 0 else 0.5, 0.57, name)
        return types.SimpleNamespace(completion_text="\n".join(lines))


async def _upgrade_scan(host, weapon, *, first_visible=True, wrong_capacity=False):
    omit = weapon == "拉特昂"
    image = _upgrade_image(first_visible)
    stream = io.BytesIO()
    image.save(stream, "PNG")
    image_url = "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()
    provider = _UpgradeFixtureProvider(image, omit_first=omit, first_visible=first_visible)
    whole_read = lo.parse_coordinate_ocr(_upgrade_ocr(weapon, omit, wrong_capacity=wrong_capacity))
    with (
        patch.object(host, "_image_data_urls", AsyncMock(return_value=[image_url])),
        patch.object(
            host,
            "_extract_loadout_validated",
            ScanCommands._extract_loadout_validated.__get__(host),
        ),
        patch.object(host, "_scan_vision_providers", return_value=[provider]),
        patch.object(host, "_scan_equipment_providers", return_value=[provider]),
        patch.object(host, "_extract_loadout_from_image", AsyncMock(return_value=whole_read)),
        patch.object(host, "_read_scan_focus", AsyncMock(return_value=None)),
    ):
        return await _scan(host), provider.focus_calls


class _UpgradeFixtureEngine:
    def __init__(self, weapon):
        self.weapon = weapon
        self.record = dc.find_weapon_exact(weapon + " Prime")
        self.target = dc.DEFAULT_ENEMY_PATH
        self.replays = []
        self.hunter = "/Fixture/HunterMunitions"
        self.catalog = {
            "buildLabel": de.PORTABLE_DATA,
            "schemaVersion": 3,
            "weapons": [
                {
                    "path": self.record["uniqueName"],
                    "nameEn": self.record["name"],
                    "available": True,
                    "buildAvailable": True,
                    "fireModes": [
                        {"index": 0, "available": True},
                        {"index": 1, "available": True, "isIncarnonForm": True},
                    ],
                    "incarnon": [
                        {
                            "tier": tier,
                            "selectable": True,
                            "options": [
                                {"id": f"{tier}-{option}"} for option in range(1, count + 1)
                            ],
                        }
                        for tier, count in ((2, 2), (3, 3), (4, 3))
                    ],
                }
            ],
            "enemies": [
                {
                    "nameEn": "Thrax Centurion",
                    "path": self.target,
                    "complete": True,
                    "scalingSupported": True,
                }
            ],
            "manualMods": [
                {
                    "nameEn": "Hunter Munitions",
                    "path": self.hunter,
                    "baseDrain": 4,
                    "maxRank": 5,
                    "polarity": "AP_ATTACK",
                }
            ],
            "utilityMods": [
                {
                    "nameEn": "Vigilante Supplies",
                    "path": _UPGRADE_EXILUS_PATH,
                    "drain": 9,
                    "maxRank": 5,
                    "polarity": "AP_TACTIC",
                }
            ],
            "arcanes": [
                {
                    "nameEn": "Primary Merciless",
                    "path": _UPGRADE_ARCANE_PATH,
                    "maxRank": 5,
                }
            ],
        }

    async def request(self, port, path, body=None, **_kwargs):
        assert port == de.portable_endpoint({"damage_engine_url": FIXTURE_ENGINE_URL})
        if path == "/api/catalog":
            return self.catalog
        route = body["incarnonChoices"]
        crit, multiplier, status, rate, magazine, reload, amounts, total = _UPGRADE_PANEL[
            self.weapon
        ]
        if route["tier4"] != ("4-2" if self.weapon == "伯斯顿" else "4-3"):
            crit /= 2
        if route["tier3"] == ("3-1" if self.weapon == "伯斯顿" else "3-2"):
            magazine = 66 if self.weapon == "伯斯顿" else 30
        elif self.weapon == "拉特昂":
            magazine = 15
        if body["fireMode"] == 1:
            crit = 99
        stats = {
            "critChance": crit / 100,
            "critMultiplier": multiplier,
            "statusChance": status / 100,
            "fireRate": rate,
            "magazine": magazine,
            "reloadTime": reload,
            "multishot": 1.8,
            "damageTypes": dict(zip(("DT_IMPACT", "DT_PUNCTURE", "DT_SLASH", "DT_VIRAL"), amounts)),
            "totalDamage": total,
        }
        result = {
            "buildLabel": de.PORTABLE_DATA,
            "incarnonChoices": route,
            "moddedStats": stats,
            "selection": {
                "fireMode": body["fireMode"],
                "weapon": {"path": body["weapon"]},
                "scenario": body.get("scenario", {}),
            },
        }
        if body["damageModel"] == "panel":
            assert body["arcanes"] == [{"path": _UPGRADE_ARCANE_PATH, "rank": 5, "stacks": 0}]
            return result
        self.replays.append(copy.deepcopy(body))
        assert body["mods"][3]["path"] == self.hunter
        assert body["exilus"] == {"path": _UPGRADE_EXILUS_PATH, "rank": 0}
        assert body["arcanes"] == [{"path": _UPGRADE_ARCANE_PATH, "rank": 5}]
        dps = 2100 + (route["tier2"] == "2-2") * 600 + (route["tier3"] == "3-3") * 20
        exilus = {**body["exilus"], "slot": 8, "drain": 5}
        assignments = [
            {**mod, "drain": _UPGRADE_CARDS[index][2]} for index, mod in enumerate(body["mods"])
        ]
        result["selection"]["mods"] = [
            {**mod, "nameEn": _UPGRADE_CARDS[index][0]} for index, mod in enumerate(body["mods"])
        ]
        result.update(
            damageModel="target",
            headshotMix={"chance": body["headshotChance"]},
            enemyEnhancements=body["enemyEnhancements"],
            loadoutValidation={
                "assignments": [*assignments, exilus],
                "capacity": 56,
                "capacityLimit": 60,
                "valid": True,
            },
            benchmarkTimeline={
                "windowDps": dps,
                "windowSeconds": body["windowSeconds"],
                "shots": 21,
                "reloads": 1,
                "context": {
                    "enemyPath": body["enemy"],
                    "level": body["level"],
                    "steelPath": body["steelPath"],
                },
            },
            exilus={
                **exilus,
                "slotPolarity": body["specialSlotPolarities"]["exilus"],
                "catalogJoined": True,
                "nameEn": "Vigilante Supplies",
            },
            arcanes=[{**body["arcanes"][0], "applied": True, "nameEn": "Primary Merciless"}],
        )
        return result


async def _check_replay_queue(host, engine):
    queue = host.damage_engine.replays
    started, finish = asyncio.Event(), asyncio.Event()
    arrivals = []

    async def replay(port, path, body=None, **kwargs):
        if path == "/api/simulate" and body["damageModel"] == "target":
            level = body["level"]
            arrivals.append(level)
            if level == 100:
                started.set()
                await finish.wait()
        return await engine.request(port, path, body, **kwargs)

    async def wait_pending(count):
        while len(queue._waiting) < count:
            await asyncio.sleep(0)

    async def run(level):
        return await _damage(host, f"识卡伤害 {level}级")

    jobs = []
    with patch.object(de, "portable_request", new=replay):
        try:
            jobs.append(asyncio.create_task(run(100)))
            await asyncio.wait_for(started.wait(), 2)
            for count, level in enumerate((101, 102), start=1):
                jobs.append(asyncio.create_task(run(level)))
                await asyncio.wait_for(wait_pending(count), 2)
            full = await asyncio.wait_for(run(103), 2)
            check(
                "独立识卡回放限制一条运行及两条等待",
                (
                    queue.active == 1
                    and arrivals == [100]
                    and any("排队已满" in line for line in full.lines)
                ),
            )
            jobs[1].cancel()
            await asyncio.gather(jobs[1], return_exceptions=True)
            jobs[0].cancel()
            await asyncio.sleep(0)
            check(
                "已发出的回放取消后仍占用计算槽至回执结束",
                (not jobs[0].done() and queue.active == 1 and arrivals == [100]),
            )
            finish.set()
            await asyncio.gather(jobs[0], return_exceptions=True)
            latest = await asyncio.wait_for(jobs[2], 2)
            check(
                "取消的排队回放不发请求，下一张正常回到独立引擎",
                (
                    arrivals[1:]
                    and set(arrivals[1:]) == {102}
                    and any("独立引擎" in line for line in latest.lines)
                    and queue.active == 0
                ),
            )
        finally:
            finish.set()
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)


async def _upgrade_round_trips():
    print("⑯ 伯斯顿与拉特昂升级图：实际槽位裁剪与同会话独立引擎复算")
    for name, focus_count, replay_count, chosen_codes in (
        ("伯斯顿", 0, 4, "2-2, 3-3"),
        ("拉特昂", 1, 2, "2-2"),
    ):
        host = _ScanHost("lazy")
        scan, calls = await _upgrade_scan(host, name)
        check(
            f"{name}识卡逐槽通过，按需要聚焦补读并写入两份记录",
            calls == focus_count
            and bool(scan.actions)
            and len(host._last_scan) == len(host._scan_records) == 1,
            str(scan.lines),
        )
        if not host._last_scan:
            continue
        cached = next(iter(host._last_scan.values()))[2]
        check(
            f"{name}八主槽、零级红色扩展槽与五级赋能的截图账本",
            cached["scan_capacity"] == (56, 60)
            and [s["rank"] for s in cached["loadout_slots"]] == [10, 5, 10, 5, 10, 10, 5, 3, 0, 5]
            and cached["loadout_slots"][2]["mod_name"] == "Primed Cryo Rounds"
            and cached["loadout_slots"][8]["color"] == "红"
            and cached["loadout_slots"][8]["drain"] == 5,
        )
        engine = _UpgradeFixtureEngine(name)
        host.cfg.update(damage_engine_mode="simulation", damage_engine_portable_port=18764)
        with TemporaryDirectory() as root:
            host.damage_engine = de.EngineService(Path(root))
            try:
                with (
                    patch.object(
                        host.damage_engine, "external_portable_health", new=_fixture_health
                    ),
                    patch.object(de, "portable_request", new=engine.request),
                ):
                    portable = await _damage(host, "识卡伤害 150级", platform="pc")
                    default_replays = engine.replays[:]
                    selected = await _damage(host, "识卡伤害 百夫长9999 有盾 去超宏", platform="pc")
                    selected_replays = engine.replays[len(default_replays) :]
                    if name == "拉特昂":
                        await _check_replay_queue(host, engine)
            finally:
                await host.damage_engine.close()
        check(
            f"{name}独立引擎按同靶同窗口比较所有等价进化并标注选中编号",
            bool(portable.actions)
            and any("独立引擎" in line for line in portable.lines)
            and any("最高窗口 DPS" in line and chosen_codes in line for line in portable.lines)
            and len(default_replays) == replay_count
            and all(
                {k: v for k, v in request.items() if k != "incarnonChoices"}
                == {k: v for k, v in default_replays[0].items() if k != "incarnonChoices"}
                for request in default_replays
            ),
            str(portable.lines),
        )

        check(
            f"{name} 识卡缓存复算透传 9999 级、瞄准、去超宏和模拟盾",
            len(selected_replays) == replay_count
            and all(
                request["enemy"] == dc.DEFAULT_ENEMY_PATH
                and request["level"] == 9999
                and request["headshotChance"] == 1
                and request["windowSeconds"] == 180
                and request["scenario"]["aiming"] is True
                and request["enemyEnhancements"]
                == {"eximus": False, "noOverguard": True, "shieldOverride": 3600.0}
                for request in selected_replays
            )
            and any("去超宏 · 模拟有盾" in line for line in selected.lines),
            str(selected.lines),
        )

    for options, expected_calls in (({"first_visible": False}, 0), ({"wrong_capacity": True}, 1)):
        host = _ScanHost("lazy")
        host.cfg.update(damage_engine_mode="simulation", damage_engine_portable_port=18764)
        scan, calls = await _upgrade_scan(host, "拉特昂", **options)
        check(
            f"拉特昂拒绝无首槽证据或账本不平 {options}",
            calls == expected_calls
            and not scan.actions
            and not host._last_scan
            and not host._scan_records
            and _denied(await _damage(host)),
        )


asyncio.run(_upgrade_round_trips())


async def _manual_portable_round_trips():
    from core.commands.wiki_misc import WikiMiscCommands
    from core.i18n import use_lang

    class Host(WikiMiscCommands):
        cfg = {"damage_engine_mode": "builtin", "damage_engine_url": FIXTURE_ENGINE_URL}

    fixtures = {}
    for name in ("Grimoire", "Amprex", "Braton Prime", "Skana"):
        weapon = dc.find_weapon_exact(name)
        fixtures[name] = {
            "nameEn": name,
            "path": weapon["uniqueName"],
            "available": True,
            "buildAvailable": True,
            "fireModes": [{"index": 0, "available": True}],
        }
    grimoire = fixtures["Grimoire"]
    copycat = {
        **grimoire,
        "path": dc.find_weapon_exact("TnDoppelgangerGrimoire")["uniqueName"],
        "nameInternal": "TnDoppelgangerGrimoire",
        "fireModes": grimoire["fireModes"][:],
    }
    copycat["ancestry"] = [copycat["path"], grimoire["path"]]
    grimoire["fireModes"].append({"index": 1, "available": True, "isAlternateFire": True})
    fixtures["Braton Prime"]["fireModes"].append(
        {"index": 1, "available": True, "isIncarnonForm": True}
    )
    fixtures["Braton Prime"]["incarnon"] = [
        {
            "tier": 2,
            "selectable": True,
            "options": [{"id": "2-2", "label": "进化甲", "labelEn": "Evolution A"}],
        },
    ]

    def equipment(name, zh, path, rank):
        return {"nameEn": name, "nameZh": zh, "path": "/Lotus/" + path, "maxRank": rank}

    arc = equipment("Primary Deadhead", "主要·死首", "Arcane", 5)
    utility = equipment("Sinister Reach", "凶恶延伸", "RifleExilus", 3)
    melee_utility = equipment("Dispatch Overdrive", "超速击杀", "MeleeExilus", 5)
    stance = equipment("Iron Phoenix", "钢铁凤凰", "Stance", 3)
    serration = equipment("Serration", "膛线", "Serration", 10)
    serration["path"] = dc.find_mod_exact("膛线")["_source_unique_name"]
    catalog = {
        "buildLabel": de.PORTABLE_DATA,
        "schemaVersion": 3,
        "weapons": [*fixtures.values(), copycat],
        "enemies": [
            {
                "nameEn": name,
                "path": path,
                "complete": True,
                "scalingSupported": True,
            }
            for name, path in (
                ("Heavy Gunner", "/Lotus/Enemy"),
                ("Thrax Centurion", dc.DEFAULT_ENEMY_PATH),
                ("Crewman", "/Lotus/Crewman"),
            )
        ],
        "arcanes": [arc],
        "utilityMods": [utility, melee_utility],
        "stances": [stance],
        "manualMods": [serration],
    }
    calls = []

    async def engine(port, endpoint, body=None, **_kwargs):
        assert port == de.portable_endpoint(Host.cfg)
        if endpoint == "/api/catalog":
            return catalog
        assert endpoint == "/api/simulate"
        calls.append(body)
        mods = [{**serration, **row} for row in body["mods"]]
        special = {**stance, "rank": 3} if body.get("stancePath") else None
        selected_utility = {row["path"]: row for row in (utility, melee_utility)}
        return {
            "buildLabel": de.PORTABLE_DATA,
            "damageModel": body["damageModel"],
            "headshotMix": {"chance": body["headshotChance"]},
            "enemyEnhancements": body["enemyEnhancements"],
            "selection": {
                "weapon": {"path": body["weapon"]},
                "fireMode": body["fireMode"],
                "mods": mods,
                "stance": special,
                "scenario": body.get("scenario", {}),
            },
            "loadoutValidation": {
                "assignments": mods,
                "valid": True,
                "capacity": 13,
                "capacityLimit": 60,
            },
            "benchmarkTimeline": {
                "windowSeconds": body["windowSeconds"],
                "windowDps": 160.0,
                "shots": 12,
                "reloads": 1,
                "context": {
                    "enemyPath": body["enemy"],
                    "level": body["level"],
                    "steelPath": body["steelPath"],
                },
            },
            "incarnonChoices": body.get("incarnonChoices", {}),
            "arcanes": [{**arc, **row, "applied": True} for row in body.get("arcanes", ())],
            "exilus": {**selected_utility[body["exilus"]["path"]], **body["exilus"]}
            if "exilus" in body
            else None,
        }

    with TemporaryDirectory() as tmp, patch.object(de, "portable_request", engine):
        host = Host()
        host.damage_engine = de.EngineService(Path(tmp))
        host.damage_engine.external_portable_health = _fixture_health
        cases = (
            ("en", "damage Grimoire vs Heavy Gunner alt fire", "Grimoire", 1, ("Alternate fire",)),
            (
                "zh",
                "伤害 安培克斯 对 重机枪手 膛线 凶恶延伸 赋能 主要·死首 5级 距离5米",
                "Amprex",
                0,
                ("膛线 · 等级 10", "扩展槽 凶恶延伸 · 3 级", "主要·死首 · 5 级", "距离 5 米"),
            ),
            (
                "zh",
                "伤害 布莱顿p 对 重机枪手 灵化 进化 2-2",
                "Braton Prime",
                1,
                ("灵化形态", "2-2"),
            ),
            (
                "en",
                "damage Skana vs Heavy Gunner Iron Phoenix Dispatch Overdrive heavy attack combo120",
                "Skana",
                0,
                ("Heavy attack", "Combo ×7", "Iron Phoenix", "Exilus Dispatch Overdrive"),
            ),
        )
        for language, command, name, index, labels in cases:
            with use_lang(language):
                reply = await host._h_damage(parse(command), None, "pc")
            shown = "\n".join(reply.lines)
            check(
                f"{name} 手输从正常指令完成同靶步进回放并回读装备",
                calls[-1]["weapon"] == fixtures[name]["path"]
                and calls[-1]["fireMode"] == index
                and all(label in shown for label in labels)
                and ("30 秒平均 DPS" if language == "zh" else "Average DPS over 30 s") in shown
                and "/Lotus/" not in shown,
                shown,
            )
        for args, expected_target, expected_defense, window, labels in (
            (
                "",
                dc.DEFAULT_ENEMY_PATH,
                {"eximus": False, "noOverguard": True},
                30,
                ("凶魂百夫长 Lv170", "去超宏 · 无盾"),
            ),
            (
                "百夫长9999 有盾",
                dc.DEFAULT_ENEMY_PATH,
                {"eximus": False, "noOverguard": False, "shieldOverride": 3600.0},
                180,
                ("凶魂百夫长 Lv9999", "带超宏 · 模拟有盾", "瞄准"),
            ),
            (
                "百夫长9999 去超宏",
                dc.DEFAULT_ENEMY_PATH,
                {"eximus": False, "noOverguard": True, "shieldOverride": 0.0},
                180,
                ("凶魂百夫长 Lv9999", "去超宏 · 无盾", "瞄准"),
            ),
            (
                "对 船员 无盾 普通",
                "/Lotus/Crewman",
                {"eximus": False, "noOverguard": True, "shieldOverride": 0.0},
                30,
                ("船员 Lv170", "普通", "去超宏 · 无盾"),
            ),
            (
                "C系 120级",
                "__custom_enemy__",
                {"eximus": False, "noOverguard": True},
                30,
                ("Corpus 合成靶", "Lv120"),
            ),
        ):
            reply = await host._h_damage(parse(f"伤害 布莱顿p {args}"), None, "pc")
            body = calls[-1]
            check(
                f"独立引擎从伤害入口透传工况 {args or '默认'}",
                body["enemy"] == expected_target
                and body["windowSeconds"] == window
                and body["enemyEnhancements"] == expected_defense
                and body["headshotChance"] == (1.0 if window == 180 else 0.0)
                and bool(body.get("scenario", {}).get("aiming")) == (window == 180)
                and all(label in "\n".join(reply.lines) for label in labels),
                str(reply.lines),
            )
        before = len(calls)
        invalid = await host._h_damage(parse("伤害 布莱顿p 超宏50000"), None, "pc")
        check(
            "独立引擎不接受手填数值超宏，指令明确提示",
            len(calls) == before
            and any("超宏防护 暂不支持手动覆盖" in line for line in invalid.lines),
            str(invalid.lines),
        )
        check(
            "手输扩展槽不占定序普通槽，架势和连击按目录透传",
            calls[1]["mods"] == [{"slot": 0, "path": serration["path"], "rank": 10}]
            and calls[1]["arcanes"] == [{"path": arc["path"], "rank": 5}]
            and calls[2]["incarnonChoices"] == {"tier2": "2-2"}
            and calls[3]["mods"] == []
            and calls[3]["stancePath"] == stance["path"]
            and calls[3]["scenario"] == {"heavyAttack": True, "comboTier": 6},
        )
        before = len(calls)
        reply = await host._h_damage(parse("伤害 布莱顿p 对 重机枪手 超宏5000"), None, "pc")
        check(
            "自订超宏明确报错，完全不调用独立引擎",
            before == len(calls) and "超宏防护" in reply.lines[0],
        )
        await host.damage_engine.close()


asyncio.run(_manual_portable_round_trips())


async def s2_english_feedback():
    from core import riven_ocr_reader
    from core.commands.wiki_misc import WikiMiscCommands
    from core.ui_messages import ui

    host = WikiMiscCommands()
    host.cfg = {"damage_engine_url": FIXTURE_ENGINE_URL}
    with use_lang("en"):
        messages = {}
        for reason, word in (
            ("provider_unavailable", "unavailable"),
            ("read_failed", "failed"),
            ("multiple_cards", "multiple"),
            ("unconfirmed", "confirm"),
        ):
            message = riven_ocr_reader.reason_message(reason)
            messages[reason] = message
            check(
                f"S2 紫卡 OCR {reason}",
                word in message.casefold() and not re.search(r"[\u3400-\u9fff]", message),
                message,
            )
        conflicts = lo._panel_conflict_reasons(
            {
                "total": "125",
                "crit_chance": "12",
                "damage_rows": [["总伤害", "250"], ["暴击几率", "25"]],
            }
        )
        assert {item["field"] for item in conflicts} == {"total", "crit_chance"}
        texts = {reason["field"]: lo._quality_message(reason) for reason in conflicts}
        check(
            "S2 配卡 OCR 冲突保留各字段",
            texts
            == {
                "total": "Conflicting panel values for total damage",
                "crit_chance": "Conflicting panel values for critical chance",
            }
            and len({*messages.values(), texts["total"]}) == 5,
            texts,
        )
        with TemporaryDirectory() as root:
            engine = de.EngineService(Path(root))
            await engine.close()
            with patch.object(engine, "installed", return_value=True):
                try:
                    await engine.ensure_running({})
                except de.EngineError as exc:
                    check(
                        "S2 伤害引擎关闭中英文诊断",
                        str(exc) == "The damage engine manager is shutting down",
                    )
                else:
                    raise AssertionError("closed manager accepted a request")
            engine = de.EngineService(Path(root))
            host.damage_engine = engine
            engine.external_portable_health = _fixture_health
            weapon = dc.find_weapon_exact("Braton")
            spec, _ = dc.parse_args(["Braton"])
            with patch.object(
                de, "_portable_catalog", AsyncMock(side_effect=de.EngineUnreachable("offline"))
            ):
                try:
                    await de.portable_fixed_lines(host, 18764, weapon, spec)
                except de.EngineUnreachable as exc:
                    check("S2 伤害引擎保留连接失败原因", str(exc) == "offline")
                else:
                    raise AssertionError("offline runtime accepted a request")
            with patch.object(de.httpx, "AsyncClient", side_effect=de.httpx.ReadTimeout("probe")):
                try:
                    await de._request({}, "/healthz", timeout=0.1)
                except de.EngineError as exc:
                    check(
                        "S2 伤害引擎超时英文诊断",
                        str(exc) == "Simulation service request timed out",
                    )
                else:
                    raise AssertionError("simulated timeout accepted")
            try:
                await engine._ensure_healthy(
                    "child",
                    AsyncMock(side_effect=de.EngineError("offline")),
                    AsyncMock(side_effect=OSError("fixture")),
                    attempts=1,
                    interval=0,
                )
            except de.EngineError as exc:
                check("S2 伤害引擎启动失败英文诊断", str(exc) == "Cannot start the managed engine")
            else:
                raise AssertionError("simulated spawn failure accepted")
            await engine.close()
        reply = await host._h_damage(parse("damage"), None, "pc")
        for key in ("mod_names", "standalone_replay", "engine_equipment", "incarnon_base_form"):
            expected = ui(f"damage.help.{key}", "en")
            check(
                f"S2 伤害帮助 {key}",
                expected in reply.lines and not re.search(r"[\u3400-\u9fff]", expected),
            )
        assert len(reply.lines) == len(set(reply.lines))
        spec, names = dc.parse_args("Braton galv3 adaptation2 overguard5000 status4".split())
        check(
            "S2 伤害帮助的英文参数可解析",
            names == ["Braton"]
            and (spec["galv_stacks"], spec["adapt"], spec["status_types"]) == (3, 2, 4),
        )
        spec, _ = dc.parse_args(["Braton", "maxgalv"])
        check("S2 满镀层英文参数可解析", spec["galv_stacks"] == -1)

        single = await host._h_valence(parse("valence heat53"), None, "pc")
        multiple = await host._h_valence(parse("valence heat50"), None, "pc")
        single_text, multiple_text = "\n".join(single.lines), "\n".join(multiple.lines)
        check(
            "S2 效价融合英文单数与复数",
            bool(re.search(r"\b1 fusion\b", single_text))
            and bool(re.search(r"\b[2-9] fusions\b", multiple_text)),
            (single_text, multiple_text),
        )

        pair = await host._h_valence(parse("valence electricity45 heat52"), None, "pc")
        body = "\n".join(pair.lines)
        check(
            "S2 双材料到满值剩一次用英文单数",
            "1 more fusion " in body and "1 more fusions" not in body,
            body,
        )


asyncio.run(s2_english_feedback())

print()


async def _loadout_language_matrix():
    from core import i18n

    base = i18n.BUILTIN_REGISTRY
    assert "tc" not in base.views
    fallback = i18n.loadout_tc_registry(base)
    results = []
    languages = {
        "zh": ("逐枭", "抵近射击", "主要·无情"),
        "en": ("Felarx", "Point Blank", "Primary Merciless"),
        "tc": ("斐獵", "抵近射擊", "主要無情"),
    }
    for source in languages.values():
        weapon, mod, arcane = source
        for lang, (shown_weapon, shown_mod, shown_arcane) in languages.items():
            with i18n.use_registry(fallback if lang == "tc" else base), i18n.use_lang(lang):
                host = _ScanHost("lazy")
                fixture = _confirmed_dps_scan_fixture([(mod, 6)], rank=2)
                fixture["weapon"] = weapon
                # 等级像素、主读英文名与逐槽原文是独立证据。
                tile = {
                    "id": "arcane",
                    "label": "T10",
                    "kind": "arcane",
                    "box": [0.4, 0.3, 0.8, 0.8],
                }
                fixture["arcanes"] = [
                    {
                        "name": "Primary Merciless",
                        "_geometry": {"x": 500, "y": 500},
                        "_rank_evidence": {"source": "arcane_diamond_pixels", "rank": 1},
                    }
                ]
                (checked,) = lo.verify_upgrade_slots(
                    fixture,
                    {"slots": [{"tile": "T10", "state": "installed", "name": arcane}]},
                    [tile],
                    None,
                )
                fixture["_upgrade_slots"][-1] = checked
                fixture["arcanes"][0]["name"] = arcane
                host.ocr = fixture
                reply = await _scan(host)
                body = "\n".join(reply.lines)
                assert all(label in body for label in (shown_weapon, shown_mod, shown_arcane)), body
                _, identified, spec = next(iter(host._last_scan.values()))
                assert identified["name"] == "Felarx"
                assert [(m["name"], m["rank"]) for m in spec["mods"]] == [("Point Blank", 2)]
                assert [(a["name"], a["rank"]) for a in spec["arcanes"]] == [
                    ("Primary Merciless", 1)
                ]
                with patch.object(de, "portable_fixed_lines", wraps=_fixture_replay) as replay:
                    damage = await _damage(host, "識卡傷害")
                    assert damage.lines
                    prepared = replay.await_args.args[3]
                    results.append(
                        (
                            tuple((m["name"], m["rank"]) for m in prepared["mods"]),
                            tuple((a["name"], a["rank"]) for a in prepared["arcanes"]),
                            prepared["level"],
                        )
                    )
    assert len(results) == 9 and len(set(results)) == 1
    typed = []
    for text in (
        "逐枭 抵近射击 赋能 主要·无情@1 进化 动能隔档",
        "斐獵 抵近射擊 賦能 主要無情@1 進化 動能阻撓",
        "Felarx Point Blank arcane Primary Merciless@1 evolve Kinetic Baffle",
    ):
        spec, terms = dc.parse_args(text.split())
        weapon = dc.find_weapon(" ".join(terms))[0]
        assert weapon["name"] == "Felarx" and not spec["unknown"]
        assert [mod["name"] for mod in spec["mods"]] == ["Point Blank"]
        assert [(a["name"], a["rank"]) for a in spec["arcanes"]] == [("Primary Merciless", 1)]
        assert spec["evo_keys"] == ["2-2"]
        typed.append(
            (
                tuple((m["name"], m.get("rank", m["max_rank"])) for m in spec["mods"]),
                tuple((a["name"], a["rank"]) for a in spec["arcanes"]),
                tuple(spec["evo_keys"]),
            )
        )
    assert len(set(typed)) == 1
    invalid = _confirmed_dps_scan_fixture([("膛線", 6)], rank=2)
    invalid["weapon"] = "斐獵"
    an = lo.analyze(invalid)
    assert "incompatible_mod" in {r["code"] for r in an["quality"]["reasons"]}
    assert lo.to_damage_spec(an) is None
    assert "tc" not in base.views
    check("未装外置语言包的三种输入与三种输出均通过逐槽核对、缓存和识卡伤害复算", True)


asyncio.run(_loadout_language_matrix())


async def _loadout_dispatch_languages():
    from test_card_locale_audit import AuditHost, AuditRenderer, prepare_player_host
    from test_message_output import Event, Plain

    with TemporaryDirectory() as directory:
        root = Path(directory)
        host = AuditHost(root, AuditRenderer(root / "cards", False))
        prepare_player_host(host)
        host.cfg.update(disabled_commands=[], damage_engine_url=FIXTURE_ENGINE_URL)
        try:
            assert "tc" not in (await host.locales.request()).views
            for default, command, expected in (
                ("zh", "辨識配裝 -tc -w", "辨識配裝"),
                ("tc", "配裝傷害 -w", "沒有配裝辨識紀錄"),
                ("en", "配裝傷害 -w", "scan record"),
                ("en", "識卡 斐獵、激昂膛室、主要無情、動能阻撓、暴擊倍率 2x -w", "Kinetic Baffle"),
                ("zh", "識卡 斐獵、主要無情 -w", "主要·无情"),
                ("tc", "识卡 Felarx Primary Merciless -w", "主要無情"),
            ):
                host.cfg["default_language"] = default
                event = Event(platform="fixture", text=command)
                event.audit_image = False
                results = [result async for result in host.on_message(event)]
                body = " ".join(s.text for r in results for s in r.chain if isinstance(s, Plain))
                assert event.stopped and expected in body, body
            assert "tc" not in (await host.locales.request()).views
        finally:
            await host.asset_packs.close()
            await host.client._http.aclose()
    check("插件消息入口按会话默认语言及显式繁中后缀处理繁中识卡指令", True)


asyncio.run(_loadout_dispatch_languages())

if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 全部通过")
