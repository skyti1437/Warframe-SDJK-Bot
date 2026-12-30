"""Narrow WebChat actions for the local drop table and the invoking player's checklist."""

from __future__ import annotations


import asyncio
import sqlite3

from . import (
    activity_plan,
    checklist,
    collection,
    drop_results,
    i18n,
    plan_cards,
    plan_sources,
    today,
)
from .commands import directory
from .commands.base import Reply
from .mod_search import COMMANDS as MOD_COMMANDS
from .player_cards import checklist_doc, checklist_reply, drop_reply, localized
from .player_storage import validate_edit

_UNAVAILABLE = "当前状态已过期，请重新发送指令。"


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
        lang = i18n.current_lang()
        if not parsed.content:
            return today.reply(await self._summary_data(event, platform, lang))
        private = getattr(event, "is_private_chat", None)
        is_private = (
            callable(private)
            and private() is True
            and not getattr(event, "get_group_id", lambda: None)()
            and ":GroupMessage:" not in getattr(event, "unified_msg_origin", "")
        )
        t = localized(lang)
        try:
            req = activity_plan.options(parsed.content, is_private)
        except ValueError:
            return Reply(
                raw_text=t(
                    "发送「今日」看摘要，或发「今日 40分钟」规划 5～180 分钟。可加日常、周常、缺件、精通或裂隙。「我的」会在当前会话显示个人记录。",
                    "Use today for a summary or today 40m for a 5–180 min plan. Add daily, weekly, gear, mastery or relic. With mine, your progress is shown in this chat.",
                    "傳送「今日」看摘要，或傳「今日 40分鐘」規劃 5～180 分鐘。可加日常、週常、缺件、精通或裂縫。「我的」會在目前對話顯示個人記錄。",
                )
            )
        try:
            itinerary = await plan_sources.create(self, event, platform, lang, req)
        except ValueError:
            return Reply(
                raw_text=t(
                    "规划不可用，请重新查询。",
                    "Plan unavailable. Please try again.",
                    "規劃無法使用，請重新查詢。",
                )
            )
        return plan_cards.reply(itinerary, platform, lang)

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
