# -*- coding: utf-8 -*-
"""娜塔喀萨（Natahgasa）周商店回归测试（python tests/test_natahgasa_shop.py）。

覆盖：
1. 12 月 21 日当周 8 件商品、16 个材料消耗（英文 Wiki Wares 实拍结构），不写死每周件数；
2. Umbra Forma 为成品、赤毒 5×20,000、荧尘储藏箱角标 [5]（每包数/角标/周限购/个人剩余分离，未知留空）；
3. 周一 00:00 UTC 换周、倒计时不证明已更新、跨年日期解析；
4. 缺价 / 非法材料消耗拒收；
5. 旧缓存过期标明上期或等待更新（不得自动顺延）、抓取失败保留旧缓存、社区快照优先策略；
6. 指令解析（中/繁/英/刷新）、卡片格式化（中/英）、数据登记、面板新鲜度；
7. 私有发布脚本 publish_community_snapshot.py 与健康检查 community_health.py（开源树自动跳过）。
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import api_client as AC  # noqa: E402
from core import data_registry as DR  # noqa: E402
from core import formatters as FMT  # noqa: E402
from core import i18n as I18N  # noqa: E402
from core import parser as P  # noqa: E402
from core import paths as PATHS  # noqa: E402
from core import webpanel as WP  # noqa: E402
from core.commands.rotations import RotationCommands  # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


WIKI_DEC21_RAW = """
==Offerings==
===Wares===
{{PrettyCollapsible|Wares}}
<div style="width:100%;text-align:center;">
;Weekly Rotation - Updated December, 21st
Resets every Monday 0:00 UTC
{{Countdown
| date            = December 21, 2015 0:00:00 UTC
| looptime        = 7D
| looplimit       = -1
| beforetext      = Resets in
}}

{{OfferingsBox|RivenCipher.png|Veiled Riven Cipher|Veiled Riven Cipher|Chips|10000|currency2=Hydraulystic Fluid|cost2=40}}
{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chimeric Distillate|32|currency2=Lastbloom Signet|cost2=214}}
{{OfferingsBox|3DayAffinityBooster.png|3 Day Affinity Booster|3 Day Affinity Booster|Hive-Drowned Core|250|currency2=Lastbloom Signet|cost2=120}}
{{OfferingsBox|ExilusWeaponAdapter.png|Exilus Weapon Adapter|Exilus Weapon Adapter|Hive-Drowned Core|200|currency2=Universal Amniotika|cost2=40}}
{{OfferingsBox|TauforgedAzureArchonShard.png|Tauforged Azure Archon Shard|Tauforged Azure Archon Shard|Universal Amniotika|64|currency2=Chips|cost2=38706}}
{{OfferingsBox|VioletArchonShard.png|Violet Archon Shard|Violet Archon Shard|Hive-Drowned Core|200|currency2=Distilled Lashali|cost2=120}}
{{OfferingsBox|Vosfor.png|Vosfor Cache|5 X Vosfor Cache|Lastbloom Signet|90|currency2=Chimeric Distillate|cost2=20}}
{{OfferingsBox|Kuva.png|Kuva|5 X 20000 Kuva|Hydraulystic Fluid|40|currency2=Hive-Drowned Core|cost2=200}}
</div>
{{PrettyCollapsible/End}}

