"""Narrow WebChat actions for the local drop table and the invoking player's checklist."""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
from collections import OrderedDict
from dataclasses import dataclass, field

from . import render as card_text, checklist, collection, display_time, drop_results, i18n, today
from .commands import directory
from .commands.base import Reply
from .inline_session import is_webchat, session_binding
from .mod_search import COMMANDS as MOD_COMMANDS
from .mod_search import MODES as MOD_MODES
from .player_cards import ToolReply, checklist_doc, checklist_reply, drop_reply, localized
from .player_storage import validate_edit

NAME = "player-tools"
QUERY = "astrbot_plugin_warframe_sdjkbot:drops_query"
SET = "astrbot_plugin_warframe_sdjkbot:checklist_set"
SYNC = "astrbot_plugin_warframe_sdjkbot:checklist_sync"
VISIBILITY = "astrbot_plugin_warframe_sdjkbot:checklist_visibility"
REFRESH = "astrbot_plugin_warframe_sdjkbot:today_refresh"
VIEW_SPEC = {
    "name": NAME,
    "target": "chat_message",
    "version": 1,
    "title": "掉落、清单与今日",
    "actions": [QUERY, SET, SYNC, VISIBILITY, REFRESH],
}
_FIELDS = {
    QUERY: {"revision", "mode", "query"},
    SET: {"revision", "task", "done"},
    SYNC: {"revision"},
    VISIBILITY: {"revision", "task", "hidden"},
    REFRESH: {"revision"},
    **collection.FIELDS,
}
ACTIONS = frozenset(_FIELDS)
_KINDS = {
    QUERY: ("drops",),
    SET: ("checklist", "today"),
    SYNC: ("checklist", "today"),
    VISIBILITY: ("checklist",),
    REFRESH: ("today",),
    **{action: collection.KINDS for action in collection.FIELDS},
}
MAX_CARDS = 512
MAX_BYTES = 512 * 1024
_UNAVAILABLE = "卡片已失效或权限有变化，请重新发送指令。"


@dataclass
class _Card:
    # No raw query, public lookup results, player ID or list of checkmarks retained.
    binding: str
    kind: str
    lang: str
    scope: str
    until: dict
    platform: str = "pc"
    world: dict | None = None
    revision: int = 1
    view_id: str = ""
    last_action: str = ""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _periods(doc):
    if doc["kind"] in ("checklist", "today"):
        return {r["task"]: r["until"] for r in doc["rows"]}
    return {}


def _bounded(doc):
    return len(json.dumps(doc, ensure_ascii=False, allow_nan=False).encode()) <= MAX_BYTES


