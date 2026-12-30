# -*- coding: utf-8 -*-
"""蹲点订阅。聊天与交互卡共用登记入口，取消和查询不依赖投递权限。"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass

from .. import arbi as _arbi
from .. import display_time, i18n
from ..game_terms import language_term
from ..parser import (
    FISSURE_MODIFIER_WORDS,
    PLATFORM_DISPLAY,
    fissure_tier_hint,
    parse_duration,
    parse_hit_count,
    parse_fissure_filter,
    parse_time_window,
    tc_filter,
    command_word,
)
from ..push import parse_bounty_rule
from ..push import (
    PUSH_EVENTS,
    Subscription,
    build_cancel_selector,
    canonical_rule,
    compatible_rule,
    decoded_rule,
    event_code,
    event_route,
    push_restriction,
    subscription_event,
    subscription_rule,
)
from ..store import SubscriptionUpsert, group_scope, legacy_group_scope
from ..ui_messages import push_notice, ui
from .base import Reply, err_card

# ---------------------------------------------------------------------------
# 英文参数别名：只在「蹲」的参数解析处认，不进通用输入别名表。
# 键一律小写；值是内部中文键 / 中文写法，之后走原有的解析路径。
# ---------------------------------------------------------------------------
# 事件类型：中文内部键 -> (英文指令词, 英文展示名, 英文说明)
_EV_EN: dict[str, tuple[str, str, str]] = {
    "裂隙": (
        "fissures",
        "Void Fissures",
        "New Void Fissure appears (supports filters like capture, steel survival)",
    ),
    "夜灵": ("plains", "Plains of Eidolon", "Plains of Eidolon turns to night (Eidolon hunts)"),
    "山谷": ("vallis", "Orb Vallis", "Orb Vallis temperature switches (Warm / Cold)"),
    "魔胎": ("cambion", "Cambion Drift", "Cambion Drift faction rotates (Fass / Vome)"),
    "地球": ("earth", "Earth Cycle", "Earth day / night cycle changes"),
    "双衍": ("duviri", "Duviri Spiral", "Duviri Spiral (mood) rotates"),
    "奸商": ("baro", "Baro Ki'Teer", "Void Trader Baro Ki'Teer arrives / leaves"),
    "突击": ("sortie", "Sortie", "Daily Sortie refreshes"),
    "执刑官": ("archon", "Archon Hunt", "Weekly Archon Hunt refreshes"),
    "仲裁": (
        "arbitration",
        "Arbitration",
        "Arbitration slot changes (filters: efficient / legendary / survival / defense ...)",
    ),
    "钢路侵袭": ("incursions", "Steel Path Incursions", "Daily Steel Path Incursions refresh"),
    "警报": (
        "alerts",
        "Alerts",
        "Event alerts appear (regular alerts are retired; e.g. Tenno Unity alerts)",
    ),
    "入侵": ("invasions", "Invasions", "New invasion appears"),
    "新闻": ("news", "News", "Official news / hotfix posted"),
    "每日特惠": ("dailydeal", "Daily Deal", "Darvo's Daily Deal refreshes"),
    "活动": ("events", "Events", "Limited-time event starts / ends"),
    "1999日历": (
        "calendar",
        "1999 Calendar",
        "1999 Calendar: new season",
    ),
    "灵化武器": (
        "incarnon",
        "Incarnon Weapons",
        "Weekly Incarnon rotation (Steel Path Circuit, 9-week cycle, Monday 00:00 UTC)",
    ),
    "信条": (
        "tenet",
        "Tenet Weapons",
        "Ergo Tenet weapon stock and element bonuses (every 96 hours)",
    ),
    "终幕": ("coda", "Coda Weapons", "Coda weapon batch rotation (batches A/B every 96 hours)"),
    "钢精兑换": (
        "steelessence",
        "Steel Essence Shop",
        "Teshin's Steel Essence weekly rotation (Monday 00:00 UTC, 8-item cycle)",
    ),
    "碎银兑换": (
        "slivershop",
        "Riven Sliver Shop",
        "Palladino's Riven Sliver shop weekly purchase limits reset (Monday 00:00 UTC)",
    ),
    "赏金": (
        "bounties",
        "Bounties",
        "Bounty rotation (Zariman / Laboratories / 1999 / Fornax; filter by region + task, e.g. fornax racket)",
    ),
    "阿耶兑换": ("varzia", "Prime Resurgence", "Prime Resurgence rotation (Regal Aya offers)"),
    "电波": ("nightwave", "Nightwave", "Nightwave daily / weekly challenges refresh"),
}
# 额外的英文写法（含常见别称）
_EV_EN_EXTRA = {
    "fissure": "裂隙",
    "rift": "裂隙",
    "rifts": "裂隙",
    "cetus": "夜灵",
    "eidolon": "夜灵",
    "poe": "夜灵",
    "orb": "山谷",
    "orbvallis": "山谷",
    "deimos": "魔胎",
    "drift": "魔胎",
    "spiral": "双衍",
    "trader": "奸商",
    "voidtrader": "奸商",
    "arbi": "仲裁",
    "arbitrations": "仲裁",
    "incursion": "钢路侵袭",
    "alert": "警报",
    "invasion": "入侵",
    "daily": "每日特惠",
    "darvo": "每日特惠",
    "dailydeals": "每日特惠",
    "event": "活动",
    "1999": "1999日历",
    "tenets": "信条",
    "teshin": "钢精兑换",
    "sliver": "碎银兑换",
    "palladino": "碎银兑换",
    "bounty": "赏金",
    "nw": "电波",
    "resurgence": "阿耶兑换",
    "aya": "阿耶兑换",
}
_EV_BY_EN = {v[0]: k for k, v in _EV_EN.items()}
_EV_BY_EN.update(_EV_EN_EXTRA)
_TC_CYCLE_KEYS = {
    "vallis": "/Lotus/Language/Locations/VenusLandscape",
    "cambion": "/Lotus/Language/InfestedMicroplanet/SolarMapDeimosLandscapeName",
    "earth": "/Lotus/Language/Locations/Earth",
    "duviri": "/Lotus/Language/Locations/Duviri",
}


def _en_rule_toks(event_type: str, tokens: list[str]) -> list[str]:
    """旧调用读取兼容字段时仍使用 canonical 规则。"""
    event_id = event_code(event_type)
    raw = subscription_rule(event_type, tokens)
    return compatible_rule(event_id, canonical_rule(event_id, raw), raw).split()


# 中文筛选词 -> 英文展示（订阅回执里回显筛选条件用）
_RULE_ZH_EN = {
    "钢铁": "Steel Path",
    "钢路": "Steel Path",
    "普通": "Normal",
    "九重天": "Void Storms",
    "虚空": "Void",
    "古纪": "Lith",
    "前纪": "Meso",
    "中纪": "Neo",
    "后纪": "Axi",
    "安魂": "Requiem",
    "全能": "Omnia",
    "扎里曼": "Zariman",
    "实验室": "Laboratories",
    "圣所": "Sanctum",
    "熔城": "Fornax",
    "熔城联盟": "Fornax Alliance",
    "黑产": "Racket",
    "作乱": "Mayhem",
    "护送车队": "Convoy",
    "高效": "Efficient",
    "传奇": "Legendary",
}


def _rule_en(rule: str, event_type: str, *, command=False) -> str:
    """订阅筛选的英文回显：空格（且）写成 +，逗号（或）写成 or；认不出的词原样保留。"""
    from ..parser import _CN_TO_MISSION

    sep = r"[,，]"
    parts = []
    for part in re.split(sep, rule):
        words = []
        for w in part.split() if event_type == "裂隙" else [part.strip()]:
            en = _RULE_ZH_EN.get(w)
            if not en and w in _CN_TO_MISSION:
                en = _CN_TO_MISSION[w].title()
            if not en and w in _arb_zh_en():
                en = _arb_zh_en()[w]
            words.append(en or w)
        if any(words):
            parts.append((" " if command else " + ").join(x for x in words if x))
    if command:
        return ("," if event_type == "裂隙" else " ").join(parts)
    return {"赏金": " + ", "仲裁": ", "}.get(event_type, " or ").join(parts)


def _arb_zh_en() -> dict:
    from .arbitration import _ARB_ZH_EN

    return _ARB_ZH_EN


def _ev_name(ev: str) -> str:
    """事件类型的展示名：中文原键；英文模式给英文名。"""
    if i18n.uses_tc_pack():
        route = event_route(ev)
        if key := _TC_CYCLE_KEYS.get(event_code(ev)):
            return language_term(key).text
        command = i18n.tc_commands().get(route)
        return command.label if command else ui("subscription.unknown_event")
    return (_EV_EN[ev][1] if ev in _EV_EN else ev) if i18n.is_en() else ev


def _ev_cmd(ev: str) -> str:
    """事件类型作为指令词的写法（卡片里的示例）。"""
    if i18n.uses_tc_pack():
        return _ev_name(ev)
    return (_EV_EN[ev][0] if ev in _EV_EN else ev) if i18n.is_en() else ev


def _subscription_aliases():
    reviewed = i18n.tc_commands()
    aliases = _EV_BY_EN | {
        command_word(alias): event
        for event in PUSH_EVENTS
        if (command := reviewed.get(event_route(event)))
        and (event_route(event) != "cetus" or event_code(event) == "plains")
        for alias in command.aliases
    }
    if reviewed:
        for event in PUSH_EVENTS:
            if (key := _TC_CYCLE_KEYS.get(event_code(event))) and (
                name := language_term(key, "tc")
            ).resolved_locale == "tc":
                aliases[command_word(name.text)] = event
    return aliases


def subscription_rule_display(sub):
    if not sub.rule:
        return ""
    if sub.event_id == "fissures":
        from ..push import _fissure_spec

        rule = _fissure_spec(decoded_rule(sub)) or parse_fissure_filter(sub.rule)
        return rule.describe()
    return sub.rule


def split_chat_conditions(rest: list[str]):
    """与手输订阅相同的次数、时长、通知时段及剩余筛选词。"""
    duration = None
    hits = None
    window = None
    rule_parts: list[str] = []
    i = 0
    while i < len(rest):
        tok = rest[i]
        pair = tok + " " + rest[i + 1] if i + 1 < len(rest) else ""
        if hits is None:
            single_hits, pair_hits = parse_hit_count(tok), parse_hit_count(pair)
            if single_hits is not None or pair_hits is not None:
                hits = single_hits if single_hits is not None else pair_hits
                i += 1 if single_hits is not None else 2
                continue
        if duration is None and (seconds := parse_duration(tok)) is not None:
            duration = seconds
            i += 1
            continue
        if window is None:
            single, pair_window = parse_time_window(tok), parse_time_window(pair)
            if single is not None or pair_window is not None:
                window = single if single is not None else pair_window
                i += 1 if single is not None else 2
                continue
        rule_parts.append(tok)
        i += 1
    return rule_parts, duration, hits, window


@dataclass(frozen=True)
class ChatSubscription:
    sub: Subscription
    receipt: SubscriptionUpsert
    duration: int | None
    rule_parts: list[str]


async def upsert_chat_subscription(
    plugin, event, platform, event_type, rest: list[str]
) -> Reply | ChatSubscription:
    """以当前事件的投递地址、策略及发起人原子创建或更新，成功返回实际 SID。"""
    umo = group_scope(event, plugin.groups)

    def restriction():
        if reason := push_restriction(plugin, event.unified_msg_origin):
            return reason
        return None if plugin.groups.get(umo)["push"] else "subscription.push_disabled"

    def denied(reason):
        if reason != "subscription.push_disabled":
            return Reply(raw_text=push_notice(reason))
        return err_card(
            push_notice(reason),
            ui("subscription.push_disabled_fix"),
            title=ui("subscription.title"),
        )

    if block := restriction():
        return denied(block)

    rule_parts, duration, hits, window = split_chat_conditions(rest)
    if duration == 0:
        return err_card(
            ui("subscription.duration_zero"),
            ui("subscription.duration_zero_fix"),
            title=ui("subscription.title"),
        )
    now = time.time()
    event_id = event_code(event_type)
    raw_rule = subscription_rule(event_type, rule_parts)
    canonical = canonical_rule(event_id, raw_rule)
    if (
        event_id == "arbitration"
        and canonical["unknown"]
        and not (canonical["tasks"] or canonical["ratings"])
    ):
        return err_card(
            ui("subscription.arbi_no_filter"),
            ui("subscription.arbi_no_filter_fix"),
        )
    try:
        sender = event.get_sender_id()
    except Exception:
        sender = None
    owner = str(sender).strip() if type(sender) in (str, int) and sender else ""
    if not owner:
        return Reply(raw_text=ui("subscription.missing_owner"))
    scope = group_scope(event)
    sub = Subscription(
        umo=event.unified_msg_origin,
        group_key=umo if umo != event.unified_msg_origin else "",
        quota_scope=scope if scope != umo else "",
        platform=platform,
        event=event_type,
        lang=i18n.current_lang(),  # 创建时固化，之后改会话或全局语言不影响这条订阅
        rule=compatible_rule(event_id, canonical, raw_rule),
        rule_spec=canonical,
        windows={}
        if window is None or window.is_always
        else {
            "start": window.start,
            "end": window.end,
            "days": sorted(window.days) if window.days else None,
            "at_hour": window.at_hour,
        },
        until=-1 if duration == -1 else (now + duration if duration else -1),
        # 次数与时长：只写次数 ⇒ 不限时、命中 N 次取消；两者都写 ⇒ 先到为准（Subscription.consume / expired）
        once=duration is None and hits is None,
        hits_left=hits,
        # 发起人仅用于订阅归属及命中时通知本人。
        created_by=owner,
    )
    result = await plugin.subs.upsert_chat(sub, event=event, restriction=restriction)
    if result.blocked_by:
        return denied(result.blocked_by)
    if result.status in ("owner_limit", "scope_limit"):
        personal = result.status == "owner_limit"
        return err_card(
            ui(
                "subscription.owner_limit" if personal else "subscription.limit_reached",
                limit=plugin.subs.OWNER_LIMIT if personal else plugin.subs.SCOPE_LIMIT,
            ),
            ui(
                "subscription.limit_fix" if personal else "subscription.group_limit_fix",
                event=_ev_cmd(event_type) if i18n.is_en() else event_type,
            ),
            title=ui("subscription.title"),
        )
    if block := restriction():
        # 写入已经完成。保留记录并明确标为暂停，避免用户误以为通知正在发送。
        return Reply(raw_text=ui("push.saved_paused", sid=result.sid, reason=push_notice(block)))
    return ChatSubscription(sub, result, duration, rule_parts)


_RECEIPT_ID_RE = re.compile(r"#[a-f0-9]{8}")


def _dun_cancel_cmd() -> str:
    return (
        ui("subscription.cancel_command", command=i18n.tc_commands()["dun"].aliases[0])
        if i18n.uses_tc_pack()
        else ("subscribe cancel" if i18n.is_en() else "蹲 取消")
    )


async def _cancel_by_receipt_id(store, heads, *, scopes, actor, admin) -> Reply | None:
    """None 表示走常规事件/条件取消；出现 '#' 时只按精确 8 位 hex 编号处理，不退化宽删。"""
    text = unicodedata.normalize("NFKC", " ".join(str(x) for x in heads)).strip().lower()
    if "#" not in text:
        return None
    title = ui("subscription.title")
    cmd = _dun_cancel_cmd()
    if not _RECEIPT_ID_RE.fullmatch(text):
        return err_card(
            ui("subscription.cancel_id_invalid"),
            ui("subscription.help_cancel_id", command=cmd).removeprefix("· "),
            title=title,
        )
    if not await store.remove_one(text[1:], scopes=scopes, actor=actor, admin=admin):
        return Reply(title, [ui("subscription.cancel_id_not_found")])
    return Reply(title, [ui("subscription.cancel_id_done", sid=text)])


class DunCommands:
    """Mixin：蹲订阅 handler（挂载于 main.WarframeSDJK）。"""

    async def _h_dun(self, parsed, event, platform) -> Reply:
        umo = group_scope(event, getattr(self, "groups", None))
        toks = [str(t) for t in parsed.content or ()]
        operations = {"帮助": "help", "help": "help", "取消": "cancel", "cancel": "cancel"}
        ops = [
            tc_filter("dun", "operation", token) or operations.get(token.casefold())
            for token in toks
        ]

        if not toks or ops == ["help"]:
            zone = display_time.current_zone_label()
            lines = [ui("subscription.types_header", count=len(PUSH_EVENTS))]
            for ev, (desc, wired) in PUSH_EVENTS.items():
                code = event_code(ev)
                ev_disp = _ev_cmd(ev) if i18n.is_en() else ev
                ev_desc = ui(f"subscription.event_desc.{code}")
                lines.append(
                    f"· {ev_disp}　{ev_desc}" + ("" if wired else ui("subscription.not_wired_tag"))
                )
            lines += [
                ui("subscription.help_syntax"),
                ui("subscription.help_duration"),
                ui("subscription.help_hits"),
                ui("subscription.help_time", zone=zone),
                ui("subscription.help_tz_note"),
                ui("subscription.help_filter"),
                ui("subscription.help_tier"),
                ui("subscription.help_bounty"),
                ui("subscription.help_cancel_id", command=_dun_cancel_cmd()),
                ui("subscription.help_cancel"),
                ui("subscription.help_filter_tip"),
            ]
            # 2026-09-21 修：裸「蹲」应出卡片图（与其它指令一致）。
            # 原 text_only=True 是 v0.5 接手时的祖传写法，全插件唯一一处强制纯文本；
            # 渲染失败时 _build_results 本就会自动降级文字，无需在此抢降级。
            return Reply(ui("subscription.types_title"), lines)

        # 取消：「取消」位置无关——「蹲 取消」「蹲 裂隙 取消」「蹲 取消 裂隙 捕获」
        # 都合法；其余词构成筛选条件（2026-09-14 修：旧版见「取消」就删全群）。
        # 权限（2026-10-10 安全审查）：管理员可删本群任意订阅；普通成员只能删
        # **自己发起的**（created_by == 自己）—— 旧版任何群成员一句「蹲 取消」
        # 就能清空全群订阅。created_by 为空的旧订阅只有管理员能删。
        if "cancel" in ops:
            heads = [t for t, op in zip(toks, ops) if op != "cancel"]
            scopes = {umo, group_scope(event)}
            if legacy := legacy_group_scope(event):
                scopes.add(legacy)
            _admin = self._is_admin(event)
            _me = str(event.get_sender_id() or "").strip()

            id_reply = await _cancel_by_receipt_id(
                self.subs, heads, scopes=scopes, actor=_me, admin=_admin
            )
            if id_reply is not None:
                return id_reply

            def _mine(s) -> bool:
                return _admin or (bool(_me) and s.created_by == _me)

            if not heads:
                removed = await self.subs.remove(lambda s: s.scope in scopes and _mine(s))
                if removed:
                    return Reply(
                        ui("subscription.title"),
                        [
                            ui(
                                "subscription.cancel_all_group"
                                if _admin
                                else "subscription.cancel_all_own",
                                count=removed,
                            )
                        ],
                    )
                return err_card(
                    ui("subscription.empty_group" if _admin else "subscription.empty_own"),
                    ui("subscription.empty_fix"),
                    title=ui("subscription.title"),
                )
            selected_event, rest, _exact, _fuzzy, _label = build_cancel_selector(
                umo, heads, event_aliases=_subscription_aliases(), scopes=scopes
            )
            if i18n.is_en():  # 标签回显玩家写的英文原词，而不是并入后的中文内部键
                _label = " ".join(
                    str(t)
                    for t in (parsed.content or [])
                    if str(t).lower() not in ("cancel", "取消")
                )
            scoped = [s for s in self.subs.all() if s.scope in scopes and _mine(s)]
            matches = [s for s in scoped if _exact(s)]
            ambiguous = not selected_event and len({s.event_id for s in matches}) > 1
            if ambiguous or (not matches and rest):
                if not matches:
                    matches = [s for s in scoped if _fuzzy(s)]
                candidates = sorted({(s.event, s.rule) for s in matches})
                if candidates:
                    cancel_prefix = _dun_cancel_cmd()
                    return Reply(
                        ui("subscription.cancel_choose_title"),
                        [
                            ui(
                                "subscription.cancel_choose_row",
                                command=cancel_prefix,
                                event=_ev_cmd(ev) if i18n.is_en() else ev,
                                rule=(
                                    _rule_en(rule, ev, command=True)
                                    if i18n.is_en() and not i18n.uses_tc_pack()
                                    else rule
                                ),
                            )
                            for ev, rule in candidates
                        ],
                    )
            selected = {s.sid for s in matches}
            removed = await self.subs.remove(
                lambda s: s.scope in scopes and _mine(s) and s.sid in selected
            )
            if removed:
                return Reply(
                    ui("subscription.title"),
                    [ui("subscription.cancel_matched", label=_label, count=removed)],
                )
            return err_card(
                ui(
                    "subscription.cancel_none_group" if _admin else "subscription.cancel_none_own",
                    label=_label,
                ),
                ui("subscription.cancel_none_fix"),
                title=ui("subscription.title"),
            )

        # daily followed by an hour is a window, distinct from the Daily Deal alias.
        event_tokens = list(toks)
        for i, tok in enumerate(event_tokens[:-1]):
            if tok.casefold() == "daily" and event_tokens[i + 1].isdecimal():
                event_tokens[i : i + 2] = [tok + " " + event_tokens[i + 1], ""]
        event_type, rest = subscription_event(
            [token for token in event_tokens if token], event_aliases=_subscription_aliases()
        )
        if len(toks) >= 2 and ops[1] == "help" and event_type:
            code = event_code(event_type)
            ev_disp = _ev_name(event_type) if i18n.is_en() else event_type
            ev_example = (
                ui(
                    "subscription.event_help_fissures_example",
                    event=_ev_cmd(event_type) if i18n.is_en() else event_type,
                )
                if event_type == "裂隙"
                else ""
            )
            return Reply(
                raw_text=ui(
                    "subscription.event_help",
                    event=ev_disp,
                    desc=ui(f"subscription.event_desc.{code}"),
                    example=ev_example,
                )
            )
        # 没有识别出事件类型，且第一项不是「帮助/取消」时，**不要**静默降级
        # 为「裂隙 + 筛选=...」——这正是玩家反馈「蹲功能不生效」的根因：地点词
        # 被错当成裂隙筛选加入订阅，而该地点根本不刷裂隙，所以永远不会触发。
        if event_type is None:
            # ★ 2026-10-03（线上实证）：用户写「蹲 钢铁t5歼灭」漏了类型词，
            #   收到「未识别」一头雾水。**只提示不改语义**（不做静默推断，
            #   2026-09-14 的教训）——像裂隙筛选词的补一句正确写法。
            _fis_like = next(
                (t for t in toks if any(w in t.lower() for w in FISSURE_MODIFIER_WORDS)), ""
            )
            _sug = ui("subscription.fissure_word_hint", word=_fis_like) if _fis_like else ""
            _first = (
                str(parsed.content[0])
                if i18n.is_en() and parsed.content
                else (toks[0] if toks else "")
            )
            return err_card(
                ui("subscription.unknown_type", word=_first),
                ui("subscription.unknown_type_fix"),
                (
                    ui("subscription.watchable_types_label"),
                    " / ".join(_ev_cmd(ev) for ev, (_, ok) in PUSH_EVENTS.items() if ok),
                ),
                _sug,
                title=ui("subscription.title"),
            )
        # 「蹲 类型」正常订阅路径：此处 event_type 已确定，必须先取 desc/wired，
        # 否则下面 `if not wired` 会在未赋值分支触发 NameError（「蹲 类型」直接失效的根因）。
        desc, wired = PUSH_EVENTS[event_type]
        if not wired:
            return err_card(
                ui(
                    "subscription.not_wired_reason",
                    event=_ev_name(event_type) if i18n.is_en() else event_type,
                    desc=ui(f"subscription.event_desc.{event_code(event_type)}"),
                ),
                ui("subscription.not_wired_fix"),
                title=ui("subscription.title"),
            )
        outcome = await upsert_chat_subscription(self, event, platform, event_type, rest)
        if isinstance(outcome, Reply):
            return outcome
        sub, result = outcome.sub, outcome.receipt
        duration, rule_parts = outcome.duration, outcome.rule_parts
        hits = result.hits_left
        hours = duration / 3600 if duration else 0
        duration_en = f"{hours:g} {'hour' if hours == 1 else 'hours'}"
        hits_en = f"{hits} {'hit' if hits == 1 else 'hits'}"
        if i18n.uses_tc_pack():
            if hits is not None and duration and duration > 0:
                dur_text = ui("subscription.duration.first_limit", hours=f"{hours:g}", hits=hits)
            elif hits is not None and duration == -1:
                dur_text = ui("subscription.duration.hits_unlimited", hits=hits)
            elif hits is not None:
                dur_text = ui("subscription.duration.hits", hits=hits)
            elif duration == -1:
                dur_text = ui("subscription.duration.forever")
            elif duration:
                dur_text = ui("subscription.duration.hours", hours=f"{hours:g}")
            else:
                dur_text = ui("subscription.duration.once")
        elif hits is not None:
            # 规则（维护者 10-17）：只写时长 ⇒ 不限次数；只写次数 ⇒ 命中 N 次取消；两者一起写 ⇒ 都生效、先到为准
            if duration and duration != -1:
                dur_text = (
                    f"cancels after {hits_en} within {duration_en} (whichever comes first)"
                    if i18n.is_en()
                    else f"{duration // 3600} 小时内命中 {hits} 次即取消（先到为准）"
                )
            else:
                dur_text = (
                    (
                        f"cancels after {hits_en} (no time limit)"
                        if i18n.is_en()
                        else f"命中 {hits} 次后取消（不限时）"
                    )
                    if duration == -1
                    else (f"cancels after {hits_en}" if i18n.is_en() else f"命中 {hits} 次后取消")
                )
        else:
            dur_text = (
                ("Permanent" if i18n.is_en() else "永久")
                if duration == -1
                else (
                    (duration_en if i18n.is_en() else f"{duration // 3600} 小时")
                    if duration
                    else ("Cancels after the first hit" if i18n.is_en() else "命中一次即取消")
                )
            )
        win_text = sub.time_window().describe(i18n.current_lang())
        zone = display_time.current_zone_label()
        rule_text = sub.rule or ui("subscription.none")
        if sub.event_id == "fissures" and sub.rule:
            rule_text += f"（{parse_fissure_filter(sub.rule).describe()}）"
        _rule_show = sub.rule
        if i18n.uses_tc_pack():
            rule_text = subscription_rule_display(sub) or ui("subscription.none")
            _rule_show = rule_text
        elif i18n.is_en():
            _rule_show = _rule_en(sub.rule, event_type)
            rule_text = _rule_show or "None"
        _ev_show = _ev_name(event_type)
        _plat = (
            ui("platform.international")
            if platform in PLATFORM_DISPLAY
            else (str(platform).upper() if i18n.is_en() else platform)
        )
        if i18n.uses_tc_pack():
            command = i18n.tc_commands()["dun"].aliases[0]
            cancel = ui("subscription.cancel_command", command=command)
            cancel_event = ui(
                "subscription.cancel_event_command", command=command, event=_ev_cmd(event_type)
            )
        else:
            cancel, cancel_event = (
                ("subscribe cancel", f"subscribe {_ev_cmd(event_type)} cancel")
                if i18n.is_en()
                else ("蹲 取消", f"蹲 {event_type} 取消")
            )
        lines = [
            ui(
                "subscription.updated" if result.status == "updated" else "subscription.created",
                sid=result.sid,
                event=_ev_show,
                duration=dur_text,
            ),
            ui("subscription.cancel", cancel=cancel, cancel_event=cancel_event),
            ui("subscription.receipt_cancel", command=cancel, sid=result.sid),
            ui("subscription.heading"),
            ui("subscription.type", event=_ev_show, platform=_plat),
            ui("subscription.filter", rule=rule_text),
            ui("subscription.duration", duration=dur_text),
            ui("subscription.time", window=win_text, zone=zone),
        ]
        if result.status == "created":
            lines.append(ui("subscription.queued", sid=result.sid))
        # ★ 筛选词「写错/用在不支持的类型上」必须当场说清（铁律 A：不能静默失效）。
        #   2026-09-19 玩家反馈「蹲 仲裁 高效 永久」没生效 —— 一半原因就是
        #   仲裁的筛选词当时被整体忽略，用户看不到任何提示。
        if sub.rule and not _arbi.rule_supported(event_type):
            lines.append(
                ui(
                    "subscription.filter_unsupported",
                    event=_ev_show if i18n.is_en() else event_type,
                    rule=_rule_show if i18n.is_en() else sub.rule,
                )
            )
        elif event_type == "裂隙":
            # ★ 2026-10-16：识别不了的残余按节点 / 星球名子串匹配 —— 写错就永远不命中，当场说清。
            _sub_names = [
                g["substr"] for g in parse_fissure_filter(sub.rule).groups if g.get("substr")
            ]
            if _sub_names:
                lines.append(
                    ui(
                        "subscription.fissure_substr_warn",
                        names=ui("common.list_separator").join(_sub_names),
                    )
                )
        elif event_type == "仲裁":
            _types, _ratings, _unknown = _arbi.parse_rule(sub.rule)
            if _unknown:
                from .arbitration import _arb_types_display

                lines.append(
                    ui(
                        "subscription.arbi_unknown_words",
                        words=ui("common.list_separator").join(_unknown),
                        types=_arb_types_display(_arbi.TYPES_STR),
                    )
                )
            if _ratings:
                lines.append(ui("subscription.arbi_ratings_note", ratings="/".join(_ratings)))
        if event_type == "裂隙":
            # 2026-09-26 的「空格陷阱」提示（多词 = 取或，请连写）已随 10-16 语义统一（空格 = 且）删除。
            # ★ 2026-10-03：档位写法越界（T0/T7/T9、孤立的 t、T5x…）当场提示，
            #   不静默（铁律 A）；合法 T1–T6 返回空串。
            _t_hint = fissure_tier_hint(rule_parts)
            if _t_hint:
                lines.append(ui("subscription.tier_range_warn"))
        if event_type == "赏金" and rule_parts:
            # ★ C2（2026-10-03）：赏金筛选建议带地区词（否则任何地区命中都推）。
            #   只提示、不改语义（rule 原样落库）。
            _tags = parse_bounty_rule(" ".join(rule_parts))["tags"]
            if not _tags:
                lines.append(ui("subscription.bounty_region_tip"))
        return Reply(
            ui(
                "subscription.title" if result.status == "updated" else "subscription.created_title"
            ),
            lines,
        )
