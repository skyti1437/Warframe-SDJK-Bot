# -*- coding: utf-8 -*-
"""市场查询域（D6 自 main.py 迁入，方法体逐字未改）。

覆盖路由键 6 项：wm / rm / wr / rank / trend / ducats；类属性 _RANK_CN
随域迁出。模块级 JUNK_FILE 原文为 Path(__file__).resolve().parent 拼接，
随域迁移后改写为等价的 PLUGIN_DIR 拼接（同值：插件根/core/data/junk.json，
本笔唯一非逐字改写点，语义与目标文件逐字节不变）。
子包纪律：不 import astrbot（事件对象鸭子类型）。
"""

from __future__ import annotations

import asyncio
import difflib
import json
import re
from dataclasses import dataclass
from typing import Optional

from .. import api_client, i18n, matching, riven_listings, riven_quotes
from .. import formatters as fmt
from ..game_terms import term
from ..i18n import is_en, upstream_lang
from ..logging_compat import logger
from ..market_contacts import public_name
from ..parser import (
    DUCAT_TIERS,
    GROUP_BUY_MAX,
    RANK_CATEGORY_IDS,
    WM_PART_EN_MATCH,
    WM_PART_IDS,
    parse_wm,
    parse_wr,
    tc_filter,
)
from ..qq_price_card import PRIVATE_HINT, PriceQuote, PriceSource
from ..card_document import CardPage, CardSemantics
from ..card_text import text_card
from ..ui_messages import ui
from .base import PLUGIN_DIR, Action, Reply, err_card
from .trend import item_rank, trend_hint, trend_reply

JUNK_FILE = PLUGIN_DIR / "core" / "data" / "junk.json"


@dataclass(kw_only=True)
class PriceCardReply(Reply):
    """raw_text 可交回普通输出。完整报价仅供绑定源事件的单聊发送消费。"""

    price_card: PriceQuote
    price_source: PriceSource


# 「蓝图=总图」分支的**排除词**（`_pick_wm_set_part` 用）：
#   「机体蓝图」这类**部件蓝图**不能被当成武器总图挑走。
# ★★ 必须与 `core/parser.py::_PART_SPECIFIC` **同步**（差集只允许「头部神经」——
#   它在 parser 侧已被 `_PART_STRENGTH` 归并成「头部」）。2026-10-07 提到模块级，
#   让 tests/test_wm_part.py 能做**结构断言**（此前只有注释提醒，靠人记）。
_SET_BLUEPRINT_SKIP = (
    "机体",
    "头部",
    "系统",
    "枪管",
    "枪机",
    "枪托",
    "头盔",
    "握柄",
    "刀刃",
    "连接器",
    "外壳",
    "弓弦",
    "弓身",
    "上弓臂",
    "下弓臂",
    "拳套",
    "武器舱",
    "镖袋",
    "护手",
    # ★ 2026-10-07 再同步 8 个新词（饰物/引擎/锤头/机舱/圆盘/机翼/外甲/握把）。
    #   全量 234 套装实测：不同步的话「蓝图」分支有 7 套给错部件
    #   （遂心=握把蓝图、Mantis/Scimitar/Xiphos/星察/午夜电波=引擎蓝图、
    #   刺影=外甲蓝图）；同步后 1 套修真 bug、5 套改给机身蓝图、1 套（刺影）
    #   变成「明说没有蓝图」——不静默给错。
    "饰物",
    "引擎",
    "锤头",
    "机舱",
    "圆盘",
    "机翼",
    "外甲",
    "握把",
)


# 「头」部件黑话消歧（2026-10-02 二修）：「水晶头」「水晶p头」「水晶 头」…
# = 头部部件。判据：**剥掉尾部「头」后的前缀必须精确存在于
# 物品名/黑话里**（水晶 → Citrine ✓）——白霜弹头的前缀「白霜弹」不是黑话
# → 不剥，整名按 MOD 解析。⚠️ 两个教训：
#   ① 消歧必须在整名解析**之前** —— 首版放在「解析失败→给建议」之后，
#      整名解析不到根本走不到（用户实测四种写法全挂）；
#   ② 判据只能用**精确**命中（resolve_wm_exact）—— 模糊链路会把「白霜弹」
#      沾到白霜（Frost）Prime 上，照样误剥。
async def _head_part_resolve(client, item: str):
    """整名以「头」结尾且剥头后的前缀精确命中 → 返回 (剥头物品名, 解析结果)。"""
    full = item.rstrip()
    if not full.endswith("头"):
        return None
    stripped = full[:-1].rstrip()
    if not stripped:
        return None
    if await client.resolve_wm_exact(full):
        return None  # 整名本身就是 MOD/物品（白霜弹头…）
    alt = await client.resolve_wm_exact(stripped)
    if alt:
        return stripped, alt
    return None


async def riven_market_weapon(client, query: str, weapon: dict) -> dict:
    """紫卡**市场**（wr）按**家族主武器**认卡。

    紫卡在家族内通用，挂单按主武器挂 ⇒ 「wr Dex侍刃 / 侍刃p / 棱晶空刃」一律查
    家族主武器（nikana / skana）的挂单；市场路径**不解析倾向**，只要认出是哪把武器。
    WM 拍卖端点只认**自家列表**里的 slug（实测 `weapon_url_name=rubico_prime` →
    **HTTP 400**，`rubico` → 200；`prisma_skana` → 400 item_not_exist）。

    解析顺序（家族判据只认 DE 官方 parentName 谱系 `riven_families.json`，经
    `matching.family_key`；名字不参与判族）：
      ① 家族主武器在自家列表 ⇒ 用它（`_riven_family_root`）——
         Dex侍刃 → nikana（WM 虽另列 dex_nikana，也查主武器）；
      ② 武器本身就在自家列表 ⇒ 原样（Dex Dakra 自成一族、euphona_prime 等独立条目）；
      ③ 剥 Prime 后缀（p / p版 / Prime，含条目 zh 名）回退母武器再解析一次；
      ④ 同族的自家列表成员（`_riven_family_listed`，主武器未上 WM 时）；
      都认不出唯一一把就原样返回（交给下游报空，不静默换武器）。
    """
    if not weapon:
        return weapon
    entries = await client.wm_riven_weapons()
    own = (
        entries.own_slugs
        if isinstance(entries, api_client._RivenWeapons)
        else await client.wm_riven_weapon_slugs()
    )
    key, cands = _same_family_listed(weapon, entries, own)
    root = _riven_family_root(key, cands)
    if root:
        return root
    if weapon.get("url_name") in own:
        return weapon
    base_q = matching.prime_base(query) or matching.prime_base(weapon.get("zh") or "")
    if base_q:
        base_w = await client.resolve_riven_weapon(base_q)
        if base_w and base_w.get("url_name") in own:
            return base_w
    return _riven_family_listed(weapon, cands) or weapon


def _same_family_listed(weapon: dict, entries: list, own: set) -> tuple[str, list]:
    """(家族根, 同族且在 WM 自家列表里的条目)；同 url_name 只留一条。

    紫卡类别（riven_type）已知时先收窄：Vinquibus 枪 / 近战两形态同族却是两种紫卡，
    近战形态不得落到步枪主武器；收窄后为空才退回不收窄（与第一版同口径）。
    """
    index = matching._riven_index()
    key = matching.family_key(weapon.get("en") or "", index)
    if not key:
        return "", []
    seen: set = set()
    cands = []
    if isinstance(entries, api_client._RivenWeapons) and own is entries.own_slugs:
        candidates = entries.listed_family(key, index)
    else:
        candidates = (
            e
            for e in entries
            if e.get("url_name") in own and matching.family_key(e.get("en") or "", index) == key
        )
    for e in candidates:
        u = e.get("url_name")
        if u not in seen:
            seen.add(u)
            cands.append(e)
    rtype = weapon.get("riven_type") or ""
    if rtype and len(cands) > 1:
        cands = [e for e in cands if e.get("riven_type") == rtype] or cands
    return key, cands


def _riven_family_root(key: str, cands) -> Optional[dict]:
    """家族**主武器**（谱系根）在 WM 自家列表里的条目；认不出 ⇒ None。

    ★ wr 只查家族主武器（Dex侍刃 → nikana，不查 dex_nikana）。
    根 = `riven_families.json` 的家族根键（ExportWeapons uniqueName 尾段，如 Katana）：
      · WM 条目的 `game_ref`（= DE uniqueName）尾段 == 根键 ⇒ 主武器（nikana 的
        `.../KatanaAndWakizashi/Katana`）；
      · 人工补丁族（Hek / DarkDagger，根键取自基础武器名）：英文名归一化 == 根键
        （Hek 的 uniqueName 是 QuadShotgun，只能这样认）；
      · 都没有 ⇒ None（交给后续回退，不猜）。
    不跨族：Dex Furis 的根是 AkimboAutoPistols（Afuris），Dex Dakra 自成 DexTheSecond。
    """
    if not cands:
        return None
    hit = [e for e in cands if (e.get("game_ref") or "").rsplit("/", 1)[-1] == key]
    if not hit:
        nk = matching.normalize(key)
        hit = [e for e in cands if matching.normalize(e.get("en") or "") == nk]
    return hit[0] if len(hit) == 1 else None


