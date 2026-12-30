# -*- coding: utf-8 -*-
"""仲裁（Arbitration）排期推算 —— 查询指令与「蹲 仲裁」推送共用一份实现。

数据源（`arbi.wf.wiki`，社区维护、非官方）：
  · ``arbys.schedule.v2.json``  逐小时**确定性**排期（``seq`` 索引表 + ``nodes`` 键表）
  · ``arbys.nodes.zh.json``     节点中文名 / 星球 / 任务类型 / 派系
  · ``tierlist.default.json``   站点评级（S / A+ / A / A- / B / C）
  · ``core/data/arb_ratings.json``  **本地静态种子**：社区实测中位数 → 档位
    （构建期由 ``scripts/build_arb_ratings.py`` 从该站**排行榜**聚合；口径见该脚本）

★ 评级的**三级回落**（2026-10-04 起）：arbi tierlist（有）→ 社区实测档（有）→ 未评级。
  arbi 优先 —— 官方 16 个评级（含 C 档）原样保留，实测只补空白（覆盖率 16 → 65/88）。
  ★ 两套**不是同一把尺子**（tierlist 偏「上限/潜力」，中位数是「典型水平」，
  2026-10-04 实测一致率仅 2/16）⇒ 卡片上标注来源，冲突不暴露。

★ 本模块存在的理由（2026-09-19 玩家反馈「蹲 仲裁 高效 永久」没生效）：
10o.io 停摆后 ``client.arbitration()`` **恒抛** ``WarframeAPIError``，
查询指令早已改用 arbi.wf.wiki 推算；但推送侧仍在调那个恒抛接口、并用
``except WarframeAPIError: pass`` 静默吞掉 —— 于是「蹲 仲裁」**永远不会推**。
现在两边共用本模块，避免再次漂移。
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timezone
from typing import Optional

from . import paths
from .api_client import WarframeAPIError
from .display_time import format_time
from .ui_messages import ui

BASE = "https://arbi.wf.wiki/data/"
TABLE_TTL = 7 * 86400
MEASURED_FILE = "arb_ratings.json"  # core/data 下的实测种子（构建期生成，不联网）

# 评级别名 -> arbi 的 tier 取值（与仲裁查询指令同一套口径）
RATING = {"高效": ("S", "A+", "A"), "传奇": ("S",)}

_MEASURED: Optional[dict] = None


def load_measured() -> dict:
    """读「社区实测中位数」表（``core/data/arb_ratings.json``）。

    ★ 静态种子：缺失/损坏一律返回 ``{}``（评级退化为「未评级」，不影响排期）。
    """
    global _MEASURED
    if _MEASURED is None:
        try:
            # ★ 2026-10-16：走 paths.read_path —— 社区快照（bot-data）刷新后写在运行目录，优先于包内种子
            p = paths.read_path(MEASURED_FILE)
            rows = json.loads(p.read_text(encoding="utf-8")).get("nodes")
            _MEASURED = {k: v for k, v in rows.items() if isinstance(v, dict)}
        except Exception:  # noqa: BLE001 - 种子缺失不致命
            _MEASURED = {}
    return _MEASURED


def reset_measured() -> None:
    """社区快照换新后清缓存（下次 load_measured 重读）。"""
    global _MEASURED
    _MEASURED = None


def measured_updated() -> str:
    """当前生效的实测表日期（``_updated``；运行目录优先）。"""
    try:
        return str(
            json.loads(paths.read_path(MEASURED_FILE).read_text(encoding="utf-8")).get("_updated")
            or ""
        )
    except Exception:  # noqa: BLE001
        return ""


def measured_of(key: str) -> dict:
    """该节点的实测记录（``median`` / ``tier`` / ``n``；没有返回 ``{}``）。"""
    return load_measured().get(key) or {}


def merge_measured_tiers(tier_of: dict, measured: Optional[dict] = None) -> dict:
    """三级回落：arbi tierlist（有）→ 社区实测档（有）→ 原样（未评级）。

    ★ **arbi 优先**：官方有评级就原样保留（含 C 档），实测只补空白。
    ★ **不删键**：返回值保留传入的全部键（未评级节点的「未评级」语义由调用方处理）
      —— ``node_cells`` 的列对齐依赖「不丢空串」的不变量，别在这里删键。
    """
    m = load_measured() if measured is None else measured
    out = dict(tier_of)
    for k, v in m.items():
        if out.get(k, "") in ("", "未评级") and v.get("tier"):
            out[k] = v["tier"]
    return out


_ARBI_ONLY: dict = {}


def tier_source(key: str, tier_of: dict) -> str:
    """档位来源：``"arbi"``（官方 tierlist 覆盖）/ ``"measured"``（本地实测补的）/ ``""``。

    ⚠️ 依赖 ``fetch_tables()`` 已跑过（它会把**回落前**的 arbi 表记进模块态）——
    卡片在 ``_arb_fetch()`` 之后立刻调用即可；单独调用只保证"非 arbi 即实测"。
    """
    tv = (tier_of.get(key) or "").strip()
    if tv in ("", "未评级"):
        return ""
    return "arbi" if _ARBI_ONLY.get(key, "") not in ("", "未评级") else "measured"


# ★ 出档门槛仍是 n≥3（scripts/build_arb_ratings.py::MIN_N），
#   但 n<5 的**实测档**在卡片上标「＊」（全角，见 LOW_MARK）、推送标「（样本少）」—— 档位照常参与筛选与订阅匹配。
#   只标实测补的档；arbi 官方 tierlist 的档不看样本数。
LOW_N = 5
LOW_MARK = "＊"  # 全角：QQ Markdown 正文里半角 * 会被当成强调，整卡退回纯文字
LOW_NOTE = f"※ 评级带「{LOW_MARK}」= 样本少：该节点社区实测不足 {LOW_N} 条记录，档位仅供参考"


def low_sample(key: str, tier_of: dict) -> bool:
    """该节点的档位是否为「样本少」的实测档（官方 tierlist 档一律 False）。"""
    if tier_source(key, tier_of) != "measured":
        return False
    n = measured_of(key).get("n") or 0
    return 0 < n < LOW_N


def tier_label(key: str, tier_of: dict) -> str:
    """显示用档位（样本少的实测档带 ``LOW_MARK``；未评级返回空串）。"""
    tv = tier_of.get(key, "")
    if not tv or tv == "未评级":
        return ""
    return tv + LOW_MARK if low_sample(key, tier_of) else tv


def tier_label_with_median(key: str, tier_of: dict) -> str:
    """显示用档位 + **社区实测每小时生息中位数（取整）**，如 ``A 612`` / ``A+* 705``。

    ★ 2026-10-22（维护者要求）：仲裁时间表在评级后带上该节点的实测中位数，让「档位相同
      但收益差很多」的节点一眼可比。
    ★ 单位 = **每小时生息** —— 与 `TIER_RANGE` 的档位阈值（S≥800 / A≥600…）同单位，
      来源 `core/data/arb_ratings.json` 的 ``median``（`scripts/build_arb_ratings.py`
      从 arbi 排行榜聚合）。
    ★ 无实测样本（没有 ``median``，例如官方 tierlist 评了级但社区没数据）的节点
      **只显示档位**；未评级仍返回空串。
    """
    tv = tier_label(key, tier_of)
    if not tv:
        return ""
    med = measured_of(key).get("median")
    try:
        m = int(round(float(med)))
    except (TypeError, ValueError):
        return tv
    return f"{tv} {m}"


# ★ 2026-10-22：仲裁时间表的图例补一句（只在带中位数的表上出现，故不并进共用的 TIER_NOTE）。
TIER_MEDIAN_NOTE = "※ 评级后的数字 = 社区实测每小时生息中位数（取整）"


# 可筛选的任务类型（中文，来源 arbi 的 missionNameZh；INFESTED 前缀会被归一化）
TYPES = (
    "生存",
    "防御",
    "镜像防御",
    "拦截",
    "挖掘",
    "叛逃",
    "资源回收",
    "回收",
    "中断",
    "歼灭",
    "捕获",
    "虚空洪流",
    "虚空覆涌",
    "虚空决战",
    "联结生存",
    "元素转换",
    "劫持",
    "追击",
    "破坏",
    "刺杀",
    "移动防御",
    "救援",
    "破坏任务",
)
# 简写 → 规范值（与查询侧同口径：回收 = 资源回收）。
# ★ 2026-10-16（第十五批 A1）：此前 parse_rule 把「回收」原样放进集合，而 mission_of() 归一后是
#   「资源回收」⇒ `蹲 仲裁 回收` 永远 match 不上、永不推送。
TYPE_ALIAS = {"回收": "资源回收"}
# ★ 2026-10-16（维护者要求）：仲裁卡上凡出现评级，下方都标评分范围 —— 三张卡共用这一句，阈值改了只改这里。
#   范围与 scripts/build_arb_ratings.py::TIERS 一致（F 放宽到 <450 为维护者 10-16 口径）。
#   「＜」用全角：半角 < 会被 QQ Markdown 正文的 HTML 保护拦下，整卡退回纯文字。
TIER_RANGE = "S≥800 / A+≥700 / A≥600 / A-≥450 / F＜450（每小时生息）"
TIER_NOTE = ui("arbi.rating_note", "zh")
TYPES_STR = (
    "生存 / 防御 / 镜像防御 / 拦截 / 挖掘 / 叛逃 / 回收 / 中断 / "
    "歼灭 / 捕获 / 虚空洪流 / 虚空覆涌 / 虚空决战 / 联结生存 / 元素转换"
)


def mission_of(node: dict) -> str:
    """归一化 arbi 的任务类型中文名。

    该站把 Infested Salvage 写作「INFESTED 资源回收」，筛选时统一成「资源回收」。
    """
    mt = (node.get("missionNameZh") or "").strip()
    if mt.upper().startswith("INFESTED "):
        mt = mt[9:].strip()
    return mt or "?"


# arbi 的 factionNameZh 只有中系派系写了中文（奥罗金 / 低语者），其余是英文
# （Infestation / Grineer / Corpus）。DE 官方简中**不翻译**派系名，所以这里只把
# 它的英文用词对齐到官方写法。
_FACTION_FIX = {"Infestation": "Infested"}


def faction_of(node: dict) -> str:
    """仲裁节点派系名（显示用，与国际服官方写法一致）。"""
    raw = (node.get("factionNameZh") or "").strip()
    return _FACTION_FIX.get(raw, raw) if raw else ""


def node_zh(key, n):
    from .de_worldstate import nodes_zh

    row = nodes_zh().get(key) or {}
    if row.get("system") in ("火星", "水星", "死之阋神星"):
        return row["name"], row["system"]
    return n.get("nameZh") or "?", n.get("systemNameZh") or ""


def node_line(nodes: dict, key: str, tier_of: dict) -> str:
    """把节点渲染成一行：节点（星球） · 类型 · 派系 · 评级。

    ★ 刻意**不显示敌人等级区间**（``minEnemyLevel``）：很多用户看到「Lv 6-11」
    会以为和「高效 / 传奇」筛选是一回事，反而起干扰（见 main 里的同款说明）。
    """
    n = nodes.get(key) or {}
    name, system = node_zh(key, n)
    mtype = mission_of(n)
    fac = faction_of(n)
    tv = tier_label(key, tier_of)
    parts = [f"{name}（{system}）" if system else name, mtype, fac]
    head = " · ".join(p for p in parts if p)
    return f"{head}　[{tv}]" if tv else head


def node_cells(nodes: dict, key: str, tier_of: dict, *, with_median: bool = False) -> list[str]:
    """节点 → **分列单元格**：[节点（星球）, 类型, 派系, [评级]]（评级可缺省）。

    ★ 2026-09-27：仲裁排期卡改走渲染层的列对齐（按全角空格切列），需要「一格一
    字段」；`node_line()` 保留给「当前仲裁」卡的单行内联写法，两者同源。
    ⚠️ **不丢空串**：字段缺失时保留空单元格，否则它后面的列会整体串位。
    """
    n = nodes.get(key) or {}
    name, system = node_zh(key, n)
    # ★ 2026-10-22：`with_median=True` 时评级列带社区实测中位数（`A 612`）——
    #   「仲裁」卡的「下一小时 / 下次高效」两行要它；排期卡（多列表格）不传，保持原样。
    tv = tier_label_with_median(key, tier_of) if with_median else tier_label(key, tier_of)
    cells = [f"{name}（{system}）" if system else name, mission_of(n), faction_of(n)]
    if tv:
        cells.append(f"[{tv}]")
    return cells


def next_efficient(sched: dict, tier_of: dict, from_idx: int):
    """从 `from_idx` 起（含）往后找**第一个**评级 ∈ `RATING["高效"]`（S / A+ / A）的场次。

    与「仲裁 高效」筛选**同一口径**（同一张 `RATING` 表、同一份 `tier_of`）。
    Returns: ``(下标, 节点 key)``；排期内找不到返回 ``None``。
    ★ 2026-10-22：「仲裁」卡新增「下次高效」行用。
    """
    eff = set(RATING["高效"])
    seq = sched.get("seq") or []
    keys = sched.get("nodes") or []
    for i in range(max(0, from_idx), len(seq)):
        k = keys[seq[i]] if seq[i] < len(keys) else ""
        if k and (tier_of.get(k) or "").strip() in eff:
            return i, k
    return None


def _validate_schedule(sched) -> None:
    def invalid(field):
        return WarframeAPIError(ui("arbi.invalid_data", field=field))

    if not isinstance(sched, dict):
        raise invalid("schedule")
    start, step = sched.get("startTs"), sched.get("stepSec", 3600)
    if type(start) not in (int, float) or start < 0:
        raise invalid("startTs")
    if type(step) not in (int, float) or step <= 0:
        raise invalid("stepSec")
    nodes, seq = sched.get("nodes"), sched.get("seq")
    if (
        not isinstance(nodes, list)
        or not nodes
        or not all(isinstance(k, str) and k.strip() for k in nodes)
    ):
        raise invalid("nodes")
    if (
        not isinstance(seq, list)
        or not seq
        or any(type(idx) is not int or not 0 <= idx < len(nodes) for idx in seq)
    ):
        raise invalid("seq")
    try:
        end = start + step * len(seq)
        datetime.fromtimestamp(end, timezone.utc)
        if end <= start:
            raise invalid("stepSec")
    except (OSError, OverflowError, ValueError) as exc:
        raise invalid("startTs / stepSec") from exc


def _validate_nodes(payload) -> None:
    if not isinstance(payload, dict):
        raise WarframeAPIError(ui("arbi.invalid_data", field="nodes"))
    nodes = payload.get("nodes")
    if nodes is not None and not isinstance(nodes, dict):
        raise WarframeAPIError(ui("arbi.invalid_data", field="nodes"))


async def fetch_tables(client) -> tuple[dict, dict, dict]:
    """拉三张表：排期序列 / 节点中文表 / 站点评级。返回 (sched, nodes, tier_of)。

    ★ ``tier_of`` 已做**三级回落**（arbi tierlist → 本地社区实测档 → 未评级）：
    查询卡、排期卡与「蹲 仲裁」筛选共用这一份，避免各算各的。
    """
    cache = getattr(client, "reference_tables", None)

    async def read(key, file, validate, **policy):
        async def fetch():
            return await client._fetch_json(
                BASE + file, ttl=0 if cache else TABLE_TTL, validator=validate
            )

        if cache is None:
            return await fetch()
        return await cache.get(key, TABLE_TTL, fetch, validate, **policy)

    def covers(row, now):
        return row["startTs"] <= now < schedule_end(row)

    def validate_nodes(row):
        _validate_nodes(row)
        if not row.get("nodes") or not all(isinstance(v, dict) for v in row["nodes"].values()):
            raise WarframeAPIError(ui("arbi.invalid_data", field="nodes"))

    def validate_tier(row):
        if not isinstance(row, dict) or not isinstance(row.get("tierBuckets"), dict):
            raise WarframeAPIError(ui("arbi.invalid_data", field="tierBuckets"))

    async def ratings():
        try:
            return await read("arb-ratings", "tierlist.default.json", validate_tier)
        except Exception:  # 评级来源暂不可用时沿用本地实测档。
            return {}

    # 三张表没有先后依赖。有效排期到期后先返回旧表并复核，越过最后一场则禁止使用。
    sched, node_table, tier = await asyncio.gather(
        read(
            "arb-schedule",
            "arbys.schedule.v2.json",
            _validate_schedule,
            usable=covers,
            max_age=float("inf"),
        ),
        read("arb-nodes", "arbys.nodes.zh.json", validate_nodes),
        ratings(),
    )
    nodes = node_table.get("nodes") or {}
    buckets = tier.get("tierBuckets") if isinstance(tier, dict) else None
    tier_of = {
        node: grade
        for grade, entries in (buckets.items() if isinstance(buckets, dict) else ())
        if isinstance(entries, list)
        for node in entries
        if isinstance(node, str) and node
    }
    _ARBI_ONLY.clear()
    _ARBI_ONLY.update(tier_of)  # 供 tier_source() 区分「官方 / 实测」
    return sched, nodes, merge_measured_tiers(tier_of)


class ScheduleExpired(Exception):
    """给定时刻超出排期表覆盖范围（表已到期 / 尚未开始）。"""

    def __init__(self, end_ts: float, start_ts: float = 0.0):
        self.end_ts = end_ts
        self.start_ts = start_ts
        super().__init__(f"arbi schedule covers [{start_ts}, {end_ts})")


def schedule_end(sched: dict) -> float:
    """排期表覆盖到的最后时刻（epoch 秒，开区间）。"""
    return sched["startTs"] + len(sched["seq"]) * sched.get("stepSec", 3600)


def expired_hint(sched: dict) -> str:
    """排期表到期时给用户看的提示。"""
    end = format_time(schedule_end(sched), "%Y-%m-%d %H:%M")
    return ui("arbi.schedule_expired", end=end)


def next_switch(ts: Optional[float] = None, sched: Optional[dict] = None) -> float:
    """下一次仲裁换场的时刻（epoch 秒）。

    仲裁每小时整点轮换（排期表 ``stepSec`` = 3600、``startTs`` 对齐整点）；
    给了 ``sched`` 就按表的起点/步长算，否则按整点算（不联网，供「时效」卡用）。
    """
    now = time.time() if ts is None else ts
    start = (sched or {}).get("startTs", 0)
    step = (sched or {}).get("stepSec", 3600) or 3600
    return start + (int((now - start) // step) + 1) * step


def key_at(sched: dict, ts: Optional[float] = None) -> tuple[str, int, float, float]:
    """给定时刻的仲裁节点 key。

    ★ 2026-10-11：超出排期表覆盖范围时**抛 ScheduleExpired**（旧写法 ``% len(seq)``
    回绕到表头 ⇒ 表到期（约 2029-10）后会静默给出几年前的场次）。

    Returns:
        ``(key, idx, start_ts, step)`` —— ``idx`` 用于算「下一小时」。
    """
    seq = sched["seq"]
    start = sched["startTs"]
    step = sched.get("stepSec", 3600)
    stamp = time.time() if ts is None else ts
    end = schedule_end(sched)
    if not start <= stamp < end:
        raise ScheduleExpired(end, start)
    idx = int((stamp - start) // step)
    if idx >= len(seq):  # 亚秒步长在表尾的浮点舍入。
        raise ScheduleExpired(end, start)
    return sched["nodes"][seq[idx]], idx, start, step


def slot(sched: dict, nodes: dict, tier_of: dict, ts: Optional[float] = None) -> dict:
    """当前场次信息（推送与「仲裁」指令共用口径）。"""
    key, idx, start, step = key_at(sched, ts)
    n = nodes.get(key) or {}
    name, system = node_zh(key, n)
    seq = sched["seq"]
    nxt_key = sched["nodes"][seq[idx + 1]] if idx + 1 < len(seq) else ""
    tier = tier_of.get(key, "") or ""
    if tier == "未评级":
        tier = ""
    return {
        "key": key,
        "node": name,
        "system": system,
        "mission": mission_of(n),
        "faction": faction_of(n),
        "tier": tier,
        "low_sample": low_sample(key, tier_of),
        "line": node_line(nodes, key, tier_of),
        "next_line": node_line(nodes, nxt_key, tier_of) if nxt_key else "（排期表已到末尾）",
        "start": start + idx * step,
        "end": start + (idx + 1) * step,
    }


async def current(client, ts: Optional[float] = None) -> dict:
    """便捷入口：拉表 + 算当前场次（推送侧每次轮询调用）。"""
    sched, nodes, tier_of = await fetch_tables(client)
    return slot(sched, nodes, tier_of, ts)


# ---------------------------------------------------------------------------
# 订阅规则（蹲 仲裁 <筛选>）
# ---------------------------------------------------------------------------
_TASK_IDS = dict(
    zip(
        (name for name in TYPES if name != "回收"),
        (
            "survival",
            "defense",
            "mirror_defense",
            "interception",
            "excavation",
            "defection",
            "salvage",
            "disruption",
            "exterminate",
            "capture",
            "void_flood",
            "void_cascade",
            "void_armageddon",
            "conjunction_survival",
            "alchemy",
            "hijack",
            "pursuit",
            "sabotage",
            "assassination",
            "mobile_defense",
            "rescue",
            "sabotage",
        ),
        strict=True,
    )
)
_TASK_IDS["回收"] = "salvage"
_TASK_ALIASES = {
    **_TASK_IDS,
    **{key: key for key in _TASK_IDS.values()},
    **{key.replace("_", " "): key for key in _TASK_IDS.values()},
    "infested salvage": "salvage",
    "extermination": "exterminate",
}
_RATING_ALIASES = {**RATING, "efficient": RATING["高效"], "legendary": RATING["传奇"]}


def mission_id(value: str) -> str:
    key = value.casefold().strip()
    if hit := _TASK_ALIASES.get(key):
        return hit
    from .parser import tc_filter

    return tc_filter("arbitration", "task", value) or ""


def parse_filter(words, *, allow_ratings=True):
    """查询、排期和订阅共用任务与评级选择。"""
    from .parser import tc_filter

    tasks, ratings, unknown = set(), (), []
    today = False
    items = [
        word.strip()
        for value in words
        for word in value.replace("，", ",").split(",")
        if word.strip()
    ]
    i = 0
    while i < len(items):
        raw = items[i]
        key = raw.casefold()
        pair = " ".join(items[i : i + 2]).casefold()
        if i + 1 < len(items) and (task := mission_id(pair)):
            tasks.add(task)
            i += 2
            continue
        # 旧盘可见「高效」或「传奇」后直接连接的 ASCII 备注。
        if allow_ratings and (mixed := re.fullmatch(r"(高效|传奇)([a-z][a-z0-9_-]*)", key)):
            key = mixed[1]
            unknown.append(raw[len(key) :])
        if task := mission_id(key):
            tasks.add(task)
        elif allow_ratings and (
            rating_key := (
                key if key in _RATING_ALIASES else tc_filter("arbitration", "rating", raw)
            )
        ):
            if not ratings:
                ratings = _RATING_ALIASES[rating_key]
        elif allow_ratings and (
            key in ("今天", "今日", "today") or tc_filter("arbitration", "day", raw) == "today"
        ):
            today = True
        else:
            unknown.append(raw)
        i += 1
    return tasks, ratings, today, unknown


def parse_rule(rule: str) -> tuple[set[str], tuple[str, ...], list[str]]:
    """拆分订阅规则 → (类型词, 评级集合, 不认识的词)。

    ``"高效,生存"`` → ``({"生存"}, ("S","A+","A"), [])``
    """
    types: set[str] = set()
    ratings: tuple[str, ...] = ()
    unknown: list[str] = []
    for raw in (rule or "").replace("，", ",").split(","):
        w = raw.strip()
        if not w:
            continue
        if w in RATING:
            ratings = RATING[w]
        elif w in TYPES:
            types.add(TYPE_ALIAS.get(w, w))
        elif task := mission_id(w):
            types.add(next(name for name, value in _TASK_IDS.items() if value == task))
        else:
            unknown.append(w)
    return types, ratings, unknown


def match_rule(rule: str | dict, sl: dict) -> bool:
    """当前场次是否命中订阅筛选（**空规则 = 全推**）。

    语义与仲裁查询指令一致：写了类型就必须类型匹配，写了评级就必须评级匹配，
    两个都写则同时满足（AND）。仅包含未知词的条件不会匹配。
    """
    if isinstance(rule, dict):
        types, ratings, unknown = rule["tasks"], rule["ratings"], rule.get("unknown", ())
    else:
        types, ratings, _, unknown = parse_filter([rule])
    if not types and not ratings:
        return not unknown
    if types and mission_id(sl.get("mission") or "") not in types:
        return False
    if ratings and sl.get("tier") not in ratings:
        return False
    return True


def rule_supported(event: str) -> bool:
    """裂隙、仲裁和赏金各自按事件规则筛选推送。"""
    return event in ("裂隙", "仲裁", "赏金")


def _release_cached_data():
    reset_measured()
