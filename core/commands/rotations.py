# -*- coding: utf-8 -*-
"""确定性轮换与赏金指令。

覆盖赏金、灵化、信条、终幕、言录使和娜塔喀萨。
核心 _rotation_lines：卡面数据源走 core_paths 的 read_path 读 rotations.json
（plugin_data 运行期副本优先 → 包内种子回退，调用逐字不变）。
按回复语言输出武器名，英文原名保留为交互卡搜索词。
子包纪律：不 import astrbot（事件对象鸭子类型）。
"""

from __future__ import annotations

import asyncio
import json
import re
import time

from .. import calculators as calc
from ..formatting.merchants import rotation_item_name as _nm, valence_note
from ..rotation_snapshots import weapon_valence
from .. import formatters as fmt
from .. import paths as core_paths
from .. import tents
from ..i18n import is_en, uses_tc_pack
from ..game_terms import language_term
from ..ui_messages import ui
from ..logging_compat import logger
from ..rotation_refresh import ROUTES as ROTATION_ROUTES
from ..card_document import CardPage, CardSemantics, DisplayRows
from .base import Reply

# 「信条 刷新」「终幕 重抓」「言录使 更新」：不等定时，立即从 wiki 源头重抓（2026-10-18 维护者要求）。
# 要经 FlareSolverr 抓页面，比较重，防滥用两道限（全局共享，不分群不分人）：
#   ① 同一项 5 分钟内只重抓一次（群管理 / 超管不受这条限制）；
#   ② 同一项 1 小时内最多重抓 6 次（**所有人都算**，管理员也不例外）。
_PULL_WORDS = frozenset({"刷新", "重抓", "更新"})
_PULL_WORDS_EN = frozenset({"refresh", "update", "pull"})  # 英文写法只在本命令的参数解析处认
_PULL_COOLDOWN = 300.0
_PULL_WINDOW = 3600.0
_PULL_MAX_PER_WINDOW = 6


def _note_line(note: str) -> str:
    """数据说明行：wiki 页名写成空格形式（Coda_Weapons → Coda Weapons，同一页面）。

    半角下划线会让 QQ Markdown 文字卡整卡退回纯文字；说明来自社区快照数据，只在显示时转换。
    """
    return "※ " + re.sub(r"(?<=[A-Za-z])_(?=[A-Za-z])", " ", str(note))


def _pull_say(status: str) -> str:
    """把 refresh_* 的返回值翻成人话（与网页面板「从源头重抓」同口径）。"""
    v = str(status or "")
    if v == "fresh":
        return ui("rotation.pull_fresh")
    if v.startswith("refreshed"):
        via = (
            ui("rotation.pull_via_community")
            if "(community)" in v
            else ui("rotation.pull_via_wfhelper")
            if "(wfhelper)" in v
            else ""
        )
        return ui("rotation.pull_updated", via=via)
    if v.startswith("not-updated"):
        return ui("rotation.pull_not_updated")
    if v == "no-community":
        return ui("rotation.pull_no_community")
    if v == "failed":
        return ui("rotation.pull_failed")
    return v


def _elem_txt(it: dict, *, fields: dict[str, str] | None = None) -> str:
    """同一次快照校验和语言选择同时供原回复和布局使用。"""
    values = weapon_valence(it)
    if values is None:
        label, bonus = "", ui("rotation.pending")
    else:
        element, num = values
        label = (
            calc.tc_element_name(element)
            if uses_tc_pack()
            else element.title()
            if is_en()
            else calc.ELEM_ZH[element]
        )
        bonus = f"{num:g}%"
    if fields is not None:
        fields.update(element=label, bonus=bonus)
    return f"{label} {bonus}" if label else bonus


_INCARNON_VARIANTS_ZH = {
    "Prisma": "棱晶",
    "Synoid": "枢议",
    "Sancti": "圣洁",
    "Telos": "终极",
    "Rakta": "绯红",
    "Wraith": "亡魂",
    "Vandal": "破坏者",
    "Mk1": "MK1",
}


def _variant_labels_zh(base: str, variants: str) -> str:
    # 只去重基底名。Prime、Dex 和未知变体仍是区分适用范围的有效信息。
    extra = [
        _INCARNON_VARIANTS_ZH.get(part, part)
        for part in map(str.strip, variants.split("/"))
        if part and part.casefold() != base.strip().casefold()
    ]
    return " · ".join(extra)