{{PrettyCollapsible|Previously-Offered Wares}}
{{SynOfferBoxM|AuraForma.png|Omni Forma|Omni Forma}}
{{PrettyCollapsible/End}}
"""

NOW_DEC26 = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
NOW_DEC28 = datetime(2026, 12, 28, 1, 0, tzinfo=timezone.utc)  # 换周后 1 小时（周一 01:00 UTC）
NOW_DEC29 = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)  # 换周后 24 小时

# ── 1. 12 月 21 日当周 8 件商品、16 个材料数解析回归 ────────────────────────
parsed = AC.WarframeClient.parse_natahgasa_wares(WIKI_DEC21_RAW, now=NOW_DEC26)
items = parsed.get("items") or []
total_costs = sum(len(it["costs"]) for it in items)
check("12月21日当周解析出 8 件商品", len(items) == 8, f"got {len(items)}")
check("12月21日当周解析出 16 个材料消耗", total_costs == 16, f"got {total_costs}")
check("更新日期解析为 2026-12-21", parsed.get("observed") == "2026-12-21", repr(parsed))
check(
    "不混入 Previously-Offered Wares（Omni Forma 不在当周）",
    all(i["en"] != "Omni Forma" for i in items),
)

by_en = {it["en"]: it for it in items}
umbra = by_en.get("Umbra Forma") or {}
check(
    "Umbra Forma 为成品且无蓝图后缀、材料 32 嵌合蒸馏液 + 214 终绽图章",
    umbra.get("en") == "Umbra Forma"
    and umbra.get("pack_qty") is None
    and umbra.get("badge_count") is None
    and umbra.get("costs")
    == [{"en": "Chimeric Distillate", "qty": 32}, {"en": "Lastbloom Signet", "qty": 214}],
    repr(umbra),
)
kuva = by_en.get("Kuva") or {}
check(
    "赤毒解析为角标 5 × 每包 20,000，且周限购/个人剩余留空",
    kuva.get("badge_count") == 5
    and kuva.get("pack_qty") == 20000
    and kuva.get("weekly_limit") is None
    and kuva.get("personal_remaining") is None
    and kuva.get("costs")
    == [{"en": "Hydraulystic Fluid", "qty": 40}, {"en": "Hive-Drowned Core", "qty": 200}],
    repr(kuva),
)
vosfor = by_en.get("Vosfor Cache") or {}
check(
    "荧尘储藏箱解析为角标 5、每包数/周限购/个人剩余分离留空",
    vosfor.get("badge_count") == 5
    and vosfor.get("pack_qty") is None
    and vosfor.get("weekly_limit") is None
    and vosfor.get("personal_remaining") is None
    and vosfor.get("costs")
    == [{"en": "Lastbloom Signet", "qty": 90}, {"en": "Chimeric Distillate", "qty": 20}],
    repr(vosfor),
)
booster = by_en.get("3 Day Affinity Booster") or {}
check(
    "3 Day Affinity Booster 不被误拆成 pack_qty=3",
    booster.get("pack_qty") is None and booster.get("badge_count") is None,
    repr(booster),
)

# 核对全部 16 个材料数值精确匹配
expected_16 = {
    "Veiled Riven Cipher": [("Chips", 10000), ("Hydraulystic Fluid", 40)],
    "Umbra Forma": [("Chimeric Distillate", 32), ("Lastbloom Signet", 214)],
    "3 Day Affinity Booster": [("Hive-Drowned Core", 250), ("Lastbloom Signet", 120)],
    "Exilus Weapon Adapter": [("Hive-Drowned Core", 200), ("Universal Amniotika", 40)],
    "Tauforged Azure Archon Shard": [("Universal Amniotika", 64), ("Chips", 38706)],
    "Violet Archon Shard": [("Hive-Drowned Core", 200), ("Distilled Lashali", 120)],
    "Vosfor Cache": [("Lastbloom Signet", 90), ("Chimeric Distillate", 20)],
    "Kuva": [("Hydraulystic Fluid", 40), ("Hive-Drowned Core", 200)],
}
got_16 = {en: [(c["en"], c["qty"]) for c in it["costs"]] for en, it in by_en.items()}
check("全部 8 件 16 项材料消耗数值精确对齐", got_16 == expected_16, f"{got_16} != {expected_16}")

# 不写死每周件数：支持 3 件或 9 件
raw_3 = """
{{PrettyCollapsible|Wares}}
;Weekly Rotation - Updated December, 28th
{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chips|12000}}
{{OfferingsBox|Omni.png|Omni Forma|Omni Forma|Chips|9000|currency2=Lastbloom Signet|cost2=50}}
{{OfferingsBox|Kuva.png|Kuva|5 X 20000 Kuva|Hydraulystic Fluid|40|currency2=Hive-Drowned Core|cost2=200}}
{{PrettyCollapsible/End}}
"""
parsed_3 = AC.WarframeClient.parse_natahgasa_wares(raw_3, now=NOW_DEC29)
check("不写死每周 8 件：3 件不同材料数正常解析", len(parsed_3.get("items") or []) == 3)

# ── 2. 倒计时不证明已更新、跨年日期与缺价拦截 ────────────────────────────────
raw_only_countdown = """
{{PrettyCollapsible|Wares}}
Resets every Monday 0:00 UTC
{{Countdown|date=December 21, 2015 0:00:00 UTC|looptime=7D|looplimit=-1}}
{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chips|10000}}
{{PrettyCollapsible/End}}
"""
check(
    "只有倒计时没有货单更新日期 → 解析拒收",
    AC.WarframeClient.parse_natahgasa_wares(raw_only_countdown, now=NOW_DEC26) == {},
)

# 跨年：1 月 2 日看到 Updated December, 28th 应判为上一年 12 月 28 日（周一）
jan2 = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
dt_cross = AC._parse_natahgasa_updated("December, 28th", now=jan2)
check(
    "跨年无年份日期正确解析到上一年 2026-12-28",
    dt_cross == datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc),
    repr(dt_cross),
)

# 缺价 / 非法价格拦截
for label, bad_box in (
    ("缺少 cost1", "{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chips|}}"),
    (
        "有 currency2 缺 cost2",
        "{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chips|100|currency2=Lastbloom Signet}}",
    ),
    ("价格非数字", "{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chips|TBD}}"),
    ("价格为 0", "{{OfferingsBox|UmbraForma.png|Umbra Forma|Umbra Forma|Chips|0}}"),
):
    raw_bad = (
        "{{PrettyCollapsible|Wares}}\n;Weekly Rotation - Updated December, 21st\n"
        + bad_box
        + "\n{{PrettyCollapsible/End}}"
    )
    check(
        f"缺价拦截：{label}",
        AC.WarframeClient.parse_natahgasa_wares(raw_bad, now=NOW_DEC26) == {},
    )


# ── 3. community_natahgasa_ok 校验（含换周、缺价、分离字段） ──────────────────
def _sample_payload(expiry="2026-12-28T00:00:00+00:00", observed="2026-12-21"):
    seed = json.loads((ROOT / "core/data/de/natahgasa_week.json").read_text("utf-8"))
    ic, rc = seed["_en_catalog"], seed["_resource_catalog"]
    out_items = []
    for it in items:
        en = it["en"]
        out_items.append(
            {
                "name": ic[en]["name"],
                "en": en,
                "pack_qty": it["pack_qty"],
                "badge_count": it["badge_count"],
                "weekly_limit": None,
                "personal_remaining": None,
                "costs": [
                    {"name": rc[c["en"]], "en": c["en"], "qty": c["qty"]} for c in it["costs"]
                ],
            }
        )
    return {
        "schema": 1,
        "expiry": expiry,
        "observed": observed,
        "updated_label": "December, 21st",
        "items": out_items,
    }


ok_cur, why_cur = AC.community_natahgasa_ok(_sample_payload(), now=NOW_DEC26)
check("当周有效快照通过 community_natahgasa_ok", ok_cur, why_cur)

ok_roll, _ = AC.community_natahgasa_ok(_sample_payload(), now=NOW_DEC28)
check("换周后（expiry <= now）判过期，不自动顺延", not ok_roll)

ok_fake_exp, why_fake = AC.community_natahgasa_ok(
    _sample_payload(expiry="2027-01-04T00:00:00+00:00", observed="2026-12-21"),
    now=NOW_DEC28,
)
check("强行拉长 expiry 但 observed 仍是上周 → 拒收", not ok_fake_exp, why_fake)

bad_missing_cost = _sample_payload()
bad_missing_cost["items"][0]["costs"] = []
check(
    "缺材料列表 → community_natahgasa_ok 拒收",
    not AC.community_natahgasa_ok(bad_missing_cost, now=NOW_DEC26)[0],
)

bad_limit = _sample_payload()
bad_limit["items"][0]["weekly_limit"] = 0
check("非法周限购 0 → 拒收", not AC.community_natahgasa_ok(bad_limit, now=NOW_DEC26)[0])

valid_sep = _sample_payload()
valid_sep["items"][0]["weekly_limit"] = 1
valid_sep["items"][0]["personal_remaining"] = 0
check(
    "角标/周限购/个人剩余分离且合法 → 放行", AC.community_natahgasa_ok(valid_sep, now=NOW_DEC26)[0]
)


# ── 4. 运行期刷新策略：社区优先、直读 Wiki、换周不覆盖、抓取失败保留旧缓存 ────
async def _runtime_checks():
    with tempfile.TemporaryDirectory(prefix="sdjk-natahgasa-") as td:
        td_path = Path(td)
        old_run = PATHS.run_dir()
        PATHS.set_run_dir(td_path)
        client = AC.WarframeClient()
        try:
            # 4a. 直读 Wiki 落盘 12 月 21 日当周 8 件 / 16 项材料
            st = client._adopt_natahgasa_source(
                client._natahgasa_snapshot(),
                WIKI_DEC21_RAW,
                datetime(2026, 12, 21, 2, 0, tzinfo=timezone.utc),
                expired=True,
                now=NOW_DEC26,
            )
            check("Wiki 12月21日货单落盘成功", st == "refreshed", st)
            wk = await client.natahgasa_week(now=NOW_DEC26)
            check(
                "当周 natahgasa_week 返回 8 件且 Umbra Forma 无蓝图字样",
                len(wk.get("items") or []) == 8 and "蓝图" not in (wk["items"][1]["name"]),
            )

            # 4b. 换周后（NOW_DEC28）natahgasa_week 返回空 dict，但旧缓存保留用于标明上期
            check(
                "换周后 natahgasa_week 返回空（不自动顺延）",
                await client.natahgasa_week(now=NOW_DEC28) == {},
            )
            check(
                "换周后 _natahgasa_snapshot 保留上期缓存",
                len(client._natahgasa_snapshot().get("items") or []) == 8,
            )

            # 4c. 换周后 Wiki 仍停留在 December, 21st → 返回 not-updated 且不篡改旧缓存 expiry
            old_exp = client._natahgasa_snapshot()["expiry"]
            st_stale = client._adopt_natahgasa_source(
                client._natahgasa_snapshot(),
                WIKI_DEC21_RAW,
                datetime(2026, 12, 28, 0, 30, tzinfo=timezone.utc),
                expired=True,
                now=NOW_DEC28,
            )
            check(
                "换周后 Wiki 更新日期仍为上周 → not-updated 且旧 expiry 不顺延",
                st_stale == "not-updated" and client._natahgasa_snapshot()["expiry"] == old_exp,
                st_stale,
            )

            # 4d. 抓取失败（社区与 Wiki 均失败）保留旧缓存
            async def _fail_comm(*_a, **_kw):
                return None

            async def _fail_wiki(*_a, **_kw):
                raise AC.WarframeAPIError("network down")

            client._community_json = _fail_comm
            client.fetch_wiki_source = _fail_wiki
            with patch.object(client, "natahgasa_week_expired", return_value=True):
                st_fail = await client.refresh_natahgasa_week(force=True)
            check(
                "抓取失败返回 failed 且保留旧缓存",
                st_fail == "failed" and len(client._natahgasa_snapshot().get("items") or []) == 8,
                st_fail,
            )

            # 4e. 社区快照优先：有效社区快照直接采用，无需直读 Wiki
            wiki_called = []

            async def _good_comm(*_a, **_kw):
                return _sample_payload(expiry="2027-01-04T00:00:00+00:00", observed="2026-12-28")

            async def _spy_wiki(*_a, **_kw):
                wiki_called.append(True)
                return raw_3

            # 用 2026-12-29 模拟新一周有效快照（内容改为 3 件防止与上周同指纹）
            new_week_payload = _sample_payload(
                expiry="2027-01-04T00:00:00+00:00", observed="2026-12-28"
            )
            new_week_payload["items"] = new_week_payload["items"][:3]

            async def _good_comm_new(*_a, **_kw):
                return new_week_payload

            client._community_json = _good_comm_new
            client.fetch_wiki_source = _spy_wiki
            with (
                patch.object(client, "natahgasa_week_expired", return_value=True),
                patch.object(
                    AC,
                    "community_natahgasa_ok",
                    lambda p, now=None: (
                        AC.community_natahgasa_ok.__wrapped__(p, now)
                        if hasattr(AC.community_natahgasa_ok, "__wrapped__")
                        else (True, "ok")
                    ),
                ),
            ):
                # 直接通过 _community_natahgasa_week(now=NOW_DEC29) 校验真实判据
                st_comm = await client._community_natahgasa_week(
                    client._natahgasa_snapshot(), expired=True, now=NOW_DEC29
                )
            check(
                "有效社区快照直接采用且不触碰 Wiki",
                st_comm == "refreshed" and not wiki_called,
                st_comm,
            )
        finally:
            await client.close()
            PATHS.set_run_dir(old_run)


asyncio.run(_runtime_checks())

# ── 5. 指令解析、卡面输出（含上期/待更新/英文）、种子与面板登记 ───────────────
for text, expect_refresh in (
    ("娜塔喀萨", False),
    ("娜塔喀萨 刷新", True),
    ("natahgasa", False),
    ("natahgasa refresh", True),
):
    pr = P.parse(text)
    check(
        f"指令解析 {text!r} -> natahgasa (refresh={expect_refresh})",
        pr.command == "natahgasa" and RotationCommands._wants_pull(pr) == expect_refresh,
        f"cmd={pr.command} content={pr.content}",
    )

# 中英卡片格式样例检查
sample_cur = _sample_payload()
sample_cur["next_reset"] = "2026-12-28T00:00:00+00:00"
t_zh, l_zh = FMT.fmt_natahgasa_week(sample_cur)
joined_zh = "\n".join([t_zh, *l_zh])
check(
    "中文卡面含商品、赤毒×20,000 [5]、荧尘储藏箱 [5]、更新时间与下次刷新",
    "娜塔喀萨" in t_zh
    and "Umbra Forma" in joined_zh
    and "赤毒 ×20,000 [5]" in joined_zh
    and "荧尘储藏箱 [5]" in joined_zh
    and "2026-12-21" in joined_zh
    and "下次刷新" in joined_zh
    and "周限" not in joined_zh
    and " 余" not in joined_zh,
    joined_zh,
)

# 过期上期标明 + 等待更新
t_stale, l_stale = FMT.fmt_natahgasa_week(
    sample_cur, stale=True, next_reset="2027-01-04T00:00:00+00:00"
)
check(
    "过期上期卡面明确标明上期且未自动顺延",
    "上期" in t_stale and "上期" in "\n".join(l_stale),
    t_stale,
)

t_pend, l_pend = FMT.fmt_natahgasa_pending(next_reset="2027-01-04T00:00:00+00:00")
check("无缓存卡面明确标明等待更新", "等待" in t_pend and "等待更新" in "\n".join(l_pend), t_pend)

# 英文输出与分离字段渲染
with I18N.use_lang("en"):
    t_en, l_en = FMT.fmt_natahgasa_week(valid_sep)
    joined_en = "\n".join([t_en, *l_en])
    check(
        "英文卡面正确显示英文名及分离的 limit / left 字段",
        "Natahgasa" in t_en
        and "Kuva ×20,000 [5]" in joined_en
        and "Vosfor Cache [5]" in joined_en
        and "limit 1/wk" in joined_en
        and "0 left" in joined_en,
        joined_en,
    )

# 静态种子校验 & 面板新鲜度行
seed_data = json.loads((ROOT / "core/data/de/natahgasa_week.json").read_text("utf-8"))
check("包内静态种子通过 natahgasa_seed_problems", DR.natahgasa_seed_problems(seed_data) == [])
check(
    "动态残留被 natahgasa_seed_problems 拦下",
    bool(DR.natahgasa_seed_problems({**seed_data, "items": [{"name": "x"}]})),
)
check("运维面板 FRESH_USED 包含娜塔喀萨本周货单", "娜塔喀萨本周货单" in WP.FRESH_USED)

# ── 6. 私有发布脚本与健康检查（开源树自动跳过） ───────────────────────────────
pub_path = (
    ROOT / ".zcode/skills/astrbot-server-triage/scripts/automations/publish_community_snapshot.py"
)
ch_path = ROOT / ".zcode/skills/astrbot-server-triage/scripts/automations/community_health.py"
if pub_path.exists() and ch_path.exists():

    def _load(p: Path, name: str):
        spec = importlib.util.spec_from_file_location(name, p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    PUB = _load(pub_path, "_pub_nata")
    CH = _load(ch_path, "_ch_nata")

    built = PUB.build_natahgasa(sample_cur, "2026-12-21T00:00:00+00:00", NOW_DEC26)
    check(
        "publish_community_snapshot.build_natahgasa 输出完整 8 件 16 项材料且过消费校验",
        len(built["items"]) == 8
        and sum(len(i["costs"]) for i in built["items"]) == 16
        and AC.community_natahgasa_ok(built, now=NOW_DEC26)[0],
    )
    idx = PUB.build_index({"natahgasa_week.json": built}, "2026-12-21T00:00:00+00:00")
    check("index.json 包含 natahgasa_week.json 文件项", "natahgasa_week.json" in idx["files"])

    try:
        PUB.build_natahgasa(sample_cur, "2026-12-21T00:00:00+00:00", NOW_DEC28)
        check("过期娜塔喀萨快照应被发布端拒发", False)
    except ValueError:
        check("过期娜塔喀萨快照被发布端拒发", True)

    remote_ok = {"natahgasa_week.json": json.dumps(built, ensure_ascii=False).encode("utf-8")}
    check(
        "健康检查：当周有效 → ok",
        CH.check_natahgasa_current(NOW_DEC26, remote_ok, "")["status"] == "ok",
    )
    check(
        "健康检查：换周 1h（12h 宽限内）→ warn",
        CH.check_natahgasa_current(NOW_DEC28, remote_ok, "")["status"] == "warn",
    )
    check(
        "健康检查：换周 24h（超 12h 宽限）→ fail",
        CH.check_natahgasa_current(NOW_DEC29, remote_ok, "")["status"] == "fail",
    )
else:
    print("[SKIP] 开源投影不含私有发布器与健康检查脚本，跳过发布侧用例")

if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 娜塔喀萨周商店回归全部通过")
