"""区域赏金条目、一览和详情。"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from .. import tents as _tents, de_worldstate, i18n
from ..card_document import CardPage, DisplayRows
from ..game_terms import language_term
from ..sources.bounties import bounty_expiry
from ..ui_messages import ui

from .bounty_names import _bl, _synd_title, _vault_tier_name
from .bounty_nodes import (
    _BOUNTY_HEAD_PREFIX,
    _BOUNTY_REGION_ORDER,
    _ORACLE_TAGS,
    _bounty_type,
    _top_tiers,
    oracle_bounty_facts,
)
from .bounty_pool import (
    _BOUNTY_POOLS,
    _CONTINENT_TARGET,
    _disp_items,
    _is_high_value,
    _ordered_tier_keys,
    _pool_at_rot,
    _pool_items,
    _pool_key_en,
    _region_tier_keys,
    _render_pool_rewards,
    _resolve_bounty_pool,
)
from .common import _left, countdown


def _bounty_rows(jobs: list[dict], syndicate: str, lines=None, semantic=None) -> list[str]:
    """DE 下发 jobs 的地区：每档两行「任务名｜N-M级｜标签」+ 该档完整奖励。

    等级留在行内、由渲染层 :data:`core.render._LV_RE` 抽成右对齐等级列；
    奖励**列全部**（含现金匣 / 内融核心），这是「赏金 地球」这类详情页的
    既定形态（v1.1 起就是这样，别过滤，过滤掉会让用户以为奖励丢了）。

    ``任务类型`` 前缀来自赏金末阶段（``_bounty_type``），隔离库三档 DE 侧
    jobType 为空、拿不到类型，此时不写前缀（宁可少写，别编）。
    """
    out = [] if lines is None else lines
    for j in jobs:
        lv = j.get("enemyLevels") or []
        lv_txt = _bounty_lv_txt(lv)
        pool, tag, rot = _resolve_bounty_pool(syndicate, j)
        name = j.get("_jobName") or ""
        if not name and tag:
            # 无任务名（如隔离库）时用池标签充当名称，避免等级顶到名称位
            name, tag = _vault_tier_name(tag), ""
        # 只列 DE 当前生效的那一轮；池里没有该轮次（或本就只有一轮）时合并去重
        filled = [r for r in ("A", "B", "C") if pool.get(r)]
        if j.get("source") == "community":
            # 社区观测档（DE 完全不下发 → 当前轮次**无从得知**）：列 A/B/C 全部轮次，
            # 完全相同的条目只留一次（「10,000 现金匣」与「3 × 5,000 现金匣」这类
            # 数值不同的条目**都保留** —— 数量口径按池数据原样呈现，不合并数值）。
            items, seen = [], set()
            for r in ("A", "B", "C"):
                for t in pool.get(r) or []:
                    if t not in seen:
                        seen.add(t)
                        items.append(t)
        elif rot and len(filled) > 1 and pool.get(rot):
            items = list(pool[rot])
        else:
            items = []
            for r in ("A", "B", "C"):
                items.extend(pool.get(r) or [])
        mission = _bounty_type(j)
        badge = _bl(tag)
        _append_bounty_head(out, semantic, name, mission, lv_txt, badge)
        reward = _render_pool_rewards(items) if items else ""
        if items:
            out.append("　　" + reward)
        if display := getattr(out, "display_rows", None):
            tags = " · ".join(t for t in badge.split(" · ") if t and t not in name)
            display.items.append(
                dict(
                    name=name,
                    mission="" if mission and mission in name else (mission or ""),
                    level=lv_txt,
                    tags=tags,
                    reward=reward,
                )
            )
    return out


def _bounty_lv_txt(lv: list) -> str:
    """赏金等级文案：上下限相同写单值「100级」（渲染层 _LV_RE 认两种形态），否则「40-60级」。"""
    if len(lv) < 2:
        return "?"
    if lv[0] == lv[1]:
        return ui("bounty.level_single", level=lv[0])
    return ui("bounty.level_range", low=lv[0], high=lv[1])


def _bounty_head(name: str, mtype: str, lv_txt: str, tag: str) -> str:
    """档位行：``　▸ 任务类型 任务名｜N-M级｜标签``（缺失的段落自动省略）。

    任务类型放在**行首**（与参考版式「挖掘 核心样本」「歼灭 带他们回家 合一众」
    一致）：玩家扫一眼就知道这档是什么任务，而后面的等级会被渲染层抽成右对齐列。

    赏金名里已经含类型词的（官方名「刺杀指挥官」「物资回收」「破坏 Grineer 的
    补给线」「伏击信使」）不再重复加前缀，否则会出现「物资回收 物资回收」。
    """
    if mtype and name and mtype in name:
        mtype = ""
    if tag and name:
        # ★ 2026-10-11：标签里已在名字中出现的段去掉（深矿档名「深矿（钢铁之路）」+
        #   标签「钢铁之路 · 社区观测」⇒ 卡面「钢铁之路」出现两次）
        tag = " · ".join(t for t in tag.split(" · ") if t and t not in name)
    body = " ".join(x for x in (mtype, name) if x) or lv_txt
    if body == lv_txt:
        return f"{_BOUNTY_HEAD_PREFIX}{lv_txt}" + (f"｜{tag}" if tag else "")
    head = f"{_BOUNTY_HEAD_PREFIX}{body}｜{lv_txt}"
    if tag:
        head += f"｜{tag}"
    return head


def _append_bounty_head(lines, semantic, name, mission, level, tag):
    line = _bounty_head(name, mission, level, tag)
    if semantic and mission and line.removeprefix(_BOUNTY_HEAD_PREFIX).startswith(mission):
        semantic.mission_prefixes[len(lines)] = mission
    lines.append(line)


def _bounty_region(lines, semantic, title, expiry, region):
    timer = _left(countdown(expiry)) if expiry else ""
    if semantic:
        semantic.section(lines, title, role="bounty_region", timer=timer)
        semantic.records.append({"region": region})
    else:
        lines.append(f"◆ {title}" + (f"　{timer}" if timer else ""))


def _region_block(syndicate, title, jobs, expiry, lines=None, semantic=None):
    """DE 下发 jobs 的地区（详情）：地区横幅 + 各档任务名与完整奖励。"""
    lines = [] if lines is None else lines
    _bounty_region(lines, semantic, title, expiry, syndicate)
    return _bounty_rows(jobs, syndicate, lines, semantic)


# 一览每地区列几个档位：取**等级最高的 3 档**（`_top_tiers`）。
# 不能用「DE 下发顺序的末尾 N 个」——火卫二的 3 个隔离库档（30-60 级）追加在
# 末尾，会把 100-100 的「蛮暴之力」挤掉；参考版式选的正是最高等级那几档
# （地球 = 40-60 刺杀指挥官 / 50-70 带他们回家 / 100-100 取回被偷的器物）。
_OVERVIEW_N = 3


def _region_rot_map(syndicate: str, jobs: list[dict]) -> dict[str, str]:
    """档位池键 -> 该档**自己** rewardTable 的轮次（A/B/C）。

    ★ 2026-10-11：旧实现只看第一个 job 的轮次套给全地区。火卫二 2026-10-11 实测
    ``TierATableB / TierCTableB / TierBTableA / TierDTableA / TierETableA / VaultBountyTier*TableA``
    —— 各档轮次不同，一览的「MOD 轮换（B）」把 A 轮档位的 MOD 也按 B 轮列了。
    """
    out: dict[str, str] = {}
    pool_all = _BOUNTY_POOLS.get(syndicate) or {}
    for j in jobs or []:
        if j.get("source") == "community":
            continue
        pool, _tag, rot = _resolve_bounty_pool(syndicate, j)
        if not rot:
            continue
        key = next((k for k, v in pool_all.items() if v is pool), "")
        if key and key not in out:
            out[key] = rot
    return out


def _rot_lines(region_pool: dict, rot, limit: int = 6) -> list[str]:
    """一览的「轮换」行：每地区**只出一行**、最多 ``limit`` 项、**不写省略号**。

    参考版式的地球「MOD 奖励轮换」、金星「债券轮换」、火卫二「隔离库轮换」
    就是这一行。旧实现把 A/B/C 与全部档位合并后逐类铺开（地球 16 项 MOD +
    10 项部件 + 「…等 N 项」），又长又杂（玩家反馈「搞得太多了」）。

    现在：跨档位合并 → 按 债券 > MOD > 部件 选一类 → 只列前 ``limit`` 项。
    想看某个档位的完整奖励，用「赏金 <地区>」详情页。

    ``rot`` 可以是单个轮次字母（oracle 地区：整区同轮次），也可以是
    ``{档位键: 轮次}``（DE 地区：按每档自己的 rewardTable，见 :func:`_region_rot_map`）；
    映射里没有的档位（本轮 DE 未下发）不计入。
    """
    items: list = []
    per_key = rot if isinstance(rot, dict) else None
    for key in _region_tier_keys(region_pool):
        if per_key is not None:
            if key not in per_key:
                continue
            items.extend(_pool_at_rot(region_pool.get(key) or {}, per_key[key]))
        else:
            items.extend(_pool_at_rot(region_pool.get(key) or {}, rot))
    if per_key is not None:
        rots = sorted(set(per_key.values()))
        rot = (
            rots[0]
            if len(rots) == 1
            else (ui("bounty.rounds_prefix") + "/".join(rots) if rots else "")
        )
    merged = [t for t in _pool_items(list(items)) if t and _is_high_value(t)]
    if not merged:
        return []
    bonds = [t for t in merged if "债券" in t]
    mods = [t for t in merged if t.startswith("★")]
    parts = [t for t in merged if t.startswith("▣") and t not in bonds]
    name, lst = ui("bounty.rot_current"), merged
    if bonds:
        name, lst = ui("bounty.rot_bond"), bonds
    elif mods:
        name, lst = ui("bounty.rot_mod"), mods
    elif parts:
        name, lst = ui("bounty.rot_parts"), parts
    head = _disp_items("、".join(lst[:limit]))
    return [
        ui("bounty.rot_line_with_rot", name=name, rot=rot, head=head)
        if rot
        else ui("bounty.rot_line", name=name, head=head)
    ]


def _bounty_entry_line(syndicate: str, job: dict) -> str:
    lines = []
    _append_bounty_entry(lines, None, syndicate, job)
    return lines[0]


def _append_bounty_entry(lines, semantic, syndicate, job):
    level = _bounty_lv_txt(job.get("enemyLevels") or [])
    _, tag, _ = _resolve_bounty_pool(syndicate, job)
    name = job.get("_jobName") or ""
    if not name and tag:
        name, tag = _vault_tier_name(tag), ""
    _append_bounty_head(lines, semantic, name, _bounty_type(job), level, _bl(tag))


def _region_summary(syndicate, title, jobs, expiry, lines=None, semantic=None):
    """一览（DE 地区）：地区横幅 + 轮换行 + 等级最高的若干档。"""
    lines = [] if lines is None else lines
    region_pool = _BOUNTY_POOLS.get(syndicate) or {}
    _bounty_region(lines, semantic, title, expiry, syndicate)
    lines.extend(_rot_lines(region_pool, _region_rot_map(syndicate, jobs)))
    for job in _top_tiers(jobs or [], _OVERVIEW_N):
        _append_bounty_entry(lines, semantic, syndicate, job)
    return lines


def _one_word(text: str) -> str:
    """把内部 ASCII 空格换成 NBSP（U+00A0）。

    渲染层靠空格把「任务：**类型** **挑战名** 目标」切成三段分别上色，
    所以前两段必须是**单个词**；挑战名里确实可能带空格（「任务完成 X」这类），
    换 NBSP 后仍是同一个词、视觉上仍是空格，不会串色。
    """
    return (text or "").replace(" ", "\u00a0")


# oracle 三地区详情卡的档位行形态（2026-10-02 用户逐地区指定）：
#   · 圣所 / 扎里曼：地图（节点）名与「任务：」前缀都去掉，
#     档位行 = 「类型 挑战名」，等级挂行尾由渲染层抽成右对齐徽章
#   · 1999（HexCity）：节点名保留，挑战名并入档位行（⟦c⟧ 标记，渲染层染蓝）
# 一览卡仍走 `_oracle_task_lines` 的「任务：类型 挑战名」行（紧凑不变）。


def _oracle_task_lines(
    node_key: str, ch_path: str, lines=None, semantic=None, *, facts=None
) -> list[str]:
    """**一览卡** oracle 地区的「任务：」行 —— ``任务：类型 挑战名``。

    * **任务类型**取该节点的官方 ``missionName``（``nodes_zh[key]['type']``，
      如 哈拉科防线→歼灭、翠径→移动防御）。这是唯一权威来源：oracle 只给
      节点 key + 挑战路径，DE 又不给这三个地区的 jobs，所以没有别的路。
    * **挑战名**是这条赏金的挑战标题（能量超载 / 终结好戏 / 致命低语…）。
      2026-09-12 为了对齐参考版式曾把它去掉，用户随即反馈「这些任务名字怎么没了」，
      现已恢复。
    * ★ **目标描述已整段移除**（2026-10-02 玩家反馈「任务描述没任何作用」）；
      DE 三地区的纯描述行随之整体下线。
    * ★ 详情卡 2026-10-02 起**不再出独立任务行**：类型+挑战名并入档位行
      （圣所/扎里曼无地图名；1999 挑战名 ⟦c⟧ 并入节点名后染蓝），见
      ``_oracle_region_block``。
    """
    facts = facts or oracle_bounty_facts({"node": node_key, "challenge": ch_path})
    mtype, cname = _one_word(facts["mission"]), _one_word(facts["name"])
    lines = [] if lines is None else lines
    if mtype or cname:
        label, sep = ui("bounty.task_label"), ui("common.label_separator")
        if semantic:
            semantic.task(lines, label, sep, mtype, cname)
        else:
            lines.append(f"　　{label}{sep}" + " ".join(filter(None, (mtype, cname))))
    return lines


def fornax_hub_label(hub, route=None):
    meta = _tents.FORNAX_HUB_META.get(hub)
    if not meta:
        return hub
    label = ui("bounty." + hub)
    if i18n.uses_tc_pack():
        term_result = language_term(meta[0])
        if term_result.resolved_locale == "tc":
            label = term_result.text
    suffix = {1: "bounty.direct", 2: "bounty.via", "both": "bounty.both"}.get(route)
    return f"{label} · {ui(suffix)}" if suffix else label


def _oracle_summary(
    pool_key: str,
    tag: str,
    title: str,
    bounties: list[dict],
    rot: str = "",
    expiry: str = "",
    lines=None,
    semantic=None,
) -> list[str]:
    """一览（oracle 地区）：地区横幅（含轮换倒计时）+ 轮换行 + 最高若干档。

    ★ C2（2026-10-03 复核修复）：横幅倒计时取 oracle bounty-cycle 的
    ``expiry``（与 DE 地区用 Syndicates[].Expiry 同口径）——此前 oracle
    三地区一览只有「◆ 地区」没有「剩X」（cycle 的 expiry 没被传进来）。
    """
    region_pool = _BOUNTY_POOLS.get(pool_key) or {}
    if not region_pool:
        return []
    tiers = _ordered_tier_keys(region_pool)

    def _lv_txt(key: str) -> str:
        if " " in key and re.search(r"\d+-\d+$", key):
            key = "等级" + key.rsplit(" ", 1)[-1]
        if i18n.uses_tc_pack():
            if key.startswith("等级"):
                body = key.removeprefix("等级")
                if "-" in body:
                    low, high = body.split("-", 1)
                    return ui("bounty.level_range", low=low, high=high)
                return ui("bounty.level_single", level=body)
            return _vault_tier_name(key)
        if i18n.is_en():
            return _pool_key_en(key)
        return key.replace("等级", "") + "级" if key.startswith("等级") else key

    lines = [] if lines is None else lines
    _bounty_region(lines, semantic, title, expiry, tag)
    lines.extend(_rot_lines(region_pool, rot))
    if not bounties:
        if pool_key == "TauFornax":
            for hub_id in ("docks", "junkyard", "casino"):
                lines.append(
                    f"{_BOUNTY_HEAD_PREFIX}{fornax_hub_label(hub_id)}｜{_lv_txt('等级100-105')}"
                )
            return lines
        for lv in tiers[-_OVERVIEW_N:]:
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{_lv_txt(lv)}")
        return lines
    if pool_key == "TauFornax":
        # 按据点及进入路线分别取最高档。
        picked = []
        seen_hubs: set[tuple] = set()
        for b in reversed(bounties):
            hub = b.get("hub") or ""
            group = (hub, b.get("route"))
            if hub and group not in seen_hubs:
                seen_hubs.add(group)
                picked.append(b)
        picked.reverse()
        for b in picked or bounties[-_OVERVIEW_N:]:
            lv = b.get("pool_tier") or (tiers[-1] if tiers else "")
            facts = oracle_bounty_facts(b)
            hub_label = fornax_hub_label(b.get("hub") or "", b.get("route"))
            mtype = _one_word(facts["mission"])
            cname = _one_word(facts["name"])
            detail = " ".join(filter(None, (mtype, cname)))
            head = " · ".join(filter(None, (hub_label, detail))) or ui("term.missing")
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{head}｜{_lv_txt(lv)}")
        return lines
    # oracle 的节点列表本来就是等级升序，取末尾 N 个即「等级最高的 N 档」
    for i, b in list(enumerate(bounties))[-_OVERVIEW_N:]:
        lv = tiers[i] if i < len(tiers) else (tiers[-1] if tiers else "")
        node_key = b.get("node") or ""
        facts = oracle_bounty_facts(b)
        node = facts["node"] or de_worldstate._node_name(node_key) or ui("term.missing")
        mtype = facts["mission"]
        if mtype and node.startswith(mtype):
            # ★ 2026-10-11：1999 的节点名本身就是任务类型（「传承种收割」「歼灭：炽蛇军」），
            #   旧版再出一行「任务：传承种收割 噪音污染」⇒ 同一词连写两遍。改为把挑战名
            #   并进档位行（与详情卡同形），不再单出任务行。
            cname = _one_word(facts["name"])
            head = f"{node} {cname}" if cname else node
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{head}｜{_lv_txt(lv)}")
            continue
        lines.append(f"{_BOUNTY_HEAD_PREFIX}{node}｜{_lv_txt(lv)}")
        _oracle_task_lines(node_key, b.get("challenge") or "", lines, semantic, facts=facts)
    return lines


def _oracle_region_block(
    pool_key: str,
    tag: str,
    title: str,
    bounties: list[dict],
    rot: str = "",
    expiry: str = "",
    lines=None,
    semantic=None,
) -> list[str]:
    """扎里曼 / 解剖圣所 / 1999（详情）：节点 + 挑战来自 browse.wf oracle。

    oracle 给出的节点顺序与奖励池的等级档升序一一对应（实测扎里曼
    SolNode233 奥金工场 = 90-95 档、SolNode231 哈拉科防线 = 110-115 档，
    与兔子卡面完全一致），所以按位置 zip 即可，不必另找等级映射表。
    奖励与 DE 地区同样**列全部**；oracle 不可达时退回「按等级档列奖励」。
    """
    region_pool = _BOUNTY_POOLS.get(pool_key) or {}
    if not region_pool:
        return []
    tiers = _ordered_tier_keys(region_pool)

    def _lv_txt(key: str) -> str:
        if " " in key and re.search(r"\d+-\d+$", key):
            key = "等级" + key.rsplit(" ", 1)[-1]
        if i18n.uses_tc_pack():
            if key.startswith("等级"):
                body = key.removeprefix("等级")
                if "-" in body:
                    low, high = body.split("-", 1)
                    return ui("bounty.level_range", low=low, high=high)
                return ui("bounty.level_single", level=body)
            return _vault_tier_name(key)
        if i18n.is_en():
            return _pool_key_en(key)
        return key.replace("等级", "") + "级" if key.startswith("等级") else key

    lines = [] if lines is None else lines
    start = len(lines)
    if not (pool_key == "TauFornax" and bounties and any(b.get("hub") for b in bounties)):
        _bounty_region(lines, semantic, title, expiry, tag)
    if not bounties:
        # oracle 拿不到 → 按等级档列全部奖励（rot="" 时 _pool_at_rot 合并 A/B/C）
        for lv in tiers:
            items = _pool_at_rot(region_pool.get(lv) or {}, "")
            if items:
                lines.append(f"{_BOUNTY_HEAD_PREFIX}{_lv_txt(lv)}")
                lines.append("　　" + _render_pool_rewards(items))
        if len(lines) == start + 1:
            lines.pop()
            if semantic:
                semantic.sections.pop(start)
                semantic.section_timers.pop(start, None)
                semantic.records.pop()
        return lines

    current_hub = None
    for i, b in enumerate(bounties):
        hub_id = b.get("hub") or ""
        if pool_key == "TauFornax" and hub_id and (hub_id, b.get("route")) != current_hub:
            hub_label = fornax_hub_label(hub_id, b.get("route"))
            if current_hub is None:
                _bounty_region(lines, semantic, f"{title} · {hub_label}", expiry, tag)
            else:
                _bounty_region(lines, semantic, hub_label, "", tag)
            current_hub = (hub_id, b.get("route"))
        lv = b.get("pool_tier") or (tiers[i] if i < len(tiers) else (tiers[-1] if tiers else ""))
        node_key = b.get("node") or ""
        facts = oracle_bounty_facts(b)
        node_name = facts["node"]
        lv_txt = _lv_txt(lv)
        cname = _one_word(facts["name"])
        goal = facts["desc"]
        # 档位行三段染色（2026-10-02 维护者定色）：段1 = 类型（圣所/扎里曼，
        # 渲染层行首类型色青）/ 节点名（1999，⟦c⟧ 整段蓝 —— 节点名里的派系词
        # 「炽蛇军」必须跟整体同色，不能被派系词表单独染橙）；
        # 段2 = 挑战名（⟦v⟧ 紫，沿用早期三段切分的挑战名配色）；
        # 段3 = 目标（⟦w⟧ 白）。段2/段3 打标记由渲染层直绘，不走语义 token。
        segs: list[str] = []
        mtype = ""
        if pool_key == "HexCity" or not facts["node_known"]:
            label = node_name or de_worldstate._node_name(node_key) or ui("term.missing")
            segs.append(f"⟦c⟧{label}⟦/c⟧")
        if pool_key != "HexCity":
            mtype = _one_word(facts["mission"])
            if mtype:
                segs.append(mtype)
        if cname:
            segs.append(f"⟦v⟧{cname}⟦/v⟧")
        if goal:
            segs.append(f"⟦w⟧{goal}⟦/w⟧")
        head = " ".join(segs)
        if head:
            if semantic and mtype:
                semantic.mission_prefixes[len(lines)] = mtype
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{head}｜{lv_txt}")
        else:
            lines.append(f"{_BOUNTY_HEAD_PREFIX}{lv_txt}")
        items = _pool_at_rot(region_pool.get(lv) or {}, rot)
        if items:
            lines.append("　　" + _render_pool_rewards(items))
    if pool_key == "TauFornax" and any(b.get("route") for b in bounties):
        lines.append(ui("bounty.route_note"))
    return lines


# 各地区点位块的来源注脚（口径随地区不同，别用同一句）
_TENT_NOTE_EN = {
    "Ostrons": "※ Small tents = the current bounties at the three Plains camps (derived from the DE world seed, matches the game); blue text = fast tasks",
    "Solaris United": "※ Current bounties at the seven Orb Vallis locations (derived from the DE world seed, matches the game)",
}

_TENT_NOTE = {
    # 「蓝字」对应 render._TENT_BLUE_TASKS（攻略推荐的四个快速任务）；文字输出由 render 换成「（快速）」标注。
    "Ostrons": "※ 小帐篷 = 平野三处营地的当前赏金（按 DE 世界种子推算，与游戏内一致）；"
    "蓝字 = 快速任务",
    "Solaris United": "※ 以上为金星七处赏金点位的当前赏金（按 DE 世界种子推算，与游戏内一致）；"
    "「未定名」= 官方简中尚未翻译该点位",
}


def _tent_lines(
    syndicates, region: str = "Ostrons", location_bounties: Optional[dict] = None
) -> list[str]:
    """某地区的**点位级**当前赏金（详情卡专用；推算见 core/tents.py）。

    2026-09-24 双向对拍一致后才上卡：地球 W4 与沃沃截图 9/9 格、W5 与
    oracle.browse.wf 独立实现 15/15 点位（含金星 7 / 火卫二 5）。**当前只出地球**：
    金星点位不展示（卡面改列深矿钢铁档奖励）、火卫二缺官方译名。
    种子缺失时使用 Oracle 当前轮次的数据。

    ★ 地区由调用方传 **syndicate 键**（`tents.REGIONS` 的键），凡在 REGIONS 里登记
    的地区都会自动出块 —— 新增地区只需往 `tents.REGIONS` 加一项（见该文件注释）。
    """
    seed = _tents.seed_of(syndicates)
    rows = _tents.region_locations(region, seed, location_bounties)
    if not rows:
        return []
    # ★ 2026-10-02 改版（维护者要求）：纵列改**底部横向三块**——每点位
    # 「标题｜任务…」用 ⟦tents⟧ 分隔串成一行机器行，渲染层拆块画框 +
    # 蓝色高亮指定任务；文本模式由 render.text_card 展开回纵列。
    # ⚠️ 机器行内不要再出现全角空格 —— 渲染层 _split_cells 按它切列。
    out = ["⟦tents⟧" + "⟦tents⟧".join(f"{label}｜{'｜'.join(names)}" for label, names in rows)]
    if seed is None:
        out.append(
            ui("bounty.oracle_note_ostrons" if region == "Ostrons" else "bounty.oracle_note")
        )
        return out
    out.append(
        ui("bounty.tents_" + region.lower().replace(" ", "_"))
        if i18n.uses_tc_pack() and region in _TENT_NOTE
        else (_TENT_NOTE_EN if i18n.is_en() else _TENT_NOTE).get(region)
        or ui("bounty.tents_default_note")
    )
    return out


def _heist_block(title: str) -> list[str]:
    """「赏金 抢劫」：金星抢劫奖励池（DE 不下发抢劫轮换，列官方导出池）。"""
    pool = (_BOUNTY_POOLS.get("Solaris United") or {}).get("抢劫") or {}
    rots = [r for r in ("A", "B", "C") if pool.get(r)]
    if not rots:
        return [
            ui("bounty.heist_section", v1=title),
            ui("bounty.heist_unavailable"),
        ]
    same = all(pool[r] == pool[rots[0]] for r in rots)
    items: list = []
    for r in rots[:1] if same else rots:
        for t in pool[r]:
            if t not in items:
                items.append(t)
    return [
        ui("bounty.heist_section", v1=title),
        "　　" + _render_pool_rewards(items),
        ui("bounty.heist_note_same" if same else "bounty.heist_note_merged"),
    ]


def fmt_bounties(
    syndicates: Iterable[dict],
    keyword: str = "",
    cycle: Optional[dict] = None,
    *,
    location_bounties: Optional[dict] = None,
    semantic: CardPage | None = None,
    region_id: str | None = None,
) -> tuple[str, list[str]]:
    """赏金：裸指令 = 一览（地区分组 + 轮换行 + 高等级档），带地区词 = 详情。

    **一览（无参）**：每地区「◆ 地区　剩X」+「MOD/债券/部件 轮换」行 +
    该地区末尾几个档（DE 下发顺序里钢铁之路 / 合一众 / 隔离库排在最后，
    正是玩家关心的）；扎里曼 / 实验室 / 1999 另给「任务：挑战 · 目标」。
    一览**不列每档奖励**，也**不联网取 oracle**（拿不到轮次就按 A/B/C 合并）。

    **详情（「赏金 地球」等）**：地区横幅 + 每档「任务名｜N-M级｜标签」
    + 该档**完整奖励**（含现金匣 / 内融核心，不过滤——过滤会让人以为漏了）。

    奖励着色标记：▣ 部件/蓝图（橙金）、★ MOD（亮金）。

    **关键词无法识别时明确报错**，而不是把全部板倒出来
    （旧行为：用户随便发个词就拿到一整屏所有地区的池子，看起来像乱码）。

    关键词表只收 DE 数据里**确实存在**的地区/活动名：「深坑」这类查不到来源的
    别名已于 2026-09-12 删除（维护者要求），发了会落到「未识别地区」提示。
    """
    cycle = cycle or {}
    oracle = cycle.get("bounties") or {}

    target = "Solaris United" if region_id in {"deep_mines", "heist"} else region_id
    tc_focus_id = region_id if region_id in {"deep_mines", "heist"} else ""
    btitle = ui("bounty.title")
    _kl = (keyword or "").lower()
    if keyword and not target:
        from ..parser import tc_filter, tc_filter_tokens

        hit = tc_filter("bounty", "region", keyword)
        if not hit:
            for tok, rid in sorted(
                tc_filter_tokens("bounty", "region").items(),
                key=lambda kv: len(kv[0]),
                reverse=True,
            ):
                if tok in keyword:
                    hit = rid
                    break
        if hit in {"deep_mines", "heist"}:
            target = "Solaris United"
            tc_focus_id = hit
        elif hit:
            target = hit
    if keyword and not target:
        for k, v in _CONTINENT_TARGET.items():
            if k in keyword or (k.isascii() and k in _kl):
                target = v
                break
        if target is None:
            return (
                btitle,
                [
                    ui("bounty.unknown_region", v1=keyword),
                    ui("bounty.region_examples"),
                ],
            )

    display = DisplayRows("bounty")
    lines: list[str] = []
    boards: set = set()
    detailed = target is not None
    # ★ 2026-10-11：「深矿」「抢劫」聚焦到对应档位（旧行为：等同「赏金 金星」整板）
    focus = (
        ("深矿" if tc_focus_id == "deep_mines" else "抢劫" if tc_focus_id == "heist" else "")
        or next((w for w in ("深矿", "抢劫") if w in keyword), "")
        or ("深矿" if ("nokko" in _kl or "deep mine" in _kl) else "")
        or ("抢劫" if "heist" in _kl else "")
        if target == "Solaris United"
        else ""
    )
    rot = cycle.get("rot", "")
    rot = rot.strip() if isinstance(rot, str) else ""
    expiry = bounty_expiry(cycle.get("expiry"))
    cyc_expiry = expiry.isoformat() if expiry else ""
    community_shown = False  # 本卡是否真的画了社区观测档（注脚按此出现）

    # DE 下发的地区先建索引，便于按剧情顺序取用
    de_by_synd: dict[str, dict] = {}
    for s in syndicates or []:
        synd = de_worldstate._syndicate_display(s.get("syndicateKey")) or s.get("syndicate")
        if synd in _BOUNTY_POOLS:
            boards.add(synd)
            de_by_synd[synd] = s

    # 熔城（TauFornaxSyndicate）：DE 下发世界种子，本地确定性推算三据点 12 档赏金。
    fornax_seed, fornax_expiry = _tents.fornax_seed_of(syndicates)
    fornax_list = oracle.get("TauFornaxSyndicate") or (
        _tents.fornax_bounties(fornax_seed) if fornax_seed is not None else []
    )

    for pool_key in _BOUNTY_REGION_ORDER:
        boards.add(pool_key)
        if target and pool_key != target:
            continue
        title = _synd_title(pool_key)
        tag = _ORACLE_TAGS.get(pool_key)
        if tag is not None:
            # ② DE 不下发 Jobs、靠 oracle 或世界种子推算节点与挑战的地区
            bounty_list = fornax_list if pool_key == "TauFornax" else (oracle.get(tag) or [])
            region_expiry = (fornax_expiry or cyc_expiry) if pool_key == "TauFornax" else cyc_expiry
            if detailed:
                _oracle_region_block(
                    pool_key, tag, title, bounty_list, rot, region_expiry, lines, semantic
                )
            else:
                _oracle_summary(
                    pool_key, tag, title, bounty_list, rot, region_expiry, lines, semantic
                )
            continue
        # ① DE 直接下发 Jobs 的地区：地球 / 金星 / 火卫二
        s = de_by_synd.get(pool_key)
        jobs = (s or {}).get("jobs") or []
        if not jobs:
            continue
        if detailed and focus == "抢劫":
            lines.extend(_heist_block(title))
            continue
        if detailed and focus == "深矿":
            jobs = [j for j in jobs if "NokkoColony" in (j.get("rewardTable") or "")]
            if not jobs:
                lines.append(ui("bounty.no_deep_mines", v1=title))
                continue
        if detailed:
            # 只有按地区获取的任务和完整奖励一一对应。一览和其他结构保留原卡。
            lines = display.attach(lines)
            _region_block(pool_key, title, jobs, (s or {}).get("expiry", ""), lines, semantic)
            display.intro = lines[:1]
            after_rows = len(lines)
            if any(j.get("source") == "community" for j in jobs):
                community_shown = True
            if focus:
                continue
            if pool_key in _tents.REGIONS and _tents.on_card(pool_key):
                lines.extend(_tent_lines(syndicates, pool_key, location_bounties))
        else:
            _region_summary(pool_key, title, jobs, (s or {}).get("expiry", ""), lines, semantic)

    if not lines:
        have = [_synd_title(x) for x in sorted(boards)]
        return (
            btitle,
            [
                ui(
                    "bounty.region_not_found",
                    boards=ui("common.list_separator").join(have) or ui("common.none"),
                ),
                ui("bounty.unreported_rotation"),
            ],
        )
    if detailed:
        lines.append(ui("bounty.reward_note"))
        if community_shown:
            # 社区观测档的轮次无从得知（DE 不下发该档）→ 卡面直接说明列的是全轮次；
            # 深矿档另有两件必须说清的事（都是 2026-09-26 实测/官方导出对拍结论）：
            #   ① 任务名在三个任务间轮换（沃沃 10:51 显示「解放小动物」，用户 10:5x 是
            #      「企业重组」）⇒ 档名不写死任务，这里说明轮换集合；
            #   ② 社区版（沃沃）该档另含金星资源 ×20，而**官方钢铁表不含资源项**
            #      （实测：普通 A/B/C 各带一种资源，Steel/SteelB/SteelC 一个都没有）。
            lines.append(ui("bounty.community_observed_note"))
    else:
        lines.append(ui("bounty.overview_legend"))
        lines.append(ui("bounty.overview_detail_tip"))
    if display.items:
        display.notes = lines[after_rows:]
    return (btitle, lines)
