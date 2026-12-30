# -*- coding: utf-8 -*-
"""插件页面「运维面板」（core/webpanel.py + pages/sdjk/index.html）回归测试，不联网。

覆盖：路由命名（必须以插件名开头）/ 注册容错 / 停用后拒绝 / 新鲜度判定 / 订阅打码 /
推送状态只读 / 刷新只走社区快照 / 连通性测试三项 / 页面不拿用户文本拼 HTML。
"""

from __future__ import annotations

import edition
import asyncio
import base64 as _b64
import json
import os
import re
import struct as _st
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch as _patch

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import paths  # noqa: E402
from core import webpanel as W  # noqa: E402
from host.panel import (  # noqa: E402
    comparison as panel_comparison,
    fonts as panel_fonts,
    overview as panel_overview,
    settings as panel_settings,
    sources as panel_sources,
    theme as panel_theme,
    vision as panel_vision,
)
from core.commands.vision import VisionCommands as _VisionCommands  # noqa: E402
from core.store import Subscription  # noqa: E402

PLUGIN = edition.PLUGIN_ID
fails = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global fails
    if cond:
        print(f"[PASS] {name}")
    else:
        fails += 1
        print(f"[FAIL] {name}  {detail}")


class _Prov:
    def __init__(self, pid, reply="OK", boom=None):
        self.pid, self.reply, self.boom = pid, reply, boom
        self.calls = 0

    def meta(self):
        return type("M", (), {"id": self.pid})()

    async def text_chat(self, **kw):
        self.calls += 1
        if self.boom:
            raise self.boom
        return type("R", (), {"completion_text": self.reply})()


class _Client:
    def start_riven_rt_crawl(self, *, force=False):
        self.calls.append(("riven_rt", force))
        return "started", 5, 101

    def start_rank_crawl(self):
        self.calls.append(("wm_ranks",))
        return False, 100, 3200

    def __init__(self, flare=True, reach=True):
        self.flare_enabled = flare
        self._reach = reach
        self._flare_url = ""
        self._flare_urls = ["http://a:8191/v1", "http://b:8191/v1"]
        self.calls = []

    async def flare_reachable(self, timeout=6.0):
        if self._reach:
            self._flare_url = self._flare_urls[0]
        return self._reach

    async def refresh_valence(self, community_only=False, force=False):
        self.calls.append(("valence", community_only) + (("force",) if force else ()))
        return "not-updated 2026-10-18T00:17:04+00:00 batch=A" if force else "fresh"

    async def refresh_acrichis_week(self, community_only=False, force=False):
        self.calls.append(("acrithis", community_only) + (("force",) if force else ()))
        raise RuntimeError("boom")


class _Store:
    def __init__(self, subs):
        self._s = subs

    def all(self):
        return list(self._s)


class _Push:
    interval = 45
    _tick_no, _tick_ok, _tick_fail, _fail_streak = 3, 2, 1, 1
    last_tick_at = 1760000000.0
    last_tick_idle = False
    _pending = [{"x": 1}]
    _fail_count = {"a": 2, "b": 0}
    state_path = None
    task = None

    def next_delay(self):
        return 90.0

    async def tick(self):  # 面板绝不能调到它
        raise AssertionError("panel must not tick")


class _Plugin:
    vision_provider_budget_key = staticmethod(_VisionCommands.vision_provider_budget_key)
    reserve_vision_provider_budget = _VisionCommands.reserve_vision_provider_budget
    _reserve_vision_buckets = _VisionCommands._reserve_vision_buckets

    def __init__(self, client=None, provs=None):
        self.client = client or _Client()
        self.subs = _Store([])
        self.groups = None
        self.push = _Push()
        self._provs = provs if provs is not None else [_Prov("zhipu/glm-4v-flash")]

    def _vision_providers(self):
        return list(self._provs)

    def _line_vision_providers(self):
        return list(self._provs)


def _panel(**kw):
    p = W.WebPanel(_Plugin(**kw), PLUGIN)
    return p


# ---- 1. 路由命名与注册 ----
p = _panel()
routes = p.routes()
check(
    "★ 路由都以 /<插件名>/ 开头（AstrBot 规范）",
    all(r[0].startswith(f"/{PLUGIN}/") for r in routes),
    str([r[0] for r in routes]),
)
WEB_ROUTE_METHODS = {
    "overview": ["GET"],
    "command_stats": ["GET"],
    "refresh": ["POST"],
    "pull": ["POST"],
    "crawl": ["POST"],
    "conntest": ["POST"],
    "resources": ["GET"],
    "deps_install": ["POST"],
    "asset_packs_status": ["GET"],
    "asset_pack_install": ["POST"],
    "asset_pack_rollback": ["POST"],
    "asset_pack_import": ["POST"],
    "font_download": ["POST"],
    "settings": ["GET"],
    "settings_save": ["POST"],
    "commands_config": ["GET"],
    "commands_config_save": ["POST"],
    "damage_engine_status": ["GET"],
    "damage_engine_action": ["POST"],
    "panel_language": ["GET"],
    "vision_migration_status": ["GET"],
    "vision_migration_prepare": ["POST"],
    "vision_migration_apply": ["POST"],
    "vision_migration_release": ["POST"],
    "vision_prompts": ["GET"],
    "vision_prompt_presets": ["GET"],
    "vision_compare_prepare": ["POST"],
    "vision_compare_run": ["POST"],
    "vision_compare_status": ["GET"],
    "vision_compare_release": ["POST"],
    "vision_prompt_update": ["POST"],
    "riven_ocr_status": ["GET"],
    "riven_ocr_check": ["POST"],
    "riven_ocr_save": ["POST"],
    "riven_mode_switch": ["POST"],
    "riven_ocr_enable": ["POST"],
    "riven_ocr_try": ["POST"],
    "riven_ocr_install_status": ["GET"],
    "riven_ocr_install": ["POST"],
    "sub_remove": ["POST"],
    "group_push": ["POST"],
    "push_resume": ["POST"],
    "font_import_url": ["POST"],
    "font_upload": ["POST"],
    "font_select": ["POST"],
    "font_delete": ["POST"],
    "font_sample": ["GET"],
    "theme": ["GET"],
    "theme_preview": ["POST"],
    "theme_save": ["POST"],
    "theme_upload_bg": ["POST"],
    "theme_upload_logo": ["POST"],
    "theme_image_delete": ["POST"],
    "theme_draft_release": ["POST"],
    "about": ["GET"],
}

WEB_SCHEMA_FIELDS = frozenset(
    """
worldsource de_worldstate_url de_prefer_ipv6 default_language panel_language panel_language_initialized
disabled_commands display_timezone default_platform render_mode page_size digest_timezone
push_interval http_timeout proxy super_admins qq_markdown_cards qq_merge_image_actions
qq_price_detail_url qq_price_cover_url text_chunk_limit vision_provider_id riven_single_ocr riven_local_cloud_fallback vision_provider_id_riven
vision_provider_id_line vision_provider_id_line_recheck vision_provider_id_scan
vision_provider_id_scan_equipment allow_private_urls builtin_proxy_dns riven_market_enabled scan_debug_save flaresolverr_enabled
flaresolverr_urls community_data_url asset_auto_download asset_mirror_base_url
wfhelper_valence wiki_intro wiki_link_source damage_engine_mode damage_engine_url
damage_engine_portable_port damage_engine_portable_bundle_sha256 damage_engine_token damage_engine_network_policy
riven_sale_sheet_url scan_detail_mode scan_cooldown scan_max_concurrent panel_platforms
vision_routes_isolated
""".split()
)
if edition.MODERN:
    WEB_SCHEMA_FIELDS = (WEB_SCHEMA_FIELDS - {"scan_debug_save"}) | {
        "lab_background",
        "lab_extended_updates",
        "lab_push_enabled",
        "lab_scan_diagnostics",
        "lab_card_layout",
        "lab_starchart_3d",
        "prefer_cards",
        "enable_fissures",
        "enable_prices",
    }

check(
    "55 路由登记完整，写操作走 POST、读走 GET",
    len(routes) == len(WEB_ROUTE_METHODS) == 55
    and {row[0].rsplit("/", 1)[1]: row[2] for row in routes} == WEB_ROUTE_METHODS,
)


got = []


class _Ctx:
    def register_web_api(self, *a):
        got.append(a)


check("register 成功返回 True", p.register(_Ctx()) is True and len(got) == len(routes))
check("旧版 AstrBot（无 register_web_api）不抛错", p.register(object()) is False)


class _BadCtx:
    def register_web_api(self, *a):
        raise RuntimeError("x")


check("注册抛错只记日志、不抛", p.register(_BadCtx()) is False)

# ---- 2. 停用后拒绝 ----
p2 = _panel()
p2.close()
for name in ("overview", "refresh", "conntest"):
    r = asyncio.run(getattr(p2, name)())
    check(f"★ 停用后 {name} 一律拒绝", r.get("status") == "error", str(r))
check("停用后刷新没有外呼", p2.p.client.calls == [])

# ---- 3. 新鲜度 ----
tmp = Path(tempfile.mkdtemp(prefix="_tmp_webpanel_"))
try:
    paths.set_run_dir(tmp)
    now = datetime(2026, 10, 16, 12, tzinfo=timezone.utc)
    rot = json.loads((ROOT / "core/data/rotations.json").read_text(encoding="utf-8"))
    rot["tenet"]["valence_snapshot"] = now.isoformat()
    rot["coda"]["valence_snapshot"] = "2020-01-01T00:00:00+00:00"
    (tmp / "rotations.json").write_text(json.dumps(rot), encoding="utf-8")
    (tmp / "de").mkdir()
    (tmp / "de/acrichis_week.json").write_text(
        json.dumps({"expiry": (now - timedelta(hours=1)).isoformat()}), encoding="utf-8"
    )
    (tmp / "wm_ranks.json").write_text(
        json.dumps({"ts": (now - timedelta(hours=72)).isoformat(), "done": 1, "total": 2}),
        encoding="utf-8",
    )
    # 紫卡实时排行快照：ts 已 20 小时（>12h ⇒ warn）、覆盖率 100%、已收录 3/101
    (tmp / "riven_rt.json").write_text(
        json.dumps(
            {
                "ts": (now - timedelta(hours=20)).isoformat(),
                "rows": {"a": 1, "b": 2, "c": 3},
                "total": 101,
                "coverage": 1.0,
            }
        ),
        encoding="utf-8",
    )
    rows = {r["item"]: r for r in W.freshness(now)}
    check(
        "信条在本轮窗口内 ⇒ ok", rows["信条元素加成"]["status"] == W.OK, str(rows["信条元素加成"])
    )
    check("★ 终幕快照过旧 ⇒ stale", rows["终幕元素加成"]["status"] == W.STALE)
    check("★ 言录使货单过期 ⇒ stale（读运行期覆盖）", rows["言录使本周货单"]["status"] == W.STALE)
    check("WM 排行超过 48h ⇒ warn", rows["WM 价格排行"]["status"] == W.WARN)
    check("紫卡周报没查过 ⇒ info 不报错", rows["紫卡周报（DE 官方）"]["status"] == W.INFO)
    # ★ 2026-10-23 紫卡实时排行（指令 §A.5）：快照的新鲜度行；10-25 起只手动拉 ⇒ 陈旧也只 INFO
    check(
        "★ 紫卡 WM 现价：只手动拉，陈旧不告警（info）",
        rows["紫卡 WM 现价（手动拉取）"]["status"] == W.INFO,
    )
    check(
        "★ 紫卡实时排行：写明已收录数 / 覆盖率",
        "已收录 3/101 把" in rows["紫卡 WM 现价（手动拉取）"]["detail"]
        and "100%" in rows["紫卡 WM 现价（手动拉取）"]["detail"],
        rows["紫卡 WM 现价（手动拉取）"]["detail"],
    )
    check(
        "★ 紫卡实时排行：写明已收录数 / 覆盖率",
        "已收录 3/101 把" in rows["紫卡 WM 现价（手动拉取）"]["detail"]
        and "100%" in rows["紫卡 WM 现价（手动拉取）"]["detail"],
        rows["紫卡 WM 现价（手动拉取）"]["detail"],
    )
    # 快照还没生成（后台首轮未跑完）⇒ info，不报错、不当成过期
    (tmp / "riven_rt.json").unlink()
    _miss = {r["item"]: r for r in W.freshness(now)}["紫卡 WM 现价（手动拉取）"]
    check("紫卡实时排行：快照缺失 ⇒ info 不报错", _miss["status"] == W.INFO, str(_miss))
    check(
        "仲裁评级 / 掉落表 读到包内种子日期",
        rows["仲裁评级（社区实测）"]["snapshot"] != "" and rows["掉落表"]["snapshot"] != "",
    )
    for filename in ("arb_ratings.json", "baro_history.json"):
        (tmp / filename).write_text("{坏JSON")
    fallback = {r["item"]: r for r in W.freshness(now, run_dir=tmp)}
    for label in ("仲裁评级（社区实测）", "奸商到访历史"):
        check(
            f"{label} 坏 JSON 回落后来源与种子内容一致",
            "随包种子" in fallback[label]["detail"]
            and fallback[label]["snapshot"] == rows[label]["snapshot"],
        )
    (tmp / "baro_history.json").write_text(json.dumps({"fetched": "test", "visits": ["坏日期"]}))
    invalid = next(r for r in W.freshness(now, run_dir=tmp) if r["item"] == "奸商到访历史")
    check(
        "奸商末次日期损坏提示无法判定且注明当前运行副本",
        invalid["status"] == W.WARN
        and "无法判定" in invalid["detail"]
        and "更新过的快照" in invalid["detail"]
        and "已含最近一次到访" not in invalid["detail"],
    )
    (tmp / "rotations.json").write_text("{坏文件", encoding="utf-8")
    bad = {r["item"]: r for r in W.freshness(now)}
    check("坏文件不让整页挂（按过期报）", bad["信条元素加成"]["status"] == W.STALE)

    rot["tenet"] = []
    (tmp / "rotations.json").write_text(json.dumps(rot))
    (tmp / "riven_rt.json").write_text('{"retry": 0, "rows": []}')
    (tmp / "wm_ranks.json").write_text('{"retry": {}, "rows": false}')
    panel = _panel()
    panel._query = lambda key, default: default
    overview = asyncio.run(panel.overview())
    by_item = {r["item"]: r for r in overview["freshness"]}
    for label, filename, fields in (
        ("信条元素加成", "rotations.json", ["tenet"]),
        ("紫卡 WM 现价（手动拉取）", "riven_rt.json", ["retry", "rows"]),
        ("WM 价格排行", "wm_ranks.json", ["retry", "rows"]),
    ):
        row = by_item[label]
        check(
            f"总览标出 {filename} 的异常字段且可查同份运行副本的账本",
            row["status"] == W.WARN
            and all(s in row["detail"] for s in (filename, "结构异常", *fields))
            and any(r["file"] == filename and r["run"]["exists"] for r in overview["ledger"]),
        )
    check(
        "同文件终幕和其余新鲜度行、推送状态照常可见",
        by_item["终幕元素加成"]["status"] == W.STALE
        and by_item["掉落表"]["snapshot"]
        and overview["push"]["ticks"] == _Push._tick_no
        and len(by_item) == len(rows),
    )
    with _patch.object(panel_overview, "freshness", side_effect=TypeError("汇总异常")):
        degraded = asyncio.run(panel.overview())
    check(
        "新鲜度汇总意外失败仍可看诊断账本和守护状态",
        "结构异常" in degraded["freshness"][0]["detail"]
        and degraded["ledger"] == overview["ledger"]
        and degraded["push"]["ticks"] == _Push._tick_no,
    )
finally:
    paths.set_run_dir(None)
    import shutil

    shutil.rmtree(tmp, ignore_errors=True)

# ---- 4. 订阅打码 ----
check("mask_id 保留首尾两位", W.mask_id("123456789") == "12*****89")
check("短号码全打码", W.mask_id("123") == "***")
check(
    "mask_umo 只打会话号",
    W.mask_umo("aiocqhttp:GroupMessage:987654321") == "aiocqhttp:GroupMessage:98*****21",
)
s1 = Subscription(
    umo="aiocqhttp:GroupMessage:987654321",
    platform="pc",
    event="仲裁",
    rule="高效",
    created_by="11223344",
)
s2 = Subscription(
    umo="aiocqhttp:GroupMessage:987654321",
    platform="pc",
    event="裂缝",
    rule="<b>x</b>",
    until=time.time() - 10,
    created_by="55667788",
)
st = _Store([s1, s2])
masked = W.subscriptions(st)
blob = json.dumps(masked, ensure_ascii=False)
check(
    "★ 默认打码：原始群号 / QQ 号不出现在返回里",
    "987654321" not in blob and "11223344" not in blob,
    blob[:200],
)
check(
    "按会话分组 + 事件计数",
    masked["total"] == 2
    and masked["events"] == {"仲裁": 1, "裂缝": 1}
    and len(masked["sessions"]) == 1,
)
check("过期订阅有标记", any(x["expired"] for x in masked["sessions"][0]["subs"]))
shown = W.subscriptions(st, reveal=True)
check("reveal=1 给原值", shown["sessions"][0]["umo"].endswith("987654321"))


class _BoomStore:
    def all(self):
        raise RuntimeError("disk")


check("订阅读取失败返回 error 字段不抛", "error" in W.subscriptions(_BoomStore()))

# ---- 5. 推送状态 ----
ps = W.push_state(_Push())
check("推送状态：守护未起 ⇒ alive=False", ps["alive"] is False)
check(
    "推送状态字段", ps["pending"] == 1 and ps["failing_sessions"] == 1 and ps["next_delay"] == 90.0
)
check(
    "★ 上次轮询取内存 last_tick_at（零订阅时基线文件不落盘，ts 会停在旧时刻）",
    ps["last_tick"] == 1760000000.0 and ps["idle"] is False,
)
check("最近一轮成败按「本轮」口径命名", ps["last_round_ok"] == 2 and ps["last_round_fail"] == 1)


# PushDaemon 真实对象：零订阅 tick 也要刷新 last_tick_at
async def _idle_tick():
    from core.push import PushDaemon

    class _S:
        def all(self):
            return []

        def expired_list(self, now):
            return []

        def gc(self, now):
            return 0

    d = PushDaemon(None, _S(), None, W.logger, interval=45)
    before = time.time()
    await d.tick()
    return d, before


d_idle, t_before = asyncio.run(_idle_tick())
check(
    "★ 零订阅 tick 也刷新 last_tick_at 并标 idle",
    (d_idle.last_tick_at or 0) >= t_before and d_idle.last_tick_idle is True,
)
idle_state = W.push_state(d_idle)
check(
    "零订阅轮询完成时间与距今秒数可查询",
    idle_state["last_tick"] <= idle_state["last_tick_completed_at"] <= time.time()
    and idle_state["last_tick_completed_age_secs"] == 0,
)
check("旧守护尚无完成时间时面板兼容", W.push_state(_Push())["last_tick_completed_age_secs"] is None)
check(
    "★ 返回顶层没有 data 键（bridge 会把它当信封剥掉）", "data" not in ps and "data" not in masked
)

# ---- 6. 刷新：只走社区快照，单项失败不影响另一项 ----
p6 = _panel()
r6 = asyncio.run(p6.refresh())
check(
    "★ 刷新两项都带 community_only=True（不走 FlareSolverr）",
    p6.p.client.calls == [("valence", True), ("acrithis", True)],
    str(p6.p.client.calls),
)
check(
    "单项失败写进结果、不抛",
    r6["results"]["valence"] == "fresh" and r6["results"]["acrithis"].startswith("失败"),
)
check("刷新后带回新鲜度", isinstance(r6.get("freshness"), list) and r6["freshness"])


async def _refresh_lock_checks():
    panel = _panel()
    async with panel._refresh_lock:
        for action in (panel.refresh, panel.pull):
            result = await action()
            check(
                f"{action.__name__} 忙时通过结构化结果明确拒绝，且未调用数据源",
                result.get("ok") is False
                and result.get("code") == "refresh_busy"
                and "status" not in result
                and not panel.p.client.calls,
            )


asyncio.run(_refresh_lock_checks())


# ---- 6¼. 立即抓排行：面板沿用保护冷却；价格排行在抓时报 running ----
async def _crawl(panel, target):
    async def body():
        return {"target": target}

    panel._body = body
    return await panel.crawl()


p6c = _panel()
r6c = asyncio.run(_crawl(p6c, "riven_rt"))
check(
    "★ 抓紫卡实时排行：不绕过冷却、带回状态与新鲜度",
    p6c.p.client.calls == [("riven_rt", False)]
    and r6c["state"] == "started"
    and (r6c["done"], r6c["total"]) == (5, 101)
    and isinstance(r6c.get("freshness"), list),
    str(r6c)[:200],
)
r6d = asyncio.run(_crawl(_panel(), "wm_ranks"))
check("抓价格排行：已在抓 ⇒ running", r6d["state"] == "running", str(r6d)[:200])
check("未知排行被拒", asyncio.run(_crawl(_panel(), "x")).get("status") == "error")

p6cool = _panel()


def _riven_cooldown(*, force=False):
    p6cool.p.client.calls.append(("riven_rt", force))
    return "cooldown", 5, 101


p6cool.p.client.start_riven_rt_crawl = _riven_cooldown
r6cool = asyncio.run(_crawl(p6cool, "riven_rt"))
check(
    "面板紫卡保护冷却明确拒绝，不误报started或running",
    p6cool.p.client.calls == [("riven_rt", False)]
    and r6cool.get("status") == "error"
    and "冷却" in r6cool.get("message", "")
    and "state" not in r6cool,
    str(r6cool),
)

p6price = _panel()


def _rank_cooldown():
    p6price.p.client.calls.append(("wm_ranks",))
    raise W.WarframeAPIError("价格排行刷新仍在保护冷却中，请稍后再试")


p6price.p.client.start_rank_crawl = _rank_cooldown
r6price = asyncio.run(_crawl(p6price, "wm_ranks"))
check(
    "面板价格排行保护冷却明确拒绝，保留后端原因",
    p6price.p.client.calls == [("wm_ranks",)]
    and r6price.get("status") == "error"
    and "冷却" in r6price.get("message", "")
    and "state" not in r6price,
    str(r6price),
)

# ---- 6½. 从源头重抓（2026-10-18）：两项都 force、不限社区快照，单项失败不连累其他项 ----
#   （紫卡倾向 2026-10 随 DE 取消倾向退出重抓）
p6b = _panel()
r6b = asyncio.run(p6b.pull())
check(
    "★ 从源头重抓：元素加成 / 言录使都带 force，且不限 community_only（不再重抓紫卡倾向）",
    p6b.p.client.calls == [("valence", False, "force"), ("acrithis", False, "force")],
    str(p6b.p.client.calls),
)
check(
    "重抓结果原样带回（含 wiki 未更新），单项失败写进结果",
    r6b["results"]["valence"].startswith("not-updated")
    and r6b["results"]["acrithis"].startswith("失败")
    and "wiki_disp" not in r6b["results"],
    str(r6b["results"]),
)
_html = (ROOT / "pages" / "sdjk" / "index.html").read_text(encoding="utf-8")
check(
    "页面有「从源头重抓」按钮并接到 pull 接口",
    'id="pull"' in _html and 'snapshotAction("pull"' in _html,
)
# 窄屏与出错提示（浏览器实测在仓外做；这里守住关键结构不被改回）
check(
    "报错浮在视口内且只清加载自己的报错",
    "#err { position: fixed" in _html
    and 'id="errClose"' in _html
    and 'showErr(null, "overview")' in _html
    and 'showErr(null, "resources")' in _html
    and "panelErrors.delete(src)" in _html,
)
check(
    "多列表格窄屏改卡片",
    'el("table", { class: "cards" }' in _html and "td.dataset.label = heads[i]" in _html,
)
_int_min = re.search(r"const INT_MIN = \{(.*?)\};", _html)
check(
    "设置页前端拦截会让插件出错的数值（每页条数 / 超时 / 推送间隔下限）",
    bool(_int_min)
    and all(
        k in _int_min.group(1) for k in ("page_size: [1", "http_timeout: [1", "push_interval: [15")
    )
    # b17：设置页与识图页各有保存条，按各自范围的校验错误禁用保存按钮
    and 'settings: ["savebar", "saveInfo", "save", "discard"]' in _html
    and 'vision: ["vSavebar", "vSaveInfo", "vSave", "vDiscard"]' in _html
    and 'engine: ["engineSavebar", "engineSaveInfo", "engineSave", "engineDiscard"]' in _html
    and "$(btn).disabled = saving || !n || b.length > 0" in _html,
    _int_min.group(0) if _int_min else "缺 INT_MIN",
)
_schema_opts = {
    k: v["options"]
    for k, v in json.loads((ROOT / "_conf_schema.json").read_text("utf-8")).items()
    if v.get("options")
}
_opt_block = re.search(r"const OPT_LABEL = \{(.*?)\n  \};", _html, re.S)
check(
    "下拉中文名覆盖 schema，UTC 偏移直接使用标准标签",
    bool(_opt_block)
    and all(
        (k == "display_timezone" and re.fullmatch(r"UTC[+-]\d{2}:\d{2}", o))
        or (k == "default_language" and "item?.native_name || f.option_labels?.[o]" in _html)
        or (
            k in ("damage_engine_mode", "damage_engine_network_policy", "lab_card_layout")
            and f'"field.{k}.option.{o}"' in _html
        )
        or re.search(rf"{k}: \{{[^}}]*\b{re.escape(o)}: ", _opt_block.group(1))
        for k, opts in _schema_opts.items()
        for o in opts
    ),
    str(_schema_opts),
)


# 提示词方案只通过后台接口修改，加载/保存/启用均不触发渠道调用。
async def _vision_prompt_api():
    prov = _Prov("合成/渠道")
    panel = _panel(provs=[prov])
    panel.p.context = type("Ctx", (), {"get_all_providers": lambda self: [prov]})()
    with tempfile.TemporaryDirectory() as folder:
        from core.vision_prompts import VisionPromptStore

        panel.p.vision_prompts = VisionPromptStore(Path(folder) / "vision_prompts.json")
        query = {}
        panel._query = lambda key, default="": query.get(key, default)
        catalog = await panel.vision_prompts()
        tasks = {t["id"] for t in catalog["tasks"]}
        check(
            "提示词目录列出八个可达任务与宿主渠道，隐藏保留的伤害行方法",
            catalog["providers"] == ["合成/渠道"]
            and tasks
            == {
                "riven_json",
                "riven_lines",
                "scan_main",
                "scan_title",
                "scan_panel",
                "scan_mods",
                "scan_arcanes",
                "scan_tiles",
            }
            and all(t["label"] and t["contract"] and t["contract_en"] for t in catalog["tasks"]),
        )
        query.update(provider_id="合成/渠道", task="scan_panel")
        detail = await panel.vision_prompts()
        check(
            "新安装显示生产原文、无草稿和启用副本",
            detail["original"] and detail["draft"] is None and detail["active"] is None,
        )

        async def post(action, rev, **extra):
            async def body():
                return {**query, "action": action, "revision": rev, **extra}

            panel._body = body
            return await panel.vision_prompt_update()

        draft = await post("save", detail["revision"], text="  合成草稿\n保留换行。")
        active = await post("activate", draft["revision"])
        old = await post("save", draft["revision"], text="过期页面的操作")
        inactive = await post("reset", active["revision"])
        after = await panel.vision_prompts()
        check(
            "后台草稿独立、启用指定快照；过期页面写入不得冲掉修改，恢复后保留草稿",
            draft["active"] is None
            and active["active"] == draft["draft"] == "  合成草稿\n保留换行。"
            and old.get("code") == "revision_conflict"
            and inactive["active"] is None
            and after["draft"] == draft["draft"]
            and after["revision"] == inactive["revision"],
        )
        query["task"] = "scan_damage_rows"
        check("拒绝保留任务", (await panel.vision_prompts())["status"] == "error")
        query.update(task="scan_panel", provider_id="曾加载的渠道")
        missing = await post("save", 0, text="不可生效")
        check("未加载的渠道不能保存或误启用", missing["status"] == "error")

        async def closing_body():
            panel.close()
            return {**query, "action": "reset", "revision": 0}

        panel._body = closing_body
        closed = await panel.vision_prompt_update()
        check(
            "读请求体期间停用仍拒绝写，管理过程零渠道调用",
            closed.get("status") == "error"
            and "停用" in closed.get("message", "")
            and prov.calls == 0,
        )


asyncio.run(_vision_prompt_api())


async def _vision_prompt_overview_api():
    from core.vision_prompts import VisionPromptStore

    providers = [_Prov("当前渠道"), _Prov("移除渠道")]
    panel = _panel(provs=providers)
    panel.p.context = type("Ctx", (), {"get_all_providers": lambda self: providers})()
    query = {}
    panel._query = lambda key, default="": query.get(key, default)

    async def catalog():
        query.clear()
        return await panel.vision_prompts()

    async def detail(pid, task):
        query.update(provider_id=pid, task=task)
        return await panel.vision_prompts()

    async def post(pid, task, action, revision, **extra):
        async def body():
            return dict(provider_id=pid, task=task, action=action, revision=revision, **extra)

        panel._body = body
        return await panel.vision_prompt_update()

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "未创建目录" / "prompts.json"
        store = VisionPromptStore(path)
        panel.p.vision_prompts = store
        empty = await catalog()
        check(
            "已有方案：新安装概览为空且读取不创建目录或锁文件",
            empty.get("customized") == []
            and empty.get("customized_error") is None
            and not path.parent.exists(),
        )
        states = {}
        for pid, task in [
            ("移除渠道", "scan_panel"),
            ("当前渠道", "scan_panel"),
            ("当前渠道", "scan_title"),
        ]:
            draft = await post(pid, task, "save", 0, text=f"私有正文：{pid}/{task}")
            states[pid, task] = await post(pid, task, "activate", draft["revision"])
        before = path.read_bytes()
        healthy = await catalog()
        check(
            "已有方案：健康概览只含状态字段且保留逐渠道逐任务修订号",
            healthy.get("customized_error") is None
            and len(healthy.get("customized", [])) == 3
            and all(
                set(row)
                == {
                    "provider_id",
                    "task",
                    "revision",
                    "has_draft",
                    "active",
                    "draft_matches_active",
                    "loaded",
                }
                and row["revision"] == states[row["provider_id"], row["task"]]["revision"]
                and row["has_draft"]
                and row["active"]
                and row["draft_matches_active"]
                and row["loaded"]
                for row in healthy.get("customized", [])
            )
            and path.read_bytes() == before,
        )
        removed = providers.pop()
        lost = await catalog()
        rows = {(row["provider_id"], row["task"]): row for row in lost.get("customized", [])}
        check(
            "已有方案：失联方案仍可发现，providers 只列当前加载渠道",
            lost["providers"] == ["当前渠道"]
            and len(rows) == 3
            and rows.get(("移除渠道", "scan_panel"), {}).get("loaded") is False,
        )
        lost_detail = await detail("移除渠道", "scan_panel")
        rejected_save = await post("移除渠道", "scan_panel", "save", 2, text="拒绝保存")
        rejected_active = await post("移除渠道", "scan_panel", "activate", 2)
        check(
            "已有方案：失联详情可读取，保存和启用拒绝且文件逐字节不变",
            lost_detail.get("status") == "ok"
            and lost_detail.get("loaded") is False
            and lost_detail["active"] == states["移除渠道", "scan_panel"]["active"]
            and rejected_save.get("status") == rejected_active.get("status") == "error"
            and path.read_bytes() == before,
        )
        stale = await post("移除渠道", "scan_panel", "reset", 1)
        check(
            "已有方案：失联方案过期修订号仍拒绝且不改文件",
            stale.get("code") == "revision_conflict" and path.read_bytes() == before,
        )
        reset = await post("移除渠道", "scan_panel", "reset", lost_detail["revision"])
        reset_catalog = await catalog()
        reset_rows = {
            (row["provider_id"], row["task"]): row for row in reset_catalog.get("customized", [])
        }
        row = reset_rows.get(("移除渠道", "scan_panel"), {})
        check(
            "已有方案：失联恢复原版保留草稿，其他渠道与任务不受影响",
            reset.get("status") == "ok"
            and row.get("active") is False
            and row.get("has_draft") is True
            and row.get("draft_matches_active") is False
            and row.get("loaded") is False
            and row.get("revision") == reset["revision"]
            and all(
                store.view(pid, task)
                == {key: state[key] for key in ("revision", "draft", "active")}
                for (pid, task), state in states.items()
                if pid == "当前渠道"
            ),
        )
        providers.append(removed)
        reloaded = await catalog()
        check(
            "已有方案：同ID重新加载后保持原版且管理过程零模型调用",
            store.effective("移除渠道", "scan_panel", "内置原版") == "内置原版"
            and any(
                row["provider_id"] == "移除渠道" and row["loaded"] and not row["active"]
                for row in reloaded.get("customized", [])
            )
            and sum(prov.calls for prov in providers) == 0,
        )
        path.write_bytes(b"{broken-json")
        broken = path.read_bytes()
        failed = await catalog()
        check(
            "已有方案：坏文件不伪装空列表，目录与任务仍可用且原文件不变",
            failed.get("status") == "ok"
            and failed.get("providers") == reloaded["providers"]
            and failed.get("tasks") == reloaded["tasks"]
            and failed.get("customized", "missing") is None
            and isinstance(failed.get("customized_error"), str)
            and "读取失败" in failed["customized_error"]
            and path.read_bytes() == broken,
        )
        del panel.p.vision_prompts
        unavailable = await catalog()
        check(
            "已有方案：缺失存储明确报告未就绪并保留目录",
            unavailable.get("status") == "ok"
            and unavailable.get("providers") == reloaded["providers"]
            and unavailable.get("customized", "missing") is None
            and isinstance(unavailable.get("customized_error"), str)
            and "未就绪" in unavailable["customized_error"],
        )


asyncio.run(_vision_prompt_overview_api())


# ---- 7. 连通性测试 ----
def _ct(panel, target, **extra):
    async def _b():
        return {"target": target, **extra}

    panel._body = _b
    result = asyncio.run(panel.conntest())
    if "attempted" in result:
        _check_call_audit(result)
    return result


def _check_call_audit(result):
    check(
        "渠道调用统计明确单位与 HTTP 次数未知边界",
        result["attempted_unit"] == "provider_text_chat_call"
        and result["sent_semantics"] == "provider_method_invoked"
        and (
            result["actual_http_requests"] is None
            if result["attempted"] > 0
            else result["actual_http_requests"] == 0
        )
        and result["sent"] == (result["attempted"] > 0)
        and "SDK 内部重试" in result["notice"]
        and "不代表实际 HTTP 请求次数或费用硬上限" in result["notice"],
        str(result),
    )


check("未知测试项被拒", _ct(_panel(), "rm -rf").get("status") == "error")
r = _ct(_panel(), "flare")
check("FlareSolverr 可连", r["ok"] and "http://a:8191/v1" in r["detail"], str(r))
r = _ct(_panel(client=_Client(reach=False)), "flare")
check("FlareSolverr 不可连列出候选", not r["ok"] and "http://b:8191/v1" in r["detail"])
r = _ct(_panel(client=_Client(flare=False)), "flare")
check("FlareSolverr 关闭时说明原因", not r["ok"] and "关闭" in r["detail"])
prov = _Prov("siliconflow/Qwen/Qwen3-VL-8B-Instruct")
pv = _panel(provs=[prov])
r = _ct(pv, "vision")
check("★ 只解析渠道：列出 id 且不调用模型", r["ok"] and prov.pid in r["detail"] and prov.calls == 0)
r = _ct(_panel(provs=[]), "vision")
check("没有渠道时给配置提示", not r["ok"] and "vision_provider_id" in r["detail"])
r = _ct(pv, "vision_live")
check("真调一次：调用首选渠道 1 次并回显", r["ok"] and prov.calls == 1 and "OK" in r["detail"])
r = _ct(_panel(provs=[_Prov("x", boom=RuntimeError("401"))]), "vision_live")
check("真调失败给原因", not r["ok"] and "401" in r["detail"])
bad = _Prov("qwen-vl-ocr", boom=RuntimeError("image must be larger than 10"))
good, never = _Prov("glm-4v-flash"), _Prov("third")
r = _ct(_panel(provs=[bad, good, never]), "vision_live")
check(
    "★ 首个渠道拒图 ⇒ 回落下一个、成功即停，并列出先试的失败",
    r["ok"] and good.calls == 1 and never.calls == 0 and "qwen-vl-ocr" in r["detail"],
    str(r),
)
many = [_Prov(f"p{i}", boom=RuntimeError("x")) for i in range(5)]
_ct(_panel(provs=many), "vision_live")
check(
    "真调最多调用 3 次渠道方法（不统计 SDK 内部重试）", [m.calls for m in many] == [1, 1, 1, 0, 0]
)
# 使用生产 selector，fake 仅替代 AstrBot 渠道访问与模型调用。
from core.commands.scan import ScanCommands as _ScanCommands  # noqa: E402


class _RouteContext:
    def __init__(self, providers):
        from types import SimpleNamespace

        self.providers = providers
        self.provider_manager = SimpleNamespace(inst_map=providers)
        self.lookups = []

    def get_provider_by_id(self, pid):
        self.lookups.append(pid)
        return self.providers.get(pid)

    def get_all_providers(self):
        return list(self.providers.values())


class _RoutePlugin(_VisionCommands, _ScanCommands, _Plugin):
    def __init__(self, config=None, providers=None):
        _Plugin.__init__(self)
        self.cfg = config or {}
        self.context = _RouteContext(providers or {})
        self._VISION_PROVIDER_IDS = tuple(self.context.providers)


def _route_panel(config=None, providers=None):
    return W.WebPanel(_RoutePlugin(config, providers), PLUGIN)


def _route_rows(panel):
    result = _ct(panel, "vision_routes")
    check("任务解析零模型请求标记", result["attempted"] == 0 and not result["sent"])
    return {row["route"]: row for row in result["routes"]}


def _empty_vision_inventory():
    panel = _route_panel()
    panel.p._VISION_PROVIDER_IDS = _VisionCommands._VISION_PROVIDER_IDS
    with _patch.object(W.logger, "warning") as warn:
        assert not _ct(panel, "vision")["ok"]
        assert not any(row["available"] for row in _route_rows(panel).values())
        warn.assert_not_called()
        assert not panel.p.context.lookups
        assert panel.p._vision_providers() == []
        assert any("没有可用的视觉渠道" in call.args[0] for call in warn.call_args_list)
    check("空宿主面板刷新零缺失渠道查询和警告，聊天识图保留渠道诊断", True)


_empty_vision_inventory()


_route_cfg = {
    "vision_provider_id": "compat-id",
    "vision_provider_id_riven": "riven-id",
    "vision_provider_id_line": "line-id",
    "vision_provider_id_scan": "scan-id",
    "vision_provider_id_scan_equipment": "equipment-id",
    "vision_provider_id_line_recheck": "recheck-id",
}
_route_providers = {pid: _Prov(pid) for pid in _route_cfg.values()}
_route_p = _route_panel(_route_cfg, _route_providers)
_route_info = _route_rows(_route_p)
check(
    "五角色解析沿真实 selector 隔离且不调模型",
    all(
        row["provider_ids"] == [_route_cfg[row["config_key"]]]
        and row["source_mode"] == "explicit"
        and row["available"]
        for row in _route_info.values()
    )
    and all(p.calls == 0 for p in _route_providers.values()),
)
for _route in _route_info:
    _before = {pid: p.calls for pid, p in _route_providers.items()}
    _res = _ct(_route_p, "vision_live", route=_route)
    _selected = _route_cfg[_route_info[_route]["config_key"]]
    check(
        f"真调 {_route} 只向该任务显式渠道发送",
        _res["ok"]
        and _res["route"] == _route
        and _res["attempted"] == 1
        and _res["sent"]
        and _res["test_mode"] == "sequential_connectivity"
        and all(
            p.calls - _before[pid] == (1 if pid == _selected else 0)
            for pid, p in _route_providers.items()
        ),
        str(_res),
    )

# ---- 原子实际生效模式：生产 selector、真实入口判定与零外呼假渠道 ----
from core.commands.riven import RivenCommands as _RivenCommands, riven_read_selection  # noqa: E402


class _SnapshotLocal:
    def __init__(self, status=None, boom=False):
        self.value = status if status is not None else {"ok": True, "enabled": False, "revision": 1}
        self.boom, self.reads, self.recognitions = boom, 0, 0

    def status(self):
        self.reads += 1
        if self.boom:
            raise RuntimeError("/private/secret-model-dir sk-sensitive-endpoint")
        return self.value

    async def recognize(self, image):
        self.recognitions += 1
        return {"ok": False, "state": "fixture_stop"}


class _SnapshotProvider(_Prov):
    def __init__(self, pid):
        super().__init__(pid)
        self.client = self.chat = self.completions = self

    def _forbidden(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("只读快照不得调用模型、OCR 或 SDK")

    get_model = with_options = create = text_chat = _forbidden


def _snapshot_panel(flag=False, local=None, **extra):
    config = {
        "riven_single_ocr": flag,
        "vision_routes_isolated": True,
        "vision_provider_id_riven": "snapshot-riven",
        **extra,
    }
    providers = {
        "snapshot-riven": _SnapshotProvider("snapshot-riven"),
        "next-riven": _SnapshotProvider("next-riven"),
    }
    panel = _route_panel(config, providers)
    if local is not None:
        panel.p.local_ocr = local
    return panel


def _mode_snapshot(panel):
    return _ct(panel, "vision_routes")["riven_effective_mode"]


def _test_riven_mode_switch():
    from core.local_ocr import MODEL_HASHES, LocalRivenOCR

    class Config(dict):
        fail_once = False
        writes = 0

        def save_config(self):
            self.writes += 1
            conf_path.write_text(json.dumps(self), encoding="utf-8")
            if self.fail_once:
                self.fail_once = False
                raise OSError("fixture failure after writing")

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        conf_path = folder / "plugin.json"
        models = folder / "models"
        models.mkdir()
        for name in MODEL_HASHES:
            (models / name).touch()
        local = LocalRivenOCR(folder, ROOT)
        local._write(
            dict(
                enabled=False,
                engine="rapidocr",
                python=sys.executable,
                model_dir=str(models),
                revision=1,
                check_ok=True,
            )
        )
        panel = _snapshot_panel(False, local)
        conf = panel.p._config = Config(panel.p.cfg)
        conf.save_config()

        def request(mode, *, revision=None, confirmed=True):
            async def run():
                async def body():
                    return {"mode": mode, "revision": revision, "confirmed": confirmed}

                panel._body = body
                return await panel.riven_mode_switch()

            if revision is None:
                revision = _mode_snapshot(panel)["revision"]
            return asyncio.run(run())

        def state():
            return dict(panel.p.cfg), dict(conf), conf_path.read_bytes(), local.path.read_bytes()

        before = state()
        check(
            "一步切换需要明确确认",
            not request("single", confirmed=False)["ok"] and state() == before,
        )
        check(
            "一步切换拒绝旧修订",
            not request("single", revision="0" * 64)["ok"] and state() == before,
        )
        check("一步切换拒绝未知模式", not request("other")["ok"] and state() == before)

        conf.fail_once = True
        check("一步切换宿主写入后报错仍恢复配置", not request("single")["ok"] and state() == before)

        write = local._write

        def bad_write(data):
            raise OSError("fixture OCR write failure")

        local._write = bad_write
        try:
            check(
                "本地兜底切换第二次落盘失败恢复两份配置",
                request("local_fallback").get("code") == "save_failed" and state() == before,
            )
        finally:
            local._write = write
        reply = request("local_fallback")
        check(
            "一步切换本地兜底同时持久化开关，保留双路云偏好",
            reply["ok"]
            and _mode_snapshot(panel)["mode"] == "local_fallback"
            and local._read()["enabled"] is True
            and json.loads(conf_path.read_text())["riven_local_cloud_fallback"] is True
            and conf["riven_single_ocr"] is False,
        )
        reply = request("single")
        check(
            "一步切换本地兜底到单模型即时生效并持久化",
            reply["ok"]
            and _mode_snapshot(panel)["mode"] == "single"
            and not local._read()["enabled"]
            and json.loads(conf_path.read_text())["riven_single_ocr"] is True
            and conf["riven_local_cloud_fallback"] is False,
        )
        before = state()
        provider = panel.p.context.providers["snapshot-riven"]
        panel.p.context.providers["snapshot-riven"] = _Prov("snapshot-riven")
        check(
            "本地兜底校验保存的单模型接口，即使双路可用也不代替单模型",
            request("local_fallback").get("code") == "route_unavailable" and state() == before,
        )
        panel.p.context.providers["snapshot-riven"] = provider
        reply = request("local_fallback")
        check(
            "一步切换本地兜底保留单模型云偏好",
            reply["ok"]
            and _mode_snapshot(panel)["mode"] == "local_fallback"
            and conf["riven_single_ocr"] is True
            and conf["riven_local_cloud_fallback"] is True,
        )
        writes = conf.writes
        reply = request("local")
        check(
            "一步切换本地模式保留云偏好与渠道",
            reply["ok"]
            and _mode_snapshot(panel)["mode"] == "local"
            and local._read()["enabled"]
            and conf.writes == writes + 1
            and conf["riven_local_cloud_fallback"] is False
            and conf["riven_single_ocr"] is True,
        )
        before = state()
        revision = _mode_snapshot(panel)["revision"]
        panel.p.cfg["vision_provider_id_riven"] = "next-riven"
        conf["vision_provider_id_riven"] = "next-riven"
        conf.save_config()
        changed = state()
        check(
            "一步切换本地模式下修改目标渠道也使旧确认失效",
            request("dual", revision=revision).get("code") == "revision_conflict"
            and state() == changed,
        )
        panel.p.cfg["vision_provider_id_riven"] = conf["vision_provider_id_riven"] = (
            "snapshot-riven"
        )
        conf.save_config()
        local._write = bad_write
        try:
            check(
                "一步切换第二次落盘失败恢复两份配置",
                not request("dual")["ok"] and state() == before,
            )
        finally:
            local._write = write

        with _patch.object(type(local), "_busy", True):
            check("一步切换拒绝忙碌本地 OCR", not request("dual")["ok"] and state() == before)
        conf["vision_provider_id_riven"] = "next-riven"
        conf.save_config()
        changed = state()
        check(
            "一步切换拒绝已保存与运行配置不一致",
            request("dual").get("code") == "revision_conflict" and state() == changed,
        )
        conf["vision_provider_id_riven"] = "snapshot-riven"
        conf.save_config()
        conf["riven_local_cloud_fallback"] = True
        conf.save_config()
        changed = state()
        check(
            "一步切换拒绝已保存与运行兜底配置不一致",
            request("dual").get("code") == "revision_conflict" and state() == changed,
        )
        conf["riven_local_cloud_fallback"] = False
        conf.save_config()
        saved_providers = dict(panel.p.context.providers)
        panel.p.context.providers.clear()
        check("一步切换双路无可用渠道则保持本地", not request("dual")["ok"] and state() == before)
        panel.p.context.providers.update(saved_providers)
        reply = request("dual")
        check(
            "一步切换本地到双路同步保存并停用本地",
            reply["ok"]
            and _mode_snapshot(panel)["mode"] == "dual"
            and not local._read()["enabled"]
            and json.loads(conf_path.read_text())["riven_single_ocr"] is False,
        )
        local._write({**local._read(), "check_ok": False})
        before = state()
        check("一步切换拒绝未通过本地配置检查", not request("local")["ok"] and state() == before)
        check(
            "一步切换本地兜底也要求本地检查通过",
            request("local_fallback").get("code") == "local_unavailable" and state() == before,
        )
        check("一步切换全程零模型调用", all(p.calls == 0 for p in saved_providers.values()))


_test_riven_mode_switch()

_fallback_local = _SnapshotLocal({"ok": True, "enabled": True, "revision": 2})
_fallback_panel = _snapshot_panel(False, _fallback_local, riven_local_cloud_fallback=True)
_fallback_dual = _ct(_fallback_panel, "vision_routes")
_fallback_panel.p.cfg["riven_single_ocr"] = True
_fallback_single = _ct(_fallback_panel, "vision_routes")
_fallback_panel.p.cfg["vision_provider_id_riven"] = "next-riven"
_fallback_route = _mode_snapshot(_fallback_panel)
_fallback_local.value["models_found"] = False
_fallback_blocked = _mode_snapshot(_fallback_panel)
_fallback_local.value.update(models_found=True, ok=False)
_fallback_broken = _mode_snapshot(_fallback_panel)
_fallback_local.value["ok"] = True
_fallback_panel.p.context.providers.clear()
_fallback_missing = _mode_snapshot(_fallback_panel)
check(
    "本地兜底快照标注云端路径、阻塞原因及修订",
    all(
        result["riven_read_mode"] == snap["mode"] == "local_fallback"
        and not snap["blocked"]
        and snap["reason_code"] == "local_fallback_selected"
        and snap["basis"]["local_fallback"] is True
        and all(
            row.get("runtime_active", True) == (not single or row["route"] == "riven")
            for row in result["routes"]
            if row["route"] in {"riven", "line", "line_recheck"}
        )
        for single, result in ((False, _fallback_dual), (True, _fallback_single))
        for snap in (result["riven_effective_mode"],)
    )
    and len(
        {
            _fallback_dual["riven_effective_mode"]["revision"],
            _fallback_single["riven_effective_mode"]["revision"],
            _fallback_route["revision"],
        }
    )
    == 3
    and _fallback_blocked["mode"] == "local_fallback"
    and _fallback_blocked["blocked"]
    and _fallback_blocked["reason_code"] == "local_unavailable"
    and _fallback_broken["mode"] == "local"
    and _fallback_broken["blocked"]
    and _fallback_broken["reason_code"] == "local_config_invalid"
    and _fallback_missing["mode"] == "local_fallback"
    and _fallback_missing["blocked"]
    and _fallback_missing["reason_code"] == "fallback_channel_unavailable",
)


for _flag, _local, _expected in (
    (False, None, "dual"),
    (True, None, "single"),
    (False, _SnapshotLocal(), "dual"),
    (True, _SnapshotLocal(), "single"),
    (False, _SnapshotLocal({"ok": True, "enabled": True, "revision": 2}), "local"),
    (True, _SnapshotLocal({"ok": True, "enabled": True, "revision": 2}), "local"),
    (True, _SnapshotLocal({"ok": False, "enabled": False, "revision": 0}), "local"),
):
    _sp = _snapshot_panel(_flag, _local)
    _ss = _mode_snapshot(_sp)
    check(
        f"模式快照：{_flag}/{_local is not None} 按入口选 {_expected}",
        _ss["mode"] == _expected
        and bool(re.fullmatch(r"[0-9a-f]{64}", _ss["revision"]))
        and _ss["basis"]["local_manager"] == (_local is not None)
        and (_local is None or _local.reads == 1)
        and all(p.calls == 0 for p in _sp.p.context.providers.values()),
        str(_ss),
    )

# 逐值对照原 _use_single 与 extract 的表达式，不把真值判断偷换成严格 bool。
_parity = True
for _flag in (False, True, None, 0, 1, "true"):
    for _ok in (True, False, None, 1):
        for _enabled in (False, True, None, 0, 1, "", "false"):
            _status = {"ok": _ok, "enabled": _enabled}
            _single = _flag is True and _ok is True and _enabled is False
            _expected = (
                "single" if _single else ("local" if _enabled or _ok is not True else "dual")
            )
            _host = type("SnapshotRuntime", (), {})()
            _host.cfg, _host.local_ocr = {"riven_single_ocr": _flag}, _SnapshotLocal(_status)
            _actual = _RivenCommands._use_single_riven_ocr(_host)
            _parity &= (
                _actual == _single
                and riven_read_selection(_flag, _status) == _expected
                and _host.local_ocr.reads == (1 if _flag is True else 0)
            )
check("模式快照：共享纯判定逐值保持真实入口短路与选路", _parity)

# 真实 extract 本地分支只拿本地失败结果返回，禁止落进云端 selector。
_local_stop = _SnapshotLocal({"ok": False, "enabled": False, "revision": 0})
_real_local_host = _snapshot_panel(True, _local_stop).p
_real_local_host._riven_vision_providers = lambda: (_ for _ in ()).throw(
    AssertionError("禁止云端回落")
)
_local_result = asyncio.run(_real_local_host._extract_riven_from_image(W._PING_PNG))
check(
    "模式快照：损坏状态真实extract只本地停止，零模型",
    _local_result.get("_local_ocr", {}).get("state") == "fixture_stop"
    and _local_stop.recognitions == 1
    and _mode_snapshot(_snapshot_panel(True, _SnapshotLocal({"ok": False, "enabled": False})))[
        "blocked"
    ],
)

for _bad in (None, [], "not-a-state", 42):
    _local = _SnapshotLocal()
    _local.value = _bad
    _ss = _mode_snapshot(_snapshot_panel(True, _local))
    check(
        "模式快照：非结构本地状态未知而不猜云端 " + repr(_bad),
        _ss["mode"] == "unknown"
        and _ss["revision"] == ""
        and _ss["blocked"]
        and _ss["basis"]["local_state"] == "unavailable"
        and _local.reads == 1,
    )
_broken_local = _SnapshotLocal(boom=True)
_broken_result = _ct(_snapshot_panel(True, _broken_local), "vision_routes")
check(
    "模式快照：status异常未知，原文路径密钥不泄漏且只读一次",
    _broken_result["riven_effective_mode"]["mode"] == "unknown"
    and _broken_result["riven_effective_mode"]["blocked"]
    and _broken_local.reads == 1
    and "secret-model-dir" not in json.dumps(_broken_result)
    and "sk-sensitive" not in json.dumps(_broken_result)
    and all(
        not row.get("runtime_active", True)
        for row in _broken_result["routes"]
        if row["route"] in {"riven", "line", "line_recheck"}
    ),
)

_stable_local = _SnapshotLocal(
    {
        "ok": True,
        "enabled": False,
        "revision": 7,
        "busy": False,
        "model_dir": "/private/secret-model-dir",
    }
)
_stable_panel = _snapshot_panel(
    True, _stable_local, api_key="sk-hidden", endpoint="https://secret-api"
)
_first = _mode_snapshot(_stable_panel)
_stable_local.value.update(busy=True, checked_at="2099-01-01", message="sk-message")
_stable_panel.p.cfg.update(api_key="sk-another", endpoint="https://new-secret-api")
_stable_panel.p.edits = {"riven_single_ocr": False, "local_enabled": True}
_stable_panel.p.orig = {"riven_single_ocr": False}
_repeat = _mode_snapshot(_stable_panel)
check(
    "模式快照：忙碌/时间/凭据/端点/草稿不改变模式修订且不泄漏",
    _first == _repeat
    and not any(
        token in json.dumps(_repeat)
        for token in ("secret-model-dir", "sk-", "secret-api", "checked_at", "model_dir")
    ),
)
_stable_local.value["revision"] += 1
_local_rev = _mode_snapshot(_stable_panel)
_stable_panel.p.cfg["vision_provider_id_riven"] = "next-riven"
_config_rev = _mode_snapshot(_stable_panel)
_stable_panel.p.cfg["vision_routes_isolated"] = False
_isolated_rev = _mode_snapshot(_stable_panel)
check(
    "模式快照：本地修订、所用渠道配置与隔离标记各自改变修订",
    len(
        {
            _first["revision"],
            _local_rev["revision"],
            _config_rev["revision"],
            _isolated_rev["revision"],
        }
    )
    == 4,
)
_stable_panel.p.context.providers.clear()
_missing_channel = _mode_snapshot(_stable_panel)
check(
    "模式快照：渠道缺失只阻塞、不改选择与修订",
    _missing_channel["mode"] == "single"
    and _missing_channel["blocked"]
    and _missing_channel["reason_code"] == "channel_unavailable"
    and _missing_channel["revision"] == _isolated_rev["revision"],
)

_empty = _snapshot_panel(True, vision_provider_id_riven="", vision_provider_id="snapshot-riven")
_empty_mode = _mode_snapshot(_empty)
check(
    "模式快照：单模型留空不借兼容渠道，保持single并阻塞",
    _empty_mode["mode"] == "single" and _empty_mode["blocked"],
)
_empty.p.cfg["riven_single_ocr"] = False
_empty_routes = _ct(_empty, "vision_routes")
check(
    "模式快照：隔离双路主读留空不乱继承",
    _empty_routes["riven_effective_mode"]["mode"] == "dual"
    and _empty_routes["riven_effective_mode"]["blocked"]
    and not next(row for row in _empty_routes["routes"] if row["route"] == "riven")["available"],
)

_closed_local = _SnapshotLocal({"ok": True, "enabled": True, "revision": 3, "closed": True})
_closed_mode = _mode_snapshot(_snapshot_panel(True, _closed_local))
check(
    "模式快照：本地服务关闭仍local并标阻塞",
    _closed_mode["mode"] == "local" and _closed_mode["blocked"],
)
_closed_panel = _snapshot_panel(True, _SnapshotLocal())
_closed_panel.close()
_closed_before = _closed_panel.p.local_ocr.reads
_closed_result = _ct(_closed_panel, "vision_routes")
check(
    "模式快照：面板已关闭拒绝读取且零模型",
    _closed_result.get("status") == "error"
    and _closed_panel.p.local_ocr.reads == _closed_before
    and all(p.calls == 0 for p in _closed_panel.p.context.providers.values()),
)

_changing = _snapshot_panel(True, _SnapshotLocal())
_get_provider = _changing.p.context.get_provider_by_id


def _change_during_lookup(pid):
    _changing.p.cfg.update(riven_single_ocr=False, vision_provider_id_riven="next-riven")
    return _get_provider(pid)


_changing.p.context.get_provider_by_id = _change_during_lookup
_changed_response = _ct(_changing, "vision_routes")
_changed_mode = _changed_response["riven_effective_mode"]
check(
    "模式快照：读途中配置改变返回unknown，路由仍来自冻结配置且status仅一次",
    _changed_mode["mode"] == "unknown"
    and _changed_mode["revision"] == ""
    and _changed_mode["blocked"]
    and _changing.p.local_ocr.reads == 1
    and next(row for row in _changed_response["routes"] if row["route"] == "riven")["configured_id"]
    == "snapshot-riven"
    and all(p.calls == 0 for p in _changing.p.context.providers.values()),
)


_invalid_route = _snapshot_panel(
    True, vision_provider_id_riven={"key": "sk-nested-secret", "path": "/private/local-secret"}
)
_invalid_result = _ct(_invalid_route, "vision_routes")
check(
    "模式快照：损坏渠道字段不公开嵌套密钥或路径，不猜其它模式",
    _invalid_result["riven_effective_mode"]["mode"] == "single"
    and _invalid_result["riven_effective_mode"]["blocked"]
    and "sk-nested-secret" not in json.dumps(_invalid_result)
    and "/private/local-secret" not in json.dumps(_invalid_result)
    and all(p.calls == 0 for p in _invalid_route.p.context.providers.values()),
)


_partial_dual = _snapshot_panel(
    False, vision_provider_id_riven="missing-riven", vision_provider_id_line="snapshot-riven"
)
_partial_mode = _mode_snapshot(_partial_dual)
_bad_partial = _snapshot_panel(
    False,
    vision_routes_isolated=False,
    vision_provider_id_riven={"key": "sk-bad-partial"},
    vision_provider_id_line="snapshot-riven",
)
_bad_partial_mode = _mode_snapshot(_bad_partial)
check(
    "模式快照：双路只缺主读而窄读可用时保持dual、不宣称必停止",
    _partial_mode["mode"] == _bad_partial_mode["mode"] == "dual"
    and not _partial_mode["blocked"]
    and not _bad_partial_mode["blocked"],
)
_bad_state = _mode_snapshot(_snapshot_panel(True, _SnapshotLocal({"ok": True, "enabled": None})))
_bad_flag = _mode_snapshot(_snapshot_panel("true"))
check(
    "模式快照：异常本地字段或云端开关未知，不猜能否停止或回退",
    _bad_state["mode"] == _bad_flag["mode"] == "unknown"
    and _bad_state["revision"] == _bad_flag["revision"] == "",
)


class _FlippingLocal(_SnapshotLocal):
    def status(self):
        value = {"ok": True, "enabled": self.reads > 0, "revision": self.reads}
        self.reads += 1
        return value


_flipping = _FlippingLocal()
_flipping_mode = _mode_snapshot(_snapshot_panel(True, _flipping))
check(
    "模式快照：后一次status会变值仍只消费同一次读数",
    _flipping.reads == 1
    and _flipping_mode["mode"] == "single"
    and _flipping_mode["basis"]["local_state"] == "disabled"
    and _flipping_mode["basis"]["local_revision"] == 0,
)


_inherit = _route_rows(_route_panel({"vision_provider_id": "shared"}, {"shared": _Prov("shared")}))
check(
    "专用留空按真实层级继承",
    all(row["provider_ids"] == ["shared"] for key, row in _inherit.items() if key != "line_recheck")
    and _inherit["line_recheck"]["source_mode"] == "disabled"
    and not _inherit["line_recheck"]["provider_ids"]
    and _inherit["riven"]["source_mode"] == "inherit_compat"
    and _inherit["line"]["source_mode"] == "inherit_riven"
    and _inherit["scan"]["source_mode"] == "inherit_compat",
)
for _route, _key in (
    ("compat", "vision_provider_id"),
    ("riven", "vision_provider_id_riven"),
    ("scan", "vision_provider_id_scan"),
    ("line_recheck", "vision_provider_id_line_recheck"),
):
    _other = _Prov("other-vision")
    _p = _route_panel({_key: "missing"}, {"other-vision": _other})
    _rows = _route_rows(_p)
    _res = _ct(_p, "vision_live", route=_route)
    check(
        f"失效专用 {_route} 不向自动候选回落",
        not _rows[_route]["available"]
        and _rows[_route]["source_mode"] == "explicit_unavailable"
        and not _res["ok"]
        and _res["attempted"] == 0
        and not _res["sent"]
        and _res["not_sent_reason"] == "no_candidates"
        and _other.calls == 0,
    )

_line_main = _Prov("main")
_line_p = _route_panel(
    {"vision_provider_id_riven": "main", "vision_provider_id_line": "missing"},
    {"main": _line_main},
)
_line_rows = _route_rows(_line_p)
_line_res = _ct(_line_p, "vision_live", route="line")
check(
    "窄读失效按真实查找分支回落紫卡主读",
    _line_rows["line"]["fallback"]
    and _line_rows["line"]["source_mode"] == "fallback_riven"
    and _line_rows["line"]["provider_ids"] == ["main"]
    and _line_res["ok"]
    and _line_main.calls == 1,
)
_independent = _Prov("line")
_p = _route_panel(
    {"vision_provider_id_riven": "missing", "vision_provider_id_line": "line"},
    {"line": _independent},
)
_rows = _route_rows(_p)
_res = _ct(_p, "vision_live", route="line")
check(
    "紫卡主读空不遮蔽独立窄读可用性",
    not _rows["riven"]["available"]
    and _rows["line"]["available"]
    and _res["ok"]
    and _independent.calls == 1,
)
for _same_object in (True, False):
    _one = _Prov("same-model-id")
    _two = _one if _same_object else _Prov("same-model-id")
    _rows = _route_rows(
        _route_panel(
            {"vision_provider_id_riven": "main-config", "vision_provider_id_line": "line-config"},
            {"main-config": _one, "line-config": _two},
        )
    )
    check(
        f"显式窄读即使模型 ID 相同仍不误判回落（同对象={_same_object}）",
        _rows["line"]["source_mode"] == "explicit" and not _rows["line"]["fallback"],
    )

for _route, _calls in (
    ("compat", [1, 1, 1, 0, 0]),
    ("riven", [1, 0, 0, 0, 0]),
    ("line", [1, 0, 0, 0, 0]),
    ("scan", [1, 1, 1, 0, 0]),
):
    _providers = {f"vision-{i}": _Prov(f"vision-{i}", boom=RuntimeError("401")) for i in range(5)}
    _p = _route_panel(providers=_providers)
    _res = _ct(_p, "vision_live", route=_route)
    check(
        f"{_route} 真调遵循首路与渠道方法调用上限",
        [p.calls for p in _providers.values()] == _calls
        and _res["attempted"] == sum(_calls)
        and len(_res["attempts"]) == sum(_calls),
        str(_res),
    )
    if _route == "scan":
        _limits = _res["route_info"]["limits"]
        check(
            "识卡元数据区分主读4、分区1、标题2及旧伤害行函数",
            _limits["runtime_provider_cap"] == 4
            and _limits["runtime_selected_count"] == 4
            and _limits["focus_provider_cap"] == 1
            and _limits["title_provider_cap"] == 2
            and not _limits["legacy_damage_rows_active"]
            and _limits["live_max_tries"] == 3
            and _limits["live_provider_call_cap"] == 3
            and _limits["live_count_unit"] == "provider_text_chat_call",
        )

for _invalid in ("unknown", "SCAN", [], {}, 0, True):
    _probe = _Prov("vision-probe")
    _p = _route_panel(providers={"vision-probe": _probe})
    _res = _ct(_p, "vision_live", route=_invalid)
    check(
        f"无效 route 发送前拒绝 {_invalid!r}",
        _res.get("status") == "error"
        and _res["attempted"] == 0
        and not _res["sent"]
        and not _p.p.context.lookups
        and _probe.calls == 0,
        str(_res),
    )

_secret = "sk-route-private-key"
_endpoint = "https://private.example/v1/chat/completions"
_p = _route_panel(
    providers={
        "vision-probe": _Prov(
            "vision-probe",
            boom=RuntimeError(f"401 Authorization Bearer {_secret} endpoint={_endpoint}"),
        )
    }
)
_res = _ct(_p, "vision_live")
check(
    "真调异常仅回传错误类型与状态码，不回显密钥或 endpoint",
    not _res["ok"]
    and "401" in _res["detail"]
    and _secret not in json.dumps(_res)
    and _endpoint not in json.dumps(_res),
    str(_res),
)
_p = _route_panel(providers={"vision-probe": _Prov("vision-probe", reply=f"{_secret} {_endpoint}")})
_res = _ct(_p, "vision_live")
check(
    "真调非空响应不泄露模型原文",
    _res["ok"] and _secret not in json.dumps(_res) and _endpoint not in json.dumps(_res),
)


async def _route_cancel_checks():
    class Waiting(_Prov):
        async def text_chat(self, **kw):
            self.calls += 1
            entered.set()
            await asyncio.Event().wait()

    entered = asyncio.Event()
    first, later = Waiting("vision-first"), _Prov("vision-later")
    panel = _route_panel(providers={first.pid: first, later.pid: later})

    async def body():
        return {"target": "vision_live", "route": "scan"}

    panel._body = body
    task = asyncio.create_task(panel.conntest())
    await entered.wait()
    busy = await panel.conntest()
    _check_call_audit(busy)
    check(
        "已有真调时拒绝额外渠道方法调用",
        busy["not_sent_reason"] == "test_busy" and first.calls == 1,
    )

    async def route_body():
        return {"target": "vision_routes"}

    panel._body = route_body
    resolved = await panel.conntest()
    check(
        "真调占锁时五角色解析仍有结果且不追加任何渠道调用",
        len(resolved.get("routes", [])) == 6
        and resolved.get("attempted") == 0
        and first.calls == 1
        and later.calls == 0,
    )
    panel._body = body
    task.cancel()
    result = (await asyncio.gather(task, return_exceptions=True))[0]
    check(
        "取消真调保持取消状态、释放锁且不发后路",
        isinstance(result, asyncio.CancelledError)
        and not panel._test_lock.locked()
        and first.calls == 1
        and later.calls == 0,
    )
    first.boom = RuntimeError("unused")

    # 首路失败期间停用面板：后路仍不得发送。
    class Closing(_Prov):
        async def text_chat(self, **kw):
            self.calls += 1
            panel.close()
            raise RuntimeError("401")

    closer = Closing("vision-first")
    panel = _route_panel(providers={closer.pid: closer, later.pid: later})
    panel._body = body
    result = await panel.conntest()
    _check_call_audit(result)
    check(
        "首路失败后停用不发送后路",
        result["attempted"] == 1
        and result["not_sent_reason"] == "panel_closed"
        and later.calls == 0,
    )


asyncio.run(_route_cancel_checks())

for _boom, _expected in ((asyncio.TimeoutError(), "timeout"), (RuntimeError("401"), "error")):
    _p = _route_panel(providers={"vision-only": _Prov("vision-only", boom=_boom)})
    _res = _ct(_p, "vision_live", route="riven")
    check(
        f"首路异常可审计 {_expected}",
        not _res["ok"] and _res["attempts"][0]["status"] == _expected and _res["attempted"] == 1,
    )


# 解析异常按任务隔离；异常原文可能含凭据，返回类型而不透传。
class _BrokenRoutePlugin(_RoutePlugin):
    def _scan_vision_providers(self):
        raise RuntimeError(f"{_secret} {_endpoint}")


_broken = W.WebPanel(_BrokenRoutePlugin(providers={"vision-good": _Prov("vision-good")}), PLUGIN)
_rows = _route_rows(_broken)
_res = _ct(_broken, "vision_live", route="scan")
check(
    "单任务 selector 异常不影响其余解析且不发模型、不泄露异常原文",
    not _rows["scan"]["available"]
    and all(_rows[route]["available"] for route in ("compat", "riven", "line"))
    and _res["attempted"] == 0
    and not _res["sent"]
    and _secret not in json.dumps(_rows) + json.dumps(_res)
    and _endpoint not in json.dumps(_rows) + json.dumps(_res),
)
_empty, _ok, _unused = _Prov("vision-empty", reply=""), _Prov("vision-ok"), _Prov("vision-unused")
_p = _route_panel(providers={p.pid: p for p in (_empty, _ok, _unused)})
_res = _ct(_p, "vision_live", route="scan")
check(
    "空响应后逐个回落、成功后未发送列表可审计",
    _res["ok"]
    and _res["attempted"] == 2
    and [row["status"] for row in _res["attempts"]] == ["empty", "ok"]
    and _res["not_sent_provider_ids"] == ["vision-unused"]
    and _res["not_sent_reason"] == "success_stop"
    and _unused.calls == 0,
)
_many = {f"vision-{i}": _Prov(f"vision-{i}", boom=RuntimeError("401")) for i in range(5)}
_res = _ct(_route_panel(providers=_many), "vision_live", route="scan")
check(
    "识卡渠道方法调用上限后未调用渠道可审计且不包含运行期前4外的渠道",
    _res["not_sent_provider_ids"] == ["vision-3"]
    and _res["not_sent_reason"] == "budget_limit"
    and _many["vision-4"].calls == 0,
)


# fake 模拟 SDK 在一次方法调用内多次尝试；面板不得把方法次数等同 HTTP 次数。
class _RetryingProvider(_Prov):
    async def text_chat(self, **kw):
        self.calls += 1
        self.sdk_attempts = 3
        return type("R", (), {"completion_text": "OK"})()


_retrying = _RetryingProvider("vision-retrying")
_res = _ct(_route_panel(providers={_retrying.pid: _retrying}), "vision_live")
check(
    "一次渠道调用含 SDK 内部多次尝试时，真实 HTTP 次数仍为未知",
    _res["attempted"] == _retrying.calls == 1
    and _retrying.sdk_attempts == 3
    and _res["actual_http_requests"] is None,
)


_png = _b64.b64decode(W._PING_PNG.split(",", 1)[1])
check(
    "★ 探测图是合法 PNG 且宽高 >10（qwen-vl-ocr 拒收 ≤10 像素）",
    _png[:8] == b"\x89PNG\r\n\x1a\n" and min(_st.unpack(">II", _png[16:24])) > 10,
)

# ---- 8. 页面 / 接线 ----
html = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")
check("★ 页面不用 innerHTML（订阅条件是群友输入的文本）", "innerHTML" not in html)
low = html.lower()
check(
    "★ body / script 结束标签各只出现 1 次（AstrBot 替换第一处 body 结束标签注入接口，"
    "注释里写了就会截断脚本 —— 10-16 线上事故）",
    low.count("</body") == 1 and low.count("</script") == 1 and low.count("</html") == 1,
    f"body={low.count('</body')} script={low.count('</script')}",
)
check("真正的 body 结束标签在 script 结束标签之后", low.index("</script") < low.index("</body"))
check(
    "页面调用的端点都已注册", all(f'"{ep}"' in html for ep in ("overview", "refresh", "conntest"))
)
_engine_task = html.split("function engineTask(d) {", 1)[1].split(
    "async function engineStatus()", 1
)[0]
check(
    "伤害引擎显示支持的四个平台、主机平台、远程状态和本机端口提示",
    'engineDownloadHint: "platforms"' in html
    and '"engine.page.platforms", "支持 Linux x86_64 / arm64、macOS arm64 和 Windows x86_64' in html
    and all(
        key in _engine_task
        for key in ('"engine.page.host"', '"engine.state.remote_configured"', '"set_port"')
    ),
)
check(
    "伤害引擎显示双语升级入口，已装且不可升级时禁用入口",
    all(text in _engine_task for text in ("d.upgrade_available", '"import_upgrade"', '"upgrade"'))
    and 'templateText("engine.action." + action, {})' in _engine_task
    and all(
        text in html
        for text in (
            '["engine.action.upgrade", "升级引擎", "Upgrade engine"]',
            '["engine.action.import_upgrade", "导入并升级", "Import and upgrade"]',
            '["engine.state.upgrade", "本机引擎有可安装的更新"',
        )
    )
    and re.search(r"install\.disabled\s*=.*\(!upgrade\s*&&\s*\(d\.installed", _engine_task)
    is not None,
)
check("页面目录名不含 ops（开源打包会按 ops 段排除）", "ops" not in Path("pages/sdjk").parts)
i18n = json.loads((ROOT / ".astrbot-plugin/i18n/zh-CN.json").read_text(encoding="utf-8"))
check(
    "新旧宿主均可读取本地化面板标题",
    i18n["views"]["00-sdjk"]["title"]
    == i18n["pages"]["sdjk"]["title"]
    == next(v["title"] for v in edition.PROFILE["views"] if v["name"] == "00-sdjk"),
)
host_schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
check(
    "宿主表单遮罩引擎令牌与代理",
    all(host_schema[k].get("secret") is True for k in ("proxy", "damage_engine_token")),
)
for key in (
    "worldsource",
    "render_mode",
    "scan_detail_mode",
    "damage_engine_mode",
    "damage_engine_network_policy",
):
    field = host_schema[key]
    check(
        f"宿主选项名称与说明逐项匹配 {key}",
        len(field["options"]) == len(field["labels"]) == len(field["subtitles"])
        and all(field["labels"] + field["subtitles"]),
    )

main_src = (ROOT / "main.py").read_text(encoding="utf-8")
check(
    "main.py 通过当前视图包注册面板",
    "BUNDLE.panel(self, PLUGIN_NAME)" in main_src
    and "routes=self._views.web_routes(self)" in main_src,
)


# ---- 9. 依赖与资源（2026-10-16 维护者要求：面板里能下载需要的依赖）----
check(
    "版本比较 >=", W._satisfies("12.3.0", ">=", "12.3") and not W._satisfies("11.0.0", ">=", "12.3")
)
_rq = Path(tempfile.mkdtemp(prefix="_tmp_webpanel_req_"))
try:
    (_rq / "requirements.txt").write_text(
        "httpx>=0.27\npillow>=999   # 注释\nno-such-pkg-sdjk\n\n# 整行注释\n", encoding="utf-8"
    )
    rows = {r["name"]: r for r in W.deps_status(_rq / "requirements.txt")}
    check("deps：已装且满足", rows["httpx"]["ok"] and rows["httpx"]["installed"])
    check("deps：版本过低判不满足", rows["pillow"]["installed"] and not rows["pillow"]["ok"])
    check(
        "deps：未安装判缺失",
        rows["no-such-pkg-sdjk"]["installed"] == "" and not rows["no-such-pkg-sdjk"]["ok"],
    )
    check("deps：注释 / 空行不算包", len(rows) == 3)
finally:
    import shutil as _sh

    _sh.rmtree(_rq, ignore_errors=True)
check(
    "deps：真实 requirements.txt 能解析出 httpx 与 pillow",
    {r["name"] for r in W.deps_status()} >= {"httpx", "pillow"},
)

# 安装依赖：走 AstrBot 的 pip_installer（注入假模块），参数是插件自己的 requirements.txt
import types as _types  # noqa: E402

_calls = []


class _Pip:
    def __init__(self, boom=None):
        self.boom = boom

    async def install(self, **kw):
        _calls.append(kw)
        if self.boom:
            raise self.boom


_pkg = _types.ModuleType("astrbot")
_core = _types.ModuleType("astrbot.core")
_core.pip_installer = _Pip()
_pkg.core = _core
with _patch.dict(sys.modules, {"astrbot": _pkg, "astrbot.core": _core}):
    r = asyncio.run(_panel().deps_install())
check(
    "★ 安装依赖走 AstrBot pip_installer + 插件 requirements.txt",
    r.get("ok") and _calls == [{"requirements_path": str(W.REQUIREMENTS)}],
    str(r) + str(_calls),
)
check("安装后提示重载插件", "重载插件" in r.get("detail", ""))

_core.pip_installer = _Pip(RuntimeError("隔离安装失败"))
with _patch.dict(sys.modules, {"astrbot": _pkg, "astrbot.core": _core}):
    r = asyncio.run(_panel().deps_install())
check(
    "pip_installer 失败给出说明、不抛",
    r.get("ok") is False
    and r.get("diagnostic") == "RuntimeError"
    and "RuntimeError" in r.get("detail", "")
    and "隔离安装失败" not in str(r)
    and _calls == [{"requirements_path": str(W.REQUIREMENTS)}] * 2,
    str(r) + str(_calls),
)

# 显式令导入抛 ModuleNotFoundError（ImportError 子类），不依赖宿主是否安装 AstrBot。
# 不能直接在恢复真实模块后调用，否则真实 AstrBot 环境会实际执行 pip。
with _patch.dict(sys.modules, {"astrbot.core": None}):
    r = asyncio.run(_panel().deps_install())
check(
    "没有 pip_installer 的环境给出说明、不抛",
    r.get("status") == "error"
    and "没有提供依赖安装接口" in r.get("message", "")
    and len(_calls) == 2,
    str(r),
)

# 字库优先级：用户目录里的中文字体 > 随包子集（原先反了，下载的完整字库永远用不上）
from core import render as _R  # noqa: E402

_sub = next((p for p in _R._Fonts.PACKED if "Subset-Regular" in p.name and p.exists()), None)
if _sub is not None:
    _fd = Path(tempfile.mkdtemp(prefix="_tmp_webpanel_font_"))
    try:
        _mine = _fd / "Mine-Regular.otf"
        _mine.write_bytes(_sub.read_bytes())
        _old = _R._Fonts.PACKED
        _R._Fonts.PACKED = [p for p in _old if "Subset" in p.name]  # 模拟市场包：只有子集
        try:
            f = _R._Fonts(user_dirs=[_fd])
        finally:
            _R._Fonts.PACKED = _old
        check("★ 用户字体目录里的中文字体优先于随包子集", f.regular == _mine, str(f.regular))
    finally:
        _sh.rmtree(_fd, ignore_errors=True)

    async def _dl():
        from unittest.mock import AsyncMock

        with tempfile.TemporaryDirectory(prefix="sdjk-font-panel-") as directory:
            pf = _panel()
            renderer = _R.ImageRenderer(Path(directory) / "cards")
            pf.p.renderer = renderer
            install = AsyncMock(return_value={"active_version": "1.0.0"})
            pf.p.asset_packs = type("PackManager", (), {})()
            pf.p.asset_packs.install_pack = install
            pf.p.asset_packs.status = lambda: {"packs": []}
            pf._body = AsyncMock(return_value={})
            r0 = await pf.font_download()
            r1 = await pf.font_download()
            await pf._font_task
            check(
                "下载任务启动且进行中不重复启动", r0["started"] is True and r1["started"] is False
            )
            install.assert_awaited_once_with("fonts-sc-enhanced")
            check("按钮共用资产安装任务且保留轮询状态", pf.font_job["state"] == "done")
            check("安装无需写用户字体目录", not renderer.user_font_dir.exists())

    asyncio.run(_dl())
else:
    print("[SKIP] 没有随包子集字体，跳过字库相关用例")


def _review_enhanced_font_library():
    with tempfile.TemporaryDirectory(prefix="sdjk-font-library-") as directory:
        root = Path(directory)
        renderer = _R.ImageRenderer(root / "cards")
        raw = _sub.read_bytes()
        faces = {slot: (f"NotoSansCJKsc-{slot.title()}.otf", raw) for slot in ("regular", "bold")}
        user = root / "selected.otf"
        user.write_bytes(raw)
        panel = _panel()
        for count in range(3):
            renderer.fonts = _R._Fonts(
                prefer_regular=user if count >= 1 else None,
                prefer_bold=user if count >= 2 else None,
                enhanced=("1.0.0", faces),
                system=False,
            )
            # 夹具用随包字体字节模拟已验证快照，成员身份由 Regular/Bold 插槽决定。
            expected = {
                faces[slot][0]: (
                    slot == "regular" and count < 1,
                    slot == "bold" and count < 2,
                    True,
                )
                for slot in faces
            }
            by_file = {
                row["file"]: (row["regular"], row["bold"], row.get("read_only"))
                for row in panel._font_library(renderer)
                if row["origin"] == "enhanced"
            }
            check(
                f"缺口-3 覆盖 {count} 槽后仍列两个只读增强成员", by_file == expected, str(by_file)
            )


if _sub is not None:
    _review_enhanced_font_library()
check(
    "缺口-3 字体总览的中英文文案采用 3,500 一级字和业务字",
    "6763 字" not in html
    and "3,500 个一级通用规范汉字" in html
    and "3,500 common Han characters and card vocabulary" in html,
)

p9 = _panel()
p9.close()
check(
    "停用后依赖 / 字库接口也拒绝",
    asyncio.run(p9.font_download()).get("status") == "error"
    and asyncio.run(p9.resources()).get("status") == "error",
)
check(
    "页面调用的新端点都已注册",
    all(f'"{ep}"' in html for ep in ("resources", "deps_install", "font_download")),
)


async def _font_shutdown_checks():
    import ast
    from types import SimpleNamespace
    from unittest.mock import patch

    import httpx

    # 编译真实卸载方法及异常回调，避开 AstrBot 宿主依赖。
    tree = ast.parse(main_src)
    methods = [
        f
        for c in tree.body
        if isinstance(c, ast.ClassDef)
        for f in c.body
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
        and f.name in ("terminate", "_log_task_death")
    ]
    cls = ast.ClassDef(name="Host", bases=[], keywords=[], body=methods, decorator_list=[])
    scope = {
        "asyncio": asyncio,
        "logger": W.logger,
        "cancel_background_task": W.cancel_background_task,
    }
    exec(
        compile(
            ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])),
            str(ROOT / "main.py"),
            "exec",
        ),
        scope,
    )

    async def nop():
        pass

    for timeout_case in (False, True):
        with tempfile.TemporaryDirectory(prefix="wf-font-stop-") as directory:
            fdir = Path(directory)
            gates = {
                k: asyncio.Event()
                for k in ("old_started", "new_started", "closing", "cleanup", "finish")
            }
            closed, panels = [], []
            cancelled = asyncio.Event()

            class Stream(httpx.AsyncByteStream):
                def __init__(self, label):
                    self.label = label

                async def __aiter__(self):
                    yield b"x" * (256 * 1024)
                    gates[self.label + "_started"].set()
                    await gates["finish"].wait()

                async def aclose(self):
                    if self.label == "old":
                        gates["closing"].set()
                        await gates["cleanup"].wait()
                    closed.append(self.label)

            def make_panel(label):
                host = scope["Host"]()
                host.cfg = {"allow_private_urls": True}
                host.renderer = SimpleNamespace(user_font_dir=fdir)
                host.client = SimpleNamespace(close=nop)
                host.push = SimpleNamespace(stop=nop)
                panel = W.WebPanel(host, PLUGIN)
                host._panel = panel
                panel._fonts_state = lambda: {}

                async def body():
                    return {"url": "https://fonts.example/font.ttf"}

                async def respond(request):
                    return httpx.Response(200, stream=Stream(label))

                panel._body = body
                panel._http_factory = lambda **kw: httpx.AsyncClient(
                    transport=httpx.MockTransport(respond), **kw
                )
                panels.append(panel)
                return host, panel

            async def background():
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cancelled.set()
                    raise

            real_wait = asyncio.wait

            async def bounded_wait(tasks, timeout):
                check("字体与后台任务使用同一5秒收尾边界", timeout == 5)
                if timeout_case and old._cleanup in tasks:
                    await asyncio.wait_for(gates["closing"].wait(), 5)
                    return await real_wait(tasks, timeout=0)
                return await real_wait(tasks, timeout=timeout)

            host, old = make_panel("old")
            stopping = None
            try:
                with (
                    patch.object(W.WebPanel, "_check_cjk_font", return_value=""),
                    patch.object(asyncio, "wait", bounded_wait),
                ):
                    started = await old.font_import_url()
                    await asyncio.wait_for(gates["old_started"].wait(), 1)
                    repeated = await old.font_import_url()
                    check(
                        "导入下载中重复点击不新建任务",
                        started.get("started") and repeated.get("status") == "error",
                    )
                    old_part = set(fdir.glob("*.part"))
                    host._auto_task = asyncio.create_task(background())
                    await asyncio.sleep(0)
                    stopping = asyncio.create_task(host.terminate())
                    await asyncio.wait_for(cancelled.wait(), 1)
                    check("等待字体清理前其它后台任务已取消", host._auto_task.done())
                    old.close()  # 幂等关闭不能二次取消正在等待的连接清理。
                    await asyncio.sleep(0)
                    check("重复关闭不打断慢连接清理", not old._font_task.done())
                    if timeout_case:
                        await asyncio.wait_for(stopping, 1)
                        check(
                            "慢清理达到边界后卸载返回",
                            not old._font_task.done() and "old" not in closed,
                        )
                        _, new = make_panel("new")
                        await new.font_import_url()
                        await asyncio.wait_for(gates["new_started"].wait(), 1)
                        new_part = set(fdir.glob("*.part")) - old_part
                        check(
                            "重载同名字体使用独立临时文件",
                            len(old_part) == 1 and len(new_part) == 1,
                        )
                        gates["cleanup"].set()
                        await asyncio.gather(old._font_task, return_exceptions=True)
                        check(
                            "旧取消清理不删除新下载临时文件",
                            all(path.exists() for path in new_part)
                            and not any(path.exists() for path in old_part),
                        )
                        gates["finish"].set()
                        await new._font_task
                        check(
                            "超时后新实例同名下载仍完成",
                            new.font_job["state"] == "done" and (fdir / "font.ttf").exists(),
                        )
                    else:
                        check(
                            "卸载等待字体连接和临时文件释放",
                            not stopping.done() and old_part and "old" not in closed,
                        )
                        gates["cleanup"].set()
                        await asyncio.wait_for(stopping, 1)
                        check(
                            "卸载返回时正常取消已清理完成",
                            old._font_task.cancelled()
                            and "old" in closed
                            and not list(fdir.glob("*.part")),
                        )
                    check("下载收尾不留下临时文件", not list(fdir.glob("*.part")))
            finally:
                for gate in gates.values():
                    gate.set()
                tasks = [panel._font_task for panel in panels if panel._font_task is not None]
                if stopping is not None:
                    tasks.append(stopping)
                await asyncio.gather(*tasks, return_exceptions=True)


asyncio.run(_font_shutdown_checks())


async def _font_import_close_during_validation():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch

    for phase in ("body", "dns"):
        for close_while_waiting in (False, True):
            with tempfile.TemporaryDirectory(prefix="wf-font-validate-") as directory:
                panel = W.WebPanel(
                    SimpleNamespace(
                        renderer=SimpleNamespace(user_font_dir=Path(directory)),
                        cfg={"allow_private_urls": phase == "body"},
                    ),
                    PLUGIN,
                )
                entered, release = asyncio.Event(), asyncio.Event()

                async def pause():
                    entered.set()
                    await release.wait()

                async def body():
                    if phase == "body":
                        await pause()
                    return {"url": "https://fonts.example/font.ttf"}

                async def reason(url):
                    await pause()
                    return ""

                panel._body = body
                panel._fonts_state = lambda: {}
                worker = AsyncMock()
                with (
                    patch.object(panel_fonts, "private_url_reason", reason),
                    patch.object(panel, "_import_worker", worker),
                ):
                    request = asyncio.create_task(panel.font_import_url())
                    try:
                        await asyncio.wait_for(entered.wait(), 1)
                        if close_while_waiting:
                            panel.close()
                        release.set()
                        response = await request
                        if panel._font_task is not None:
                            await panel._font_task
                        if close_while_waiting:
                            check(
                                f"字体导入等待{phase}期间停用后不启动任务",
                                response.get("status") == "error"
                                and panel._font_task is None
                                and panel.font_job["state"] == "idle"
                                and worker.await_count == 0,
                                str(response),
                            )
                        else:
                            check(
                                f"字体导入等待{phase}后仍启用则正常启动",
                                response.get("started") is True and worker.await_count == 1,
                                str(response),
                            )
                    finally:
                        release.set()
                        await asyncio.gather(request, return_exceptions=True)
                        if panel._font_task is not None:
                            await asyncio.gather(panel._font_task, return_exceptions=True)


asyncio.run(_font_import_close_during_validation())


# ---- 10. 设置 / 订阅操作（2026-10-16 维护者定：面板要能调整，不能比配置页还少）----
_schema = W.load_schema()
check(
    f"{len(WEB_SCHEMA_FIELDS)} 个 schema 字段登记完整",
    len(WEB_SCHEMA_FIELDS) == (61 if edition.MODERN else 53) and set(_schema) == WEB_SCHEMA_FIELDS,
    f"缺少={sorted(WEB_SCHEMA_FIELDS - _schema.keys())} 新增={sorted(_schema.keys() - WEB_SCHEMA_FIELDS)}",
)
check("schema 读得到 17 项以上", len(_schema) >= 17, str(len(_schema)))
check("RELOAD_KEYS 都是 schema 里的键", W.RELOAD_KEYS <= set(_schema))
check(
    "coerce：bool / int / list / options",
    W.coerce_setting({"type": "bool"}, True) is True
    and W.coerce_setting({"type": "int"}, "30") == 30
    and W.coerce_setting({"type": "list"}, "1, 2，3") == ["1", "2", "3"]
    and W.coerce_setting({"type": "string", "options": ["a", "b"]}, "b") == "b",
)
for _bad, _spec in (
    (1, {"type": "bool"}),
    ("x", {"type": "int"}),
    (-1, {"type": "int"}),
    ("c", {"type": "string", "options": ["a", "b"]}),
):
    try:
        W.coerce_setting(_spec, _bad)
        check(f"coerce 拒绝 {_bad!r}", False)
    except ValueError:
        check(f"coerce 拒绝 {_bad!r}", True)


class _Conf(dict):
    saved = 0

    def save_config(self):
        _Conf.saved += 1


class _Groups:
    def __init__(self):
        self.d = {}

    def get(self, umo):
        return {"push": False, "quiet": False, **self.d.get(umo, {})}

    def all(self):
        return self.d

    async def set_switch(self, umo, key, value):
        self.d.setdefault(umo, {})[key] = value

    def pause_of(self, umo):
        p = self.d.get(umo, {}).get("push_pause")
        return dict(p) if isinstance(p, dict) else None

    async def set_pause(self, umo, info):
        rec = self.d.setdefault(umo, {})
        if info is None:
            rec.pop("push_pause", None)
        else:
            rec["push_pause"] = dict(info)


class _SubStore(_Store):
    async def remove(self, pred):
        before = len(self._s)
        self._s = [x for x in self._s if not pred(x)]
        return before - len(self._s)


ps10 = _panel()
ps10.p.cfg = {"render_mode": "image", "page_size": 12, "proxy": ""}
ps10.p._config = _Conf(ps10.p.cfg)
ps10.p.render_mode, ps10.p.page_size = "image", 12
ps10.p.push.interval = 45
ps10.p.context = type(
    "C", (), {"get_all_providers": staticmethod(lambda: [_Prov("a/vl"), _Prov("b/chat")])}
)
st10 = asyncio.run(ps10.settings())
keys10 = [f["key"] for g in st10["groups"] for f in g["fields"]]
check(
    "★ 设置页覆盖 schema 全部配置项（面板自用键除外）、无重复",
    sorted(keys10) == sorted(set(_schema) - W.PANEL_ONLY_KEYS) and len(keys10) == len(set(keys10)),
)
check("面板自用键都在 schema 里", W.PANEL_ONLY_KEYS <= set(_schema))
check("设置页带渠道列表（select_provider 用）", st10["providers"] == ["a/vl", "b/chat"])
check("渠道项标 provider", any(f["provider"] for g in st10["groups"] for f in g["fields"]))
check("没有平台管理器时检测结果为空、不抛", st10["platform_info"]["detected"] == [])
check(
    "平台专属项都在 schema 里、平台名都有显示名",
    set(W.FIELD_PLATFORMS) <= set(_schema)
    and all(x in W.PLATFORM_LABELS for v in W.FIELD_PLATFORMS.values() for x in v),
)
_plat_of = {f["key"]: f["platforms"] for g in st10["groups"] for f in g["fields"]}
check(
    "设置项带适用平台（通用项为空）",
    _plat_of["qq_merge_image_actions"] == ["qq_official"] and _plat_of["render_mode"] == [],
)


for _key in ("qq_price_detail_url", "qq_price_cover_url"):
    _template = "https://cards.example/items/{slug}"
    check(
        f"{_key} 默认留空，仅在 QQ 官方设置中显示，支持固定域名的 HTTPS 路径",
        _schema[_key]["default"] == ""
        and _plat_of[_key] == ["qq_official"]
        and W.coerce_setting(_schema[_key], _template, key=_key) == _template,
    )
    try:
        W.coerce_setting(_schema[_key], "https://{slug}.example", key=_key)
    except ValueError:
        check(f"{_key} 拒绝可变域名", True)
    else:
        check(f"{_key} 拒绝可变域名", False)


async def _asset_route_checks():
    import io

    from test_asset_packs import PACK, Fixture, pack, reply

    with tempfile.TemporaryDirectory() as temp:
        f = Fixture(Path(temp))
        one, two = pack("1.0.0"), pack("2.0.0")
        panel = _panel()
        panel.p.cfg = f.settings

        class AssetConfig(dict):
            def save_config(self):
                pass

        panel.p._config = AssetConfig()
        panel.p.asset_packs = f.manager
        start_index = len(got)
        assert panel.register(_Ctx())
        api = {route.rsplit("/", 1)[1]: handler for route, handler, _, _ in got[start_index:]}
        stat = api["asset_packs_status"]
        install = api["asset_pack_install"]
        rollback = api["asset_pack_rollback"]
        upload = api["asset_pack_import"]
        save = api["settings_save"]
        check("已注册资产状态端点可返回空清单", (await stat())["packs"] == [])
        f.add(one)

        body = {}

        async def read_body():
            return body

        panel._body = read_body
        query = {"pack_id": PACK, "validate_only": "1"}
        panel._query_pairs = lambda: query.items()

        class Upload:
            def __init__(self, data):
                self.stream = io.BytesIO(data)
                self.requests = []

            async def read(self, size):
                self.requests.append(size)
                return self.stream.read(size)

        class SyncUpload(Upload):
            def read(self, size):
                self.requests.append(size)
                return self.stream.read(size)

        uploaded = None
        multipart_reads = []

        async def read_upload():
            multipart_reads.append(True)
            return uploaded

        panel._upload_file = read_upload
        for invalid, code in (("../other", "invalid_pack_id"), ("unknown", "unknown_pack")):
            query["pack_id"] = invalid
            check(
                f"上传拒绝包 ID {invalid}，无需解析 multipart",
                (await upload())["error"] == code and not multipart_reads,
            )
        query["pack_id"] = PACK
        f.publish({"pack_id": PACK})
        check(
            "上传先拒绝非法随包清单，避免暂存上传体",
            (await upload())["error"] == "invalid_manifest" and not multipart_reads,
        )
        f.publish()
        check(
            "空清单先拒绝离线导入，避免暂存上传体",
            (await upload())["error"] == "unknown_pack" and not multipart_reads,
        )
        f.add(one)
        check("上传缺文件时返回稳定错误", (await upload())["error"] == "missing_file")
        body = {"pack_id": PACK, "url": "https://elsewhere.test"}
        check("安装拒绝额外 URL", (await install())["error"] == "invalid_request")
        body = {"pack_id": PACK, "retry": 1}
        check("安装拒绝非布尔 retry", (await install())["error"] == "invalid_retry")
        body = {"pack_id": "../other"}
        check("回退拒绝非法 ID", (await rollback())["error"] == "invalid_pack_id")
        body = {"pack_id": PACK}
        check("无历史版本时回退返回稳定错误", (await rollback())["error"] == "no_previous_version")

        start, release = asyncio.Event(), asyncio.Event()
        origin = one[0]["download_urls"][0]

        async def blocked(req, private):
            start.set()
            await release.wait()
            return reply(one[1])

        f.responses[origin] = blocked
        first = await install()
        await start.wait()
        body = {"pack_id": PACK, "retry": True}
        second = await install()
        check(
            "已注册安装与重试接口并发合并同一任务",
            first["state"] == second["state"] == "running"
            and first["job_id"] == second["job_id"]
            and f.calls == [origin],
        )
        release.set()
        await f.manager.install_pack(PACK)
        f.add(one, two)
        uploaded = Upload(two[1])
        query["validate_only"] = "2"
        reads_before = len(multipart_reads)
        check(
            "上传拒绝无效只验参数且无需解析 multipart",
            (await upload())["error"] == "invalid_request"
            and len(multipart_reads) == reads_before
            and not uploaded.requests,
        )
        query["validate_only"] = "1"
        checked = await upload()
        check(
            "只验接口返回摘要、成员数和归档大小并按块消费，指针不变",
            checked["archive_sha256"] == two[0]["archive_sha256"]
            and checked["members"] == len(two[2])
            and checked["archive_bytes"] == len(two[1])
            and uploaded.requests
            and all(n == W.ASSET_BLOCK for n in uploaded.requests)
            and (await stat())["packs"][0]["active_version"] == "1.0.0",
        )
        query.pop("validate_only")
        uploaded = Upload(two[1])
        check("正式导入处理完整上传流并激活", (await upload())["active_version"] == "2.0.0")
        body = {"pack_id": PACK}
        check("回退已注册接口切换活动版", (await rollback())["active_version"] == "1.0.0")
        # 4.30 的页面桥禁止上传端点带 ?，仅允许规范名称触发当前版本校验。
        current = (await stat())["packs"][0]
        check(
            "资源页从随包清单读取目标名、上限与摘要",
            current["target_filename"] == f"{PACK}-2.0.0.zip"
            and current["target_sha256"] == two[0]["archive_sha256"]
            and current["target_max_bytes"] == two[0]["archive_max_bytes"]
            and not current["release_tag"].startswith("http"),
        )
        query.clear()
        for filename in ("", "../other-2.0.0.zip", "unknown-2.0.0.zip", f"{PACK}-1.0.0.zip"):
            uploaded = Upload(two[1])
            uploaded.filename = filename
            result = await upload()
            check(
                "无查询串上传拒绝未知或非目标版本 " + filename,
                "error" in result and not uploaded.requests,
            )
        uploaded = Upload(one[1])
        uploaded.filename = current["target_filename"]
        check(
            "改名无法通过摘要校验，当前版本保留",
            "error" in await upload() and (await stat())["packs"][0]["active_version"] == "1.0.0",
        )
        uploaded = Upload(two[1])
        uploaded.filename = current["target_filename"]
        check(
            "无查询串上传通过完整校验后才能激活",
            (await upload())["active_version"] == "2.0.0" and bool(uploaded.requests),
        )
        check("桥接离线导入可回退", (await rollback())["active_version"] == "1.0.0")
        query["pack_id"] = PACK

        for validate in (True, False):
            if validate:
                query["validate_only"] = "1"
            else:
                query.pop("validate_only")
            uploaded = SyncUpload(two[1])
            try:
                result = await upload()
            except TypeError as exc:
                result = {"error": str(exc)}
            expected_version = "1.0.0" if validate else "2.0.0"
            check(
                f"Quart 同步上传分块{'只验' if validate else '导入'}",
                result.get("archive_sha256") == two[0]["archive_sha256"]
                and uploaded.requests
                and all(n == W.ASSET_BLOCK for n in uploaded.requests)
                and (await stat())["packs"][0]["active_version"] == expected_version,
                str(result),
            )

        body = {
            "changes": {
                "asset_auto_download": False,
                "asset_mirror_base_url": "https://mirror.test/assets/",
            }
        }
        saved = await save()
        check(
            "配置保存后热生效且不需重载",
            not saved["need_reload"]
            and (await stat())["asset_auto_download"] is False
            and f.settings["asset_mirror_base_url"] == "https://mirror.test/assets",
        )
        body = {
            "changes": {"asset_auto_download": True, "asset_mirror_base_url": "http://mirror.test"}
        }
        check(
            "非法镜像阻止整个设置保存",
            (await save())["status"] == "error" and not f.settings["asset_auto_download"],
        )
        body = {"changes": {"asset_auto_download": True, "asset_mirror_base_url": ""}}
        with _patch.object(AssetConfig, "save_config", side_effect=OSError("disk")):
            check(
                "宿主保存失败后资产设置与运行配置保持原值",
                (await save())["status"] == "error"
                and not f.settings["asset_auto_download"]
                and f.settings["asset_mirror_base_url"] == "https://mirror.test/assets",
            )

        opened, release_upload = asyncio.Event(), asyncio.Event()

        async def stalled_upload():
            opened.set()
            await release_upload.wait()
            return Upload(two[1])

        panel._upload_file = stalled_upload
        pending = asyncio.create_task(upload())
        await opened.wait()
        panel.close()
        release_upload.set()
        check("解析上传挂起时停用，恢复后拒绝操作", (await pending)["status"] == "error")
        results = await asyncio.gather(stat(), install(), rollback(), upload())
        check("停用后四个已注册资产接口均关闭", all(row["status"] == "error" for row in results))
        await f.manager.close()


asyncio.run(_asset_route_checks())


async def _asset_import_query_checks():
    from types import SimpleNamespace
    from urllib.parse import parse_qsl

    from test_asset_packs import PACK, Fixture, pack

    class QuartArgs:
        def __init__(self, pairs):
            self.values = {}
            for key, value in pairs:
                self.values.setdefault(key, []).append(value)

        def get(self, key, default=None):
            return self.values.get(key, [default])[0]

        def lists(self):
            return self.values.items()

    class StarletteParams:
        def __init__(self, pairs):
            self.pairs = pairs

        def multi_items(self):
            return self.pairs

    class PluginQuery:
        def __init__(self, pairs):
            self.pairs = pairs

        def get(self, key, default=None):
            return dict(self.pairs).get(key, default)

        def keys(self):
            return dict(self.pairs).keys()

        def getlist(self, key):
            return [value for name, value in self.pairs if name == key]

    with tempfile.TemporaryDirectory() as temp:
        fixture = Fixture(Path(temp))
        fixture.add(pack("1.0.0"))
        panel = _panel()
        panel.p.asset_packs = fixture.manager
        reads = 0

        async def read_files():
            nonlocal reads
            reads += 1
            return {}

        class QuartRequest:
            @property
            def files(self):
                return read_files()

        for host in ("Quart", "AstrBot/Starlette", "AstrBot/PluginMultiDict"):
            for extra, error, expected_reads in (
                ("&validate_only=", "invalid_request", 0),
                ("&validate_only=1&validate_only=", "invalid_request", 0),
                ("&foo=1", "invalid_request", 0),
                (f"&pack_id={PACK}", "invalid_request", 0),
                ("", "missing_file", 1),
                ("&validate_only=1", "missing_file", 1),
            ):
                reads = 0
                pairs = parse_qsl(f"pack_id={PACK}{extra}", keep_blank_values=True)
                if host == "Quart":
                    request = QuartRequest()
                    request.args = QuartArgs(pairs)
                    modules = {"astrbot.api.web": None, "quart": SimpleNamespace(request=request)}
                else:
                    request = SimpleNamespace(query=PluginQuery(pairs), files=read_files)
                    if host == "AstrBot/Starlette":
                        request.query_params = StarletteParams(pairs)
                    modules = {"astrbot.api.web": SimpleNamespace(request=request)}
                with _patch.dict(sys.modules, modules):
                    result = await panel.asset_pack_import()
                check(
                    f"{host} 资产导入查询 {extra or '缺省'}",
                    result.get("error") == error and reads == expected_reads,
                    f"error={result.get('error')}, multipart={reads}",
                )
        await fixture.manager.close()


asyncio.run(_asset_import_query_checks())
_asset_html = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")
check(
    "设置 schema 默认值与英文映射",
    _schema["asset_auto_download"]["default"] is (not edition.MODERN)
    and _schema["asset_mirror_base_url"]["default"] == ""
    and '"asset_auto_download": ["Automatically download registered asset packs"' in _asset_html
    and '"asset_mirror_base_url": ["Asset pack HTTPS mirror"' in _asset_html,
)


class _Inst:
    def __init__(self, name):
        self._name = name

    def meta(self):
        return type("M", (), {"name": self._name})()


ps10.p.context.platform_manager = type(
    "PM",
    (),
    {
        "get_insts": staticmethod(
            lambda: [_Inst("webchat"), _Inst("telegram"), _Inst("qq_official"), _Inst("telegram")]
        )
    },
)
ps10.p.cfg["panel_platforms"] = ["slack", "不存在的平台"]
st10b = asyncio.run(ps10.settings())
check(
    "已启用平台按显示顺序去重、忽略 webchat",
    st10b["platform_info"]["detected"] == ["qq_official", "telegram"],
    str(st10b["platform_info"]["detected"]),
)
check("手动选择只保留认识的平台", st10b["platform_info"]["choice"] == ["slack"])
check(
    "设置页有聊天平台面板（自动 / 手动 / 显示全部）",
    "function platformPanel()" in _html
    and 'mode(false, "自动（按 AstrBot 已启用的平台）")' in _html
    and "showAllPlat" in _html
    # b17：设置页只列非识图键，平台过滤照旧
    and 'g.fields.filter((f) => scopeOf(f.key) === "settings" && fieldShown(f))' in _html,
)


def _save(panel, changes):
    async def _b():
        return {"changes": changes}

    panel._body = _b
    return asyncio.run(panel.settings_save())


r = _save(
    ps10, {"render_mode": "text", "page_size": "20", "push_interval": 15, "proxy": "http://x:1"}
)
check(
    "保存：写回配置对象并落盘",
    _Conf.saved == 1
    and ps10.p._config["render_mode"] == "text"
    and ps10.p._config["page_size"] == 20,
    str(r),
)
check(
    "★ 即时生效：render_mode / page_size / 推送间隔（最小 15）同步到运行中实例",
    ps10.p.render_mode == "text"
    and ps10.p.page_size == 20
    and ps10.p.push.interval == 15
    and ps10.p.cfg["proxy"] == "http://x:1",
)
check("需重载的项单独报出", r["need_reload"] == ["proxy"], str(r))
r = _save(ps10, {"render_mode": "html"})
check(
    "非法取值整批拒绝、不落盘",
    r.get("status") == "error" and _Conf.saved == 1 and ps10.p.render_mode == "text",
)
r = _save(ps10, {"no_such_key": 1})
check("未知配置项被拒", r.get("status") == "error")
st_zone = next(
    f
    for g in asyncio.run(ps10.settings())["groups"]
    for f in g["fields"]
    if f["key"] == "display_timezone"
)
check(
    "显示时区默认跟随系统，下拉支持非整点偏移",
    st_zone["value"] == "system" and "UTC+05:45" in st_zone["options"],
)
r = _save(ps10, {"display_timezone": "UTC-03:30"})
ps10._query = lambda _key, default: default
ov_zone = asyncio.run(ps10.overview())["display_timezone"]
check(
    "显示时区保存即时同步面板和推送",
    r["need_reload"] == []
    and ps10.p.cfg["display_timezone"] == ps10.p.push.display_timezone == "UTC-03:30"
    and ov_zone == {"name": "", "offset_minutes": -210},
)
check(
    "显示时区拒绝非法偏移，保留原值",
    _save(ps10, {"display_timezone": "UTC+25:00"}).get("status") == "error"
    and ps10.p.cfg["display_timezone"] == "UTC-03:30",
)
ps10.p._config = None
check("拿不到配置对象时给说明", _save(ps10, {"page_size": 10}).get("status") == "error")


def _initial_language_checks():
    """首次同步只成功一次，读回配置后仍保留后来设置的语种。"""
    with tempfile.TemporaryDirectory(prefix="wf-panel-first-language-") as td:
        target = Path(td) / "config.json"

        class Config(dict):
            fail = False
            writes = 0

            def save_config(self):
                if self.fail:
                    raise OSError("mock disk failure")
                target.write_text(json.dumps(self), encoding="utf-8")
                self.writes += 1

        def panel_with(conf):
            panel = _panel()
            panel.p.cfg = dict(conf)
            panel.p._config = conf
            return panel

        def initial(panel, language, **extra):
            async def body():
                return {"initial_language": language, **extra}

            panel._body = body
            return asyncio.run(panel.settings_save())

        flag = W.PANEL_LANGUAGE_INITIALIZED
        key = W.PANEL_LANGUAGE
        config = Config(default_language="cn")
        p = panel_with(config)
        check(
            "首次语言：未保存时返回空偏好，不写配置",
            (first := asyncio.run(p.panel_language()))["language"] == ""
            and first["sync_card_language"] is True
            and [
                (row["id"], row["config_value"], row["html_lang"])
                for row in first["available_locales"]
            ]
            == [("zh", "cn", "zh-CN"), ("en", "en", "en")]
            and first["dictionary_version"] == "1"
            and not config.writes,
        )
        check(
            "首次语言：非法选项或混入普通设置均拒绝",
            initial(p, "zh").get("status") == "error"
            and initial(p, "en", changes={"page_size": 10}).get("status") == "error"
            and _save(p, {key: ""}).get("status") == "error"
            and not config.writes,
        )
        config.fail = True
        check(
            "首次语言：写入失败不消耗首次选择，配置与运行态都回滚",
            initial(p, "en").get("status") == "error"
            and config == p.p.cfg == {"default_language": "cn"}
            and not target.exists(),
        )
        config.fail = False
        result = initial(p, "en")
        check(
            "首次语言：界面语种、卡片语种和完成状态一笔落盘且即时生效",
            result == {"saved": ["default_language", key], "need_reload": [], key: "en"}
            and p.p.cfg
            == json.loads(target.read_text(encoding="utf-8"))
            == {"default_language": "en", key: "en", flag: True},
        )
        check(
            "默认卡片语种之后可单独保存",
            _save(p, {"default_language": "cn"})["saved"] == ["default_language"]
            and asyncio.run(p.panel_language())["language"] == "en",
        )
        reopened = panel_with(Config(json.loads(target.read_text(encoding="utf-8"))))
        check(
            "首次语言：重载读回界面偏好，迟到的首选不覆盖任一语种",
            (preference := asyncio.run(reopened.panel_language()))["language"] == "en"
            and not preference["sync_card_language"]
            and initial(reopened, "cn") == {"saved": [], "need_reload": [], key: "en"}
            and reopened.p.cfg["default_language"] == "cn"
            and not reopened.p._config.writes,
        )
        check(
            "右上角界面语言切换可以保存，卡片语种独立",
            _save(reopened, {"default_language": "en"})["saved"] == ["default_language"]
            and _save(reopened, {key: "cn"})["saved"] == [key]
            and reopened.p.cfg["default_language"] == "en"
            and json.loads(target.read_text(encoding="utf-8"))[key] == "cn",
        )
        manual = panel_with(Config(default_language="en", **{flag: True}))
        check(
            "旧版已完成卡片设置：只补存界面语种",
            (preference := asyncio.run(manual.panel_language()))["language"] == ""
            and not preference["sync_card_language"]
            and initial(manual, "cn")["saved"] == [key]
            and manual.p.cfg["default_language"] == "en"
            and _save(manual, {flag: False}).get("status") == "error",
        )
        dropdown = panel_with(Config(default_language="cn"))
        check(
            "首次从右上角选语言也可同步两项",
            _save(dropdown, {key: "en"})["saved"] == ["default_language", key]
            and dropdown.p.cfg["default_language"] == "en",
        )


_initial_language_checks()


def _settings_numeric_boundary_checks():
    """真实保存入口：数值非法时整批拒绝，磁盘、配置对象和运行态均不变。"""
    with tempfile.TemporaryDirectory(prefix="wf-settings-numeric-") as td:
        target = Path(td) / "config.json"

        class Config(dict):
            saved = 0

            def save_config(self):
                target.write_text(json.dumps(self, allow_nan=False), encoding="utf-8")
                self.saved += 1

        panel = _panel()
        original = {
            "render_mode": "image",
            "page_size": 12,
            "http_timeout": 15,
            "push_interval": 45,
            "scan_cooldown": 15,
            "text_chunk_limit": 0,
        }
        panel.p.cfg = dict(original)
        panel.p._config = Config(original)
        panel.p.render_mode, panel.p.page_size, panel.p.push.interval = "image", 12, 45
        target.write_text(json.dumps(original), encoding="utf-8")
        disk = target.read_bytes()
        invalid = [
            (key, value)
            for key in ("page_size", "http_timeout", "push_interval")
            for value in (0, -1, "0", float("nan"), float("inf"), float("-inf"), "NaN", "Inf")
        ] + [("push_interval", 14), ("text_chunk_limit", 199), ("text_chunk_limit", -1)]
        for key, value in invalid:
            result = _save(panel, {"render_mode": "text", key: value})
            check(
                f"数值越界整批拒绝且不写盘/不改运行态：{key}={value!r}",
                result.get("status") == "error"
                and panel.p._config.saved == 0
                and dict(panel.p._config) == original
                and panel.p.cfg == original
                and target.read_bytes() == disk
                and (panel.p.render_mode, panel.p.page_size, panel.p.push.interval)
                == ("image", 12, 45),
                str(result),
            )
        legal = {
            "page_size": 1,
            "http_timeout": 1,
            "push_interval": 15,
            "scan_cooldown": 0,
            "text_chunk_limit": 0,
        }
        result = _save(panel, legal)
        stored = json.loads(target.read_text(encoding="utf-8"))
        check(
            "数值下限和合法 0 可保存并生效",
            result.get("saved") == sorted(legal)
            and panel.p._config.saved == 1
            and all(stored[k] == v and panel.p.cfg[k] == v for k, v in legal.items())
            and panel.p.page_size == 1
            and panel.p.push.interval == 15,
            str(result),
        )
        result = _save(panel, {"text_chunk_limit": 200})
        check(
            "手动文字分段下限 200 可保存",
            result.get("saved") == ["text_chunk_limit"]
            and json.loads(target.read_text(encoding="utf-8"))["text_chunk_limit"] == 200,
        )


_settings_numeric_boundary_checks()


async def _settings_save_failure_checks():
    """真实保存入口：失败改动不能混进下一次无关的成功保存。"""
    from types import SimpleNamespace

    with tempfile.TemporaryDirectory(prefix="wf-settings-rollback-") as td:
        target = Path(td) / "config.json"

        class Config(dict):
            mode = "ok"
            calls = 0

            def save_config(self):
                self.calls += 1
                if self.mode == "before_write":
                    raise OSError(f"fixture write failed: {self.get('proxy')}")
                target.write_text(json.dumps(self, ensure_ascii=False), encoding="utf-8")
                if self.mode == "after_write":
                    raise OSError("host raised after writing")

        old = {
            "render_mode": "image",
            "page_size": 12,
            "proxy": "",
            "vision_provider_id": None,
            "untouched": ["keep"],
        }
        conf = Config(old)
        conf.save_config()
        untouched = conf["untouched"]
        host = SimpleNamespace(
            _config=conf,
            cfg=dict(old),
            render_mode="image",
            page_size=12,
            context=SimpleNamespace(get_all_providers=lambda: []),
        )
        panel = W.WebPanel(host, PLUGIN)

        async def post(changes):
            async def body():
                return {"changes": changes}

            panel._body = body
            return await panel.settings_save()

        conf.mode = "before_write"
        failed = await post(
            {
                "proxy": "https://failed-setting.example.com",
                "page_size": 20,
                "vision_provider_id": "failed-channel",
                "wiki_intro": False,
            }
        )
        check(
            "设置写盘失败：返回错误且没有成功字段",
            failed.get("status") == "error"
            and "saved" not in failed
            and "failed-setting.example.com" not in repr(failed),
        )
        check("设置写盘失败：恢复原有键及原本为None的值", dict(conf) == old)
        check("设置写盘失败：移除本次新增键", "wiki_intro" not in conf)
        check("设置写盘失败：保留非本次字段与其对象", conf["untouched"] is untouched)
        check("设置写盘失败：保留宿主配置对象身份", host._config is conf)
        check("设置写盘失败：运行配置快照不变", host.cfg == old)
        check("设置写盘失败：运行属性不变", host.render_mode == "image" and host.page_size == 12)
        check("设置写盘前失败：磁盘仍是原配置", json.loads(target.read_text()) == old)
        settings_view = await panel.settings()
        shown = {f["key"]: f["value"] for g in settings_view["groups"] for f in g["fields"]}
        check("设置写盘失败：设置页仍显示原值", shown["proxy"] is None and shown["page_size"] == 12)

        conf.mode = "ok"
        saved = await post({"render_mode": "text"})
        expected = {**old, "render_mode": "text"}
        check(
            "失败后无关保存：只报告本次成功键",
            saved == {"saved": ["render_mode"], "need_reload": []},
        )
        check("失败后无关保存：先前失败改动不会落盘", json.loads(target.read_text()) == expected)
        check("失败后无关保存：持久配置与运行快照一致", dict(conf) == host.cfg == expected)

        saved = await post({"wiki_intro": False, "page_size": 24})
        check(
            "正常混合保存：原有和新增键均成功",
            saved == {"saved": ["page_size", "wiki_intro"], "need_reload": []},
        )
        check(
            "正常混合保存：落盘并即时生效",
            json.loads(target.read_text()) == host.cfg
            and host.page_size == 24
            and conf["wiki_intro"] is False,
        )

        # 插件不能借 save_config 推断宿主的写盘阶段；仅保证本次内存改动可回滚。
        # 若宿主先写盘再报错，不应为「恢复」再调用一次可能继续失败的写盘操作。
        before_partial = dict(conf)
        before_calls = conf.calls
        conf.mode = "after_write"
        partial = await post({"proxy": "https://host-wrote-before-error.example.com"})
        check(
            "宿主写盘后抛错：仍返回错误",
            partial.get("status") == "error" and "saved" not in partial,
        )
        check("宿主写盘后抛错：仍恢复本次内存键", dict(conf) == host.cfg == before_partial)
        check(
            "宿主写盘后抛错：不声称能回滚宿主文件",
            json.loads(target.read_text())["proxy"]
            == "https://host-wrote-before-error.example.com",
        )
        check("设置失败回滚：不额外触发宿主保存", conf.calls == before_calls + 1)


asyncio.run(_settings_save_failure_checks())


async def _settings_private_policy_checks():
    """保存入口与社区消费入口对同一内网开关的解释必须一致；HTTP 只用 Mock。"""
    from types import SimpleNamespace

    import httpx

    class Config(dict):
        fail = False

        def save_config(self):
            if self.fail:
                raise OSError("simulated disk error")

    async def post(panel, changes):
        async def body():
            return {"changes": changes}

        panel._body = body
        return await panel.settings_save()

    async def setup(allowed):
        requests = []

        def transport(request):
            requests.append(str(request.url))
            return httpx.Response(200, json={"synthetic": True})

        client = W.WarframeClient(community_base="http://127.0.0.1/old", allow_private_urls=allowed)
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        conf = Config(allow_private_urls=allowed, community_data_url=client.community_base)
        host = SimpleNamespace(_config=conf, cfg=dict(conf), client=client)
        return W.WebPanel(host, PLUGIN), client, conf, requests

    panel, client, conf, _ = await setup(False)
    try:
        old_key = panel._data_test_key()
        saved = await post(panel, {"de_prefer_ipv6": True})
        check(
            "DE IPv6 默认关，面板保存即生效且旧探测缓存失效",
            _schema["de_prefer_ipv6"]["default"] is False
            and saved == {"saved": ["de_prefer_ipv6"], "need_reload": []}
            and client.de_prefer_ipv6 is True
            and conf["de_prefer_ipv6"] is True
            and panel._data_test_key() != old_key,
        )
        await post(panel, {"de_prefer_ipv6": False})
        await post(panel, {"de_prefer_ipv6": "false"})
        check(
            "关闭恢复原策略，字符串不误开启",
            client.de_prefer_ipv6 is False
            and conf["de_prefer_ipv6"] is False
            and panel._data_test_key() == old_key,
        )
    finally:
        await client.close()

    urls = ("https://unused.example.com/synthetic.json",)
    for old, new in ((True, False), (False, True)):
        panel, client, conf, requests = await setup(old)
        try:
            if old:
                private_key = (
                    "community:synthetic.json|" + client.community_base + "/synthetic.json|private"
                )
                await client._community_json(urls)
                check(
                    "内网开关：合法旧快照已进入缓存",
                    await client.cache.get(private_key) is not None,
                )
                requests.clear()
            result = await post(panel, {"allow_private_urls": new})
            check(
                f"内网开关{old}→{new}：保存后无需重载",
                result == {"saved": ["allow_private_urls"], "need_reload": []},
            )
            check(
                f"内网开关{old}→{new}：cfg与社区客户端即时一致",
                panel.p.cfg["allow_private_urls"] is new and client.allow_private_urls is new,
            )
            payload = await client._community_json(urls)
            check(
                f"内网开关{old}→{new}：社区实际采用新策略",
                (payload is not None) is new and len(requests) == int(new),
            )
            if not new:
                check(
                    "关闭内网后：已有缓存仍不能绕过地址禁止",
                    await client.cache.get(private_key) is not None
                    and payload is None
                    and requests == [],
                )

            conf.fail = True
            failed = await post(panel, {"allow_private_urls": old})
            check(f"内网开关失败{new}→{old}：返回错误", failed.get("status") == "error")
            check(
                f"内网开关失败{new}→{old}：客户端和配置策略均不变",
                client.allow_private_urls is new
                and panel.p.cfg["allow_private_urls"] is new
                and conf["allow_private_urls"] is new,
            )
        finally:
            await client.close()

    panel, client, _, _ = await setup(False)
    try:
        generation = client._community_generation
        for value, delta in ((True, 1), (True, 1), (False, 2)):
            await post(panel, {"wfhelper_valence": value})
            check(
                f"面板 WFHelper={value} 仅在切换时递增来源代次到 +{delta}",
                client.wfhelper_valence is value
                and client._community_generation == generation + delta,
            )
    finally:
        await client.close()

    # 同批改来源和策略，JSON键顺序不影响生效；从未外发使用旧策略的请求。
    for new, policy_first in ((False, False), (False, True), (True, False), (True, True)):
        panel, client, _, requests = await setup(not new)
        try:
            url = "http://127.0.0.2/new"
            pairs = [("community_data_url", url), ("allow_private_urls", new)]
            changes = dict(reversed(pairs) if policy_first else pairs)
            result = await post(panel, changes)
            payload = await client._community_json(urls)
            label = f"同批来源与内网开关{new}，策略键在{'前' if policy_first else '后'}"
            check(
                label + "：按同批次的新策略接受或拒绝整笔配置",
                (
                    result
                    == {
                        "saved": ["allow_private_urls", "community_data_url"],
                        "need_reload": [],
                        "values": {"community_data_url": url},
                    }
                    and client.community_base == url
                    and client.allow_private_urls is True
                )
                if new
                else (
                    result.get("errors", [{}])[0].get("code") == "field.community_url_not_public"
                    and not result.get("saved")
                    and client.community_base == "http://127.0.0.1/old"
                    and client.allow_private_urls is True
                ),
            )
            check(
                label + "：接受时请求新来源，拒绝时继续请求已保存的来源",
                payload is not None and requests == [client.community_base + "/synthetic.json"],
            )
        finally:
            await client.close()


asyncio.run(_settings_private_policy_checks())

# 订阅：groups 用 get 语义（没记录 = 推送关），操作走不透明 key
s_a = Subscription(
    umo="aiocqhttp:GroupMessage:111222333", platform="pc", event="仲裁", rule="", created_by="1"
)
s_b = Subscription(
    umo="aiocqhttp:GroupMessage:444555666", platform="pc", event="裂缝", rule="", created_by="2"
)
pg = _panel()
pg.p.subs = _SubStore([s_a, s_b])
pg.p.groups = _Groups()
ov = W.subscriptions(pg.p.subs, pg.p.groups)
check(
    "★ 群没有设置记录 ⇒ 推送显示为关（与 GroupStore 默认一致）",
    all(x["push"] is False for x in ov["sessions"]),
)
key_a = next(x["key"] for x in ov["sessions"] if x["umo"].endswith("33"))
check("会话 key 不含原始号码", "111222333" not in key_a)


def _post(panel, name, body):
    async def _b():
        return body

    panel._body = _b
    return asyncio.run(getattr(panel, name)())


r = _post(pg, "group_push", {"key": key_a, "push": True})
check(
    "★ 群推送开关按 key 回查到真实 umo 并写入",
    r.get("push") is True and pg.p.groups.d == {"aiocqhttp:GroupMessage:111222333": {"push": True}},
    str(r),
)
check(
    "未知 key 被拒", _post(pg, "group_push", {"key": "nope", "push": True}).get("status") == "error"
)
check(
    "开关值非 bool 被拒",
    _post(pg, "group_push", {"key": key_a, "push": "1"}).get("status") == "error",
)
r = _post(pg, "sub_remove", {"sid": s_b.sid})
check(
    "★ 删除订阅：只删那一条",
    r.get("removed") == 1 and [x.sid for x in pg.p.subs.all()] == [s_a.sid],
)
check("删除不存在的订阅给提示", _post(pg, "sub_remove", {"sid": s_b.sid}).get("status") == "error")
check(
    "非法 sid 被拒（不进 predicate）",
    _post(pg, "sub_remove", {"sid": "../x"}).get("status") == "error",
)

# ★ 2026-10-17：连续失败「暂停推送」在面板上的展示与手动恢复
pg.p.groups.d["aiocqhttp:GroupMessage:111222333"] = {
    "push": True,
    "push_pause": {
        "since": 1760000000.0,
        "next_try": 1760021600.0,
        "reason": "private-delivery-marker",
        "fails": 5,
    },
}
pg.p.push.groups = pg.p.groups  # 面板的 paused_sessions 回落读 GroupStore
pg.p.subs._s.append(  # 再加一个「未暂停」的会话作对照（444555666 的订阅上面已被删掉）
    Subscription(umo="aiocqhttp:GroupMessage:777888999", platform="pc", event="仲裁", rule="")
)
ov2 = W.subscriptions(pg.p.subs, pg.p.groups)
row_a = next(x for x in ov2["sessions"] if x["umo"].endswith("33"))
row_b = next(x for x in ov2["sessions"] if x["umo"].endswith("99"))
check(
    "★ subscriptions() 每个会话带 paused（since / next_try / reason / fails）",
    isinstance(row_a["paused"], dict)
    and row_a["paused"]["reason_code"] == "delivery_failed"
    and "private-delivery-marker" not in str(row_a["paused"])
    and row_a["paused"]["fails"] == 5
    and row_a["paused"]["since"] == 1760000000.0,
    str(row_a),
)
check("未暂停的会话 paused 为 None", row_b["paused"] is None, str(row_b))
check(
    "paused 的 reason 不含会话号",
    "111222333" not in json.dumps(row_a["paused"], ensure_ascii=False),
)
ps_paused = W.push_state(pg.p.push)
check("★ push_state() 带 paused_sessions", ps_paused.get("paused_sessions") == 1, str(ps_paused))
r = _post(pg, "push_resume", {"key": key_a})
check(
    "★ push_resume 按 key 回查并解除暂停（存档里的 push_pause 清掉）",
    r.get("resumed") is True and pg.p.groups.pause_of("aiocqhttp:GroupMessage:111222333") is None,
    str(r),
)
check(
    "未知 key 的 push_resume 被拒",
    _post(pg, "push_resume", {"key": "nope"}).get("status") == "error",
)
check("push_state 的 paused_sessions 随之归零", W.push_state(pg.p.push)["paused_sessions"] == 0)

pc = _panel()
pc.close()
check(
    "停用后设置 / 订阅操作一律拒绝",
    all(
        asyncio.run(getattr(pc, n)()).get("status") == "error"
        for n in ("settings", "settings_save", "sub_remove", "group_push", "push_resume")
    ),
)

check(
    "★ 页面不用 confirm / alert / prompt（沙箱 iframe 没有 allow-modals，会静默失效）",
    not re.search(r"\b(confirm|alert|prompt)\s*\(", html),
)
check(
    "页面调用的设置 / 订阅端点都已注册",
    all(
        f'"{ep}"' in html
        for ep in ("settings", "settings_save", "sub_remove", "group_push", "push_resume")
    ),
)
check(
    "子菜单的每个视图都有对应区块",
    all(
        f'data-view="{v}"' in html and f'data-go="{v}"' in html
        for v in ("overview", "push", "settings", "vision", "appearance", "data", "maint", "about")
    )
    # b17：「依赖与资源」「连通性」并入「维护」，旧 hash 作为别名仍可打开
    and 'resources: ["maint", "maint-deps"], conn: ["maint", "maint-conn"]' in html
    and 'id="maint-deps"' in html
    and 'id="maint-conn"' in html,
)


# ---- 11. 字库导入 / 选择（2026-10-16 维护者定：字体不限预设一种，支持 URL / 文件导入）----
from core import render as _R2  # noqa: E402

check(
    "safe_font_name：URL 取文件名并清洗",
    W.safe_font_name("https://x.com/a/LXGW%20WenKai.ttf?v=1") == "LXGW_WenKai.ttf",
)
check("safe_font_name：非字体后缀拒绝", W.safe_font_name("https://x.com/a.zip") == "")
check("safe_font_name：路径穿越被剥掉", W.safe_font_name("../../etc/evil.otf") == "evil.otf")
_sub2 = next((p for p in _R2._Fonts.PACKED if "Subset-Regular" in p.name and p.exists()), None)
_dejavu = next(
    (p for p in (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),) if p.exists()), None
)
if _sub2 is not None:
    check("★ 中文字体按字形覆盖判定可用", _R2.pick_cjk_face(_sub2) is not None)
    _old_pref = _R2._PREFERRED_FACE
    _R2._PREFERRED_FACE = ()  # 模拟「族名不认识」的第三方中文字体（霞鹜文楷之类）
    try:
        check(
            "★ 族名不在白名单的中文字体也能被选中（按覆盖）", _R2.pick_cjk_face(_sub2) is not None
        )
    finally:
        _R2._PREFERRED_FACE = _old_pref
    if _dejavu is not None:
        check("★ 不含中文的西文字体被拒（会出方块）", _R2.pick_cjk_face(_dejavu) is None)

    class _Rnd2:
        def __init__(self, d):
            self.cache_dir = d / "cards"
            self.user_font_dir = d / "fonts"
            self.user_font_dir.mkdir(parents=True)
            self.reloads = 0
            self.fonts = None

        appearance_path = property(lambda s: s.cache_dir.parent / "appearance.json")
        load_appearance = _R2.ImageRenderer.load_appearance
        font_kind = lambda s: "subset"  # noqa: E731

        def reload_fonts(self):
            self.reloads += 1
            app = self.load_appearance()
            self.fonts = _R2._Fonts(
                user_dirs=[self.user_font_dir],
                prefer_regular=Path(app["font_regular"]) if app.get("font_regular") else None,
                prefer_bold=Path(app["font_bold"]) if app.get("font_bold") else None,
            )

    _fd2 = Path(tempfile.mkdtemp(prefix="_tmp_webpanel_fontlib_"))
    try:
        pf2 = _panel()
        pf2.p.renderer = _Rnd2(_fd2)
        pf2.p.renderer.reload_fonts()

        # 上传：注入假的上传文件对象
        class _Up:
            def __init__(self, name, data):
                self.filename, self._d = name, data

            async def read(self, n=-1):
                return self._d if n < 0 else self._d[:n]

        def _upload(name, data):
            async def _f():
                return _Up(name, data)

            pf2._upload_file = _f
            return asyncio.run(pf2.font_upload())

        r = _upload("我的字体.otf", _sub2.read_bytes())
        check("上传中文字体成功", r.get("saved") == "我的字体.otf", str(r)[:200])
        r = _upload("我的字体.otf", _sub2.read_bytes())
        check("同名再上传被拒", r.get("status") == "error")
        r = _upload("readme.txt", b"x" * 100000)
        check("非字体后缀被拒", r.get("status") == "error")
        if _dejavu is not None:
            r = _upload("western.ttf", _dejavu.read_bytes())
            check(
                "★ 不含中文的字体上传被拒且不落盘",
                r.get("status") == "error" and not (_fd2 / "fonts" / "western.ttf").exists(),
                str(r),
            )
        check("上传不留 .part", not list((_fd2 / "fonts").glob("*.part")))

        lib = {x["file"]: x for x in asyncio.run(pf2.resources())["fonts"]["library"]}
        mine = lib.get("我的字体.otf")
        check(
            "字体库列出导入的字体（origin=user）", mine and mine["origin"] == "user" and mine["ok"]
        )

        def _sel(slot, fid):
            async def _b():
                return {"slot": slot, "id": fid}

            pf2._body = _b
            return asyncio.run(pf2.font_select())

        r = _sel("both", mine["id"])
        app = json.loads((_fd2 / "appearance.json").read_text(encoding="utf-8"))
        check(
            "★ 设为正文 + 粗体：写 appearance.json 并立即生效",
            app.get("font_regular", "").endswith("我的字体.otf")
            and pf2.p.renderer.fonts.regular.name == "我的字体.otf"
            and pf2.p.renderer.fonts.bold.name == "我的字体.otf",
            str(app),
        )
        lib = {x["file"]: x for x in r["fonts"]["library"]}
        check(
            "字体库标出当前正文 / 粗体",
            lib["我的字体.otf"]["regular"] and lib["我的字体.otf"]["bold"],
        )
        check("未知 id 被拒", _sel("regular", "nope").get("status") == "error")

        s_ = asyncio.run(
            pf2.font_sample.__func__(
                type(
                    "X",
                    (),
                    {
                        "_gone": lambda s: None,
                        "p": pf2.p,
                        "_font_path_of": pf2._font_path_of,
                        "_query": staticmethod(lambda k, d="": mine["id"]),
                    },
                )()
            )
        )
        check(
            "字体样张返回 PNG data URL", str(s_.get("png", "")).startswith("data:image/png;base64,")
        )

        def _del(fid):
            async def _b():
                return {"id": fid}

            pf2._body = _b
            return asyncio.run(pf2.font_delete())

        bundled = next(x for x in lib.values() if x["origin"] == "bundled")
        check("★ 不能删随包字体", _del(bundled["id"]).get("status") == "error" and _sub2.exists())
        r = _del(mine["id"])
        app = json.loads((_fd2 / "appearance.json").read_text(encoding="utf-8"))
        check(
            "★ 删除正在用的字体：清掉选择并回落自动挑选",
            r.get("deleted") == "我的字体.otf"
            and "font_regular" not in app
            and pf2.p.renderer.fonts.regular is not None
            and pf2.p.renderer.fonts.regular.name != "我的字体.otf",
            str(app),
        )

        # URL 导入：MockTransport
        import httpx as _hx  # noqa: E402

        _payload = _sub2.read_bytes()

        def _h(req):
            if req.url.path.endswith("hop.ttf"):  # 公网地址 302 到内网（S4 重定向用例）
                return _hx.Response(302, headers={"Location": "http://127.0.0.1:18702/x.ttf"})
            if req.url.path.endswith("western.ttf") and _dejavu is not None:
                return _hx.Response(200, content=_dejavu.read_bytes())
            return _hx.Response(
                200, content=_payload, headers={"Content-Length": str(len(_payload))}
            )

        pf2._http_factory = lambda **kw: _hx.AsyncClient(
            transport=_hx.MockTransport(_h), **{k: v for k, v in kw.items() if k != "proxy"}
        )

        def _imp(url):
            async def _b():
                return {"url": url}

            async def _run():
                pf2._body = _b
                r0 = await pf2.font_import_url()
                if pf2._font_task:
                    await pf2._font_task
                return r0

            return asyncio.run(_run())

        # 离线也稳定：x.com 视为公网，其余地址走真实内网判定（IP 直写不联网）
        _real_reason = panel_fonts.private_url_reason

        async def _reason(u):
            return "" if "://x.com/" in u else await _real_reason(u)

        panel_fonts.private_url_reason = _reason
        check("URL 非 http(s) 被拒", _imp("file:///etc/passwd").get("status") == "error")
        _r_lo = _imp("http://127.0.0.1:18702/fonts/a.ttf")
        check(
            "★ 字体直链指向本机被拒（\u0041stra S4）",
            _r_lo.get("status") == "error" and "内网" in _r_lo.get("message", ""),
            str(_r_lo),
        )
        _imp("https://x.com/fonts/hop.ttf")
        check(
            "★ 公网地址 302 到内网：下载被拦、不落盘",
            pf2.font_job["state"] == "failed" and not (_fd2 / "fonts" / "hop.ttf").exists(),
            str(pf2.font_job),
        )
        check("URL 不是字体后缀被拒", _imp("https://x.com/a.zip").get("status") == "error")
        r = _imp("https://x.com/fonts/Wenkai.ttf")
        check(
            "★ URL 导入中文字体成功",
            pf2.font_job["state"] == "done" and (_fd2 / "fonts" / "Wenkai.ttf").exists(),
            str(pf2.font_job),
        )
        if _dejavu is not None:
            _imp("https://x.com/fonts/western.ttf")
            check(
                "★ URL 导入不含中文的字体：失败且不落盘",
                pf2.font_job["state"] == "failed" and not (_fd2 / "fonts" / "western.ttf").exists(),
                str(pf2.font_job),
            )
    finally:
        if "_real_reason" in dir():
            panel_fonts.private_url_reason = _real_reason
        _sh.rmtree(_fd2, ignore_errors=True)
check(
    "页面调用的字体端点都已注册",
    all(
        f'"{ep}"' in html
        for ep in ("font_import_url", "font_upload", "font_select", "font_delete", "font_sample")
    ),
)


# ---- 12. 主题（2026-10-16 维护者定：可调颜色 / 背景图 / 角标 + 教程 + 实时预览）----
from PIL import Image as _PI, ImageChops as _IC  # noqa: E402

_R2.apply_theme({})
_td12 = Path(tempfile.mkdtemp(prefix="_tmp_webpanel_theme_"))
try:
    _rr = _R2.ImageRenderer(_td12 / "cards")
    if _rr.available:
        _T, _L, _F = W.PREVIEW_TITLE, W.PREVIEW_LINES, W.PREVIEW_FOOT

        def _img(path):
            im = _PI.open(path).convert("RGB")
            im.load()
            return im

        base = _img(_rr.render(_T, _L, _F))
        _R2.apply_theme({})
        check(
            "★ 默认主题像素级不变（apply_theme({}) 前后同图）",
            _IC.difference(base, _img(_rr.render(_T, _L, _F))).getbbox() is None,
        )
        _amber, _title = _R2.AMBER, list(_R2.TITLE_THEME)
        _R2.apply_theme({"accent": "#5ab0ff", "warn": "#ff0000"})
        check(
            "改强调色：模块常量与派生色一起变",
            _R2.GOLD == (90, 176, 255) and _R2.GOLD_DIM != _R2._THEME_DEFAULTS["GOLD_DIM"],
        )
        check(
            "★ 改强调色：抄进表里的颜色也被替换（TITLE_THEME 等）",
            any(c == (90, 176, 255) for _k, (c, _s) in _R2.TITLE_THEME),
        )
        check(
            "★ 改警示竖条不连带改琥珀（两者默认同值）",
            _R2.WARN_BAR == (255, 0, 0) and _R2.AMBER == _amber,
        )
        themed = _img(_rr.render(_T, _L, _F))
        check("换肤后出图确实不同", _IC.difference(base, themed).getbbox() is not None)
        _R2.apply_theme({})
        check(
            "★ 还原默认后与原图逐像素一致、表也复原",
            _IC.difference(base, _img(_rr.render(_T, _L, _F))).getbbox() is None
            and list(_R2.TITLE_THEME) == _title,
        )
        check(
            "parse_hex_color",
            _R2.parse_hex_color("#A0b1C2") == (160, 177, 194)
            and _R2.parse_hex_color("red") is None,
        )

        # 面板接口
        class _PP12:
            renderer = _rr
            _render_lock = None

        pt = W.WebPanel(_PP12(), "x")

        def _tpost(fn, body):
            async def _b():
                return body

            pt._body = _b
            return asyncio.run(fn())

        meta = asyncio.run(pt.theme())
        check(
            "主题槽位：8 个基础 + 高级类别色",
            sum(1 for x in meta["slots"] if x["group"] == "base") == 8
            and sum(1 for x in meta["slots"] if x["group"] == "adv") >= 10,
        )
        check("每个槽位都写了影响哪里（教程）", all(x["where"] for x in meta["slots"]))
        check("预设含默认", meta["presets"][0]["colors"] == {})

        _legacy_tokens = (
            "[后纪]",
            "[Axi]",
            "Infested",
            "G系",
            "白天",
            "B",
            "3日2时",
            "信500",
            "（3h）",
        )
        _legacy_default = {t: _R2._token_style(t) for t in _legacy_tokens}
        _ivory = next(p["colors"] for p in meta["presets"] if p["key"] == "ivory")
        _R2.apply_theme(_ivory)
        check(
            "象牙：后纪与派系实际 token 跟随深色槽位",
            _R2._token_style("[后纪]")[2] == _R2.RED
            and _R2._token_style("[Axi]")[2] == _R2.RED
            and _R2._token_style("Infested")[3] == _R2.INK_DIM
            and _R2._token_style("G系")[3] == _R2.INK_DIM,
        )
        check(
            "象牙：白天/评级/时长/信用点不再遗留固定亮色",
            _R2._token_style("白天")[3] == _R2.AMBER
            and _R2._token_style("B")[3] == _R2.GREEN
            and _R2._token_style("3日2时")[3] == _R2.BLUE
            and _R2._token_style("信500")[3] == _R2.GOLD
            and _R2._token_style("（3h）")[3] == _R2.TIME_DIM == _R2.GOLD,
        )
        # 浅底上金档与铜档曾只差一点色相，杜卡德 100 与 15/25 档看不出区别。
        _gb = sum((a - b) ** 2 for a, b in zip(_R2.RARITY_GOLD, _R2.RARITY_BRONZE)) ** 0.5
        check("象牙：金档与铜档部件颜色拉开", _gb > 40, f"{_R2.RARITY_GOLD} {_R2.RARITY_BRONZE}")
        # 金档与高亮色互相独立：只改高亮色时金档仍是默认金（面板显示与出图一致），
        # 只改金档时高亮色 / ★ 不动；两个默认值必须不同，换肤按值重建表时才分得开。
        _gold0 = _R2._THEME_DEFAULTS["RARITY_GOLD"]
        check("金档与高亮色默认值不同", _gold0 != _R2._THEME_DEFAULTS["GOLD_BRIGHT"])
        _R2.apply_theme({"highlight": "#c9f1ff"})
        check(
            "只改高亮色：金档部件仍是默认金",
            _R2.RARITY_GOLD == _gold0
            and _R2._SPAN_COLORS["g"] == _gold0
            and _R2._token_style("100杜")[3] == _gold0,
        )
        _R2.apply_theme({"rarity_gold": "#8a6a00"})
        check(
            "只改金档：高亮色不动、金档与古纪芯片跟随",
            _R2.GOLD_BRIGHT == _R2._THEME_DEFAULTS["GOLD_BRIGHT"]
            and _R2._SPAN_COLORS["g"] == (138, 106, 0)
            and _R2.TIER_COLOR["古纪"] == (138, 106, 0),
        )
        _R2.apply_theme({})
        # 连续切换多套预设再恢复默认，防止按值映射或 token 缓存残留上套主题。
        _theme_chain_base = (
            _R2.RARITY_GOLD,
            _R2.GOLD_BRIGHT,
            dict(_R2.TIER_COLOR),
            dict(_R2._SPAN_COLORS),
        )
        for _preset in meta["presets"]:
            _R2.apply_theme(_preset["colors"])
            _expected_gold = (
                _R2.parse_hex_color(_preset["colors"].get("rarity_gold"))
                or _R2._THEME_DEFAULTS["RARITY_GOLD"]
            )
            check(
                "连续换肤：金档及真实价格 token 同步 " + _preset["key"],
                _R2.RARITY_GOLD == _expected_gold
                and _R2._SPAN_COLORS["g"] == _expected_gold
                and _R2._token_style("100杜")[3] == _expected_gold,
            )
        _R2.apply_theme({})
        check(
            "连续换肤后恢复默认：纪元/金档/高亮及span颜色全部还原",
            (_R2.RARITY_GOLD, _R2.GOLD_BRIGHT, dict(_R2.TIER_COLOR), dict(_R2._SPAN_COLORS))
            == _theme_chain_base,
        )
        # 预览样卡的涨跌必须写成真实卡片的「▲12%」：箭头后带空格就不成 token，上下箭头同色。
        _arrows = [t for t in _R2._TOKEN_RE.findall("".join(W.PREVIEW_LINES)) if t[:1] in "▲▼"]
        check("预览样卡：▲/▼ 涨跌按真实写法上色", len(_arrows) == 2, str(_arrows))
        check(
            "象牙切回默认：旧 token 色与图片像素还原",
            {t: _R2._token_style(t) for t in _legacy_tokens} == _legacy_default
            and _IC.difference(base, _img(_rr.render(_T, _L, _F))).getbbox() is None,
        )
        before = _R2.theme_state()["colors"]
        r = _tpost(pt.theme_preview, {"colors": {"panel": "#ff2bd6", "accent": "nothex"}})
        check(
            "★ 预览返回 PNG",
            str(r.get("png", "")).startswith("data:image/png;base64,"),
            str(r)[:120],
        )
        check(
            "★ 预览不改正在生效的主题（套用→渲染→还原）",
            _R2.theme_state()["colors"] == before
            and _R2.PANEL_BG == _R2._THEME_DEFAULTS["PANEL_BG"],
        )
        from io import BytesIO
        from unittest.mock import patch

        from PIL import ImageDraw

        from core import i18n

        def preview_image(result):
            with _PI.open(BytesIO(_b64.b64decode(result["png"].split(",", 1)[1]))) as im:
                return im.convert("RGB")

        _base = preview_image(_tpost(pt.theme_preview, {}))
        for _slot, _color in (("bg", "#ff2bd6"), ("violet", None)):
            _located = _tpost(pt.theme_preview, {"locate": _slot})
            _changed = _IC.difference(_base, preview_image(_located)).getbbox() is not None
            check(
                f"预览定位 {_slot}：返回状态与实际像素变化一致",
                _located.get("locator") == {"slot": _slot, "color": _color}
                and _changed is (_color is not None)
                and _R2.theme_state()["colors"] == before,
            )
        _already_marked = _tpost(pt.theme_preview, {"colors": {"bg": "#ff2bd6"}, "locate": "bg"})
        check(
            "预览定位：槽位已用品红时用亮青高亮", _already_marked["locator"]["color"] == "#00eaff"
        )

        _preview_body = {"colors": {"teal": "#315e62", "highlight": "#f4b237"}}
        for _saved_lang, _outer_lang, _sample in (
            ("cn", "en", (W.PREVIEW_TITLE, W.PREVIEW_LINES, W.PREVIEW_FOOT)),
            ("en", "zh", W.PREVIEW_EN),
        ):
            pt.p.cfg = {"default_language": _saved_lang}
            with i18n.use_lang(_outer_lang):
                _actual = preview_image(_tpost(pt.theme_preview, _preview_body))
                check(
                    f"预览 {_saved_lang} 退出后调用方仍使用 {_outer_lang} 和已保存主题",
                    i18n.current_lang() == _outer_lang and _R2.theme_state()["colors"] == before,
                )
            try:
                _R2.apply_theme(_preview_body["colors"])
                with i18n.use_lang(_saved_lang):
                    _expected = _img(_rr.render(*_sample))
            finally:
                _R2.apply_theme(before)
            check(
                f"预览 {_saved_lang} 与同语言、同主题的正式入口逐像素一致",
                _IC.difference(_expected, _actual).getbbox() is None,
            )

        _draw_text = ImageDraw.ImageDraw.text
        for _theme in ({}, {"teal": "#315e62", "cyan": "#218bcf", "highlight": "#f4b237"}):
            _drawn = {}
            try:
                _R2.apply_theme(_theme)
                for _lang, _line in (
                    ("cn", "· 武器　冰冻 32%　火焰 40%　[古纪] 生存"),
                    ("en", "· Weapon　Cold 32%　Heat 40%　[Lith] Survival"),
                    ("en", "· Orb Vallis　Cold　2m left"),
                ):
                    _tokens = {}

                    def spy(draw, xy, text, *args, **kwargs):
                        _tokens[text] = kwargs.get("fill")
                        return _draw_text(draw, xy, text, *args, **kwargs)

                    with i18n.use_lang(_lang), patch.object(ImageDraw.ImageDraw, "text", spy):
                        _img(_rr.render("Test", [_line]))
                    _drawn[_line] = _tokens
                _zh, _en, _cycle = _drawn.values()
                check(
                    f"中英元素、百分比、遗物档位与任务类别配色一致，Cold 状态保留（主题 {_theme or '默认'}）",
                    _zh.get("冰冻") == _en.get("Cold") == _R2.ELEMENT_COLOR
                    and _zh.get("火焰") == _en.get("Heat") == _R2.ELEMENT_COLOR
                    and _zh.get("32%") == _en.get("32%") == _R2.BONUS_COLOR
                    and _zh.get("40%") == _en.get("40%") == _R2.BONUS_COLOR
                    and _zh.get("古纪" if edition.MODERN else "[古纪]")
                    == _en.get("Lith" if edition.MODERN else "[Lith]")
                    == _R2.TIER_COLOR["Lith"]
                    and _zh.get("生存") == _en.get("Survival") == _R2.MISSION_TYPE_COLOR
                    and _cycle.get("Cold") == _R2.CYAN,
                    str(_drawn),
                )
            finally:
                _R2.apply_theme(before)

        check(
            "预览图读完即删，预览目录不留文件",
            not list((_td12 / "cards_preview").glob("card_*.png")),
        )
        r = _tpost(
            pt.theme_save,
            {
                "colors": {"accent": "#5ab0ff", "ink": _R2.theme_defaults()["ink"], "x": "#000000"},
                "bg_dim": 5,
                "panel_alpha": 0.1,
            },
        )
        app = json.loads((_td12 / "appearance.json").read_text(encoding="utf-8"))
        check(
            "★ 保存：只存与默认不同的颜色、未知键丢弃、数值夹紧",
            app["theme"]["colors"] == {"accent": "#5ab0ff"}
            and app["theme"]["bg_dim"] == 0.95
            and app["theme"]["panel_alpha"] == 0.3,
            str(app),
        )
        check("★ 保存后立即生效", _R2.GOLD == (90, 176, 255))
        _rr2 = _R2.ImageRenderer(_td12 / "cards")  # 模拟重启：从 appearance.json 读回
        check("重启后从 appearance.json 读回主题", _R2.GOLD == (90, 176, 255))

        # 背景图 / 角标上传
        import io as _io

        def _png(size, mode="RGB"):
            b = _io.BytesIO()
            _PI.new(mode, size, (200, 30, 60) if mode == "RGB" else (200, 30, 60, 128)).save(
                b, "PNG"
            )
            return b.getvalue()

        class _Up2:
            def __init__(self, data):
                self.filename, self._d = "x.png", data

            async def read(self, n=-1):
                return self._d if n < 0 else self._d[:n]

        def _up(fn, data):
            async def _f():
                return _Up2(data)

            pt._upload_file = _f
            return asyncio.run(fn())

        r = _up(pt.theme_upload_bg, _png((3000, 1500)))
        check("★ 背景图上传：缩到最长边 2400", r.get("size") == [2400, 1200], str(r))
        bg_version = r["draft"]
        r = _up(pt.theme_upload_logo, _png((800, 800), "RGBA"))
        check(
            "角标上传：缩到 512 并保留透明",
            r.get("size") == [512, 512] and _rr.theme_image("logo") is None,
        )
        check("坏图片被拒", _up(pt.theme_upload_bg, b"not an image" * 100).get("status") == "error")
        _tpost(
            pt.theme_save,
            {
                "colors": {},
                "use_bg": True,
                "use_logo": True,
                "panel_alpha": 0.7,
                "bg_dim": 0.5,
                "image_drafts": {"bg": bg_version, "logo": r["draft"]},
            },
        )
        withbg = _img(_rr.render(_T, _L, _F))
        check(
            "★ 背景图 + 半透明面板 + 角标能出图",
            withbg.size[0] > 0 and _IC.difference(base, withbg).getbbox() is not None,
        )
        check("保存后的角标保留透明度", _rr.theme_image("logo").mode == "RGBA")
        for kind, field in (("bg", "bg_image"), ("logo", "logo")):
            upload = pt.theme_upload_bg if kind == "bg" else pt.theme_upload_logo
            path = _rr.theme_dir / f"{kind}.png"
            old_file = path.read_bytes()
            old_render = _R2.theme_state()[field].getpixel((0, 0))
            buf = BytesIO()
            _PI.new("RGB", (100, 100), (0, 200, 250)).save(buf, "PNG")
            args = {"use_bg": True, "use_logo": True, "panel_alpha": 0.7, "bg_dim": 0.5}
            original = preview_image(_tpost(pt.theme_preview, args))
            version = _up(upload, buf.getvalue())["draft"]
            args["image_drafts"] = {kind: version}
            preview = preview_image(_tpost(pt.theme_preview, args))
            check(
                f"{kind} 已启用时仅预览使用草稿，正式图和缓存保持原像素",
                _IC.difference(original, preview).getbbox() is not None
                and path.read_bytes() == old_file
                and _R2.theme_state()[field].getpixel((0, 0)) == old_render,
            )
            released = _tpost(pt.theme_draft_release, {"tokens": [version]})
            check(
                f"{kind} 撤销释放版本，旧图仍生效",
                released.get("released")
                and version not in pt._theme_drafts
                and _tpost(pt.theme_save, args).get("status") == "error"
                and path.read_bytes() == old_file,
            )
            args["image_drafts"][kind] = _up(upload, buf.getvalue())["draft"]
            with patch.object(pt, "_save_appearance", side_effect=OSError("模拟配置写失败")):
                failed = _tpost(pt.theme_save, args)
            check(
                f"{kind} 保存失败还原正式图、保留草稿可重试",
                failed.get("status") == "error"
                and path.read_bytes() == old_file
                and args["image_drafts"][kind] in pt._theme_drafts,
            )
            saved = _tpost(pt.theme_save, args)
            check(
                f"{kind} 再上传保存原子生效并重载缓存",
                saved["saved"][field] is True
                and path.read_bytes() != old_file
                and args["image_drafts"][kind] not in pt._theme_drafts
                and _R2.theme_state()[field].getpixel((0, 0))[:3] == (0, 200, 250),
            )
        _tpost(pt.theme_image_delete, {"kind": "bg"})
        app = json.loads((_td12 / "appearance.json").read_text(encoding="utf-8"))
        check(
            "删除背景图：文件删掉并取消使用",
            not (_td12 / "theme" / "bg.png").exists() and app["theme"]["bg_image"] is False,
        )
        check(
            "非法 kind 被拒",
            _tpost(pt.theme_image_delete, {"kind": "../x"}).get("status") == "error",
        )
finally:
    _R2.apply_theme({})
    _sh.rmtree(_td12, ignore_errors=True)
check(
    "页面调用的主题端点都已注册",
    all(
        f'"{ep}"' in html
        for ep in (
            "theme_preview",
            "theme_save",
            "theme_upload_bg",
            "theme_upload_logo",
            "theme_image_delete",
        )
    ),
)


# ---- 13. 社区数据地址（2026-10-16 维护者定：不想用本项目数据可自填 URL）----
_sch = W.load_schema()
check(
    "schema 有 community_data_url 且归在「数据源」组",
    "community_data_url" in _sch and "community_data_url" in dict(W.SETTINGS_GROUPS)["数据源"],
)
check("社区地址保存即时生效（不在需重载列表）", "community_data_url" not in W.RELOAD_KEYS)


from core.cache import TTLCache as _TTL13  # noqa: E402

_c13 = _TTL13()
asyncio.run(_c13.set("community:valence.json", 1, 600))
asyncio.run(_c13.set("wm:x", 2, 600))


class _Cl13:
    community_base = ""
    cache = _c13


class _P13:
    cfg = {}
    client = _Cl13()


p13 = W.WebPanel(_P13(), PLUGIN)
p13._apply_live({"community_data_url": "https://mirror.example.com/wf/"})
check(
    "★ 保存后客户端立刻换地址（去尾斜杠）",
    _P13.client.community_base == "https://mirror.example.com/wf",
)
check(
    "★ 换地址时丢掉旧地址的社区缓存、不动别的缓存（真 TTLCache）",
    asyncio.run(_c13.get("community:valence.json")) is None and asyncio.run(_c13.get("wm:x")) == 2,
)
p13._apply_live({"community_data_url": "javascript:alert(1)"})
check("宿主非法旧配置的运行时回退仍可用", _P13.client.community_base == "")


async def _community_switch_inflight():
    """真实保存配置→HTTP单飞缓存：切源不能加入旧请求，旧请求也不能重新填缓存。"""
    from types import SimpleNamespace

    import httpx

    from core.api_client import WarframeClient

    class Config(dict):
        def save_config(self):
            pass

    for old_first in (True, False):
        client = WarframeClient(community_base="https://old.example/data", allow_private_urls=True)
        await client._http.aclose()
        started = {h: asyncio.Event() for h in ("old.example", "new.example")}
        release = {h: asyncio.Event() for h in started}
        seen = []

        async def respond(req):
            host = req.url.host
            seen.append(host)
            started[host].set()
            await release[host].wait()
            return httpx.Response(
                200,
                json={
                    "source": host,
                    "_updated": "2026-10-01T00:00:00+00:00",
                    "nodes": {f"probe-{i}": {"n": 10, "tier": "A"} for i in range(50)},
                },
            )

        client._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        panel = W.WebPanel(SimpleNamespace(client=client, _config=Config(), cfg={}), PLUGIN)

        async def body():
            return {"changes": {"community_data_url": "https://new.example/data"}}

        panel._body = body
        urls = ("https://fallback.example/arb_ratings.json",)
        tasks = []
        try:
            await client.cache.set("wm:keep", "unchanged", 600)
            old = asyncio.create_task(client._community_json(urls))
            tasks.append(old)
            await asyncio.wait_for(started["old.example"].wait(), 2)
            saved = await panel.settings_save()
            check("在飞切源通过真实配置保存入口", saved.get("saved") == ["community_data_url"])
            new = asyncio.create_task(client._community_json(urls))
            tasks.append(new)
            await asyncio.wait_for(started["new.example"].wait(), 5)
            check(
                "切源后新请求不加入旧地址的在飞请求",
                not old.done() and seen == ["old.example", "new.example"],
            )
            if old_first:
                release["old.example"].set()
                await old
                joined = asyncio.Event()
                get_or_fetch = client.cache.get_or_fetch

                async def observe_lookup(*args, **kwargs):
                    joined.set()
                    return await get_or_fetch(*args, **kwargs)

                with _patch.object(client.cache, "get_or_fetch", observe_lookup):
                    follower = asyncio.create_task(client._community_json(urls))
                    tasks.append(follower)
                    await asyncio.wait_for(joined.wait(), 5)
                check("旧请求退出不移除新请求的单飞登记", seen == ["old.example", "new.example"])
                release["new.example"].set()
                check("新地址等待者收到新数据", (await follower)["source"] == "new.example")
            else:
                release["new.example"].set()
                await new
                release["old.example"].set()
            await asyncio.gather(*tasks)
            latest = await client._community_json(urls)
            check(
                f"切源缓存保留新数据（旧请求先结束={old_first}）",
                latest["source"] == "new.example"
                and seen == ["old.example", "new.example"]
                and await client.cache.get("wm:keep") == "unchanged",
                str((latest, seen)),
            )
        finally:
            for gate in release.values():
                gate.set()
            await asyncio.gather(*tasks, return_exceptions=True)
            await client.close()


asyncio.run(_community_switch_inflight())


async def _community_switch_snapshots():
    from types import SimpleNamespace
    from core import api_client

    class Config(dict):
        def save_config(self):
            pass

    now = datetime.now(timezone.utc)
    rotations = json.loads((paths.PKG_DATA / "rotations.json").read_text())
    coda = rotations["coda"]
    period = timedelta(hours=coda["period_hours"])
    batch = (coda["anchor_idx"] + (now - datetime.fromisoformat(coda["epoch"])) // period) % len(
        coda["batches"]
    )
    names = ("arb_ratings.json", "acrithis_week.json", "valence.json")
    for name in names:
        started, release = asyncio.Event(), asyncio.Event()
        new_host, old_host = "new.example", "old.example"
        client = api_client.WarframeClient(
            community_base=f"https://{old_host}", allow_private_urls=True
        )
        await client._http.aclose()

        async def response(request):
            host = request.url.host
            if host == old_host:
                started.set()
                await release.wait()
            bonus = 31 if host == old_host else 47
            # 旧仲裁包的业务时间更新，单靠时间戳比较会覆盖新源。
            stamp = (now + timedelta(seconds=int(host == old_host))).isoformat()
            if name == names[0]:
                payload = {
                    "source": host,
                    "_updated": stamp,
                    "nodes": {str(i): {"n": bonus, "tier": "A"} for i in range(50)},
                }
            elif name == names[1]:
                payload = {
                    "source": host,
                    "expiry": (now + timedelta(days=1)).isoformat(),
                    "items": [{"name": host, "price": bonus}],
                }
            else:

                def rows(items):
                    return [{"en": row["en"], "element": "Heat", "bonus": bonus} for row in items]

                payload = {
                    "published_at": now.isoformat(),
                    "tenet": {"items": rows(rotations["tenet"]["items"])},
                    "coda": {
                        "batch": coda["batch_label"][batch],
                        "items": rows(coda["batches"][batch]),
                    },
                }
            return httpx.Response(200, json=payload)

        client._http = httpx.AsyncClient(transport=httpx.MockTransport(response))
        panel = W.WebPanel(SimpleNamespace(client=client, _config=Config(), cfg={}), PLUGIN)

        async def body():
            return {"changes": {"community_data_url": f"https://{new_host}"}}

        panel._body = body

        def refresh():
            if name == names[0]:
                return client.refresh_community_static((name,))
            if name == names[1]:
                return client.refresh_acrichis_week(community_only=True, force=True)
            return client.refresh_valence(community_only=True, force=True)

        def receipt():
            return next(row for row in client.community_report() if row["name"] == name)

        with tempfile.TemporaryDirectory() as folder:
            paths.set_run_dir(folder)
            target = (
                Path(folder)
                / {
                    names[0]: name,
                    names[1]: api_client.ACRITHIS_WEEK_NAME,
                    names[2]: "rotations.json",
                }[name]
            )
            if name == names[0]:
                target.write_text("{}")
            old = asyncio.create_task(refresh())
            try:
                await asyncio.wait_for(started.wait(), 2)
                check(
                    "真实保存切换社区源/" + name,
                    (await panel.settings_save()).get("saved") == ["community_data_url"],
                )
                if name == names[0]:
                    await refresh()
                    before = receipt()
                    release.set()
                    await old
                    check("旧主机晚到不能改写新源回执", receipt() == before)
                else:
                    release.set()
                    await old
                    check(
                        "旧代次离开轮换锁前未落盘或写回执/" + name,
                        not target.exists() and receipt()["result"] == "unchecked",
                    )
                    await refresh()
                data = json.loads(target.read_text())
                from_new = (
                    (
                        all(r["bonus"] == 47 for r in data["tenet"]["items"])
                        and all(r["bonus"] == 47 for r in data["coda"]["batches"][batch])
                    )
                    if name == names[2]
                    else data["source"] == new_host
                )
                check(
                    "最终运行快照与 adopted 回执均来自新源/" + name,
                    from_new
                    and receipt()["channel"] == new_host
                    and receipt()["result"] == "adopted",
                )
            finally:
                release.set()
                await asyncio.gather(old, return_exceptions=True)
                await client.close()
                paths.set_run_dir(None)


asyncio.run(_community_switch_snapshots())


# ---- 14. 社区快照通道记录（2026-10-17 批次 B 全链路健康记录·插件侧）----
from core import api_client as _AC14  # noqa: E402
from core import paths as _paths14  # noqa: E402

_rt14 = Path(tempfile.mkdtemp(prefix="_tmp_comm_log_"))
try:
    _paths14.set_run_dir(_rt14)
    _c14 = _AC14.WarframeClient()
    _seed14 = json.loads((ROOT / "core/data/arb_ratings.json").read_text(encoding="utf-8"))
    _serve14 = {}
    _proxy14 = "http://192.0.2.42:8123"
    _secret14 = "synthetic-credential-marker"

    async def _ff14(url, ttl=0, headers=None, cache_key=None, retries=2, **kw):
        h = url.split("/")[2]
        name = url.rsplit("/", 1)[-1]
        if "raw.githubusercontent" in h:
            error = httpx.ProxyError(f"代理 {_proxy14} 验证失败 {_secret14}")
            raise _AC14.WarframeAPIError(f"请求失败（{url}）：{error}") from error
        if name in _serve14:
            return _serve14[name]
        if h == "cdn.jsdelivr.net":
            request = httpx.Request("GET", url)
            response = httpx.Response(503, request=request)
            error = httpx.HTTPStatusError(
                f"上游失败 {_secret14}", request=request, response=response
            )
            raise _AC14.WarframeAPIError(f"请求失败（{url}）：{error}") from error
        raise _AC14.WarframeAPIError(f"接口不存在或暂未开放：{url}")

    _c14._fetch_json = _ff14
    rep0 = {r["name"]: r for r in _c14.community_report()}
    check(
        "没检查过的快照显示 unchecked，五份齐全",
        len(rep0) == len(_AC14.COMMUNITY_FILES)
        and all(r["result"] == "unchecked" for r in rep0.values()),
    )
    _now14 = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    _newer = dict(_seed14, _updated=_now14)
    _serve14 = {
        "arb_ratings.json": _newer,
        "baro_history.json": {"fetched": _now14, "visits": []},
    }
    asyncio.run(_c14.refresh_community_static())
    rep = {r["name"]: r for r in _c14.community_report()}
    check(
        "★ 采用新快照：记 adopted + 走的通道 + 数据时间",
        rep["arb_ratings.json"]["result"] == "adopted"
        and rep["arb_ratings.json"]["channel"] == "cdn.jsdelivr.net"
        and rep["arb_ratings.json"]["stamp"] == _now14
        and not rep["arb_ratings.json"]["failures"],
        str(rep["arb_ratings.json"]),
    )
    check(
        "★ 校验不过：记 invalid + 原因",
        rep["baro_history.json"]["result"] == "invalid"
        and "到访记录太少" in rep["baro_history.json"]["reason"],
        str(rep["baro_history.json"]),
    )
    _serve14 = {"arb_ratings.json": _newer}
    _c14._comm_cool.clear()
    asyncio.run(_c14.refresh_community_static(("baro_history.json",)))
    rep = {r["name"]: r for r in _c14.community_report()}
    check(
        "★ 所有通道取不到：记 unavailable + 各通道原因",
        rep["baro_history.json"]["result"] == "unavailable"
        and "没有这个文件" in rep["baro_history.json"]["reason"],
        str(rep["baro_history.json"]),
    )
    check(
        "社区通道记录：保留公开源、HTTP 状态与文件缺失分类",
        any(
            row["code"] == "request_failed"
            and row["channel"] == "raw.githubusercontent.com"
            and row["url"].endswith("/baro_history.json")
            and not row["detail"]
            for row in rep["baro_history.json"]["failures"]
        )
        and any(
            row["code"] == "request_failed" and row["detail"] == "HTTP 503"
            for row in rep["baro_history.json"]["failures"]
        )
        and any(row["code"] == "missing_file" for row in rep["baro_history.json"]["failures"]),
        str(rep["baro_history.json"]),
    )
    asyncio.run(_c14.refresh_community_static(("arb_ratings.json",)))
    check("同一份再拉：fresh", _c14.community_log["arb_ratings.json"]["result"] == "fresh")
    asyncio.run(_c14.close())

    class _P14:
        cfg = {}
        client = _c14
        subs = type("S", (), {"all": lambda self: []})()
        push = _Push()
        groups = None

    _pn14 = W.WebPanel(_P14(), PLUGIN)
    _pn14._query = staticmethod(lambda k, d="": d)  # 测试环境没有 web 请求对象
    ov14 = asyncio.run(_pn14.overview())
    check(
        "面板概览带社区快照记录与地址",
        isinstance(ov14.get("community"), list)
        and len(ov14["community"]) == len(_AC14.COMMUNITY_FILES)
        and "community_base" in ov14,
        str(ov14.get("community"))[:200],
    )
    public14 = json.dumps(ov14["community"], ensure_ascii=False)
    check(
        "概览社区失败详情和旧原因不含代理地址或凭据",
        _proxy14 not in public14 and _secret14 not in public14,
    )

    async def _custom_community_failure14():
        client = _AC14.WarframeClient(
            community_base="https://mirror.example.test/snapshots", allow_private_urls=True
        )

        async def fail(request):
            raise httpx.ProxyError(f"代理 {_proxy14} 验证失败 {_secret14}", request=request)

        await client.http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(fail))
        try:
            await client.refresh_community_static(("baro_history.json",))
            host = _P14()
            host.client = client
            panel = W.WebPanel(host, PLUGIN)
            panel._query = staticmethod(lambda k, d="": d)
            overview = await panel.overview()
            record = next(
                row for row in overview["community"] if row["name"] == "baro_history.json"
            )
            public = json.dumps(overview, ensure_ascii=False)
            check(
                "自填社区探测异常的概览响应不带异常原文与通道地址",
                _proxy14 not in public
                and _secret14 not in public
                and record["failures"]
                == [{"code": "request_failed", "channel": "", "detail": "", "url": ""}],
            )
        finally:
            await client.close()

    asyncio.run(_custom_community_failure14())
finally:
    _paths14.set_run_dir(None)
    import shutil as _sh14

    _sh14.rmtree(_rt14, ignore_errors=True)
check("页面渲染社区快照通道表", 'id="comm"' in html and "renderComm(" in html)
# 2026-10-17（V02）：自填社区地址取不到时，通道表上方提示根因 + 一键恢复默认（清空设置后立即重拉）
check(
    "页面：自填社区地址不可用提示区与「恢复默认地址」按钮",
    'id="commCustom"' in html
    and "恢复默认地址" in html
    and 'apiPost("settings_save", { changes: { community_data_url: "" } })' in html,
)
check("页面：自填地址取不到时「需要处理」合并为一条", "customBad" in html)
_sch = W.load_schema()
check(
    "设置：community_data_url 允许清空（恢复默认地址按钮依赖）",
    "community_data_url" in _sch and W.coerce_setting(_sch["community_data_url"], "") == "",
)

# ---- 关于页（2026-10-26）----
_ab = W.about_info(now=W._LOADED_AT + 3700)
check(
    "关于：版本 / 许可 / 公开仓 / 主指令数 / 运行时长",
    _ab["plugin"]["version"]
    and _ab["plugin"]["author"] == edition.PROFILE["author"]
    and _ab["plugin"]["license"] == "GPL-3.0"
    and _ab["plugin"]["repo"].startswith("https://github.com/")
    and _ab["plugin"]["commands"] > 0
    and _ab["runtime"]["uptime_s"] == 3700
    and _ab["runtime"]["python"],
    str(_ab["plugin"]),
)
check(
    "关于：数据版本读得到伤害数据 wiki 快照、紫卡抽样日期，登记表计数与登记表一致",
    _ab["data_versions"]["damage_wiki_snapshot"].startswith("wiki-modules-")
    and _ab["data_versions"]["riven_survey_date"]
    and sum(_ab["data_versions"]["registry_status"].values())
    == _ab["data_versions"]["registry_total"],
    str(_ab["data_versions"]),
)
check(
    "★ 关于：顶层不得出现 `data` 键（AstrBot 桥会 r.data.data ?? r.data，把整包挤掉）",
    "data" not in _ab and "data_versions" in _ab,
    str(list(_ab.keys())),
)
check(
    "关于：数据来源表含 wiki（CC BY-NC-SA）与字体 OFL，且不含本机路径",
    any("CC BY-NC-SA" in x["license"] for x in _ab["sources"])
    and any("OFL" in x["license"] for x in _ab["sources"])
    and "/root" not in str(_ab)
    and "/home" not in str(_ab),
)
check(
    "页面：导航与视图都有「关于」，进入时才加载",
    'data-go="about"' in html and 'data-view="about"' in html and "loadAbout()" in html,
)


async def _overview_ledger_thread_checks():
    """真实面板入口的账本线程不阻塞，取消、关闭和目录切换保持隔离。"""
    panel = _panel()
    panel._query = lambda *args: "0"
    loop = asyncio.get_running_loop()
    main_tid = threading.get_ident()
    started = asyncio.Event()
    release = threading.Event()
    calls = []
    old_run = paths.run_dir()

    def ledger(run_dir):
        calls.append((run_dir, threading.get_ident()))
        loop.call_soon_threadsafe(started.set)
        if not release.wait(3):
            raise AssertionError("账本线程测试未解除等待")
        return [{"file": "fixture"}]

    with tempfile.TemporaryDirectory() as tmp:
        first_root, second_root = Path(tmp) / "first", Path(tmp) / "second"
        paths.set_run_dir(first_root)
        try:
            with (
                _patch.object(panel_overview, "freshness", return_value=[]),
                _patch.object(panel_overview, "registry_rows", return_value=[]),
                _patch.object(panel_overview, "ledger_rows", side_effect=ledger),
            ):
                first = asyncio.create_task(panel.overview())
                try:
                    await asyncio.wait_for(started.wait(), 2)
                    check(
                        "账本扫描在线程执行，使用请求时的目录",
                        len(calls) == 1 and calls[0][0] == first_root and calls[0][1] != main_tid,
                    )
                    first.cancel()
                    cancelled = await asyncio.gather(first, return_exceptions=True)
                    next_request = asyncio.create_task(panel.overview())
                    await asyncio.sleep(0)
                    check(
                        "取消只停止当前请求，后续扫描等待原线程",
                        isinstance(cancelled[0], asyncio.CancelledError)
                        and first_root in panel._overview_scans
                        and not next_request.done()
                        and len(calls) == 1,
                    )
                    paths.set_run_dir(second_root)
                    panel.close()
                    release.set()
                    reply = await asyncio.wait_for(next_request, 2)
                    check(
                        "关闭后排队请求返回停用，未触发另一份账本扫描",
                        reply == panel._gone() and len(calls) == 1,
                    )
                    fresh_panel = _panel()
                    fresh_panel._query = lambda *args: "0"
                    reply = await fresh_panel.overview()
                    check(
                        "新面板读取新目录，响应保留账本字段",
                        reply["ledger"] == [{"file": "fixture"}] and calls[-1][0] == second_root,
                    )

                    started.clear()
                    release.clear()
                    active = asyncio.create_task(fresh_panel.overview())
                    await asyncio.wait_for(started.wait(), 2)
                    fresh_panel.close()
                    release.set()
                    reply = await asyncio.wait_for(active, 2)
                    check("面板关闭丢弃已开工请求的账本结果", reply == fresh_panel._gone())
                finally:
                    release.set()
        finally:
            paths.set_run_dir(None if old_run == paths.PKG_DATA else old_run)


asyncio.run(_overview_ledger_thread_checks())


async def _overview_shared_cold_scan():
    from contextvars import ContextVar

    reveal = ContextVar("reveal", default="0")
    panel = _panel()
    panel._query = lambda *args: reveal.get()
    panel.p.subs = _Store([s1])
    loop = asyncio.get_running_loop()
    main_tid = threading.get_ident()
    read_text = Path.read_text
    current = threading.local()
    observed, beats = {}, []
    entered, release = asyncio.Event(), threading.Event()

    def instrument(name, function):
        def wrapper(*args, **kwargs):
            current.name = name
            try:
                return function(*args, **kwargs)
            finally:
                current.name = None

        return wrapper

    def read(path, *args, **kwargs):
        section = getattr(current, "name", None)
        if section and section not in observed:
            observed[section] = threading.get_ident()
            gate = threading.Event()

            def heartbeat():
                beats.append(section)
                gate.set()

            loop.call_soon_threadsafe(heartbeat)
            if section == "freshness":
                loop.call_soon_threadsafe(entered.set)
                assert release.wait(3)
            assert gate.wait(3)
        return read_text(path, *args, **kwargs)

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "arb_ratings.json").write_text('{"_updated":"2026-11-01"}')
        paths.set_run_dir(root)
        try:
            with (
                _patch.object(
                    panel_overview, "freshness", side_effect=instrument("freshness", W.freshness)
                ) as fresh,
                _patch.object(
                    panel_overview,
                    "registry_rows",
                    side_effect=instrument("registry", W.registry_rows),
                ) as registry,
                _patch.object(panel_overview, "ledger_rows", wraps=W.ledger_rows) as ledger,
                _patch.object(Path, "read_text", read),
            ):
                masked = asyncio.create_task(panel.overview())
                await asyncio.wait_for(entered.wait(), 2)
                reveal.set("1")
                plain = asyncio.create_task(panel.overview())
                await asyncio.sleep(0)
                paths.set_run_dir(root / "another-instance")
                release.set()
                a, b = await asyncio.gather(masked, plain)
            check(
                "真实总览三项只扫描一次，两处冷读均有事件循环心跳",
                fresh.call_count == registry.call_count == ledger.call_count == 1
                and beats == ["freshness", "registry"]
                and len(set(observed.values())) == 1
                and main_tid not in observed.values(),
            )
            check(
                "重叠总览固定运行目录，各请求独立打码",
                next(r for r in a["freshness"] if r["item"] == "仲裁评级（社区实测）")["snapshot"]
                == "2026-11-01"
                and next(r for r in b["registry"] if r["file"] == "arb_ratings.json")["observed"]
                == "2026-11-01"
                and s1.umo not in str(a)
                and s1.created_by not in str(a)
                and s1.umo in str(b["subs"])
                and s1.created_by in str(b["subs"]),
            )
        finally:
            release.set()
            paths.set_run_dir(None)


asyncio.run(_overview_shared_cold_scan())


async def _background_overview_checks():
    """实际 Task 与检查记录交叉校正，查询接口不启动/推进后台任务。"""
    from unittest.mock import patch

    panel = _panel()
    panel._query = lambda *args: "0"
    with (
        patch.object(panel_overview, "freshness", return_value=[]),
        patch.object(panel_overview, "registry_rows", return_value=[]),
        patch.object(panel_overview, "ledger_rows", return_value=[]),
    ):
        old = await panel.overview()
        old_rows = {r["key"]: r for r in old["background"]}
        check(
            "旧stub无后台字段仍返回9行且手动任务空闲",
            len(old_rows) == 9
            and all(
                old_rows[k]["state"] == "idle" for k in ("manual_rank", "manual_riven", "font")
            ),
        )
        check(
            "没有任务详情时保持空白，不伪造上游故障",
            all(r["detail"] == "" for r in old_rows.values()),
        )
        check(
            "未知后台时间返回null，不伪造成功或计划",
            all(r["last_success"] is None and r["next_run"] is None for r in old_rows.values()),
        )

        async def wait():
            await asyncio.Event().wait()

        async def complete():
            return None

        async def fail():
            raise RuntimeError("secret-token at http://127.0.0.1:8191/private")

        now = time.time()
        host = panel.p
        host._auto_task = asyncio.create_task(wait())
        host._valence_task = asyncio.create_task(complete())
        host._revision_task = asyncio.create_task(wait())
        host._community_task = asyncio.create_task(fail())
        host._boot_task = asyncio.create_task(complete())
        host._warm_task = asyncio.create_task(wait())
        host.client._rank_crawl_task = asyncio.create_task(wait())
        host.client._riven_rt_crawl_task = asyncio.create_task(complete())
        panel._font_task = asyncio.create_task(complete())
        panel.font_job = {"state": "failed", "log": ["secret-token"]}
        tasks = [
            host._auto_task,
            host._valence_task,
            host._revision_task,
            host._community_task,
            host._boot_task,
            host._warm_task,
            host.client._rank_crawl_task,
            host.client._riven_rt_crawl_task,
            panel._font_task,
        ]
        await asyncio.sleep(0)
        host._warm_task.cancel()
        await asyncio.gather(host._warm_task, return_exceptions=True)
        host._background_status = {
            "rank": {
                "state": "waiting",
                "result": "ok",
                "last_attempt": now - 100,
                "last_finished": now - 90,
                "last_success": now - 90,
                "next_run": now + 30,
            },
            "valence": {"state": "waiting", "result": "ok", "next_run": now + 60},
            "revision": {
                "state": "waiting",
                "result": "degraded",
                "detail": "修订检查失败：言录使",
                "last_attempt": now - 20,
                "next_run": now + 1800,
            },
            "community": {
                "state": "running",
                "result": "error",
                "last_error": "ValueError: secret-token http://127.0.0.1:8191/private",
                "last_error_at": now - 10,
            },
            "boot": {"state": "completed", "result": "ok", "last_success": now - 50},
        }
        before = json.dumps(host._background_status, sort_keys=True)
        try:

            def forbidden(*args, **kwargs):
                raise AssertionError("overview must not start or refresh tasks")

            host.client.start_rank_crawl = forbidden
            host.client.start_riven_rt_crawl = forbidden
            host.client.refresh_valence = forbidden
            host.client.refresh_community_static = forbidden
            host.client.check_rotation_revisions = forbidden
            ov = await panel.overview()
            rows = {r["key"]: r for r in ov["background"]}
            check(
                "常驻任务实际存活且等待，保留最近正常检查及下次计划",
                rows["rank"]["alive"]
                and rows["rank"]["state"] == "waiting"
                and rows["rank"]["last_success"] == now - 90
                and rows["rank"]["next_run"] == now + 30,
            )
            check(
                "文档修订任务独立显示失败退避，不冒充数据更新时间",
                rows["revision"]["alive"]
                and rows["revision"]["state"] == "waiting"
                and rows["revision"]["status"] == W.WARN
                and rows["revision"]["detail"] == "修订检查失败：言录使"
                and rows["revision"]["last_attempt"] == now - 20
                and rows["revision"]["last_success"] is None
                and rows["revision"]["next_run"] == now + 1800,
            )
            host._revision_task.cancel()
            await asyncio.gather(host._revision_task, return_exceptions=True)
            stopped = next(r for r in panel.background_rows() if r["key"] == "revision")
            check(
                "文档修订任务取消后不显示存活或下次计划",
                not stopped["alive"]
                and stopped["state"] == "cancelled"
                and stopped["next_run"] is None,
            )
            check(
                "元数据虽待运行但常驻Task已结束，提示停止且清掉计划展示",
                not rows["valence"]["alive"]
                and rows["valence"]["state"] == "failed"
                and rows["valence"]["status"] == W.STALE
                and rows["valence"]["next_run"] is None,
            )
            check(
                "异常退出只展示实际异常类型",
                rows["community"]["state"] == "failed"
                and rows["community"]["last_error"] == "RuntimeError",
            )
            check(
                "一次性启动预热正常结束不是故障",
                rows["boot"]["state"] == "completed" and rows["boot"]["status"] == W.OK,
            )
            check(
                "取消任务不误标存活",
                rows["warmup"]["state"] == "cancelled" and not rows["warmup"]["alive"],
            )
            check(
                "手动任务运行/正常完成分开显示",
                rows["manual_rank"]["alive"]
                and rows["manual_rank"]["state"] == "running"
                and rows["manual_riven"]["state"] == "completed"
                and rows["manual_riven"]["status"] == W.OK,
            )
            check(
                "字体worker内部已捕获的失败仍可见",
                rows["font"]["state"] == "failed" and rows["font"]["result"] == "error",
            )
            check(
                "后台概览不修改检查记录且不暴露异常连接或凭据",
                before == json.dumps(host._background_status, sort_keys=True)
                and "secret-token" not in json.dumps(ov["background"])
                and "127.0.0.1" not in json.dumps(ov["background"]),
            )
            host._background_status["rank"] = {
                "state": "completed",
                "last_success": float("nan"),
                "next_run": float("inf"),
            }
            corrected = {r["key"]: r for r in panel.background_rows()}["rank"]
            check(
                "实际活动Task校正陈旧completed状态，畸形时间归未知",
                corrected["alive"]
                and corrected["state"] == "running"
                and corrected["last_success"] is None
                and corrected["next_run"] is None,
            )
            host._background_status["rank"].update(state="waiting", result="ok")
            W.cancel_background_task(host._auto_task)
            cancelling = next(r for r in panel.background_rows() if r["key"] == "rank")
            check(
                "等待中的任务正在取消时保留进行状态与取消说明",
                cancelling["state"] == "running" and cancelling["detail"] == "正在取消并释放资源",
            )
            await asyncio.gather(host._auto_task, return_exceptions=True)
            cancelled = next(r for r in panel.background_rows() if r["key"] == "rank")
            check(
                "收尾完成后显示已取消",
                cancelled["state"] == "cancelled" and not cancelled["alive"],
            )
            # 启动预热降级在后续任务/WM缓存恢复后只读收敛为正常，不修改底层 _background_status。
            host._background_status["boot"] = {
                "state": "completed",
                "result": "degraded",
                "detail": "2/4 项检查正常；实际采用情况见数据页",
                "last_attempt": now - 60,
                "last_finished": now - 50,
                "last_error": "2/4 项检查正常；实际采用情况见数据页",
                "last_error_at": now - 50,
                "checks": {
                    "社区快照（元素加成 / 言录使）": {"result": "degraded", "detail": "未更新"},
                    "社区静态快照（仲裁评级 / 奸商）": {"result": "ok", "detail": "本地有效"},
                    "WM 物品表": {"result": "degraded", "detail": "物品表为空"},
                    "WM 紫卡武器表": {"result": "ok", "detail": "ok"},
                },
            }
            host._background_status["valence"] = {
                "state": "waiting",
                "result": "ok",
                "last_success": now - 100,  # 早于 boot.last_finished，不应视为已恢复
            }
            host.client._wm_item_tables = {"zh-hans": ([], [{"slug": "serration"}])}
            boot_still_degraded = next(r for r in panel.background_rows() if r["key"] == "boot")
            check(
                "早于开机预热结束的成功记录不误判恢复",
                boot_still_degraded["result"] == "degraded"
                and boot_still_degraded["status"] == W.WARN,
            )
            host._background_status["valence"]["last_success"] = now - 10
            host._background_status["boot"]["checks"]["社区静态快照（仲裁评级 / 奸商）"] = {
                "result": "degraded",
                "detail": "未更新",
            }
            host.client.community_log = {
                "arb_ratings.json": {"result": "fresh", "checked_at": now - 15},
                "baro_history.json": {"result": "adopted", "checked_at": now - 12},
            }
            before_boot = json.dumps(host._background_status, sort_keys=True)
            boot_recovered = next(r for r in panel.background_rows() if r["key"] == "boot")
            check(
                "社区动态/静态与WM表均已恢复时启动预热自动清掉黄色降级且只读不改原表",
                boot_recovered["status"] == W.OK
                and boot_recovered["result"] == "ok"
                and boot_recovered["last_error"] == ""
                and boot_recovered["last_error_at"] is None
                and boot_recovered["last_success"] == now - 10
                and before_boot == json.dumps(host._background_status, sort_keys=True),
            )
            # 面板手动 refresh / pull 成功后也应调用宿主恢复收敛。
            recovered_calls = []
            host._reconcile_boot_recovery = lambda *tags: recovered_calls.append(tags)
            host.client.refresh_valence = lambda community_only=False, force=False: asyncio.sleep(
                0, result="fresh"
            )
            host.client.refresh_acrichis_week = lambda community_only=False, force=False: (
                asyncio.sleep(0, result="fresh")
            )
            host.client.refresh_community_static = lambda: asyncio.sleep(
                0, result={"arb_ratings.json": "fresh", "baro_history.json": "fresh"}
            )
            await panel.refresh()
            await panel.pull()
            check(
                "面板手动刷新与重抓全通过时通知宿主收敛启动预热降级",
                recovered_calls
                == [
                    ("社区快照（元素加成 / 言录使）", "社区静态快照（仲裁评级 / 奸商）"),
                    ("社区快照（元素加成 / 言录使）",),
                ],
            )
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


asyncio.run(_background_overview_checks())
check(
    "概览后台任务表沿用安全节点渲染、预留状态列宽度并解释成功时间口径",
    'id="background"' in html
    and "renderBackground(ov.background)" in html
    and "#background-panel td:nth-child(2) { min-width: 14em; }" in html
    and "#background-panel table.cards td { min-width: 0; }" in html
    and ':root:not([lang="zh-CN"]) .bg-detail { display: none; }' in html
    and "最近正常检查" in html
    and "不是数据更新时间" in html,
)


def _background_status_dom():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        print("[SKIP] 后台任务状态渲染需 Node.js")
        return
    start = html.index("  function backgroundDetail(")
    end = html.index("  // 待办链接：", start)
    program = r"""
const assert = require("node:assert/strict");
const source = require("node:fs").readFileSync(0, "utf8");
const table = {replaceChildren(...rows) { this.rows = rows; }};
const $ = () => table, unchanged = () => false, fmtTime = x => String(x);
const el = (tag, attrs, ...children) => ({tag, attrs, children});
const catalog = new Set(["background.result.ok", "background.result.degraded", "background.result.error"]);
const templateText = (id, _, fallback) => fallback ?? (id === "word.healthy" ? "正常" : id);
const render = eval(source + "\nrenderBackground");
const healthy = {state: "waiting", result: "ok", status: "ok", detail: "本地数据仍有效", next_run: 37};
render([healthy, {...healthy, result: "degraded", status: "warn", detail: "检查失败"},
  {...healthy, state: "running", detail: "正在取消并释放资源"},
  {state: "running", status: "info", detail: "正在取消并释放资源"},
  {state: "failed", result: "error", status: "stale", last_error: "RuntimeError"},
  {state: "unknown", status: "info"}]);
const [normal, degraded, cancelling, cancellingNoResult, failed, unknown] = table.rows;
const status = row => row.children[1].children;
assert.deepEqual(status(normal), [{tag: "span", attrs: {class: "tag s-ok"}, children: ["正常"]}]);
assert.equal(normal.children[5].children[0], "37");
assert.equal(status(degraded)[2].children[0], "检查失败");
assert.equal(status(degraded)[2].attrs.class, "dim bg-detail");
assert.equal(status(cancelling)[2].children[0], "正在取消并释放资源");
assert.equal(status(cancellingNoResult)[2].attrs.class, "dim");
assert.equal(status(failed)[0].children[0], "background.state.failed");
assert.equal(failed.children[6].children[0], "RuntimeError");
assert.equal(status(unknown)[0].children[0], "background.state.unknown");
"""
    result = subprocess.run(
        [node, "-e", program], input=html[start:end], text=True, capture_output=True, timeout=10
    )
    check("正常等待态只显示正常，时间及异常状态保留", result.returncode == 0, result.stderr)


_background_status_dom()


_compact_targets = set(re.findall(r'data-i18n-text="(panel\.compact\.[a-z_]+)"', html))
_compact_entries = [
    json.loads(line.strip().removesuffix(","))
    for line in html.splitlines()
    if line.strip().startswith('["panel.compact.')
]
check(
    "精简面板文案逐条内置简中、英文和繁中",
    bool(_compact_targets)
    and len(_compact_targets) == len(_compact_entries)
    and _compact_targets == {row[0] for row in _compact_entries}
    and all(len(row) == 4 and all(text.strip() for text in row[1:]) for row in _compact_entries),
)


async def _preview_lifecycle_checks():
    """真实预览/保存入口：取消 HTTP 等待后，线程仍须持锁直到主题恢复。"""
    import threading
    from types import SimpleNamespace

    from core import render as render_module

    original = render_module.theme_state()
    try:
        for mode in ("normal", "failure", "cancel", "late_failure"):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                renderer = render_module.ImageRenderer(root / "cards")

                class Host:
                    _render_lock = asyncio.Lock()

                host = Host()
                host.renderer = renderer
                panel = W.WebPanel(host, PLUGIN)
                entered, release = threading.Event(), threading.Event()
                save_entered = asyncio.Event()
                png_path = root / "preview.png"

                def preview_render(*args):
                    entered.set()
                    if mode in ("cancel", "late_failure"):
                        if not release.wait(5):
                            raise TimeoutError("测试未释放预览线程")
                    if mode in ("failure", "late_failure"):
                        raise RuntimeError("preview test failure")
                    png_path.write_bytes(_b64.b64decode(W._png_data_url().split(",", 1)[1]))
                    return str(png_path)

                panel._preview_r = SimpleNamespace(render=preview_render)
                body = {"colors": {"accent": "#ff0000"}}

                async def get_body():
                    if body["colors"]["accent"] == "#123456":
                        save_entered.set()
                    return body

                panel._body = get_body
                preview, saving = None, None
                with _patch.object(W.logger, "warning") as warning:
                    try:
                        preview = asyncio.create_task(panel.theme_preview())
                        if mode in ("cancel", "late_failure"):
                            assert await asyncio.to_thread(entered.wait, 3)
                            preview.cancel()
                            try:
                                await asyncio.wait_for(preview, 1)
                            except asyncio.CancelledError:
                                pass
                            check(
                                f"预览{mode}：取消立即返回但线程仍占锁",
                                preview.cancelled()
                                and Host._render_lock.locked()
                                and bool(panel._render_tasks)
                                and not release.is_set(),
                            )
                        else:
                            result = await asyncio.wait_for(preview, 3)
                            check(
                                f"预览{mode}：正常返回或明确失败",
                                bool(result.get("png"))
                                if mode == "normal"
                                else result.get("status") == "error",
                            )
                            check(
                                f"预览{mode}：恢复原主题并删除临时图片",
                                render_module.GOLD == render_module._THEME_DEFAULTS["GOLD"]
                                and not png_path.exists(),
                            )
                        body = {"colors": {"accent": "#123456"}}
                        saving = asyncio.create_task(panel.theme_save())
                        await asyncio.wait_for(save_entered.wait(), 2)
                        if mode in ("cancel", "late_failure"):
                            check(
                                f"预览{mode}：保存等候旧预览恢复主题",
                                not saving.done() and Host._render_lock.locked(),
                            )
                            release.set()
                        result = await asyncio.wait_for(saving, 3)
                        await asyncio.sleep(0)
                        check(
                            f"预览{mode}：后续保存的主题与运行状态一致",
                            "saved" in result
                            and renderer.load_appearance()["theme"]["colors"]["accent"] == "#123456"
                            and render_module.GOLD == (18, 52, 86),
                        )
                        check(
                            f"预览{mode}：线程任务与临时图片均已收尾",
                            not panel._render_tasks and not png_path.exists(),
                        )
                        if mode == "late_failure":
                            check(
                                "取消预览后线程异常已取回并记录类型",
                                warning.call_count == 1
                                and warning.call_args.args[-1] == "RuntimeError",
                            )
                    finally:
                        release.set()
                        pending = list(panel._render_tasks)
                        if saving is not None:
                            pending.append(saving)
                        if preview is not None:
                            pending.append(preview)
                        await asyncio.gather(*pending, return_exceptions=True)
    finally:
        render_module.apply_theme(
            original["colors"],
            bg_image=original["bg_image"],
            bg_dim=original["bg_dim"],
            panel_alpha=original["panel_alpha"],
            logo=original["logo"],
        )


asyncio.run(_preview_lifecycle_checks())


async def _theme_upload_concurrency_checks():
    """并发上传得到独立版本，编码失败不会发布半成品。"""
    import io
    import threading
    from types import SimpleNamespace

    from PIL import Image

    for kind in ("bg", "logo"):
        with tempfile.TemporaryDirectory(prefix="wf-theme-concurrent-") as directory:
            root = Path(directory)
            panel = W.WebPanel(
                SimpleNamespace(
                    renderer=SimpleNamespace(theme_dir=root, reload_theme=lambda: None)
                ),
                PLUGIN,
            )
            payload = io.BytesIO()
            Image.new("RGB", (32, 32), "red").save(payload, "PNG")

            class Upload:
                async def read(self, size):
                    return payload.getvalue()

            async def upload():
                return Upload()

            panel._upload_file = upload
            endpoint = panel.theme_upload_bg if kind == "bg" else panel.theme_upload_logo
            barrier = threading.Barrier(2)
            original_save = Image.Image.save
            targets = []

            def concurrent_save(image, target, *args, **kwargs):
                targets.append(target)
                result = original_save(image, target, *args, **kwargs)
                barrier.wait(timeout=5)
                return result

            with _patch.object(Image.Image, "save", concurrent_save):
                results = await asyncio.gather(endpoint(), endpoint())
            check(
                f"{kind} 并发上传：两个合法请求都成功",
                all(result.get("kind") == kind for result in results),
                str(results),
            )
            versions = [result["draft"] for result in results]
            check(
                f"{kind} 并发上传的两个草稿独立且可解码",
                len(set(versions)) == 2
                and all(
                    Image.open(io.BytesIO(panel._theme_drafts[t][1])).size == (32, 32)
                    for t in versions
                ),
            )
            destination = root / f"{kind}.png"
            check(f"{kind} 并发上传不会发布正式文件", not destination.exists())
            existing = payload.getvalue()
            destination.write_bytes(existing)
            unrelated = root / "other-request.png.part"
            unrelated.write_bytes(b"another request")
            targets.clear()

            def failed_save(image, target, *args, **kwargs):
                targets.append(target)
                target.write(b"incomplete PNG")
                raise OSError("simulated write failure")

            with _patch.object(Image.Image, "save", failed_save):
                result = await endpoint()
            check(f"{kind} 上传写入失败：返回错误", result.get("status") == "error")
            check(f"{kind} 上传写入失败：保留原图", destination.read_bytes() == existing)
            check(
                f"{kind} 上传写入失败：清理自己的半成品",
                len(targets) == 1
                and targets[0].closed
                and set(panel._theme_drafts) == set(versions),
            )
            check(
                f"{kind} 上传写入失败：保留其它请求文件",
                unrelated.read_bytes() == b"another request",
            )


asyncio.run(_theme_upload_concurrency_checks())


async def _font_exclusive_publish_checks():
    """跨面板、上传与 URL 导入共用同一目标：先发布者胜出，清理仅限本请求。"""
    from types import SimpleNamespace

    import httpx

    regular = (ROOT / "core/data/fonts/NotoSansCJKsc-Subset-Regular.otf").read_bytes()
    from io import BytesIO
    from fontTools.ttLib import TTFont

    changed = BytesIO()
    with TTFont(BytesIO(regular), recalcTimestamp=False) as font:
        font["name"].setName("SDJK Upload Test", 0, 3, 1, 0x409)
        font.save(changed)
    bold = changed.getvalue()
    assert bold != regular

    class Upload:
        filename = "custom.otf"

        def __init__(self, data, entered=None, release=None):
            self.data, self.entered, self.release = data, entered, release

        async def read(self, count):
            if self.entered is not None:
                self.entered.set()
                await self.release.wait()
            return self.data[:count]

    def panel_for(root, uploaded):
        panel = W.WebPanel(
            SimpleNamespace(renderer=SimpleNamespace(user_font_dir=root), cfg={}), PLUGIN
        )

        async def upload():
            return uploaded

        panel._upload_file = upload
        panel._fonts_state = lambda: {}
        return panel

    for mode in ("upload", "import_late", "import_first"):
        with tempfile.TemporaryDirectory(prefix="wf-font-exclusive-") as directory:
            root = Path(directory)
            destination = root / "custom.otf"
            unrelated = root / "custom.otf.part"
            unrelated.write_bytes(b"other request")
            entered, release = asyncio.Event(), asyncio.Event()
            slow = panel_for(root, Upload(regular, entered, release))
            fast = panel_for(root, Upload(bold))
            pending = None
            try:
                if mode == "upload":
                    pending = asyncio.create_task(slow.font_upload())
                    await entered.wait()
                    winner = await fast.font_upload()
                    release.set()
                    loser = await pending
                    check(
                        "跨面板同名上传：先完成成功、较慢拒绝",
                        winner.get("saved") and loser.get("status") == "error",
                    )
                else:
                    importer = slow if mode == "import_late" else fast
                    importer.p.cfg["allow_private_urls"] = True

                    class Stream(httpx.AsyncByteStream):
                        async def __aiter__(self):
                            if mode == "import_late":
                                entered.set()
                                await release.wait()
                            yield regular if mode == "import_late" else bold

                    async def handler(request):
                        return httpx.Response(200, stream=Stream())

                    importer._http_factory = lambda **kw: httpx.AsyncClient(
                        transport=httpx.MockTransport(handler), **kw
                    )

                    async def body():
                        return {"url": "https://fonts.example/custom.otf"}

                    importer._body = body
                    if mode == "import_first":
                        pending = asyncio.create_task(slow.font_upload())
                        await entered.wait()
                    await importer.font_import_url()
                    if mode == "import_late":
                        await entered.wait()
                        winner = await fast.font_upload()
                        release.set()
                    await importer._font_task
                    if mode == "import_first":
                        release.set()
                        loser = await pending
                        check(
                            "导入先完成：较慢上传拒绝",
                            importer.font_job["state"] == "done" and loser.get("status") == "error",
                        )
                    else:
                        check(
                            "上传先完成：较慢导入失败",
                            winner.get("saved") and importer.font_job["state"] == "failed",
                        )
                check(f"{mode}：先发布字体逐字节保留", destination.read_bytes() == bold)
                check(f"{mode}：无关半成品保留", unrelated.read_bytes() == b"other request")
                check(f"{mode}：自己的半成品已清理", set(root.glob("*.part")) == {unrelated})
            finally:
                release.set()
                tasks = [task for task in (pending, slow._font_task, fast._font_task) if task]
                await asyncio.gather(*tasks, return_exceptions=True)

    for mode in ("download_race", "repair_race", "repair", "repair_failure"):
        with tempfile.TemporaryDirectory(prefix="wf-font-download-") as directory:
            root = Path(directory)
            destination = root / "custom.otf"
            if mode != "download_race":
                destination.write_bytes(b"old small font")
            unrelated = root / "other-request.part"
            unrelated.write_bytes(b"other request")
            entered, release = asyncio.Event(), asyncio.Event()
            downloader = panel_for(root, Upload(regular))
            downloader.p.renderer.reload_fonts = lambda: None
            requested = []

            class DownloadStream(httpx.AsyncByteStream):
                async def __aiter__(self):
                    if mode in ("download_race", "repair_race"):
                        entered.set()
                        await release.wait()
                    yield bold

            async def download_handler(request):
                requested.append(str(request.url))
                return httpx.Response(
                    500 if mode == "repair_failure" else 200, stream=DownloadStream()
                )

            downloader._http_factory = lambda **kw: httpx.AsyncClient(
                transport=httpx.MockTransport(download_handler), **kw
            )
            try:

                async def direct_download():
                    job = downloader.font_job = {"state": "running", "log": []}
                    repair = downloader._font_identity(destination)
                    async with downloader._http_factory() as http:
                        for url in ("https://fonts.example/a.otf", "https://fonts.example/b.otf"):
                            if await downloader._fetch_font(
                                http,
                                url,
                                destination,
                                job,
                                min_bytes=len(bold) - 1,
                                _repair_identity=repair,
                            ):
                                job["state"] = "done"
                                return
                    job["state"] = "failed"

                with _patch.object(panel_fonts, "_MIN_FONT_BYTES", len(bold) - 1):
                    downloader._font_task = asyncio.create_task(direct_download())
                    if mode in ("download_race", "repair_race"):
                        await entered.wait()
                        if mode == "repair_race":
                            destination.unlink()  # 模拟管理员删除原小文件后重新上传。
                        winner = await panel_for(root, Upload(regular)).font_upload()
                        check(
                            f"{mode}：完整下载等待时同名上传成功",
                            winner.get("saved") == "custom.otf",
                        )
                        release.set()
                    await downloader._font_task
                expected = (
                    regular
                    if mode in ("download_race", "repair_race")
                    else bold
                    if mode == "repair"
                    else b"old small font"
                )
                check(f"{mode}：目标内容符合预期", destination.read_bytes() == expected)
                check(f"{mode}：自己的半成品已清理", set(root.glob("*.part")) == {unrelated})
                check(f"{mode}：无关文件保留", unrelated.read_bytes() == b"other request")
                if mode in ("download_race", "repair_race"):
                    check(
                        f"{mode}：回退源也拒绝覆盖新字体",
                        len(requested) == 2 and downloader.font_job["state"] == "failed",
                    )
                if mode not in ("download_race", "repair_race"):
                    check(
                        f"{mode}：任务结果符合预期",
                        downloader.font_job["state"] == ("done" if mode == "repair" else "failed"),
                    )
            finally:
                release.set()
                if downloader._font_task is not None:
                    await asyncio.gather(downloader._font_task, return_exceptions=True)

    for mode in ("oversize", "broken", "cancel"):
        with tempfile.TemporaryDirectory(prefix="wf-font-cleanup-") as directory:
            root = Path(directory)
            existing = root / "existing.otf"
            existing.write_bytes(bold)
            unrelated = root / "custom.otf.part"
            unrelated.write_bytes(b"other request")
            entered, release = asyncio.Event(), asyncio.Event()
            uploaded = Upload(
                b"not a font" * W._IMPORT_MIN_BYTES if mode == "broken" else regular,
                entered if mode == "cancel" else None,
                release,
            )
            panel = panel_for(root, uploaded)
            if mode == "cancel":
                task = asyncio.create_task(panel.font_upload())
                await entered.wait()
                task.cancel()
                result = (await asyncio.gather(task, return_exceptions=True))[0]
                check("上传取消：保持取消状态", isinstance(result, asyncio.CancelledError))
            else:
                limit = len(regular) - 1 if mode == "oversize" else W._IMPORT_MAX_BYTES
                with _patch.object(panel_fonts, "_IMPORT_MAX_BYTES", limit):
                    result = await panel.font_upload()
                check(f"上传{mode}：拒绝无效内容", result.get("status") == "error")
            check(f"上传{mode}：未发布目标", not (root / "custom.otf").exists())
            check(f"上传{mode}：只清自己半成品", set(root.glob("*.part")) == {unrelated})
            check(
                f"上传{mode}：保留原字体与无关文件",
                existing.read_bytes() == bold and unrelated.read_bytes() == b"other request",
            )


asyncio.run(_font_exclusive_publish_checks())


async def _panel_late_request_checks():
    """请求体/上传等待后停用：真实入口拒绝尚未开始的写操作及外呼。"""
    import io
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from PIL import Image

    async def run_request(panel, endpoint, pause, close):
        entered, release = asyncio.Event(), asyncio.Event()

        async def wait():
            entered.set()
            await release.wait()

        pause(wait)
        task = asyncio.create_task(endpoint())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            if close:
                panel.close()
            release.set()
            return await asyncio.wait_for(task, 3)
        finally:
            release.set()
            await asyncio.gather(task, *list(panel._render_tasks), return_exceptions=True)

    bodies = {
        "crawl": {"target": "wm_ranks"},
        "conntest": {"target": "vision"},
        "font_select": {"slot": "regular", "id": "auto"},
        "font_delete": {"id": "probe"},
        "settings_save": {"changes": {"render_mode": "text"}},
        "sub_remove": {"sid": "abcd"},
        "group_push": {"key": "probe", "push": False},
        "push_resume": {"key": "probe"},
        "theme_preview": {"colors": {"accent": "#123456"}},
        "theme_save": {"colors": {"accent": "#123456"}},
        "theme_image_delete": {"kind": "logo"},
    }
    for route, body in bodies.items():
        for close in (False, True):
            with tempfile.TemporaryDirectory(prefix="wf-panel-body-") as directory:
                root = Path(directory)
                appearance = root / "appearance.json"
                appearance.write_text('{"font_regular":"old","theme":{"logo":true}}')
                logo, font = root / "logo.png", root / "probe.ttf"
                logo.write_bytes(b"existing logo")
                font.write_bytes(b"existing font")
                renderer = SimpleNamespace(
                    appearance_path=appearance,
                    theme_dir=root,
                    user_font_dir=root,
                    load_appearance=lambda: json.loads(appearance.read_text()),
                    reload_theme=Mock(),
                    reload_fonts=Mock(),
                )

                class Config(dict):
                    def save_config(self):
                        self.saved = True

                conf = Config()
                conf.saved = False
                client = SimpleNamespace(start_rank_crawl=Mock(return_value=(True, 0, 0)))
                target = SimpleNamespace(scope="probe-session", umo="probe-session")
                subs = SimpleNamespace(all=lambda: [target], remove=AsyncMock(return_value=1))
                groups = SimpleNamespace(set_switch=AsyncMock(), set_pause=AsyncMock())

                class Host:
                    _render_lock = asyncio.Lock()

                host = Host()
                host.renderer, host.client, host.subs = renderer, client, subs
                host.groups, host._config, host.cfg = groups, conf, {}
                panel = W.WebPanel(host, PLUGIN)
                panel._fonts_state = lambda: {}
                panel._font_path_of = lambda *args: font
                panel._umo_of = lambda key: "probe-session"
                panel._test_vision_resolve = Mock(return_value={"ok": True})
                if route == "theme_preview":
                    panel._locked = AsyncMock(return_value={"png": "data:image/png;base64,probe"})
                before = appearance.read_bytes()

                def pause(wait):
                    async def get_body():
                        await wait()
                        return body

                    panel._body = get_body

                with _patch.object(panel_sources, "freshness", return_value=[]):
                    response = await run_request(panel, getattr(panel, route), pause, close)
                effects = {
                    "crawl": client.start_rank_crawl.call_count > 0,
                    "conntest": panel._test_vision_resolve.call_count > 0,
                    "font_select": renderer.reload_fonts.call_count > 0,
                    "font_delete": not font.exists(),
                    "settings_save": conf.saved,
                    "sub_remove": subs.remove.await_count > 0,
                    "group_push": groups.set_switch.await_count > 0,
                    "push_resume": groups.set_pause.await_count > 0,
                    "theme_preview": (
                        panel._locked.await_count > 0 if route == "theme_preview" else False
                    ),
                    "theme_save": appearance.read_bytes() != before,
                    "theme_image_delete": not logo.exists(),
                }
                check(
                    f"请求体等待{route}：{'停用后拒绝' if close else '仍启用正常执行'}",
                    not effects[route] and response.get("status") == "error"
                    if close
                    else effects[route] and response.get("status") != "error",
                    str(response),
                )
                if close:
                    check(
                        f"请求体等待{route}：原外观与图片字体保留",
                        appearance.read_bytes() == before and logo.exists() and font.exists(),
                    )

    for route in ("font_upload", "theme_upload_bg", "theme_upload_logo"):
        for phase in ("multipart", "read"):
            for close in (False, True):
                with tempfile.TemporaryDirectory(prefix="wf-panel-upload-close-") as directory:
                    root = Path(directory)
                    payload = io.BytesIO()
                    Image.new("RGB", (32, 32), "red").save(payload, "PNG")
                    data = (
                        b"probe-font" * W._IMPORT_MIN_BYTES
                        if route == "font_upload"
                        else payload.getvalue()
                    )
                    renderer = SimpleNamespace(
                        theme_dir=root, user_font_dir=root, reload_theme=lambda: None
                    )
                    panel = W.WebPanel(SimpleNamespace(renderer=renderer), PLUGIN)
                    panel._fonts_state = lambda: {}
                    panel._check_cjk_font = lambda path: ""

                    def pause(wait):
                        class Upload:
                            filename = "probe.ttf"

                            async def read(self, size):
                                if phase == "read":
                                    await wait()
                                return data[:size]

                        async def upload():
                            if phase == "multipart":
                                await wait()
                            return Upload()

                        panel._upload_file = upload

                    response = await run_request(panel, getattr(panel, route), pause, close)
                    name = {
                        "font_upload": "probe.ttf",
                        "theme_upload_bg": "bg.png",
                        "theme_upload_logo": "logo.png",
                    }[route]
                    published = (
                        (root / name).exists()
                        if route == "font_upload"
                        else (
                            response.get("draft") in panel._theme_drafts
                            and not (root / name).exists()
                        )
                    )
                    check(
                        f"上传等待{route}/{phase}：停用与正常请求都遵循发布边界",
                        not published
                        and not panel._theme_drafts
                        and response.get("status") == "error"
                        if close
                        else published and response.get("status") != "error",
                        str(response),
                    )
                    check(
                        f"上传等待{route}/{phase}/{close}：无本请求半成品",
                        not list(root.glob("*.part")),
                    )


asyncio.run(_panel_late_request_checks())


async def _panel_queued_render_close_checks():
    """关闭前排队的操作不能开工；已开工线程仍执行完整收尾。"""
    import threading
    from types import SimpleNamespace
    from unittest.mock import Mock

    for close in (False, True):

        class Host:
            _render_lock = asyncio.Lock()

        panel = W.WebPanel(Host(), PLUGIN)
        fn = Mock(return_value="done")
        await Host._render_lock.acquire()
        task = asyncio.create_task(panel._locked(fn))
        try:
            while not panel._render_tasks:
                await asyncio.sleep(0)
            if close:
                panel.close()
            Host._render_lock.release()
            result = (await asyncio.gather(task, return_exceptions=True))[0]
            check(
                f"渲染排队：{'停用后不启动线程' if close else '正常获得锁执行'}",
                isinstance(result, W._PanelClosed) and fn.call_count == 0
                if close
                else result == "done" and fn.call_count == 1,
            )
        finally:
            if Host._render_lock.locked():
                Host._render_lock.release()
            await asyncio.gather(task, return_exceptions=True)

    for route in ("theme_preview", "theme_save", "theme_image_delete"):
        for close in (False, True):
            with tempfile.TemporaryDirectory(prefix="wf-panel-queue-route-") as directory:
                root = Path(directory)
                appearance, logo = root / "appearance.json", root / "logo.png"
                appearance.write_text('{"font_regular":"kept","theme":{"logo":true}}')
                logo.write_bytes(b"original logo bytes")
                before, logo_before = appearance.read_bytes(), logo.read_bytes()

                class Host:
                    _render_lock = asyncio.Lock()

                host = Host()
                host.renderer = SimpleNamespace(
                    theme_dir=root,
                    appearance_path=appearance,
                    load_appearance=lambda: json.loads(appearance.read_text()),
                    reload_theme=Mock(),
                    fonts=None,
                )
                panel = W.WebPanel(host, PLUGIN)
                preview_path = root / "preview.png"

                def preview(*args):
                    preview_path.write_bytes(_b64.b64decode(W._png_data_url().split(",", 1)[1]))
                    return str(preview_path)

                panel._preview_r = SimpleNamespace(render=preview)

                async def body():
                    return {"kind": "logo", "colors": {"accent": "#123456"}}

                panel._body = body
                await Host._render_lock.acquire()
                task = asyncio.create_task(getattr(panel, route)())
                try:
                    while not panel._render_tasks:
                        await asyncio.sleep(0)
                    check(
                        f"渲染排队{route}/{close}：取得锁前配置与图片字节不变",
                        appearance.read_bytes() == before and logo.read_bytes() == logo_before,
                    )
                    if close:
                        panel.close()
                    Host._render_lock.release()
                    response = await asyncio.wait_for(task, 2)
                    if close:
                        check(
                            f"渲染排队{route}：停用后拒绝完整提交且保留原字节",
                            response == panel._gone()
                            and host.renderer.reload_theme.call_count == 0
                            and appearance.read_bytes() == before
                            and logo.read_bytes() == logo_before,
                            str(response),
                        )
                    else:
                        check(
                            f"渲染排队{route}：启用时完整提交正常成功",
                            response.get("status") != "error"
                            and (
                                bool(response.get("png")) and appearance.read_bytes() == before
                                if route == "theme_preview"
                                else host.renderer.reload_theme.call_count == 1
                                and appearance.read_bytes() != before
                                and (
                                    not logo.exists()
                                    if route == "theme_image_delete"
                                    else logo.read_bytes() == logo_before
                                )
                            ),
                            str(response),
                        )
                finally:
                    if Host._render_lock.locked():
                        Host._render_lock.release()
                    await asyncio.gather(task, *list(panel._render_tasks), return_exceptions=True)

    for route in ("theme_save", "theme_image_delete"):
        with tempfile.TemporaryDirectory(prefix="wf-panel-running-commit-") as directory:
            root = Path(directory)
            appearance, logo = root / "appearance.json", root / "logo.png"
            appearance.write_text('{"font_regular":"kept","theme":{"logo":true}}')
            logo.write_bytes(b"original")
            entered, release = threading.Event(), threading.Event()
            applied = []

            def reload_theme():
                entered.set()
                if not release.wait(3):
                    raise TimeoutError("测试未释放主题提交")
                applied.append(json.loads(appearance.read_text())["theme"])

            class Host:
                _render_lock = asyncio.Lock()

            host = Host()
            host.renderer = SimpleNamespace(
                theme_dir=root,
                appearance_path=appearance,
                load_appearance=lambda: json.loads(appearance.read_text()),
                reload_theme=reload_theme,
            )
            panel = W.WebPanel(host, PLUGIN)

            async def body():
                return {"kind": "logo", "colors": {"accent": "#123456"}}

            panel._body = body
            task = asyncio.create_task(getattr(panel, route)())
            try:
                assert await asyncio.to_thread(entered.wait, 2)
                panel.close()
                check(
                    f"主题提交{route}已开工：关闭不拆开提交",
                    Host._render_lock.locked() and not task.done(),
                )
                release.set()
                response = await asyncio.wait_for(task, 2)
                check(
                    f"主题提交{route}已开工：关闭后完整重载并成功返回",
                    response.get("status") != "error"
                    and len(applied) == 1
                    and json.loads(appearance.read_text())["font_regular"] == "kept"
                    and (
                        applied[0]["logo"] is False and not logo.exists()
                        if route == "theme_image_delete"
                        else applied[0]["colors"]["accent"] == "#123456"
                    ),
                    str(response),
                )
            finally:
                release.set()
                await asyncio.gather(task, *list(panel._render_tasks), return_exceptions=True)

    class Host:
        _render_lock = asyncio.Lock()

    panel = W.WebPanel(Host(), PLUGIN)
    entered, release = threading.Event(), threading.Event()
    finished = []

    def running():
        entered.set()
        if not release.wait(3):
            raise TimeoutError("测试未释放线程")
        finished.append("restored")
        return "done"

    task = asyncio.create_task(panel._locked(running))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        panel.close()
        check("渲染已开工：停用不打断线程或释放锁", Host._render_lock.locked() and not task.done())
        release.set()
        result = await asyncio.wait_for(task, 2)
        check("渲染已开工：停用后线程收尾完成", result == "done" and finished == ["restored"])
    finally:
        release.set()
        await asyncio.gather(task, *list(panel._render_tasks), return_exceptions=True)


asyncio.run(_panel_queued_render_close_checks())


async def _appearance_merge_thread_checks():
    """同面板主题线程与字体配置合并写入不丢字段；不承诺跨实例或外部进程协调。"""
    import threading
    from types import SimpleNamespace

    with tempfile.TemporaryDirectory(prefix="wf-panel-appearance-") as directory:
        path = Path(directory) / "appearance.json"
        path.write_text('{"kept":true}')
        entered, release, contended = threading.Event(), threading.Event(), threading.Event()
        reads = []

        def load():
            app = json.loads(path.read_text())
            reads.append(1)
            if len(reads) == 1:
                entered.set()
                if not release.wait(10):
                    raise TimeoutError("测试未释放配置写入")
            return app

        panel = W.WebPanel(SimpleNamespace(), PLUGIN)
        lock = panel._appearance_lock

        class ObservedLock:
            def __enter__(self):
                if not lock.acquire(blocking=False):
                    contended.set()
                    lock.acquire()

            def __exit__(self, *exc):
                lock.release()

        panel._appearance_lock = ObservedLock()
        renderer = SimpleNamespace(appearance_path=path, load_appearance=load)
        first = asyncio.create_task(
            asyncio.to_thread(panel._save_appearance, renderer, {"theme": {"logo": False}})
        )
        second = None
        try:
            assert await asyncio.to_thread(entered.wait, 2)

            second = asyncio.create_task(
                asyncio.to_thread(panel._save_appearance, renderer, {"font_regular": "chosen"})
            )
            assert await asyncio.to_thread(contended.wait, 5)
            check("同面板外观合并：前一读改写完成前后一个不能读取旧快照", len(reads) == 1)
            release.set()
            await asyncio.wait_for(asyncio.gather(first, second), 2)
            check(
                "同面板外观合并：主题字体和无关字段均保留",
                json.loads(path.read_text())
                == {"kept": True, "theme": {"logo": False}, "font_regular": "chosen"},
            )
        finally:
            release.set()
            await asyncio.gather(
                first, *([second] if second is not None else []), return_exceptions=True
            )


asyncio.run(_appearance_merge_thread_checks())


async def _manual_crawl_result_checks():
    """手动结果绑定当前Task，不把正常返回整数等同于抓取成功。"""
    for kind in ("rank", "riven"):
        for result, want_state, want_status in (
            ("ok", "completed", W.OK),
            ("degraded", "completed", W.WARN),
            ("error", "failed", W.STALE),
        ):
            panel = _panel()
            key = "manual_" + kind
            panel.p._background_status = {key: {"result": "ok", "detail": "其它轮次"}}

            async def finish():
                return 7

            task = asyncio.create_task(finish())
            outcome = {
                "result": result,
                "detail": "本轮结果",
                "last_attempt": 100,
                "last_finished": 101,
            }
            task._wf_crawl_status = outcome
            setattr(
                panel.p.client,
                "_rank_crawl_task" if kind == "rank" else "_riven_rt_crawl_task",
                task,
            )
            await task
            row = next(r for r in panel.background_rows() if r["key"] == key)
            check(
                f"手动{kind}/{result}：正常整数返回仍按本轮结果展示",
                task.result() == 7
                and row["result"] == result
                and row["state"] == want_state
                and row["status"] == want_status
                and row["detail"] == "本轮结果"
                and row["last_attempt"] == 100
                and row["last_finished"] == 101,
                str(row),
            )
            panel.p.client._rank_save_failed = result != "error"
            panel.p.client._rank_source_empty = result != "degraded"
            panel.p._background_status[key] = {"result": "error", "detail": "后续自动抓取"}
            after = next(r for r in panel.background_rows() if r["key"] == key)
            check(f"手动{kind}/{result}：后续共享状态不覆盖已完成结果", after == row)

    for target in ("wm_ranks", "riven_rt"):
        panel = _panel()

        async def body():
            return {"target": target}

        def reject(*args, **kwargs):
            raise W.WarframeAPIError("客户端正在关闭")

        panel._body = body
        panel.p.client.start_rank_crawl = reject
        panel.p.client.start_riven_rt_crawl = reject
        response = await panel.crawl()
        check(
            f"手动{target}：客户端关闭返回明确错误而非started",
            response.get("status") == "error" and "state" not in response,
        )


asyncio.run(_manual_crawl_result_checks())


async def _theme_delete_commit_failure_checks():
    """真实渲染器/删除入口：配置提交或unlink失败时不丢原图，不留内存磁盘分叉。"""
    from unittest.mock import patch

    from PIL import Image
    from core import render as R

    original_state = R.theme_state()
    try:
        for kind in ("bg", "logo"):
            field = "bg_image" if kind == "bg" else "logo"
            for mode in ("normal", "config_fail", "unlink_fail", "rollback_fail"):
                with tempfile.TemporaryDirectory(prefix="wf-theme-delete-fault-") as directory:
                    root = Path(directory)
                    (root / "theme").mkdir()
                    image = root / "theme" / f"{kind}.png"
                    Image.new("RGB", (32, 32), (123, 45, 67)).save(image, "PNG")
                    image_bytes = image.read_bytes()
                    appearance = root / "appearance.json"
                    initial = {
                        "unrelated": "keep",
                        "theme": {field: True, "colors": {"accent": "#123456"}},
                    }
                    appearance.write_text(json.dumps(initial, ensure_ascii=False, indent=1))
                    config_bytes = appearance.read_bytes()
                    renderer = R.ImageRenderer(root / "cards")

                    class Host:
                        _render_lock = asyncio.Lock()

                    host = Host()
                    host.renderer = renderer
                    panel = W.WebPanel(host, PLUGIN)

                    async def body():
                        return {"kind": kind}

                    panel._body = body
                    actual_write, actual_unlink = W.paths.atomic_write_text, Path.unlink
                    writes = []

                    def write(path, *args, **kwargs):
                        if Path(path) == appearance:
                            writes.append(1)
                            if mode == "config_fail" or (
                                mode == "rollback_fail" and len(writes) > 1
                            ):
                                raise OSError("synthetic configuration write failure")
                        return actual_write(path, *args, **kwargs)

                    def unlink(path, *args, **kwargs):
                        if Path(path) == image and mode in ("unlink_fail", "rollback_fail"):
                            raise OSError("synthetic image unlink failure")
                        return actual_unlink(path, *args, **kwargs)

                    error, response = None, None
                    with (
                        patch.object(W.paths, "atomic_write_text", write),
                        patch.object(Path, "unlink", unlink),
                    ):
                        try:
                            response = await panel.theme_image_delete()
                        except OSError as exc:
                            error = exc
                    check(
                        f"主题删除{kind}/{mode}：成功或失败准确返回",
                        response == {"deleted": kind} and error is None
                        if mode == "normal"
                        else response is None and isinstance(error, OSError),
                    )
                    if mode == "normal":
                        check(
                            f"主题删除{kind}/正常：原图已删且配置内存均禁用",
                            not image.exists()
                            and renderer.load_appearance()["theme"][field] is False
                            and R.theme_state()[field] is None,
                        )
                    else:
                        check(
                            f"主题删除{kind}/{mode}：保留原图原字节",
                            image.exists() and image.read_bytes() == image_bytes,
                        )
                        if mode != "rollback_fail":
                            check(
                                f"主题删除{kind}/{mode}：保留原配置与内存主题",
                                appearance.read_bytes() == config_bytes
                                and R.theme_state()[field] is not None,
                            )
                    before_reload = R.theme_state()[field] is not None
                    renderer.reload_theme()
                    check(
                        f"主题删除{kind}/{mode}：重载前后运行状态一致",
                        before_reload == (R.theme_state()[field] is not None),
                    )
                    check(
                        f"主题删除{kind}/{mode}：不覆盖其它配置",
                        renderer.load_appearance()["unrelated"] == "keep",
                    )
                    if mode == "rollback_fail":
                        check(
                            f"主题删除{kind}/回滚失败：报错但按实际磁盘状态重载",
                            len(writes) == 2
                            and renderer.load_appearance()["theme"][field] is False
                            and R.theme_state()[field] is None,
                        )
                    await asyncio.gather(*list(panel._render_tasks), return_exceptions=True)
    finally:
        R.apply_theme(
            original_state["colors"],
            bg_image=original_state["bg_image"],
            bg_dim=original_state["bg_dim"],
            panel_alpha=original_state["panel_alpha"],
            logo=original_state["logo"],
        )


asyncio.run(_theme_delete_commit_failure_checks())


async def _font_delete_commit_failure_checks9():
    """真实选择→删除：失败保留原文件/选择；回滚失败则按真实磁盘重载。"""
    import shutil
    from unittest.mock import patch
    from core import render as R

    source = next(path for path in R._Fonts.PACKED if path.exists())
    cases = (
        ("normal", "both"),
        ("config_fail", "both"),
        ("unlink_fail", "both"),
        ("rollback_fail", "both"),
        ("unlink_fail", "regular"),
        ("normal", "auto"),
        ("unlink_fail", "auto"),
    )
    original_theme = R.theme_state()
    try:
        for mode, selection in cases:
            with tempfile.TemporaryDirectory(prefix="wf-font-delete9-") as directory:
                root = Path(directory)
                (root / "fonts").mkdir()
                target = root / "fonts" / "synthetic-user.ttc"
                shutil.copyfile(source, target)
                original_font = target.read_bytes()
                renderer = R.ImageRenderer(root / "cards")
                panel = W.WebPanel(type("FontHost", (), {"renderer": renderer})(), PLUGIN)
                chosen = {"both": ("regular", "bold"), "regular": ("regular",), "auto": ()}[
                    selection
                ]
                initial = {"unrelated": "keep", "theme": {"colors": {"accent": "#123456"}}}
                renderer.appearance_path.write_text(json.dumps(initial))

                async def select_body():
                    return {
                        "slot": "both" if selection == "both" else "regular",
                        "id": W.font_id(target),
                    }

                panel._body = select_body
                if chosen:
                    await panel.font_select()
                initial = renderer.load_appearance()

                async def delete_body():
                    return {"id": W.font_id(target)}

                panel._body = delete_body
                original_write, original_unlink = W.paths.atomic_write_text, Path.unlink
                writes = []

                def write(path, *args, **kwargs):
                    if Path(path) == renderer.appearance_path:
                        writes.append(1)
                        if mode == "config_fail" or (mode == "rollback_fail" and len(writes) > 1):
                            raise OSError("synthetic config write failure")
                    return original_write(path, *args, **kwargs)

                def unlink(path, *args, **kwargs):
                    if path == target and mode in ("unlink_fail", "rollback_fail"):
                        raise PermissionError("synthetic font unlink denial")
                    return original_unlink(path, *args, **kwargs)

                error, response = None, None
                with (
                    patch.object(W.paths, "atomic_write_text", write),
                    patch.object(Path, "unlink", unlink),
                ):
                    try:
                        response = await panel.font_delete()
                    except OSError as exc:
                        error = exc
                label = f"字体删除 {mode}/{selection}"
                check(
                    f"{label}：操作结果准确",
                    response is not None and response.get("deleted") == target.name
                    if mode == "normal"
                    else isinstance(error, OSError),
                )
                check(
                    f"{label}：仅成功才删除原文件",
                    not target.exists()
                    if mode == "normal"
                    else target.read_bytes() == original_font,
                )
                current = renderer.load_appearance()
                expected = dict(initial)
                if mode in ("normal", "rollback_fail"):
                    for slot in chosen:
                        expected.pop("font_" + slot, None)
                check(
                    f"{label}：配置选择与提交结果一致且无关字段保留",
                    current == expected,
                    str(current),
                )
                before = (renderer.fonts.regular, renderer.fonts.bold)
                renderer.reload_fonts()
                check(
                    f"{label}：即时字体与重载结果一致",
                    before == (renderer.fonts.regular, renderer.fonts.bold),
                    str(before),
                )
                if mode == "rollback_fail":
                    check(
                        f"{label}：回滚失败仍按磁盘重载",
                        len(writes) == 2
                        and all(current.get("font_" + slot) is None for slot in chosen),
                    )
    finally:
        R.apply_theme(**original_theme)


asyncio.run(_font_delete_commit_failure_checks9())


# ---- 2026-11-01：背景图显示方式、关于页来源链接、数据新鲜度「用于」 ----
_pc = _panel()
check(
    "主题候选：显示方式只认 BG_FITS，非法值回退铺满",
    _pc._theme_candidate({"bg_fit": "tile"})["bg_fit"] == "tile"
    and _pc._theme_candidate({"bg_fit": "<x>"})["bg_fit"] == "cover"
    and _pc._theme_candidate({})["bg_fit"] == "cover",
)
_cand = _pc._theme_candidate({"bg_fit": "custom", "bg_pos": "br", "bg_scale": 999})
_cand0 = _pc._theme_candidate({"bg_pos": "<x>", "bg_scale": "abc"})
check(
    "主题候选：位置只认九宫格、缩放夹在 10–200",
    (_cand["bg_pos"], _cand["bg_scale"]) == ("br", 200)
    and (_cand0["bg_pos"], _cand0["bg_scale"]) == ("c", 60),
)
_src_rows = W.about_info()["sources"]
check(
    "关于页按安装清单显示图标来源",
    [row["source"] for row in _src_rows if row["id"] == "icon"] == [edition.PROFILE["icon_credit"]]
    and bool(edition.PROFILE["icon_credit"].strip()),
)
check(
    "关于页每个来源带链接列表，链接都是 http(s)",
    all(isinstance(x.get("links"), list) for x in _src_rows)
    and all(u.startswith(("https://", "http://")) for x in _src_rows for u in x["links"])
    and sum(bool(x["links"]) for x in _src_rows) >= len(_src_rows) - 1,
)
_fr = W.freshness()
check(
    "数据新鲜度每行都写明用于哪些指令",
    all(r.get("used") for r in _fr) and set(W.FRESH_USED) == {r["item"] for r in _fr},
    str([r["item"] for r in _fr if not r.get("used")]),
)
check(
    "页面：新鲜度表有「用于」列、概览过期提示带影响、关于页渲染来源链接、外观有显示方式选择",
    "<th>用于</th>" in _html
    and 'templateText("freshness.impact", {}), used' in _html
    and '"data", stale ? "refresh" : "view", r.used_key ? templateText(r.used_key, {})' in _html
    and 'class: "srclink"' in _html
    and 'id="bgFit"' in _html
    and "bg_fit: TH.cur.bg_fit, bg_pos: TH.cur.bg_pos, bg_scale: TH.cur.bg_scale" in _html
    and '<option value="custom">' in _html
    and "推荐：PNG / JPG / WebP" in _html,
)
# ---- b12：订阅标识文案、来源链接在宿主 sandbox（无 allow-popups）下改为地址框 + 复制 / 打开回退 ----
check(
    "订阅开关叫「显示完整标识」，页面与面板后端不再把平台标识叫「号码」",
    "显示完整标识" in _html
    and "显示完整号码" not in _html
    and "号码" not in _html
    and all(
        "号码" not in module.read_text(encoding="utf-8")
        for module in [ROOT / "host/webpanel.py", *(ROOT / "host/panel").glob("*.py")]
    )
    and "OpenID" in _html,
)
_about_js = _html[_html.index("async function loadAbout()") : _html.index("// —— 概览 ——")]
check(
    "关于页来源不放点不开的新标签链接，地址框可选中，复制有剪贴板→execCommand→手动三级回退并提示结果",
    'target: "_blank"' not in _about_js
    and 'class: "linkbox"' in _html
    and "navigator.clipboard.writeText(text)" in _html
    and 'document.execCommand("copy")' in _html
    and "请长按或按 Ctrl+C" in _html
    and 'templateText("about.link.no_tab", {})' in _about_js
    and '["about.link.no_tab", "无法打开新标签页。"' in _html
    and '"about.link.copied" : "about.link.manual_copy"' in _about_js
    and "else copy(true)" in _about_js,
)


# ---- b13：视觉模型设置单独分组、各字段「留空」按实际路由说明、诊断只宣称覆盖兼容主渠道 ----
_vg = dict(W.SETTINGS_GROUPS)
check(
    "六个视觉渠道字段各在视觉模型分组里（紫卡双路和可选复读同组、识卡单独一组），不再落入「其他」",
    _vg.get("视觉模型 · 兼容主渠道") == ["vision_provider_id"]
    and _vg.get("视觉模型 · 紫卡识别")
    == ["vision_provider_id_riven", "vision_provider_id_line", "vision_provider_id_line_recheck"]
    and _vg.get("视觉模型 · 配卡识别（识卡）")
    == ["vision_provider_id_scan", "vision_provider_id_scan_equipment"]
    and not any(
        f["key"].startswith("vision_provider_id")
        for g in st10["groups"]
        if g["title"] == "其他"
        for f in g["fields"]
    ),
)
check(
    "冷却 / 并发 / 详情模式归「识图行为」组",
    set(_vg.get("识图行为", [])) == {"scan_cooldown", "scan_max_concurrent", "scan_detail_mode"},
)
_ve = _html[_html.index("const VISION_EMPTY = {") : _html.index("const VISION_KEYS")]
check(
    "渠道选择器：每个视觉字段有自己的「留空」说明，不再统一写「留空 = 自动挑选」",
    "留空 = 自动挑选" not in _html
    and all(
        k in _ve
        for k in (
            "vision_provider_id:",
            "vision_provider_id_riven:",
            "vision_provider_id_line:",
            "vision_provider_id_scan:",
        )
    )
    and "（留空）沿用兼容主渠道" in _ve
    and "（留空）与紫卡主读用同一渠道" in _ve
    and "当前值，不在已加载的渠道里" in _html,
)
check(
    "诊断按钮不再以「识卡渠道」概称（b14 起改为四路解析 + 按任务真调）",
    "识卡渠道 · " not in _html and "视觉 · 路由解析" in _html and "视觉 · 真调" in _html,
)
check(
    "解析结果文案为「兼容主渠道」",
    "兼容主渠道（按优先级）" in Path(panel_vision.__file__).read_text(encoding="utf-8"),
)


# ---- b14：四路已保存路由（vision_routes）与按任务真调（vision_live + route）的页面接线 ----
_js = _html[_html.index('<script type="module">') :]
check(
    "真调只在「视觉 · 真调」按钮里发出，且带所选任务 route；旧的 data-test 视觉按钮已移除",
    _js.count('target: "vision_live"') == 1
    and 'apiPost("conntest", { target: "vision_live", route })' in _js
    and 'data-test="vision' not in _html
    and all(f'<option value="{r}">' in _html for r in ("compat", "riven", "line", "scan")),
)
check(
    "已保存路由走零模型的 vision_routes，在识图页详细自定义的完整路由里展示（b17 起为常驻静态区块）",
    'apiPost("conntest", { target: "vision_routes" })' in _js
    and 'id="visionSaved"' in _html
    and "<b>未保存预览</b>" in _html
    and "<b>已保存路由</b>" in _html,
)
_vs = _js[_js.index("const VSOURCE = {") : _js.index("const vSource")]
check(
    "来源按后端 source_mode 七种取值逐一说明，未登记的值原样标出不推断",
    all(
        f"{m}:" in _vs
        for m in (
            "automatic",
            "explicit",
            "explicit_unavailable",
            "inherit_compat",
            "inherit_riven",
            "fallback_riven",
            "unknown",
        )
    )
    and "后端返回了未识别的来源" in _js,
)
check(
    "调用审计：按渠道方法尝试计数，HTTP 次数为 null 时写「未统计」，未发送原因逐项说明",
    '"provider_text_chat_call"' in _js
    and '"provider_method_invoked"' in _js
    and "HTTP 次数未统计" in _js
    and all(
        f"{k}:" in _js
        for k in (
            "no_candidates",
            "success_stop",
            "budget_limit",
            "panel_closed",
            "test_busy",
            "invalid_route",
        )
    )
    and "不测识别准确率" in _js,
)
check(
    "旧伤害行读取不作为现行步骤展示（只有 legacy_damage_rows_active 为 true 才显示）",
    "L.legacy_damage_rows_active === true" in _js
    and "伤害栏" not in _html
    and "伤害栏" not in (ROOT / "_conf_schema.json").read_text(encoding="utf-8"),
)
check(
    "诊断调用上限写明不是费用上限；无可用渠道时不写「尝试 0 路」",
    "不是费用上限" in _js and "没有可用渠道，本页真调不会发送" in _js,
)


async def _vision_compare_api_checks():
    """纯合成图片与provider验证管理生命周期，不读取真图或GT。"""
    import io
    from hashlib import sha256
    from types import SimpleNamespace
    from unittest.mock import patch

    from PIL import Image

    from core.vision_prompts import VisionPromptStore

    image_bytes = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(image_bytes, format="PNG")
    image = "data:image/png;base64," + _b64.b64encode(image_bytes.getvalue()).decode()
    secret = "password=合成秘密"

    with tempfile.TemporaryDirectory() as folder:
        provider = _Prov("synthetic/compare", reply='{"panel":{"attack_speed":"2/秒"}}')
        panel = _panel(provs=[provider])
        panel.p.context = SimpleNamespace(get_all_providers=lambda: [provider])
        store = VisionPromptStore(Path(folder) / "prompts.json")
        panel.p.vision_prompts = store
        saved = store.apply(provider.pid, "scan_panel", "save", 0, "合成草稿A")
        before = store.path.read_bytes()
        query = {}
        panel._query = lambda key, default="": query.get(key, default)

        async def post(method, body):
            async def read():
                return dict(body)

            panel._body = read
            return await getattr(panel, method)()

        base = {
            "provider_id": provider.pid,
            "task": "scan_panel",
            "image": image,
            "candidate_source": "draft",
            "revision": saved["revision"],
        }

        async def prepare(**changes):
            return await post("vision_compare_prepare", {**base, **changes})

        catalog = await panel.vision_prompt_presets()
        query.update(preset_id="scan_panel_json_v2_draft", task="scan_panel")
        detail = await panel.vision_prompt_presets()
        check(
            "对比方案目录与详情：候选标实验和未评测，摘要不含全文",
            catalog.get("ok") is True
            and len(catalog.get("presets", [])) == 2
            and all("prompt" not in p for p in catalog["presets"])
            and detail.get("ok") is True
            and detail.get("prompt")
            and detail.get("status") == "实验",
        )
        query.clear()
        expiring = (await prepare())["token"]
        snapshot = panel._compare_jobs[expiring]
        expiry_handle = snapshot["expiry_handle"]
        loop = asyncio.get_running_loop()
        with patch.object(loop, "time", return_value=loop.time() + 601):
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        check(
            "超过 600 秒且没有后续请求时主动释放待执行图片",
            expiring not in panel._compare_jobs
            and "prepared" not in snapshot
            and expiry_handle.cancelled()
            and provider.calls == 0,
        )
        async with panel._test_lock:
            prepared = await prepare()
            available = await panel.vision_prompt_presets()
        check(
            "持有真调锁时仍可准备快照和读取目录，零模型调用",
            prepared.get("ok") is True
            and available.get("ok") is True
            and provider.calls == 0
            and prepared.get("attempted") == 0
            and prepared.get("actual_http_requests") == 0,
        )
        check(
            "准备结果冻结图片及提示词摘要，不返回图片数据",
            prepared.get("expires_in") == 600
            and prepared.get("provider_call_cap") == 2
            and prepared["image"]["input_sha256"] == sha256(image_bytes.getvalue()).hexdigest()
            and prepared["image"]["input_width"] == 400
            and prepared["image"]["input_height"] == 200
            and prepared["prompts"]["candidate"]["sha256"]
            == sha256("合成草稿A".encode()).hexdigest()
            and image not in json.dumps(prepared, ensure_ascii=False),
        )
        conflict = await prepare(revision=0)
        check(
            "准备草稿拒绝过期修订，不改store",
            conflict.get("ok") is False
            and conflict.get("code") == "revision_conflict"
            and store.path.read_bytes() == before
            and provider.calls == 0,
        )
        preset = await prepare(candidate_source="preset", preset_id="scan_panel_json_v2_draft")
        check(
            "固定方案可直接准备且不保存草稿、不启用",
            preset.get("ok") is True
            and store.path.read_bytes() == before
            and store.view(provider.pid, "scan_panel")["active"] is None,
        )
        invalid_image = await prepare(image="data:image/png;base64," + secret)
        unknown_preset = await prepare(candidate_source="preset", preset_id="missing")
        invalid_source = await prepare(candidate_source="automatic")
        check(
            "准备拒绝无效图片、未知固定方案和来源，不泄露图片/密码",
            all(r.get("ok") is False for r in (invalid_image, unknown_preset, invalid_source))
            and secret not in json.dumps(invalid_image, ensure_ascii=False)
            and provider.calls == 0,
        )
        empty = await prepare(task="scan_mods", revision=0)
        unknown_provider = await prepare(provider_id="missing")
        duplicate = _Prov(provider.pid)
        panel.p.context = SimpleNamespace(get_all_providers=lambda: [provider, duplicate])
        ambiguous = await prepare()
        panel.p.context = SimpleNamespace(get_all_providers=lambda: [provider])
        check(
            "准备拒绝空草稿、缺失渠道和重复渠道ID且零模型",
            all(r.get("ok") is False for r in (empty, unknown_provider, ambiguous))
            and provider.calls == 0,
        )
        no_confirm = await post("vision_compare_run", {"token": prepared["token"]})
        unknown = await post("vision_compare_run", {"token": "unknown", "confirm": True})
        async with panel._test_lock:
            busy = await post("vision_compare_run", {"token": prepared["token"], "confirm": True})
        check(
            "未确认、未知token和共享忙锁均不调用模型",
            all(r.get("ok") is False for r in (no_confirm, unknown, busy)) and provider.calls == 0,
        )

        query["token"] = prepared["token"]
        unread = await panel.vision_compare_status()
        check(
            "首次执行请求未送达：状态查询只读未开始，图片仍待执行且零渠道调用",
            unread["state"] == "ready"
            and "prepared" not in unread
            and unread["attempted"] == provider.calls == 0,
        )
        timer = panel._compare_jobs[prepared["token"]]["expiry_handle"]
        # run冻结的是准备时的草稿，即使随后修改也不重读。
        store.apply(provider.pid, "scan_panel", "save", saved["revision"], "合成草稿B")
        seen = []
        real_text_chat = provider.text_chat

        async def recording(**kwargs):
            seen.append(kwargs["prompt"])
            return await real_text_chat(**kwargs)

        provider.text_chat = recording
        result = await post("vision_compare_run", {"token": prepared["token"], "confirm": True})
        cached = await post("vision_compare_run", {"token": prepared["token"], "confirm": True})
        check(
            "实际引擎串行两侧且候选使用准备时原文；重复token只读缓存",
            result.get("ok") is True
            and provider.calls == 2
            and len(seen) == 2
            and seen[1] == "合成草稿A"
            and cached.get("cached") is True
            and image not in json.dumps(result),
        )

        recovered = await panel.vision_compare_status()
        check(
            "完成后丢回执：纯查询取回同一结果，零新增渠道调用并已取消计时",
            recovered["state"] == "done"
            and recovered["result"] == cached
            and provider.calls == 2
            and recovered["attempted"] == 0
            and timer.cancelled(),
        )
        panel._compare_jobs[preset["token"]]["expires"] = time.monotonic() - 1
        expired = await post("vision_compare_run", {"token": preset["token"], "confirm": True})
        check(
            "过期token拒绝执行并清理快照，不追加模型调用",
            expired.get("ok") is False
            and provider.calls == 2
            and preset["token"] not in panel._compare_jobs,
        )

        # 面板真调与同图对比按实际渠道共用插件账号桶；准备及拒绝均不增加外发。
        from core.commands.vision import _VISION_LIMITS

        provider.provider_config = {"provider_source_id": "fixture-account"}
        with patch.dict(_VISION_LIMITS, provider=1):
            token = (await prepare(revision=2))["token"]
            assert panel.p.reserve_vision_provider_budget("source:fixture-account")
            denied = await post("vision_compare_run", {"token": token, "confirm": True})
            live = await panel._test_vision_live()
            check(
                "账号满额时准备成功，双侧对比和面板真调均零外发",
                live["not_sent_reason"] == "provider_budget"
                and provider.calls == 2
                and denied["attempted"] == live["attempted"] == 0
                and denied["actual_http_requests"] == live["actual_http_requests"] == 0
                and all(
                    side["not_sent_reason"] == "provider_budget"
                    for side in denied["sides"].values()
                ),
            )

        # 注入仅用于生命周期：异常包含图片/密码时不能直出管理响应。
        async def failing(*args, **kwargs):
            raise RuntimeError(image + secret)

        failure_token = (await prepare(revision=2))["token"]
        with patch.object(panel_comparison, "run_comparison", failing):
            failed = await post("vision_compare_run", {"token": failure_token, "confirm": True})
        serialized = json.dumps(failed, ensure_ascii=False)
        check(
            "对比内部异常脱敏并释放共享锁",
            failed.get("ok") is False
            and failed.get("code") == "comparison_failed"
            and failed.get("attempted") is None
            and failed.get("sent") is None
            and failed.get("actual_http_requests") is None
            and image not in serialized
            and secret not in serialized
            and not panel._test_lock.locked(),
        )

        # 用真实慢provider验证取消传播，第二侧不得发送，token不可重新执行。
        entered = asyncio.Event()

        async def slow(**kwargs):
            provider.calls += 1
            entered.set()
            await asyncio.Event().wait()

        provider.text_chat = slow
        token = (await prepare(revision=2))["token"]
        running = asyncio.create_task(post("vision_compare_run", {"token": token, "confirm": True}))
        await asyncio.wait_for(entered.wait(), 2)
        query["token"] = token
        before_query = provider.calls
        status = await panel.vision_compare_status()
        check(
            "纯查询执行中任务不追加渠道调用",
            status["state"] == "running" and provider.calls == before_query,
        )
        duplicate_run = await post("vision_compare_run", {"token": token, "confirm": True})
        calls = provider.calls
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)
        rerun = await post("vision_compare_run", {"token": token, "confirm": True})
        check(
            "运行中重复拒绝；取消释放锁且不发第二侧、token不可重发",
            duplicate_run.get("ok") is False
            and not panel._test_lock.locked()
            and provider.calls == calls
            and rerun.get("ok") is False
            and rerun.get("code") == "cancelled"
            and rerun.get("cached") is True
            and rerun.get("attempted") is None
            and rerun.get("sent") is None
            and rerun.get("actual_http_requests") is None,
        )

        entered.clear()
        token = (await prepare(revision=2))["token"]
        running = asyncio.create_task(post("vision_compare_run", {"token": token, "confirm": True}))
        await asyncio.wait_for(entered.wait(), 2)
        calls = provider.calls
        cleanup = panel.close()
        await asyncio.wait_for(asyncio.gather(running, return_exceptions=True), 2)
        if cleanup:
            await cleanup
        closed = await post("vision_compare_run", {"token": token, "confirm": True})
        check(
            "关闭面板取消对比任务，不发送第二侧且拒绝重跑",
            closed.get("ok") is False and provider.calls == calls and not panel._test_lock.locked(),
        )


asyncio.run(_vision_compare_api_checks())


async def _terminate_waits_for_compare_checks():
    """编译真实卸载入口，验证对比清理完成后才关闭连接池。"""
    import ast
    from types import SimpleNamespace

    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    methods = [
        node
        for cls in tree.body
        if isinstance(cls, ast.ClassDef)
        for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in ("terminate", "_log_task_death")
    ]
    scope = {"asyncio": asyncio, "logger": W.logger}
    cls = ast.ClassDef(name="CompareHost", bases=[], keywords=[], body=methods, decorator_list=[])
    exec(
        compile(
            ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])),
            str(ROOT / "main.py"),
            "exec",
        ),
        scope,
    )
    host = scope["CompareHost"]()
    started, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    closed = []

    async def compare():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
            await release.wait()

    async def nop():
        pass

    async def close_client():
        closed.append(True)

    host.client = SimpleNamespace(close=close_client)
    host.push = SimpleNamespace(stop=nop)
    host._panel = W.WebPanel(host, PLUGIN)
    task = asyncio.create_task(compare())
    host._panel._compare_task = task
    await started.wait()
    stopping = asyncio.create_task(host.terminate())
    await asyncio.wait_for(cancelled.wait(), 1)
    await asyncio.sleep(0)
    check(
        "真实terminate等待对比取消清理，清理未完成前不关闭client",
        host._panel.closed and not stopping.done() and not closed,
    )
    release.set()
    await asyncio.wait_for(stopping, 1)
    check("真实terminate在对比退出后完成连接池关闭", task.done() and closed == [True])


asyncio.run(_terminate_waits_for_compare_checks())


async def _vision_compare_prepare_capacity_checks():
    import io
    import threading
    from types import SimpleNamespace
    from unittest.mock import patch

    from PIL import Image

    image_file = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(image_file, format="PNG")
    image = "data:image/png;base64," + _b64.b64encode(image_file.getvalue()).decode()
    provider = _Prov("synthetic/capacity")
    panel = _panel(provs=[provider])
    panel.p.context = SimpleNamespace(get_all_providers=lambda: [provider])
    base = {
        "provider_id": provider.pid,
        "task": "scan_panel",
        "image": image,
        "candidate_source": "preset",
        "preset_id": "scan_panel_json_v2_draft",
    }

    async def prepare(**changes):
        # 每个请求体即时返回；两个并发调用各自持有独立body快照。
        async def body():
            return {**base, **changes}

        panel._body = body
        return await panel.vision_compare_prepare()

    legacy = await prepare(preset_id="legacy_v1")
    inherited = await prepare(task="scan_title")
    check(
        "两侧提示词相同的原版/继承方案拒绝准备，零模型且不占槽",
        legacy.get("ok") is False
        and inherited.get("ok") is False
        and provider.calls == 0
        and not panel._compare_jobs,
    )
    initial = [await prepare() for _ in range(3)]
    check(
        "前三个有效准备各占一槽，准备仍零模型",
        all(item.get("ok") is True for item in initial)
        and len(panel._compare_jobs) == 3
        and provider.calls == 0,
    )

    async def bad_body():
        raise ValueError("请求体读取失败")

    panel._body = bad_body
    with _patch.object(panel_comparison, "prepare_image", side_effect=AssertionError):
        try:
            await panel.vision_compare_prepare()
        except ValueError:
            pass
        else:
            raise AssertionError("读取错误未传播")
    assert not panel._compare_preparing
    assert not (await prepare(image="bad"))["ok"]
    with patch.object(W.asyncio, "to_thread", side_effect=OSError("提交失败")):
        assert not (await prepare())["ok"]
    assert not panel._compare_preparing

    entered = asyncio.Event()
    release = threading.Event()
    count = 0
    loop = asyncio.get_running_loop()
    real_prepare_image = W.prepare_image

    def blocked_prepare(*args):
        nonlocal count
        count += 1
        loop.call_soon_threadsafe(entered.set)
        if not release.wait(5):
            raise AssertionError("等待释放预处理线程超时")
        return real_prepare_image(*args)

    async def full_before_body():
        async def unread():
            raise AssertionError("满额时不应读请求体")

        panel._body = unread
        result = await asyncio.wait_for(panel.vision_compare_prepare(), 1)
        assert result["code"] == "prepare_capacity" and result["attempted"] == 0

    with patch.object(panel_comparison, "prepare_image", blocked_prepare):
        first = asyncio.create_task(prepare())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            await full_before_body()
            check("三份快照并发准备时仅一个线程启动，另一请求立即满额", count == 1)
        finally:
            release.set()
        assert (await first)["ok"] and len(panel._compare_jobs) == 4
    await full_before_body()
    panel._compare_jobs[initial[0]["token"]]["expires"] = time.monotonic() - 1
    replacement = await prepare()
    check(
        "过期释放槽后可准备新任务，仍至多四槽",
        replacement.get("ok") is True
        and len(panel._compare_jobs) == 4
        and initial[0]["token"] not in panel._compare_jobs
        and provider.calls == 0,
    )

    # 手动释放后，分别检查取消请求和停用插件时线程的真实寿命。
    async def release_body():
        return {"token": replacement["token"]}

    panel._body = release_body
    assert (await panel.vision_compare_release())["released"]
    for unloading in (False, True):
        entered.clear()
        release.clear()
        with patch.object(panel_comparison, "prepare_image", blocked_prepare):
            request = asyncio.create_task(prepare())
            try:
                await asyncio.wait_for(entered.wait(), 2)
                (worker,) = panel._compare_preparing.values()
                if unloading:
                    drain = panel.close()
                    assert drain is not None and not drain.done()
                else:
                    request.cancel()
                    try:
                        await request
                    except asyncio.CancelledError:
                        pass
                    else:
                        raise AssertionError("取消未传播")
                    await full_before_body()
                assert not worker.done()
            finally:
                release.set()
            if unloading:
                await drain
                assert (await request)["code"] == "closed"
                assert not panel._compare_jobs
            else:
                await worker
                assert len(panel._compare_jobs) == 3
            assert not panel._compare_preparing
    check("坏图及读体失败归还容量，取消和卸载均等待实际线程释放名额", provider.calls == 0)


asyncio.run(_vision_compare_prepare_capacity_checks())


# ---- b15：视觉提示词方案（vision_prompts / vision_prompt_update）的页面接线 ----
_vp = _js[_js.index("// —— 视觉提示词方案") : _js.index("// —— 依赖与资源")]
check(
    "提示词方案：目录与详情走 vision_prompts（详情参数交给 bridge 编码），写操作只走 vision_prompt_update",
    'bridge.apiGet("vision_prompts", {})' in _vp
    and 'bridge.apiGet("vision_prompts", { provider_id: pid, task })' in _vp
    and _vp.count('bridge.apiPost("vision_prompt_update", body)') == 1
    and "conntest" not in _vp
    and "vision_live" not in _vp,
)
check(
    "提示词方案：保存才带 text，启用 / 恢复只带修订号；三个动作分开",
    "const body = { provider_id: pid, task, action, revision: v.revision };" in _vp
    and 'if (action === "save") body.text = text;' in _vp
    and all(f'vpUpdate("{a}")' in _vp for a in ("save", "activate", "reset")),
)
check(
    "提示词方案：字数按码点计并取后端上限；迟到的详情按序号丢弃；冲突与失败不重试、保留编辑框",
    "Array.from(" in _vp
    and "max_prompt_length" in _vp
    and "if (seq !== VP.seq) return;" in _vp
    and 'e.code === "revision_conflict"' in _vp
    and "页面不会自动重试或覆盖" in _vp
    and "编辑框里的文字已保留" in _vp,
)
check(
    "提示词方案：有未保存改动时启用不可用、切换前先处理；提示词按纯文本显示",
    "先「保存草稿」再启用" in _vp
    and "VP.pending = { pid, task }" in _vp
    and 'el("pre", { class: "vpText", "data-raw": true }, text)' in _vp
    and "innerHTML" not in _vp,
)
check(
    "自动刷新避开按钮操作、可见的字体轮询与未保存设置",
    len(re.findall(r"opCount\s*\+=\s*1", _js)) == len(re.findall(r"opCount\s*-=\s*1", _js)) == 4
    and "!opCount && !(fontRunning && fontPollVisible()) && !Object.keys(state.edits).length" in _js
    and "button:disabled" not in _js,
)


# ---- b16：固定方案（vision_prompt_presets）与同图对比（vision_compare_prepare / run）的页面接线 ----
_ps = _js[_js.index("// —— 固定方案") : _js.index("// —— 同图对比")]
_vc = _js[_js.index("// —— 同图对比") : _js.index("// —— 依赖与资源")]
check(
    "固定方案：目录与单步原文走 vision_prompt_presets，按 ok 判定；复制只进编辑框，不写方案、不调用对比",
    'bridge.apiGet("vision_prompt_presets", {})' in _ps
    and 'bridge.apiGet("vision_prompt_presets", { preset_id: id, task })' in _ps
    and "d.ok !== true" in _ps
    and 'vpOpenEditor("preset"' in _ps
    and "vision_prompt_update" not in _ps
    and "vision_compare" not in _ps,
)
check(
    "固定方案：状态、评测样本数与验证边界取后端字段；继承原版的步骤写明仍是原版；页面不写「最优」「提升」",
    "p.boundary_key" in _ps
    and "p.status_code" in _ps
    and "p.offline_validation_code" in _ps
    and "p.samples_per_model" in _ps
    and "p.repeats_per_image_and_scheme" in _ps
    and 'templateText("vision.preset.no_override"' in _ps
    and "此步骤仍是内置原版" in _js
    and not any(k in _ps + _vc for k in ("最优", "准确率提升", "更准")),
)
check(
    "同图对比：准备与执行各只有一处调用；执行固定带 confirm:true 与准备令牌，确认要再点一次",
    _vc.count('bridge.apiPost("vision_compare_prepare", body)') == 1
    and _vc.count('bridge.apiPost("vision_compare_run", { token: p.d.token, confirm: true })') == 1
    and 'vcArm("run", vcRun)' in _vc
    and "vision_live" not in _vc,
)
check(
    "同图对比：草稿候选带当前修订号，未保存改动不参与；输入变化或令牌过期后不能执行；迟到的准备不采用",
    "body.revision = v.revision" in _vc
    and "对比只用已保存草稿" in _vc
    and "vcKey() !== p.key" in _vc
    and "Date.now() >= p.expiresAt" in _vc
    and "if (seq !== VC.prepSeq) return;" in _vc,
)
check(
    "同图对比：HTTP 次数为 null 时写「未统计」；失败一侧照常展示；模型原文与解析字段按纯文本显示",
    "HTTP 次数未统计" in _vc
    and 'VC_FAIL = new Set(["渠道账号调用额度已用完", "调用超时", "渠道调用失败", "未发送"])' in _vc
    and "JSON.stringify(s.parsed, null, 2)" in _vc
    and "vpTextBox(s.raw_text" in _vc
    and "innerHTML" not in _vc,
)
check(
    "同图对比：忙（attempted=0 且无令牌字段）时保留令牌；宿主抛错时允许用同一令牌再请求",
    'd.attempted === 0 && !("token" in d)' in _vc
    and 'p.state = "unknown"' in _vc
    and 'bridge.apiGet("vision_compare_status", { token: p.d.token })' in _vc
    and 'vcArm("run", vcRun) : vcQuery()' in _vc,
)


print()


def _panel_privacy_and_compare_ui():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        print("[SKIP] 面板隐私和对比状态机需 Node.js")
        return

    def snippet(start, end):
        return _js[_js.index(start) : _js.index(end, _js.index(start))]

    code = {
        "load": snippet("let loadGen = 0", "async function reloadPanel"),
        "toggle": "" if edition.MODERN else snippet('$("reveal").onchange', "let dataActionSeq"),
        "modern": edition.MODERN,
        "query": snippet("async function vcQuery()", "function vcTextBlock"),
        "clock": snippet("function vcRender()", "const img = VC.img;") + "}",
        "theme": snippet("function thDirty()", "// 外观标签")
        + snippet(
            "function thBody()",
            "function updateThemeActions" if edition.MODERN else "function luminance",
        ),
    }
    program = r"""
const vm = require('node:vm'), assert = require('node:assert/strict');
const src = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const pending = [], dom = {}, cache = {}, state = {ov:null};
const $ = id => dom[id] ||= {value:'',replaceChildren(...nodes){this.textContent=nodes.join('');}};
const noop = ()=>{};
const c = vm.createContext({$, state, memoSig:cache, subsOpen:new Set(), subsClosed:new Set(),
  dashboardPalette:{ticket:()=>0,load:noop},nextCommandSnapshot:()=>1,
  commandSnapshot:0, curView:'push', showErr:noop, memoReset:noop, fetchRes:async()=>{},
  setDisplayClock:()=>false, applyDisabledCommands:noop, fmtTime:noop, renderFresh:noop, renderPush:noop,
  renderSubs(s){$('subs').textContent=cache.subs=JSON.stringify(s);},
  renderOverview(){cache.overview=JSON.stringify(state.ov);}, renderComm:noop, renderReg:noop, renderLedger:noop,
  bridge:{apiGet:(_,params)=>new Promise((resolve,reject)=>pending.push({params,resolve,reject}))}});
vm.runInContext(src.load + src.toggle, c);
(async()=>{
  const raw = {subs:{total:1,sessions:['raw-user-id']}}, masked = {subs:{total:1,sessions:['masked']}};
  if(src.modern) {
    // 虚空的浏览器无原文开关。过时响应即便携带原文也不能覆盖当前快照。
    const older=c.load(), late=pending.shift(), current=c.load(), request=pending.shift();
    assert.equal(Object.hasOwn(request.params,"reveal"), false);
    request.resolve(masked); await current;
    late.resolve(raw); await older;
    assert.equal(state.ov.subs.sessions[0],"masked");
    assert(!JSON.stringify([state,dom,cache]).includes('raw-user-id'));
    const failed=c.load(); pending.shift().reject(new Error("offline")); await failed;
    assert.equal(state.ov.subs.sessions[0],"masked");
  } else {
  $('reveal').checked=true;
  const first=c.load(); pending.shift().resolve(raw); await first;
  const older=c.load(), late=pending.shift();
  $('subsFilter').value='raw-user-id'; c.subsOpen.add('raw-user-id');
  $('reveal').checked=false;
  const disabling=$('reveal').onchange(), request=pending.shift();
  assert.equal(request.params.reveal,'0');
  function assertMasked(){
    assert(!JSON.stringify([state,dom,cache,[...c.subsOpen],[...c.subsClosed]]).includes('raw-user-id'));
  }
  assertMasked();
  request.reject(new Error('offline')); await disabling;
  late.resolve({subs:{sessions:['raw-user-id']}}); await older; assertMasked();
  const retry=c.load();pending.shift().resolve(masked);await retry;assertMasked();
  assert.equal(state.ov.subs.sessions[0],'masked');

  }
  const p={key:'original',state:'unknown',d:{token:'old'},expiresAt:Date.now()+100000};
  let key='new image',reply='ready',clears=0,executions=0,queries=0;
  Object.assign(c,{VC:{prep:p,timer:1},vcNode:{isConnected:true},curView:'vision',visionAdv:true,
    document:{visibilityState:'visible'},RM_SWITCH:{},vcIntegrityBlock:()=>'',vcKey:()=>key,
    setInterval:()=>1, clearInterval:()=>{clears++;},
    bridge:{apiGet:async(ep)=>{assert.equal(ep,'vision_compare_status');queries++;
      return {ok:true,token:'old',state:reply,result:{token:'old',cached:true}};},
      apiPost:async()=>{executions++;}}});
  vm.runInContext(src.query+src.clock,c);
  await c.vcRun(); await c.vcQuery(); key='original'; await c.vcRun();
  assert.equal(executions,0);assert.equal(queries,1);assert(p.invalidated);
  p.state='unknown';reply='done';await c.vcQuery();
  assert.equal(c.VC.result.d.cached,true);assert.equal(executions,0);assert.equal(c.VC.timer,0);
  p.state='ready';p.invalidated=false;c.vcRender();assert(c.VC.timer);
  c.curView='push';c.vcRender();assert.equal(c.VC.timer,0);
  c.curView='vision';p.expiresAt=Date.now()-1;$('vcLeft').dataset={expired:'1'};
  $('vcLeft').textContent='expired';c.vcTick();assert.equal($('vcLeft').textContent,'expired');
  c.VC.prep=null;c.vcRender();assert.equal(c.VC.timer,0);assert(clears>0);

  c.TH={cur:{colors:{},use_bg:true,use_logo:true,image_drafts:{}},orig:null};
  if(src.modern){
    c.TH.cur.palettes={void:{}};
    c.TH.meta={slots:[],palettes:{void:{defaults:{}}}};
  }
  c.same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);c.themeColors=x=>x;
  vm.runInContext(src.theme,c);c.TH.orig=c.thBody();assert(!c.thDirty());
  for(const kind of ['bg','logo']){
    c.TH.cur.image_drafts[kind]='new-version';assert(c.thDirty());
    assert.equal(c.thBody().image_drafts[kind],'new-version');
    delete c.TH.cur.image_drafts[kind];assert(!c.thDirty());
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
    result = subprocess.run(
        [node, "-e", program], input=json.dumps(code), text=True, capture_output=True, timeout=15
    )
    check(
        "面板行为：隐藏时立即擦除，失败和乱序保持脱敏；旧任务只读、停表及已启用图片草稿可保存",
        result.returncode == 0,
        result.stderr,
    )


_panel_privacy_and_compare_ui()


async def _compare_retained_cache_checks():
    """纯合成验证终态容量、TTL、释放及审计边界。"""
    from types import SimpleNamespace
    from unittest.mock import patch

    provider = _Prov("synthetic/cache")
    panel = _panel(provs=[provider])
    panel.p.context = SimpleNamespace(get_all_providers=lambda: [provider])
    counter = 0

    def seed():
        nonlocal counter
        counter += 1
        token = str(counter)
        panel._compare_jobs[token] = {
            "state": "ready",
            "expires": time.monotonic() + 600,
            "info": {"provider_id": provider.pid, "task": "scan_panel"},
            "provider": provider,
            "prepared": {},
            "original": "a",
            "candidate": "b",
        }
        return token

    async def post(method, token, **extra):
        async def body():
            return {"token": token, "confirm": True, **extra}

        panel._body = body
        return await getattr(panel, method)()

    calls = 0

    async def compare(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"ok": True, "attempted": 2, "sent": True, "actual_http_requests": None}

    with patch.object(panel_comparison, "run_comparison", compare):
        first = seed()
        await post("vision_compare_run", first)
        for _ in range(5):
            await post("vision_compare_run", seed())
        cached = await post("vision_compare_run", first)
        check(
            "连续六次对比释放待执行槽，首token缓存不重发",
            calls == 6 and not panel._compare_jobs and cached.get("cached") is True,
        )
        for _ in range(30):
            await post("vision_compare_run", seed())
        evicted = await post("vision_compare_run", first)
        check(
            "终态缓存严格32条，被淘汰token拒绝且不重放",
            len(panel._compare_results) == 32
            and evicted.get("code") == "token_unavailable"
            and calls == 36,
        )
        newest = str(counter)
        panel._compare_results[newest]["expires"] = time.monotonic() - 1
        expired = await post("vision_compare_run", newest)
        check(
            "终态TTL过期删除并拒绝重放", expired.get("code") == "token_unavailable" and calls == 36
        )
        token = seed()
        released = await post("vision_compare_release", token)
        repeated = await post("vision_compare_release", token)
        refused = await post("vision_compare_run", token)
        check(
            "ready释放回收槽且幂等，释放token不能运行",
            released.get("released") is True
            and repeated.get("cached") is True
            and token not in panel._compare_jobs
            and refused.get("code") == "token_unavailable"
            and released.get("attempted") == 0
            and released.get("sent") is False
            and released.get("actual_http_requests") == 0
            and calls == 36,
        )
        token = seed()
        panel._compare_jobs[token]["state"] = "running"
        busy = await post("vision_compare_release", token)
        check(
            "release不取消running，忙响应准确零调用",
            busy.get("code") == "busy"
            and busy.get("attempted") == 0
            and busy.get("sent") is False
            and busy.get("actual_http_requests") == 0,
        )
        panel._compare_jobs.pop(token)
        token = seed()
        panel.p.context = SimpleNamespace(get_all_providers=lambda: [])
        changed = await post("vision_compare_run", token)
        again = await post("vision_compare_run", token)
        check(
            "provider_changed在引擎前拒绝且缓存零调用审计",
            changed.get("code") == "provider_changed"
            and changed.get("attempted") == 0
            and changed.get("sent") is False
            and changed.get("actual_http_requests") == 0
            and again.get("cached") is True
            and calls == 36,
        )
    panel.close()
    check("close清理pending与终态缓存", not panel._compare_jobs and not panel._compare_results)


asyncio.run(_compare_retained_cache_checks())


async def _compare_closed_boundary_checks():
    """关闭前/读取请求期间/图片线程处理期间均返回可穿透宿主的明确code。"""
    from types import SimpleNamespace
    from unittest.mock import patch

    def is_closed(result):
        return (
            result.get("ok") is False
            and result.get("code") == "closed"
            and result.get("attempted") == 0
            and result.get("sent") is False
            and result.get("actual_http_requests") == 0
            and "status" not in result
        )

    panel = _panel()

    async def no_request():
        raise AssertionError("关闭后不应读取request")

    panel._body = no_request
    panel.close()
    prepare = await panel.vision_compare_prepare()
    release = await panel.vision_compare_release()
    check(
        "关闭后prepare/release不读取request并返回closed零调用",
        is_closed(prepare) and is_closed(release),
    )

    for method in ("vision_compare_prepare", "vision_compare_release"):
        panel = _panel()

        async def close_during_body():
            panel.close()
            return {"token": "synthetic"}

        panel._body = close_during_body
        result = await getattr(panel, method)()
        check(f"{method}读取body期间关闭返回closed且无status信封", is_closed(result))

    provider = _Prov("synthetic/close-thread")
    panel = _panel(provs=[provider])
    panel.p.context = SimpleNamespace(get_all_providers=lambda: [provider])

    async def body():
        return {
            "provider_id": provider.pid,
            "task": "scan_panel",
            "candidate_source": "preset",
            "preset_id": "scan_panel_json_v2_draft",
        }

    panel._body = body

    async def close_during_thread(*args, **kwargs):
        panel.close()
        return {"task": "scan_panel"}

    with patch.object(W.asyncio, "to_thread", close_during_thread):
        result = await panel.vision_compare_prepare()
    check(
        "prepare图片预处理等待期间关闭返回closed且不留快照",
        is_closed(result) and not panel._compare_jobs and provider.calls == 0,
    )


asyncio.run(_compare_closed_boundary_checks())

# ---- b17 / b18：识图独立页（紫卡与配卡识卡分区）、详细自定义开关、分页保存与返修 ----
_b17 = _js[_js.index("// —— 识图页") : _js.index("// —— 本地紫卡 OCR")]
_ocr = _js[_js.index("// —— 本地紫卡 OCR") : _js.index("// —— 视觉提示词方案")]
_save_js = _js[_js.index("async function saveScope(") : _js.index("function discardScope(")]
_load_js = _js[_js.index("async function loadSettings(") : _js.index("async function saveScope(")]
check(
    "分页保存：只提交本页范围内的改动；重新读取设置不清空另一页的未保存改动",
    "const changes = scopeEdits(scope);" in _save_js
    and 'bridge.apiPost("settings_save", { changes })' in _save_js
    and "changes: state.edits" not in _js
    and "state.edits = {}" not in _load_js
    and "same(state.edits[k], state.orig[k])" in _load_js,
)
check(
    "保存等待期间的最后输入：按旧基线取当前值，用保存回执更新基线并保留后续草稿",
    "const submitted = changes[k], want = curVal(k)" in _save_js
    and "d.values[k] : submitted" in _save_js
    and "if (same(want, submitted) || same(want, v))" in _save_js
    and "else state.edits[k] = want" in _save_js,
)
check(
    "紫卡和配卡识卡分别存设置，识卡模型、详情和排查位于引擎页",
    "const VISION_SCOPE = new Set([...VISION_KEYS," in _js
    and 'const V_RIVEN = ["vision_provider_id_riven", "vision_provider_id_line"];' in _b17
    and (
        (
            'const V_SCAN = ["vision_provider_id_scan", "vision_provider_id_scan_equipment", "scan_detail_mode"];'
            in _b17
            and 'const V_BEHAVIOR = ["scan_cooldown", "scan_max_concurrent", "lab_scan_diagnostics"];'
            in _b17
            and '"scan_debug_save"' not in _js
        )
        if edition.MODERN
        else (
            'const V_SCAN = ["vision_provider_id_scan", "vision_provider_id_scan_equipment", "scan_detail_mode", "scan_debug_save"];'
            in _b17
            and 'const V_BEHAVIOR = ["scan_cooldown", "scan_max_concurrent"];' in _b17
        )
    )
    and 'const V_ADV = ["vision_provider_id", "vision_provider_id_line_recheck"];' in _b17
    and 'ENGINE_SCOPE.has(k) ? "engine"' in _js
    and "vpPanel()" not in _js[_js.index("function renderSettings()") : _js.index("const SAVEBAR")],
)
check(
    "详细自定义：默认关闭，偏好只存浏览器本地且读写失败回落；开关撤销真调确认、关闭时释放未执行快照，不写方案或配置",
    "let visionAdv = false;" in _b17
    and 'try { visionAdv = window.localStorage.getItem(ADV_KEY) === "1"; } catch { visionAdv = false; }'
    in _b17
    and 'if (!visionAdv) vcHide("关闭详细自定义");' in _b17
    and 'vcHide("离开识图页")' in _b17
    and "vlRevoke();" in _b17
    and "vision_prompt_update" not in _b17
    and "settings_save" not in _b17,
)
check(
    "识图页常驻节点：提示词方案与同图对比各挂载一次，任务切换节点整体移到高级区顶部，ID 唯一",
    '$("vpMount").replaceWith(vpPanel());' in _b17
    and '$("vcMount").replaceWith(vcPanel());' in _b17
    and '$("vAdvTabs").append($("vpGroups"));' in _b17
    and '$("visionAdvBox").hidden = !visionAdv;' in _b17
    and all(
        _html.count(f'id="{i}"') == 1
        for i in (
            "vpMount",
            "vcMount",
            "visionSaved",
            "visionRoutes",
            "vpState",
            "vrBtn",
            "vlBtn",
            "vlRoute",
            "r-vlive",
            "vSave",
            "save",
            "vRiven",
            "vScan",
            "vOcr",
            "vLegacy",
            "vAdvTabs",
        )
    ),
)
check(
    "任务区生效状态：读不到写「状态未知」；留空继承兼容主渠道注明迁移前兼容模式，严格独立后留空写明停止；已启用自定义写明关闭高级不会停用",
    "状态未知（${vr.err}）" in _b17
    and "状态未知（${VP.cat.customized_error" in _b17
    and '"vision.routes.inherited_pending" : "vision.routes.inherited"' in _b17
    and "当前沿用旧配置的兼容主渠道（迁移前兼容模式）" in _html
    and "已严格独立，这一任务会停止" in _b17
    and 'r?.source_mode === "unconfigured"' in _b17
    and "后端调用层尚未与另一类彻底隔离" not in _b17
    and "关闭详细自定义不会停用它们。" in _b17
    and "（渠道未加载）" in _b17,
)
check(
    "视觉真调双确认带上下文：首击记录上下文，二击与发送前再核对；显隐、离页、隐藏、保存、解析都撤销旧确认",
    'const vlCtx = () => [curGroup(), $("vlRoute").value, state.vrGen || 0, visionAdv ? 1 : 0, curView, document.visibilityState]'
    in _js
    and 'if (!b.classList.contains("arm") || vlArmCtx !== vlCtx()) {' in _js
    and "if (tok !== vlTok || vlCtx() !== ctx)" in _js
    and 'document.addEventListener("visibilitychange"' in _js
    and 'if (scope === "vision") vlRevoke();' in _save_js
    and _js.count('apiPost("conntest", { target: "vision_live", route })') == 1,
)
check(
    "迟到 / 未采用快照的释放失败进入待释放清单，可主动重试（只释放原对象）；关高级 / 离页的释放失败同样可重试",
    "async function vcReleaseLate(d)" in _js
    and "VC.orphans.push(o);" in _js
    and "async function vcRetryOrphan(o)" in _js
    and "await vcReleaseLate(d)" in _js
    and "VC.orphans.push({ d: p.d" in _js,
)
_scan_at = _html.index('<details class="panel grp vtask" id="vScan"')
_scan_html = _html[_scan_at : _html.index("</details>", _scan_at)]
check(
    "配卡模型槽位单独放在伤害引擎页",
    _html.index('<section data-view="engine">')
    < _scan_at
    < _html.index('<section data-view="vision">')
    and _html.count('id="vScanChan"') == 1,
)
check(
    "本地紫卡 OCR：管理状态以后端为准、摘要取统一快照；未声明 implemented 则暂停；不提交 settings_save、不用浏览器存储；识卡区没有本地 OCR 控件或占位行",
    'const OCR_API = { status: "riven_ocr_status"' in _ocr
    and "d.implemented !== true" in _ocr
    and "settings_save" not in _ocr
    and not any(
        w in _ocr for w in ("localStorage", "sessionStorage", "indexedDB", "caches.", "innerHTML")
    )
    and "尚未接入" not in _ocr
    and "OCR" not in _scan_html
    and "不提供（只为紫卡准备）" not in _js
    and 'const rm = group === "riven" ? rivenMode() : null;' in _js
    and '...(rm ? [["本地 OCR", rmLocalSummary(rm), true]] : [])' in _js
    and "m.basis.local_state" in _js,
)
check(
    "本地 OCR 校验完整状态和检查响应；写入开始作废旧 GET，写入期间不发新 GET",
    "function ocrStatus(d)" in _ocr
    and "Number.isSafeInteger(d.revision)" in _ocr
    and "d.engines.every" in _ocr
    and 'typeof d.check_ok !== "boolean"' in _ocr
    and "d.findings.every" in _ocr
    and "++OCR.seq; // mutation" in _ocr
    and "if (OCR.busy) return;" in _ocr
    and "ocrAdopt(d);" in _ocr,
)
check(
    "本地 OCR 高级路径默认折叠，保存与检查使用同一修订，一步切换启停",
    'el("details", { class: "ocrBlock", id: "ocrManual", open: !!$("ocrManual")?.open }' in _ocr
    and 'ocrPost("save", { ...f, revision: st.revision, check: true }' in _ocr
    and 'ocrPost("enable", { enabled: !enabled, revision: st.revision }' in _ocr
    and 'ocrArm("enable"' not in _ocr
    and "st?.enabled ? ocrTryPanel() : null" in _ocr,
)
check(
    "本地 OCR 一键部署绑定任务与配置修订，仅进行中轮询",
    _ocr.count(
        "bridge.apiPost(OCR_API.install, { confirmed: true, job_id: jobId, revision: OCR.st.revision, force })"
    )
    == 1
    and "ocrInstStatus(await bridge.apiGet(OCR_API.instStatus" in _ocr
    and "if (!OI.st?.running || OI.err || OI.busy" in _ocr
    and "OI.polls >= OI_POLL_MAX" in _ocr
    and "if (finished) { await ocrLoad(); loadVisionSaved(); }" in _ocr
    and "ocrLoad(); ocrInstLoad();" in _js
    and "clearTimeout(OI.pollT); OI.pollT = 0;  // 离页" in _js
    and "clearTimeout(OI.pollT); OI.pollT = 0;  // 隐藏" in _js,
)
_try = _ocr[_ocr.index("async function ocrTry()") : _ocr.index("let otNode = null;")]
check(
    "本地试识别：两击确认后只发一次 try；读图后、发送前再核对上下文；先按识别结构分支再看 ok，partial/rejected 不被当错误丢弃",
    _ocr.count("bridge.apiPost(OCR_API.try, body)") == 1
    and 'ocrArm("try", ocrTry, ocrTryContext' in _ocr
    and "if (ocrTryContext() !== ctx || gen !== OT.gen)" in _try
    and "image_data_url: `data:${mime};base64," in _try
    and "confirmed: true" in _try
    and "revision: rev" in _try
    and 'd?.code === "revision_conflict"' in _try
    and "await ocrLoad(); // 只重读状态" in _try
    and "Number.isSafeInteger(d.configuration_revision)" in _try
    and "后端配置修订号未确认" in _try
    and "r.rev" not in _try
    and "if (gen !== OT.gen)" in _try
    and "if (known && s) head =" in _try
    and 'state === "accepted" && d.ok !== true' in _try
    and "rejected:" in _ocr
    and 'accept: "image/png,image/jpeg,image/webp"' in _ocr
    and "OT_MAX = 10 * 1024 * 1024" in _ocr
    and "URL.revokeObjectURL(OT.url)" in _ocr
    and not any(w in _try for w in ("riven_value", "market", "vision_compare", "conntest")),
)

_mig = _js[_js.index("// —— 渠道隔离（主动迁移）") : _js.index("function psShortEval(")]
check(
    "渠道隔离迁移：状态只读 GET；预览一次 prepare；确认只发一次 apply（带预览 token 与 revision，发出前作废预览）；成功后重读状态与路由",
    _mig.count("bridge.apiGet(MG_API.status") == 1
    and _mig.count("bridge.apiPost(MG_API.prepare, { operation: op })") == 1
    and _mig.count(
        "bridge.apiPost(MG_API.apply, { confirmed: true, token: pv.d.token, revision: pv.d.revision })"
    )
    == 1
    and "clearTimeout(MG.pvT); MG.pvT = 0; MG.pv = null;" in _mig
    and "const tasks = [mgLoad(), loadVisionSaved()];" in _mig
    and "ocrLoad(); ocrInstLoad(); mgLoad();" in _js,
)
check(
    "迁移确认的阻断与作废：草稿 / 不可确认 / busy 不放行；显隐、离页、隐藏、重新解析、保存、输入改动都作废预览；迟到预览不恢复确认",
    'if (mgEdits() !== "[]") return' in _mig
    and "if (!pv.d.can_apply) return" in _mig
    and "if (seq !== MG.seq || mgCtx() !== ctx)" in _mig
    and "if (mgCtx() !== pv.ctx)" in _mig
    and 'mgRevoke("切换了详细自定义")' in _js
    and 'mgRevoke("离开了识图页")' in _js
    and 'mgRevoke("页面被隐藏")' in _js
    and 'mgRevoke("路由重新解析")' in _js
    and 'mgRevoke("保存设置' in _js
    and "mgObserveEdits();" in _js,
)
check(
    "迁移不触碰本地 OCR、不直接提交隔离键；严格独立的来源文案（unconfigured）与留空说明按后端状态切换",
    not any(
        w in _mig
        for w in (
            "riven_ocr",
            "OCR_API",
            "ocrPost",
            "ocrTry",
            "ocrInstall",
            "settings_save",
            "localStorage",
        )
    )
    and 'unconfigured: "留空：已严格独立，该任务停止（不继承兼容主渠道）"' in _js
    and "const vEmpty = (k) => (vIso() === true ? VISION_EMPTY_ISO : VISION_EMPTY)[k];" in _js
    and "机器总并发预算仍由两类共享" in _html,
)


def _migration_pending_checks():
    """执行页面原函数的异步状态机；合成桥与时钟，不联真实后端或浏览器。"""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        print("[SKIP] 迁移预览异步状态机：未找到 Node.js")
        return
    payload = {
        "migration": _mig[_mig.index("const MG_API =") : _mig.index("function mgValue(")],
        "dirty": _js[_js.index("function markDirty()") : _js.index("async function loadSettings(")],
    }
    program = r"""
const vm = require('node:vm');
const fs = require('node:fs');
const source = JSON.parse(fs.readFileSync(0, 'utf8'));
function fixture() {
  let clock = 1000, serial = 0;
  const timers = new Map(), calls = [], pending = [];
  const current = {vision_provider_id: 'old', vision_provider_id_riven: 'riven',
    vision_provider_id_line: 'line', vision_provider_id_scan: 'scan'};
  const plan = {ok:true, operation:'migrate', phase:'legacy_pending', isolated:false,
    revision:'fixture-revision', current, changes:{vision_routes_isolated:true},
    available:{vision_provider_id_riven:true, vision_provider_id_line:true, vision_provider_id_scan:true},
    requires_selection:[], can_apply:true, already_applied:false, legacy_retained:true};
  const c = vm.createContext({state:{edits:{},vrGen:0}, curView:'vision', visionAdv:false,
    document:{visibilityState:'visible',querySelectorAll:()=>[]}, SAVEBAR:{},
    vpBadge(){}, renderVisionRoutes(){}, renderRivenMode(){}, mgRender(){}, renderVisionSummary(){}, vrRoute(){},
    loadVisionSaved:async()=>{}, loadSettings:async()=>{},
    Date:{now:()=>clock}, setTimeout:(fn,delay)=>{timers.set(++serial,{fn,delay});return serial;},
    clearTimeout:(id)=>timers.delete(id), bridge:{
      apiGet:async()=>plan,
      apiPost:(ep,body)=>{calls.push({ep,body});
        if(ep==='vision_migration_prepare') return new Promise(resolve=>pending.push(resolve));
        return Promise.resolve({ok:true,operation:'migrate',isolated:true,
          saved:['vision_routes_isolated'],legacy_retained:true});
      }
    }});
  vm.runInContext('const RM_SWITCH={busy:false};\n' + source.migration + '\n' + source.dirty +
    '\nglobalThis.m={MG,mgPrepare,mgApply,mgRevoke,markDirty};',c);
  c.m.MG.st=plan; c.m.MG.loaded=true;
  return {c,m:c.m,calls,timers,clock:(v)=>{clock=v;},
    reply:()=>pending.shift()({...plan,token:'fixture-token',expires_in:180}),
    edit:(key,value)=>{if(value===undefined) delete c.state.edits[key];else c.state.edits[key]=value;c.m.markDirty();}};
}
const results=[];
async function test(name,fn) {
  try {await fn();results.push({name,ok:true});}
  catch(e){results.push({name,ok:false,error:e.stack||String(e)});}
}
function expect(ok,message){if(!ok)throw new Error(message);}
(async()=>{
  await test('pending渠道改后改回不恢复旧预览',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');
    f.edit('vision_provider_id_scan','other');f.edit('vision_provider_id_scan',undefined);
    f.reply();await p;
    expect(!f.m.MG.pv,'迟到预览仍可确认');
    expect(f.calls.filter(x=>x.ep==='vision_migration_release').length===1,'迟到令牌须单发回收');
  });
  await test('非视觉草稿不撤销预览且原样保留',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');
    f.edit('push_interval',42);f.reply();await p;
    expect(!!f.m.MG.pv,'非视觉编辑不应扩大阻断范围');
    expect(f.c.state.edits.push_interval===42,'非视觉草稿被改变');
  });
  await test('相同渠道草稿的重复渲染不撤销预览',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.m.markDirty();f.m.markDirty();
    f.reply();await p;expect(!!f.m.MG.pv,'未变化的草稿不应撤销预览');
  });
  await test('迟到响应只保留请求起点后的剩余期限',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.clock(61000);f.reply();await p;
    expect(f.m.MG.pv?.until===181000,'期限被响应延长');
    expect([...f.timers.values()].some(t=>t.delay===120000),'未按剩余120秒设置计时器');
  });
  await test('返回时已超过期限的预览不被采用',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.clock(181001);f.reply();await p;
    expect(!f.m.MG.pv&&!f.m.MG.view,'过期响应恢复了预览');
    expect(f.timers.size===0,'过期响应不应创建新计时器');
    await f.m.mgApply();expect(f.calls.filter(x=>x.ep==='vision_migration_apply').length===0,'过期响应不应发送apply');
  });
  await test('未触发计时器时发送前仍拦截过期确认',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.reply();await p;f.clock(181001);
    await f.m.mgApply();expect(!f.m.MG.pv,'发送前未清掉过期确认');
    expect(f.calls.filter(x=>x.ep==='vision_migration_apply').length===0,'过期确认发出了apply');
  });
  await test('取消单发回收且失败仍立即本地作废',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.reply();await p;
    f.c.bridge.apiPost=(ep,body)=>{f.calls.push({ep,body});return Promise.reject(new Error('旧后端'));};
    f.m.mgRevoke('取消');f.m.mgRevoke('取消');await Promise.resolve();
    expect(!f.m.MG.pv&&!f.m.MG.view,'失败恢复了本地预览');
    expect(f.calls.filter(x=>x.ep==='vision_migration_release').length===1,'释放重复发送');
  });
  await test('apply在途不会被普通撤销抢走',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.reply();await p;
    let finish;f.c.bridge.apiPost=(ep,body)=>{f.calls.push({ep,body});return new Promise(r=>finish=r);};
    const apply=f.m.mgApply();f.m.mgRevoke('离页');
    expect(!f.calls.some(x=>x.ep==='vision_migration_release'),'执行中的令牌被释放');
    finish({ok:false,code:'busy'});await apply;
    expect(f.calls.filter(x=>x.ep==='vision_migration_release').length===1,'busy未回收');
  });
  await test('apply回复未知不释放也不重试',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.reply();await p;
    f.c.bridge.apiPost=(ep,body)=>{f.calls.push({ep,body});return Promise.reject(new Error('断线'));};
    await f.m.mgApply();f.m.mgRevoke('离页');await f.m.mgApply();
    expect(f.calls.filter(x=>x.ep==='vision_migration_apply').length===1,'未知结果重试apply');
    expect(!f.calls.some(x=>x.ep==='vision_migration_release'),'未知结果释放执行令牌');
  });
  await test('有效预览单发apply且重复确认不重发',async()=>{
    const f=fixture(), p=f.m.mgPrepare('migrate');f.reply();await p;
    await Promise.all([f.m.mgApply(),f.m.mgApply()]);
    const writes=f.calls.filter(x=>x.ep==='vision_migration_apply');
    expect(writes.length===1,'apply被重复发送');
    expect(writes[0].body.confirmed===true&&writes[0].body.token==='fixture-token'
      &&writes[0].body.revision==='fixture-revision','apply未绑定原预览');
  });
  process.stdout.write(JSON.stringify(results));
})().catch(e=>{process.stderr.write(e.stack||String(e));process.exit(1);});
"""
    try:
        result = subprocess.run(
            [node, "-e", program],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        if result.returncode:
            check("迁移预览异步状态机执行成功", False, result.stderr)
            return
        rows = json.loads(result.stdout)
        check("迁移预览异步状态机没有漏跑", len(rows) == 10)
        for row in rows:
            check("迁移预览异步：" + row["name"], row["ok"], row.get("error", ""))
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        check("迁移预览异步状态机执行成功", False, str(exc))


_migration_pending_checks()


async def _install_job_proxy_checks():
    calls = []

    class Installer:
        async def start(self, confirm=False, *, expected_job_id=None, **kwargs):
            calls.append((confirm, expected_job_id))
            return {"accepted": False, "reason": "job_conflict"}

    for body in (
        {"confirmed": True, "job_id": "a" * 32},
        {"confirmed": True},
        {"confirmed": False, "job_id": "bad"},
    ):
        panel = _panel()
        panel.p.local_ocr_installer = Installer()
        panel.p.local_ocr = _SnapshotLocal()

        async def read():
            return body

        panel._body = read
        result = await panel.riven_ocr_install()
        check(
            "安装接口原样转发确认及job_id",
            calls[-1] == (body["confirmed"], body.get("job_id"))
            and result["reason"] == "job_conflict",
        )
    panel = _panel()
    panel.p.local_ocr_installer = Installer()
    panel.p.local_ocr = _SnapshotLocal()
    before = len(calls)

    async def closed_read():
        panel.close()
        return {"confirmed": True, "job_id": "a" * 32}

    panel._body = closed_read
    result = await panel.riven_ocr_install()
    check(
        "安装接口读取body期间关闭不调用installer",
        len(calls) == before and result.get("ok") is False,
    )


asyncio.run(_install_job_proxy_checks())


def _install_job_checks():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        print("[SKIP] 安装 job_id 页面状态机：未找到 Node.js")
        return
    source = _js[_js.index("const OI =") : _js.index("// —— 单次本地试识别")]
    source = "const RM_SWITCH={busy:false};\n" + source
    program = r"""
const vm=require('node:vm'),fs=require('node:fs'),src=fs.readFileSync(0,'utf8');
const A='a'.repeat(32),B='b'.repeat(32),C='c'.repeat(32);
const status=(id=A,state='idle',extra={})=>({job_id:id,state,running:state==='queued',progress:0,message:'结果',recommended_python:'',model_dir:'',...extra});
function fixture(){
  const gets=[],posts=[],ocr={st:{revision:7,installed_ready:false}},dom={};
  const c=vm.createContext({OCR:ocr,curView:'vision',document:{visibilityState:'visible'},OCR_API:{},
    $:()=>dom,el:(tag,attrs,...children)=>({tag,attrs,children}),vpPut:(_, ...children)=>{dom.children=children;},
    templateText:id=>id, setTimeout:()=>0,clearTimeout(){},renderOcrBar(){},ocrLoad(){},loadVisionSaved(){},
    bridge:{apiGet:()=>new Promise(r=>gets.push(r)),apiPost:(_,body)=>new Promise(r=>posts.push({body,r}))}});
  vm.runInContext(src+';globalThis.t={OI,ocrInstStatus,ocrInstLoad,ocrInstall,renderOcrInst};',c);
  function button(id){c.t.renderOcrInst();function walk(n){if(n?.attrs?.id===id)return n;for(const child of n?.children||[]){const r=walk(child);if(r)return r;}}return walk(dom);}
  return {...c.t,c,gets,posts,dom,button};
}
const rows=[];async function test(name,fn){try{await fn();rows.push({name,ok:true});}catch(e){rows.push({name,ok:false,error:e.message});}}
function ok(x,m){if(!x)throw Error(m);}
(async()=>{
await test('旧后端缺ID或非法ID拒绝',()=>{const f=fixture();for(const id of [undefined,'bad']){let rejected=false;try{f.ocrInstStatus(status(id===undefined?null:id));}catch{rejected=true;}ok(rejected,'未拒绝无效ID');}});
await test('不支持的平台首次读取和部署被拒都只显示一处手动路径提示',async()=>{
  for(const initial of [true,false]){
    const f=fixture();
    const load=f.ocrInstLoad();
    f.gets.shift()(status(A,'idle',{supported:!initial}));
    await load;
    if(!initial){
      const post=f.ocrInstall();
      f.posts.shift().r(status(B,'unsupported',{accepted:false,reason:'unsupported',message:'后端平台说明'}));
      await post;
    }
    const button=f.button('ocrBtn-install');
    ok(button.attrs.disabled && !f.button('ocrBtn-instRefresh').attrs.disabled,'部署与刷新按钮状态不正确');
    await button.attrs.onclick();
    ok(!f.posts.length,'在不支持的平台重复提交');
    const rendered=JSON.stringify(f.dom);
    ok(rendered.split('ocr.setup.unsupported').length===2,'平台说明数量错误');
    ok(!/后端平台说明|当前平台不支持|当前平台自动部署不支持|下载部署不可执行|后端说明/.test(rendered),'仍有重复说明');
  }
});
await test('两窗口同形状态换ID保留历史',async()=>{const f=fixture();f.OI.st=status(A,'failed');let p=f.ocrInstLoad();f.gets.shift()(status(B,'failed'));await p;ok(f.OI.prev.job_id===A,'同状态历史丢失');ok(JSON.stringify(f.dom).includes('上一次部署（'+A),'历史未显示');ok(f.OI.msg.text.includes('变化'),'缺变化提示');});
await test('POST绑定原ID同ID终态保留提交归属',async()=>{const f=fixture();f.OI.st=status();let p=f.ocrInstall();ok(f.posts[0].body.job_id===A,'POST未绑定ID');f.posts.shift().r(status(B,'queued',{accepted:true}));await p;ok(f.OI.ownJobId===B,'未记录本页归属');p=f.ocrInstLoad();f.gets.shift()(status(B,'succeeded'));await p;ok(f.OI.ownJobId===B&&!f.OI.msg,'终态提示或归属错误');p=f.ocrInstLoad();f.gets.shift()(status(C,'queued'));await p;ok(!f.OI.ownJobId&&!f.OI.msg.accepted,'外部任务继承归属');});
await test('接单返回旧ID拒绝',async()=>{const f=fixture();f.OI.st=status();const p=f.ocrInstall();f.posts.shift().r(status(A,'queued',{accepted:true}));await p;ok(f.OI.err&&!f.OI.ownJobId,'旧ID被接单认领');});
await test('拒绝接单新ID不认领',async()=>{const f=fixture();f.OI.st=status();const p=f.ocrInstall();f.posts.shift().r(status(B,'failed',{accepted:false,reason:'job_conflict'}));await p;ok(!f.OI.ownJobId,'拒绝响应被认领');});
await test('未知回复不重试不认领',async()=>{const f=fixture();f.OI.st=status();const p=f.ocrInstall();f.posts.shift().r(status(null,'queued',{accepted:true}));await p;ok(f.OI.err&&!f.OI.ownJobId&&!f.posts.length,'未知回复认领或重试');const q=f.ocrInstLoad();f.gets.shift()(status(B,'queued'));await q;ok(!f.OI.ownJobId,'GET猜测接单归属');});
await test('迟到GET及POST不覆盖新状态',async()=>{const f=fixture();f.OI.st=status();const old=f.ocrInstLoad();const p=f.ocrInstall();f.gets.shift()(status(C));await old;ok(f.OI.st.job_id===A,'迟到GET覆盖');const during=f.ocrInstLoad();await during;ok(!f.gets.length,'POST期间发GET');f.OI.seq++;f.OI.st=status(C);f.posts.shift().r(status(B,'queued',{accepted:true}));await p;ok(f.OI.st.job_id===C&&!f.OI.ownJobId,'迟到POST覆盖');});
await test('一键部署绑定两个修订且在途不重复提交',async()=>{const f=fixture();f.OI.st=status(A);f.OI.loaded=true;const btn=f.button('ocrBtn-install');ok(!btn.attrs.disabled,'安装未开放');let p=btn.attrs.onclick();ok(f.posts.length===1&&f.posts[0].body.job_id===A&&f.posts[0].body.revision===7&&!f.posts[0].body.force,'未按当前状态提交');btn.attrs.onclick();ok(f.posts.length===1,'在途重复提交');f.posts.shift().r(status(B,'queued',{accepted:true}));await p;});
await test('已就绪禁止重复安装并提供显式修复',async()=>{const f=fixture();f.OI.st=status(B,'succeeded');f.OI.loaded=true;f.c.OCR.st.installed_ready=true;const btn=f.button('ocrBtn-install');ok(btn.attrs.disabled&&btn.children.includes('ocr.deployed'),'未显示已部署');await btn.attrs.onclick();ok(!f.posts.length,'重复安装');const p=f.button('ocrBtn-reinstall').attrs.onclick();ok(f.posts[0].body.force===true,'修复未传force');f.posts.shift().r(status(C,'queued',{accepted:true}));await p;});
process.stdout.write(JSON.stringify(rows));})().catch(e=>{console.error(e);process.exit(1);});
"""
    result = subprocess.run(
        [node, "-e", program], input=source, text=True, capture_output=True, timeout=15
    )
    check("安装 job_id 页面函数执行", result.returncode == 0, result.stderr)
    if result.returncode == 0:
        rows = json.loads(result.stdout)
        check("安装 job_id 页面状态机没有漏跑", len(rows) == 10)
        for row in rows:
            check("安装 job_id：" + row["name"], row["ok"], row.get("error", ""))


_install_job_checks()


async def _font_pinned_protocol_checks():
    """真实 HTTPcore 协议栈 + 假网络字节流；TLS 握手使用 OpenSSL MemoryBIO。"""
    import importlib.util
    import os
    import socket
    import ssl
    import subprocess
    from unittest.mock import patch

    import httpcore
    import httpx
    from core import api_client as api

    class Wire(httpcore.AsyncNetworkStream):
        def __init__(self, backend):
            self.backend = backend
            self.pending = []
            self.buffer = b""
            self.closed = False

        async def write(self, buffer, timeout=None):
            self.buffer += buffer
            if self.buffer.startswith(b"\x05"):
                payload, self.buffer = self.buffer, b""
                self.backend.socks.append(payload)
                self.pending.append(
                    b"\x05\x00"
                    if len(self.backend.socks) % 2
                    else b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00"
                )
            elif b"\r\n\r\n" in self.buffer:
                payload, self.buffer = self.buffer, b""
                self.backend.requests.append(payload)
                if payload.startswith(b"CONNECT "):
                    self.pending.append(b"HTTP/1.1 200 Connection established\r\n\r\n")
                else:
                    self.pending.append(self.backend.reply(payload))

        async def read(self, max_bytes, timeout=None):
            return self.pending.pop(0) if self.pending else b""

        async def aclose(self):
            self.closed = True

        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            self.backend.tls.append(
                (server_hostname, ssl_context.check_hostname, ssl_context.verify_mode)
            )
            if self.backend.server_context is not None:
                # 真正完成客户端与服务端的 TLS 握手，并让证书错误从此处向上传播。
                ci, co, si, so = (ssl.MemoryBIO() for _ in range(4))
                client = ssl_context.wrap_bio(ci, co, server_hostname=server_hostname)
                server = self.backend.server_context.wrap_bio(si, so, server_side=True)
                cd = sd = False
                try:
                    for _ in range(40):
                        if not cd:
                            try:
                                client.do_handshake()
                                cd = True
                            except ssl.SSLWantReadError:
                                pass
                        if co.pending:
                            si.write(co.read())
                        if not sd:
                            try:
                                server.do_handshake()
                                sd = True
                            except ssl.SSLWantReadError:
                                pass
                        if so.pending:
                            ci.write(so.read())
                        if cd and sd:
                            self.backend.handshakes += 1
                            break
                    else:
                        raise AssertionError("TLS MemoryBIO 握手未完成")
                except ssl.SSLError as exc:
                    raise httpcore.ConnectError(str(exc)) from exc
            return self

        def get_extra_info(self, info):
            return None

    class Backend(httpcore.AsyncNetworkBackend):
        def __init__(self, reply=None, server_context=None):
            self.connects, self.requests, self.tls, self.socks = [], [], [], []
            self.reply = reply or (lambda _: b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
            self.server_context = server_context
            self.handshakes = 0

        async def connect_tcp(self, host, port, **kwargs):
            self.connects.append((host, port))
            return Wire(self)

        async def sleep(self, seconds):
            pass

    loop = asyncio.get_running_loop()
    dns_calls = []
    answers = {}

    async def dns(host, port, **kwargs):
        dns_calls.append(host)
        rows = answers.get(host, ["8.8.8.8"])
        if isinstance(rows, Exception):
            raise rows
        return [
            (
                socket.AF_INET6 if ":" in ip else socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                (ip, port),
            )
            for ip in rows
        ]

    async def get(url, backend, proxy="", context=None):
        transport = api.font_url_transport(proxy, network_backend=backend, ssl_context=context)
        async with httpx.AsyncClient(
            transport=transport, trust_env=False, follow_redirects=True
        ) as client:
            return await client.get(url)

    # 清空环境不会去掉 macOS 系统代理；整个新矩阵模拟该主机条件。
    # 显式直连必须不读取该系统代理；环境代理用例仍取真实环境变量。
    from urllib.request import getproxies_environment

    def system_or_environment_proxy():
        return getproxies_environment() or {"https": "http://127.0.0.1:7897"}

    with (
        patch.dict(os.environ, {}, clear=True),
        patch.object(loop, "getaddrinfo", dns),
        patch("urllib.request.getproxies", side_effect=system_or_environment_proxy),
    ):
        for ip in ("8.8.8.8", "2606:4700:4700::1111"):
            answers["font.example"] = [ip]
            backend = Backend()
            response = await get("https://font.example/a.ttf", backend)
            check(
                "字体固定：直连 " + ip,
                backend.connects == [(ip, 443)]
                and response.url.host == "font.example"
                and b"Host: font.example\r\n" in backend.requests[0]
                and backend.tls == [("font.example", True, ssl.CERT_REQUIRED)],
            )
            for scheme in ("http", "https"):
                backend = Backend()
                await get("https://font.example/a.ttf", backend, scheme + "://proxy.example:8443")
                target = f"[{ip}]:443" if ":" in ip else ip + ":443"
                expected_tls = (["proxy.example"] if scheme == "https" else []) + ["font.example"]
                check(
                    "字体固定：" + scheme + " 代理 CONNECT " + ip,
                    backend.connects == [("proxy.example", 8443)]
                    and backend.requests[0].startswith(f"CONNECT {target} HTTP/1.1\r\n".encode())
                    and [x[0] for x in backend.tls] == expected_tls
                    and all(x[1:] == (True, ssl.CERT_REQUIRED) for x in backend.tls),
                )
            backend = Backend()
            await get("http://font.example/a.ttf", backend, "http://proxy.example:8080")
            target = f"[{ip}]" if ":" in ip else ip
            check(
                "字体固定：HTTP代理 absolute-form " + ip,
                backend.requests[0].startswith(f"GET http://{target}/a.ttf HTTP/1.1\r\n".encode()),
            )
            if importlib.util.find_spec("socksio"):
                backend = Backend()
                await get("https://font.example/a.ttf", backend, "socks5h://proxy.example:1080")
                connect = backend.socks[1]
                packed = socket.inet_pton(socket.AF_INET6 if ":" in ip else socket.AF_INET, ip)
                check(
                    "字体固定：SOCKS目标 " + ip,
                    packed in connect
                    and b"font.example" not in connect
                    and backend.tls[0][0] == "font.example",
                )
            else:
                print("[SKIP] 字体固定：SOCKS目标 " + ip + "（可选依赖 socksio 未安装）")
        answers["font.example"] = ["8.8.8.8"]
        for address in ("100.64.0.1", "[::ffff:100.64.0.1]"):
            backend = Backend()
            try:
                await get("https://" + address + "/a.ttf", backend)
                rejected = False
            except httpx.RequestError:
                rejected = True
            check("字体固定：CGNAT/mapped直写拒绝 " + address, rejected and not backend.connects)
        for rows in (
            ["8.8.8.8", "127.0.0.1"],
            ["8.8.8.8", "100.64.0.1"],
            ["8.8.8.8", "::ffff:100.64.0.1"],
            ["not-an-ip"],
            [],
            OSError("DNS失败"),
        ):
            answers["bad.example"] = rows
            backend = Backend()
            try:
                await get("https://bad.example/a.ttf", backend)
                rejected = False
            except httpx.RequestError:
                rejected = True
            check("字体固定：坏/混合DNS拒绝 " + str(rows), rejected and not backend.connects)

        count = 0

        async def rebound(host, port, **kwargs):
            nonlocal count
            count += 1
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("8.8.8.8" if count == 1 else "127.0.0.1", port),
                )
            ]

        with patch.object(loop, "getaddrinfo", rebound):
            backend = Backend()
            await get("https://font.example/a.ttf", backend)
            check(
                "字体固定：校验后不再域名连接",
                count == 1 and backend.connects == [("8.8.8.8", 443)],
            )
            count = 0
            backend = Backend(
                lambda _: b"HTTP/1.1 302 Found\r\nLocation: /next.ttf\r\nContent-Length: 0\r\n\r\n"
            )
            try:
                await get("https://font.example/a.ttf", backend)
                rejected = False
            except httpx.RequestError:
                rejected = True
            check(
                "字体固定：同域下一跳重新解析且拒绝重绑定",
                rejected and count == 2 and len(backend.connects) == 1,
            )

        def redirect_reply(payload):
            if b"GET /first.ttf " in payload:
                return (
                    b"HTTP/1.1 302 Found\r\nLocation: next.ttf\r\n"
                    b"Set-Cookie: font=yes; Path=/\r\nContent-Length: 0\r\n\r\n"
                )
            if b"GET /next.ttf " in payload:
                return (
                    b"HTTP/1.1 302 Found\r\nLocation: https://other.example/final.ttf\r\n"
                    b"Content-Length: 0\r\n\r\n"
                )
            return b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK"

        backend = Backend(redirect_reply)
        response = await get("https://font.example/first.ttf", backend)
        check(
            "字体固定：相对/跨域重定向与域名cookie语义",
            response.url.host == "other.example"
            and len(backend.requests) == 3
            and b"Cookie: font=yes\r\n" in backend.requests[1]
            and b"Cookie:" not in backend.requests[2]
            and [x[0] for x in backend.tls] == ["font.example", "font.example", "other.example"],
        )
        backend = Backend(
            lambda _: (
                b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/x.ttf\r\nContent-Length: 0\r\n\r\n"
            )
        )
        try:
            await get("https://font.example/a.ttf", backend)
            rejected = False
        except httpx.RequestError:
            rejected = True
        check("字体固定：公网跳私网无第二次连接", rejected and len(backend.connects) == 1)
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.example:8080"}):
            backend = Backend()
            await get("https://font.example/a.ttf", backend, proxy=None)
            check(
                "字体固定：环境代理仍经固定传输",
                backend.connects == [("proxy.example", 8080)]
                and backend.requests[0].startswith(b"CONNECT 8.8.8.8:443 "),
            )

        # NO_PROXY 按主机及端口匹配；显式 cfg.proxy 不受该环境旁路规则覆盖。
        with patch.dict(
            os.environ,
            {"HTTPS_PROXY": "http://proxy.example:8080", "NO_PROXY": "font.example:8443"},
            clear=True,
        ):
            bypass, other_port, explicit = Backend(), Backend(), Backend()
            await get("https://font.example:8443/a.ttf", bypass, proxy=None)
            await get("https://font.example:443/a.ttf", other_port, proxy=None)
            await get("https://font.example:8443/a.ttf", explicit, "http://configured.example:8181")
            check(
                "字体固定：NO_PROXY含端口旁路且显式代理优先",
                bypass.connects == [("8.8.8.8", 8443)]
                and other_port.connects == [("proxy.example", 8080)]
                and explicit.connects == [("configured.example", 8181)],
            )

        # 在新传输的真实 HTTPcore 响应体读取阶段取消；观察实际 Wire 的关闭。
        reading = asyncio.Event()

        class SlowWire(Wire):
            async def read(self, max_bytes, timeout=None):
                if not self.pending and self.backend.slow_wire is self:
                    reading.set()
                    await asyncio.Event().wait()
                return await super().read(max_bytes, timeout)

            async def write(self, buffer, timeout=None):
                await super().write(buffer, timeout)
                if b"GET /slow.ttf " in buffer:
                    self.backend.slow_wire = self

        class SlowBackend(Backend):
            def __init__(self):
                super().__init__(
                    lambda payload: (
                        b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n"
                        if b"GET /slow.ttf " in payload
                        else b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK"
                    )
                )
                self.wires, self.slow_wire = [], None

            async def connect_tcp(self, host, port, **kwargs):
                self.connects.append((host, port))
                wire = SlowWire(self)
                self.wires.append(wire)
                return wire

        backend = SlowBackend()
        transport = api.font_url_transport("", network_backend=backend)
        client = httpx.AsyncClient(transport=transport, trust_env=False)
        closed_pools = []
        try:
            await client.get("https://other.example/a.ttf")

            async def read_slow():
                async with client.stream("GET", "https://font.example/slow.ttf") as response:
                    await response.aread()

            task = asyncio.create_task(read_slow())
            await asyncio.wait_for(reading.wait(), timeout=2)
            # 只包装本实现公开持有的 pool 引用，检查每个 pool.aclose 真正被调用。
            for pool in transport.pools.values():
                original_close = pool.aclose

                async def close_pool(close=original_close, current=pool):
                    closed_pools.append(current)
                    await close()

                pool.aclose = close_pool
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            cancelled_closed = backend.slow_wire.closed
        finally:
            await client.aclose()
        check(
            "字体固定：读取取消关闭实际连接且aclose全部池",
            cancelled_closed
            and len(transport.pools) == 2
            and len(closed_pools) == len(transport.pools)
            and all(wire.closed for wire in backend.wires),
        )
        # 真实面板 worker 默认工厂必须使用此传输；下载的短响应仍按原大小校验拒绝。
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            renderer = SimpleNamespace(user_font_dir=Path(td))
            panel = W.WebPanel(SimpleNamespace(cfg={"proxy": "http://proxy.example:8080"}), PLUGIN)
            panel.font_job = {"state": "running", "log": [], "got": 0, "total": 0}
            backend = Backend()
            with patch.object(
                panel_fonts,
                "font_url_transport",
                lambda proxy: api.font_url_transport(proxy or "", network_backend=backend),
            ):
                await panel._import_worker(renderer, "tiny.ttf", "https://font.example/tiny.ttf")
            check(
                "字体固定：真实worker走代理固定传输并保留大小/清理校验",
                backend.requests[0].startswith(b"CONNECT 8.8.8.8:443 ")
                and panel.font_job["state"] == "failed"
                and not list(Path(td).iterdir()),
            )
        # 403 的 HTTPStatusError 自带完整 URL，面板任务和插件日志都不得泄露查询密钥。
        with tempfile.TemporaryDirectory() as td:
            renderer = SimpleNamespace(user_font_dir=Path(td))
            panel = W.WebPanel(SimpleNamespace(cfg={}), PLUGIN)
            panel.font_job = {"state": "running", "log": [], "got": 0, "total": 0}
            backend = Backend(lambda _: b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            logged = []
            with (
                patch.object(
                    panel_fonts,
                    "font_url_transport",
                    lambda proxy: api.font_url_transport(proxy or "", network_backend=backend),
                ),
                patch.object(W.logger, "info", lambda *args: logged.append(args)),
            ):
                await panel._import_worker(
                    renderer, "signed.ttf", "https://font.example/signed.ttf?token=PRIVATE"
                )
            exposed = str(panel.font_job["log"]) + str(logged)
            check(
                "字体固定：403签名URL不进入任务日志/插件logger",
                panel.font_job["state"] == "failed"
                and "403" in exposed
                and "PRIVATE" not in exposed
                and "token=" not in exposed
                and "https://font.example" not in exposed
                and bool(logged),
            )
        # 直写 IP 不应进入 DNS；IPv6 Host 必须保留括号及非默认端口。
        for address in ("8.8.8.8", "[2606:4700:4700::1111]"):
            before = len(dns_calls)
            backend = Backend()
            await get("https://" + address + ":8443/a.ttf", backend)
            check(
                "字体固定：IP直写/端口/Host " + address,
                len(dns_calls) == before
                and backend.connects == [(address.strip("[]"), 8443)]
                and ("Host: " + address + ":8443\r\n").encode() in backend.requests[0],
            )

        class FailedBackend(Backend):
            async def connect_tcp(self, host, port, **kwargs):
                self.connects.append((host, port))
                raise httpcore.ConnectError("离线模拟连接失败")

        answers["font.example"] = ["8.8.8.8", "1.1.1.1"]
        backend = FailedBackend()
        try:
            await get("https://font.example/a.ttf", backend)
            rejected = False
        except httpx.ConnectError:
            rejected = True
        check(
            "字体固定：连接失败不回落域名重新解析",
            rejected and backend.connects == [("8.8.8.8", 443)],
        )
        answers["font.example"] = ["8.8.8.8"]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "cert.conf").write_text(
                "[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n"
                "[dn]\nCN=font.example\n[ext]\nbasicConstraints=critical,CA:TRUE\n"
                "subjectAltName=DNS:font.example,DNS:proxy.example\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-days",
                    "1",
                    "-keyout",
                    str(root / "key.pem"),
                    "-out",
                    str(root / "cert.pem"),
                    "-config",
                    str(root / "cert.conf"),
                ],
                check=True,
                capture_output=True,
            )
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(root / "cert.pem", root / "key.pem")
            trusted = ssl.create_default_context(cafile=str(root / "cert.pem"))
            for proxy in ("", "http://proxy.example:8080", "https://proxy.example:8443"):
                # 使用公开 Proxy.ssl_context 只给 HTTPS 代理外层注入测试根。
                backend = Backend(server_context=server)
                real_proxy = httpx.Proxy

                def proxy_with_root(url):
                    return real_proxy(
                        url, ssl_context=trusted if url.startswith("https:") else None
                    )

                with patch.object(httpx, "Proxy", proxy_with_root):
                    await get("https://font.example/a.ttf", backend, proxy, trusted)
                check(
                    "字体固定：真实根证书TLS通过 " + str(proxy),
                    backend.handshakes == (2 if proxy and proxy.startswith("https:") else 1),
                )
            for host, context in (
                ("wrong.example", trusted),
                ("font.example", ssl.create_default_context()),
            ):
                backend = Backend(server_context=server)
                try:
                    await get("https://" + host + "/a.ttf", backend, context=context)
                    rejected = False
                except httpx.ConnectError:
                    rejected = True
                check(
                    "字体固定：真实TLS拒绝错误域名/不可信根 " + host,
                    rejected and not backend.requests,
                )


asyncio.run(_font_pinned_protocol_checks())

_mode = _js[_js.index("const RM_NAME") : _js.index("function renderTaskStatus(group)")]
_actual_mode = _mode[_mode.index("function rivenMode()") : _mode.index("const rmField")]
check(
    "紫卡读取方式：实际生效只消费统一后端快照，严格校验模式/修订/依据/阻塞；缺失或失败待确认",
    "state.vr.d?.riven_effective_mode" in _actual_mode
    and '["local", "local_fallback", "single", "dual", "unknown"]' in _actual_mode
    and "/^[a-f0-9]{64}$/" in _actual_mode
    and all(
        field in _actual_mode
        for field in (
            "local_manager",
            "local_state",
            "local_revision",
            "single_ocr",
            "local_fallback",
            "isolated",
            "blocked",
            "reason",
        )
    )
    and "if (!m)" in _actual_mode
    and "if (!valid)" in _actual_mode
    and "state.vr.err" in _actual_mode
    and not any(
        old in _actual_mode for old in ("OCR.st", "state.orig", "state.edits", "riven_read_mode")
    )
    and "state.edits.riven_single_ocr" in _mode,
)

_mode_draft = _mode[_mode.index("function rmSet(") : _mode.index("function rmCard(")]
check(
    "紫卡云端草稿仍独立保存，四模式切换仅由确认入口发出",
    not any(
        w in _mode_draft
        for w in ("apiPost", "apiGet", "ocrPost", "ocrArm", "settings_save", "localStorage")
    )
    and _mode.count('apiPost("riven_mode_switch", { mode, revision, confirmed: true })') == 1
    and '"riven_single_ocr", "riven_local_cloud_fallback", "scan_cooldown"' in _js
    and "这里只改云端方式，不会启停本地 OCR，也不会改渠道选择。" in _mode,
)
check(
    "单模型与本地 OCR 下紫卡提示词、窄读与分歧复读标为不参与；单模型主读留空即停止，不沿用兼容主渠道",
    "只在双路模式下使用" in _js
    and "不参与：首读与增强图不带文本提示词，位置复读用内置提示词" in _mode
    and "未指定：单模型会停止（不沿用兼容主渠道，也不自动挑选）" in _mode
    and "rmUses(rm, r?.route" in _js
    and 'rmCloudMode(rmNow) === "single" && n.dataset.route === "riven"' in _js,
)
_crawl = _js[_js.index("const CRAWL_ST = {") : _js.index('crawlBtn("crawlWm", "wm_ranks"')]
check(
    "后台立即抓：只有 started / running 显示为已启动或进行中；status=error（重抓保护、额度繁忙）与其它状态写「未启动」，不自动重试",
    'started: "crawl.started"' in _crawl
    and 'running: "crawl.running"' in _crawl
    and "Object.hasOwn(CRAWL_ST, d.state)" in _crawl
    and 'templateText("crawl.error", args)' in _crawl
    and 'receiptText(d) || message("error.panel.unconfirmed")' in _crawl
    and not any(w in _crawl for w in ("setTimeout", "setInterval", "force"))
    and _crawl.count('apiPost("crawl"') == 1
    and "约 30 分钟" not in _js
    and "约 20 分钟以上" not in _js,
)


async def _data_source_reload_pending_checks():
    """世界状态来源改了未重载：按设置值测，结果里说明运行中仍是旧来源。"""
    panel = _panel()
    panel.p.cfg = {"default_platform": "pc", "worldsource": "warframestat"}
    panel.p.client.worldsource = "de"
    seen = []

    async def body():
        return {"target": "worldstate"}

    async def probe(name, platform="pc", worldsource=None):
        seen.append(worldsource)
        return {"ok": True, "detail": "HTTP 连通", "attempts": [], "skipped_reason": ""}

    panel._body = body
    panel.p.client.probe_data_source = probe
    res = await panel.conntest()
    check(
        "世界状态来源改了未重载：按设置值测并注明需重载",
        seen == ["warframestat"] and "需重载" in (res.get("detail") or ""),
        f"{seen} {res.get('detail')}",
    )


async def _data_source_test_checks():
    """通过面板真实路由验证结果缓存、配置失效、互斥与关闭。"""
    panel = _panel()
    panel.p.cfg = {"default_platform": "pc"}
    target = "worldstate"
    calls = []
    gate = asyncio.Event()
    blocked = False

    async def body():
        return {"target": target}

    async def probe(name, platform="pc", worldsource=None):
        calls.append((name, platform))
        if blocked:
            await gate.wait()
        return {
            "ok": True,
            "detail": "HTTP 连通",
            "attempts": [
                {
                    "label": "源",
                    "url": "https://source.invalid",
                    "ok": True,
                    "status": 200,
                    "ms": 1,
                    "error": "",
                }
            ],
            "skipped_reason": "",
        }

    panel._body = body
    panel.p.client.probe_data_source = probe
    first = await panel.conntest()
    first["attempts"][0]["label"] = "调用者改写"
    second = await panel.conntest()
    check(
        "数据源测试30秒内复用独立结果，保留观测时间",
        len(calls) == 1
        and second["cached"]
        and second["checked_at"] == first["checked_at"]
        and second["attempts"][0]["label"] == "源",
    )
    panel.p.client.community_base = "https://changed.invalid"
    changed = await panel.conntest()
    check("数据源相关配置变化使缓存失效", len(calls) == 2 and not changed["cached"])
    deadline, key, result = panel._data_test_cache[target]
    panel._data_test_cache[target] = (0, key, result)
    await panel.conntest()
    check("数据源测试缓存到期后重新探测", len(calls) == 3)

    async def skipped(*args, **kwargs):
        calls.append(("skip", ""))
        return {
            "ok": False,
            "detail": "额度繁忙",
            "attempts": [],
            "skipped_reason": "wm_quota_busy",
        }

    panel.p.client.probe_data_source = skipped
    target = "market"
    await panel.conntest()
    await panel.conntest()
    check("额度繁忙未执行的结果不占测试缓存", calls[-2:] == [("skip", ""), ("skip", "")])

    panel.p.client.probe_data_source = probe
    target = "community"
    blocked = True
    request = asyncio.create_task(panel.conntest())
    await asyncio.sleep(0)
    target = "flare"
    busy = await panel.conntest()
    check("数据源测试和既有测试共用锁", busy.get("message") == "上一项测试还没结束")
    request.cancel()
    await asyncio.gather(request, return_exceptions=True)
    check("取消数据源请求归还测试锁", not panel._test_lock.locked())
    target = "wiki"
    request = asyncio.create_task(panel.conntest())
    await asyncio.sleep(0)
    panel.close()
    gate.set()
    reply = await request
    check("关闭面板丢弃探测结果并清空缓存", reply == panel._gone() and not panel._data_test_cache)


asyncio.run(_data_source_test_checks())
asyncio.run(_data_source_reload_pending_checks())


async def _panel_private_error_checks():
    from unittest.mock import AsyncMock, Mock, patch

    failure = RuntimeError("private-response-marker")
    client = _Client()
    client.refresh_valence = client.refresh_acrichis_week = AsyncMock(side_effect=failure)
    client.refresh_community_static = AsyncMock(side_effect=failure)
    panel = _panel(client=client)
    with patch.object(panel_sources, "logger") as log:
        for action in (panel.refresh, panel.pull):
            reply = await action()
            check(
                "刷新失败回执只公开异常类别",
                "private-response-marker" not in str(reply) and "RuntimeError" in str(reply),
            )
        check("刷新日志不含异常正文", "private-response-marker" not in str(log.mock_calls))

    class UnreadBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise AssertionError("不应读取该响应正文")
            yield b""

    calls = []

    def font_reply(req):
        calls.append(req.url.path)
        if req.url.path == "/first":
            return httpx.Response(302, headers={"Location": "/last"}, stream=UnreadBody())
        return httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=UnreadBody())

    with tempfile.TemporaryDirectory() as tmp:
        async with httpx.AsyncClient(transport=httpx.MockTransport(font_reply)) as client:
            target = Path(tmp) / "font.ttf"
            job = {"log": []}
            loaded = await W.WebPanel._fetch_font(client, "https://font.example/first", target, job)
            check(
                "字体导入跳过跳转正文并在解码前拒绝压缩",
                not loaded
                and calls == ["/first", "/last"]
                and job["diagnostic"] == "ValueError"
                and not list(Path(tmp).iterdir()),
            )
    store = Mock()
    store.all.side_effect = failure
    result = W.subscriptions(store)
    check(
        "读取订阅失败隐藏存档详情",
        result["diagnostic"] == "RuntimeError" and "private-response-marker" not in str(result),
    )
    result = await W.WebPanel._route_response(AsyncMock(side_effect=failure, __name__="read"))()
    check(
        "路由兜底隐藏异常正文",
        result["diagnostic"] == "RuntimeError" and "private-response-marker" not in str(result),
    )


asyncio.run(_panel_private_error_checks())


async def _de_mirror_settings_checks():
    from unittest.mock import patch
    from core.api_client import DEFAULT_DE_WORLDSTATE, WarframeClient

    official = DEFAULT_DE_WORLDSTATE
    first = "https://first.test/path-one/worldState.php?key=query-one"
    second = "https://second.test:8443/path-two/worldState.php?key=query-two"
    private = "http://127.0.0.1/path-three"
    client = WarframeClient(flare_enabled=False)
    panel = _panel(client=client)
    panel.p._config = _Conf(worldsource="de", de_worldstate_url=official)
    panel.p.cfg = dict(panel.p._config)
    calls = []
    body = {"target": "worldstate"}

    async def get_body():
        return body

    def transport(request):
        calls.append(str(request.url))
        return httpx.Response(200)

    panel._body = get_body
    await client.http.aclose()
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(transport))
    try:
        with patch(
            "core.sources.http.public_url_transport", return_value=httpx.MockTransport(transport)
        ):
            await panel.conntest()
            body = {"changes": {"de_worldstate_url": f" {official},\n{first}, {first} "}}
            saved = await panel.settings_save()
            body = {"target": "worldstate"}
            result = await panel.conntest()
            check(
                "面板保存混合分隔 DE 镜像，按已保存地址探测并提示重载",
                saved.get("need_reload") == ["de_worldstate_url"]
                and panel.p._config["de_worldstate_url"] == f"{official}, {first}"
                and client._de_worldstate_urls() == [official]
                and calls == [official, official, first]
                and "需重载" in result["detail"]
                and not result["cached"],
            )
            fields = {f["key"]: f for g in (await panel.settings())["groups"] for f in g["fields"]}
            field = fields["de_worldstate_url"]
            check(
                "面板将旧字符串配置呈现为逐行编辑列表",
                field["type"] == "list" and field["value"] == [official, first],
            )
            check(
                "面板复用同一组 DE 地址的探测缓存",
                (await panel.conntest())["cached"] and len(calls) == 3,
            )

            body = {"changes": {"de_worldstate_url": [official, second, private]}}
            saved = await panel.settings_save()
            check(
                "面板逐行编辑结果保存为字符串",
                saved.get("saved") == ["de_worldstate_url"]
                and panel.p.cfg["de_worldstate_url"] == f"{official}, {second}, {private}",
            )
        from core import api_client

        def guarded_transport(request):
            if request.url.host == "127.0.0.1":
                raise api_client.PublicURLRejected("受限地址", request=request)
            return transport(request)

        body = {"target": "worldstate"}
        with patch(
            "core.sources.http.public_url_transport",
            return_value=httpx.MockTransport(guarded_transport),
        ):
            result = await panel.conntest()
        check(
            "仅后备 DE 地址变更也刷新探测，逐条脱敏并拦截回环地址",
            not result["cached"]
            and calls[3:] == [official, second]
            and [row["url"] for row in result["attempts"]]
            == ["https://api.warframe.com", "https://second.test:8443", ""]
            and result["attempts"][2].get("skipped_reason") == "private_url"
            and all(word not in str(result) for word in ("query-two", "path-two", "127.0.0.1")),
        )
        body = {"changes": {"de_worldstate_url": [official, "file:///private"]}}
        result = await panel.settings_save()
        check(
            "面板拒绝非法后备 DE 地址并保留已有设置",
            result.get("status") == "error"
            and panel.p._config["de_worldstate_url"] == f"{official}, {second}, {private}",
        )
    finally:
        await client.close()


asyncio.run(_de_mirror_settings_checks())


async def _damage_engine_panel_checks():
    from types import SimpleNamespace

    class EngineConfig(dict):
        def save_config(self):
            pass

    calls = []

    class FakeService:
        def status(self, cfg):
            return {
                "installed": False,
                "running": False,
                "port": cfg.get("damage_engine_portable_port", 0),
            }

        def install(self, cfg):
            calls.append(("install", cfg["damage_engine_url"]))
            return {"running": True}

        async def check(self, cfg):
            calls.append(cfg["damage_engine_mode"])
            return {"ok": True, "version": "0.1.0", "data_revision": "a" * 40}

        async def reconfigure_portable(self, port):
            pass

    config = EngineConfig(damage_engine_token="dummy-token")
    panel = W.WebPanel(
        SimpleNamespace(cfg=dict(config), _config=config, damage_engine=FakeService()), PLUGIN
    )
    state = await panel.settings()
    fields = {f["key"]: f for g in state["groups"] for f in g["fields"]}
    check(
        "伤害引擎令牌写入后端时页面只读是否设置",
        fields["damage_engine_token"]["value"] is None
        and fields["damage_engine_token"]["configured"],
    )
    check(
        "默认独立引擎且无内置选项",
        fields["damage_engine_mode"]["value"] == "simulation"
        and fields["damage_engine_mode"]["options"] == ["simulation"],
    )
    body = {
        "changes": {
            "damage_engine_mode": "builtin",
            "damage_engine_url": "http://127.0.0.1:8788/",
        }
    }

    async def get_body():
        return body

    panel._body = get_body
    saved = await panel.settings_save()
    check(
        "兼容旧版模式保存且地址归一",
        not saved["need_reload"]
        and panel.p.cfg["damage_engine_mode"] == "simulation"
        and panel.p.cfg["damage_engine_url"] == "http://127.0.0.1:8788"
        and saved["values"]["damage_engine_mode"] == "simulation",
    )

    async def save(**changes):
        nonlocal body
        body = {"changes": changes}
        return await panel.settings_save()

    proxy = "http://fixture-user:fixture-password@127.0.0.1:7890"
    token = "dummy-token"
    with _patch.object(panel_settings, "logger") as log:
        changed = await save(proxy=proxy)
        assert changed == {"saved": ["proxy"], "need_reload": ["proxy"]}
        assert config["proxy"] == proxy
        snapshot = await panel.settings()
        shown = {f["key"]: f for g in snapshot["groups"] for f in g["fields"]}
        for key in ("proxy", "damage_engine_token"):
            assert shown[key]["secret"] and shown[key]["configured"]
            assert shown[key]["value"] is None and shown[key]["default"] is None
        policy = shown["damage_engine_network_policy"]
        assert policy["value"] == "public" and policy["options"] == ["public", "lan"]
        assert any(g["title"] == "伤害引擎" and policy in g["fields"] for g in snapshot["groups"])
        invalid = await save(proxy=proxy.replace("7890", "bad-port"))
        assert invalid["errors"][0]["code"] == "field.proxy_url" and config["proxy"] == proxy
        for scheme in ("http", "https", "socks5", "socks5h"):
            value = proxy.replace("http:", scheme + ":")
            assert (await save(proxy=value)) == changed and config["proxy"] == value
        assert (await save(proxy="")) == changed and config["proxy"] == ""
        cleared = next(
            f
            for g in (await panel.settings())["groups"]
            for f in g["fields"]
            if f["key"] == "proxy"
        )
        assert cleared["value"] is None and not cleared["configured"]

        lan_http = "http://192.168.1.10:8788"
        before = dict(config)
        denied = await save(damage_engine_url=lan_http)
        assert denied["errors"][0]["code"] == "field.engine_token_requires_https"
        assert dict(config) == before
        # 历史原生配置与运行快照有差异时以锁内持久配置为准。
        config["damage_engine_url"] = lan_http
        unrelated = await save(page_size=18)
        assert unrelated["saved"] == ["page_size"] and config["damage_engine_token"] == token
        denied_policy = await save(damage_engine_network_policy="lan")
        assert denied_policy["errors"][0]["code"] == "field.engine_token_requires_https"
        accepted = await save(damage_engine_network_policy="lan", damage_engine_token="")
        assert accepted == {
            "saved": ["damage_engine_network_policy", "damage_engine_token"],
            "need_reload": [],
        }
        assert config["damage_engine_url"] == lan_http and config["damage_engine_token"] == ""
        denied_token = await save(damage_engine_token=token)
        assert denied_token["errors"][0]["code"] == "field.engine_token_requires_https"
        assert config["damage_engine_token"] == ""
        restricted = await save(damage_engine_network_policy="public")
        assert restricted["errors"][0]["code"] == "field.engine_address_restricted"
        assert config["damage_engine_network_policy"] == "lan"
        assert (
            await save(
                damage_engine_url=lan_http.replace("http:", "https:"), damage_engine_token=token
            )
        )["saved"]
        assert (
            await save(
                damage_engine_url="https://engine.example", damage_engine_network_policy="public"
            )
        )["saved"]
        assert (await save(damage_engine_url=W.damage_engine.DEFAULT_URL))["saved"]
        public = repr(
            (
                snapshot,
                changed,
                invalid,
                denied,
                denied_policy,
                denied_token,
                accepted,
                restricted,
                log.mock_calls,
            )
        )
        assert all(secret not in public for secret in (token, "fixture-password", "fixture-user"))
    check("代理读写脱敏、重载回执及引擎局部提交的组合校验", True)
    check("读取部署状态不启动", (await panel.damage_engine_status())["ok"] and not calls)
    body = {"action": "install"}
    check("部署只从明确动作开始", not (await panel.damage_engine_action())["ok"] and not calls)
    body = {"action": "check"}
    check(
        "检查使用已保存配置",
        (await panel.damage_engine_action())["version"] == "0.1.0" and calls == ["simulation"],
    )
    body = {"action": "install", "confirmed": True}
    check(
        "未配置本机端口时禁止部署",
        (await panel.damage_engine_action())["code"] == "engine.port_required",
    )
    panel.p.cfg["damage_engine_portable_port"] = 8765
    check(
        "点击部署后返回构建状态",
        (await panel.damage_engine_action())["running"]
        and calls[-1] == ("install", "http://127.0.0.1:8788"),
    )
    with tempfile.TemporaryDirectory() as tmp:
        engine = W.damage_engine
        service = engine.EngineService(Path(tmp))
        startup = []

        async def run(cwd, *args, input_bytes=None, **_kwargs):
            if args == ("bash", "build.sh"):
                (cwd / "server.py").touch()
                (cwd / "target/release").mkdir(parents=True)
                (cwd / "target/release" / engine.NAME).touch()
            if input_bytes:
                info = {"engine": engine.NAME, "version": "0.1.0", "data_revision": "a" * 40}
                return json.dumps({"response": info}).encode()

        async def start(cfg):
            startup.append((service.installed(), cfg))

        config = EngineConfig(damage_engine_mode="simulation", damage_engine_portable_port=8765)
        local_panel = W.WebPanel(
            SimpleNamespace(cfg=dict(config), _config=config, damage_engine=service), PLUGIN
        )
        stopped = []

        async def stop(child):
            stopped.append(child)

        child = object()
        service.portable_child = child
        service.portable_child_port = 8765
        service._installing_port = 8765
        service.task = asyncio.create_task(asyncio.sleep(60))
        service._stop = stop
        body = {"changes": {"damage_engine_mode": "builtin", "damage_engine_portable_port": 0}}
        local_panel._body = get_body
        saved = await local_panel.settings_save()
        check(
            "移除本机端口取消旧下载并停止托管引擎",
            set(saved["saved"]) == set(body["changes"])
            and service.task.cancelled()
            and stopped == [child]
            and service.portable_child is None,
        )
        try:
            await service.ensure_portable(8765)
        except engine.EngineError:
            check("回退后持有旧配置的请求不能启动旧进程", True)
        else:
            check("回退后持有旧配置的请求不能启动旧进程", False)

        service._run = run
        service.check = start
        await service._install(
            {"damage_engine_url": "https://example.test", "damage_engine_token": "external-token"}
        )
        check(
            "下载和编译成功后自动启动并检查同机引擎",
            startup == [(True, {"damage_engine_url": engine.DEFAULT_URL})] and not service.error,
        )


asyncio.run(_damage_engine_panel_checks())


async def _portable_engine_download_checks():
    from hashlib import sha256
    from io import BytesIO
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from zipfile import ZipFile

    from core import damage_engine as engine
    from core import portable_install

    files = {
        "app.py": b"",
        "launch.py": b"",
        "LICENSE": b"license",
        "THIRD_PARTY_NOTICES.md": b"notices",
        "portable-views.json": b"{}",
        "analysis-statics.json": b"{}",
    }
    manifest = {
        "platform": f"{sys.platform}-{portable_install.platform.machine()}",
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "fingerprint": engine.PORTABLE_FINGERPRINT,
        "dataVersion": engine.PORTABLE_DATA,
        "files": {name: sha256(data).hexdigest() for name, data in files.items()},
    }
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    bundle = output.getvalue()
    with tempfile.TemporaryDirectory() as scratch:
        service = engine.EngineService(Path(scratch))
        service._run = AsyncMock(return_value=json.dumps(engine.LEGACY_PORTABLE_IDENTITY.fields()))
        service._ensure_portable_locked = AsyncMock()
        service.root.mkdir(parents=True)
        (service.root / "portable-runtime.zip").write_bytes(bundle)
        cfg = {
            "damage_engine_mode": "simulation",
            "damage_engine_portable_port": 8765,
            "damage_engine_portable_bundle_sha256": sha256(bundle).hexdigest(),
        }
        panel = W.WebPanel(SimpleNamespace(cfg=cfg, damage_engine=service), PLUGIN)
        check(
            "便携面板指向独立引擎发行仓",
            (await panel.damage_engine_status())["source_url"] == engine.REPO + "/releases",
        )
        panel._body = AsyncMock(return_value={"action": "install", "confirmed": True})
        status = await panel.damage_engine_action()
        assert status["running"] and status["backend"] == "portable"
        await service.task
        check(
            "手动导入旧版 Python 包及探针成功", service.portable_installed() and not service.error
        )
        service._run.assert_awaited_once()
        assert service._run.await_args.args[1:] == (sys.executable, "launch.py", "--probe")
        service.install(cfg)
        await service.task
        check(
            "已有 Python 安装时拒绝以旧包覆盖并保留原安装",
            service.portable_runtime() == "python"
            and "请换用纯 Rust 运行包" in service.error
            and service.portable_upgrade_available(),
        )
        await service.close()


asyncio.run(_portable_engine_download_checks())


async def _rust_standalone_engine_checks():
    from hashlib import sha256
    from io import BytesIO
    from stat import S_IMODE
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch
    from zipfile import ZipFile

    from core import damage_engine as engine
    from core import portable_install

    def release_manifest(platform, name, bundle, *, size=None):
        identity = engine.LEGACY_PORTABLE_IDENTITY
        fields = {
            "binary": portable_install.RUST_BINARY,
            "dataVersion": identity.data_version,
            "runtime": portable_install.RUST_RUNTIME,
            "runtimeDigest": "3ea749df5c3de728",
            "upstream": portable_install.UPSTREAM_REVISION,
        }
        return json.dumps(
            {
                **fields,
                "tag": "portable-rust-" + identity.fingerprint,
                "engineFingerprint": identity.fingerprint,
                "assets": {
                    platform: {
                        **fields,
                        "platform": platform,
                        "name": name,
                        "fingerprint": identity.fingerprint,
                        "sha256": sha256(bundle).hexdigest(),
                        "size": len(bundle) if size is None else size,
                    }
                },
            }
        ).encode()

    binary = portable_install.RUST_BINARY
    defaults = f"data/export/{engine.PORTABLE_DATA}/incarnon_defaults.json"
    packed = {
        binary: b"standalone executable",
        "LICENSE": b"license",
        "THIRD_PARTY_NOTICES.md": b"notices",
        defaults: b"{}",
    }
    upstream = {f"data/reference-{index}.json": b"{}" for index in range(42)}
    files = {**packed, **upstream}
    digests = {name: sha256(data).hexdigest() for name, data in files.items()}
    identity = {
        "engineFingerprint": engine.PORTABLE_FINGERPRINT,
        "buildLabel": engine.PORTABLE_DATA,
    }

    def make_bundle(contents, external=(), **changes):
        manifest = {
            "runtime": portable_install.RUST_RUNTIME,
            "binary": binary,
            "platform": portable_install.current_platform(),
            "fingerprint": engine.PORTABLE_FINGERPRINT,
            "runtimeDigest": "3ea749df5c3de728",
            "dataVersion": engine.PORTABLE_DATA,
            "upstream": portable_install.UPSTREAM_REVISION,
            "upstreamFiles": list(external),
            "files": {name: digests[name] for name in (*contents, *external)},
            **changes,
        }
        output = BytesIO()
        with ZipFile(output, "w") as archive:
            for name, data in contents.items():
                archive.writestr(name, data)
            archive.writestr("manifest.json", json.dumps(manifest))
        return output.getvalue()

    async def probe(cwd, *args, **_kwargs):
        assert args == (str(cwd / binary), "--probe")
        assert S_IMODE((cwd / binary).stat().st_mode) == 0o755
        assert all((cwd / name).read_bytes() == data for name, data in files.items())
        return json.dumps({"ok": True, "schemaVersion": 3, **identity}).encode()

    requests = []
    downloads = {}
    stage_trace = []
    record_stage = None

    def serve(request):
        url = str(request.url)
        requests.append(url)
        if record_stage:
            record_stage()
        return httpx.Response(200, content=downloads[url])

    factory = httpx.AsyncClient

    def client(**kwargs):
        return factory(transport=httpx.MockTransport(serve), **kwargs)

    cfg = {"damage_engine_mode": "simulation", "damage_engine_portable_port": 8765}
    platforms = (
        ("darwin", "arm64", "darwin-arm64"),
        ("linux", "x86_64", "linux-x86_64"),
        ("linux", "aarch64", "linux-arm64"),
    )
    host = SimpleNamespace(executable=sys.executable)
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        for system, machine, key in platforms:
            host.platform = system
            asset_name = f"portable-rust-{key}.zip"
            asset_url = (
                portable_install.RELEASE_DOWNLOAD
                + "portable-rust-"
                + engine.PORTABLE_FINGERPRINT
                + "/"
                + asset_name
            )
            with (
                patch.object(portable_install, "sys", host),
                patch.object(engine, "sys", host),
                patch.object(portable_install.platform, "machine", return_value=machine),
            ):
                check(
                    f"{system}-{machine} 平台映射为 {key}",
                    portable_install.current_platform() == key,
                )
                for version in ((3, 10, 22), (3, 13, 1)):
                    host.version_info = version
                    label = f"{key} / Python {'.'.join(map(str, version))}"
                    for split in (True, False):
                        mode = "拆分下载" if split else "手动完整包"
                        service = engine.EngineService(root / key / str(version[1]) / mode)
                        service._run = probe
                        service._portable_health = AsyncMock(return_value={"ok": True})
                        child = SimpleNamespace(returncode=None)
                        spawn = AsyncMock(return_value=child)
                        bundle = make_bundle(packed, upstream) if split else make_bundle(files)
                        digest = sha256(bundle).hexdigest()
                        config = dict(cfg)
                        requests.clear()
                        downloads.clear()
                        if split:
                            downloads[portable_install.RELEASE_MANIFEST] = release_manifest(
                                key, asset_name, bundle
                            )
                            downloads[asset_url] = bundle
                            downloads.update(
                                {
                                    f"{portable_install.UPSTREAM_DATA}/{n}": d
                                    for n, d in upstream.items()
                                }
                            )
                        else:
                            service.root.mkdir(parents=True)
                            (service.root / "portable-runtime.zip").write_bytes(bundle)
                            config["damage_engine_portable_bundle_sha256"] = digest
                        stage_trace.clear()

                        def snapshot_stage():
                            status = service.status(config)
                            assert status["running"]
                            stage_trace.append(
                                (status["install_stage"], status["install_progress"])
                            )

                        record_stage = snapshot_stage
                        original_download = engine.download_file
                        original_unpack = engine.unpack

                        async def track_bundle(*args, progress, **kwargs):
                            def report(done, total):
                                progress(done, total)
                                snapshot_stage()

                            return await original_download(*args, progress=report, **kwargs)

                        def track_unpack(*args, **kwargs):
                            snapshot_stage()
                            return original_unpack(*args, **kwargs)

                        async def track_probe(*args, **kwargs):
                            snapshot_stage()
                            return await probe(*args, **kwargs)

                        service._run = track_probe
                        with (
                            patch.object(engine.httpx, "AsyncClient", side_effect=client),
                            patch.object(engine.asyncio, "create_subprocess_exec", spawn),
                            patch.object(engine, "download_file", track_bundle),
                            patch.object(engine, "unpack", track_unpack),
                        ):
                            service.install(config)
                            await service.task
                        record_stage = None
                        phase_order = list(dict.fromkeys(stage for stage, _ in stage_trace))
                        expected_phases = (
                            [
                                "fetch_release",
                                "download_bundle",
                                "unpack",
                                "download_inputs",
                                "probe",
                            ]
                            if split
                            else ["unpack", "probe"]
                        )
                        status = service.status(config)
                        check(
                            f"{label} {mode}阶段、进度与成功清理",
                            phase_order == expected_phases
                            and (
                                not split
                                or (
                                    ("download_bundle", {"done": 0, "total": len(bundle)})
                                    in stage_trace
                                    and (
                                        "download_bundle",
                                        {"done": len(bundle), "total": len(bundle)},
                                    )
                                    in stage_trace
                                    and ("download_inputs", {"done": 18, "total": 42})
                                    in stage_trace
                                )
                            )
                            and not status["running"]
                            and status["install_stage"] is None
                            and status["install_progress"] is None,
                            repr(stage_trace),
                        )
                        release = service.portable_release
                        check(
                            f"{label} {mode}安装及探针通过",
                            service.portable_installed()
                            and not service.error
                            and S_IMODE((release / binary).stat().st_mode) == 0o755,
                            service.error,
                        )
                        check(
                            f"{label} {mode}直接启动二进制",
                            spawn.await_count == 1
                            and spawn.await_args.args == (str(release / binary), "--port", "8765")
                            and spawn.await_args.kwargs["cwd"] == release
                            and service.portable_child is child,
                        )
                        check(
                            f"{label} {mode}取数来源",
                            len(requests) == len(downloads) and set(requests) == downloads.keys(),
                        )
                        child.returncode = 0
                        await service.close()

        host.platform, host.version_info = "linux", (3, 13, 1)
        with (
            patch.object(portable_install, "sys", host),
            patch.object(engine, "sys", host),
            patch.object(portable_install.platform, "machine", return_value="aarch64"),
            patch.object(engine.httpx, "AsyncClient", side_effect=client),
        ):
            bundle = make_bundle(packed, upstream)
            name = "portable-rust-linux-arm64.zip"
            url = (
                portable_install.RELEASE_DOWNLOAD
                + "portable-rust-"
                + engine.PORTABLE_FINGERPRINT
                + "/"
                + name
            )
            downloads = {f"{portable_install.UPSTREAM_DATA}/{n}": d for n, d in upstream.items()}
            legacy_files = {
                "launch.py": b"legacy launcher",
                "manifest.json": b'{"runtime":"python"}',
                "data/reference.json": b"legacy data",
            }
            rename = Path.rename

            def fail_switch(path, target):
                if path.name == "runtime":
                    raise OSError("切换失败")
                return rename(path, target)

            async def reject_probe(cwd, *args, **kwargs):
                await probe(cwd, *args, **kwargs)
                return b'{"ok":false}'

            for mode in ("自动升级", "导入升级", "下载失败", "字节数错误", "探针失败", "切换失败"):
                service = engine.EngineService(root / mode)
                release = service.portable_release
                for filename, contents in legacy_files.items():
                    path = release / filename
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(contents)
                original_inode = release.stat().st_ino
                old = SimpleNamespace(returncode=None)
                new = SimpleNamespace(returncode=None)
                service.portable_child = old
                service.portable_child_port = 8765
                health = service._managed_health["portable_child"]
                health.port = 8765
                health.restart_after = asyncio.get_running_loop().time() + 100

                async def stop(child, service=service, old=old):
                    assert child is old and service.lock.locked()
                    assert (service.portable_release / "launch.py").is_file()
                    child.returncode = 0

                service._stop = AsyncMock(side_effect=stop)
                service._run = AsyncMock(side_effect=reject_probe if mode == "探针失败" else probe)
                service._portable_health = AsyncMock(return_value={"ok": True})
                spawn = AsyncMock(return_value=new)
                config = dict(cfg)
                if mode == "导入升级":
                    local = make_bundle(files)
                    (service.root / "portable-runtime.zip").write_bytes(local)
                    config["damage_engine_portable_bundle_sha256"] = sha256(local).hexdigest()
                downloads[url] = b"broken" if mode == "下载失败" else bundle
                downloads[portable_install.RELEASE_MANIFEST] = release_manifest(
                    "linux-arm64",
                    name,
                    bundle,
                    size=len(bundle) + 1 if mode == "字节数错误" else None,
                )
                requests.clear()
                with (
                    patch.object(engine.asyncio, "create_subprocess_exec", spawn),
                    patch.object(Path, "rename", fail_switch if mode == "切换失败" else rename),
                ):
                    before = service.status(config)
                    check(
                        f"{mode}前识别正在运行的 Python 引擎可升级",
                        before["installed"]
                        and before["started"]
                        and before["runtime"] == "python"
                        and before["upgrade_available"],
                    )
                    service.install(config)
                    await service.task
                    after = service.status(config)
                if mode in {"自动升级", "导入升级"}:
                    active = service.portable_release
                    service._stop.assert_awaited_once_with(old)
                    spawn.assert_awaited_once()
                    check(
                        f"{mode}保留旧目录并在独立目录启动 Rust",
                        not service.error
                        and old.returncode == 0
                        and service.portable_child is new
                        and spawn.await_args.args == (str(active / binary), "--port", "8765")
                        and (active / binary).read_bytes() == packed[binary]
                        and (release / "launch.py").read_bytes() == legacy_files["launch.py"]
                        and after["installed"]
                        and after["started"]
                        and after["runtime"] == "rust-standalone"
                        and (mode == "导入升级" or not after["upgrade_available"]),
                        service.error,
                    )
                else:
                    spawn.assert_not_awaited()
                    check(
                        f"{mode}保留旧版目录与内容",
                        bool(service.error)
                        and after["runtime"] == "python"
                        and after["upgrade_available"]
                        and release.stat().st_ino == original_inode
                        and all((release / n).read_bytes() == d for n, d in legacy_files.items())
                        and not (release / binary).exists(),
                        service.error,
                    )
                    service._stop.assert_not_awaited()
                    check(
                        f"{mode}保持旧进程运行",
                        after["started"] and service.portable_child is old,
                    )
                    if mode == "下载失败":
                        service._run.assert_not_awaited()
                check(
                    f"{mode}完成后清理暂存目录", not list(service.root.glob("portable-install-*"))
                )
                check(
                    f"{mode}结束后清理阶段与进度",
                    not after["running"]
                    and after["install_stage"] is None
                    and after["install_progress"] is None,
                )
                check(
                    f"{mode}使用预期取包方式",
                    not requests
                    if mode == "导入升级"
                    else requests[:2] == [portable_install.RELEASE_MANIFEST, url],
                )
                service._stop = AsyncMock()
                await service.close()

        for system, machine, key in (
            ("linux", "AMD64", "linux-x86_64"),
            ("linux", "arm64", "linux-arm64"),
            ("freebsd", "RISCV64", "freebsd-riscv64"),
        ):
            host.platform = system
            with (
                patch.object(portable_install, "sys", host),
                patch.object(portable_install.platform, "machine", return_value=machine),
            ):
                check(
                    f"{system}-{machine} 平台映射为 {key}",
                    portable_install.current_platform() == key,
                )

        absent_defaults = {name: data for name, data in files.items() if name != defaults}
        for label, bundle, reason in (
            ("平台不匹配", make_bundle(files, platform="other"), "系统"),
            ("未知运行时", make_bundle(files, runtime="other"), "运行时类型未知"),
            ("非法启动程序", make_bundle(files, binary="../evil"), "启动程序"),
            ("缺少进化默认值", make_bundle(absent_defaults), "清单不完整"),
            ("进化默认值列为上游文件", make_bundle(absent_defaults, [defaults]), "清单不完整"),
            ("二进制内容篡改", make_bundle({**files, binary: b"changed"}), "文件摘要不符"),
        ):
            archive = root / "invalid.zip"
            archive.write_bytes(bundle)
            with tempfile.TemporaryDirectory(dir=root) as dest:
                try:
                    portable_install.unpack(
                        archive,
                        Path(dest),
                        sha256(bundle).hexdigest(),
                        engine.PORTABLE_FINGERPRINT,
                        engine.PORTABLE_DATA,
                    )
                except ValueError as exc:
                    check(f"Rust 运行包拒绝{label}", reason in str(exc), str(exc))
                else:
                    check(f"Rust 运行包拒绝{label}", False)

        release = root / "installed"
        release.mkdir()
        (release / "launch.py").touch()
        manifest = release / "manifest.json"
        check("缺失清单时运行时未知", portable_install.installed_runtime(release) == "")
        for legacy in (None, {}, {"runtime": "python"}):
            if legacy is not None:
                manifest.write_text(json.dumps(legacy), encoding="utf-8")
            check(
                "旧版目录继续通过 Python 启动 launch.py",
                portable_install.portable_command(release, "--port", "8765")
                == (sys.executable, "launch.py", "--port", "8765"),
            )
        for content in (b"{", b"[]", b"\xff", b'{"runtime":"unknown"}'):
            manifest.write_bytes(content)
            check(
                "无效或未知清单回落为 Python 运行时",
                portable_install.installed_runtime(release) == "python",
            )
        (release / binary).mkdir()
        manifest.write_text(
            json.dumps({"runtime": portable_install.RUST_RUNTIME, "binary": binary}),
            encoding="utf-8",
        )
        try:
            portable_install.portable_command(release, "--probe")
        except ValueError:
            check("Rust 启动命令拒绝非文件的启动程序", True)
        else:
            check("Rust 启动命令拒绝非文件的启动程序", False)


asyncio.run(_rust_standalone_engine_checks())


async def _browser_language_preferences(root):
    from core import i18n
    from test_asset_packs import Fixture, chunks
    from test_multilang_core import LOCALE_PACK, translation_fixture

    class Config(dict):
        fail = False

        def save_config(self):
            if self.fail:
                raise OSError("fixture disk failure")
            (root / "config.json").write_text(json.dumps(self))

    panel = _panel()
    panel.p._config = Config(default_language="cn")
    panel.p.cfg = dict(panel.p._config)
    panel.p.client.community_report = lambda: [
        {"name": "test", "label": "Fixture", "result": "stale"}
    ]
    panel.p.subs._s = [Subscription("fixture", "pc", "裂隙")]
    two = await panel.panel_language()
    settings_two = await panel.settings()
    fixture = Fixture(root)
    archive = translation_fixture()
    fixture.add(archive)
    await fixture.manager.import_local_archive(LOCALE_PACK, chunks(archive[1]))
    panel.p.locales = i18n.LocaleProvider(fixture.manager)
    try:
        three = await panel.panel_language()
        assert [row["config_value"] for row in three["available_locales"]] == ["cn", "en", "tc"]

        async def first():
            return {"initial_language": "tc"}

        panel._body = first
        panel.p._config.fail = True
        rejected = await panel.settings_save()
        assert rejected["code"] == "save_failed"
        assert panel.p._config == panel.p.cfg == {"default_language": "cn"}
        assert not (root / "config.json").exists()
        panel.p._config.fail = False
        selected = await panel.settings_save()
        assert selected == {
            "saved": ["default_language", "panel_language"],
            "need_reload": [],
            "panel_language": "tc",
        }
        assert json.loads((root / "config.json").read_bytes()) == panel.p.cfg
        settings = await panel.settings()
        field = next(
            field
            for group in settings["groups"]
            for field in group["fields"]
            if field["key"] == "default_language"
        )
        assert field["options"] == ["cn", "en", "tc"] and field["value"] == "tc"
        assert W.load_schema()["default_language"]["options"] == ["cn", "en"]
        return (
            (two, three),
            (settings_two, settings),
            await panel._overview_snapshot(False),
            await panel.resources(),
        )
    finally:
        await fixture.manager.close()


def _complete_settings_node():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        print("[SKIP] 完整生产设置响应：未找到 Node.js")
        return
    with tempfile.TemporaryDirectory(prefix="sdjk-settings-node-") as root:
        _, settings, _, _ = asyncio.run(_browser_language_preferences(Path(root)))
    source = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")
    start = source.index("  function fieldRow(")
    end = source.index("  const SAVEBAR", start)
    editor = "\n".join(
        (
            source[source.index("  const ENGINE_FIELDS") : source.index("  // 识图路由小结：")],
            source[
                source.index("  const curVal =") : source.index(
                    "const { fieldRow, scopeSaves,"
                    if edition.MODERN
                    else "  // title：页面上的短标题"
                )
            ],
            source[
                source.index("  async function saveScope(") : source.index(
                    "  function discardScope("
                )
            ],
        )
    )
    program = r"""
const assert = require("node:assert/strict");
const [source, settings, editor] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const FIELDS = {}, form = {replaceChildren(...nodes) { this.nodes = nodes; }};
const state = {settings}, $ = () => form;
const document = {querySelectorAll: () => [], activeElement: null};
const el = (tag, attrs, ...children) => ({tag, attrs, children});
const splitLabel = label => [label, ""], english = text => text, localText = text => text;
const message = () => undefined, control = () => ({}), switchControl = () => ({});
const scopeOf = () => "settings", markDirty = () => {}, syncCommandPanels = () => {};
const render = eval(source + "\nrenderSettings");
for (const response of [...settings, {...settings[0], platform_info: {}}]) {
  state.settings = response;
  render();
  const all = JSON.stringify(form.nodes);
  for (const key of ["page_size", "default_language", "push_interval", "http_timeout"])
    assert(all.includes('"data-key":"' + key + '"'), key);
  assert(form.nodes.filter(node => node.tag === "details").length > 2);
}
async function exerciseEditor() {
  const state = {orig: {}, edits: {}}, fieldRejections = new Map(), scopeSaves = new Map();
  const same = Object.is, RM_SWITCH = {busy:false}, VISION_SCOPE = new Set();
  const mgRevoke = () => {}, templateText = id => id, receiptText = () => "";
  const out = {replaceChildren() {}}, bridge = {};
  const panelError = receipt => Object.assign(new Error("rejected"), {receipt});
  let opCount = 0, input, reads = 0;
  const document = {querySelector: () => input};
  const loadSettings = async () => { reads++; throw new Error("fixture read-back failed"); };
  const {control, saveScope, scopeOf} = eval('"use strict";\n' + editor + "\n;({control, saveScope, scopeOf})");
  assert.equal(scopeOf("damage_engine_network_policy"), "engine");
  for (const [key, scope] of [["proxy", "settings"], ["damage_engine_token", "engine"]]) {
    const field = FIELDS[key];
    assert.ok(field.secret);
    assert.equal(scopeOf(key), scope);
    state.orig[key] = null;
    const [node, clear] = control(field).children;
    input = node.attrs;
    assert.equal(input.type, "password");
    assert.equal(clear.children[0], "settings.clear_saved_value");
    const enter = value => { input.value = value; input.oninput({target: input}); };
    const posts = [];
    let change;
    bridge.apiPost = async (route, {changes}) => {
      posts.push([route, changes]);
      if (change !== undefined) enter(change);
      return {saved:[key], need_reload: field.reload ? [key] : []};
    };
    enter("fixture-first"); enter("");
    assert.ok(!Object.hasOwn(state.edits, key));
    await saveScope(scope, out);
    assert.equal(posts.length, 0);
    enter("fixture-first");
    await saveScope(scope, out);
    assert.equal(input.value, "");
    assert.equal(state.orig[key], null);
    assert.ok(!Object.hasOwn(state.edits, key));
    enter("fixture-second");
    change = "fixture-newer";
    await saveScope(scope, out);
    assert.equal(input.value, change);
    assert.equal(state.edits[key], change);
    change = undefined;
    clear.attrs.onclick({currentTarget:{previousElementSibling:input}});
    await saveScope(scope, out);
    assert.deepEqual(posts, ["fixture-first", "fixture-second", ""].map(
      value => ["settings_save", {[key]:value}]));
    assert.equal(input.value, "");
    assert.ok(!field.configured && !Object.hasOwn(state.edits, key));
    enter("fixture-private-error");
    bridge.apiPost = async () => ({errors:[{field:key, code:"field.invalid", message:input.value}]});
    await saveScope(scope, out);
    assert.equal(JSON.stringify(fieldRejections.get(key)), '{"code":"field.invalid"}');
    enter("");
  }
  assert.equal(reads, 6);
}
exerciseEditor().catch(err => { console.error(err); process.exitCode = 1; });
"""
    proc = subprocess.run(
        [node, "-e", program],
        input=json.dumps([source[start:end], settings, editor]),
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    check("Node 设置表单、秘密字段提交与重读失败回归", proc.returncode == 0, proc.stderr)


_complete_settings_node()


def _dynamic_locale_node():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        print("[SKIP] 稳定面板模板：未找到 Node.js")
        return
    with tempfile.TemporaryDirectory(prefix="sdjk-dynamic-node-") as root:
        prefs, _, _, _ = asyncio.run(_browser_language_preferences(Path(root)))
    dictionary = prefs[1]["dictionaries"]["tc"]
    source = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")

    def segment(start, end):
        offset = source.index(start)
        return source[offset : source.index(end, offset)]

    javascript = "\n".join(
        (
            segment("  for (const [id, zh, en] of [", "  function localeAttributes("),
            segment("  const COMM =", "  const COMM_FAILURE"),
            segment("  function subscriptionSummaryText(", "  function renderSubs("),
            segment("  const VTASK =", "  const VNOTSENT"),
            segment("  function vRouteRow(", "  async function loadVisionSaved("),
            segment("  function vSavedNodes(", "  function vAuditNodes("),
        )
    )
    program = r"""
const assert = require("node:assert/strict");
const [source, dictionary] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const catalog = new Map(), legacyWords = new Map(), messages = [];
const document = {createTextNode: data => ({data})};
const route = {route: "riven", source_mode: "unknown", available: false};
const state = {vr: {at: new Date()}};
const el = (_tag, _attrs, ...children) => ({children});
const productText = data => ({data});
const vrRoutes = () => [route], vrRoute = () => route, fmtTime = () => "00:00";
const rivenMode = () => ({mode: "dual"}), rmUses = () => true, vLimits = () => "", renderVisionSummary = () => {};
const rmCloudMode = m => m.mode, rmRouteText = (_m, text) => text;
const elements = new Map();
const $ = id => {
  if (!elements.has(id)) elements.set(id, {value: "riven", replaceChildren(...children) { this.children = children; }});
  return elements.get(id);
};
function text(node, localize) {
  if (typeof node === "string") return node;
  if (node.children) return node.children.map(child => text(child, localize)).join("");
  localize(node);
  return node.data || "";
}
eval(source + `
const rows = [
  [communitySnapshotText({name: "fixture", label: "Fixture", result: "stale"}),
    "TEST STALE / Fixture / TEST SNAPSHOT"],
  [subscriptionSummaryText({total: 3, events: {demo: 3}, event_names_en: {demo: "Example"}}),
    "Example 3 / TEST SUBSCRIPTIONS / 3"],
  [visionTaskText("riven", "unknown"), "TEST SOURCE / TEST VISION / TEST ROUTE"],
];
dictionaries.tc = dictionary;
for (const lang of ["tc", "en", "tc"]) {
  locale = lang;
  for (const [node, expected] of rows) {
    localeTextNode(node);
    if (lang === "tc") assert.equal(node.data, expected);
    else assert.notEqual(node.data, expected);
  }
  renderVisionSaved();
  for (const id of ["visionSaved", "vlInfo"]) {
    const result = text($(id), localeTextNode);
    if (lang === "tc") assert.match(result, /TEST SOURCE/, id + ": " + result);
    else assert.doesNotMatch(result, /TEST SOURCE/);
  }
}
`);
"""
    proc = subprocess.run(
        [node, "-e", program],
        input=json.dumps([javascript, dictionary]),
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    check("Node 社区、订阅、视觉具名模板三语往返", proc.returncode == 0, proc.stderr)


_dynamic_locale_node()


WEB_BASELINE_PROBES = dict.fromkeys(
    (
        "tc-setting-options",
        "tc-command-switches",
        "tc-freshness",
        "tc-riven-sale-reference",
        "tc-vision-output-formats",
        "structured-error-codes",
    ),
    "S4",
)
WEB_DESCRIPTIVE_OPTIONS = {
    "worldsource": ["de"],
    "display_timezone": ["system"],
    "render_mode": ["image", "auto", "text"],
    "wiki_link_source": ["en", "huiji"],
    "damage_engine_mode": ["simulation"],
    "scan_detail_mode": ["auto", "lazy", "eager"],
}
WEB_VISION_TASKS = (
    "riven_json",
    "riven_lines",
    "scan_main",
    "scan_title",
    "scan_panel",
    "scan_mods",
    "scan_tiles",
    "scan_arcanes",
)

WEB_TC_SETTING_MEANINGS = {
    "worldsource.de": r"官方.*(?:直連|直通|API|來源)",
    "display_timezone.system": r"系統.*時區",
    "render_mode.image": r"(?:圖片|圖像)卡片?",
    "render_mode.auto": r"長.*(?:圖片|圖像)",
    "render_mode.text": r"純(?:文字|文本)",
    "wiki_link_source.en": r"英文.*(?:官方|預設)|官方.*英文",
    "wiki_link_source.huiji": r"灰機.*(?:中文|wiki)",
    "damage_engine_mode.simulation": r"完整模擬",
    "scan_detail_mode.auto": r"自動.*(?:按鈕|按需|依需求)",
    "scan_detail_mode.lazy": r"(?:一律|總是|僅|固定).*(?:按需|依需求)",
    "scan_detail_mode.eager": r"(?:直接|一律|總是).*(?:兩|雙|2)\s*頁",
}
WEB_TC_GROUP_MEANINGS = {
    "Core": r"核心",
    "World State and Cycles": r"世界.*週期",
    "Weekly Activities and Rotations": r"(?:週常|每週).*輪[替換]",
    "Shops and Exchanges": r"商店.*兌換",
    "Market and Prices": r"市場.*(?:查價|價格)",
    "Relics and Farming": r"遺物.*(?:刷取|取得|農取)",
    "Rivens, Damage, and Builds": r"(?:裂罅|紫卡).*傷害.*(?:配卡|配裝|配置)",
    "Reference and Push": r"(?:資料|查詢|參考).*(?:推送|通知|提醒|訂閱)",
}
WEB_TC_COMMAND_MEANINGS = {
    "natahgasa": r"娜塔咖薩.*每週商店",
    "drops": r"掉落表.*MOD",
    "wfplan": r"光體.*規劃.*遺物",
    "checklist": r"每日.*每週.*任務清單",
    "today": r"輪替.*待辦",
    "foundry": r"部件庫存.*缺件",
    "mastery": r"裝備.*練滿.*精通",
    "help": r"指令.*(?:用法|使用)|可用指令",
    "status": r"版本|訂閱狀態|目前設定",
    "timers": r"計時|週期.*(?:剩餘|時間)|重設時間",
    "cetus": r"晝夜|露天.*週期",
    "bounty": r"賞金|任務等級.*獎勵",
    "fissures": r"裂縫|裂隙",
    "sortie": r"突擊|今日.*(?:關卡|任務)",
    "archon": r"執政官|本週.*(?:關卡|任務).*獎勵",
    "arbitration": r"仲裁|目前.*後續.*場次",
    "arbtable": r"(?:整週|每週).*仲裁|仲裁.*(?:排程|時程|排期)",
    "alerts": r"警報",
    "invasions": r"入侵",
    "nightwave": r"午夜電波",
    "events": r"限時活動",
    "conclave": r"PvP|武形秘儀|武鬥場",
    "deeparchimedea": r"深度探研|深研|深層科研",
    "temporalarchimedea": r"時空探研|時研|時光科研",
    "descendia": r"樓層|沉淪之地",
    "calendar": r"1999.*(?:日期|曆)",
    "incursions": r"(?:鋼韌|鋼鐵).*侵襲",
    "voidstorms": r"虛空風暴",
    "incarnon": r"(?:應感|靈化).*輪[替換]",
    "tenet": r"(?:教條|信條).*武器",
    "coda": r"(?:勾瘩體武器|終幕.*武器|Coda Weapons)",
    "construction": r"艦隊.*(?:建造|進度)",
    "clanrewards": r"氏族.*(?:研究|獎勵)",
    "voidtrader": r"(?:Baro|虛空商人).*(?:到訪|庫存|貨單)",
    "dailydeals": r"Darvo|每日特惠",
    "steelpath": r"鋼韌之道|鋼鐵精華|Teshin",
    "slivershop": r"Palladino|(?:碎片|碎銀).*兌換",
    "acrichis": r"Acrithis|言錄使|週常.*貨單",
    "primevault": r"Prime.*(?:出庫|阿耶|御品)|阿耶.*兌換",
    "flashsales": r"限時.*(?:禮包|組合包|折扣)",
    "wm": r"(?:出售|販售|賣單|賣出|在售).*(?:收購|買單|買入|購買)",
    "wr": r"(?:裂罅|紫卡).*拍賣",
    "rm": r"源裂罅報價",
    "xh": r"赤毒.*教條.*拍賣.*勾瘩體.*類目",
    "rank": r"(?:排行|排名).*週報|交易.*(?:排行|排名)",
    "trend": r"價格.*(?:走勢|趨勢|歷史)",
    "relic": r"遺物.*(?:獎勵|入庫狀態)",
    "openrelic": r"(?:裂縫|裂隙).*遺物",
    "parts": r"部件.*藍圖.*(?:來源|出處)",
    "farm": r"(?:整套|套裝).*遺物",
    "ducats": r"(?:杜卡德|金幣).*(?:價值|部件)",
    "damage": r"傷害.*(?:面板|DPS)",
    "scan": r"(?:讀取|辨識).*(?:截圖|螢幕擷取|配卡|配裝)",
    "scandamage": r"(?:重算|複算|重新計算).*傷害",
    "loadoutrecommend": r"武器.*配[卡裝]|配裝建議",
    "analysis": r"(?:裂罅|紫卡).*詞條|詞條.*(?:融合|報價)",
    "riventraits": r"詞條.*(?:建議|出售|參考)",
    "ranges": r"詞條.*(?:區間|範圍)",
    "splice": r"融合.*(?:配方|組成)",
    "disposition": r"傾向",
    "valence": r"融合.*元素加成",
    "wiki": r"(?:維基|wiki).*(?:條目|頁面)",
    "translate": r"(?:中英|英文).*(?:對照|譯名)|遊戲.*(?:翻譯|對照)",
    "news": r"公告.*更新|最新公告",
    "synthtargets": r"(?:Simaris|結合).*目標",
    "dun": r"訂閱.*(?:取消|提醒|推送)|符合條件.*提醒",
}
WEB_TC_FRESHNESS_MEANINGS = {
    "娜塔喀萨本周货单": r"過期.*待更新.*上期",
    "信条元素加成": r"(?:本輪|換輪|本期).*(?:過期|超過|結束|來源)",
    "终幕元素加成": r"(?:本輪|換輪|本期).*(?:過期|超過|結束|來源)",
    "言录使本周货单": r"(?:本期|輪[換替]).*本週貨單",
    "紫卡周报（DE 官方）": r"6\s*小時.*(?:查詢|更新|重新整理)",
    "紫卡 WM 现价（手动拉取）": r"手動.*10\s*分鐘",
    "WM 价格排行": r"(?:兩天|2\s*天).*2[–－~～-]7",
    "奸商到访历史": r"到訪.*3\s*小時.*社群快照",
    "仲裁评级（社区实测）": r"(?:隨附|隨包|內建|種子).*3\s*小時.*社群快照",
    "掉落表": r"官方掉落表.*快照.*版本更新",
}
WEB_TC_FRESHNESS_STATUS = {
    "ok": r"^正常$",
    "warn": r"^(?:該更新了|待更新|需要更新|即將過期|該重新整理了)$",
    "stale": r"^已過期$",
    "info": r"^靜態快照$",
}
WEB_TC_SALE_MEANINGS = {
    "label": r"裂罅.*出售參考.*(?:網址|連結|URL)",
    "hint": r"(?=.*每週|.*週更|.*週度)(?=.*CSV)(?=.*JSON)(?=.*weapon)(?=.*positive)(?=.*negative)",
}
WEB_TC_VISION_MEANINGS = {
    "riven_json": r"(?=.*JSON)(?=.*weapon)(?=.*stat_lines)(?=.*詞條)",
    "riven_lines": r"逐行.*詞條.*(?:正負|單位)",
    "scan_main": r"(?=.*JSON)(?=.*weapon)(?=.*capacity)(?=.*mods)(?=.*panel)(?=.*arcanes)(?=.*damage_rows)",
    "scan_title": r"(?=.*斜線|.*斜槓)(?=.*單行|.*一行)(?=.*40)",
    "scan_panel": r"(?=.*面板)(?=.*panel)(?=.*rows)(?=.*數值)",
    "scan_mods": r"(?=.*容量)(?=.*姿態)(?=.*一行|.*逐行)",
    "scan_tiles": r"(?=.*slots)(?=.*tile)(?=.*state)(?=.*drain)(?=.*空槽)",
    "scan_arcanes": r"(?:賦能|秘奧).*(?:主要|次要|近戰)|(?:逐行|一行).*(?:賦能|秘奧)",
}
WEB_SC_FALLBACK = re.compile(
    r"[设开说数参简体输项选显时区图处组轮遗伤译库质识拟内预读标录称"
    r"与汇总间昼赏奖筛当虚执猎续报进战楼历钢舰灵终兑访礼卖挂买价蓝规节计单"
    r"击验较挡认词围倾缩维术对订阅态错测启闭载钮"
    r"]"
)
WEB_SETTINGS_VALIDATION_CODES = (
    "settings.invalid",
    "invalid_settings",
    "settings.validation_failed",
)
WEB_FIELD_ERROR_CODES = {
    "render_mode": {"field.invalid_choice", "settings.invalid_choice", "field.invalid_enum"},
    "asset_auto_download": {
        "field.invalid_boolean",
        "field.expected_boolean",
        "settings.invalid_boolean",
    },
    "http_timeout": {"field.expected_integer", "field.invalid_integer", "settings.invalid_integer"},
}
WEB_PROTECTED_COMMAND_CODES = ("commands.protected", "command.protected", "commands.cannot_disable")


async def _s4_bridge_routes():
    panel = _panel()
    mode = "ok"
    registered = {}

    class Context:
        def register_web_api(self, path, handler, methods, _description):
            registered[path.rsplit("/", 1)[1]] = handler, methods

    def stub(name):
        async def handler():
            if mode == "exception":
                raise RuntimeError("fixture failed")
            if mode == "error":
                return {
                    "status": "error",
                    "code": "panel.closed",
                    "params": {},
                    "message": "旧文案",
                }
            if mode == "empty":
                return {}
            return {"status": "ok", "route": name}

        handler.__name__ = name
        return handler

    for path, handler, *_ in panel.routes():
        setattr(panel, handler.__name__, stub(path.rsplit("/", 1)[1]))
    assert panel.register(Context()) and set(registered) == set(WEB_ROUTE_METHODS)
    receipts = {}
    for mode in ("ok", "empty", "error", "exception"):
        receipts[mode] = {}
        for name, (handler, methods) in registered.items():
            assert methods == WEB_ROUTE_METHODS[name]
            receipts[mode][name] = await handler()
    return receipts


async def _community_url_save_checks():
    from unittest.mock import patch

    panel = _panel()
    key = "community_data_url"
    panel.p._config = _Conf({key: "", "allow_private_urls": False})
    panel.p.cfg = dict(panel.p._config)

    async def save(value):
        async def body():
            return {"changes": {key: value}}

        panel._body = body
        return await panel.settings_save()

    async def resolve(host, port, **_kw):
        addresses = {"mirror.example": "8.8.8.8", "private.example": "10.0.0.2"}
        return [(None, None, None, "", (addresses[host], port))]

    normalized = "https://mirror.example/data"
    results = {}
    with patch.object(asyncio.get_running_loop(), "getaddrinfo", side_effect=resolve):
        for label, value in (("lower", normalized), ("upper", "HTTPS://mirror.example/data/")):
            receipt = await save(value)
            assert receipt == {"saved": [key], "need_reload": [], "values": {key: normalized}}
            assert (
                panel.p.cfg[key]
                == panel.p._config[key]
                == panel.p.client.community_base
                == normalized
            )
            results[label] = receipt
        saved = _Conf.saved
        for label, value, code in (
            ("missing_scheme", "mirror.example/data", "field.community_url"),
            ("bad_host", "https://bad..example/data", "field.community_url"),
            ("bad_port", "https://mirror.example:65536/", "field.community_url"),
            ("credentials", "https://token@mirror.example/", "field.community_url"),
            ("query", "https://mirror.example/data?x=1", "field.community_url"),
            ("whitespace", "  ", "field.community_url"),
            ("null", None, "field.community_url"),
            ("private_ip", "https://127.0.0.1/data", "field.community_url_not_public"),
            ("private_dns", "https://private.example/data", "field.community_url_not_public"),
        ):
            receipt = await save(value)
            assert "saved" not in receipt
            assert receipt["code"] == "settings.invalid"
            assert [(row["field"], row["code"]) for row in receipt["errors"]] == [(key, code)]
            assert _Conf.saved == saved
            assert (
                panel.p.cfg[key]
                == panel.p._config[key]
                == panel.p.client.community_base
                == normalized
            )
            results[label] = receipt
    results["clear"] = await save("")
    assert results["clear"] == {"saved": [key], "need_reload": [], "values": {key: ""}}
    assert panel.p.cfg[key] == panel.p._config[key] == panel.p.client.community_base == ""
    check("社区地址：保存合法值、规范化 scheme、拒绝非法和内网、留空复位", True)
    return results


async def _s4_regression_receipts(root):
    from unittest.mock import AsyncMock, patch

    from core import damage_engine as engine
    from core.local_ocr import LocalRivenOCR

    panel = _panel(provs=[])
    panel.p.cfg = {"damage_engine_mode": "simulation", "damage_engine_portable_port": 8789}

    async def post(route, **fields):
        async def body():
            return fields

        panel._body = body
        return await getattr(panel, route)()

    vision = await post("conntest", target="vision")
    assert vision["ok"] is False and vision["code"] == "connection.vision_unavailable"
    assert vision["params"] == {"field": "vision_provider_id"}

    local = panel.p.local_ocr = LocalRivenOCR(root, ROOT)
    settings = {"engine": "rapidocr", "python": sys.executable, "model_dir": str(root / "models")}
    await local.save({**settings, "revision": local.status()["revision"]})
    checks = {}
    for field, value, code in (
        ("python", "relative/bin/python", "python_absolute_path"),
        ("python", str(root / "missing-python"), "python_unavailable"),
        ("model_dir", "relative/models", "model_dir_absolute_path"),
        ("model_dir", str(ROOT), "model_in_source"),
        ("engine", "other", "invalid_engine"),
    ):
        check_result = await post("riven_ocr_check", **{**settings, field: value})
        assert check_result["ok"] is True and check_result["check_ok"] is False
        assert check_result["check_persisted"] is False
        assert check_result["finding_receipts"][0]["code"] == "ocr." + code
        checks[code] = check_result
    assert checks["invalid_engine"]["finding_receipts"][0]["params"] == {"engine": "rapidocr"}

    combined = await post(
        "riven_ocr_save",
        **{
            **settings,
            "python": "relative/bin/python",
            "revision": local.status()["revision"],
            "check": True,
        },
    )
    assert combined["check_ok"] is False and combined["check_persisted"] is False
    assert combined["finding_receipts"] == checks["python_absolute_path"]["finding_receipts"]
    checks["python_absolute_path"] = combined

    checked = {"ok": True, "message": "本地 OCR 检查通过", "code": "ocr.checked", "params": {}}
    with patch.object(local, "_check_settings", AsyncMock(return_value=checked)):
        checks["passed"] = await post("riven_ocr_check", **settings)
    assert checks["passed"]["check_ok"] is True and checks["passed"]["check_persisted"] is True
    await local.enable(True, local.status()["revision"])
    local_routes = await post("conntest", target="vision_routes")
    assert local_routes["riven_effective_mode"]["mode"] == "local"

    service = panel.p.damage_engine = engine.EngineService(root)
    service.root.mkdir()
    (service.root / "portable-runtime.zip").touch()
    try:
        with (
            patch.object(engine, "read_bundle_manifest", return_value={"runtime": "python"}),
            patch.object(engine, "unpack", return_value=({}, 0)),
            patch.object(
                service, "_run", AsyncMock(return_value=b'{"ok": true, "buildLabel": "old"}')
            ),
        ):
            await post("damage_engine_action", action="install", confirmed=True)
            await service.task
        install = await panel.damage_engine_status()
    finally:
        await service.close()
    assert install["install_error"] == {
        "code": "engine.install.portable",
        "params": {},
        "detail_code": "probe_version_mismatch",
        "detail_params": {
            "fingerprint": engine.PORTABLE_FINGERPRINT,
            "build": engine.PORTABLE_DATA,
        },
        "diagnostic": "",
    }

    (root / "de").mkdir(exist_ok=True)
    (root / "de/wiki_disp.json").write_text("{}")
    (root / "weapons_stats.json").write_text("[1]")
    ledger = {
        row["detail_code"]: row
        for row in W.ledger_rows(root)
        if row["file"] in ("de/wiki_disp.json", "weapons_stats.json")
    }
    assert set(ledger) == {"empty_content", "root_type_mismatch"}
    for row in ledger.values():
        assert (row["verdict"], row["active"], row["action_code"]) == (
            "run_bad",
            "run",
            "check_runtime_copy",
        )
    return {
        "vision": vision,
        "ocr": checks,
        "routes": local_routes,
        "engine": install,
        "ledger": ledger,
    }


_community_url_receipts = asyncio.run(_community_url_save_checks())


async def _web_baseline_payload(root, directory):
    from asset_pack_cases import import_pack
    from core.asset_packs import AssetPackManager
    from core.i18n import LocaleProvider

    panel = _panel()
    config = {"default_language": "tc", "panel_language": "tc", "asset_auto_download": False}
    panel.p.cfg = config.copy()
    panel.p._config = _Conf(config)
    saved = _Conf.saved
    panel.p.asset_packs = manager = AssetPackManager(root, settings=lambda: panel.p.cfg)
    panel.p.locales = LocaleProvider(manager)
    panel._query = lambda _key, default="": default

    async def invalid():
        return {
            "changes": {
                "render_mode": "invalid",
                "asset_auto_download": "invalid",
                "http_timeout": "invalid",
            }
        }

    async def disable_core_command():
        return {"revision": commands["revision"], "changes": {"help": True}}

    panel._body = invalid
    try:
        panel.p.cfg.update(panel_language="en", default_language="cn")
        empty_prefs = await panel.panel_language()
        empty_settings = await panel.settings()
        empty_commands = await panel.commands_config()
        assert empty_prefs["language"] == "en" and empty_prefs["card_language"] == "zh"
        assert empty_prefs["dictionaries"] == {} and empty_commands["catalogs"] == {}
        assert set(empty_settings["field_catalog"]) == WEB_SCHEMA_FIELDS
        standalone_page = await _english_page_payload(panel, root, empty_prefs)
        panel.p.cfg = config.copy()
        await import_pack(manager, directory, "fonts-sc-enhanced")
        from unittest.mock import AsyncMock

        panel._body = AsyncMock(return_value={})
        no_download = await panel.font_download()
        assert no_download["already_installed"] and not no_download["started"]
        assert no_download["fonts"]["enhanced_state"] == "ready"
        bold = next((root / "assets/fonts-sc-enhanced").rglob("NotoSansCJKsc-Bold.otf"))
        with bold.open("r+b") as font:
            font.write(b"damaged")
        assert (await panel.resources())["fonts"]["enhanced_state"] == "repair"
        bold.unlink()
        assert (await panel.resources())["fonts"]["enhanced_state"] == "repair"
        check("完整字体包通过渲染校验，等长损坏与缺少粗体都可重新下载", True)
        panel._body = invalid
        await import_pack(manager, directory, "locale-tc")
        prefs = await panel.panel_language()
        settings = await panel.settings()
        commands = await panel.commands_config()
        vision = await panel.vision_prompts()
        for panel_lang, chat_lang in (("en", "tc"), ("tc", "en"), ("cn", "tc")):
            panel.p.cfg.update(panel_language=panel_lang, default_language=chat_lang)
            mixed = await panel.panel_language()
            assert mixed["language"] == panel_lang and mixed["card_language"] == chat_lang
        panel.p.cfg = config.copy()
        errors = await panel.settings_save()
        panel._body = disable_core_command
        stopped = await panel.commands_config_save()
        assert _Conf.saved == saved and panel.p.cfg == panel.p._config == config
        stamp = json.loads((ROOT / "tests/fixtures/de_worldstate.json").read_bytes())["Time"]
        return {
            "settings": settings,
            "commands": commands,
            "vision": vision,
            "standalone_settings": empty_settings,
            "standalone_commands": empty_commands,
            "standalone_page": standalone_page,
            "bridge_routes": await _s4_bridge_routes(),
            "regressions": await _s4_regression_receipts(root),
            "url_receipts": _community_url_receipts,
            "dictionary": prefs["dictionaries"]["tc"],
            "descriptiveOptions": WEB_DESCRIPTIVE_OPTIONS,
            "visionTasks": WEB_VISION_TASKS,
            "freshness": W.freshness(datetime.fromtimestamp(stamp, timezone.utc), run_dir=root),
            "errors": errors,
            "stopped": stopped,
        }
    finally:
        await manager.close()


def _browser_panel(panel, root):
    """Use the current package's theme, layout and localization handlers in browser fixtures."""
    if not edition.MODERN:
        return panel
    from host.skins import SkinLibrary
    from ui_modern.bundle import Console

    host = panel.p
    host.data_dir = root
    host.expedition_service = None
    host.lab_push_enabled = False
    host.renderer.lab_card_layout = edition.PROFILE["default_skin"]
    host.skin_library = SkinLibrary(host)
    result = Console(host, PLUGIN)
    result._query = lambda _key, default="": default
    result._body = lambda: asyncio.sleep(0, result={})
    return result


async def _english_page_payload(panel, root, preferences):
    from types import SimpleNamespace

    from core.damage_engine import EngineService
    from core.local_ocr import LocalRivenOCR
    from core.local_ocr_install import LocalOCRInstaller
    from core.render import ImageRenderer
    from core.vision_prompts import TASKS, VisionPromptStore

    host = panel.p
    host.context = SimpleNamespace(get_all_providers=host._vision_providers)
    host.renderer = ImageRenderer(root / "cards", asset_packs=host.asset_packs)
    panel = _browser_panel(panel, root)
    host.local_ocr = LocalRivenOCR(root, ROOT)
    host.local_ocr_installer = LocalOCRInstaller(root, ROOT)
    host.damage_engine = EngineService(root)
    host.vision_prompts = VisionPromptStore(root / "prompts.json")
    host.subs._s = [Subscription("fixture", "pc", "裂隙", windows={"start": 22, "end": 8})]
    responses = {"panel_language": preferences, "settings": await panel.settings()}
    for route in (
        "overview",
        "resources",
        "about",
        "asset_packs_status",
        "command_stats",
        "theme",
        "damage_engine_status",
        "riven_ocr_status",
        "riven_ocr_install_status",
        "vision_prompts",
        "vision_prompt_presets",
        "vision_migration_status",
    ):
        responses[route] = await getattr(panel, route)()
    catalog = responses["vision_prompts"]
    provider = catalog["providers"][0]
    try:
        for task in TASKS:
            query = {"provider_id": provider, "task": task}
            panel._query = lambda key, default="", values=query: values.get(key, default)
            responses["vision_prompts:" + task] = await panel.vision_prompts()
            for preset in responses["vision_prompt_presets"]["presets"]:
                query = {"preset_id": preset["id"], "task": task}
                panel._query = lambda key, default="", values=query: values.get(key, default)
                responses[
                    f"vision_prompt_presets:{preset['id']}:{task}"
                ] = await panel.vision_prompt_presets()
    finally:
        panel._query = lambda _key, default="": default
    route_panel = _route_panel(host.cfg.copy(), {p.pid: p for p in host._vision_providers()})
    route_panel.p.local_ocr = host.local_ocr
    responses["vision_routes"] = route_panel._test_vision_routes()
    responses["theme_preview"] = await panel.theme_preview()
    if edition.MODERN:
        await host.skin_library.manager.close()
    return responses


def _web_baseline_dom(node, payload):
    """把接口结果送进生产 HTML 的控件及本地化函数，保留绘制出来的标签。"""
    import subprocess

    source = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")

    def section(start, end):
        offset = source.index(start)
        return source[offset : source.index(end, offset)]

    javascript = "\n".join(
        (
            section("  const copy = {", "  function localeAttributes("),
            section("  function el(", "  let displayClock"),
            section(
                "  const STATUS = ",
                "\n",
            ),
            section("  function renderCommandGroups(", "  async function loadCommandSwitches("),
            section(
                "  function renderSources("
                if "  function renderSources(" in source
                else "  function renderFresh(",
                "const { renderPush, armed," if edition.MODERN else "  // —— 推送与订阅",
            ),
            section("  const OPT_LABEL = ", "  // 视觉渠道"),
            section(
                "  const curVal = ",
                "const { fieldRow, scopeSaves," if edition.MODERN else "  // 聊天平台：",
            ),
            section("  function fieldRow(", "  // 聊天平台：") if edition.MODERN else "",
            section("  const VP = ", "  // 启用 / 恢复"),
            section("  function vpRenderPick(", "  // 概览只显示存档元数据"),
        )
    )
    program = r"""
const assert = require("node:assert/strict");
const [source, payload] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
class Node {
  constructor(tag, data) { Object.assign(this, {tag, data, attrs: {}, children: []}); }
  append(child) { this.children.push(child); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(key, value) { this.attrs[key] = value; }
  addEventListener() {}
  contains() { return false; }
}
const document = {createElement: tag => new Node(tag), createTextNode: data => new Node(null, data)};
const elements = new Map(), $ = id => {
  if (!elements.has(id)) elements.set(id, new Node("fixture-root"));
  return elements.get(id);
};
const fields = payload.settings.groups.flatMap(group => group.fields);
const state = {settings: payload.settings, edits: {}, orig: Object.fromEntries(fields.map(f => [f.key, f.value]))};
const commandSwitches = {config: payload.commands};
const filterCommandGroups = () => {}, unchanged = () => false, fmtTime = value => value;
const byConfig = () => undefined, vEmpty = () => "";
function all(node, predicate) {
  return [...(predicate(node) ? [node] : []), ...node.children.flatMap(child => all(child, predicate))];
}
function one(node, predicate) {
  const matches = all(node, predicate);
  assert.equal(matches.length, 1);
  return matches[0];
}
const results = eval(source + `
function rendered(node, raw = false, productOnly = false) {
  raw ||= Object.hasOwn(node.attrs, "data-raw");
  if (raw && productOnly) return "";
  if (node.tag === null) {
    if (!raw) localeTextNode(node);
    return node.data;
  }
  return node.children.map(child => rendered(child, raw, productOnly)).join("");
}
function sample(lang) {
  locale = lang;
  dictionaries = lang === "tc" ? {tc: payload.dictionary} : {};
  const settings = {};
  for (const [key, values] of Object.entries(payload.descriptiveOptions)) {
    const field = fields.find(f => f.key === key);
    const row = fieldRow(field);
    for (const value of values) {
      const option = one(row, n => n.tag === "option" && n.value === value);
      settings[key + "." + value] = rendered(option);
    }
  }
  const saleField = fieldRow(fields.find(f => f.key === "riven_sale_sheet_url"));
  const sale = ["lab", "fh"].map(cls => rendered(one(saleField, n => n.className === cls)));
  $("commandGroups").replaceChildren();
  renderCommandGroups();
  const groups = all($("commandGroups"), n => n.tag === "h3").map(n => rendered(n));
  const commands = all($("commandGroups"), n => n.className === "fh").map(n => rendered(n));
  renderFresh(payload.freshness);
  const freshness = $("fresh").children.map(row => ({
    status: rendered(row.children[1]),
    detail: rendered(row.children[4]),
  }));
  VP.cat = payload.vision;
  VP.pid = VP.cat.providers[0] || "";
  const vision = {};
  for (const task of ["riven_json", "scan_main"]) {
    VP.task = task;
    vpRenderPick();
    for (const row of $("vpTasks").children) {
      const contract = one(row, n => n.className === "vpContract");
      vision[row.attrs["data-task"]] = rendered(contract);
    }
  }
  return {settings, sale, groups, commands, freshness, vision};
}
function standalone() {
  locale = "en";
  dictionaries = {};
  state.settings = payload.standalone_settings;
  const fields = state.settings.groups.flatMap(group => group.fields);
  state.orig = Object.fromEntries(fields.map(f => [f.key, f.value]));
  for (const field of fields) {
    const text = rendered(fieldRow(field), false, true);
    assert.doesNotMatch(text, /[\u3400-\u9fff]/, field.key + ": " + text);
  }
  for (const [key, field] of Object.entries(state.settings.field_catalog)) {
    assert.ok(message(field.label_key, {}, "en"), key);
    assert.doesNotMatch(message(field.label_key, {}, "en"), /[\u3400-\u9fff]/, key);
  }
  for (const [phase, rows] of Object.entries(payload.bridge_routes)) {
    assert.equal(Object.keys(rows).length, 55);
    for (const [name, row] of Object.entries(rows)) {
      if (phase === "ok") assert.deepEqual(row, {status: "ok", route: name});
      else if (phase === "empty") assert.deepEqual(row, {});
      else {
        assert.equal(row.status, "error", name);
        assert.equal(row.code, phase === "exception" ? "panel.request_failed" : "panel.closed");
        assert.doesNotMatch(panelReply(row).message, /[\u3400-\u9fff]/, name);
        assert.ok(receiptText(row), name);
        if (phase === "exception") assert.equal(row.diagnostic, "RuntimeError");
      }
    }
  }
  for (const row of payload.errors.errors) assert.doesNotMatch(receiptText(row), /[\u3400-\u9fff]/);
  for (const state of ["not_installed", "snapshot_invalid", "coverage"]) {
    const notice = message("font_state." + state);
    assert.ok(notice);
    assert.doesNotMatch(notice, /[\u3400-\u9fff]/);
    assert.match(message("font_state." + state, {}, "zh"), /繁体/);
  }
  commandSwitches.config = payload.standalone_commands;
  $("commandGroups").replaceChildren();
  renderCommandGroups();
  assert.doesNotMatch(rendered($("commandGroups"), false, true), /[\u3400-\u9fff]/, "commands");
  return {fields: Object.keys(state.settings.field_catalog).length, routes: Object.keys(payload.bridge_routes.ok).length};
}
({en: sample("en"), tc: sample("tc"), zh: sample("zh"), standalone: standalone()});
`);
console.log(JSON.stringify(results));
"""
    proc = subprocess.run(
        [node, "-e", program],
        input=json.dumps([javascript, payload], ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=15,
        check=True,
    )
    return json.loads(proc.stdout)


def _english_page_dom(node, payload):
    """以无外部字典的宿主回执运行完整生产脚本，扫描实际生成的节点。"""
    import subprocess
    from html.parser import HTMLParser

    class BodyParser(HTMLParser):
        void = set("area base br col embed hr img input link meta param source track wbr".split())

        def __init__(self):
            super().__init__()
            self.body = ["body", {}, []]
            self.stack = []

        def handle_starttag(self, tag, attrs):
            if tag == "body":
                self.stack.append(self.body)
            elif self.stack:
                item = [tag, dict(attrs), []]
                self.stack[-1][2].append(item)
                if tag not in self.void:
                    self.stack.append(item)

        def handle_endtag(self, tag):
            if self.stack and tag not in self.void:
                assert self.stack.pop()[0] == tag, tag

        def handle_data(self, data):
            if self.stack and self.stack[-1][0] != "script":
                self.stack[-1][2].append(data)

    source = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")
    parser = BodyParser()
    parser.feed(source)
    assert not parser.stack
    script = source.split('<script type="module">', 1)[1].split("</script>", 1)[0]
    if edition.MODERN:
        # 仅给 Node 进程内的探针暴露闭包引用。实装 HTML 和无痕浏览器不注入这些钩子。
        for boundary, access in (
            ("  const CONN_SKIP =", "renderConn"),
            (
                "  return { fieldRow, scopeSaves",
                "renderSettings, fieldRejectionText, showAll: () => {showAllPlat=true;}",
            ),
            ("  return { OCR, ocrRevoke", "ocrAdopt, renderOcr, ocrCheckFeedback"),
            ("  return { stopEnginePoll, engineStatus", "engineInstallFeedback"),
        ):
            assert script.count(boundary) == 1, boundary
            script = script.replace(
                boundary, "  Object.assign(globalThis, {" + access + "});\n" + boundary
            )
    program = r"""
const assert = require("node:assert/strict");
const [body, source, replies] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
replies.skin_list = {revision: 1, active: "orokin", rows: [
  {id:"orokin", bundled:true, available:true},
  {id:"atlas", bundled:false, available:false, size:1024, version:"1.0.0"}
]};
const attrPattern = /\[([\w-]+)(?:="?([^"\]]*)"?)?\]/g;
const noop = () => {};
const selectorCache = new Map();
function compileTerm(term) {
  const attrs = [...term.matchAll(attrPattern)].map(([, key, value]) => [key, value]);
  const name = term.replace(attrPattern, "");
  assert.match(name, /^(?:[\w-]+)?(?:[.#:][\w-]+)*$/, term);
  const tag = name.match(/^[\w-]+/)?.[0] || "";
  const checks = [...name.matchAll(/([.#:])([\w-]+)/g)].map(([, type, value]) => {
    if (type === ":") assert(["checked", "last-child", "first-child", "invalid"].includes(value), term);
    return [type, value];
  });
  return {tag, attrs, checks};
}
function compileSelector(selector) {
  let compiled = selectorCache.get(selector);
  if (compiled) return compiled;
  compiled = selector.split(",").map(part =>
    part.replace(/>/g," > ").trim().split(/\s+/).map(tok => (tok === ">" ? ">" : compileTerm(tok)))
  );
  selectorCache.set(selector, compiled);
  return compiled;
}
function matchTerm(node, term) {
  if (!node?.tag) return false;
  if (term.tag && term.tag !== node.tag) return false;
  for (const [key, value] of term.attrs) {
    const actual = node.getAttribute(key);
    if (actual === null || (value !== undefined && value !== actual)) return false;
  }
  for (const [type, value] of term.checks) {
    if (type === ".") {
      if (!node.classList.contains(value)) return false;
    } else if (type === "#") {
      if (node.id !== value) return false;
    } else if (value === "last-child") {
      if (node.parentElement?.lastElementChild !== node) return false;
    } else if (value === "first-child") {
      if (node.parentElement?.firstElementChild !== node) return false;
    } else if (value === "checked") {
      if (!node.checked) return false;
    } else {
      return false;
    }
  }
  return true;
}
function matchChain(node, parts, index) {
  if (!matchTerm(node, parts[index])) return false;
  if (!index) return true;
  if (parts[index - 1] === ">") return matchChain(node.parentElement, parts, index - 2);
  for (let parent = node.parentElement; parent; parent = parent.parentElement) {
    if (matchChain(parent, parts, index - 1)) return true;
  }
  return false;
}
function matchCompiled(node, compiled) {
  for (const parts of compiled) if (matchChain(node, parts, parts.length - 1)) return true;
  return false;
}
class Node {
  static ELEMENT_NODE = 1;
  static TEXT_NODE = 3;
  constructor(tag, attrs = {}, data = "") {
    const style = {setProperty(name,value){this[name]=String(value);},removeProperty(name){delete this[name];}};
    Object.assign(this, {tag, attrs: {}, data, childNodes: [], parentElement: null, dataset: {}, style});
    this.nodeType = tag ? Node.ELEMENT_NODE : Node.TEXT_NODE;
    for (const [key, value] of Object.entries(attrs)) this.setAttribute(key, value ?? "");
    this.value = this.getAttribute("value") ?? "";
    this.checked = this.getAttribute("checked") !== null;
    this.style.display = this.getAttribute("style")?.match(/(?:^|;)\s*display:\s*([^;]+)/)?.[1];
  }
  get id() { return this.getAttribute("id") || ""; }
  get className() { return this.getAttribute("class") || ""; }
  set className(value) { this.setAttribute("class", value); }
  get classList() {
    const names = () => new Set(this.className.split(/\s+/).filter(Boolean));
    const change = (items, enabled) => {
      const current = names();
      for (const name of items) enabled ? current.add(name) : current.delete(name);
      this.className = [...current].join(" ");
    };
    return {contains: name => names().has(name), add: (...items) => change(items, true),
      remove: (...items) => change(items, false),
      toggle: (name, enabled = !names().has(name)) => change([name], enabled)};
  }
  get hidden() { return this.getAttribute("hidden") !== null; }
  set hidden(value) { value ? this.setAttribute("hidden", "") : this.removeAttribute("hidden"); }
  get open() { return this.getAttribute("open") !== null; }
  set open(value) { value ? this.setAttribute("open", "") : this.removeAttribute("open"); }
  get options() {return this.querySelectorAll("option");}
  get selectedOptions() {return this.options.filter(n=>n.selected || n.value===this.value);}
  get tagName() {return this.tag?.toUpperCase();}
  get firstElementChild() {return this.children[0] ?? null;}
  get lastElementChild() {return this.children.at(-1) ?? null;}
  get childElementCount() {return this.children.length;}
  prepend(...items) {this.replaceChildren(...items,...this.childNodes);}
  toggleAttribute(key, force = !this.hasAttribute(key)) {
    if (force) this.setAttribute(key,"");
    else this.removeAttribute(key);
    return !!force;
  }
  getBoundingClientRect() {return {x:0,y:0,top:0,left:0,width:0,height:0,bottom:0,right:0};}
  get children() { return this.childNodes.filter(node => node.tag); }
  get firstChild() { return this.childNodes[0] ?? null; }
  get textContent() { return this.tag ? this.childNodes.map(n => n.textContent).join("") : this.data; }
  set textContent(value) { this.replaceChildren(String(value)); }
  get isConnected() { return this === document.documentElement || !!this.parentElement?.isConnected; }
  getAttribute(key) { return this.attrs[key] ?? null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key.startsWith("data-")) {
      this.dataset[key.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())] = String(value);
    }
  }
  append(...items) {
    for (const item of items) {
      const node = item instanceof Node ? item : document.createTextNode(String(item));
      node.remove();
      node.parentElement = this;
      this.childNodes.push(node);
    }
  }
  replaceChildren(...items) {
    for (const child of this.childNodes) child.parentElement = null;
    this.childNodes = [];
    this.append(...items);
  }
  replaceWith(node) {
    const parent = this.parentElement, index = parent.childNodes.indexOf(this);
    node.remove();
    parent.childNodes[index] = node;
    node.parentElement = parent;
    this.parentElement = null;
  }
  remove() {
    if (!this.parentElement) return;
    this.parentElement.childNodes.splice(this.parentElement.childNodes.indexOf(this), 1);
    this.parentElement = null;
  }
  matches(selector) {
    return matchCompiled(this, compileSelector(selector));
  }
  closest(selector) {
    const compiled = compileSelector(selector);
    for (let current = this; current; current = current.parentElement) {
      if (matchCompiled(current, compiled)) return current;
    }
    return null;
  }
  querySelectorAll(selector) {
    const compiled = compileSelector(selector), out = [];
    const walk = root => {
      for (const node of root.childNodes) {
        if (!node.tag) continue;
        if (matchCompiled(node, compiled)) out.push(node);
        walk(node);
      }
    };
    walk(this);
    return out;
  }
  querySelector(selector) {
    const compiled = compileSelector(selector);
    const walk = root => {
      for (const node of root.childNodes) {
        if (!node.tag) continue;
        if (matchCompiled(node, compiled)) return node;
        const hit = walk(node);
        if (hit) return hit;
      }
      return null;
    };
    return walk(this);
  }
  contains(node) {
    for (let current = node; current; current = current.parentElement) if (this === current) return true;
    return false;
  }
  focus() { document.activeElement = this; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  dispatchEvent(event) { this["on" + event.type]?.call(this, event); return !event.defaultPrevented; }
  addEventListener(event, fn) { this["on" + event] = fn; }
}
const html = new Node("html");
const document = {
  documentElement: html, visibilityState: "visible", activeElement: null,
  createElement: tag => new Node(tag), createElementNS: (ns,tag) => new Node(tag), createTextNode: data => new Node(null, {}, data),
  getElementById: id => html.querySelector("#" + id),
  querySelector: selector => html.querySelector(selector), querySelectorAll: selector => html.querySelectorAll(selector),
  addEventListener: noop,
};
function build(item) {
  if (typeof item === "string") return document.createTextNode(item);
  const [tag, attrs, children] = item;
  const node = new Node(tag, attrs);
  node.append(...children.map(build));
  if (tag === "select") node.value = (node.options.find(o => o.hasAttribute("selected")) ?? node.options[0])?.value ?? "";
  return node;
}
html.append(build(body));
globalThis.Option = class extends Node {
  constructor(label, value, active, selected) {
    super("option");
    this.textContent = label; this.value = value ?? label;
    this.defaultSelected = !!active; this.selected = !!selected;
  }
};
document.body = html.firstElementChild;
const missed = new Set();
const reply = (name, query = {}) => {
  const key = name === "vision_prompts" && query.task ? name + ":" + query.task
    : name === "vision_prompt_presets" && query.preset_id ? [name, query.preset_id, query.task].join(":")
    : name === "conntest" ? query.target : name;
  if (!Object.hasOwn(replies, key)) {
    missed.add(key);
    throw new Error("Missing fixture for " + key);
  }
  return structuredClone(replies[key]);
};
const location = {hash: "#/overview"};
const window = {
  AstrBotPluginPage: {ready() { throw new Error("旧桥不应被选中"); }, apiGet: noop, apiPost: noop},
  AstrBotPluginView: {ready: async () => {}, apiGet: async (...args) => reply(...args),
    apiPost: async (...args) => reply(...args)},
  addEventListener: noop,
};
Object.assign(globalThis, {window, document, Node, location, CSS: {escape: String},
  MutationObserver: class { observe() {} }, Image: class { async decode() {} }});
globalThis.requestAnimationFrame = window.requestAnimationFrame = fn => setImmediate(()=>fn(performance.now()));
globalThis.cancelAnimationFrame = window.cancelAnimationFrame = clearImmediate;
Object.assign(globalThis, {innerWidth:1024, innerHeight:768, addEventListener:noop, removeEventListener:noop});
globalThis.matchMedia = window.matchMedia = () => ({matches:true, addEventListener:noop});
const timer = globalThis.setTimeout;
globalThis.setInterval = () => 0;
globalThis.setTimeout = (fn, ms) => ms === 0 ? timer(fn, 0) : 0;
async function settle() {
  await new Promise(resolve => timer(resolve, 15));
}
const leaks = new Set();
const nativeNames = new Map([...replies.panel_language.available_locales, ...replies.panel_language.installable_locales]
  .map(item => [item.id, item.native_name]));
function scan(node, cardLanguage, path = "") {
  if (node.tag) {
    if (node.hidden || node.style.display === "none" || node.id !== "panelLocale" && node.hasAttribute("data-raw")
      || node.matches("script, style, template") || node.tag === "dialog" && !node.open
      || node.matches("[data-view], .savebar") && !node.matches(".on")) return;
    path += "/" + (node.id ? "#" + node.id : node.tag);
    for (const name of ["title", "placeholder", "aria-label", "alt", "label"]) {
      audit(node.getAttribute(name), path + "@" + name);
    }
    audit(node.dataset.label, path + "@data-label");
    if (node.matches('textarea, input[type=text], input[type=url], input[type=search]')) {
      audit(node.value, path + ".value");
    }
    if ((cardLanguage === "zh" || cardLanguage === "tc") && node.id === "pvText") return;
    for (const child of node.childNodes) scan(child, cardLanguage, path);
  } else {
    const parent = node.parentElement, value = node.data.trim();
    const native = parent.matches("#panelLocale option[data-locale-id]")
      ? nativeNames.get(parent.dataset.localeId) : undefined;
    audit(native ? value.replace(native, "") : value, path);
  }
}
function audit(value, label) {
  if (value && /\p{Script=Han}/u.test(value)) leaks.add(label + ": " + value);
}
const probe = `
  assert.equal(document.documentElement.lang, "en");
  assert.equal(locale, "en");
  assert.deepEqual(dictionaries, {});
  const views = document.querySelectorAll("[data-view]").map(section => section.dataset.view);
  assert.deepEqual(views.slice().sort(), VIEWS.slice().sort());
  const expected = {
    overview: ["todo"], push: ["subs"], stats: ["statsStatus"], commands: ["commandGroups"],
    settings: ["settingsForm"], engine: ["engineFields", "engineInstallState", "vScanPresets"],
    vision: ["vpTasks", "vOcr", "vMigBody", "visionSaved"], appearance: ["presets", "slotsBase", "fontLib", "pvInfo"],
    data: ["fresh", "reg"], maint: ["deps"], about: ["aboutInfo", "aboutData", "aboutSources"],
  };
  function capture() {
    // 模拟生产 MutationObserver 对异步生成节点执行的本地化，并展开所有可展开设置。
    const shell = document.querySelector(".shell");
    localize(shell);
    labelize();
    for (const detail of shell.querySelectorAll("details")) detail.open = true;
    audit(document.title, "document.title");
    scan(shell, typeof preferredCardLanguage === "function" ? preferredCardLanguage() : panelPreference.card_language);
  }
  for (const view of views) {
    location.hash = "#/" + view;
    route();
    if (view === "vision") setAdv(true);
    await settle();
    assert.equal(curView, view);
    assert.equal($("err").hidden, true, view + ": " + $("err").textContent);
    for (const id of expected[view]) assert.ok($(id)?.textContent.trim(), view + " #" + id + " " + ($("themeReadError")?.textContent || ""));
    if (view === "vision") assert.ok(!$("ocrManual").open);
    if (view === "appearance" && $("skinCenter")) {
      assert.equal($("skinTitle").textContent,"Card skins");
      assert.equal($("skinCurrent").textContent,"Orokin");
      assert.match($("skinOptions").textContent,/Import required/);
    }
    capture();
    if (view === "settings") {
      if ($("opsHeader")) showAll(); else showAllPlat = true;
      renderSettings();
      capture();
    } else if (view === "vision") {
      vpPick(VP.pid, "scan_main");
      await settle();
      assert.equal(VP.view?.task, "scan_main");
      assert.equal($("vpTasks").children.length, 6);
      capture();
    }
  }
  const keys = new Set(document.querySelectorAll(".field[data-key]").map(row => row.dataset.key));
  // 紫卡读取模式由识图页的四张模式卡操作。
  assert.equal(document.querySelectorAll("#vMode [data-mode]").length, 4);
  keys.add("riven_single_ocr");
  keys.add("riven_local_cloud_fallback");
  const visible = replies.settings.groups.flatMap(group => group.fields.map(field => field.key))
    .filter(key => key !== "damage_engine_mode");
  assert.deepEqual(keys, new Set(visible));
  assert.equal($("fresh").children.length, replies.overview.freshness.length);
  assert.equal($("commandGroups").children.length, replies.commands_config.groups.length);
  assert.ok(!$("pvImg").hidden && $("pvImg").src.startsWith("data:image/png;base64,"));
  assert.deepEqual([...missed], []);
  assert.equal(leaks.size, 0, [...leaks].join("\\n"));

  const {regressions: fix, url_receipts: urls} = replies;
  const expectedCopy = {
    en: [/No multimodal channel/, /Check failed.*interpreter path must be absolute/, /result was not saved/,
      /Unsaved: cloud mode set to Single model/, /local OCR priority/,
      /incompatible version/, /contains no data/, /root type differs/, /moving it aside/,
      /valid HTTP/, /public addresses/],
    zh: [/没有可用的多模态渠道/, /检查没通过：解释器必须是绝对路径/, /不能据此启用/,
      /未保存：云端方式改为「单模型」/, /本地 OCR 优先/,
      /运行包探针的版本不符/, /内容为空/, /顶层类型与随包种子不同/, /移走该副本/,
      /有效的 HTTP/, /内网/],
    tc: [/沒有可用的多模態通道/, /檢查未通過：直譯器必須使用絕對路徑/, /啟用前請檢查/,
      /尚未儲存：雲端模式已改為「單一模型」/, /本機 OCR 優先/,
      /探測版本不符/, /內容為空/, /頂層型別與隨附資料不同/, /確認副本來源後再移走/,
      /有效的 HTTP/, /內網/],
  };
  location.hash = "#/vision"; route(); await settle();
  replies.riven_ocr_save = fix.ocr.python_absolute_path;
  OCR.form = {engine: "rapidocr", python: "relative/bin/python", model_dir: "/models"};
  renderOcrBar();
  assert.ok(!$("ocrBtn-save").hasAttribute("disabled"));
  await $("ocrBtn-save").onclick();
  assert.equal(OCR.check.check_ok, false);
  state.vr = {d: fix.routes};
  rmSet(true);
  renderRivenMode();
  const conn = el("div");
  renderConn(conn, fix.vision);
  const empty = ledgerDetail(fix.ledger.empty_content);
  const mismatch = ledgerDetail(fix.ledger.root_type_mismatch);
  const engine = engineInstallFeedback(fix.engine);
  const nodes = [conn, $("ocrMsg"), $("ocrMsg"), $("vModeDraft"), $("vModeDraft"),
    engine, empty, mismatch, empty];
  for (const lang of ["en", "zh", "tc"]) {
    locale = lang;
    dictionaries = lang === "tc" ? {tc: replies.reviewed} : {};
    const feedback = nodes.map(node => { localize(node); return node.textContent; });
    for (const key of ["missing_scheme", "private_dns"]) feedback.push(fieldRejectionText(urls[key].errors[0]));
    for (const [i, value] of feedback.entries()) {
      assert.match(value, expectedCopy[lang][i], lang + " receipt " + i + ": " + value);
      if (lang === "en") assert.doesNotMatch(value, /\\p{Script=Han}/u);
    }
    const passed = el("div", {}, ...ocrCheckFeedback(fix.ocr.passed));
    localize(passed);
    assert.match(passed.textContent, {en: /Check passed/, zh: /检查通过/, tc: /檢查通過/}[lang]);
    assert.doesNotMatch(passed.textContent, /not saved|不能据此启用|啟用前請檢查/);
    for (const [key, result] of Object.entries(fix.ocr)) {
      if (key === "passed") continue;
      const rejected = el("div", {}, ...ocrCheckFeedback(result));
      localize(rejected);
      if (lang === "en") {
        assert.doesNotMatch(rejected.textContent, /\\p{Script=Han}/u);
        assert.match(rejected.textContent, {python_absolute_path: /interpreter path must be absolute/,
          python_unavailable: /interpreter is missing/, model_dir_absolute_path: /model directory path must be absolute/,
          model_in_source: /outside the plugin source directory/, invalid_engine: /requires rapidocr/}[key]);
      }
    }
  }

  locale = "en"; dictionaries = {};
  location.hash = "#/settings"; route(); await settle();
  const key = "community_data_url", input = () => document.querySelector('[aria-labelledby="setting-label-' + key + '"]');
  const baseGet = hostBridge.apiGet, basePost = hostBridge.apiPost;
  const enter = value => { input().value = value; input().oninput({target: input()}); };
  const postCases = new Map([["HTTPS://mirror.example/data/", urls.upper],
    ["mirror.example/data", urls.missing_scheme], ["", urls.clear]]);
  hostBridge.apiGet = async (name, ...args) => {
    if (name === "settings") throw new Error("fixture read-back failed");
    return baseGet(name, ...args);
  };
  let editDuringSave;
  hostBridge.apiPost = async (name, body) => {
    if (name !== "settings_save") return basePost(name, body);
    assert.deepEqual(Object.keys(body.changes), [key]);
    const receipt = postCases.get(body.changes[key]);
    assert.ok(receipt);
    if (editDuringSave) enter(editDuringSave);
    return receipt;
  };
  enter("HTTPS://mirror.example/data/");
  await saveScope("settings", $("saveResult"));
  const base = "https://mirror.example/data";
  assert.equal(state.orig[key], base);
  assert.equal(input().value, base);
  assert.ok(!Object.hasOwn(state.edits, key));
  enter("mirror.example/data");
  await saveScope("settings", $("saveResult"));
  assert.equal(state.orig[key], base);
  assert.equal(state.edits[key], "mirror.example/data");
  assert.equal(input().value, "mirror.example/data");
  assert.match(document.querySelector('[data-key="' + key + '"] .ferr').textContent, /valid HTTP/);
  enter("HTTPS://mirror.example/data/");
  editDuringSave = "https://pending.example/draft";
  await saveScope("settings", $("saveResult"));
  assert.equal(state.orig[key], base);
  assert.equal(state.edits[key], editDuringSave);
  assert.equal(input().value, editDuringSave);
  editDuringSave = null;
  enter("");
  await saveScope("settings", $("saveResult"));
  assert.equal(state.orig[key], "");
  assert.equal(input().value, "");
  assert.ok(!Object.hasOwn(state.edits, key));
  async function testThemeDiscardDuringRelease() {
    location.hash = "#/appearance"; route(); await settle();
    TH.cur.bg_dim = 0.45;
    TH.cur.image_drafts = {bg: "old-draft"};
    let finish;
    hostBridge.apiPost = (name, body) => {
      if (name !== "theme_draft_release") return basePost(name, body);
      assert.deepEqual(body.tokens, ["old-draft"]);
      return new Promise(resolve => { finish = resolve; });
    };
    const discarding = $("themeDiscard").onclick();
    $("bgDim").value = "0.42"; $("bgDim").oninput();
    finish({released: true});
    await discarding;
    assert.deepEqual(TH.cur.image_drafts, {});
    assert.equal(TH.cur.bg_dim, 0.42);
    assert.ok(thDirty());
    hostBridge.apiPost = basePost;
  }
  async function testOcrDraftAcrossRefresh() {
    location.hash = "#/vision"; route(); await settle();
    const installStatus = OI.st;
    OI.st = {...installStatus, state:"idle", supported:false};
    renderOcrInst();
    for (const [lang, manual] of [["zh","「高级」"], ["tc","「進階」"], ["en","Advanced"]]) {
      locale=lang; dictionaries=lang==="tc"?{tc:replies.reviewed}:{};
      localize($("ocrInst"));
      const text=$("ocrInst").textContent;
      for (const part of ["Linux x86_64","Windows x86_64","CPython 3.12",manual]) {
        assert.equal(text.split(part).length,2,text);
      }
      assert.ok($("ocrBtn-install").hasAttribute("disabled"));
      assert.ok(!$("ocrBtn-instRefresh").hasAttribute("disabled"));
    }
    OI.st = installStatus;
    assert.ok($("ocrManual").contains($("ocr-python")) && $("ocrManual").contains($("ocrBtn-save")));
    const base = {...replies.riven_ocr_status, engine: "rapidocr", python: "runtime-a", model_dir: "models-a",
      enabled: false, check_ok: null, revision: 30};
    OCR.dirty = false; ocrAdopt(base); renderOcr();
    const edit = value => $("ocr-python").oninput({target: {value}});
    edit("local-runtime");
    ocrAdopt({...base, revision: 31, model_dir: "models-b"}); renderOcr();
    assert.equal(OCR.form.model_dir, "models-b");
    assert.equal(OCR.form.python, "local-runtime");
    assert.ok(OCR.dirty);
    ocrAdopt({...base, revision: 32, python: "runtime-b", model_dir: "models-b"}); renderOcr();
    assert.equal(OCR.form.python, "local-runtime");
    assert.match($("ocrMsg").textContent, /runtime-b/);
    edit("runtime-b");
    assert.equal(OCR.dirty, false);
    const previous = replies.riven_ocr_status;
    const ready = {...base, revision:33, models_found:true, check_ok:true, installed_ready:true};
    replies.riven_ocr_status=ready; ocrAdopt(ready); renderOcr();
    const calls=[];
    hostBridge.apiPost=async (name,body)=>{
      if(name!=="riven_ocr_enable") return basePost(name,body);
      calls.push(body);
      return replies.riven_ocr_status={...ready, enabled:body.enabled, revision:body.revision+1};
    };
    try {
      for (const [lang,expected] of [
        ["zh",["已部署（校验通过）","重新部署","保存并检查","启用本地紫卡 OCR"]],
        ["tc",["已部署（驗證通過）","重新部署","儲存並檢查","啟用本機裂罅 OCR"]],
        ["en",["Deployed and verified","Redeploy","Save and check","Enable local Riven OCR"]]
      ]) {
        locale=lang; dictionaries=lang==="tc"?{tc:replies.reviewed}:{};
        localize($("vOcr"));
        assert.deepEqual(["install","reinstall","save","enable"].map(key=>$("ocrBtn-"+key).textContent),expected);
      }
      assert.ok($("ocrBtn-install").hasAttribute("disabled"));
      assert.ok(!$("ocrBtn-enable").hasAttribute("disabled"));
      await $("ocrBtn-enable").onclick();
      assert.ok($("ocrTry") && !$("ocrBtn-disable").hasAttribute("disabled"));
      await $("ocrBtn-disable").onclick();
      assert.deepEqual(calls,[{enabled:true,revision:33},{enabled:false,revision:34}]);
      assert.ok(!$("ocrTry"));
    } finally {
      replies.riven_ocr_status=previous;
      hostBridge.apiPost=basePost;
    }
  }
  async function testFontPollLifecycle() {
    location.hash = "#/appearance"; route(); await settle();
    const baseGet = hostBridge.apiGet, timers = new Map();
    const original = [setTimeout, clearTimeout, setInterval, clearInterval];
    let seq = 0, calls = 0, finish;
    globalThis.setTimeout = globalThis.setInterval = (fn, ms) => {
      if (fn === pollRes) timers.set(++seq, fn);
      return seq;
    };
    globalThis.clearTimeout = globalThis.clearInterval = id => timers.delete(id);
    hostBridge.apiGet = (name, args) => {
      if (name !== "resources") return baseGet(name, args);
      ++calls;
      return new Promise((resolve, reject) => { finish = {resolve, reject}; });
    };
    const snapshot = structuredClone(state.res);
    snapshot.fonts.job = {state: "running", file: "fixture.ttf", total: 5, got: 1};
    const tick = () => {
      assert.equal(timers.size, 1);
      const [id, fn] = [...timers][0];
      timers.delete(id);
      return fn();
    };
    try {
      renderFonts(snapshot.fonts);
      const pending = tick();
      const duplicate = pollRes();
      assert.equal(calls, 1);
      location.hash = "#/data"; route();
      finish.resolve(snapshot); await Promise.all([pending, duplicate]);
      assert.equal(timers.size, 0);
      location.hash = "#/appearance"; route();
      const failed = tick();
      finish.reject(new Error("fixture")); await failed;
      assert.equal(timers.size, 1);
      const retry = tick();
      snapshot.fonts.job = {state: "done", file: "fixture.ttf"};
      finish.resolve(snapshot); await retry;
      assert.equal(timers.size, 0);
      assert.equal($("fontDl").disabled, false);
      for (const [condition,disabled,labels] of [
        ["absent",false,["下载完整字库","Download full fonts","下載完整字庫"]],
        ["ready",true,["已安装完整字库","Full fonts installed","已安裝完整字庫"]],
        ["repair",false,["修复 / 更新完整字库","Repair / update full fonts","修復 / 更新完整字庫"]],
      ]) {
        renderFonts({...snapshot.fonts, enhanced_state: condition});
        assert.equal($("fontDl").disabled, disabled);
        for (const [i,lang] of ["zh","en","tc"].entries()) {
          locale=lang; dictionaries=lang==="tc"?{tc:replies.reviewed}:{};
          localize($("fontDl")); assert.equal($("fontDl").textContent,labels[i]);
        }
      }

    } finally {
      locale = "en"; dictionaries = {};
      hostBridge.apiGet = baseGet;
      [globalThis.setTimeout, globalThis.clearTimeout, globalThis.setInterval, globalThis.clearInterval] = original;
    }
  }
  async function testFailedFontUploadKeepsSelection() {
    const file = {name: "fixture.ttf", size: 99};
    const original = hostBridge.upload;
    hostBridge.upload = async () => ({status:"error", code:"fonts.file_too_small"});
    $("fontFile").files = [file]; $("fontFile").value = file.name;
    try {
      await $("fontUpload").onclick({currentTarget: $("fontUpload")});
      assert.equal($("fontFile").value, file.name);
      assert.ok($("r-upload").classList.contains("s-stale"));
    } finally { hostBridge.upload = original; }
  }
  await testOcrDraftAcrossRefresh();
  await testThemeDiscardDuringRelease();
  await testFontPollLifecycle();
  await testFailedFontUploadKeepsSelection();
  {
    const root = document.createElement("div");
    const first = document.createElement("section");
    first.setAttribute("id", "dup");
    first.classList.add("box");
    first.setAttribute("data-k", "a");
    const child = document.createElement("span");
    child.classList.add("leaf");
    first.append(child);
    const second = document.createElement("section");
    second.setAttribute("id", "dup");
    second.classList.add("box");
    second.setAttribute("data-k", "b");
    const input = document.createElement("input");
    input.checked = true;
    second.append(input);
    root.append(first, second);
    for (const sel of [
      "#dup",
      "section.box",
      "section > span.leaf",
      'section[data-k="b"] input:checked',
      '.missing, [data-k="b"]',
      ".nope",
    ]) {
      assert.strictEqual(root.querySelector(sel), root.querySelectorAll(sel)[0] ?? null, sel);
    }
    first.remove();
    assert.strictEqual(root.querySelector("#dup"), second);
    assert.throws(() => root.querySelector("div:unknown-pseudo"));
  }
  assert.deepEqual([...missed], []);
  console.log("panel-dom-complete");
`;
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
new AsyncFunction("assert", "audit", "scan", "settle", "missed", "leaks", "replies", source + probe)(
  assert, audit, scan, settle, missed, leaks, replies
).catch(error => { console.error(error); process.exitCode = 1; });
"""
    replies = {
        **payload["standalone_page"],
        "commands_config": payload["standalone_commands"],
        "regressions": payload["regressions"],
        "url_receipts": payload["url_receipts"],
        "reviewed": payload["dictionary"],
    }

    def _decode_tail(raw):
        if raw is None:
            return ""
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        return text[-2000:]

    try:
        proc = subprocess.run(
            [node, "-e", program],
            input=json.dumps([parser.body, script, replies], ensure_ascii=False),
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        print(
            "[S4 DOM timeout diagnostic]",
            f"timeout={exc.timeout}s",
            f"stdout_tail={_decode_tail(exc.stdout)!r}",
            f"stderr_tail={_decode_tail(exc.stderr)!r}",
            file=sys.stderr,
        )
        raise
    check(
        "S4 英文无外部语言包：页面文案与异步控件回执",
        proc.returncode == 0 and "panel-dom-complete" in proc.stdout,
        proc.stderr,
    )
    neg_fail = subprocess.run(
        [node, "-e", 'process.exitCode = 1; console.error("intentional-fail");'],
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )
    check(
        "S4 探针负例：故意失败退出非零且不含完成标记",
        neg_fail.returncode != 0 and "panel-dom-complete" not in neg_fail.stdout,
        neg_fail.stdout + neg_fail.stderr,
    )
    timer_timed_out = False
    try:
        subprocess.run(
            [node, "-e", 'console.log("panel-dom-complete"); setInterval(() => {}, 1000);'],
            text=True,
            capture_output=True,
            timeout=0.3,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        timer_timed_out = "panel-dom-complete" in _decode_tail(exc.stdout)
    check("S4 探针负例：未清理活跃定时器按预期超时而非伪造通过", timer_timed_out)


def _web_baseline_observations(payload, rendered):
    en, tc = rendered["en"], rendered["tc"]

    def translated(value, english, meaning):
        return bool(
            isinstance(value, str)
            and value.strip() != english.strip()
            and re.search(r"[\u3400-\u9fff]", value)
            and not WEB_SC_FALLBACK.search(value)
            and re.search(meaning, value.strip(), re.IGNORECASE)
        )

    def copy_issues(values, english, meanings):
        if values.keys() != english.keys() or values.keys() != meanings.keys():
            return sorted((values.keys() ^ meanings.keys()) | (english.keys() ^ meanings.keys()))
        normalized = [" ".join(value.casefold().split()) for value in values.values()]
        return [
            key
            for key, value in values.items()
            if not translated(value, english[key], meanings[key])
            or normalized.count(" ".join(value.casefold().split())) != 1
        ]

    def setting_labels(sample):
        return {
            key: value.removesuffix(f" ({key.rsplit('.', 1)[-1]})")
            for key, value in sample["settings"].items()
        }

    def list_issues(section, keys, meanings):
        if len(tc[section]) != len(en[section]) or len(tc[section]) != len(keys):
            return ["項數不符"]
        return copy_issues(dict(zip(keys, tc[section])), dict(zip(keys, en[section])), meanings)

    settings = copy_issues(setting_labels(tc), setting_labels(en), WEB_TC_SETTING_MEANINGS)
    command_groups = payload["commands"]["groups"]
    groups = list_issues(
        "groups", [row["name_en"] for row in command_groups], WEB_TC_GROUP_MEANINGS
    )
    commands = list_issues(
        "commands",
        [command["key"] for row in command_groups for command in row["commands"]],
        WEB_TC_COMMAND_MEANINGS,
    )
    fresh_rows = payload["freshness"]
    assert (
        len(tc["freshness"])
        == len(en["freshness"])
        == len(fresh_rows)
        == len(WEB_TC_FRESHNESS_MEANINGS)
    )
    freshness = [
        source["item"]
        for source, row, english in zip(fresh_rows, tc["freshness"], en["freshness"], strict=True)
        if not translated(
            row["status"], english["status"], WEB_TC_FRESHNESS_STATUS[source["status"]]
        )
        or not translated(
            row["detail"], english["detail"], WEB_TC_FRESHNESS_MEANINGS[source["item"]]
        )
    ]
    # 信條、終幕共用效價窗口說明，其他業務列的說明須能互相區分。
    detail_meanings = {}
    for source, row in zip(fresh_rows, tc["freshness"], strict=True):
        detail = " ".join(row["detail"].split())
        detail_meanings.setdefault(detail, set()).add(WEB_TC_FRESHNESS_MEANINGS[source["item"]])
        if len(detail_meanings[detail]) > 1:
            freshness.append(source["item"])
    sale = list_issues("sale", list(WEB_TC_SALE_MEANINGS), WEB_TC_SALE_MEANINGS)
    tc_format_label = re.compile(r"^輸出格式[：:]\s*")
    vision = copy_issues(
        {task: tc_format_label.sub("", value) for task, value in tc["vision"].items()},
        {task: value.removeprefix("Output format: ") for task, value in en["vision"].items()},
        WEB_TC_VISION_MEANINGS,
    )
    vision.extend(task for task, value in tc["vision"].items() if not tc_format_label.match(value))
    errors, stopped = payload["errors"], payload["stopped"]

    fields = errors.get("errors")
    fields = fields if isinstance(fields, list) else []
    coded = {
        row["field"]: row["code"]
        for row in fields
        if isinstance(row, dict)
        and isinstance(row.get("field"), str)
        and isinstance(row.get("code"), str)
        and isinstance(row.get("params"), dict)
    }
    code = stopped.get("code")
    params = stopped.get("params")
    disabled_command = code in WEB_PROTECTED_COMMAND_CODES and (
        stopped.get("command") == "help"
        or (isinstance(params, dict) and params.get("command") == "help")
    )
    return {
        "tc-setting-options": (not settings, {"count": len(tc["settings"]), "invalid": settings}),
        "tc-command-switches": (
            not groups and not commands,
            {
                "groups": len(tc["groups"]),
                "commands": len(tc["commands"]),
                "invalid_groups": groups,
                "invalid_descriptions": commands,
            },
        ),
        "tc-freshness": (
            not freshness,
            {"count": len(tc["freshness"]), "invalid": sorted(set(freshness))},
        ),
        "tc-riven-sale-reference": (not sale, {"label": tc["sale"][0], "hint": tc["sale"][1]}),
        "tc-vision-output-formats": (
            not vision,
            {"count": len(tc["vision"]), "invalid": sorted(set(vision))},
        ),
        "structured-error-codes": (
            errors.get("status") == stopped.get("status") == "error"
            and errors.get("code") in WEB_SETTINGS_VALIDATION_CODES
            and len(fields) == len(coded) == len(WEB_FIELD_ERROR_CODES)
            and all(coded.get(field) in allowed for field, allowed in WEB_FIELD_ERROR_CODES.items())
            and len(set(coded.values())) == len(coded)
            and disabled_command
            and code not in coded.values(),
            {
                "invalid_settings": errors,
                "disabled_command": stopped,
                "coded_fields": sorted(coded),
            },
        ),
    }


def _check_web_baseline_probes():
    import shutil
    from subprocess import CalledProcessError, run

    from asset_pack_cases import offline
    from test_tc_locale import PANEL_NODE

    stage = os.environ.get("SDJK_ENFORCE_WEB_STAGE")
    if stage not in (None, "", "S4"):
        check("Web 阶段门槛", False, f"未知 SDJK_ENFORCE_WEB_STAGE={stage}")
        return
    directory, node = os.environ.get("SDJK_AUDIT_PACKS"), shutil.which("node")
    if not directory or not node:
        detail = "S4 面板探针需要 SDJK_AUDIT_PACKS 和 Node.js"
        if stage == "S4":
            check("Web S4 阶段门槛", False, detail)
        else:
            print(f"[SKIP] {detail}")
        return
    with tempfile.TemporaryDirectory(prefix="sdjk-web-s4-") as temp, offline():
        payload = asyncio.run(_web_baseline_payload(Path(temp), Path(directory)))
    page = ROOT / "pages/sdjk/index.html"
    engine = run(
        [node, "-e", PANEL_NODE],
        input=json.dumps(
            [
                page.read_text(encoding="utf-8"),
                payload["dictionary"],
                W.panel_catalog(page),
                "engine",
                None,
            ]
        ),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    check("冻结繁中包与简英面板：引擎进度、最新版和部署回执", engine.returncode == 0, engine.stderr)
    _english_page_dom(node, payload)
    try:
        rendered = _web_baseline_dom(node, payload)
    except CalledProcessError as exc:
        check("Web S4 生产 JS 探针", False, exc.stderr)
        return
    check(
        f"S4 英文无外部字典：55 路由边界与 {len(WEB_SCHEMA_FIELDS)} 个设置键",
        rendered["standalone"] == {"fields": len(WEB_SCHEMA_FIELDS), "routes": 55},
        str(rendered["standalone"]),
    )
    zh = rendered["zh"]
    check(
        "S4 简中新鲜度与指令文案保留业务原文",
        zh["commands"]
        == [
            command["description"]
            for group in payload["commands"]["groups"]
            for command in group["commands"]
        ]
        and [row["detail"] for row in zh["freshness"]]
        == [row["detail"] for row in payload["freshness"]]
        and all(
            zh["vision"][row["id"]].endswith(row["contract"]) for row in payload["vision"]["tasks"]
        ),
    )
    observed = _web_baseline_observations(payload, rendered)
    assert observed.keys() == WEB_BASELINE_PROBES.keys()
    for name, (green, value) in observed.items():
        target = WEB_BASELINE_PROBES[name]
        print(
            json.dumps(
                {
                    "probe": name,
                    "target_stage": target,
                    "status": "GREEN" if green else f"KNOWN_DEFECT(target={target})",
                    "observed": value,
                },
                ensure_ascii=False,
            )
        )
        if stage == target:
            check(f"Web {target} {name}", green)


_check_web_baseline_probes()


async def _check_protocol3_panel():
    from test_asset_packs import BASE, BASE_BYTES, chunks, french_locale, pack
    from core.asset_packs import AssetPackManager, MANIFEST
    from core.i18n import LocaleProvider
    from core.render import ImageRenderer

    class Config(dict):
        def save_config(self):
            pass

    with tempfile.TemporaryDirectory(prefix="sdjk-s5-panel-") as tmp:
        root = Path(tmp)
        package = root / "package"
        runtime = root / "runtime"
        package.mkdir()
        runtime.mkdir()
        (package / BASE).write_bytes(BASE_BYTES)
        font, _, _ = pack(
            "1.0.0",
            kind="font",
            pack_id="fonts-fr",
            members={"font-profile.txt": b"{}"},
        )
        language, raw, _ = french_locale(font="fonts-fr")
        (package / MANIFEST).write_text(
            json.dumps({"schema": 1, "packs": [language, font]}), encoding="utf-8"
        )
        panel = _panel()
        panel.p.cfg = panel.p._config = Config(default_language="cn", asset_auto_download=False)
        manager = AssetPackManager(runtime, package_data=package, settings=lambda: panel.p.cfg)
        panel.p.asset_packs = manager
        panel.p.locales = LocaleProvider(manager)
        panel.p.renderer = ImageRenderer(runtime / "cards", asset_packs=manager)
        body = {}

        async def request_body():
            return body

        panel._body = request_body
        try:
            initial = await panel.panel_language()
            check(
                "S5 独立语言包从受信清单进入首次安装选项",
                initial["language"] == ""
                and initial["effective_language"] == "zh"
                and initial["installable_locales"][0]["config_value"] == "francais"
                and initial["installable_locales"][0]["font_pack_id"] == "fonts-fr",
            )
            await manager.import_local_archive("locale-fr", chunks(raw))
            body = {"initial_language": "francais"}
            saved = await panel.settings_save()
            active = await panel.panel_language()
            body = {}
            preview = await panel.theme_preview()
            check(
                "S5 首装同步卡片语言，缺独立字体包时在原语言降级",
                saved["panel_language"] == "francais"
                and active["dictionaries"]["fr"]["document.title"] == "Panneau SDJK"
                and not active["installable_locales"]
                and active["card_language_status"]
                == {
                    "saved_language": "francais",
                    "effective_language": "fr",
                    "reason": "font_unavailable",
                    "recovery_action": "restore_font_pack",
                }
                and preview["language"] == "fr"
                and preview["reason"] == "font_unavailable"
                and "français" in preview["font_notice"],
                repr(preview.get("code")),
            )
            body = {"changes": {"default_language": "en"}}
            await panel.settings_save()
            switched = await panel.panel_language()
            check(
                "S5 面板语言与卡片语言独立保存",
                switched["effective_language"] == "fr" and switched["card_language"] == "en",
            )
            body = {"changes": {"default_language": "francais", "panel_language": "en"}}
            await panel.settings_save()
            switched = await panel.panel_language()
            check(
                "S5 外部卡片语言可独立切换，命令目录按语言枚举",
                switched["effective_language"] == "en"
                and switched["card_language"] == "fr"
                and (await panel.commands_config())["catalogs"]["fr"]["help"]["label"] == "aide",
            )
            await manager.uninstall_pack("locale-fr")
            missing = await panel.panel_language()
            check(
                "S5 卸载后保留卡片语言设置与恢复动作",
                missing["card_language_status"]
                == {
                    "saved_language": "francais",
                    "effective_language": "zh",
                    "reason": "pack_unavailable",
                    "recovery_action": "restore_language_pack",
                }
                and panel.p.cfg["default_language"] == "francais",
            )
        finally:
            await manager.close()


asyncio.run(_check_protocol3_panel())


async def _browser_tc_production(root, directory):
    from core.asset_packs import AssetPackManager
    from core.i18n import LocaleProvider
    from core.render import ImageRenderer
    from asset_pack_cases import import_pack

    root.mkdir()
    panel = _panel()
    panel.p.cfg = {"default_language": "cn", "asset_auto_download": False}
    panel.p.asset_packs = manager = AssetPackManager(root, settings=lambda: panel.p.cfg)
    panel.p.locales = LocaleProvider(manager)
    panel.p.renderer = ImageRenderer(root / "cards", asset_packs=manager)
    panel = _browser_panel(panel, root)

    async def body():
        return {}

    panel._body = body
    try:
        absent = await panel.asset_packs_status()
        initial_pref = await panel.panel_language()
        (locale_pack,) = initial_pref["installable_locales"]
        descriptor = manager._descriptor("locale-tc")
        assert descriptor.version == "1.1.1"
        assert descriptor.download_urls[0].endswith("/assets-v1.2.1/locale-tc-1.1.1.zip")
        assert locale_pack == {
            "id": "tc",
            "config_value": "tc",
            "html_lang": "zh-TW",
            "native_name": "繁體中文",
            "pack_id": "locale-tc",
            "font_pack_id": "fonts-tc",
            "archive_bytes": descriptor.archive_max_bytes,
            "font_archive_bytes": manager._descriptor("fonts-tc").archive_max_bytes,
            "download_hint": "需下載語言包 · 約 {size}",
        }
        preview_sc = await panel.theme_preview()
        assert preview_sc["language"] == "zh" and preview_sc["png"].startswith(
            "data:image/png;base64,"
        )
        await import_pack(manager, directory, "locale-tc")
        pref = await panel.panel_language()
        assert pref["language_packs"] == [locale_pack] and not pref["installable_locales"]
        settings = await panel.settings()
        panel.p.cfg["default_language"] = "tc"
        partial = await panel.asset_packs_status()
        partial_font = next(row for row in partial["packs"] if row["pack_id"] == "fonts-tc")
        partial_font.update(state="failed", last_error="network_error")
        preview_text = await panel.theme_preview()
        assert preview_text.get("text") and preview_text["font_state"] == "not_installed"
        await import_pack(manager, directory, "fonts-tc")
        verified = await panel.asset_packs_status()
        preview_png = await panel.theme_preview()
        assert preview_png["language"] == "tc" and preview_png["png"].startswith(
            "data:image/png;base64,"
        )
        return {
            "initialPref": initial_pref,
            "pref": pref,
            "settings": settings,
            "status": [absent, partial, verified],
            "previews": [preview_text, preview_png],
            "previewSC": preview_sc,
            "theme": await panel.theme(),
        }
    finally:
        if edition.MODERN:
            await panel.p.skin_library.manager.close()
        await manager.close()


def _language_dialog_chrome():
    import os
    import shutil
    import subprocess

    name = "真实 Chrome 首次语言对话框、布局、保存及字典切换"
    forced = os.environ.get("SDJK_PANEL_BROWSER")
    if os.environ.get("SDJK_SKIP_PANEL_BROWSER") == "1" and not (
        forced or os.environ.get("SDJK_ENFORCE_WEB_STAGE") == "S4"
    ):
        print(f"[SKIP] {name}（SDJK_SKIP_PANEL_BROWSER=1）")
        return
    browsers = (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome",
    )
    found = (
        shutil.which(forced)
        if forced
        else next((path for candidate in browsers if (path := shutil.which(candidate))), None)
    )
    if found is None:
        detail = "真实布局测试未发现 Chrome/Chromium"
        if forced or os.environ.get("SDJK_ENFORCE_WEB_STAGE") == "S4":
            check(name, False, detail)
        else:
            print(f"[SKIP] {detail}，也未设置 SDJK_PANEL_BROWSER")
        return
    with tempfile.TemporaryDirectory(prefix="sdjk-language-chrome-") as temp:
        root = Path(temp)
        preferences, settings, overview, resources = asyncio.run(
            _browser_language_preferences(root)
        )
        node = shutil.which("node")
        if node is None:
            check(name, False, "Chrome 实时 DevTools 夹具需要 Node.js")
            return
        asset_dir = os.environ.get("SDJK_AUDIT_PACKS")
        real = (
            asyncio.run(_browser_tc_production(root / "tc", Path(asset_dir))) if asset_dir else None
        )
        if real is None:
            print("[SKIP] Chrome 繁中真包矩阵需要 SDJK_AUDIT_PACKS")
        production = (ROOT / "pages/sdjk/index.html").read_text(encoding="utf-8")
        fixture = r"""
const parameter = PARAMETER;
let persisted = null, card = "cn", initialized = false;
const posts = [], failures = [];
let settingsReads = 0;
let getFailure = parameter.scenario === "recovery";
let tcStage = 0;
let tcReadFailure = Boolean(parameter.real);
let tcReadFailures = 0, previewFailure = false, rejectPreview, finishEngineStatus;
let releaseInstall, rejectedLocale = false;
const engineRelease = "5d240974ca33c5b3", engineTag = "portable-rust-" + engineRelease;
const engineLatest = { ok: true, backend: "portable", source_url: "https://example.invalid/engine",
  installed: true, started: true, download_supported: true, runtime: "rust-standalone",
  release: engineRelease, available_release: engineTag, upgrade_available: false,
  port: 8765, engine_ready: true, platform: "windows-x86_64" };
let engineState = {...engineLatest};
const installs = [];
const assert = (ok, info) => { if (!ok) throw new Error(info); };
const response = () => ({ ...(tcStage > 0 ? parameter.real.pref : parameter.real?.initialPref || parameter.preference), language: persisted || "",
  card_language: card === "cn" ? "zh" : card, sync_card_language: !initialized });
window.AstrBotPluginPage = {
  ready: async () => {},
  apiGet: async (route) => {
    if (route === "panel_language") {
      if (getFailure) { getFailure = false; throw new Error("read fails"); }
      if (tcStage > 0 && tcReadFailure) {
        tcReadFailure = false; tcReadFailures++;
        throw new Error("post-install panel_language temporarily unavailable");
      }
      return response();
    }
    if (route === "overview") return parameter.real ? {...parameter.overview, subs: {
      total: 1, events: {"裂隙": 1}, event_names_en: {"裂隙": "Void Fissures"},
      sessions: [{key: "fixture", umo: "fixture", push: null, subs: [{event: "裂隙", until: -1}]}],
    }} : parameter.overview;
    if (route === "about" && parameter.real) return {data_versions: {registry_total: 2, registry_status: {ok: 2}}};
    if (route === "damage_engine_status" && parameter.real) {
      if (finishEngineStatus) return {...engineState};
      return new Promise(resolve => { finishEngineStatus = () => resolve({...engineState}); });
    }
    if (route === "resources") return parameter.resources;
    if (route === "asset_packs_status" && parameter.real) {
      const status = parameter.real.status[tcStage];
      return rejectedLocale && tcStage === 0 ? {packs: status.packs.map(row =>
        row.pack_id === "locale-tc" ? {...row, state: "failed", last_error: "network_error"} : row)} : status;
    }
    if (route === "theme" && parameter.real) return parameter.real.theme;
    if (route === "settings") {
      settingsReads++;
      const snapshot = JSON.parse(JSON.stringify(tcStage > 0 ? parameter.real.settings : parameter.settings));
      snapshot.groups.flatMap(group => group.fields).find(f => f.key === "default_language").value = card;
      return snapshot;
    }
    return {};
  },
  apiPost: async (route, body) => {
    if (route === "damage_engine_action" && parameter.real) {
      if (body.action === "install") {
        assert(body.confirmed && !engineState.running, "one confirmed engine install");
        engineState = {...engineState, running: true, install_stage: "download_bundle",
          install_progress: {done: 45, total: 100} };
      } else assert(body.action === "check_release", "check engine release");
      return {...engineState};
    }
    if (route === "asset_pack_install" && parameter.real) {
      installs.push(body);
      if (parameter.width === 320 && body.pack_id === "locale-tc" && !rejectedLocale) {
        await new Promise(resolve => { releaseInstall = resolve; });
        rejectedLocale = true;
        return {state: "failed"};
      }
      if (body.pack_id === "locale-tc") tcStage = parameter.width === 960 ? 1 : 2;
      if (body.pack_id === "fonts-tc" && body.retry) tcStage = 2;
      return {state: tcStage === 2 || body.pack_id === "locale-tc" ? "installed" : "failed"};
    }
    if (route === "theme_preview" && parameter.real) {
      if (previewFailure) {
        previewFailure = false;
        return new Promise((_, reject) => { rejectPreview = () => reject(new Error("preview fixture failure")); });
      }
      return card === "cn" ? parameter.real.previewSC : parameter.real.previews[tcStage === 2 ? 1 : 0];
    }
    if (route === "conntest" && body.target === "vision_routes") {
      if (parameter.scenario === "riven-layout") return {
        riven_effective_mode: {mode: "local_fallback", revision: "a".repeat(64), blocked: false,
          reason: "先使用本地 OCR，拒收后按已保存的云端偏好读取", reason_code: "local_fallback_selected",
          basis: {local_manager: true, local_state: "enabled", local_revision: 1,
            single_ocr: false, local_fallback: true, isolated: true}},
        routes: ["riven", "line", "line_recheck"].map(route => ({route, available: true,
          selected_provider_ids: ["fixture-channel"], source_mode: "explicit"})),
      };
      return { routes: [{ route: "riven", available: false, source_mode: "unknown" }] };
    }
    if (route !== "settings_save") return {};
    posts.push(body);
    await new Promise((resolve) => setTimeout(resolve, 30));
    const error = failures.shift();
    if (error === "throw") throw new Error("connection interrupted");
    if (error === "bad") return { saved: [], panel_language: "unknown" };
    if (error) return { status: "error", code: error };
    if (body.initial_language && persisted) {
      return { saved: [], need_reload: [], panel_language: persisted };
    }
    if (body.changes && Object.hasOwn(body.changes, "default_language")) {
      const requested = body.changes.default_language;
      if (!response().available_locales.some(item => item.config_value === requested))
        return { status: "error", code: "invalid_language" };
      card = requested; initialized = true;
      return { saved: ["default_language"], need_reload: [] };
    }
    const requested = body.initial_language || body.changes.panel_language;
    if (!response().available_locales.some((item) => item.config_value === requested))
      return { status: "error", code: "invalid_language" };
    const saved = ["panel_language"];
    if (!initialized) { card = requested; initialized = true; saved.unshift("default_language"); }
    persisted = requested;
    return { saved, need_reload: [], panel_language: persisted };
  },
};
window.addEventListener("error", (e) => { window.fixtureError = e.message; });
const diagnostics = window.fixtureDiagnostics = {
  scenario: parameter.scenario, width: parameter.width, events: [],
};
for (const type of ["cancel", "close", "focusin", "focusout"]) {
  document.addEventListener(type, event => {
    const dialog = document.getElementById("languageDialog");
    const target = event.target;
    if (target !== dialog && !dialog?.contains(target) && target.id !== "panelLocale") return;
    const entry = {type, target: target.id || target.dataset.panelLocale || target.tagName,
      active: document.activeElement?.id || document.activeElement?.tagName, open: dialog.open};
    diagnostics.events.push(entry);
    queueMicrotask(() => { entry.prevented = event.defaultPrevented; });
  }, true);
}
window.fixtureRun = async () => {
  const $ = (id) => document.getElementById(id);
  const dialog = $("languageDialog"), select = $("panelLocale");
  const opts = () => [...select.options];
  const buttons = () => [...$("languageChoices").children];
  const button = (id) => buttons().find((btn) => btn.dataset.panelLocale === id);
  async function until(predicate, label) {
    const deadline = performance.now() + 4000;
    while (performance.now() < deadline) {
      if (predicate()) return;
      await new Promise((resolve) => setTimeout(resolve, 16));
    }
    throw new Error(label + " " + (window.fixtureError || ""));
  }
  const choose = (value) => { select.value = value; select.dispatchEvent(new Event("change", { bubbles: true })); };
  if (parameter.scenario === "recovery") {
    await until(() => !$("err").hidden, "read failure shown");
    assert(select.disabled, "blocked before first confirmed read");
    $("reload").click();
  }
  await until(() => dialog.open && !select.disabled, "initial dialog opens");
  // Wait for the real opener transition before comparing CSS width to screen coordinates.
  await Promise.all(dialog.getAnimations().filter(a => a.effect.getTiming().iterations === 1)
    .map(a => a.finished.catch(() => {})));
  const box = dialog.getBoundingClientRect();
  const dimensions = buttons().map((b) => {
    const { x, y, width, height } = b.getBoundingClientRect();
    return { x, y, width, height, fits: b.scrollWidth <= b.clientWidth && height >= 44 };
  });
  diagnostics.layout = { viewport: innerWidth, dialog: [box.x, box.width, box.height], buttons: dimensions };
  assert(dimensions.every(d => d.fits), "button fits");
  assert(opts().map((opt) => opt.dataset.localeId).join() === buttons().map((b) => b.dataset.panelLocale).join(), "same order");
  assert(opts().map((opt) => opt.value).join() === ["cn", "en",
    ...(parameter.real || parameter.preference.available_locales.length === 3 ? ["tc"] : [])].join(), "config values");
  assert(document.documentElement.scrollWidth <= innerWidth && box.x >= 0 && box.right <= innerWidth, "no horizontal scroll");
  assert(dimensions.every((v) => Math.abs(v.width - dimensions[0].width) < 1), "equal width");
  assert(parameter.width === innerWidth, "real viewport width");
  if (innerWidth <= 430) assert(new Set(dimensions.map((v) => v.y)).size === dimensions.length &&
    dimensions.every(d => Math.abs(d.width - $("languageChoices").clientWidth) < 1), "stacked full width");
  else assert(new Set(dimensions.map((v) => v.y)).size === 1, "single row");
  const bar = document.querySelector(".languagebar");
  const modern = !!$("opsHeader");
  const expectedBar = modern ? ",wheelGrip,labShortcut,opsTrace,panelLocale,reload" : "panelLocale,reload";
  assert([...bar.children].map(el => el.id).join() === expectedBar, "top-bar controls");
  assert(Math.abs(select.getBoundingClientRect().y - $("reload").getBoundingClientRect().y) <= 4 &&
    bar.scrollWidth <= bar.clientWidth, "top bar stays on one row");
  for (const block of dialog.querySelectorAll("#languageHeading span, #languageSyncHint span"))
    assert(block.lang && block.scrollWidth <= block.clientWidth, "native block fits");
  if (parameter.scenario === "riven-layout") {
    button("en").click();
    await until(() => persisted === "en" && !dialog.open, "save English before measuring");
    location.hash = "#/vision";
    const grid = () => $("vMode").querySelector(".rmCards");
    await until(() => grid()?.getBoundingClientRect().width > 0 &&
      grid().querySelector(".on")?.dataset.mode === "local_fallback", "load four reading mode cards");
    const nextLayout = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const measured = [];
    for (const width of [320, 375, 768, 1050, 1440]) {
      window.frameElement.width = width;
      await until(() => innerWidth === width, "match requested viewport");
      for (const open of [false, true]) {
        let cards = [...grid().children];
        assert(cards.map(card => card.dataset.mode).join() === "local,local_fallback,single,dual", "four cards in order");
        cards.forEach(card => { card.querySelector("details").open = open; });
        await nextLayout();
        cards = [...grid().children];
        const close = (a, b) => Math.abs(a - b) <= 1;
        const rects = cards.map(card => card.getBoundingClientRect());
        const buttons = cards.map(card => card.querySelector("button").getBoundingClientRect());
        assert(cards.every(card => card.scrollWidth <= card.clientWidth + 1), "card text stays within its width");
        assert(rects.every((rect, index) => rect.left >= 0 && rect.right <= width + 1
          && buttons[index].right <= rect.right + 1 && buttons[index].bottom <= rect.bottom), "cards and buttons fit viewport");
        assert(rects.every(rect => close(rect.width, rects[0].width)), "equal-width cards");
        if (width <= 680)
          assert(rects.every((rect, index) => close(rect.left, rects[0].left)
            && (index === 0 || rect.top > rects[index - 1].bottom)), "stacked single column");
        else
          assert(close(rects[0].top, rects[1].top) && close(rects[2].top, rects[3].top)
            && close(rects[0].left, rects[2].left) && close(rects[1].left, rects[3].left)
            && rects[2].top > rects[0].bottom && rects[1].left > rects[0].right
            && close(buttons[0].bottom, buttons[1].bottom) && close(buttons[2].bottom, buttons[3].bottom), "2 × 2 grid with aligned buttons");
      }
      measured.push(width);
    }
    return {...diagnostics, settingsReads, rivenWidths: measured};
  }
  if (parameter.real) {
    const group = () => select.querySelector("optgroup");
    const install = $("languageInstallDialog");
    assert(group()?.label === "可安装语言包" && group().children.length === 1, "installable select group");
    assert(button("tc").textContent.includes("需下載語言包 · 約 2 MB"), "native first-install subtitle");
    assert(!$("tcInitialInstall") && !$("tcLanguageInstall"), "no separate install buttons");
    if (parameter.width === 1280) {
      button("en").click();
      await until(() => persisted === "en" && !dialog.open, "save English first");
      assert(group().label === "Installable language packs", "English optgroup");
      assert(group().firstElementChild.textContent === "繁體中文 (install language pack)", "native name plus localized action");
      choose("tc");
      await until(() => install.open, "confirm from select");
      assert($("languageInstallInfo").textContent.includes("2 MB") &&
        $("languageInstallFont").textContent.includes("33 MB"), "download sizes");
      $("languageInstallCancel").click();
      await until(() => !install.open && select.value === "en" && document.activeElement === select, "cancel restores select");
      choose("tc");
      await until(() => install.open && document.hasFocus(), "confirm shown for Escape");
      parent.fixtureEscapeReady = "install";
      await until(() => !install.open && select.value === "en" && document.activeElement === select, "Escape restores select");
      assert(installs.length === 0 && posts.length === 1, "cancel and Escape perform no writes");
      location.hash = "#/settings";
      const cardSelect = () => document.querySelector('#settingsForm [data-key="default_language"] select');
      await until(() => cardSelect() && !cardSelect().querySelector('option[value="tc"]'), "settings start without TC");
      choose("tc");
      $("languageInstallConfirm").click();
      await until(() => !install.open && persisted === "tc" && !select.disabled, "confirmed install switched panel");
      assert(!group() && select.value === "tc" && document.documentElement.lang === "zh-TW", "installed option in main list");
      assert(posts[1].changes.panel_language === "tc" && card === "en", "switch preserves card language");
      await until(() => cardSelect()?.querySelector('option[value="tc"]'), "settings refreshed after install");
      assert(cardSelect().value === "en" && installs.length === 2 && tcReadFailures === 1, "font and locale installed once");
      return { ...diagnostics, installs, posts, settingsReads, tcReadFailures, confirmed: persisted, card, tc: true };
    }
    button("tc").click();
    button("tc").click();
    if (parameter.width === 320) {
      await until(() => releaseInstall && $("languageInitialStatus").textContent === "安装中", "installation progress shown");
      assert(dialog.open && button("tc").disabled && installs.length === 2, "duplicate install suppressed");
      releaseInstall();
      await until(() => $("languageInitialStatus").textContent.includes("请重试") && !button("tc").disabled, "retry feedback");
      assert(persisted === null && posts.length === 0, "failed locale never activated");
      button("tc").click();
    }
    await until(() => !dialog.open && persisted === "tc" && !select.disabled, "same-page TC activation");
    assert(tcReadFailures === 1 && posts.length === 1, "transient panel_language recovered and saved once");
    assert(document.documentElement.lang === "zh-TW" && card === "tc", "first save uses TC in both places");
    assert(posts[0].initial_language === "tc", "verified then saved");
    assert(installs.slice(0, 2).map(p => p.pack_id).join() === "locale-tc,fonts-tc", "language and font requested");
    assert(installs.length === (parameter.width === 320 ? 4 : 2), "install attempts follow retry path");
    if (parameter.width === 320) assert(installs[2].pack_id === "locale-tc" && installs[2].retry, "failed locale requested with retry");
    location.hash = "#/appearance";
    if (parameter.width === 960) {
      await until(() => !$("pvText").hidden && $("pvText").textContent.includes("外觀預覽"), "TC text preview");
      assert(!$("pvImg").hasAttribute("src"), "old image cleared");
      location.hash = "#/maint";
      const retry = () => $("languageAssetsList").querySelector('button[data-language-pack="tc"]');
      await until(() => retry()?.textContent.includes("重試") && !retry().disabled, "partial failure is retryable");
      assert($("languageAssetsList").textContent.includes("語言包：已驗證") &&
        $("languageAssetsList").textContent.includes("字型包：安裝尚未完成"), "separate pack statuses");
      retry().click();
      await until(() => installs.some(p => p.retry), "retry submitted");
      assert(installs.length === 3 && installs[2].pack_id === "fonts-tc", "retry only failed font");
    }
    await until(() => !$("pvImg").hidden && $("pvImg").hasAttribute("src") && $("pvText").hidden, "verified preview hot switched");
    await until(() => $("subs").querySelector("tbody td")?.textContent === "虛空裂縫", "TC subscription detail");
    location.hash = "#/about";
    await until(() => $("aboutData").textContent.includes("2 份（正常 2）"), "TC About registry count");
    location.hash = "#/engine";
    const engineHint = "支援 Linux x86_64 / arm64、macOS arm64 與 Windows x86_64，無須特定 Python 版本。";
    await until(() => finishEngineStatus && $("engineDownloadHint").textContent === engineHint, "TC initial engine hint");
    finishEngineStatus();
    await until(() => !$("engineSource").hidden, "engine data rendered");
    const engInstall = $("engineInstall"), releaseCheck = $("engineCheckRelease");
    const installState = $("engineInstallState"), checked = $("engineCheckResult");
    const progress = () => installState.querySelector("progress");
    async function latest(label, receipt) {
      await until(() => engInstall.disabled && engInstall.textContent === label &&
        installState.textContent.includes(" · " + label) && installState.textContent.includes("windows-x86_64"),
        "latest engine state and button");
      releaseCheck.click();
      await until(() => checked.textContent === receipt, "latest engine check result");
      assert(!progress(), "finished engine has no progress bar");
    }
    await latest("已是最新", `已是最新版本（${engineTag}）`);
    engineState = {...engineLatest, release: "previous", upgrade_available: true};
    releaseCheck.click();
    await until(() => !engInstall.disabled && checked.textContent === "可安裝 " + engineTag,
      "a different release can be installed");
    engInstall.click();
    await until(() => engInstall.disabled && engInstall.classList.contains("busy") &&
      engInstall.textContent === "升級中…" && installState.textContent.includes("下載執行套件 45%"),
      "upgrade button and bundle progress");
    assert(progress()?.value === 45 && progress().max === 100 && !checked.textContent,
      "measured download and cleared availability receipt");
    assert(installState.scrollWidth <= installState.clientWidth + 1, "upgrade progress fits");
    engineState = {...engineState, install_stage: "download_inputs", install_progress: {done: 18, total: 42}};
    await until(() => installState.textContent.includes("同步上游資料 18/42") && progress()?.value === 18,
      "poll displays input file progress");
    engineState = {...engineLatest};
    await until(() => checked.textContent === "已更新至 " + engineRelease && !engInstall.classList.contains("busy"),
      "upgrade publishes completed release");
    await latest("已是最新", `已是最新版本（${engineTag}）`);
    assert($("engineDownloadHint").textContent === engineHint, "TC loaded engine hint");
    choose("en");
    await until(() => persisted === "en" && document.documentElement.lang === "en" && !select.disabled, "English panel");
    await latest("Up to date", `Up to date (${engineTag})`);
    choose("cn");
    await until(() => persisted === "cn" && document.documentElement.lang === "zh-CN" && !select.disabled, "SC panel");
    await latest("已是最新", `已是最新版本（${engineTag}）`);
    assert(card === "tc", "panel choices independent");
    location.hash = "#/settings";
    const cardSelect = () => document.querySelector('#settingsForm [data-key="default_language"] select');
    await until(() => cardSelect()?.querySelector('option[value="tc"]') && settingsReads > 0, "card language settings refreshed");
    const chooseCard = value => {
      cardSelect().value = value;
      cardSelect().dispatchEvent(new Event("change", { bubbles: true }));
      $("save").click();
    };
    chooseCard("cn");
    await until(() => card === "cn" && !$('pvImg').hidden && $('pvImg').getAttribute("src") === parameter.real.previewSC.png,
      "successful SC card rendered through production preview");
    const panelSwitch = posts.length;
    previewFailure = true;
    choose("tc");
    await until(() => persisted === "tc" && document.documentElement.lang === "zh-TW" && !select.disabled, "TC panel");
    await until(() => Boolean(rejectPreview), "TC preview requested on language switch");
    assert($("pvImg").hidden && !$("pvImg").hasAttribute("src"), "old SC image cleared before response");
    rejectPreview();
    await until(() => !$("pvRetry").hidden, "preview failure shown");
    assert($("pvImg").hidden && !$("pvImg").hasAttribute("src"), "old SC image stays cleared after failure");
    assert(card === "cn" && posts.slice(panelSwitch).every(p => !Object.hasOwn(p.changes, "default_language")), "TC panel choice independent");
    chooseCard("tc");
    await until(() => card === "tc" && !$('pvImg').hidden && $('pvImg').getAttribute("src") === parameter.real.previews[1].png,
      "restore TC card through card settings");
    return { ...diagnostics, installs, posts, settingsReads, tcReadFailures, confirmed: persisted, card, tc: true };
  }
  if (parameter.scenario === "two") {
    button("en").click(); button("en").click();
    await until(() => !dialog.open && !select.disabled, "first save");
    assert(posts.length === 1 && posts[0].initial_language === "en" && card === "en", "first write both once");
    choose("cn");
    await until(() => persisted === "cn" && !select.disabled, "subsequent save");
    assert(posts[1].changes.panel_language === "cn" && card === "en", "subsequent panel only");
  } else if (parameter.scenario === "esc") {
    initialized = true; card = "en";
    await until(() => document.hasFocus() && dialog.contains(document.activeElement), "foreground modal");
    const start = diagnostics.events.length;
    parent.fixtureEscapeReady = "initial";
    const restored = () => !dialog.open && !select.disabled && document.activeElement === select;
    await until(() => restored() && diagnostics.events.slice(start).some(e => e.type === "close"),
      "Escape closes and restores focus");
    const events = diagnostics.events.slice(start);
    assert(events[0]?.type === "cancel" && events.some(e => e.type === "focusout") &&
      events.some(e => e.type === "focusin" && e.target === "panelLocale") &&
      events.at(-1)?.type === "close", "Escape lifecycle order");
    assert(posts.length === 0, "Escape does not save");
    choose("cn");
    await until(() => dialog.open, "reopened for direct close");
    const direct = diagnostics.events.length;
    dialog.close();
    await until(() => restored() && diagnostics.events.slice(direct).some(e => e.type === "close"),
      "direct close restores focus");
    choose("cn");
    await until(() => dialog.open && document.activeElement === button("zh"), "dropdown reopens");
    button("zh").click();
    await until(() => persisted === "cn" && !select.disabled, "dropdown first save");
    assert(posts[0].initial_language === "cn" && card === "en", "manual card setting preserved");
  } else if (parameter.scenario === "recovery") {
    for (const reason of ["throw", "bad", "save_failed", "invalid_language"]) {
      failures.push(reason);
      button("tc").click();
      if (reason === "throw" && dialog.requestClose) {
        dialog.requestClose();
        assert(dialog.open && select.disabled, "cancel blocked during save");
      }
      await until(() => !$("languageError").hidden && !select.disabled, reason);
      assert(dialog.open && $("languageError").lang === "zh-Hant" && document.activeElement === button("tc"), "initial focus and language");
      assert(persisted === null && card === "cn" && !initialized, "failure preserves disk fixture");
    }
    button("tc").click();
    await until(() => persisted === "tc" && !dialog.open && !select.disabled, "retry success");
    assert(document.documentElement.lang === "zh-Hant" && select.value === "tc" && card === "tc", "all selected");
  } else {
    // Another window completes initial selection first.
    persisted = "tc"; card = "en"; initialized = true;
    button("en").click();
    await until(() => !dialog.open && !select.disabled, "late initial receipt");
    assert(document.documentElement.lang === "zh-Hant" && select.value === "tc" && card === "en", "accept persisted choice");
    assert(document.title === (modern ? "SDJK Void TEST PANEL" : "SDJKBOT TEST PANEL"), "document dictionary");
    await until(() => document.querySelector("#subsSummary").textContent.includes("TEST SUBSCRIPTIONS / 1"),
      "subscription dictionary");
    await until(() => document.body.textContent.includes("TEST STALE / Fixture / TEST SNAPSHOT"),
      "community dictionary");
    location.hash = "#/vision";
    await until(() => $("visionSaved").querySelector('[data-route="riven"]'), "saved vision routes");
    $("vlRoute").value = "riven";
    $("vlRoute").dispatchEvent(new Event("change", { bubbles: true }));
    await until(() => $("visionSaved").textContent.includes("TEST SOURCE") &&
      $("vlInfo").textContent.includes("TEST SOURCE"), "vision dictionary from saved routes");
    const content = document.querySelector(".content");
    const group = document.createElement("details");
    group.className = "grp";
    const summary = document.createElement("summary");
    summary.textContent = "重新加载";
    summary.title = "关闭";
    const input = document.createElement("input");
    input.value = "保留编辑";
    const raw = document.createElement("pre");
    raw.textContent = "重新加载 https://example.test/";
    group.append(summary, input, raw);
    content.append(group);
    const use = document.createElement("td");
    use.className = "used";
    const row = document.createElement("tr");
    row.append(use);
    document.querySelector("#freshTable tbody").append(row);
    await until(() => summary.textContent === "TEST RELOAD" && use.dataset.usedBy === "TEST USED ", "async dictionary");
    assert(summary.title === "TEST CLOSE" && summary.dataset.expand === "▸ TEST OPEN" &&
      summary.dataset.collapse === "▾ TEST CLOSE", "attrs and group dictionary");
    assert(raw.textContent === "重新加载 https://example.test/" && input.value === "保留编辑", "unchanged raw data");
    choose("en");
    await until(() => persisted === "en" && !select.disabled, "English");
    choose("cn");
    await until(() => persisted === "cn" && !select.disabled, "Chinese");
    choose("tc");
    await until(() => persisted === "tc" && !select.disabled, "third language restored");
    assert(summary.textContent === "TEST RELOAD" && input.value === "保留编辑", "round trip");
  }
  location.hash = "#/settings";
  const field = key => document.querySelector('#settingsForm [data-key="' + key + '"]');
  const settingsReady = () => {
    assert(!$("errText").textContent, "settings error: " + $("errText").textContent);
    return ["page_size", "default_language", "push_interval", "http_timeout"].every(field);
  };
  await until(settingsReady, "complete settings");
  const groupCount = $("settingsForm").querySelectorAll("details[data-group]").length;
  assert(groupCount > 2, "later groups");
  diagnostics.settingsFields = ["page_size", "default_language", "push_interval", "http_timeout"]
    .filter(field);
  diagnostics.settingsGroups = groupCount;
  const input = () => field("default_language").querySelector("select");
  if (parameter.preference.available_locales.length === 3) {
    assert(field("default_language").textContent.includes("TEST CARD HELP"), "localized settings");
    // The narrow scenario exercised initial sync. Make the shared config mirror a prior manual setting.
    if (parameter.scenario === "recovery") {
      card = "en";
      $("reload").click();
      await until(() => input()?.value === "en", "manual English card on readback");
    }
    assert(input().value === "en", "English card before editing");
    input().value = "tc";
    input().dispatchEvent(new Event("change", { bubbles: true }));
    $("save").click();
    await until(() => posts.some(p => p.changes?.default_language === "tc") &&
      card === "tc" && $("save").disabled, "card saved");
    $("reload").click();
    await until(() => !$("reload").disabled && settingsReady() && input().value === "tc", "saved card readback");
  }
  return { ...diagnostics, posts, confirmed: persisted, card, settingsReads,
    settingsError: $("errText").textContent };
};
"""
        page_paths = []
        matrix = [(0, 960, "two"), (0, 320, "esc"), (1, 960, "three"), (1, 320, "recovery")]
        if real:
            matrix.extend((0, width, "production") for width in (320, 430, 960, 1280))
        matrix.append((0, 1440, "riven-layout"))
        for choice, width, scenario in matrix:
            params = json.dumps(
                {
                    "preference": preferences[choice],
                    "width": width,
                    "scenario": scenario,
                    "settings": settings[choice],
                    "overview": overview,
                    "resources": resources,
                    "real": real if scenario == "production" else None,
                },
                ensure_ascii=False,
            ).replace("<", r"\u003c")
            boot = "<script>" + fixture.replace("PARAMETER", params) + "</script>"
            source = production.replace("</head>", boot + "</head>", 1)
            page_paths.append({"width": width, "source": source})
        serialized = json.dumps(page_paths, ensure_ascii=False).replace("<", r"\u003c")
        runner = root / "language.html"
        runner.write_text(
            "<!doctype html><meta charset=utf-8><body><script>\n"
            + "const pages = "
            + serialized
            + ";\n"
            + """
(async () => {
  const results = window.fixtureResults = [];
  for (const {width, source} of pages) {
    const frame = document.createElement("iframe");
    frame.width = width; frame.height = 980; frame.style.border = 0;
    frame.srcdoc = source;
    const loaded = new Promise((resolve) => { frame.onload = resolve; });
    document.body.append(frame);
    await loaded;
    frame.contentWindow.focus();
    try { results.push(await frame.contentWindow.fixtureRun()); }
    catch (error) {
      const diagnostics = frame.contentWindow.fixtureDiagnostics;
      const doc = frame.contentDocument;
      results.push({ ...diagnostics, width, failure: String(error),
        active: doc.activeElement?.id || doc.activeElement?.tagName,
        settingsError: doc.getElementById("errText")?.textContent });
    }
    if (results.length < pages.length) frame.remove();
  }
  window.fixtureDone = true;
})().catch(error => { window.fixtureFailure = String(error); });
</script>""",
            encoding="utf-8",
        )
        command = [
            found,
            "--headless",
            # 临时浏览器目录不会隔离 macOS 的登录钥匙串。测试进程只使用模拟钥匙串。
            *(["--use-mock-keychain"] if sys.platform == "darwin" else []),
            "--disable-sync",
            "--no-default-browser-check",
            "--no-first-run",
            "--disable-background-networking",
            "--disable-extensions",
            "--enable-logging=stderr",
            "--force-device-scale-factor=1",
            "--window-size=1050,1100",
            f"--user-data-dir={root / 'profile'}",
            "--remote-debugging-pipe",
            "about:blank",
        ]
        # DevTools 管道使用真实时间，取消和 close 可以经过正常的 Blink 帧调度。
        driver = r"""
const {spawn} = require("node:child_process");
const {setTimeout: delay} = require("node:timers/promises");
const {url, command, screenshot} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const browser = spawn(command[0], command.slice(1), {stdio: ["ignore", "ignore", "pipe", "pipe", "pipe"]});
const [input, output] = [browser.stdio[3], browser.stdio[4]];
const pending = new Map();
let next = 0, buffer = "", stderr = "", rows = [], failure;
function disconnected(error) {
  failure = error;
  for (const {reject} of pending.values()) reject(error);
  pending.clear();
}
browser.stderr.setEncoding("utf8").on("data", chunk => { stderr = (stderr + chunk).slice(-12000); });
browser.on("error", disconnected);
browser.on("close", (code, signal) => {
  disconnected(new Error(`Chrome exited: returncode=${code ?? (signal === "SIGABRT" ? -6 : "null")} signal=${signal}`));
});
input.on("error", () => {});  // 由 Chrome 退出事件携带信号和日志。
output.setEncoding("utf8").on("data", chunk => {
  const messages = (buffer + chunk).split("\0");
  buffer = messages.pop();
  for (const raw of messages) {
    if (!raw) continue;
    const {id, result, error} = JSON.parse(raw);
    const call = pending.get(id);
    if (!call) continue;
    pending.delete(id);
    if (error) call.reject(new Error(JSON.stringify(error)));
    else call.resolve(result);
  }
});
function request(method, params = {}, sessionId) {
  if (failure) return Promise.reject(failure);
  const id = ++next;
  return new Promise((resolve, reject) => {
    pending.set(id, {resolve, reject});
    input.write(JSON.stringify({id, method, params, sessionId}) + "\0");
  });
}
const timeout = setTimeout(() => disconnected(new Error("Chrome fixture timed out")), 55000);
(async () => {
  try {
    const {product} = await request("Browser.getVersion");
    const {targetInfos} = await request("Target.getTargets");
    const {targetId} = targetInfos.find(t => t.type === "page");
    const {sessionId} = await request("Target.attachToTarget", {targetId, flatten: true});
    const send = (method, params) => request(method, params, sessionId);
    await request("Target.activateTarget", {targetId});
    await send("Page.bringToFront");
    const navigation = await send("Page.navigate", {url});
    if (navigation.errorText) throw new Error(navigation.errorText);
    const escaped = new Set();
    while (true) {
      const {result} = await send("Runtime.evaluate", {expression:
        "({ready:window.fixtureEscapeReady, done:!!window.fixtureDone, " +
        "rows:window.fixtureResults || [], failure:window.fixtureFailure})", returnByValue: true});
      const status = result.value;
      if (status) {
        rows = status.rows;
        if (status.failure) throw new Error(status.failure);
        if (status.done) break;
        if (status.ready && !escaped.has(status.ready)) {
          escaped.add(status.ready);
          const escape = {key: "Escape", code: "Escape", windowsVirtualKeyCode: 27};
          await send("Input.dispatchKeyEvent", {...escape, type: "rawKeyDown"});
          await send("Input.dispatchKeyEvent", {...escape, type: "keyUp"});
        }
      }
      await delay(20);
    }
    if (screenshot) {
      const {data} = await send("Page.captureScreenshot", {format:"png"});
      require("node:fs").writeFileSync(screenshot, data, "base64");
    }
    console.log(JSON.stringify({product, rows}));
  } catch (error) {
    console.error(JSON.stringify({failure: String(error), stderr, rows}));
    process.exitCode = 1;
  } finally {
    clearTimeout(timeout);
    if (!browser.killed) browser.kill();
  }
})();
"""
        try:
            proc = subprocess.run(
                [node, "-e", driver],
                input=json.dumps(
                    {
                        "url": runner.as_uri(),
                        "command": command,
                        "screenshot": os.environ.get("SDJK_PANEL_SCREENSHOT"),
                    }
                ),
                capture_output=True,
                text=True,
                timeout=65,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            check(name, False, f"{found!r} {type(error).__name__}: {error}")
            return
        if proc.returncode:
            check(name, False, f"{found!r} {proc.stderr.strip()} {proc.stdout.strip()}")
            return
        result = json.loads(proc.stdout)
        rows = result["rows"]
        fields = ["page_size", "default_language", "push_interval", "http_timeout"]
        check(
            name,
            [row.get("scenario") for row in rows] == [scenario for _, _, scenario in matrix]
            and all(
                "failure" not in row
                and row.get("layout")
                and row.get("settingsReads", 0) > 0
                and (
                    row.get("tc")
                    if row["scenario"] == "production"
                    else row.get("rivenWidths") == [320, 375, 768, 1050, 1440]
                    if row["scenario"] == "riven-layout"
                    else row.get("settingsFields") == fields
                    and row.get("settingsGroups", 0) > 2
                    and row.get("settingsError") == ""
                )
                for row in rows
            ),
            f"{result['product']} {rows!r}",
        )
        print(
            json.dumps({"browser": result["product"], "language_layouts": rows}, ensure_ascii=False)
        )


async def test_closed_write_boundaries():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    for route in ("riven_ocr_save", "riven_ocr_enable", "riven_ocr_check", "riven_ocr_try"):
        panel = _panel()
        service = panel.p.local_ocr = SimpleNamespace(
            save=AsyncMock(), check=AsyncMock(), enable=AsyncMock(), recognize=AsyncMock()
        )

        async def body():
            panel.close()
            return {"confirmed": True, "revision": 1, "image_data_url": W._PING_PNG}

        panel._body = body
        result = await getattr(panel, route)()
        assert result == panel._ocr_unavailable(), route
        assert not any(method.await_count for method in vars(service).values()), route

    for close_on in (1, 2):
        panel = _panel()
        config = panel.p._config = _Conf()
        panel.p.cfg = {}
        reads = 0
        registry = await panel._locale_registry()

        async def locales():
            nonlocal reads
            reads += 1
            if reads == close_on:
                panel.close()
            return registry

        panel._body = AsyncMock(return_value={"initial_language": "en"})
        panel._locale_registry = locales
        assert await panel.settings_save() == panel._gone()
        assert not config and not panel.p.cfg


async def test_refresh_stops_on_close():
    from unittest.mock import AsyncMock

    for name in ("refresh", "pull"):
        panel = _panel()
        client = panel.p.client

        async def first(**kwargs):
            panel.close()
            return "fresh"

        client.refresh_valence = first
        client.refresh_acrichis_week = AsyncMock(return_value="fresh")
        client.refresh_community_static = AsyncMock(return_value={})
        assert await getattr(panel, name)() == panel._gone()
        client.refresh_acrichis_week.assert_not_awaited()
        client.refresh_community_static.assert_not_awaited()
        assert not panel._refresh_lock.locked()


async def test_panel_public_failures():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    with tempfile.TemporaryDirectory() as directory:
        marker = "fixture-private-value"
        private = f"Bearer {marker} {directory} https://example.invalid/?key={marker}"
        error = OSError(private)
        panel = _panel()
        panel.p.cfg = {}
        panel.p._config = _Conf()
        panel.p._config.save_config = Mock(side_effect=error)
        panel._body = AsyncMock(return_value={})
        panel._migration_plan = lambda _: {"can_apply": True}
        preview = await panel.vision_migration_prepare()
        panel._body.return_value = {"changes": {"page_size": 9}}
        panel.p.client.refresh_valence = AsyncMock(side_effect=error)
        panel.p.client.refresh_community_static = AsyncMock(side_effect=error)
        panel.p.client.flare_reachable = AsyncMock(side_effect=error)
        pip = SimpleNamespace(install=AsyncMock(side_effect=error))
        with _patch.dict(sys.modules, {"astrbot.core": SimpleNamespace(pip_installer=pip)}):
            responses = [
                await panel.deps_install(),
                await panel.settings_save(),
                await panel.refresh(),
                await panel.pull(),
                await panel._test_flare(),
                W.subscriptions(SimpleNamespace(all=Mock(side_effect=error))),
                await panel._route_response(AsyncMock(side_effect=error))(),
            ]
        for result in responses:
            encoded = json.dumps(result, ensure_ascii=False)
            assert "OSError" in encoded
            assert all(value not in encoded for value in (marker, directory, "example.invalid"))
        assert preview["token"] in panel._migration_previews
        panel.p._config.save_config.side_effect = None
        assert (await panel.settings_save())["saved"] == ["page_size"]
        assert not panel._migration_previews

        panel._body.return_value = {
            "confirmed": True,
            "revision": 1,
            "image_data_url": W._PING_PNG,
        }
        failure = {
            "ok": False,
            "state": "worker_error",
            "status": "local_error",
            "code": "ocr.worker_error",
            "params": {},
            "message": f"本地 OCR 识别失败：{private}",
            "diagnostic": private,
            "configuration_revision": 1,
        }
        success = {"ok": True, "state": "accepted", "configuration_revision": 1}
        panel.p.local_ocr = SimpleNamespace(recognize=AsyncMock(side_effect=[failure, success]))
        result = await panel.riven_ocr_try()
        assert result["code"] == "ocr.worker_error" and result["configuration_revision"] == 1
        assert all(value not in str(result) for value in (marker, directory, "example.invalid"))
        assert await panel.riven_ocr_try() == success


async def test_request_and_field_types():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    with tempfile.TemporaryDirectory() as directory:
        renderer = _R.ImageRenderer(Path(directory) / "cards")
        panel = _panel()
        panel.p.renderer = renderer
        panel.p._config = _Conf()
        panel.p.cfg = {}
        renderer.appearance_path.write_text('{"theme":{"bg_dim":0.1}}')
        before = renderer.appearance_path.read_bytes()
        save = panel._route_response(panel.theme_save)
        request = SimpleNamespace(json=AsyncMock())
        with _patch.dict(sys.modules, {"astrbot.api.web": SimpleNamespace(request=request)}):
            for payload in (
                [],
                None,
                "draft",
                {"use_bg": "false"},
                {"colors": []},
                {"bg_dim": "NaN"},
                {"bg_scale": "1e999"},
            ):
                request.json.return_value = payload
                result = await save()
                assert result.get("code") == "panel.invalid_request", repr(payload)
                assert renderer.appearance_path.read_bytes() == before
        panel.p._config.save_config = Mock()
        for key, value in (
            ("vision_provider_id", {"id": "channel"}),
            ("proxy", False),
            ("super_admins", [None]),
            ("panel_platforms", [{"id": "qq"}]),
            ("panel_platforms", ["entry" * 14000]),
        ):
            panel._body = AsyncMock(return_value={"changes": {key: value, "page_size": 9}})
            result = await panel.settings_save()
            assert result["code"] == "settings.invalid" and result["errors"][0]["field"] == key
        panel.p._config.save_config.assert_not_called()
        assert not panel.p.cfg
        panel._body.return_value = {"changes": {"super_admins": [123, " tester "]}}
        assert (await panel.settings_save())["saved"] == ["super_admins"]
        assert panel.p.cfg["super_admins"] == ["123", "tester"]


async def test_sync_uploads_and_limits():
    import io
    from unittest.mock import AsyncMock
    from PIL import Image

    class Uploaded(io.BytesIO):
        filename = "sample.ttf"

    with tempfile.TemporaryDirectory() as directory:
        panel = _panel()
        renderer = panel.p.renderer = _R.ImageRenderer(Path(directory) / "cards")
        png = io.BytesIO()
        Image.new("RGB", (8, 8)).save(png, "PNG")
        panel._fonts_state = dict
        panel._check_cjk_font = lambda path: ""
        for route in ("theme_upload_bg", "theme_upload_logo", "font_upload"):
            font = route == "font_upload"
            data = b"font" * 8 if font else png.getvalue()
            with (
                _patch.object(panel_fonts, "_IMPORT_MIN_BYTES", 1),
                _patch.object(
                    panel_fonts if font else panel_theme,
                    "_IMPORT_MAX_BYTES" if font else "_IMG_MAX_BYTES",
                    len(data),
                ),
            ):
                for payload, oversized in ((data + b"!", True), (data, False)):
                    panel._upload_file = AsyncMock(return_value=Uploaded(payload))
                    result = await panel._route_response(getattr(panel, route))()
                    if oversized:
                        assert result["code"] == (
                            "fonts.file_too_large" if font else "appearance.image_too_large"
                        )
                    elif font:
                        assert (renderer.user_font_dir / result["saved"]).read_bytes() == data
                    else:
                        assert result["draft"] in panel._theme_drafts and result["size"] == [8, 8]
        assert not list(renderer.user_font_dir.glob("*.part"))
        up = Uploaded(data[:32])
        up.filename = "\U00020000" * 80 + ".ttf"
        panel._upload_file.return_value = up
        with _patch.object(panel_fonts, "_IMPORT_MIN_BYTES", 1):
            result = await panel.font_upload()
        assert (renderer.user_font_dir / result["saved"]).read_bytes() == data[:32]
        assert len(("." + result["saved"] + "." + "a" * 32 + ".part").encode()) <= 255
        panel.close()


async def test_font_download_readiness():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    with tempfile.TemporaryDirectory() as directory:
        panel = _panel()
        panel.p.renderer = _R.ImageRenderer(Path(directory) / "cards")
        faces = {slot: (slot, b"font") for slot in ("regular", "bold")}
        row = {
            "pack_id": "fonts-sc-enhanced",
            "active_version": "1",
            "target_version": "1",
            "installed_versions": ["1"],
            "last_error": None,
        }
        manager = panel.p.asset_packs = SimpleNamespace(
            status=lambda: {"packs": [row]},
            snapshot_value=Mock(return_value=("1", faces)),
            install_pack=AsyncMock(return_value={}),
        )
        panel._body = AsyncMock()
        for force in (None, False, 1, "true"):
            panel._body.return_value = {"force": force}
            reply = await panel.font_download()
            assert reply["already_installed"] and not reply["started"]
            assert reply["fonts"]["enhanced_state"] == "ready"
        manager.install_pack.assert_not_awaited()
        for patch_row, pair, force in [
            ({}, ("1", faces), True),
            ({}, None, False),
            ({}, ("1", {"regular": faces["regular"]}), False),
            ({"target_version": "2"}, ("1", faces), False),
            ({"last_error": "snapshot_invalid"}, ("1", faces), False),
            ({"active_version": None, "installed_versions": []}, None, False),
        ]:
            with _patch.dict(row, patch_row):
                manager.snapshot_value.return_value = pair
                panel._body.return_value = {"force": force}
                reply = await panel.font_download()
                assert reply["started"]
                await panel._font_task
        assert manager.install_pack.await_count == 6


async def test_font_job_terminal_failure():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    panel = _panel()
    panel.p.renderer = SimpleNamespace(
        user_font_dir=None, refresh_asset_fonts=Mock(side_effect=OSError("fixture"))
    )
    panel.p.asset_packs = SimpleNamespace(install_pack=AsyncMock(return_value={}))
    panel._body = AsyncMock(return_value={})
    panel._enhanced_font_state = lambda: "absent"
    panel._fonts_state = lambda state=None: {"job": dict(panel.font_job)}
    assert (await panel.font_download())["started"]
    await asyncio.gather(panel._font_task, return_exceptions=True)
    assert panel.font_job["state"] == "failed" and panel.font_job["diagnostic"] == "OSError"
    panel.p.renderer.refresh_asset_fonts.side_effect = None
    assert (await panel.font_download())["started"]
    await panel._font_task
    assert panel.font_job["state"] == "done"


async def test_theme_reload_rollback():
    from unittest.mock import AsyncMock, Mock

    with tempfile.TemporaryDirectory() as directory:
        panel = _panel()
        renderer = panel.p.renderer = _R.ImageRenderer(Path(directory) / "cards")
        original = {"theme": {"colors": {"accent": "#123456"}}, "font_regular": "selected"}
        renderer.appearance_path.write_text(json.dumps(original))
        panel._body = AsyncMock(return_value={"colors": {"accent": "#abcdef"}})
        renderer.reload_theme = Mock(side_effect=[OSError("fixture"), None])
        result = await panel.theme_save()
        assert result.get("code") == "appearance.save_failed"
        assert renderer.load_appearance() == original and renderer.reload_theme.call_count == 2


async def test_close_drains_pending_operations():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    for route, target in (
        ("deps_install", ""),
        ("pull", ""),
        ("conntest", "market"),
        ("conntest", "flare"),
        ("riven_ocr_check", ""),
        ("riven_ocr_try", ""),
    ):
        panel = _panel()
        entered, cancelling, release = (asyncio.Event() for _ in range(3))

        async def work(*args, **kwargs):
            if entered.is_set():
                raise AssertionError("同一操作重复启动")
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelling.set()
                await release.wait()

        pip = SimpleNamespace(install=AsyncMock(side_effect=work))
        panel.p.client.refresh_valence = work
        panel.p.client.probe_data_source = work
        panel.p.client.flare_reachable = work
        panel.p.local_ocr = SimpleNamespace(check=work, recognize=work)
        panel._body = AsyncMock(
            return_value={
                "target": target,
                "confirmed": True,
                "revision": 1,
                "image_data_url": W._PING_PNG,
            }
        )
        with _patch.dict(sys.modules, {"astrbot.core": SimpleNamespace(pip_installer=pip)}):
            request = asyncio.create_task(getattr(panel, route)())
            try:
                await asyncio.wait_for(entered.wait(), 1)
                if route == "deps_install":
                    assert (await panel.deps_install())["code"] == "dependencies.busy"
                    pip.install.assert_awaited_once()
                if route == "riven_ocr_check":
                    assert (await asyncio.wait_for(panel.riven_ocr_check(), 1))[
                        "code"
                    ] == "ocr.busy"
                cleanup = panel.close()
                assert cleanup is not None and not cleanup.done()
                await asyncio.wait_for(cancelling.wait(), 1)
                assert panel.close() is cleanup and not cleanup.done()
                release.set()
                await asyncio.wait_for(cleanup, 1)
                assert await asyncio.wait_for(request, 1) == (
                    panel._ocr_unavailable() if route.startswith("riven_ocr_") else panel._gone()
                )
            finally:
                release.set()
                if not request.done():
                    request.cancel()
                await asyncio.gather(request, return_exceptions=True)


async def test_asset_import_reserves_pack():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    panel = _panel()
    manager = panel.p.asset_packs = SimpleNamespace(
        check_local_import=Mock(return_value=SimpleNamespace(version="1")),
        rollback_pack=AsyncMock(return_value={}),
        install_pack=AsyncMock(return_value={}),
    )
    entered, release = asyncio.Event(), asyncio.Event()

    async def read():
        if not entered.is_set():
            entered.set()
            await release.wait()
        return None

    panel._query_pairs = lambda: [("pack_id", "locale-tc")]
    panel._upload_file = AsyncMock(side_effect=read)
    panel._body = AsyncMock(return_value={"pack_id": "locale-tc"})
    first = asyncio.create_task(panel.asset_pack_import())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        for action in (
            panel.asset_pack_import,
            panel.asset_pack_rollback,
            panel.asset_pack_install,
        ):
            assert (await action())["error"] == "operation_conflict"
        manager.rollback_pack.assert_not_awaited()
        manager.install_pack.assert_not_awaited()
        panel._upload_file.assert_awaited_once()
        panel._body.return_value = {"pack_id": "fonts-tc"}
        await panel.asset_pack_rollback()
        manager.rollback_pack.assert_awaited_once_with("fonts-tc")
    finally:
        release.set()
        await first
    panel._body.return_value = {"pack_id": "locale-tc"}
    await panel.asset_pack_rollback()
    manager.rollback_pack.assert_awaited_with("locale-tc")


async def test_close_waits_for_upload_reads():
    import threading
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    for route in ("font_upload", "theme_upload_bg", "theme_upload_logo"):
        with tempfile.TemporaryDirectory() as directory:
            for step in ("multipart", "sync_read"):
                panel = _panel()
                root = Path(directory)
                panel.p.renderer = SimpleNamespace(user_font_dir=root, reload_theme=lambda: None)
                entered = asyncio.Event()
                release = threading.Event()
                loop = asyncio.get_running_loop()

                def read(size):
                    loop.call_soon_threadsafe(entered.set)
                    if not release.wait(2):
                        raise TimeoutError("读取未收尾")
                    return b""

                async def multipart():
                    entered.set()
                    await asyncio.Event().wait()

                panel._upload_file = (
                    multipart
                    if step == "multipart"
                    else AsyncMock(return_value=SimpleNamespace(filename="upload.ttf", read=read))
                )
                request = asyncio.create_task(getattr(panel, route)())
                try:
                    await asyncio.wait_for(entered.wait(), 1)
                    cleanup = panel.close()
                    assert cleanup is not None and not cleanup.done()
                    if step == "sync_read":
                        await asyncio.sleep(0)
                        assert not request.done() and not cleanup.done()
                        release.set()
                    await asyncio.wait_for(cleanup, 1)
                    assert await asyncio.wait_for(request, 1) == panel._gone()
                    assert not panel._theme_drafts and not list(root.iterdir())
                finally:
                    release.set()
                    if not request.done():
                        request.cancel()
                    await asyncio.gather(request, return_exceptions=True)


async def test_idle_cache_expiry_and_capacity():
    import io
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from PIL import Image

    panel = _panel()
    panel.p.renderer = SimpleNamespace(reload_theme=lambda: None)
    panel.p.client.probe_data_source = AsyncMock(return_value={"ok": True, "attempts": []})
    panel._migration_plan = lambda _: {"can_apply": True}
    panel._body = AsyncMock(return_value={})
    data = io.BytesIO()
    Image.new("RGB", (8, 8)).save(data, "PNG")
    occupied, release = asyncio.Event(), asyncio.Event()

    async def upload():
        if panel._upload_file.await_count == 8:
            occupied.set()
        if panel._upload_file.await_count <= 8:
            await release.wait()
        return SimpleNamespace(read=AsyncMock(return_value=data.getvalue()))

    panel._upload_file = AsyncMock(side_effect=upload)
    loop = asyncio.get_running_loop()
    schedule = loop.call_later
    now = 1000
    alarms = {}

    def call_later(delay, callback, *args, **kwargs):
        handle = schedule(delay, callback, *args, **kwargs)
        if getattr(callback, "__self__", None) is panel:
            alarms[handle] = now + delay, callback, args
        return handle

    def advance(seconds):
        nonlocal now
        now += seconds
        for handle, (deadline, callback, args) in list(alarms.items()):
            if deadline <= now and not handle.cancelled():
                handle.cancel()
                callback(*args)

    with (
        _patch.object(panel, "_monotonic", lambda: now),
        _patch.object(loop, "call_later", call_later),
    ):
        pending = asyncio.gather(*(panel.theme_upload_bg() for _ in range(8)))
        try:
            await asyncio.wait_for(occupied.wait(), 1)
            assert (await panel.theme_upload_logo()).get("code") == "appearance.draft_capacity"
        finally:
            release.set()
            uploaded = await pending
        versions = [row["draft"] for row in uploaded]
        assert (await panel.theme_upload_logo()).get("code") == "appearance.draft_capacity"
        assert set(versions) == set(panel._theme_drafts) and panel._upload_file.await_count == 8
        panel._body.return_value = {"tokens": versions[:1]}
        await panel.theme_draft_release()
        assert "draft" in await panel.theme_upload_logo()
        assert "token" in await panel.vision_migration_prepare()
        panel._compare_jobs["draft"] = {"state": "ready", "expires": now + 100}
        panel._body.return_value = {"token": "draft"}
        assert (await panel.vision_compare_release())["released"]
        panel._body.return_value = {"target": "market"}
        assert (await panel.conntest())["ok"]
        advance(30)
        assert not panel._data_test_cache and panel._migration_previews and panel._compare_results
        advance(150)
        assert not panel._migration_previews and panel._compare_results
        advance(420)
        assert not panel._compare_results and panel._theme_drafts
        advance(1200)
        assert not panel._theme_drafts
        assert not any(not handle.cancelled() for handle in alarms)
        assert "draft" in await panel.theme_upload_bg()
        panel.close()
        assert not any(not handle.cancelled() for handle in alarms)


async def test_font_cache_after_replacement():
    from types import SimpleNamespace
    from unittest.mock import Mock

    with tempfile.TemporaryDirectory() as directory:
        panel = _panel()
        root = Path(directory)
        renderer = SimpleNamespace(user_font_dir=root)
        target = root / "selected.ttf"
        probe = Mock(return_value={"name": "family"})
        with (
            _patch.object(_R, "pick_cjk_face", probe),
            _patch.object(_R._Fonts, "PACKED", []),
            _patch.object(_R._Fonts, "SYSTEM", []),
        ):
            for size in range(1, 5):
                target.write_bytes(b"f" * size)
                assert panel._font_library(renderer)[0]["family"] == "family"
                panel._font_library(renderer)
                assert probe.call_count == size and len(panel._font_info) == 1
            target.unlink()
            assert not panel._font_library(renderer) and not panel._font_info


async def test_font_url_and_flare_receipts():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    with tempfile.TemporaryDirectory() as directory:
        panel = _panel()
        panel.p.renderer = SimpleNamespace(user_font_dir=Path(directory))
        panel.p.cfg = {"allow_private_urls": True}
        panel._import_worker = AsyncMock()
        panel._fonts_state = dict
        marker = "private-fixture"
        for url in (
            {"path": "font.ttf"},
            "https://example.invalid:bad/font.ttf",
            f"https://user:{marker}@example.invalid/font.ttf",
            "https://example.invalid/" + "a" * 8200 + ".ttf",
        ):
            panel._body = AsyncMock(return_value={"url": url})
            result = await panel.font_import_url()
            assert result["code"] == "fonts.invalid_url" and marker not in str(result)
        panel._import_worker.assert_not_called()
        url = f"https://example.invalid/font.ttf?signature={marker}"
        panel._body.return_value = {"url": url}
        assert (await panel.font_import_url())["started"]
        await panel._font_task
        panel._import_worker.assert_awaited_once_with(panel.p.renderer, "font.ttf", url)
        client = panel.p.client
        client._flare_urls = [f"https://user:{marker}@example.invalid/{marker}/v1?q={marker}"]
        panel._body.return_value = {"target": "flare"}
        for reachable in (True, False):
            client._reach = reachable
            result = await panel.conntest()
            assert result["ok"] == reachable and marker not in str(result)
            assert "https://example.invalid" in result["detail"]


for _regression in (
    test_closed_write_boundaries,
    test_refresh_stops_on_close,
    test_panel_public_failures,
    test_request_and_field_types,
    test_sync_uploads_and_limits,
    test_font_download_readiness,
    test_font_job_terminal_failure,
    test_theme_reload_rollback,
    test_close_drains_pending_operations,
    test_asset_import_reserves_pack,
    test_close_waits_for_upload_reads,
    test_idle_cache_expiry_and_capacity,
    test_font_cache_after_replacement,
    test_font_url_and_flare_receipts,
):
    asyncio.run(_regression())
    check(_regression.__name__, True)

_language_dialog_chrome()


if fails:
    print(f"✗ {fails} 项失败")
    sys.exit(1)
print("✓ 全部通过")