def _append_weapon_rows(lines: list[str], items: list[dict], page: CardPage) -> DisplayRows:
    display = DisplayRows(page.route, intro=list(lines))
    for item in items:
        label = _nm(item)
        if not is_en() and (alias := item.get("en")) and alias != label:
            page.search_terms[len(lines)] = alias
        fields = {"weapon": label}
        value = _elem_txt(item, fields=fields)
        display.items.append(fields)
        lines.append(f"· {label}　{value}" if value else f"· {label}")
    return display


def _weapon_rows(items: list[dict]) -> list[str]:
    """按当前语言显示名称，保留单个全角空格供图片与表格按列对齐。"""
    out: list[str] = []
    for it in items:
        label = _nm(it)
        elem = _elem_txt(it)
        out.append(f"· {label}　{elem}" if elem else f"· {label}")
    return out


class RotationCommands:
    """Mixin：确定性轮换 / 赏金 handler（挂载于 main.WarframeSDJK）。"""

    async def _h_bounty(self, parsed, event, platform) -> Reply:
        keyword = " ".join([parsed.preset] if parsed.preset else []) + " " + parsed.content_str
        keyword = keyword.strip()
        data = await self.client.syndicate_missions(platform)
        # oracle 补「扎里曼 / 实验室 / 1999」的节点与挑战（DE 侧 Jobs 恒为空）；
        # 缓存最多 15 分钟，本轮到期就重取。3.5s 超时后降级为只列等级。
        location_bounties = None
        if tents.seed_of(data) is None:
            cycle, location_bounties = await asyncio.gather(
                self.client.bounty_cycle(), self.client.location_bounties()
            )
        else:
            cycle = await self.client.bounty_cycle()
        semantic = CardPage("bounty", "bounty", "SYNDICATE BOUNTIES")
        title, lines = await asyncio.to_thread(
            fmt.fmt_bounties,
            data,
            keyword,
            cycle,
            location_bounties=location_bounties,
            semantic=semantic,
            region_id=getattr(parsed, "preset_id", None),
        )
        if (parsed.page or 1) > 1:
            # ★ 2026-10-11：赏金卡不分页，-N 无效 —— 明说，不静默
            lines.append(ui("bounty.no_paging"))
            if display := getattr(lines, "display_rows", None):
                display.notes.append(lines[-1])
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, getattr(data, "source", "")),
            semantic=CardSemantics((semantic,)),
        )

    # ------------------------------------------------------------------
    # 确定性轮换（灵化/信条/终幕/言录使）：数据驱动，见 core/data/rotations.json
    # ------------------------------------------------------------------

    def _rotation_lines(self, key: str, title: str) -> Reply:
        """轮换表查询。支持三种模式：
        · weekly_cycle：N 周固定循环（灵化，锚点周次已知）
        · batch_cycle：A/B 两批交替（终幕）
        · refresh_only：常驻 + 定期重生成（信条，只刷新元素加成）
        · 默认：按 period_hours 从 epoch 起算的滑动窗口
        """
        data: dict = {}
        try:
            # ★ 数据源三层（2026-09-28 裁定）：运行期副本（自动刷新回写）→ 包内种子 → 空 dict。
            #   旧实现直接读包内常量 ⇒ 自动刷新的回写**到不了卡面**，换批只能靠发版。
            data = json.loads(
                core_paths.read_path("rotations.json").read_text(encoding="utf-8")
            ).get(key, {})
        except Exception:  # noqa: BLE001
            pass
        from datetime import datetime, timedelta

        def unavailable():
            return Reply(title, [ui("rotation.table_unwired", key=key)])

        passed, next_iso = fmt.rotation_window(data, 96 if key in ("coda", "tenet") else 168)
        if next_iso is None:
            return unavailable()
        epoch = datetime.fromisoformat(data["epoch"])
        nxt_at = datetime.fromisoformat(next_iso)
        period = timedelta(
            hours=int(data.get("period_hours", 96 if key in ("coda", "tenet") else 168))
        )
        weeks = data.get("weeks") or []
        batches = data.get("batches") or []
        items = data.get("items") or []
        if not isinstance(items, list):
            return unavailable()
        weapon_items = bool(items and isinstance(items[0], dict))
        groups = weeks or batches or ([items] if weapon_items else [])
        if not isinstance(groups, list) or any(
            not isinstance(group, list)
            or not group
            or any(
                not isinstance(row, dict)
                or not isinstance(row.get("en") or row.get("cn"), str)
                or any(
                    row.get(field) is not None and not isinstance(row[field], str)
                    for field in ("en", "cn", "variant")
                )
                for row in group
            )
            for group in groups
        ):
            return unavailable()
        try:
            anchor = int(data.get("anchor_idx", 0))
            anchor_week = int(data.get("anchor_week", 1))
            pick = max(1, int(data.get("pick", 1)))
        except (TypeError, ValueError, OverflowError):
            return unavailable()

        # —— 模式一：固定周循环 ——
        if weeks:
            wk_no = (anchor_week - 1 + passed) % len(weeks) + 1
            cur = weeks[wk_no - 1]
            nxt = weeks[wk_no % len(weeks)]
            _cd = fmt.countdown(next_iso)
            lines = [
                ui("incarnon.week", week=wk_no, weeks=len(weeks), remaining=fmt._left(_cd)),
                ui("incarnon.next") + ui("common.list_separator").join(_nm(x) for x in nxt),
                ui("incarnon.stock", v1=len(cur)),
            ]
            page = CardPage("incarnon", "rotation", "INCARNON ROTATION")
            display = DisplayRows("incarnon", intro=list(lines))
            for it in cur:
                name = _nm(it)
                var = it.get("variant") or ""
                same = var.lower().replace(" ", "") == (it.get("en") or "").lower().replace(" ", "")
                if not is_en():
                    base = it.get("en") or ""
                    if var or base:
                        page.search_terms[len(lines)] = var or base
                    extra = _variant_labels_zh(base, var)
                    display.items.append(dict(weapon=name, variants=extra))
                    lines.append(f"· {name}" + (f"　含 {extra}" if extra else ""))
                    continue
                if uses_tc_pack() and var and not same:
                    base = it.get("en") or ""
                    prefix_variants = {
                        "Prisma",
                        "Synoid",
                        "Sancti",
                        "Telos",
                        "Rakta",
                        "Secura",
                        "Vaykor",
                        "Dex",
                        "Mara",
                        "Carmine",
                        "Kuva",
                        "Tenet",
                        "Coda",
                    }

                    def _variant_en(part: str) -> str:
                        if part == base:
                            return base
                        if part.casefold() == "mk1":
                            return f"MK1-{base}"
                        if part in prefix_variants:
                            return f"{part} {base}"
                        return f"{base} {part}"

                    variants = [fmt.official_item_display(_variant_en(v)) for v in var.split(" / ")]
                    var = " / ".join(variants)
                display.items.append(dict(weapon=name, variants=var if var and not same else ""))
                lines.append(
                    f"· {name}" + (ui("incarnon.variants", v1=var) if var and not same else "")
                )
            lines.append(
                # ★ 2026-10-11：统一走 countdown（「X天X小时 / X小时X分」），
                #   不再出现「0天22小时」
                ui("incarnon.cadence", v1=len(weeks))
            )
            display.notes = lines[-1:]
            return Reply(
                title,
                lines,
                display_rows=display,
                footer=ui("incarnon.anchor", v1=anchor_week, v2=epoch.strftime("%Y-%m-%d")),
                semantic=CardSemantics((page,)) if page.search_terms else None,
            )

        # —— 模式：批次轮换（Coda 终幕：A/B 两批每 4 天交替）——
        if batches:
            idx = (anchor + passed) % len(batches)
            labels = data.get("batch_label") or [str(i + 1) for i in range(len(batches))]
            if not isinstance(labels, list) or len(labels) != len(batches):
                return unavailable()
            cur, nxt = batches[idx], batches[(idx + 1) % len(batches)]
            days = int(data.get("period_hours", 96)) // 24
            _cd = fmt.countdown(nxt_at.isoformat())
            semantic = CardPage("coda", "batch", "CODA ROTATION")
            lines = []
            for summary in (
                ui("coda.batch", v1=labels[idx], v2=len(batches), v3=days),
                ui("rotation.coda_countdown", remaining=fmt._left(_cd)),
                ui("coda.next_items", v1=labels[(idx + 1) % len(batches)])
                + ui("common.list_separator").join(_nm(x) for x in nxt),
            ):
                semantic.summary(lines, summary)
            semantic.heading(lines, ui("coda.stock", v1=len(cur)))
            display = _append_weapon_rows(lines, cur, semantic)
            after_rows = len(lines)
            _vn = valence_note(data, epoch + period * passed)
            if _vn:
                lines.append(_vn)
            if data.get("_note"):
                lines.append(
                    _note_line(
                        ui(
                            "coda.vendor_note",
                            vendor=language_term("/Lotus/Language/1999/MessengerEleanorName").text,
                            glast=language_term("/Lotus/Language/G1Quests/ErgoGlastName").text,
                        )
                        if uses_tc_pack()
                        else (
                            "Eleanor Nightingale rotates two Coda weapon batches of seven every four days at 00:00 UTC, 24 hours after Ergo Glast refreshes his elemental bonuses. Element and bonus values are fetched automatically."
                            if is_en()
                            else data["_note"]
                        )
                    )
                )
            display.notes = lines[after_rows:]
            return Reply(title, lines, semantic=CardSemantics((semantic,)), display_rows=display)

        # —— 模式：常驻 + 定期刷新（Tenet 信条：武器常驻，元素加成每 4 天重生成）——
        if weapon_items:
            days = int(data.get("period_hours", 96)) // 24
            _cd = fmt.countdown(nxt_at.isoformat())
            semantic = CardPage("tenet", "refresh", "TENET ROTATION")
            lines = []
            semantic.summary(
                lines, ui("rotation.tenet_countdown", remaining=fmt._left(_cd), days=days)
            )
            semantic.heading(lines, ui("tenet.stock", v1=len(items)))
            display = _append_weapon_rows(lines, items, semantic)
            after_rows = len(lines)
            _vn = valence_note(data, epoch + period * passed)
            if _vn:
                lines.append(_vn)
            if data.get("_note"):
                lines.append(
                    _note_line(
                        ui(
                            "tenet.vendor_note.full",
                            vendor=language_term("/Lotus/Language/G1Quests/ErgoGlastName").text,
                            currency=language_term("/Lotus/Language/Currency/GranumBucksName").text,
                        )
                        if uses_tc_pack()
                        else (
                            "Ergo Glast sells these weapons at Relays without a Standing cost."
                            if is_en()
                            else data["_note"]
                        )
                    )
                )
            display.notes = lines[after_rows:]
            return Reply(title, lines, semantic=CardSemantics((semantic,)), display_rows=display)

        # —— 模式二：滑动窗口 ——
        if not items or not all(isinstance(it, str) for it in items):
            return unavailable()
        cur = [items[(passed * pick + i) % len(items)] for i in range(pick)]
        nxt = [items[((passed + 1) * pick + i) % len(items)] for i in range(pick)]
        _sep = ui("common.list_separator")
        lines = [
            ui("rotation.current", items=_sep.join(cur)),
            ui("rotation.next", items=_sep.join(nxt)),
        ]
        return Reply(title, lines)

    async def _h_rotation_incarnon(self, parsed, event, platform) -> Reply:
        return self._rotation_lines("incarnon", ui("incarnon.title"))

    @staticmethod
    def _wants_pull(parsed) -> bool:
        return any(
            t in _PULL_WORDS or str(t).lower() in _PULL_WORDS_EN for t in (parsed.content or [])
        )

    async def _pull_now(self, key: str, event) -> str:
        """立即从源头重抓（``key``：valence = 信条 + 终幕，acrichis = 言录使，natahgasa = 娜塔喀萨）；返回一行说明。"""
        hist = self.__dict__.setdefault("_pull_hist", {}).setdefault(key, [])
        lock = self.__dict__.setdefault("_pull_lock", asyncio.Lock())
        now = time.monotonic()
        hist[:] = [t for t in hist if now - t < _PULL_WINDOW]
        if len(hist) >= _PULL_MAX_PER_WINDOW:
            wait = _PULL_WINDOW - (now - hist[0])
            return ui(
                "rotation.pull_rate_limit",
                count=len(hist),
                limit=_PULL_MAX_PER_WINDOW,
                minutes=int(wait // 60) + 1,
            )
        wait = _PULL_COOLDOWN - (now - hist[-1]) if hist else 0
        is_admin = getattr(self, "_is_admin", None)
        if wait > 0 and not (callable(is_admin) and is_admin(event)):
            return ui("rotation.pull_cooldown", minutes=int(wait // 60) + 1)
        if lock.locked():
            return ui("rotation.pull_in_progress")
        async with lock:
            hist.append(time.monotonic())
            fn = (
                self.client.refresh_acrichis_week
                if key == "acrichis"
                else self.client.refresh_natahgasa_week
                if key == "natahgasa"
                else self.client.refresh_valence
            )
            try:
                status = str(await asyncio.wait_for(fn(force=True), 150))
            except Exception as exc:  # noqa: BLE001 - 重抓失败照样给出当前数据
                logger.warning("指令重抓失败（%s）：%s", key, type(exc).__name__)
                return ui("rotation.pull_error", error=type(exc).__name__)
        logger.info("指令重抓（%s）：%s", key, status)
        return ui("rotation.pull_done", status=_pull_say(status))

    async def _rotation_request(self, parsed, event) -> tuple[str, str]:
        # 显式文字重抓保留原有限流和源站检查。重放只走已授权的轻量数据通道。
        explicit = getattr(parsed, "recheck_rotation", False)
        if not explicit and self._wants_pull(parsed):
            return await self._pull_now(ROTATION_ROUTES[parsed.command], event), ""
        service = getattr(self.client, "rotation_refresh", None)
        if service is None:
            return "", "failed" if explicit else ""
        status = await service.request(parsed.command, explicit=explicit)
        return "", status

    def _with_note(self, reply: Reply, note: str, status: str = "") -> Reply:
        reply.rotation_status = status
        if note:
            if page := reply.card_page():
                page.remap({index: index + 1 for index in range(len(reply.lines))})
            reply.lines.insert(0, note)
            if reply.display_rows is not None:
                reply.display_rows.intro.insert(0, note)
        return reply

    async def _h_rotation_tenet(self, parsed, event, platform) -> Reply:
        note, status = await self._rotation_request(parsed, event)
        return self._with_note(
            self._rotation_lines("tenet", ui("tenet.title")),
            note,
            status,
        )

    async def _h_rotation_coda(self, parsed, event, platform) -> Reply:
        note, status = await self._rotation_request(parsed, event)
        return self._with_note(self._rotation_lines("coda", ui("coda.title")), note, status)

    async def _h_acrichis(self, parsed, event, platform) -> Reply:
        note, status = await self._rotation_request(parsed, event)
        # 本周货单是社区维护快照（DE 不下发），过期后回落到静态商品池
        week = await self.client.acrithis_week()
        if week:
            title, lines = fmt.fmt_acrichis_week(week)
        else:
            # 过期时必须明说「这只是候选池」，否则会被当成本周实际在卖的 5 件
            snapshot = (
                self.client._acrichis_snapshot()
                if hasattr(self.client, "_acrichis_snapshot")
                else {}
            )
            title, lines = fmt.fmt_acrichis(
                await self.client.acrithis_pool(),
                stale=bool(snapshot.get("items")),
                pending=not bool(snapshot.get("items")),
            )
        return self._with_note(
            Reply(title, lines, footer=fmt.fmt_platform_footer(platform)), note, status
        )

    async def _h_natahgasa(self, parsed, event, platform) -> Reply:
        note, status = await self._rotation_request(parsed, event)
        week = await self.client.natahgasa_week()
        if week:
            title, lines = fmt.fmt_natahgasa_week(week)
        else:
            snapshot = (
                self.client._natahgasa_snapshot()
                if hasattr(self.client, "_natahgasa_snapshot")
                else {}
            )
            nxt = (
                self.client.natahgasa_next_reset()
                if hasattr(self.client, "natahgasa_next_reset")
                else ""
            )
            if snapshot.get("items"):
                # 过期时标明上期或等待更新，不得自动顺延
                title, lines = fmt.fmt_natahgasa_week(snapshot, stale=True, next_reset=nxt)
            else:
                title, lines = fmt.fmt_natahgasa_pending(next_reset=nxt)
        return self._with_note(
            Reply(
                title,
                lines,
                footer=fmt.fmt_platform_footer(platform),
                display_rows=getattr(lines, "display_rows", None),
            ),
            note,
            status,
        )
