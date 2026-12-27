"""Collection routing. No writes from fuzzy matches or implicit link expansion."""

from __future__ import annotations

import asyncio
import sqlite3

from . import checklist, collection_catalog, collection_links
from .collection_cards import collection_doc, collection_reply, view_doc
from .collection_request import Request, parse_request
from .collection_store import Edit, Shelf
from .commands import directory
from .commands.base import Reply
from .inline_session import is_webchat
from .player_cards import localized
from .player_storage import validate_edit

KINDS = ("mastery", "foundry")
NAME = "collection"
EDIT = "astrbot_plugin_warframe_sdjkbot:collection_edit"
SYNC = "astrbot_plugin_warframe_sdjkbot:collection_sync"
LOOK = "astrbot_plugin_warframe_sdjkbot:collection_lookup"
FIELDS = {
    EDIT: {"revision", "field", "item", "value", "before"},
    SYNC: {"revision"},
    LOOK: {"revision", "part", "source", "squad"},
}
VIEW_SPEC = {
    "name": NAME,
    "target": "chat_message",
    "version": 1,
    "title": "缺件与精通",
    "actions": list(FIELDS),
}


class Collection:
    def __init__(self, plugin, path):
        self.plugin = plugin
        self.shelf = Shelf(path)

    async def reply(self, parsed, event, platform, lang):
        t = localized(lang)
        try:
            owner = checklist.identity(event)
        except ValueError:
            return Reply(
                raw_text=t(
                    "无法确认玩家身份，未读取个人记录。",
                    "A player ID is required.",
                    "無法確認玩家身分，未讀取個人記錄。",
                )
            )
        index = await asyncio.to_thread(collection_catalog.catalog, lang)
        try:
            request = parse_request(index, parsed.command, parsed.content)
            if request.edit:
                validate_edit(parsed)
        except ValueError:
            return Reply(
                raw_text=t(
                    "未修改记录。请用完整名称，例如「缺件 伏特P 设置 4 1」或「精通 练满 Volt Prime」。",
                    "Nothing changed. Try foundry Volt Prime set 4 1 or mastery mastered Volt Prime.",
                    "未修改記錄。請使用完整名稱，例如「缺件 Volt Prime 設定 4 1」或「精通 練滿 Volt Prime」。",
                )
            )
        blocked = directory.disabled_for(self.plugin, event)
        if request.mode in blocked:
            return Reply(raw_text=t("此指令已关闭", "Command disabled", "此指令已關閉"))
        try:
            state = await self.shelf.access(owner, index, request.edit)
        except (OSError, sqlite3.Error):
            return Reply(
                raw_text=t(
                    "个人记录暂时无法读写。", "Cannot access the log.", "個人記錄暫時無法讀寫。"
                )
            )
        doc = collection_doc(index, state, request, blocked, platform)
        reply = collection_reply(doc, parsed.page)
        if is_webchat(event):
            reply.payload = await asyncio.to_thread(
                view_doc, index, state, request, blocked, platform
            )
        return reply

    async def action(self, event, card, act, args):
        owner = checklist.identity(event)
        index = await asyncio.to_thread(collection_catalog.catalog, card.lang)
        blocked = directory.disabled_for(self.plugin, event)
        need = card.kind
        edit = detail = None
        if act == EDIT:
            field = args["field"]
            if (
                type(field) is not str
                or field not in ("stage", "stock", "track")
                or type(args["before"]) is not int
            ):
                raise ValueError("Invalid edit")
            need = "mastery" if field == "stage" else "foundry"
            edit = Edit(field, args["item"], args["value"], args["before"])
            edit.validate(index)
        elif act == LOOK:
            need = "foundry"
            client = getattr(self.plugin, "client", None)
            detail = await collection_links.lookup(index, client, card.platform, blocked, args)
        if need in blocked or card.kind in blocked or getattr(self.plugin, "_terminating", False):
            raise ValueError("Command disabled")
        try:
            state = await self.shelf.access(owner, index, edit)
        except (OSError, sqlite3.Error):
            raise ValueError("无法同步记录，请稍后重试。") from None
        blocked = directory.disabled_for(self.plugin, event)
        doc = await asyncio.to_thread(
            view_doc, index, state, Request(card.kind), blocked, card.platform
        )
        if detail and detail["source"] in doc["links"]:
            doc["detail"] = detail
        return doc
