"""裂隙消息视图。每个插件实例持有一个 FissureWatch，宿主负责保存及鉴权消息快照。"""

from __future__ import annotations


import asyncio
import hashlib
import json
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from uuid import uuid4

if "." in __package__:
    from ..core.profile import PROFILE
    from ..core.fissure_snapshot import FissureReply, FissureSnapshot, MAX_ROWS, FILTER_LIMITS  # noqa: F401
    from ..core import display_time, i18n
    from ..core import formatters, de_worldstate  # noqa: F401 - public fixture hooks
    from ..core.commands.base import Reply
    from ..core.commands.dun import split_chat_conditions, upsert_chat_subscription
    from ..core.parser import (
        fissure_tier_hint,
        parse,
        parse_fissure_filter,
        parse_time_window,
        tc_filter,
    )
    from ..core.card_text import text_card
    from ..core.command_catalog import _global_disabled_commands
    from ..core.push import push_restriction
    from ..core.ui_messages import push_notice
    from ..core.store import finish_write, group_scope
else:
    from core.profile import PROFILE
    from core.fissure_snapshot import FissureReply, FissureSnapshot, MAX_ROWS, FILTER_LIMITS  # noqa: F401
    from core import display_time, i18n
    from core import formatters, de_worldstate  # noqa: F401 - public fixture hooks
    from core.commands.base import Reply
    from core.commands.dun import split_chat_conditions, upsert_chat_subscription
    from core.parser import (
        fissure_tier_hint,
        parse,
        parse_fissure_filter,
        parse_time_window,
        tc_filter,
    )
    from core.card_text import text_card
    from core.command_catalog import _global_disabled_commands
    from core.push import push_restriction
    from core.ui_messages import push_notice
    from core.store import finish_write, group_scope

NAME = "fissure-watch"
_PREFIX = PROFILE.action_id("fissure_")
FILTER, REFRESH, CONFIRM = (_PREFIX + suffix for suffix in ("filter", "refresh", "confirm"))
VIEW_SPEC = {
    "name": NAME,
    "target": "chat_message",
    "version": 1,
    "title": "裂隙与蹲点",
    "actions": [FILTER, REFRESH, CONFIRM],
}
REFRESH_MS = 45_000


class FissureViewError(ValueError):
    """可以向当前玩家展示的动作拒绝原因。"""


def supports_view(event) -> bool:
    return getattr(
        getattr(event, "platform_meta", None), "support_ui_interaction", False
    ) is True and all(
        callable(getattr(event, name, None))
        for name in (
            "view_result",
            "get_ui_interaction",
            "get_platform_id",
            "get_session_id",
            "get_sender_id",
        )
    )


def _binding(event, groups, token):
    """历史快照用每张卡独立的摘要核对来源，不向前端发送会话或玩家标识。"""
    platform = event.get_platform_id()
    session = event.get_session_id()
    extra = getattr(event, "get_extra", None)
    ids = (
        platform,
        session,
        event.get_sender_id(),
        extra("view_history_platform_id", platform) if extra else platform,
        extra("view_session_id", session) if extra else session,
        event.unified_msg_origin,
        group_scope(event, groups),
        group_scope(event),
    )
    if not all(isinstance(value, str) and value.strip() for value in ids):
        raise FissureViewError("无法确认当前会话或玩家，请重新查询裂隙。")
    return hashlib.sha256(json.dumps([token, *ids], ensure_ascii=False).encode()).hexdigest()


def _command(query, window, platform, flt):
    if hint := fissure_tier_hint(query):
        raise FissureViewError(hint)
    words = query.split()
    if query and not flt.groups:
        raise FissureViewError("请输入有效的裂隙筛选条件，或清空以查看全部。")
    if any(
        w.casefold() in {"取消", "帮助", "cancel", "help"} or tc_filter("dun", "operation", w)
        for w in words
    ):
        raise FissureViewError("筛选栏仅接受裂隙条件。")
    period = parse_time_window(window) if window else None
    if window and period is None:
        raise FissureViewError("通知时段无效，可写「22到8」或「周5 22到8」。")
    command = " ".join(filter(None, ("蹲 裂隙", query, window, f"-{platform}")))
    parsed = parse(command)
    rule, duration, hits, parsed_period = split_chat_conditions(parsed.content[1:])
    if (
        parsed.command != "dun"
        or parsed.modifiers != [f"-{platform}"]
        or parsed.content[:1] != ["裂隙"]
        or rule != words
        or parsed_period != period
        or duration is not None
        or hits is not None
        or parsed.unknown_modifiers
    ):
        raise FissureViewError("请将裂隙条件和通知时段分别填写。")
    return command