def _riven_family_listed(weapon: dict, cands: list, own: set | None = None) -> Optional[dict]:
    """主武器不在 WM 列表时的回退：同族里 **WM 自家列表**的成员（2026-10-10 第一版）。

    ★ 对照 wfsim ce78ffeafd：紫卡按家族通用，WM 拍卖只认家族里它自家列出的条目
    （实测 `weapon_url_name=prisma_skana` → **HTTP 400** item_not_exist）。
    候选 = 同族且在自家列表里的条目（`_same_family_listed`，已按紫卡类别收窄）：
      · 只有一个 ⇒ 就是它；
      · 多个 ⇒ 取**名字就是家族名**的那个（候选英文名被查询英文名包含，且唯一）；
      · 认不出唯一一个 ⇒ None（不猜）。
    """
    if own is not None:
        _, cands = _same_family_listed(weapon, cands, own)
    if len(cands) == 1:
        return cands[0]
    qn = matching.normalize(weapon.get("en") or "")
    named = [e for e in cands if (n := matching.normalize(e.get("en") or "")) and n in qn]
    return named[0] if len(named) == 1 else None


def _riven_now_by_name(rt: dict, weapons: list) -> dict:
    """WM 现价快照（键 = WM url）→ 按武器**英文名小写**索引（周报 compatibility 用英文名）。

    只收「跑满过一轮」（``ts`` 非空）的快照里的行；行内带 ``at``（该把抓取时间）。
    """
    rows = (rt or {}).get("rows") or {}
    if not rows or not (rt or {}).get("ts"):
        return {}
    out: dict = {}
    for w in weapons or []:
        r = rows.get(w.get("url_name") or "")
        en = (w.get("en") or "").lower()
        if r and en:
            out[en] = r
    return out


def _disp_name(d: dict) -> str:
    """物品 / 武器的展示名：中文模式官方中文名优先，英文模式英文名优先（回落 slug）。"""
    if i18n.uses_tc_pack() and (ref := d.get("game_ref")):
        return term(ref, "name", official_en=d.get("en") or "").display()
    zh, en = d.get("zh"), d.get("en")
    first, second = (en, zh) if is_en() else (zh, en)
    return (
        (d.get("names") or {}).get(upstream_lang("wm")) or first or second or d.get("url_name", "")
    )


def _listing_reply(
    title,
    lines,
    platform,
    source,
    card,
    *,
    whisper,
    can_actions,
    lead_only=False,
    button_limit=None,
):
    """按当前页实际渲染出的挂单行生成密语与快捷复制按钮（含页码越界夹紧后）。"""
    shown = list(card.listings.values())
    candidates = shown[:1] if lead_only else shown
    message = next((row.message for row in candidates if row.message), "")
    hint = ui("riven.whisper_hint") if message and not whisper else ""
    reply = Reply(
        title,
        lines,
        footer=fmt.fmt_platform_footer(platform, source + hint),
        semantic=CardSemantics((card,)),
        page_position=card.page_position,
    )
    if message and whisper:
        reply.whisper.append(message)
    if can_actions:
        for number, row in enumerate(shown[:button_limit], 1):
            if row.message:
                reply.actions.append(
                    Action(
                        ui("button.number", number=number),
                        row.message,
                        mode="copy",
                        row=(number - 1) // 5,
                    )
                )
    return reply


def _stat_label(sid: str, riven_type: str = "", group: str = "") -> str:
    """紫卡词条展示名：繁中取官方 TC 词条；中文取 RIVEN_STAT_ZH；英文取游戏内英文名（枪械的基伤写 Damage）。"""
    if i18n.uses_tc_pack():
        return fmt._riven_stat_cn(sid, riven_type)
    if is_en() and sid == "melee_damage" and not fmt._is_melee_weapon(riven_type, group):
        return "Damage"
    return fmt._stat_name(sid)


def _prime_relic_query(host, item: dict) -> str:
    """只提供本地遗物反查表确有的 Prime 部件名，不猜名称或额外抓取。"""
    lookup = getattr(host, "_relic_db", None)
    if not callable(lookup):
        return ""
    names = {matching.normalize_name(item.get(key) or "") for key in ("zh", "en")}
    names = {name for name in names if "prime" in name}
    if not names:
        return ""
    try:
        _index, inverse = lookup()
        return next(
            (
                key
                for key, origins in inverse.items()
                if origins and matching.normalize_name(key) in names
            ),
            "",
        )
    except Exception:  # noqa: BLE001 —— 可选遗物按钮不影响市场查询
        return ""


# 排行 / 紫卡排行 / 杜卡德 的英文参数写法 → 中文内部键。
# ★ 只在这三个命令的参数解析处使用，不放进 parser 的通用输入别名表
#   （放进去会把武器名拆坏，例如 Heat Sword）；中文输入行为不变。
_RANK_CAT_ALIAS_EN = {
    "warframe": "甲",
    "warframes": "甲",
    "frame": "甲",
    "frames": "甲",
    "mod": "卡",
    "mods": "卡",
    "parts": "部件",
    "part": "部件",
    "arcane": "赋能",
    "arcanes": "赋能",
    "primary": "主武",
    "secondary": "副武",
    "melee": "近战",
    "relic": "遗物",
    "relics": "遗物",
}
_RIVEN_RANK_CAT_ALIAS_EN = {
    "melee": "近战",
    "rifle": "步枪",
    "shotgun": "霰弹枪",
    "pistol": "手枪",
    "archgun": "空战",
    "zaw": "Zaw",
    "kitgun": "组合枪",
    "primary": "主武",
    "secondary": "副武",
    "unrevealed": "未开",
    "unrolled": "未开",
    "veiled": "未开",
}
_RANK_LEGACY = {key: word for word, key in RANK_CATEGORY_IDS.items()}
_RANK_INPUT = {
    **RANK_CATEGORY_IDS,
    **{word: RANK_CATEGORY_IDS[zh] for word, zh in _RANK_CAT_ALIAS_EN.items()},
    "riven": "riven",
}
_RIVEN_CATEGORY_IDS = {
    "近战": "melee",
    "步枪": "rifle",
    "霰弹枪": "shotgun",
    "手枪": "pistol",
    "空战": "archgun",
    "Zaw": "zaw",
    "组合枪": "kitgun",
    "主武": "primary",
    "副武": "secondary",
    "未开": "veiled",
}
_RIVEN_LEGACY = {key: word for word, key in _RIVEN_CATEGORY_IDS.items()}
_RIVEN_INPUT = {
    **{word.casefold(): key for word, key in _RIVEN_CATEGORY_IDS.items()},
    **{word: _RIVEN_CATEGORY_IDS[zh] for word, zh in _RIVEN_RANK_CAT_ALIAS_EN.items()},
}
_DUCAT_LEGACY = {key: word for word, key in DUCAT_TIERS.items()}
_TC_DUCAT_TIERS = {"銀": "silver", "銅": "bronze"}
_DUCAT_INPUT = {
    **DUCAT_TIERS,
    **{key: key for key in _DUCAT_LEGACY},
    **_TC_DUCAT_TIERS,
    "100": "gold",
    "45": "silver",
    "15": "bronze",
}


def _is_refresh(text: str) -> bool:
    """参数里有没有「刷新」（英文 refresh 同义）。"""
    return "刷新" in text or "refresh" in text.lower().split()