class PlayerTools:
    def __init__(self, plugin):
        self.plugin = plugin
        self.book = checklist.Checklist(plugin.data_dir / "checklist.sqlite3")
        self.collection = collection.Collection(plugin, self.book.path)
        self.handlers = {
            "checklist": self.tasks,
            "drops": self.drops,
            "today": self.summary,
            **{key: self.collect for key in collection.KINDS},
        }
        self._cards = OrderedDict()

    async def collect(self, parsed, event, platform):
        return await self.collection.reply(parsed, event, platform, i18n.current_lang())

    async def _summary_data(self, event, platform, lang, world=None, change=None, until=None):
        blocked = directory.disabled_for(self.plugin, event)
        if world is None:
            world = await today.fetch(self.plugin, platform, blocked, lang)
        tasks = None
        reason = ""
        if "checklist" not in directory.disabled_for(self.plugin, event):
            try:
                owner = checklist.identity(event)
                progress = await self.book.access(owner, change, expected_until=until)
                tasks = checklist_doc(self.plugin, event, progress, "all", lang)
            except (ValueError, OSError, sqlite3.Error):
                if change:
                    raise ValueError("清单暂时无法读写，请稍后重试。") from None
                reason = "unavailable"
        elif change:
            raise ValueError(_UNAVAILABLE)
        return today.combine(self.plugin, event, tasks, world, lang, platform, reason)

    async def summary(self, parsed, event, platform):
        return today.reply(await self._summary_data(event, platform, i18n.current_lang()))

    async def drops(self, parsed, event, platform):
        lang = i18n.current_lang()
        try:
            doc = await asyncio.to_thread(
                drop_results.project,
                " ".join(parsed.content),
                "mod" if (parsed.command_raw or "").casefold() in MOD_COMMANDS else "auto",
                lang,
            )
        except (OSError, ValueError, KeyError, TypeError):
            return Reply(
                raw_text=localized(lang)(
                    "本地掉落表不可用，请检查数据文件。",
                    "Local drop table unavailable. Check the data files.",
                    "本機掉落表無法使用，請檢查資料檔。",
                )
            )
        return drop_reply(doc, parsed.page)

    async def tasks(self, parsed, event, platform):
        lang = i18n.current_lang()
        t = localized(lang)
        try:
            owner = checklist.identity(event)
        except ValueError:
            return Reply(
                raw_text=t(
                    "无法确认玩家身份，清单未读取或修改。",
                    "A player ID is required to access the checklist.",
                    "無法確認玩家身分，清單未讀取或修改。",
                )
            )
        try:
            scope, change = checklist.parse_request(parsed.content)
            if change:
                validate_edit(parsed)
        except ValueError:
            return Reply(
                raw_text=t(
                    "未修改清单。用「清单」查看编号，再发「清单 完成 突击」或「清单 撤销 5」。",
                    "No changes. Use checklist, checklist done sortie or checklist undo 5.",
                    "未修改清單。用「清單」查看編號，再發「清單 完成 突擊」或「清單 撤銷 5」。",
                )
            )
        try:
            progress = await self.book.access(owner, change)
        except (OSError, sqlite3.Error):
            return Reply(
                raw_text=t(
                    "清单暂时无法读写，请稍后重试。",
                    "Checklist unavailable. Try again shortly.",
                    "清單暫時無法讀寫，請稍後重試。",
                )
            )
        return checklist_reply(checklist_doc(self.plugin, event, progress, scope, lang), change)

    def open(self, event, reply: ToolReply):
        if not is_webchat(event) or not reply.payload:
            return None
        token = secrets.token_hex(16)
        data = dict(reply.payload, token=token, revision=1)
        if data["kind"] in directory.disabled_for(self.plugin, event) or not _bounded(data):
            return None
        try:
            binding = session_binding(event, self.plugin.groups, token)
            text = card_text.text_card(
                reply.title, reply.lines, reply.footer, semantic=reply.card_page()
            )
            name = collection.NAME if data["kind"] in collection.KINDS else NAME
            result = event.view_result(name=name, title=reply.title, data=data, text=text)
        except (TypeError, ValueError, AttributeError, KeyError):
            return None
        self._cards[token] = _Card(
            binding,
            data["kind"],
            data["lang"],
            data.get("scope", ""),
            _periods(data),
            data.get("platform", "pc"),
            data.get("world"),
        )
        while len(self._cards) > MAX_CARDS:
            self._cards.popitem(last=False)
        return result

    def _authorize(self, event, token, card):
        if (
            self._cards.get(token) is not card
            or getattr(self.plugin, "_terminating", False)
            or card.kind in directory.disabled_for(self.plugin, event)
            or card.binding != session_binding(event, self.plugin.groups, token)
        ):
            raise ValueError(_UNAVAILABLE)

    async def handle(self, event):
        action = event.get_ui_interaction() if is_webchat(event) else None
        if (
            not action
            or action.source != "view"
            or action.action_id not in _FIELDS
            or not action.interaction_id
        ):
            raise ValueError("不支持的操作。")
        view, args, act = action.view, action.data, action.action_id
        if (
            not view
            or not view.id
            or view.name != (collection.NAME if act in collection.FIELDS else NAME)
            or type(view.version) is not int
            or view.version != 1
            or type(view.revision) is not int
            or view.revision < 1
            or type(view.data) is not dict
            or type(view.data.get("revision")) is not int
            or view.data["revision"] != view.revision
            or type(view.data.get("token")) is not str
            or type(args) is not dict
            or args.keys() != _FIELDS[act]
            or type(args["revision"]) is not int
            or args["revision"] != view.revision
        ):
            raise ValueError("请使用最新版本的卡片。")
        token = view.data["token"]
        card = self._cards.get(token)
        if card is None or card.kind not in _KINDS[act] or view.data.get("kind") != card.kind:
            raise ValueError(_UNAVAILABLE)
        async with card.lock:
            self._authorize(event, token, card)
            if (
                (card.view_id and view.id != card.view_id)
                or view.revision != card.revision
                or action.interaction_id == card.last_action
            ):
                raise ValueError("请使用最新版本的卡片。")
            provider = getattr(self.plugin, "locales", None)
            registry = await provider.request() if provider else i18n.registry()
            if registry.normalize(card.lang) != card.lang:
                raise ValueError(_UNAVAILABLE)
            self._authorize(event, token, card)
            with (
                i18n.use_registry(registry),
                i18n.use_lang(card.lang),
                display_time.use_zone(self.plugin.cfg.get("display_timezone")),
            ):
                if act == QUERY:
                    if (
                        type(args["query"]) is not str
                        or not 0 < len(args["query"].strip())
                        or len(args["query"]) > drop_results.MAX_QUERY
                        or type(args["mode"]) is not str
                        or args["mode"] not in ("auto", "item", "source", *MOD_MODES)
                    ):
                        raise ValueError("请检查搜索条件。")
                    doc = await asyncio.to_thread(
                        drop_results.project, args["query"], args["mode"], card.lang
                    )
                elif act in collection.FIELDS:
                    doc = await self.collection.action(event, card, act, args)
                else:
                    doc = await self._tasks_action(event, card, act, args)
            self._authorize(event, token, card)
            doc.update(token=token, revision=card.revision + 1)
            if not _bounded(doc):
                raise ValueError("结果太多，请缩小查询范围。")
            result = event.view_result(data=doc)
            card.until = _periods(doc)
            card.world = doc.get("world")
            card.revision += 1
            card.view_id = view.id
            card.last_action = action.interaction_id
            self._cards.move_to_end(token)
            return result

    async def _tasks_action(self, event, card, act, args):
        change = until = None
        if act in (SET, VISIBILITY) and "checklist" in directory.disabled_for(self.plugin, event):
            raise ValueError(_UNAVAILABLE)
        if act == SET:
            key = args["task"]
            if type(key) is not str or key not in card.until or type(args["done"]) is not bool:
                raise ValueError("请检查勾选项。")
            change = (key, args["done"])
            # The authoritative deadline is kept on the server. A stale click
            # refreshes the old card without marking the new day's task.
            until = card.until[key]
        elif act == VISIBILITY:
            key = args["task"]
            if type(key) is not str or key not in card.until or type(args["hidden"]) is not bool:
                raise ValueError("请检查显示项目。")
            change = checklist.Visibility(key, args["hidden"])
        if card.kind == "today":
            return await self._summary_data(
                event,
                card.platform,
                card.lang,
                None if act == REFRESH else card.world,
                change,
                until,
            )
        try:
            progress = await self.book.access(
                checklist.identity(event), change, expected_until=until
            )
        except (OSError, sqlite3.Error):
            raise ValueError("清单暂时无法读写，请稍后重试。") from None
        return checklist_doc(self.plugin, event, progress, card.scope, card.lang)