def _preview(data, now):
    flt = parse_fissure_filter(data["query"])
    data["visible"] = [
        i for i, row in enumerate(data["rows"]) if row["expiry"] > now and flt.match(row)
    ]
    data["zone"] = display_time.current_zone_label()
    try:
        data["command"] = _command(data["query"], data["window"], data["platform"], flt)
    except FissureViewError as exc:
        data.update(command="", notice=str(exc))


@dataclass
class _Card:
    revision: int
    view_id: str = ""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_request: tuple | None = None
    last_data: dict | None = None


class FissureWatch:
    """open(event, reply) 返回可选首次结果，handle(event) 返回当前实例的替换结果。"""

    def __init__(self, plugin):
        self.plugin = plugin
        self._cards: OrderedDict[str, _Card] = OrderedDict()
        self._closed = False

    def close(self):
        self._closed = True
        self._cards.clear()

    def _remember(self, token, card):
        if len(self._cards) >= 256:
            key = next((k for k, v in self._cards.items() if not v.lock.locked()), None)
            if key is None:
                raise FissureViewError("当前操作较多，请稍后刷新。")
            del self._cards[key]
        self._cards[token] = card
        return card

    def open(self, event, reply):
        snapshot = getattr(reply, "fissure_view", None)
        if self._closed or snapshot is None or not supports_view(event):
            return None
        token = uuid4().hex
        try:
            binding = _binding(event, self.plugin.groups, token)
        except FissureViewError:
            return None
        data = dict(
            token=token,
            binding=binding,
            view_id="",
            revision=1,
            platform=snapshot.platform,
            lang=i18n.current_lang(),
            query=snapshot.query,
            window="",
            rows=snapshot.rows,
            fetched_at=snapshot.fetched_at,
            refresh_at=snapshot.fetched_at + REFRESH_MS,
            confirmed=None,
            notice="",
        )
        self._set_subscription_state(event, data)
        with display_time.use_zone(self.plugin.cfg.get("display_timezone")):
            _preview(data, snapshot.fetched_at)
        fallback = text_card(reply.title, reply.lines, reply.footer, semantic=reply.card_page())
        result = event.view_result(name=NAME, title=reply.title, data=data, text=fallback)
        try:
            self._remember(token, _Card(1))
        except FissureViewError:
            return None
        return result

    def _action_block(self, event, *, confirm: bool) -> str:
        """设置未就绪时仍可展示已有快照。所有动作都要核对实时会话权限。"""
        groups = self.plugin.groups
        if groups is None:
            return i18n.format_ui("fissure.settings_pending")
        scope = group_scope(event, groups)
        disabled = groups.disabled_commands(scope) | _global_disabled_commands(self.plugin.cfg)
        if "fissures" in disabled or (confirm and "dun" in disabled):
            return i18n.format_ui("command.disabled_in_group")
        if not confirm:
            return ""
        if block := push_restriction(self.plugin, event.unified_msg_origin):
            return push_notice(block)
        if not groups.get(scope)["push"]:
            return push_notice("subscription.push_disabled")
        return ""

    def _set_subscription_state(self, event, data):
        notice = self._action_block(event, confirm=True)
        data.update(can_subscribe=not notice, push_blocked=notice)

    def _authorize(self, event, data, confirm=False):
        groups = self.plugin.groups
        if self._closed or data["binding"] != _binding(event, groups, data["token"]):
            raise FissureViewError("此卡仅供创建它的玩家在原会话中操作。")
        if notice := self._action_block(event, confirm=confirm):
            raise FissureViewError(notice)

    async def handle(self, event):
        action = event.get_ui_interaction() if supports_view(event) else None
        if not action or action.source != "view" or action.action_id not in VIEW_SPEC["actions"]:
            raise FissureViewError("不支持的裂隙视图动作。")
        view = action.view
        if (
            view.name != NAME
            or view.version != 1
            or not view.id
            or type(view.revision) is not int
            or view.revision < 1
            or not action.interaction_id
        ):
            raise FissureViewError("视图来源或版本无效。")
        data = view.data
        if data.get("view_id") not in ("", view.id) or data.get("revision") != view.revision:
            raise FissureViewError("快照版本或来源已变更，请重新打开卡片。")
        confirm = action.action_id == CONFIRM
        self._authorize(event, data, confirm)
        args = {} if action.data is None else action.data
        limits = FILTER_LIMITS if action.action_id == FILTER else {}
        if not isinstance(args, dict) or args.keys() != limits.keys():
            raise FissureViewError("视图参数无效。")
        for key, value in args.items():
            if not isinstance(value, str) or len(value) > limits[key]:
                raise FissureViewError("筛选或时段格式无效。")
            if value and not value.replace("　", " ").isprintable():
                raise FissureViewError("筛选和时段须写在同一行。")
        token = data["token"]
        card = self._cards.get(token)
        if card is None:
            # 重载或缓存淘汰后，仅允许用宿主持久化的授权快照重新预览。
            if confirm:
                raise FissureViewError("请先刷新历史卡，核对后再确认。")
            card = self._remember(token, _Card(view.revision, view.id))
        self._cards.move_to_end(token)
        request = (
            view.revision,
            action.interaction_id,
            action.action_id,
            tuple(sorted(args.items())),
        )
        async with card.lock:
            provider = getattr(self.plugin, "locales", None)
            locales = await provider.request() if provider else i18n.registry()
            self._authorize(event, data, confirm)
            if card.view_id and card.view_id != view.id:
                raise FissureViewError("视图实例不匹配。")
            if request == card.last_request:
                return event.view_result(data=card.last_data)
            if view.revision != card.revision or (
                card.last_request and action.interaction_id == card.last_request[1]
            ):
                raise FissureViewError("快照版本已变更，请重新核对。")
            card.view_id = view.id
            updated = dict(data, revision=view.revision + 1, view_id=view.id, notice="")
            if locales.normalize(data["lang"]) != data["lang"]:
                raise FissureViewError("此卡的语言包已变更，请重新查询裂隙。")
            with (
                i18n.use_registry(locales),
                i18n.use_lang(data["lang"]),
                display_time.use_zone(self.plugin.cfg.get("display_timezone")),
            ):

                async def apply():
                    await self._apply(event, updated, action.action_id, args)
                    self._set_subscription_state(event, updated)
                    card.revision = updated["revision"]
                    card.last_request, card.last_data = request, updated

                # 写入一旦开始，等待实际 SID 和回执一同收口，即使等待 UI 的协程被取消。
                if confirm:
                    await finish_write(apply())
                else:
                    await apply()
            return event.view_result(data=updated)

    async def _apply(self, event, data, action, args):
        now = int(time.time() * 1000)
        previous = data["visible"]
        previous_command, previous_zone = data["command"], data["zone"]
        if action == FILTER:
            data.update(query=args["query"].strip(), window=args["window"].strip())
        _preview(data, now)
        expired = action == CONFIRM and previous != data["visible"]
        if action == REFRESH or now >= data["refresh_at"] or expired:
            if "." in __package__:
                from ..core.api_client import WarframeAPIError, public_error_text
            else:
                from core.api_client import WarframeAPIError, public_error_text

            try:
                rows = await self.plugin.client.fissures(data["platform"])
            except WarframeAPIError as exc:
                raise FissureViewError(public_error_text(exc)) from exc
            self._authorize(event, data, action == CONFIRM)
            snapshot = FissureSnapshot.capture(rows, data["platform"], data["query"])
            if snapshot is None:
                raise FissureViewError("当前裂隙数据无法生成完整快照，请使用文字查询。")
            data.update(
                rows=snapshot.rows,
                fetched_at=snapshot.fetched_at,
                refresh_at=snapshot.fetched_at + REFRESH_MS,
            )
            _preview(data, snapshot.fetched_at)
            if action == CONFIRM and data["command"]:
                data["notice"] = "裂隙列表已刷新，请核对条件后再次确认。"
            return
        if action != CONFIRM or not data["command"]:
            return
        if previous_command != data["command"] or previous_zone != data["zone"]:
            data["notice"] = "指令或通知时区已变更，请核对后再次确认。"
            return
        if data["confirmed"] and data["confirmed"]["command"] == data["command"]:
            return
        self._authorize(event, data, confirm=True)
        outcome = await upsert_chat_subscription(
            self.plugin,
            event,
            data["platform"],
            "裂隙",
            data["query"].split() + data["window"].split(),
        )
        if isinstance(outcome, Reply):
            data["notice"] = outcome.raw_text or "\n".join(outcome.lines)
        else:
            data["confirmed"] = {"command": data["command"], "sid": outcome.receipt.sid}