class MarketCommands:
    """Mixin：warframe.market / 排行 / 趋势 handler（挂载于 main.WarframeSDJK）。"""

    # ------------------------------------------------------------------
    # 市场与查价
    # ------------------------------------------------------------------
    @staticmethod
    def _pick_wm_set_part(
        parts: list[dict], part: str, en: bool = False, *, part_id: str = "", root_slug: str = ""
    ) -> Optional[dict]:
        """从套装部件里挑出部件词对应的那个；没有返回 None。

        「蓝图/总图」= 战甲/武器**总图**：zh 以「蓝图」结尾且不含其他部件词
        （「机体蓝图」也以蓝图结尾，得排除）。其余部件词按 zh 包含匹配
        （「头部」命中「XX Prime 头部神经光元蓝图」）。
        """
        if part_id:
            root = root_slug.removesuffix("_set")
            roles = {part_id, *(w.replace(" ", "_") for w in WM_PART_EN_MATCH.get(part, ()))}
            if root:
                slug_candidates = {
                    f"{root}_{role}{suffix}"
                    for role in roles
                    for suffix in (("",) if part_id == "blueprint" else ("", "_blueprint"))
                }
                matches = [p for p in parts if p.get("url_name") in slug_candidates]
                if len(matches) == 1:
                    return matches[0]
            en = True
        if en:
            # 英文写法的部件词：按英文名匹配（匹配不到再走下面的中文名路径）
            words = WM_PART_EN_MATCH.get(part, ())
            if part in ("蓝图", "总图"):
                others = {w for k, ws in WM_PART_EN_MATCH.items() if k != "蓝图" for w in ws}
                for p in parts:
                    nm = (p.get("en") or "").lower()
                    stem = nm.removesuffix("blueprint").rstrip()
                    if nm.endswith("blueprint") and not any(
                        stem == w or stem.endswith(" " + w) for w in others
                    ):
                        return p
            else:
                for p in parts:
                    toks = (p.get("en") or "").lower().replace("blueprint", "").split()
                    if toks and toks[-1] in words:
                        return p
                    if any(" ".join(toks[-2:]) == w for w in words if " " in w):
                        return p
        if part in ("蓝图", "总图"):
            # ★ skip 与 _PART_SPECIFIC 必须同步（结构断言见 tests/test_wm_part.py）；
            #   常量已提到模块级 `_SET_BLUEPRINT_SKIP`（2026-10-07）。
            skip = _SET_BLUEPRINT_SKIP
            cands = [
                p
                for p in parts
                if (p.get("zh") or "").endswith("蓝图")
                and not any(w in (p.get("zh") or "") for w in skip)
            ]
            return cands[0] if cands else None
        for p in parts:
            if part in (p.get("zh") or ""):
                return p
        return None

    async def _h_wm(self, parsed, event, platform) -> Reply:
        capability = getattr(self, "_can_send_actions", None)
        can_actions = callable(capability) and capability(event)

        content = parsed.content
        quoted = getattr(parsed, "quoted_content", ())
        preview = content[:1] == ["私览"] and 0 not in quoted
        if preview:
            content = content[1:]
            quoted = {i - 1 for i in quoted}
        q = parse_wm(content, parsed.preset, quoted=quoted)
        if q.invalid_group_buy:
            return err_card(
                ui("market.group_buy_invalid"),
                "wm group Serration*2,Vitality",
                title=ui("market.group_buy_title"),
            )
        if q.group_buy:
            return await self._wm_group_buy(q, platform)
        source = PriceSource.from_event(event) if preview and not parsed.whisper else None
        if not q.item:
            reply = err_card(
                ui("market.no_item"),
                ui("market.no_item_fix"),
                (ui("common.usage"), ui("market.usage_text")),
                (ui("market.parts_label"), ui("market.parts_help")),
                (ui("market.rank_label"), ui("market.rank_help")),
                title=ui("market.price_title"),
            )
            if can_actions:
                reply.actions.append(
                    Action(
                        ui("button.send_example"),
                        ui("market.example_cmd"),
                        mode="fill",
                    )
                )
            return reply
        # 物品名本身也可能含部件词。整名单品优先，套装别名仍须按所选部件查价。
        item = await self.client.resolve_wm_exact(q.whole_item) if q.whole_item else None
        if item and "set" not in (item.get("tags") or ()) and not item["url_name"].endswith("_set"):
            q.item, q.part, q.part_id = q.whole_item, "", ""
        elif head := await _head_part_resolve(self.client, q.item):
            q.item, item = head
            q.part = "头部"
            q.part_id = WM_PART_IDS[q.part]
        else:
            item = await self.client.resolve_wm_item(q.item)
        if not item and q.part:
            # ★ 2026-10-05：拆件后解析失败 → 用「原文重组」再试一次。部件词表
            #   扩充后（刀刃/外壳/头盔/枪管…）会与少数 MOD 名相撞（簧压刀刃、
            #   爆裂刀刃、锐利刀刃、燃烧外壳、震击 秘奥头盔、红晶枪管…），
            #   这些条目的正解是整名解析。只在主解析失败时触发 ⇒ 只会改善，
            #   不改变任何现有成功路径。
            item = await self.client.resolve_wm_item(f"{q.item}{q.part}")
            if not item and q.part_en_raw:
                item = await self.client.resolve_wm_item(f"{q.item} {q.part_en_raw}")
        if not item:
            if source and not source.private:
                return Reply(raw_text=PRIVATE_HINT)
            return await self._wm_suggest(q.item)
        # ★ 部件关键词（2026-09-19 玩家反馈「wm 母牛 蓝图」出的是整套）：
        #   命中具体部件词时切到**该部件**的订单；「配件/部件」泛指时保留
        #   整套 + 部件参考价（见尾部提示）。只在命中套装时生效——
        #   「wm 母牛机体」直接解析成部件的走原路。
        raw_tags = item.get("tags")
        if not isinstance(raw_tags, (list, tuple)):
            raw_tags = ()
        tags = [tag.strip().lower() for tag in raw_tags if isinstance(tag, str) and tag.strip()]
        unknown_tags = not tags or len(tags) != len(raw_tags)
        is_set = "set" in tags
        parts = []
        if q.part_id not in ("", "parts") and (is_set or unknown_tags):
            try:
                parts = await self.client.wm_set_parts(item["url_name"])
                single = False
                if not is_set and parts == []:
                    # 空部件表也可能是套装部件数据缺失。仅显式 setRoot=false 可以查自身订单，缺字段时保留未知态。
                    detail = await self.client.wm_item_detail(item["url_name"])
                    single = isinstance(detail, dict) and detail.get("set_root") is False
            except TimeoutError as exc:
                raise api_client.WarframeAPIError(ui("market.set_parts_timeout")) from exc
            if not single and (
                not isinstance(parts, list)
                or not parts
                or any(not isinstance(p, dict) or not p.get("url_name") for p in parts)
            ):
                raise api_client.WarframeAPIError(ui("market.set_parts_unavailable"))
            if not single:
                picked = self._pick_wm_set_part(
                    parts,
                    q.part,
                    bool(q.part_en_raw),
                    part_id=q.part_id,
                    root_slug=item["url_name"],
                )
                if picked is None:
                    if source and not source.private:
                        return Reply(raw_text=PRIVATE_HINT)
                    name = _disp_name(item)
                    return err_card(
                        ui("market.part_missing", name=name, part=q.part),
                        ui("market.part_missing_fix", item=q.item),
                        (
                            ui("market.available_parts"),
                            ui("common.list_separator").join(map(_disp_name, parts)),
                        ),
                        title=ui("market.price_title"),
                    )
                item = picked
                parts = []
        # ── 品级 / 遗物精炼 / 墨染 过滤（2026-09-25 补：解析早就有，一直没接）──
        # 先取订单再判品级：满级要参考「挂单里出现的最高级」（WM 有 44 个 MOD
        # 条目没给 maxRank），无级挂单则忽略该词并说明。
        orders, _info = await self.client.wm_orders(item["url_name"], platform)
        rank, rank_note = self._resolve_rank_filter(q.rank, q.rank_word, item, orders)
        notes = [rank_note] if rank_note else []
        subtypes = {str(o.get("subtype") or "") for o in orders}
        refinement = q.refinement
        if refinement and not (subtypes & {"intact", "exceptional", "flawless", "radiant"}):
            _w = q.refinement_word or refinement
            notes.append(ui("market.no_refinement_ignored", word=_w))
            refinement = None
        elif refinement:
            _w = q.refinement_word or refinement
            notes.append(ui("market.refinement_only", word=_w))
        moran = q.moran
        if moran and "atragraph" not in subtypes:
            notes.append(ui("market.no_atragraph_ignored"))
            moran = False
        elif moran:
            notes.append(ui("market.atragraph_only"))
        display = _disp_name(item)
        semantic = CardPage("wm", "market", "WARFRAME.MARKET")
        page_size = self.page_size
        title, lines, _, pool = fmt.fmt_wm_orders(
            display,
            orders,
            buy=q.buy,
            page=parsed.page,
            page_size=page_size,
            quantity=q.quantity,
            rank=rank,
            refinement=refinement,
            moran=moran,
            notes=notes,
            whisper_item=item.get("en") or item["url_name"],
            semantic=semantic,
        )
        if not _info.get("partial"):
            semantic.total = len(pool)
        contacts = [
            (n, row.message) for n, row in enumerate(semantic.listings.values(), 1) if row.message
        ]
        hint = "" if parsed.whisper or not contacts else ui("market.orders.source_hint")
        # 套装附带部件参考价（2026-09-14 维护者要求）：单查部件走上面的
        # 归一化匹配（wm 席瓦蓝图），这里只在命中套装时多拉几个部件订单。
        # 标签缺失时仍可从详情识别套装。
        if q.part_id in ("", "parts") and (is_set or unknown_tags):
            try:
                parts = await self.client.wm_set_parts(item["url_name"])
            except Exception:  # noqa: BLE001
                parts = []
        if parts:
            rows = []
            for p_ in parts:
                try:
                    po, _ = await self.client.wm_orders(p_["url_name"], platform)
                except Exception:  # noqa: BLE001
                    po = []
                rows.append(
                    {
                        "name": _disp_name(p_),
                        "sell": fmt.wm_best_price(po, "sell"),
                        "buy": fmt.wm_best_price(po, "buy"),
                    }
                )
            fmt.fmt_wm_set_parts(rows, semantic=semantic, lines=lines)
            if q.part_id == "parts":
                lines.append(ui("market.single_part_tip", item=q.item))
        kept = [i for i, line in enumerate(lines) if not line.startswith("※")]
        semantic.remap({old: new for new, old in enumerate(kept)})
        display_rows = getattr(lines, "display_rows", None)
        lines = fmt.limit_notes(lines)  # 注脚收口到卡尾、最多 3 行
        if display_rows is not None and semantic.listings:
            display_rows.notes.extend(lines[max(semantic.listings) + 1 :])
        reply = Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, "warframe.market" + hint),
            display_rows=display_rows,
            semantic=CardSemantics((semantic,)),
            page_position=semantic.page_position,
        )
        if source:
            fallback = text_card(title, lines, reply.footer, semantic=reply.card_page())
            return PriceCardReply(
                raw_text=fallback if source.private else PRIVATE_HINT,
                price_source=source,
                price_card=PriceQuote(
                    slug=item["url_name"],
                    platform=platform,
                    buy=q.buy,
                    rank=rank,
                    orders=tuple(pool),
                    title=title,
                    summary=" · ".join(filter(None, (lines[0].removeprefix("◆ "), *notes))),
                    fallback_text=fallback,
                ),
            )
        if parsed.whisper or can_actions:
            for number, message in contacts[:5]:
                if parsed.whisper:
                    reply.whisper.append(message)
                if can_actions and number <= 4:
                    reply.actions.append(
                        Action(ui("button.number", number=number), message, mode="copy")
                    )
        if can_actions:
            query_name = _disp_name(item)
            if query_name:
                trend_cmd = (
                    i18n.tc_commands()["trend"].aliases[0]
                    if i18n.uses_tc_pack()
                    else ("trend" if is_en() else "趋势")
                )
                reply.actions.append(
                    Action(
                        ui("button.price_trend"),
                        f"{trend_cmd} {query_name}",
                        row=1,
                    )
                )
            relic_query = _prime_relic_query(self, item)
            if relic_query:
                relic_cmd = (
                    i18n.tc_commands()["relic"].aliases[0]
                    if i18n.uses_tc_pack()
                    else ("relic" if is_en() else "遗物")
                )
                relic_target = (
                    item.get("en") or relic_query
                    if is_en() and not i18n.uses_tc_pack()
                    else relic_query
                )
                reply.actions.append(
                    Action(
                        ui("button.relic_source"),
                        f"{relic_cmd} {relic_target}",
                        row=1,
                    )
                )
        return reply

    @staticmethod
    def _resolve_rank_filter(q_rank, q_rank_word, item, orders=None) -> tuple:
        """品级过滤解析 → ``(rank, note)``（2026-09-25，同日二修：数据驱动）。

        满级（q_rank == -1）取物品**实际**满级，来源逐级降级并在卡面标明：
          ① WM items 的 maxRank（赋能 5 / 川流不息 5 / 生命力 10）
          ② 挂单里出现的最高级（WM 有 44 个 MOD 条目没给 maxRank，如 intruder）
          ③ 类别保守兜底（赋能 5，其余 10）

        挂单完全没有品级信息时（遗物、intruder 这类无级挂单）忽略该词并说明，
        避免静默返回空表。
        """
        if q_rank is None:
            return None, ""
        ranks = {
            rank for o in orders or () if (rank := fmt.market_int(o.get("mod_rank"))) is not None
        }
        tags = set(item.get("tags") or [])
        has_rank_meta = bool(item.get("max_rank")) or bool({"mod", "arcane_enhancement"} & tags)
        if orders is None:
            # 单测/旧调用：只看元数据
            if not has_rank_meta:
                _w = q_rank_word or q_rank
                return None, ui("market.no_ranks_ignored", word=_w)
        elif not ranks:
            _w = q_rank_word or q_rank
            return None, ui("market.orders_no_rank_ignored", word=_w)
        if q_rank == -1:
            rank, src = fmt.market_int(item.get("max_rank")), "item"
            if rank is None and ranks:
                rank, src = max(ranks), "orders"
            if rank is None:
                rank, src = (5 if "arcane_enhancement" in tags else 10), "fallback"
            rank = int(rank)
            note = ui(
                "market.max_rank_orders" if src == "orders" else "market.max_rank_item",
                rank=rank,
            )
            return rank, note
        return q_rank, ui("market.rank_only", rank=q_rank)

    async def _wm_suggest(self, query: str) -> Reply:
        """未命中时给中英文候选（含错别字容忍，如 波斯顿→伯斯顿）。"""
        # 玄骸武器不在 WM 普通物品表（价格走 xh 拍卖）——先给正确入口，
        # 否则「wm 沙皇」这类查询只能拿到一串无关候选（沙皇=赤毒·沙皇，
        # 2026-09-24 实测：旧词典把「沙皇」错映射到 Inaros，已删）。
        # 这里只做**归一化精确**匹配，不借 resolve_lich_weapon 的模糊兜底，
        # 避免未命中路径被形近字劫持。
        _nq = re.sub(r"[\s·・]+", "", query).lower()
        for _k, _slug in (self.client._aliases.get("lich_items") or {}).items():
            if re.sub(r"[\s·・]+", "", _k).lower() == _nq:
                _info = self.client.lich_weapon_info(_slug)
                if i18n.uses_tc_pack():
                    _nm = term(
                        f"asset:market/lich/{_slug}", "name", official_en=_info.get("en") or ""
                    ).display()
                else:
                    _zh = _info.get("zh") or _slug
                    _nm = (_info.get("en") or _slug) if is_en() else _zh
                return err_card(
                    ui("market.lich_redirect", query=query, name=_nm),
                    ui("market.lich_redirect_fix", name=_nm),
                    title=ui("market.price_title"),
                )
        items = await self.client.wm_items()
        slugs = [it.get("url_name", "") for it in items]
        names = [_disp_name(it) for it in items]
        close = difflib.get_close_matches(query.lower().replace(" ", "_"), slugs, n=3, cutoff=0.5)
        hits = list(dict.fromkeys(close))
        if len(hits) < 3:
            for h in api_client.fuzzy_hits(query, names, n=3):
                if h not in hits:
                    hits.append(h)
        if hits:
            return err_card(
                ui("market.item_not_found", query=query),
                ui("market.suggest_fix"),
                (ui("common.did_you_mean"), ui("common.list_separator").join(hits[:3])),
                title=ui("market.price_title"),
            )
        return err_card(
            ui("market.item_not_found", query=query),
            ui("market.not_found_fix"),
            title=ui("market.price_title"),
        )

    async def _wm_group_buy(self, q, platform) -> Reply:
        quantities: dict[str, int] = {}
        for name, qty in q.group_buy:
            item = await self.client.resolve_wm_item(name)
            if not item:
                return err_card(
                    ui("market.group_buy_missing", name=name),
                    ui("market.group_buy_missing_fix"),
                    title=ui("market.group_buy_title"),
                )
            slug = item["url_name"]
            quantities[slug] = quantities.get(slug, 0) + qty

        sellers: dict[str, dict] = {}
        web_only = set()
        for slug, qty in quantities.items():
            orders, _ = await self.client.wm_orders(slug, platform)
            for order in orders:
                user = order.get("user") or {}
                seller = user.get("ingame_name")
                stock = order.get("quantity", 1)
                if (
                    order.get("order_type") != "sell"
                    or order.get("platform", platform) != platform
                    or order.get("visible") is False
                    or type(stock) is not int
                    or stock < qty
                    or user.get("status") not in ("ingame", "online")
                    or not public_name(user)
                ):
                    continue
                if user.get("status") != "ingame":
                    web_only.add(seller)
                items = sellers.setdefault(seller, {})
                price = order["platinum"]
                if slug not in items or price < items[slug][0]:
                    items[slug] = (price, qty)
        ranked = sorted(
            sellers.items(),
            key=lambda kv: (
                kv[0] in web_only,
                -len(kv[1]),
                sum(p * c for p, c in kv[1].values()),
                kv[0],
            ),
        )
        n_items = len(quantities)
        lines = []
        for rank_i, (seller, items) in enumerate(ranked[:3]):
            total = sum(p * c for p, c in items.values())
            covered = len(items)
            status = ui("market.status.online" if seller in web_only else "market.status.ingame")
            name = f"[{status}] {seller}"
            if rank_i == 0:  # 卡首答案：最优卖家
                lines.append(
                    ui(
                        "market.group_buy_best",
                        seller=name,
                        covered=covered,
                        total=n_items,
                        price=total,
                    )
                )
                lines.append(ui("market.group_buy_candidates"))
                lines.append(ui("market.group_buy_columns"))
            lines.append(
                ui(
                    "market.group_buy_row",
                    seller=name,
                    covered=covered,
                    total=n_items,
                    price=total,
                )
            )
            for url, (p, c) in items.items():
                lines.append(f"　{url} × {c} = {p * c}p")
        dropped = getattr(q, "group_buy_dropped", 0)
        cap_tip = (
            ui("market.group_buy_cap", limit=GROUP_BUY_MAX, dropped=dropped) if dropped else ""
        )
        if not lines:
            return err_card(
                ui("market.group_buy_empty"),
                ui("market.group_buy_empty_fix"),
                cap_tip.replace("※ ⚠ ", "⚠ ") if cap_tip else "",
                title=ui("market.group_buy_title"),
            )
        if cap_tip:
            lines.append(cap_tip)
        return Reply(
            ui("market.group_buy_result_title"),
            lines,
            footer=fmt.fmt_platform_footer(platform),
        )

    @staticmethod
    def _is_exact_match(a: dict, q, neg_set: set, pos_set: set) -> bool:
        """「完全命中词条」判定（2026-10-01 B 口径，**仅排序用**，非硬过滤）。

        与 ``_auction_match``（子集判定 + 在线状态/价格过滤）不同：这里只看
        词条集合**相等**，不看在线状态与价格：
          · 指定了正词条 → 实际正词条集合 == 指定集合（多一个即超集）；
          · 指定了具体负词条 → 实际负词条集合 == 指定集合；
          · 只是「任意负」（require_negative、无具体负词条）→ 实际负词条 ≥1
            即算命中（紫卡最多 1 条负，等价于 ==1；不得因「没指定名字」判超集）；
          · 完全没指定词条 → 全部算命中（调用方传 exact_ids=None 退化）。
        """
        item = a.get("item", {}) or {}
        attrs = item.get("attributes") or []
        urls_p = {at.get("url_name") for at in attrs if at.get("positive")}
        urls_n = {at.get("url_name") for at in attrs if not at.get("positive")}
        if pos_set and urls_p != pos_set:
            return False
        if neg_set and urls_n != neg_set:
            return False
        if q.require_negative and not neg_set and not urls_n:
            return False
        return True

    # ★ 2026-10-23：wr「未开紫卡」词表（玩家报「wr 手枪未开 搜不到」）。
    #   类别词**不新造**，对齐 `fmt._RIVEN_ITEM_TYPE` / `_VEILED_SLUGS` 的既有中文与键；
    #   同义词（副武/主武/曲翼/霰弹/守护/同伴）来自用户在用的叫法。
    #   英文写法（unrevealed / unrolled / veiled）只在这里认，不进通用输入别名表。
    _WR_VEILED_WORDS = ("未揭示", "未开", "未解", "veiled", "unrevealed", "unrolled")
    # ★ 长词在前（霰弹枪 先于 霰弹），否则匹配到「霰弹」会残留「枪」被判成非未开查询
    _WR_VEILED_CATS = (
        ("霰弹枪", "Shotgun"),
        ("霰弹", "Shotgun"),
        ("组合枪", "Kitgun"),
        ("手枪", "Pistol"),
        ("副武", "Pistol"),
        ("步枪", "Rifle"),
        ("主武", "Rifle"),
        ("近战", "Melee"),
        ("曲翼", "Archgun"),
        ("空战", "Archgun"),
        ("zaw", "Zaw"),
        ("守护", "Robotic"),
        ("同伴", "Robotic"),
        ("shotgun", "Shotgun"),
        ("kitgun", "Kitgun"),
        ("pistol", "Pistol"),
        ("secondary", "Pistol"),
        ("rifle", "Rifle"),
        ("primary", "Rifle"),
        ("melee", "Melee"),
        ("archgun", "Archgun"),
        ("companion", "Robotic"),
    )

    def _wr_veiled_query(self, content) -> "str | None":
        """识别「类别 + 未开」；返回类别键（无类别时返回 ``""``）；不是未开查询返回 None。

        ★ 只在「除未开词与类别词之外没有别的实质内容」时才认（维护者要求「wr 武器名」
        原行为一字不改，别把「未开」误吞成武器名的一部分）。
        四种写法都认：`wr 手枪未开` / `wr 手枪 未开` / `wr 未开 手枪` / `wr 未开手枪`。
        """
        toks = [str(t).strip() for t in (content or []) if str(t).strip()]
        if not toks:
            return None
        blob = " ".join(toks).lower()
        if not any(w in blob for w in self._WR_VEILED_WORDS):
            return None
        cat = ""
        for word, key in self._WR_VEILED_CATS:
            if word in blob:
                cat = key
                break
        # 去掉未开词与类别词后应无残留（否则当普通 wr 处理）
        rest = blob
        for w in self._WR_VEILED_WORDS:
            rest = rest.replace(w, " ")
        if cat:
            for word, key in self._WR_VEILED_CATS:
                if key == cat:
                    rest = rest.replace(word, " ")
        if rest.strip():
            return None
        return cat

    async def _wr_veiled(self, cat: str, parsed, platform, *, can_actions=False) -> Reply:
        """未开紫卡：有类别 ⇒ 该 slug 的 WM 挂单；无类别 ⇒ 8 类中位/最低/最高。"""
        if not cat:
            stats = await self.client.wm_veiled_stats(platform)
            title, lines = fmt.fmt_wm_veiled_summary(stats)
            return Reply(title, lines, footer=fmt.fmt_platform_footer(platform))
        slug = self.client._VEILED_SLUGS.get(cat)
        if not slug:
            return err_card(
                ui("riven.veiled_unknown"),
                ui("riven.veiled_unknown_fix"),
            )
        orders, _info = await self.client.wm_orders(slug, platform)
        label = (
            fmt._veiled_name(cat)
            if i18n.uses_tc_pack()
            else (
                cat
                if is_en()
                else fmt._VEILED_TYPE_ZH.get(cat, cat).removesuffix("未开紫卡").strip() or cat
            )
        )
        semantic = CardPage("wr", "veiled_orders", "RIVEN LISTINGS")
        category = "Companion Weapon" if cat == "Robotic" else cat
        title, lines, _best, _pool = fmt.fmt_wm_orders(
            ui("riven.veiled_title", label=label),
            orders,
            buy=False,
            page=parsed.page,
            page_size=self.page_size,
            whisper_item=f"{category} Riven Mod (Veiled)",
            semantic=semantic,
        )
        if not _info.get("partial"):
            semantic.total = len(_pool)
        lines.append(ui("riven.veiled_note"))
        return _listing_reply(
            title,
            lines,
            platform,
            "Warframe.Market",
            semantic,
            whisper=parsed.whisper,
            can_actions=can_actions,
            button_limit=8,
        )

    async def _h_wr(self, parsed, event, platform) -> Reply:
        capability = getattr(self, "_can_send_actions", None)
        can_actions = callable(capability) and capability(event)

        _vc = self._wr_veiled_query(parsed.content)
        if _vc is not None:
            return await self._wr_veiled(_vc, parsed, platform, can_actions=can_actions)

        q = parse_wr(parsed.content)
        if q.invalid_prices:
            return err_card(
                ui(
                    "riven.source.invalid_value",
                    line=ui("common.list_separator").join(q.invalid_prices),
                ),
                f"wr {q.weapon or 'Rubico'} 500-1000p",
                title=riven_quotes.listing_title(),
            )
        if q.unrecognized_stats:
            return err_card(
                ui(
                    "riven.unknown_filter",
                    words=ui("common.list_separator").join(q.unrecognized_stats),
                ),
                ui("riven.unknown_filter_fix"),
                title=riven_quotes.listing_title(),
            )
        if not q.weapon:
            reply = err_card(
                ui("lich.no_weapon"),
                ui("riven.no_weapon_fix"),
                (ui("common.usage"), ui("riven.usage_text")),
                title=riven_quotes.listing_title(),
            )
            if can_actions:
                reply.actions.append(
                    Action(
                        ui("button.send_example"),
                        ui("riven.example_cmd"),
                        mode="fill",
                    )
                )
            return reply
        dual = (getattr(self, "cfg", None) or {}).get("riven_market_enabled") is True
        wm_available = True
        with api_client.riven_query_tables():
            try:
                asked = await self.client.resolve_riven_weapon(q.weapon)
                if asked:
                    weapon = await riven_market_weapon(self.client, q.weapon, asked)
            except riven_quotes.SOURCE_ERRORS:
                if not dual:
                    raise
                asked, entries = await asyncio.to_thread(
                    riven_quotes.local_weapon, self.client, q.weapon
                )
                if not asked:
                    raise
                wm_available = False
                own = {e["url_name"] for e in entries}
                key, candidates = _same_family_listed(asked, entries, own)
                weapon = _riven_family_root(key, candidates) or asked
            if not asked:
                tips = await self.client.suggest_riven_weapons(q.weapon)
                if tips:
                    return err_card(
                        ui("riven.weapon_not_found", weapon=q.weapon),
                        ui("riven.weapon_suggest_fix"),
                        (ui("common.did_you_mean"), ui("common.list_separator").join(tips)),
                        title=riven_quotes.listing_title(),
                    )
                return err_card(
                    ui("riven.weapon_not_found", weapon=q.weapon),
                    ui("riven.weapon_not_found_fix"),
                    title=riven_quotes.listing_title(),
                )
        url_name = weapon["url_name"]
        rtype = weapon.get("riven_type", "")
        positives = self.client.normalize_riven_stats(q.stats, rtype)
        negatives = self.client.normalize_riven_stats(q.negatives, rtype)
        quotes = await riven_quotes.fetch(
            self.client,
            url_name,
            platform,
            dual=dual,
            wm_available=wm_available,
            positives=positives,
            negatives=negatives,
            polarity=q.polarity,
            max_price=q.max_price,
            max_rerolls=q.max_rerolls,
            min_rerolls=q.rerolls_min,
            require_negative=q.require_negative,
        )
        if quotes.failed:
            return err_card(
                riven_quotes.unavailable(),
                riven_quotes.retry_hint(),
                title=riven_quotes.listing_title(),
            )
        auctions = fmt.market_auctions(quotes.wm or [], riven=True)
        if quotes.rm:
            for auction in auctions:
                auction["_source"] = "wm"
            auctions.extend(fmt.market_auctions(quotes.rm.rows, riven=True))
        complete = quotes.complete(len(auctions))
        had_quotes = bool(auctions)
        auctions = fmt.active_auctions(auctions)
        neg_set = set(negatives)
        pos_set = set(positives)
        # 显式 3+1，或三个指定正词条 + 具体/任意负面，均不自动放宽条件。
        strict_3p1 = (q.positive_count == 3 or len(pos_set) >= 3) and (
            q.negative_count == 1 or q.require_negative or bool(neg_set)
        )
        pool = [a for a in auctions if self._auction_match(a, q, neg_set, pos_set)]
        logger.info("wr 挂单池：API %d 条，本地筛后 %d 条", len(auctions), len(pool))
        relaxed = ""
        if not strict_3p1 and not pool and auctions and (q.stats or q.negatives):
            strict_offline = [
                a
                for a in auctions
                if self._auction_match(a, q, neg_set, pos_set, ignore_status=True)
            ]
            if strict_offline:
                pool = sorted(
                    strict_offline,
                    key=lambda a: (
                        fmt._ONLINE_RANK.get((a.get("owner") or {}).get("status") or "offline", 3),
                        a["buyout_price"],
                    ),
                )
                relaxed = "offline"
        if not strict_3p1 and not pool and auctions and (q.stats or q.negatives):

            def _rank(a: dict):
                item = a.get("item", {}) or {}
                attrs = item.get("attributes") or []
                urls_p = {at.get("url_name") for at in attrs if at.get("positive")}
                urls_n = {at.get("url_name") for at in attrs if not at.get("positive")}
                pos_hit = len(pos_set & urls_p)
                neg_hit = len(neg_set & urls_n)
                want_neg = 1 if (q.require_negative or q.negatives) else 0
                score = pos_hit * 4 + neg_hit * 2 + (want_neg & (1 if urls_n else 0))
                price = a["buyout_price"]
                online = fmt._ONLINE_RANK.get((a.get("owner") or {}).get("status") or "offline", 3)
                return (online, -score, price)

            cand = [
                a for a in auctions if self._auction_match(a, q, set(), set(), ignore_status=True)
            ]
            pool = sorted(cand, key=_rank)[: max(4, self.page_size - 4)]
            if pool:
                relaxed = "loose"
        wname = _disp_name(weapon) or url_name
        exact_ids = (
            {a.get("id") for a in pool if self._is_exact_match(a, q, neg_set, pos_set)}
            if (q.stats or q.negatives or q.require_negative)
            else None
        )
        ordered = fmt.wr_sorted_auctions(pool, presorted=bool(relaxed), exact_ids=exact_ids)
        semantic = CardPage("wr", "auctions", "RIVEN LISTINGS")
        page_size = max(4, self.page_size - 4)
        title, lines, _ = fmt.fmt_wr_auctions(
            wname,
            ordered,
            page=parsed.page,
            page_size=page_size,
            riven_type=rtype,
            group=weapon.get("group", ""),
            presorted=True,
            exact_ids=exact_ids,
            approximate=relaxed == "loose",
            dual=quotes.dual,
            whisper_item=weapon.get("en") or url_name,
            semantic=semantic,
        )
        if complete:
            semantic.total = len(ordered)
            if had_quotes and not auctions:
                lines = [riven_quotes.no_buyouts()]
        formatted_count = len(lines)
        _grp = weapon.get("group", "")
        filters = [f"▲{_stat_label(s, rtype, _grp)}" for s in dict.fromkeys(q.stats)]
        filters += [f"▼{_stat_label(s, rtype, _grp)}" for s in dict.fromkeys(q.negatives)]
        if q.require_negative and not q.negatives:
            filters.append(ui("riven.any_negative"))
        if q.min_price is not None and q.max_price is not None:
            filters.append(f"{q.min_price}–{q.max_price}p")
        elif q.min_price is not None:
            filters.append(f"≥{q.min_price}p")
        elif q.max_price is not None:
            filters.append(f"≤{q.max_price}p")
        if filters or strict_3p1:
            suffix = ui("riven.strict_3p1") if strict_3p1 else ""
            lines.insert(
                0,
                ui(
                    "riven.filter_line",
                    filters=ui("common.list_separator").join(filters),
                    suffix=suffix,
                ),
            )
        _asked = _disp_name(asked)
        if url_name != asked.get("url_name"):
            # ★ 2026-10-10：变体（Dex/Prime/棱晶/赤毒…）改查家族主武器 ⇒ 卡面写明，
            #   免得玩家以为把「Dex 侍刃」看成了「侍刃」。
            lines.insert(0, ui("riven.family_base_note", asked=_asked, base=wname))
        if asked.get("_fuzzy_from"):  # 形近兜底标记在解析结果上（改查主武器后仍要提示）
            lines.insert(0, ui("riven.fuzzy_note", raw=asked["_fuzzy_from"], matched=_asked))
        prepended = len(lines) - formatted_count
        kept = [i for i, line in enumerate(lines) if not line.startswith("※")]
        semantic.remap({old - prepended: new for new, old in enumerate(kept)})
        _off = [a for a in pool if ((a.get("owner") or {}).get("status") or "offline") == "offline"]
        if _off:
            lines.append(ui("riven.offline_included", count=len(_off)))
        if relaxed == "offline":
            lines.append(ui("riven.relaxed_offline"))
        elif relaxed == "loose":
            lines.append(ui("riven.relaxed_loose"))
        shown = list(semantic.listings.values())
        lead = shown[0] if shown else None
        source = quotes.footer()
        if quotes.dual:
            lines.append("※ " + quotes.source_note(pool))
            if any(row.source == "RM" and not row.message for row in shown):
                lines.append("※ " + riven_quotes.manual_hint())
        packed = fmt.limit_notes(lines)
        if display := getattr(lines, "display_rows", None):
            display.route = "rm" if getattr(parsed, "command", None) == "rm" else "wr"
            display.intro = packed[: semantic.tables[0].members[0][0]]
            display.notes = [x for x in packed if x.startswith("※")]
            packed = display.attach(packed)
        reply = _listing_reply(
            title,
            packed,
            platform,
            source,
            semantic,
            whisper=parsed.whisper,
            can_actions=can_actions,
            lead_only=quotes.dual,
        )
        if (
            parsed.whisper
            and not reply.whisper
            and lead
            and lead.source == "RM"
            and getattr(event, "get_platform_name", lambda: "")() == "webchat"
        ):
            reply.extra_text = await asyncio.to_thread(
                riven_listings.weapon_page, url_name, platform
            )
        if can_actions:
            row = (len(shown) + 4) // 5
            if _asked:
                dispo_cmd = (
                    i18n.tc_commands()["disposition"].aliases[0]
                    if i18n.uses_tc_pack()
                    else ("dispo" if is_en() else "倾向")
                )
                ranges_cmd = (
                    i18n.tc_commands()["ranges"].aliases[0]
                    if i18n.uses_tc_pack()
                    else ("rivenranges" if is_en() else "词条范围")
                )
                reply.actions.extend(
                    [
                        Action(
                            ui("button.disposition"),
                            f"{dispo_cmd} {_asked}",
                            row=row,
                        ),
                        Action(
                            ui("button.riven_ranges"),
                            f"{ranges_cmd} {_asked}",
                            row=row,
                        ),
                    ]
                )
        return reply

    # ------------------------------------------------------------------
    # 排行 / 趋势 / 开核桃（P1 批次）
    # ------------------------------------------------------------------
    _RANK_CN = ("甲", "卡", "部件", "赋能", "主武", "副武", "近战", "遗物")

    @staticmethod
    def _rank_guide(platform) -> Reply:
        """榜单未建立时的引导卡。"""
        return Reply(
            ui("rank.guide_title"),
            [
                ui("rank.guide_status"),
                ui("rank.guide_refresh"),
                ui("rank.guide_after"),
            ],
            footer=fmt.fmt_platform_footer(platform, "warframe.market"),
        )

    async def _h_rank(self, parsed, event, platform) -> Reply:
        """价格排行：落盘全量榜，按当前成交中位价降序。"""
        content = parsed.content_str or ""
        # 英文写法「rank riven …」等价于「紫卡排行 …」（别名只在这里认）
        _toks_en = [t.lower() for t in (parsed.content or [])]
        _riven_en = (parsed.preset or "") != "紫卡" and "riven" in _toks_en
        if _is_refresh(content) and (parsed.preset or "") != "紫卡" and not _riven_en:
            if not self._is_admin(event):
                return Reply(
                    ui("rank.refresh_title"),
                    [ui("rank.refresh_admin_only")],
                    text_only=True,
                )
            try:
                started, done, total = self.client.start_rank_crawl()
            except api_client.WarframeAPIError as exc:
                return Reply(
                    ui("rank.refresh_title"),
                    [ui("rank.refresh_not_started", error=api_client.public_error_text(exc))],
                    text_only=True,
                )
            state = ui("rank.crawl_started" if started else "rank.crawl_already_running")
            return Reply(
                ui("rank.refresh_title"),
                [
                    ui("rank.refresh_status", state=state, total=total or ui("rank.counting")),
                    ui("rank.progress_line", done=done, total=total or "?"),
                    ui("rank.refresh_note"),
                ],
                footer=fmt.fmt_platform_footer(platform, "warframe.market"),
            )
        if content.strip().lower() in ("进度", "progress"):
            data = self.client._load_json_file(api_client.paths.read_path(api_client.RANKS_NAME))
            task = getattr(self.client, "_rank_crawl_task", None)
            running = (
                bool(task and not task.done())
                or self.client._crawl_lock("_rank_crawl_lock").locked()
            )
            _state = ui("rank.progress_running" if running else "rank.progress_idle")
            _done = int(data.get("done") or 0)
            _total = int(data.get("total") or 0) or "?"
            return Reply(
                ui("rank.progress_title"),
                [
                    ui("rank.progress_status", state=_state),
                    ui("rank.progress_line", done=_done, total=_total),
                ],
            )
        preset = getattr(parsed, "preset_id", None) or _RANK_INPUT.get(parsed.preset or "")
        category_id = preset or next(
            (
                code
                for token in parsed.content or ()
                if (
                    code := tc_filter("rank", "category", token)
                    or _RANK_INPUT.get(token.replace("排行", "").strip().casefold())
                )
            ),
            None,
        )
        if category_id == "riven":
            return await self._h_riven_rank(parsed, event, platform)
        cat = _RANK_LEGACY.get(category_id, content.strip())
        if not cat:
            rows = self.client.rank_rows()
            if not rows:
                return self._rank_guide(platform)
            title, lines = fmt.fmt_rank_overview(rows)
            return Reply(
                title,
                lines,
                footer=fmt.fmt_platform_footer(platform, ui("rank.market_source")),
            )
        if cat not in self.client.RANK_CATEGORIES:
            opts = (
                " / ".join(
                    ui("rank.category_" + fmt._RANK_CAT_EN[c].lower()) for c in self._RANK_CN
                )
                if i18n.uses_tc_pack()
                else (
                    " / ".join(self._RANK_CN)
                    if not is_en()
                    else " / ".join(fmt._RANK_CAT_EN[c] for c in self._RANK_CN)
                )
            )
            return err_card(
                ui("rank.unknown_category", v1=cat),
                ui("rank.unknown_category_fix"),
                (ui("rank.options_label"), opts),
                title=ui("rank.market_title"),
            )
        rows = self.client.rank_rows()
        if not rows:
            return self._rank_guide(platform)
        title, lines = fmt.fmt_rank_table(cat, rows)
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, ui("rank.market_source")),
        )

    async def _h_riven_rank(self, parsed, event, platform) -> Reply:
        """紫卡排行：DE 官方周报为主体；管理员手动拉过 WM 现价后，附「WM挂单 / 变化」两列。

        ★ 2026-10-25 维护者改口径：上一版「实时排行」（凌晨自动抓 WM 拍卖、按挂单数排序）用处不大
        —— WM 拍卖搜索单次最多回 100 条，挂单数一律 100，排序没意义；整轮约 30 分钟还容易触发限流。
        改为：周报热度榜照旧（不打 WM），**大更后由管理员手动拉一次现价**（「紫卡排行 刷新」或
        面板按钮，约 30 分钟），对比周报参考价看哪些武器涨跌明显。不再自动抓。
        管理员可强刷对应平台的 DE 周报，PC 平台同时请求更新 WM 现价。
        """
        content = (parsed.content_str or "").strip()
        refresh = _is_refresh(content)
        if refresh and not self._is_admin(event):
            return Reply(
                ui("rank.riven_refresh_title"), [ui("admin.permission_required")], text_only=True
            )
        category_id = next(
            (
                code
                for token in parsed.content or ()
                if (code := _RIVEN_INPUT.get(token.replace("排行", "").strip().casefold()))
            ),
            None,
        )
        requested_platform = api_client._de_riven_platform(platform)
        if not refresh and category_id == "veiled":
            # 有未开成交数据就能完整生成卡片；没有时才回落到对应平台的周报。
            veiled = await self.client.wm_veiled_stats(platform)
            if veiled:
                semantic = CardPage("rank", "rank", "RIVEN TRENDS")
                title, lines = fmt.fmt_riven_type(
                    _RIVEN_LEGACY[category_id],
                    {},
                    {},
                    page=parsed.page,
                    page_size=self.page_size,
                    veiled_wm=veiled,
                    semantic=semantic,
                )
                return Reply(
                    title,
                    lines,
                    footer=fmt.fmt_platform_footer(
                        platform, ui("rank.riven_wm_trades_source", platform=requested_platform)
                    ),
                    semantic=CardSemantics((semantic,)),
                    page_position=semantic.page_position,
                )
        try:
            snap = await self.client.de_weekly_rivens(platform, force=refresh)
        except Exception as e:  # noqa: BLE001
            logger.warning("紫卡周报拉取失败：%s", type(e).__name__)
            return err_card(
                ui("rank.riven_fetch_failed", error=api_client.public_error_text(e)),
                ui("rank.riven_retry_fix"),
                title=ui("rank.riven_title"),
            )
        actual_platform = api_client._de_riven_platform(snap.get("platform") or platform)
        source = ui("rank.de_weekly_source")
        if requested_platform != "PC" or actual_platform != "PC":
            source += f"（{actual_platform}）"

        def weekly_reply(reply):
            if requested_platform != "PC":
                # 格式器的通用提示默认能启动PC现价；主机请求须给出明确的平台命令。
                reply.lines = [
                    ui("rank.riven_pc_only_note") if line == fmt._riven_now_note("") else line
                    for line in reply.lines
                ]
            if snap.get("fallback_from"):
                reply.lines.append(ui("rank.riven_fallback_pc", plat=snap["fallback_from"]))
            return reply

        if refresh:
            weekly_status = ui("rank.riven_weekly_updated")
            if snap.get("refresh_cached"):
                weekly_status = (
                    "Using the existing DE weekly snapshot"
                    if is_en()
                    else "DE 周报刷新冷却中，使用已有快照"
                )
            if requested_platform != "PC":
                return weekly_reply(
                    Reply(
                        ui("rank.riven_refresh_title"),
                        [
                            weekly_status,
                            ui("rank.riven_refresh_pc_only"),
                        ],
                        footer=fmt.fmt_platform_footer(platform, source),
                    )
                )
            state, n, total = self.client.start_riven_rt_crawl()
            state_key = {
                "started": "rank.riven_state_started",
                "running": "rank.riven_state_running",
                "cooldown": "rank.riven_state_cooldown",
            }.get(state)
            say = ui(state_key) if state_key else state
            return Reply(
                ui("rank.riven_refresh_title"),
                [
                    weekly_status,
                    ui("rank.riven_rt_status", state=say, total=total or ui("rank.counting")),
                    ui("rank.riven_collected", done=n, total=total or "?"),
                    ui("rank.riven_columns_tip"),
                ],
                footer=fmt.fmt_platform_footer(platform, ui("rank.riven_wm_auctions_source")),
            )
        # 未开分类的周报条目按类别展示，无需武器名或单武器现价。
        weapons = [] if category_id == "veiled" else await self.client.wm_riven_weapons()
        zhm = {w.get("en", "").lower(): (w.get("zh") or "") for w in weapons}
        cat = _RIVEN_LEGACY.get(category_id, "")
        # 现价抓取只维护PC；主机官方周报不能拼进PC挂单价计算涨跌。
        rt = (
            self.client.riven_realtime_rows()
            if actual_platform == "PC" and category_id != "veiled"
            else {}
        )
        now = _riven_now_by_name(rt, weapons)
        now_ts = rt.get("ts") or ""
        if not cat:
            title, lines = fmt.fmt_riven_weekly(snap, zhm, now=now, now_ts=now_ts)
            return weekly_reply(
                Reply(title, lines, footer=fmt.fmt_platform_footer(platform, source))
            )
        semantic = CardPage("rank", "rank", "RIVEN TRENDS")
        title, lines = fmt.fmt_riven_type(
            cat,
            snap,
            zhm,
            page=parsed.page,
            page_size=self.page_size,
            now=now,
            now_ts=now_ts,
            semantic=semantic,
        )
        return weekly_reply(
            Reply(
                title,
                lines,
                footer=fmt.fmt_platform_footer(platform, source),
                semantic=CardSemantics((semantic,)),
                page_position=semantic.page_position,
            )
        )

    async def _h_trend(self, parsed, event, platform) -> Reply:
        """物品价格趋势（48h 逐小时 + 90d 逐日，支持按等级分档）。"""
        name, rank = item_rank(parsed.content_str.strip())
        if not name:
            return err_card(
                ui("market.no_item"),
                trend_hint() or ui("trend.no_item_fix"),
                (ui("common.usage"), ui("trend.usage_text")),
                title=ui("trend.card_title"),
            )
        item = await self.client.resolve_wm_item(name)
        if not item:
            return await self._wm_suggest(name)
        stats = await self.client.wm_statistics(item["url_name"], platform, for_trend=True)
        return trend_reply(
            _disp_name(item),
            stats,
            self.client.summarize_stats,
            rank,
            footer=fmt.fmt_platform_footer(platform, ui("trend.footer")),
        )

    async def _h_rm(self, parsed, event, platform) -> Reply:
        return await self._h_wr(parsed, event, platform)

    @staticmethod
    def _rolls_ok(a: dict, q) -> bool:
        """洗数硬条件（放宽词条匹配时单独保留）。"""
        if q.rerolls_min is None and q.max_rerolls is None:
            return True
        r = fmt._riven_rolls(a)
        if r is None:
            return False
        if q.rerolls_min is not None and r < q.rerolls_min:
            return False
        if q.max_rerolls is not None and r > q.max_rerolls:
            return False
        return True

    @staticmethod
    def _auction_match(
        a: dict, q, neg_set: set, pos_set: Optional[set] = None, *, ignore_status: bool = False
    ) -> bool:
        item = a.get("item", {}) or {}
        if a.get("_source") == "rm" and q.polarity and item.get("polarity") != q.polarity:
            return False
        attrs = item.get("attributes") or []
        pos = [at for at in attrs if at.get("positive")]
        neg = [at for at in attrs if not at.get("positive")]
        price = fmt.market_int(a.get("buyout_price"))
        if not price:
            return False
        if q.max_price is not None and price > q.max_price:
            return False
        if q.min_price is not None and price < q.min_price:
            return False
        if q.forbid_negative and neg:
            return False
        if q.require_negative and not neg:
            return False
        if q.positive_count is not None and len(pos) != q.positive_count:
            return False
        if q.negative_count is not None and len(neg) != q.negative_count:
            return False
        if pos_set:
            urls = {at.get("url_name") for at in pos}
            if not pos_set <= urls:
                return False
        if neg_set:
            nurls = {at.get("url_name") for at in neg}
            if not neg_set <= nurls:
                return False
        if not MarketCommands._rolls_ok(a, q):
            return False
        if ignore_status:
            # 放宽「在线状态」单独一档（词条条件仍然全保留）——完全匹配但卖家
            # 离线，也比「词条不匹配的在线单」值得排在前面（2026-09-24）。
            return True
        status = (a.get("owner", {}) or {}).get("status")
        # ★ 2026-10-08：**默认不再把离线挂单藏起来** ——
        #   「即使某个词条的在线挂单只有一张，也要把离线的也列出来」。旧行为只在
        #   「完全匹配的在线单为 0」时才走 relaxed=offline 兜底 ⇒ 像「伯斯顿 + 弱点暴击几率」
        #   那种「唯一一张还离线」的场景直接空卡。现在默认（recent/在线）= 全部状态，
        #   靠渲染层「在线优先」把离线排到后面并标 ⚫离线；只有显式「最新」才只留游戏中。
        if q.status == "latest" and status != "ingame":
            return False
        return True

    async def _h_ducats(self, parsed, event, platform) -> Reply:
        """杜卡德垃圾榜：按「杜卡德/白金」排序，数据取自 WM 官方计算器。

        以前是逐项查订单自己算，只能抽样十几个，排名和官网对不上；
        现在直接接 WM 的 tools/ducats，与网页版同一份数据。
        """
        tier_id = (
            getattr(parsed, "preset_id", None)
            or _DUCAT_INPUT.get(parsed.preset)
            or next(
                (code for token in parsed.content if (code := _DUCAT_INPUT.get(token.casefold()))),
                None,
            )
            or "gold"
        )
        tier = _DUCAT_LEGACY[tier_id]
        want = getattr(fmt, "_DUCAT_TIER", {}).get(tier, {}).get("values") or (100,)

        board = await self.client.ducats_board()
        if board:
            pool = [r for r in board if r["ducats"] in want]
        else:
            pool = await self._ducats_fallback(tier, want, platform)
        total = len(pool)
        page_size = self.page_size
        page, pages = fmt.page_window(parsed.page, total, page_size)
        chunk = pool[(page - 1) * page_size : page * page_size]
        semantic = CardPage(
            "ducats",
            "ducats",
            "DUCAT DIRECTORY",
            page_position=(page, pages),
            page_line=0 if pages > 1 else None,
        )
        title, lines = fmt.fmt_ducat_junk(
            tier, chunk, page=page, pages=pages, total=total, semantic=semantic
        )
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(
                platform,
                ui("ducats.ratio_footer"),
            ),
            semantic=CardSemantics((semantic,)),
            page_position=(page, pages),
        )

    async def _ducats_fallback(self, tier: str, want: tuple, platform: str) -> list[dict]:
        """tools/ducats 不可用时的兜底：自己查订单算，样本有限。

        Args:
            tier: 档位，仅用于日志与提示。
            want: 该档位对应的杜卡德值集合。
            platform: 平台码。

        Returns:
            与 ``ducats_board`` 同结构的榜单。
        """
        wm_items = await self.client.wm_items()
        cands = [x for x in wm_items if (x.get("ducats") or 0) in want]
        cands.sort(key=lambda x: x.get("url_name", ""))
        if not cands:
            return []
        step = max(1, len(cands) // 40)  # 兜底才抽样，正路走全量榜单
        pool = cands[::step][:40]
        results = await self._gather([self.client.wm_orders(x["url_name"], platform) for x in pool])
        rows = []
        for it, res in zip(pool, results):
            if isinstance(res, Exception) or not isinstance(res, tuple):
                continue
            sells = [
                o
                for o in res[0]
                if o.get("order_type") == "sell"
                and o.get("platform", platform) == platform
                and (o.get("platinum") or 0) > 0
            ]
            if not sells:
                continue
            cheapest = min(o["platinum"] for o in sells)
            ducats = it.get("ducats") or 0
            rows.append(
                {
                    "name": _disp_name(it),
                    "official_en": it.get("en"),
                    "game_ref": it.get("game_ref"),
                    "ducats": ducats,
                    "dpp": ducats / cheapest,
                    "dpp_wa": 0.0,
                    "plat": float(cheapest),
                    "volume": 0,
                }
            )
        rows.sort(key=lambda r: -r["dpp"])
        return rows

    @staticmethod
    def _junk_list(tier: str) -> list:
        try:
            data = json.loads(JUNK_FILE.read_text(encoding="utf-8"))
            return data.get(tier) or []
        except Exception:  # noqa: BLE001
            return []
