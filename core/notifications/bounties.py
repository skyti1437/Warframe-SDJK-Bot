"""赏金换轮与按订阅合并。"""

from __future__ import annotations

import json

from .. import i18n
from ..formatters import ORACLE_REGIONS, _synd_title, fornax_hub_label, oracle_bounty_facts
from ..ui_messages import ui

from .batch import EventBatch
from .bounty_rules import _bounty_type_label, bounty_rule_hit
from .parts import _bounty_parts_text, _bounty_round
from .rules import decoded_rule


async def _ev_bounty(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    subs = batch.subscriptions
    last = batch.baseline
    out = batch.events
    matched = batch.matches
    # ★ C2（2026-10-03）：oracle 三地区（扎里曼/实验室/1999）+ 熔城种子推算的赏金
    #   轮换。每条赏金一个事件（key 带本轮 expiry ⇒ 换轮才重推，
    #   notified 去重兜底）；首轮只建基线不推（与裂隙同口径）。
    from .. import tents as _tents

    _cyc = await daemon.client.bounty_cycle()
    _exp, end = _bounty_round(_cyc)
    _bs = _cyc.get("bounties")
    if not isinstance(_bs, dict) or any(
        not isinstance(group, list) or any(not isinstance(row, dict) for row in group)
        for group in _bs.values()
    ):
        raise ValueError("赏金轮换表结构异常")
    _bounty_subs = [s for s in subs if s.platform == platform and s.event_id == "bounties"]
    # 基线：首轮只记 bounty_exp（不推）；**换轮**（expiry 变了）那一轮才发事件，
    # 与其它类型「事件只在发生那一刻产出、窗口外丢弃」一致 —— 旧写法每轮都对当前
    # 全部赏金产出事件，窗口外的订阅进入窗口后会把「当前轮」补推一遍。
    _prev_exp = last.get("bounty_exp")
    if _prev_exp is not None and _prev_exp != _exp:
        _bs = dict(_bs)
        if "TauFornaxSyndicate" not in _bs and any(
            not (tags := decoded_rule(s).get("tags")) or "TauFornaxSyndicate" in tags
            for s in _bounty_subs
        ):
            try:
                _synds = await daemon.client.syndicate_missions(platform)
                _fseed, _ = _tents.fornax_seed_of(_synds)
                if _fseed is not None:
                    _bs["TauFornaxSyndicate"] = _tents.fornax_bounties(_fseed)
            except Exception:  # noqa: BLE001 - 熔城种子不可达不影响其余地区
                pass
        _lines: list[tuple[set, str]] = []  # (命中的 sub.sid 集合, 一条赏金文本)
        route_hits = {}
        for _pool, _tag, _title in ORACLE_REGIONS:
            for _b in _bs.get(_tag) or []:
                facts = oracle_bounty_facts(_b)
                _ck = facts["asset_id"]
                _cname = facts["name"]
                _ctype = facts["mission"] or _bounty_type_label(_ck)
                hit = {
                    s.sid
                    for s in _bounty_subs
                    if bounty_rule_hit(
                        decoded_rule(s),
                        _tag,
                        facts["filter_name"],
                        _ck,
                        mission_key=facts.get("mission_key", ""),
                    )
                }
                if hit:
                    hub = _b.get("hub", "") if _pool == "TauFornax" else ""
                    route = _b.get("route")
                    pos = len(_lines)
                    if hub and route:
                        identity = (
                            hub,
                            _b.get("tier", _b.get("pool_tier")),
                            _b.get("node"),
                            _ck,
                            json.dumps(facts["parameters"], sort_keys=True),
                        )
                        pos, first = route_hits.setdefault(identity, (pos, route))
                        if pos < len(_lines):
                            hit.update(_lines[pos][0])
                            if route != first:
                                route = "both"
                    _desc = facts["desc"]
                    _seg = " · ".join(
                        x
                        for x in (
                            _synd_title(_pool) if i18n.current_lang() != "zh" else _title,
                            fornax_hub_label(hub, route),
                            facts["node"],
                            _ctype,
                            _cname,
                        )
                        if x
                    )
                    _lines[pos : pos + 1] = [
                        (
                            hit,
                            ui("cycles.phase", phase=_seg, state=_desc) if _desc else _seg,
                        )
                    ]
        if _lines:
            key = f"bounty-{_exp}"
            union = set().union(*(h for h, _t in _lines))
            matched[key] = union
            parts = [{"sids": sorted(hit), "text": text} for hit, text in _lines]
            batch.metadata[("赏金", key)] = {"parts": parts, "expires": end}
            batch.texts[key] = lambda sids, parts=parts: _bounty_parts_text(parts, sids)
            out.append(("赏金", key, _bounty_parts_text(parts, union)))
    last["bounty_exp"] = _exp
