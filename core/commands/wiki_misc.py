# -*- coding: utf-8 -*-
"""资料与计算器域（D8 自 main.py 迁入，方法体逐字未改）。

覆盖路由键 3 项：wiki / valence / damage；含 wiki 简介回退。
子包纪律：不 import astrbot（事件对象鸭子类型）。
"""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
import json
import re
from pathlib import Path
from urllib.parse import quote as _quote

from .. import calculators as calc
from .. import damage_calc as dc
from .. import damage_engine as de
from .. import de_worldstate, i18n, matching, wiki_intro
from .. import formatters as fmt
from .. import search as search_engine
from ..api_client import WarframeAPIError
from ..game_terms import language_term, tc_name_matches, tc_query_english, term
from ..ui_messages import ui
from ..i18n import is_en
from ..logging_compat import logger
from ..parser import command_word
from ..request_queue import QueueUnavailable
from .base import Action, Reply, err_card

# ---------------------------------------------------------------------------
# wiki 链接来源（2026-11-10 维护者定：灰机 wiki 权威性太低，默认改英文 wiki，可选灰机）：
#   · 配置 ``wiki_link_source``：``en``（默认）/ ``huiji``；单次查询末尾加「灰机」临时用灰机；
#   · 英文显示模式始终用英文 wiki（页面名也显示英文）；
#   · 中文显示 + 英文 wiki：卡片内容不变，只换链接。查不到标题时用英文名搜索；
#     找不到英文名时给英文搜索页入口。
# 英文页面名优先用 DE 官方语言表（内部路径把 name_zh / name_en 连起来）——检索索引里的
# ``en`` 字段很多是内部类型名（川流不息 →「avatar power max mod」），不能当页面名。
# ---------------------------------------------------------------------------
_EN_WIKI = "https://wiki.warframe.com/w/"
_EN_WIKI_SEARCH = _EN_WIKI + "Special:Search"
_EN_WIKI_SEARCH_HINT = (
    "未找到对应的英文名，请在维基搜索页输入英文关键词。",
    "No English name found. Enter English keywords on the wiki search page.",
)
_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_HUIJI_WORDS = {"灰机", "灰机wiki", "huiji"}

# 语言表里对不上的常用概念 → 英文 wiki 页面名（人工核对；2026-11-10 用 wiki API 确认页面存在）。
# 更多缺口发现后往这里补（或补进 aliases.json ``wiki`` 段的 ``en`` 字段）。
_CONCEPT_EN = {
    "扎里曼": "Zariman Ten Zero",
    "虚空裂隙": "Void Fissure",
    "虚空裂缝": "Void Fissure",
    "裂缝": "Void Fissure",
    "九重天": "Void Fissure",
    "钢铁之路": "The Steel Path",
    "氏族道场": "Clan Dojo",
    "集团": "Syndicate",
}


@de_worldstate.path_table_index("name_zh.json", "name_en.json")
def _official_item_names(zh, en):
    names = {}
    for path, z in zh.items():
        e = en.get(path)
        if isinstance(z, str) and isinstance(e, str) and z and e:
            key = matching.normalize_name(z)
            if names.setdefault(key, e) != e:
                names[key] = ""
    return names


@de_worldstate.path_table_index("languages_zh.json", "languages_en.json")
def _official_terms(zh, en):
    names = {}
    for key, z in zh.items():
        e = en.get(key)
        if isinstance(z, str) and isinstance(e, str) and 0 < len(z) <= 20 and 0 < len(e) <= 60:
            norm = matching.normalize_name(z)
            e = e.strip()
            previous = names.setdefault(norm, e)
            if (e.isupper(), len(e), e) < (previous.isupper(), len(previous), previous):
                names[norm] = e
    return names


def _official_en(name: str) -> str:
    """物品一名多译时转查短术语，术语优先采用非全大写、较短的英文。"""
    key = matching.normalize_name(name or "")
    if not key:
        return ""
    hit = _CONCEPT_EN.get(key) or _official_item_names().get(key) or _official_terms().get(key, "")
    return hit.title() if hit.isupper() else hit


@de_worldstate.path_table_index("name_en.json", "languages_en.json")
def _official_ascii_names(*tables):
    names = {}
    for table in tables:
        for e in table.values():
            if isinstance(e, str) and 0 < len(e) <= 60 and not e.isupper():
                e = e.strip()
                key = e.casefold()
                names[key] = min(names.get(key, e), e)
    return names


def _official_en_ascii(name: str) -> str:
    """英文查询 → 官方英文名的正确大小写。"""
    return _official_ascii_names().get(" ".join((name or "").split()).casefold(), "")


def _en_wiki_title(*cands: str, base: bool = False) -> str:
    """候选名 → 英文 wiki 页面标题；没有返回空串。

    先按 DE 官方语言表把候选名（中文 / 英文官方名）换成官方英文名；都换不到再取第一个不含汉字的
    候选（slug 式全小写名转标题）。``base`` = 查询没指明变体：slug 式的全小写名剥掉变体词，落到基体。
    """
    for c in cands:
        c = str(c or "")
        off = _official_en(c) if _CJK_RE.search(c) else _official_en_ascii(c)
        if off:
            return off
    for c in cands:
        c = " ".join(str(c or "").replace("_", " ").split())
        if not c or _CJK_RE.search(c):
            continue
        c = re.sub(r"(?i)\s+(blueprint|set)$", "", c)
        if c == c.lower():  # 全小写 = 转写 / slug 形态
            slug = c.replace(" ", "_")
            if base:
                slug = search_engine.base_slug(slug)
            c = search_engine._title_en(slug.replace("_", " "))
        return c
    return ""


def _en_wiki_url(title: str, query: str, *cands: str) -> str:
    """有标题时直达，搜索参数只使用英文关键词。"""
    if title:
        return _EN_WIKI + _quote(title.replace(" ", "_"), safe="/'(),")
    term = _en_search_term(query, *cands)
    return f"{_EN_WIKI_SEARCH}?go=Go&search={_quote(term, safe='')}" if term else _EN_WIKI_SEARCH


def _wiki_localize(
    page_name: str,
    url: str,
    query: str,
    *cands: str,
    base: bool = False,
    source: str = "en",
    en: str = "",
):
    """按显示语言与链接来源给出 ``(展示页面名, 链接)``。

    ``en``：人工核对过的英文页面名（wiki 概念表 aliases.json ``wiki`` 段的 ``en`` 字段），优先用。
    英文模式：英文页面名 + 英文 wiki；中文模式 + ``source="en"``：页面名不变、链接换英文 wiki；
    ``source="huiji"``：原样返回灰机链接。
    ★ 2026-11-10 维护者：英文 wiki 基本页面齐全，**不自动切灰机**——查不到英文页面名时给英文 wiki
      站内搜索（有英文候选名就用英文名搜），缺口记下来补数据。
    """
    # 查询词本身就是官方名（「水星」「frost」）时以它为准：检索的前缀模糊 / 内部名会把它带偏到
    # 「水星棕」（库狛颜色）「低温眠者」（皮肤内部名 frost）上（2026-11-10 核对英文链接时发现）
    if is_en():
        title = en or _en_wiki_title(query, *cands, base=base)
        return (title or page_name), _en_wiki_url(title, query, *cands)
    if source == "en":
        title = en or _en_wiki_title(query, page_name, *cands, base=base)
        if not title:
            logger.info("[sdjk] wiki：「%s」没有对上英文页面名，给英文 wiki 站内搜索", query)
        return page_name, _en_wiki_url(title, query, page_name, *cands)
    return page_name, url


def _en_search_term(query: str, *cands: str) -> str:
    """复用官方英文名或唯一的双语名称命中。"""
    for name in (query, *cands):
        term = " ".join((name or "").split())
        if not term:
            continue
        if _CJK_RE.search(term):
            term = _official_en(term)
            if not term:
                pairs = matching.load_bilingual()["zh"].get(matching.normalize_name(name), ())
                names = {en for en, _zh in pairs}
                if len(names) == 1:
                    term = next(iter(names))
        if term and not _CJK_RE.search(term):
            return term
    return ""


# 英文伤害参数写法 → 中文写法（只在「伤害」的参数解析处认，不进通用别名表）
_DMG_EN_WORDS = {
    "vs": "对",
    "versus": "对",
    "headshot": "爆头",
    "steelpath": "钢路",
    "strip": "火剥甲",
    "incarnon": "灵化",
    "charged": "蓄力",
    "uncharged": "未蓄力",
    "semi-auto": "半自动",
    "semiauto": "半自动",
    "auto": "全自动",
    "aerial": "空战",
    "ground": "地面",
}
_DMG_EN_PHRASES = {
    ("steel", "path"): "钢路",
    ("base", "form"): "基础形态",
    ("alt", "fire"): "副开火",
    ("semi", "auto"): "半自动",
    ("heavy", "attack"): "重击",
}
_DMG_EN_NUMBERED = {
    "viral": "病毒",
    "magnetic": "磁力",
    "corrosive": "腐蚀",
    "electricity": "电",
    "heat": "火",
    "cold": "冰",
    "toxin": "毒",
    "impact": "冲击",
    "puncture": "穿刺",
    "slash": "切割",
    "combo": "连击",
    "fire": "开火",
    "status": "异常",
    "basedmg": "基伤",
    "multishot": "多重",
    "critchance": "暴率",
    "critdmg": "暴伤",
    "hsmult": "爆头倍率",
    "faction": "派系",
    "basearmor": "基甲",
    "statusdmg": "状态伤害",
    "statuschance": "触发",
}
_DMG_EN_EVO = {
    "damage": "基伤",
    "crit": "暴击",
    "critdmg": "暴伤",
    "status": "触发",
    "multishot": "多重",
    "headshot": "爆头",
    "firerate": "射速",
    "reload": "装填",
    "combo": "连击",
    "punchthrough": "穿透",
    "magazine": "弹匣",
}
# 效价融合的英文元素写法 → 中文内部键（只在本命令的参数解析处认）
_VALENCE_NAME_EN = {
    "electricity": "Electricity",
    "heat": "Heat",
    "cold": "Cold",
    "toxin": "Toxin",
    "impact": "Impact",
    "magnetic": "Magnetic",
    "radiation": "Radiation",
}


def _valence_en(elem_zh: str) -> str:
    """中文元素键 → 英文元素名（认不出原样返回）。"""
    key = calc.valence_element(elem_zh)
    return _VALENCE_NAME_EN.get(key, elem_zh)


_DMG_EN_LICH = {"kuva": "赤毒", "tenet": "信条", "coda": "终幕"}
_DMG_EN_LICH_EL = {
    "radiation": "辐射",
    "magnetic": "磁力",
    "viral": "病毒",
    "blast": "爆炸",
    "heat": "火",
    "cold": "冰",
    "electricity": "电",
    "toxin": "毒",
    "impact": "冲击",
    "puncture": "穿刺",
    "slash": "切割",
}


def _dmg_en_toks(toks: list) -> list:
    """英文伤害参数并入中文写法；中文词与不认识的词（武器 / MOD / 敌人名）原样保留。"""
    toks = [str(t) for t in toks]
    out: list = []
    i = 0
    while i < len(toks):
        t = toks[i]
        low = t.lower()
        nxt = toks[i + 1].lower() if i + 1 < len(toks) else ""
        pair = (low, nxt)
        m = re.fullmatch(
            r"(kuva|tenet|coda)-?(" + "|".join(_DMG_EN_LICH_EL) + r")(\d+(?:\.\d+)?)%?", low
        )
        m2 = re.fullmatch(r"(" + "|".join(_DMG_EN_NUMBERED) + r")(\d+(?:\.\d+)?)(%|s)?", low)
        if pair in _DMG_EN_PHRASES:
            out.append(_DMG_EN_PHRASES[pair])
            i += 2
            continue
        if low == "evolve" and nxt:
            out.append("进化")
            out.append(_DMG_EN_EVO.get(nxt.replace(" ", ""), toks[i + 1]))
            i += 2
            continue
        if re.fullmatch(r"basedmg[+-]\d+(?:\.\d+)?%?", low):
            out.append("基伤" + low.removeprefix("basedmg"))
        elif m:
            out.append(_DMG_EN_LICH[m.group(1)] + _DMG_EN_LICH_EL[m.group(2)] + m.group(3))
        elif m2:
            out.append(_DMG_EN_NUMBERED[m2.group(1)] + m2.group(2))
        elif low in _DMG_EN_NUMBERED and re.fullmatch(r"\d+(?:\.\d+)?s?", nxt):
            out.append(_DMG_EN_NUMBERED[low] + nxt.rstrip("s"))
            i += 2
            continue
        elif low == "heavy" and not nxt:
            # 裸 heavy 只认句尾，保留 Heavy Gunner、Heavy Caliber 等完整名字。
            out.append("重击")
        elif low in _DMG_EN_WORDS:
            out.append(_DMG_EN_WORDS[low])
        elif re.fullmatch(r"\d{1,4}", low):
            out.append(f"{low}级")  # 单独的数字 = 敌人等级
        else:
            out.append(t)
        i += 1
    return out


# 玩法 / 任务类型词（wiki 指令里优先于前缀模糊命中，见 _h_wiki）。任务类型取官方简中任务类型表；
# 活动取机器人已有指令覆盖的玩法（和世界状态卡片同一套叫法）。
_PLAY_ACTIVITIES = (
    "仲裁",
    "虚空裂缝",
    "裂缝",
    "九重天",
    "钢铁之路",
    "执刑官猎杀",
    "执刑官",
    "突击",
    "午夜电波",
    "电波",
    "赏金",
    "入侵",
    "警报",
    "夜灵平野",
    "夜灵平原",
    "奥布山谷",
    "魔胎之境",
    "双衍王境",
    "虚空风暴",
    "沉沦之地",
    "无尽回廊",
    "扎里曼",
    "坚战",
)


# 常见玩法英文名 → 中文页面词（灰机 wiki 标题是中文；英文直接搜不一定能跳到页面）
_PLAY_EN = {
    "arbitration": "仲裁",
    "arbitrations": "仲裁",
    "void fissure": "虚空裂缝",
    "fissure": "虚空裂缝",
    "sortie": "突击",
    "archon hunt": "执刑官猎杀",
    "nightwave": "午夜电波",
    "steel path": "钢铁之路",
    "bounty": "赏金",
    "bounties": "赏金",
    "invasion": "入侵",
    "alert": "警报",
    "duviri": "双衍王境",
    "zariman": "扎里曼",
    "plains of eidolon": "夜灵平野",
    "orb vallis": "奥布山谷",
    "cambion drift": "魔胎之境",
    "void storm": "虚空风暴",
    "the circuit": "无尽回廊",
}


_PLAY_ROUTES = {
    "仲裁": "arbitration",
    "虚空裂缝": "fissures",
    "裂缝": "fissures",
    "突击": "sortie",
    "执刑官猎杀": "archon",
    "午夜电波": "nightwave",
    "赏金": "bounty",
    "入侵": "invasions",
    "警报": "alerts",
    "虚空风暴": "voidstorms",
    "无尽回廊": "circuit",
    "沉沦之地": "descendia",
}

_PLAY_TC = {
    "虛空裂縫": "虚空裂缝",
    "虛空裂隙": "虚空裂缝",
    "鋼鐵之路": "钢铁之路",
    "午夜電波": "午夜电波",
    "虛空風暴": "虚空风暴",
}


def _tc_play_term(query, english):
    if concept := _play_term(query) or _play_term(english) or _PLAY_TC.get(query):
        return concept
    matches = i18n.locale_view().command_aliases.get(command_word(query))
    if matches:
        return next((label for label, route in _PLAY_ROUTES.items() if matches[0] == route), "")
    return ""


@wiki_intro.cached_index
def _play_terms() -> frozenset:
    terms = set(_PLAY_ACTIVITIES)
    try:
        data = json.loads(
            (
                Path(__file__).resolve().parent.parent / "data" / "de" / "mission_types_zh.json"
            ).read_text(encoding="utf-8")
        )
        terms |= {str(v) for v in (data.values() if isinstance(data, dict) else []) if v}
    except (OSError, ValueError):
        pass
    return frozenset(matching.normalize_name(t) for t in terms if t)


def _play_term(query: str) -> str:
    """玩法 / 任务类型词 → 用于 wiki 的中文词；不是返回空串。"""
    q = query.strip()
    if matching.normalize_name(q) in _play_terms():
        return q
    return _PLAY_EN.get(" ".join(_CONCEPT_EN.get(q, q).lower().split()), "")


def _wiki_tc_match(query):
    matches = tc_name_matches(query)
    if not matches:
        return None
    # 同一页可由多个 DE Mod 档位共用。只有名称及描述键相同时才合用。
    view = i18n.locale_view()
    pages = {
        tuple(view.terms["asset", entity].get(field) for field in ("name", "description"))
        for entity, _, _ in matches
    }
    if len(pages) != 1:
        return None
    return min(matches, key=lambda match: (len(match[0]), match[0]))


class WikiMiscCommands:
    """Mixin：wiki / 效价加成 / 伤害计算器 handler（挂载于 main.WarframeSDJK）。"""

    # ------------------------------------------------------------------
    # wiki（资料）
    # ------------------------------------------------------------------
    def _wiki_intro_on(self) -> bool:
        return bool((getattr(self, "cfg", None) or {}).get("wiki_intro", True))

    def _wiki_reply(
        self,
        page_name: str,
        url: str,
        alts: list[str],
        platform,
        *names: str,
        variants: list[str] | None = None,
        note: str = "",
        card=None,
        official_match=None,
    ) -> Reply:
        """wiki 结果统一出口：有简介数据 → 卡片 + 链接；没有 → 纯文本链接。

        链接必须**可点击**（issue #1 需求②），所以卡片之外永远另发一段
        Plain 文本；只有链接时保持纯文本直发（渲成图片会把 URL 烧死在图里）。
        查询没指明变体时 ``variants`` 给出「变体：…」一行（用户口径：
        没指明就只介绍基础的，变体在下面说明）。
        ``note`` 是易混淆澄清（战甲黑话清单，见 ``wiki_clarify``），
        有就缀在卡片/文本末尾一行。
        """
        intro_on = self._wiki_intro_on()
        if i18n.uses_tc_pack():
            if not intro_on:
                return Reply(raw_text=ui("wiki.search_link", url=url))
            if card:
                title, lines = card
                return Reply(
                    title,
                    lines,
                    extra_text=ui("wiki.search_link", url=url),
                    footer=fmt.fmt_platform_footer(platform),
                )
            match = official_match or next(
                (hit for name in (page_name, *names) if (hit := _wiki_tc_match(name))), None
            )
            if match:
                entity, _, english = match
                return self._wiki_official_reply(entity, url, platform, english=english)
            return Reply(raw_text=ui("wiki.search_link", url=url))
        _sep = ", " if is_en() else "、"
        var_line = (
            (f"Variants: {', '.join(variants)}" if is_en() else f"变体：{'、'.join(variants)}")
            if variants
            else ""
        )
        note_line = f"⚠️ {note}" if note else ""
        link = f"🔗 Wiki link: {url}" if is_en() else f"🔗 wiki 链接：{url}"
        search_hint = (
            (_EN_WIKI_SEARCH_HINT[1] if is_en() else _EN_WIKI_SEARCH_HINT[0])
            if url == _EN_WIKI_SEARCH
            else ""
        )
        if search_hint:
            link += "\n" + search_hint
        if alts:
            link += f"\nSimilar: {_sep.join(alts)}" if is_en() else f"\n同类候选：{'、'.join(alts)}"
        if intro_on:
            card = card or wiki_intro.card_for(page_name, *names)
            if card:
                title, lines = card
                title = wiki_intro.localized_title(title)
                if var_line:
                    lines = [*lines, var_line]
                if note_line:
                    lines = [*lines, note_line]
                if not wiki_intro.available():
                    manager = getattr(self, "asset_packs", None)
                    state = (
                        manager.snapshot_state(wiki_intro.PACK_ID) if manager else "not_installed"
                    )
                    if state == "downloading":
                        status = (
                            "Full Wiki introduction pack is downloading"
                            if is_en()
                            else "完整 Wiki 简介包正在下载"
                        )
                    elif state in ("not_installed", "storage_unavailable"):
                        status = (
                            "Full Wiki introduction pack is not installed"
                            if is_en()
                            else "完整 Wiki 简介包未安装"
                        )
                    else:
                        status = (
                            "Full Wiki introduction pack is unavailable"
                            if is_en()
                            else "完整 Wiki 简介包不可用"
                        )
                    lines = [*lines, f"※ {status}"]
                return Reply(
                    title, lines, extra_text=link, footer=fmt.fmt_platform_footer(platform)
                )
        lines = [f"📖 {page_name}", url]
        if search_hint:
            lines.append(search_hint)
        if var_line:
            lines.append(var_line)
        if note_line:
            lines.append(note_line)
        if alts:
            lines.append(
                (f"Similar: {_sep.join(alts)}" if is_en() else f"同类候选：{'、'.join(alts)}")
            )
        return Reply(
            ("Wiki Link" if is_en() else "wiki 直达"),
            lines,
            text_only=True,
            footer=fmt.fmt_platform_footer(platform),
        )

    async def _h_wiki(self, parsed, event, platform) -> Reply:
        """维基页面直达。

        先走本地概念页/战甲外号页（wiki 段），再走统一索引拼页面名；只有都落空
        才给搜索链接。页面名按**国际服**口径（DE 官方简中不翻译战甲名，见
        ``search_engine.wiki_page_name``）；查询没指明变体（p / prime / 亡魂…）
        时介绍基体并列一行变体，指明了就直接给该变体。配了简介数据时附卡片。
        易混淆黑话（花甲=Wisp 不是 Garuda 这类）在卡片尾给一行澄清（``note``）。
        """
        query = parsed.content_str
        # 链接来源：配置 wiki_link_source（默认英文 wiki）；末尾加「灰机」临时用灰机 wiki
        src = str((getattr(self, "cfg", None) or {}).get("wiki_link_source", "en")).strip().lower()
        src = "huiji" if src == "huiji" else "en"
        _toks = query.split()
        if len(_toks) >= 2 and _toks[-1].lower() in _HUIJI_WORDS:
            src, query = "huiji", " ".join(_toks[:-1])
        if not query:
            return err_card(
                ui("wiki.no_keyword"),
                ui("wiki.no_keyword_fix"),
                (ui("common.usage"), ui("wiki.usage_text")),
                title=ui("wiki.title"),
            )
        note = self.client.wiki_clarify(query)
        want_variant = matching.variant_intent_any(query)
        huiji_url = ""
        if src == "huiji" and not is_en():
            term = _PLAY_EN.get(" ".join(query.lower().split()), query)
            huiji_url = await self.client.wiki_search_link(term)
        if i18n.uses_tc_pack():
            english = tc_query_english(query)
            concept = _tc_play_term(query, english)
            if concept and not want_variant:
                return await asyncio.to_thread(
                    self._wiki_local_reply,
                    concept,
                    src,
                    huiji_url,
                    platform,
                    note,
                    want_variant,
                    concept_title=query,
                )
            match = await asyncio.to_thread(_wiki_tc_match, query)
            if match:
                _, _, english = match
                return self._wiki_reply(
                    english, _en_wiki_url(english, query), [], platform, official_match=match
                )
            if english != query:
                return Reply(raw_text=ui("wiki.search_link", url=_en_wiki_url(english, query)))
        manager = (
            getattr(self, "asset_packs", None)
            if self._wiki_intro_on() and not i18n.uses_tc_pack()
            else None
        )
        view = await asyncio.to_thread(wiki_intro.load_view, manager) if manager else None
        if manager is not None and view is None:
            manager.schedule_auto_downloads((wiki_intro.PACK_ID,))
        with wiki_intro.use_view(view) if manager is not None else nullcontext():
            local = await asyncio.to_thread(
                self._wiki_local_reply, query, src, huiji_url, platform, note, want_variant
            )
            if local is not None:
                return local
            try:
                item = await self.client.resolve_wm_item(query)
            except WarframeAPIError:
                item = None
            return await asyncio.to_thread(
                self._wiki_market_reply, item, query, src, huiji_url, platform, note, want_variant
            )

    @staticmethod
    def _wiki_tc_stat_label(value: str) -> str:
        key = {
            "primary": "wiki.stat_primary",
            "secondary": "wiki.stat_secondary",
            "melee": "wiki.stat_melee",
            "rifle": "wiki.stat_rifle",
            "shotgun": "wiki.stat_shotgun",
            "pistol": "wiki.stat_pistol",
            "warframe": "wiki.stat_warframe",
            "common": "wiki.stat_common",
            "uncommon": "wiki.stat_uncommon",
            "rare": "wiki.stat_rare",
            "legendary": "wiki.stat_legendary",
            "arcane": "wiki.stat_arcane",
            "primary arcane": "wiki.stat_primary_arcane",
            "secondary arcane": "wiki.stat_secondary_arcane",
            "melee arcane": "wiki.stat_melee_arcane",
        }.get(str(value or "").casefold())
        return ui(key) if key else str(value or "")

    @classmethod
    def _wiki_tc_structured_lines(cls, english: str) -> list[str]:
        """按实体英文名提取随包结构化数值，全部使用官方 TC 词源与审校字段标签。"""
        if not english:
            return []
        stat_key_map = {
            "base_dmg": "damage",
            "crit_chance": "crit_chance",
            "crit_dmg": "crit_damage",
            "status_chance": "status_chance",
            "status_dmg": "status_damage",
            "multishot": "multishot",
            "fire_rate": "fire_rate",
            "reload_pct": "reload_speed",
            "magazine_pct": "magazine_capacity",
            "status_duration": "status_duration",
            "heavy_windup": "melee_heavy_attack_charge",
            "heavy_dmg": "melee_heavy_attack_damage",
            "punch_through": "punch_through",
            "combo_duration": "combo_duration",
            "initial_combo": "initial_combo",
        }
        for kind, lookup in (
            ("mod", dc.find_mod_exact),
            ("arcane", lambda q: dc.find_arcane(q, exact=True)),
            ("weapon", dc.find_weapon_exact),
        ):
            row = lookup(english)
            if not row:
                continue
            lines: list[str] = []
            if kind == "weapon":
                parts = [
                    cls._wiki_tc_stat_label(x) for x in (row.get("category"), row.get("type")) if x
                ]
                if parts:
                    lines.append(ui("wiki.field_category", value=" · ".join(parts)))
                mastery = row.get("masteryReq", row.get("mastery_rank", row.get("mastery")))
                if isinstance(mastery, (int, float)):
                    lines.append(ui("wiki.field_mastery", value=mastery))
                attack = next(iter(row.get("attacks") or []), {})
                crit, mult, status, speed = (
                    attack.get(k) for k in ("crit_chance", "crit_mult", "status_chance", "speed")
                )
                if crit is not None and mult is not None:
                    lines.append(ui("wiki.field_crit", value=f"{crit:g}% ×{mult:g}"))
                if status is not None:
                    lines.append(ui("wiki.field_status", value=f"{status:g}%"))
                if speed is not None and row.get("type") not in ("Melee",):
                    lines.append(ui("wiki.field_fire_rate", value=speed))
                return lines
            rank = row.get("max_rank")
            rank_line = rank is not None
            if kind == "mod":
                if compat := row.get("compat"):
                    lines.append(ui("wiki.field_type", value=cls._wiki_tc_stat_label(compat)))
                if polarity := row.get("polarity"):
                    pol_key = {
                        "madurai": "/Lotus/Language/TennoWay/Madurai",
                        "vazarin": "/Lotus/Language/TennoWay/Vazarin",
                        "naramon": "/Lotus/Language/TennoWay/Naramon",
                        "zenurik": "/Lotus/Language/TennoWay/Zenurik",
                        "unairu": "/Lotus/Language/TennoWay/Unairu",
                        "umbra": "/Lotus/Language/Sacrifice/UmbraAvatarName",
                    }.get(str(polarity).casefold())
                    pol_disp = language_term(pol_key).text if pol_key else str(polarity).title()
                    lines.append(ui("wiki.field_polarity", value=f"⟦pol:{polarity}⟧ {pol_disp}"))
                base, maximum = row.get("base_drain"), row.get("drain_at_max")
                if base is not None and maximum is not None and rank is not None:
                    lines.append(
                        ui(
                            "wiki.field_requirements",
                            value=ui(
                                "wiki.mod_requirements", base=base, rank=rank, maximum=maximum
                            ),
                        )
                    )
                    rank_line = False
            else:
                lines.append(
                    ui(
                        "wiki.field_type",
                        value=cls._wiki_tc_stat_label(row.get("type") or "Arcane"),
                    )
                )
                if rarity := row.get("rarity"):
                    lines.append(ui("wiki.field_rarity", value=cls._wiki_tc_stat_label(rarity)))
            if rank_line:
                lines.append(ui("wiki.field_max_rank", value=rank))
            effects = row.get("effects") or {}
            vals: list[str] = []
            for key, sid in stat_key_map.items():
                if isinstance(val := effects.get(key), (int, float)):
                    spec, _, unit = wiki_intro._EFFECT_UNITS.get(key, ("+g", "%", "%"))
                    vals.append(f"{fmt._tc_riven_stat_name(sid)} {format(val, spec)}{unit}")
            for group in ("elements", "physical", "physical_convert"):
                for elem, val in (effects.get(group) or {}).items():
                    elem_disp = calc.tc_element_name(elem) or fmt._tc_riven_stat_name(
                        f"{elem}_damage"
                    )
                    if group == "physical_convert":
                        vals.append(ui("wiki.effect_convert", value=f"{val:g}", element=elem_disp))
                    else:
                        vals.append(f"{elem_disp} {val:+g}%")
            if vals and rank is not None:
                lines.append(ui("wiki.field_effect_rank", rank=rank, value="｜".join(vals)))
            return lines
        return []

    def _wiki_official_reply(self, entity, url, platform, *, english: str = ""):
        name = term(entity, "name")
        description = term(entity, "description")
        lines = self._wiki_tc_structured_lines(english)
        if description.resolved_locale:
            lines.append(
                ui("wiki.field_desc", value=description.text) if lines else description.text
            )
        return Reply(
            name.text,
            lines,
            extra_text=i18n.format_ui("wiki.search_link", url=url),
            footer=fmt.fmt_platform_footer(platform),
        )

    def _wiki_local_reply(
        self, query, src, huiji_url, platform, note, want_variant, *, concept_title=""
    ):
        hit = self.client.wiki_lookup(query)
        canonical = hit["title"] if hit else query
        play = _play_term(canonical) or (hit and _play_term(hit.get("en") or ""))
        if hit:
            page, url = _wiki_localize(
                canonical, hit["url"], query, canonical, source=src, en=hit.get("en") or ""
            )
        elif play:
            page, url = _wiki_localize(play, huiji_url, query, play, source=src)
        if play and not want_variant:
            card = wiki_intro.intro(play, canonical, query)
            if not card:
                lines = [ui("wiki.field_category", value=ui("wiki.kind_mode"))]
                route_key = (
                    _PLAY_ROUTES.get(play)
                    if concept_title
                    else {"仲裁": "arbitration", "虚空裂缝": "fissures", "裂缝": "fissures"}.get(
                        play
                    )
                )
                if route_key and (not concept_title or route_key in i18n.tc_commands()):
                    cmd_disp = (
                        i18n.tc_commands()[route_key].aliases[0]
                        if concept_title
                        else (
                            {"arbitration": "arbitration", "fissures": "fissure"}[route_key]
                            if is_en()
                            else {"arbitration": "仲裁", "fissures": "裂缝"}[route_key]
                        )
                    )
                    lines.append(ui("wiki.field_command", value=cmd_disp))
                card = (concept_title or page, lines)
            return self._wiki_reply(page, url, [], platform, play, query, note=note, card=card)
        if hit:
            return self._wiki_reply(page, url, [], platform, canonical, query, note=note)
        weapon = dc.find_weapon_alias(query)
        if weapon:
            english = weapon["name"]
            name = weapon.get("zh") or english
            page = _quote(search_engine.wiki_title(name).replace(" ", "_"))
            page_name, url = _wiki_localize(
                name, f"https://warframe.huijiwiki.com/wiki/{page}", query, source=src, en=english
            )
            return self._wiki_reply(page_name, url, [], platform, name, english, note=note)

        summary = (
            wiki_intro.structured_card(query)
            if self._wiki_intro_on() and not i18n.uses_tc_pack()
            else None
        )
        if summary:
            name = summary[0]
            page = _quote(search_engine.wiki_title(name).replace(" ", "_"))
            page_name, url = _wiki_localize(
                name,
                f"https://warframe.huijiwiki.com/wiki/{page}",
                query,
                source=src,
                en=wiki_intro.structured_english_name(name),
            )
            long_card = wiki_intro.intro(query, name)
            if long_card and (mod := dc.find_mod_exact(query)):
                maximum = mod.get("drain_at_max")
                if maximum is not None:
                    long_card = (
                        long_card[0],
                        [*long_card[1], wiki_intro._field("满级容量", "Max Drain", maximum)],
                    )
            if long_card and is_en() and (arcane := dc.find_arcane(query, exact=True)):
                lines = []
                for line in long_card[1]:
                    rank = re.match(r"◆ Effect \(Max Rank (\d+)\): ", line)
                    if rank and (
                        effects := wiki_intro._conditional_effects(arcane.get("effects", {}))
                    ):
                        line = rank[0] + "｜".join(effects)
                    elif line.startswith("◆ Effect (Rank 0): "):
                        levels = arcane.get("levels") or []
                        if levels and (effects := wiki_intro._conditional_effects(levels[0])):
                            line = "◆ Effect (Rank 0): " + "｜".join(effects)
                    lines.append(line)
                long_card = long_card[0], lines
            return self._wiki_reply(
                page_name,
                url,
                [],
                platform,
                query,
                name,
                note=note,
                variants=None if want_variant else wiki_intro.variants(name),
                card=long_card or summary,
            )

        # 冷索引可能正由后台预热构建；查找与等待都留在线程里，避免阻塞消息循环。
        found = search_engine.search(query, limit=3)
        exact = bool(found) and found[0].get("score") == 0
        # 英文原名里的 Kuva / Tenet / Coda / Prime 等词本身就是「变体意图」词：整串精确命中简介
        # 数据的英文名时仍直接用它（否则 Kuva Bramma 会被前缀模糊吸到「Kuva」资源页）；
        # 中文查询保持原有分支。
        _en_exact_ok = want_variant and not re.search(r"[\u4e00-\u9fff]", query)
        if not exact and (not want_variant or _en_exact_ok):
            # ★ 2026-10-17（知识库审计：「wiki Balla」→ Ballas 的合一众权杖、「wiki 仲裁」→ 仲裁雕像）：
            #   检索只有前缀模糊命中时，先看两类更可靠的精确来源，再退模糊——
            #   ① 简介数据的键精确相等（含玩家可见英文名；检索索引里 Zaw 部件只有内部名「tip one」）；
            #   ② 玩法 / 任务类型词（官方任务类型表 + 机器人已有玩法指令覆盖的活动）：链到 wiki 搜索直达
            #      （页面存在即跳转，不会死链），不落到同前缀的外观 / 装饰品上。
            title = wiki_intro.exact_title(query)
            if title:
                base = title.split("（", 1)[0].strip() or title
                page = _quote(search_engine.wiki_title(base).replace(" ", "_"))
                _paren = re.search(r"[（(]([^）)]+)[）)]", title)
                _pn, _url = _wiki_localize(
                    base,
                    f"https://warframe.huijiwiki.com/wiki/{page}",
                    query,
                    _paren.group(1) if _paren else "",
                    source=src,
                )
                return self._wiki_reply(
                    _pn,
                    _url,
                    [],
                    platform,
                    title,
                    query,
                    variants=None if want_variant else wiki_intro.variants(base),
                    note=note,
                )
            # 中文官方术语（星球 / 地名 / 玩法：水星、火卫二、仲裁…）：检索没有精确命中时直接按术语出页，
            # 不落到前缀模糊命中的外观（水星棕 / 火卫二保育徽章）上
            if not want_variant and (
                _official_en(query) if _CJK_RE.search(query) else _official_en_ascii(query)
            ):
                if src == "huiji" and not is_en():
                    _purl = huiji_url
                else:
                    _purl = ""
                _pn, _url = _wiki_localize(query, _purl, query, source=src)
                return self._wiki_reply(_pn, _url, [], platform, query, note=note)
        if not found and want_variant:
            # 「摸尸p」这类带 p 后缀的查询词库里没有（别名表只登记无后缀形态）
            # → 剥掉 p/prime 再查，命中后按变体解析（want_variant 已为 True）
            stripped = matching.strip_variant_query(query)
            if stripped and stripped != query:
                found = search_engine.search(stripped, limit=3)
        if found:
            # 黑话命中（别名）时页面名取国际服官方名——别名键/国服旧译都不是
            # wiki 页面（「wiki 音妈」「wiki 摸尸」实测死链，2026-09-24）。
            best_name = search_engine.wiki_page_name(found[0], base=not want_variant)
            # 灰机标题归一：含中文的名字要去掉空格与中点（「玻之武杖 Prime」→
            # 「玻之武杖Prime」），否则页面不存在（2026-09-25 浏览器 API 实测）
            page = _quote(search_engine.wiki_title(best_name).replace(" ", "_"))
            alts = [f["name"] for f in found[1:] if f["name"] != best_name]
            _pn, _url = _wiki_localize(
                best_name,
                f"https://warframe.huijiwiki.com/wiki/{page}",
                query,
                best_name,
                found[0].get("en") or "",
                base=not want_variant,
                source=src,
            )
            if is_en():  # 候选名也给英文（取不到英文名的保持原样）
                alts = [
                    _en_wiki_title(f.get("en") or "", f["name"]) or f["name"] for f in found[1:]
                ]
                alts = [a for a in alts if a != _pn]
            return self._wiki_reply(
                _pn,
                _url,
                alts,
                platform,
                found[0].get("name") or "",
                found[0].get("en") or "",
                query,  # 前缀命中（「电路」→「电路效果」）时按原词找卡片
                variants=None if want_variant else wiki_intro.variants(best_name),
                note=note,
            )
        return None

    def _wiki_market_reply(self, item, query, src, huiji_url, platform, note, want_variant):
        if item and (item.get("zh") or item.get("en")):
            # WM 的展示名带「一套/蓝图」这类后缀；有 slug 就走 slug（国际服名）
            slug = str(item.get("url_name") or "").strip()
            if slug:
                page_name = search_engine.page_name_from_slug(
                    search_engine.base_slug(slug) if not want_variant else slug
                )
            else:
                page_name = search_engine.wiki_page_name(
                    {"name": item.get("zh") or "", "en": item.get("en") or ""},
                    base=not want_variant,
                )
            page = _quote(search_engine.wiki_title(page_name).replace(" ", "_"))
            _pn, _url = _wiki_localize(
                page_name,
                f"https://warframe.huijiwiki.com/wiki/{page}",
                query,
                page_name,
                item.get("en") or "",
                base=not want_variant,
                source=src,
            )
            return self._wiki_reply(
                _pn,
                _url,
                [],
                platform,
                item.get("zh") or "",
                item.get("en") or "",
                variants=None if want_variant else wiki_intro.variants(page_name),
                note=note,
            )
        link = _en_wiki_url("", query) if is_en() or src == "en" else huiji_url
        # 未收录时也把澄清带上（如「跑男」这种自带歧义的写法）
        r = err_card(
            ui("wiki.not_indexed", query=query),
            ui("wiki.search_en_hint") if link == _EN_WIKI_SEARCH else ui("wiki.search_link_fix"),
            (ui("wiki.note_label"), note) if note else "",
            title=ui("wiki.title"),
        )
        r.extra_text = link  # 链接必须是可点的纯文本
        return r

    async def _h_translate(self, parsed, event, platform) -> Reply:
        """翻译：中英名称对照（纯文本，**不渲染图片**）。

        数据：构建期生成的 core/data/de/name_bilingual.json（DE 官方 language
        表筛选，含 MOD/武器/战甲/赋能/资源/部件）；查表走
        matching.normalize_name（与 部件/wiki 同一套归一化）——
        「阿索代prime」≡「阿索代 Prime」≡「athodai」都能查到。
        多义给少量候选（每行一条）；找不到明确提示，不静默、不猜。
        """
        q = (parsed.content_str or "").strip()
        if not q:
            return err_card(
                ui("translate.no_query"),
                ui("translate.no_query_fix"),
                (ui("common.usage"), ui("translate.usage_text")),
                title=ui("translate.title"),
            )
        r = matching.bilingual_lookup(q)

        # 方向：zh→en 时「原词（中）=> 译名（英）」；en→zh 反之。
        # 表内 pair 一律 (en, zh)，展示时按 direction 排前后。
        def _fmt(pairs):
            if r["direction"] == "zh→en":
                return [f"[{zh}] => {en}" for en, zh in pairs]
            return [f"[{en}] => {zh}" for en, zh in pairs]

        if r["hits"]:
            return Reply(raw_text="\n".join(_fmt(r["hits"])))
        if r["candidates"]:
            lines = [ui("translate.candidates", query=q)] + _fmt(r["candidates"])
            return Reply(raw_text="\n".join(lines))
        return err_card(
            ui("translate.not_found", query=q),
            ui("translate.not_found_fix"),
            title=ui("translate.title"),
        )

    async def _h_valence(self, parsed, event, platform) -> Reply:
        """玄骸 / 信条 / 科达武器的**效价融合**（Valence Fusion）。

        官方规则：两者必须是**同一种**武器；结果 = 较高值 × 1.1（≥58% 直接给 60%）；
        元素由玩家在两者间二选一，**不会**合成复合元素。
        """
        import re as _re

        toks = parsed.content or []
        pairs: list[tuple[str, float]] = []
        for tok in toks:
            m = _re.fullmatch(r"([^\d]*)(\d+(?:\.\d+)?)%?", tok)
            if m and m.group(2):
                _el = m.group(1).strip()
                pairs.append((_el, float(m.group(2))))

        if len(pairs) >= 2:
            (e1, p1), (e2, p2) = pairs[0], pairs[1]
            has_elem = bool(e1 or e2)
            res = calc.valence_fusion(e1 or "火", p1, e2 or "火", p2)
            if "error" in res:
                return err_card(
                    ui("valence.unknown_element", e1=e1, e2=e2) if is_en() else res["error"],
                    ui("valence.element_help"),
                    title=ui("valence.title"),
                )

            def element_name(element):
                if i18n.uses_tc_pack():
                    return calc.tc_element_name(element)
                if is_en():
                    return _valence_en(element)
                return calc.ELEM_ZH[calc.valence_element(element)]

            # 没填元素时只显示加成数值。
            labels = [
                (f"{element_name(e) if e else '—'} " if has_elem else "") + f"{pct:g}%"
                for e, pct in pairs[:2]
            ]
            # 行文法：卡首答案「融合结果」→ 材料 / 元素 / 公式
            _res = ui("valence.bonus", v1=f"{res['percent']:g}")
            if res["percent"] < calc.VALENCE_CAP:
                steps = calc.fusion_to_cap(res["percent"])
                key = "valence.steps.one" if is_en() and len(steps) == 1 else "valence.steps"
                _res += ui(key, v1=len(steps))
            lines = [
                ui("valence.result", v1=_res),
                ui("valence.materials", labels=ui("valence.material_separator").join(labels)),
            ]
            if has_elem:
                choices = ui("valence.element_separator").join(map(element_name, res["options"]))
                lines.append(
                    ui(
                        "valence.elements_same"
                        if len(res["options"]) == 1
                        else "valence.elements_choose",
                        elements=choices,
                    )
                )
            lines.append(
                ui(
                    "valence.formula",
                    percent=f"{max(p1, p2):g}",
                    rounding=ui("valence.rounding") if res["percent"] >= 60 else "",
                )
                if i18n.uses_tc_pack()
                else (
                    f"◆ Formula: result = higher value {max(p1, p2):g}% × 1.1"
                    + (" → ≥58% rounds up to 60%" if res["percent"] >= 60 else "")
                    if is_en()
                    else f"◆ 公式：结果 = 较高值 {max(p1, p2):g}% × 1.1"
                    + (" → ≥58% 直接进位 60%" if res["percent"] >= 60 else "")
                )
            )
            lines.append(ui("valence.item_note"))
            lines.append(ui("valence.receiver_note"))
            lines.append(ui("valence.cap_note"))
            return Reply(ui("valence.title"), lines)

        if len(pairs) == 1:
            _e1, p1 = pairs[0]
            trace = calc.fusion_to_cap(p1)
            lines = [
                ui(
                    "valence.total_steps.one"
                    if is_en() and len(trace) == 1
                    else "valence.total_steps",
                    v1=len(trace),
                ),
                ui("valence.path", v1=f"{p1:g}"),
                "· " + (" → ".join(f"{x:g}%" for x in trace) or ui("valence.capped")),
            ]
            lines.append(ui("valence.instant_cap"))
            return Reply(ui("valence.plan_title"), lines)

        return err_card(
            ui("valence.no_values"),
            ui("valence.resend"),
            ui("valence.example_pair"),
            ui("valence.example_steps"),
            (
                ui("valence.elements"),
                ui("valence.element_list"),
            ),
            title=ui("valence.title"),
        )

    async def _h_damage(self, parsed, event, platform) -> Reply:
        """伤害计算器 v1：武器 + 配卡加成 → 对指定派系/等级敌人的期望伤害。

        用法：伤害 <武器名> [G系/C系/I系/炽蛇军/科腐者…] [N级] [爆头]
                  [基伤N] [多重N] [暴率N] [暴伤N] [派系N] [电/火/冰/毒N] [基甲N]
        公式与机制基准见 core/damage_calc.py 模块注释（U36 抗性重构后）。
        """
        # 解析 + 计算是纯 CPU 活（整条配卡粘贴要逐词跑模糊匹配），放线程里跑，
        # 避免长串参数在事件循环上卡住所有群
        capability = getattr(self, "_can_send_actions", None)
        can_actions = callable(capability) and capability(event)
        cfg, note = getattr(self, "cfg", None), ""
        if de.full_enabled(cfg):
            prepared = await asyncio.to_thread(
                self._damage_reply, parsed, can_actions=can_actions, prepare_simulation=True
            )
            if isinstance(prepared, Reply):
                return prepared
            weapon, spec = prepared
            port = de.portable_port(cfg)
            if not port:
                lines, ok = await de.simulation_lines(self, weapon, spec, event=event)
                return self._damage_result(weapon, lines, "", can_actions and ok)
            try:
                lines = await de.portable_fixed_lines(self, port, weapon, spec)
            except (de.EngineError, QueueUnavailable) as exc:
                note = str(exc)
            else:
                footer = fmt.fmt_platform_footer(
                    platform, ui("damage.h_damage.uses_selected_loadout")
                )
                return self._damage_result(weapon, lines, footer, can_actions)
        reply = await asyncio.to_thread(self._damage_reply, parsed, can_actions=can_actions)
        if note:
            reply.lines.insert(0, ui("scan.scanned_damage_result.built_in_estimate", note=note))
        return reply

    @staticmethod
    def _damage_result(weapon, lines, footer, can_actions):
        name = dc._zh_or_name(weapon)
        return Reply(
            ui("damage.damage_result.damage_calculator"),
            lines,
            footer=footer,
            actions=[
                Action(
                    ui("damage.damage_result.recalculate_vs_another_enemy"),
                    ui("damage.damage_result.damage_vs", name=name),
                    mode="fill",
                )
            ]
            if can_actions and name
            else [],
        )

    def _damage_reply(
        self, parsed, *, can_actions: bool = False, prepare_simulation: bool = False
    ) -> Reply | tuple[dict, dict]:
        """在线程解析；独立模拟回到调用者的事件循环提交。"""
        spec, name_tokens = dc.parse_args(parsed.content, validate_mods=not prepare_simulation)
        if spec["errors"]:
            return err_card(
                ui("damage.damage_reply.value").join(spec["errors"]),
                ui("damage.damage_reply.check_equipment_names_ranks"),
                title=ui("damage.damage_result.damage_calculator"),
            )
        query = " ".join(name_tokens).strip()
        if not query:
            return Reply(
                ui("damage.damage_result.damage_calculator"),
                [
                    ui("damage.help.usage_damage_weapon_vs_enemy_faction_lvn_he"),
                    *dc.target_help_lines(),
                    ui("damage.help.examples"),
                    ui("damage.help.rifle"),
                    ui("damage.help.melee"),
                    ui("damage.help.build_the_three_styles_can_be_mixed"),
                    ui("damage.help.mod_names"),
                    ui("damage.help.manual_bonuses"),
                    ui("damage.help.elements"),
                    ui("damage.help.overguardn"),
                    ui("damage.help.enemy_name"),
                    ui("damage.help.status_effects"),
                    ui("damage.help.viraln_magneticn"),
                    ui("damage.help.corrosiven_strip"),
                    ui("damage.help.melee_2"),
                    ui("damage.help.combon_heavy_attack_or_heavy_at_the_end_sta"),
                    ui("damage.help.extra_15"),
                    ui("damage.help.other"),
                    ui("damage.help.standalone_replay"),
                    ui("damage.help.faction"),
                    *([ui("damage.help.english_18")] if i18n.current_lang() == "en" else []),
                    ui("damage.help.arcane_name_rank"),
                    ui("damage.help.extra_20"),
                    ui("damage.help.extra_21"),
                    ui("damage.help.extra_22"),
                    ui("damage.help.incarnon_base_form"),
                    ui("damage.help.alt_fire_charged_uncharged_semi_auto_auto"),
                    ui("damage.help.fire_ns"),
                    ui("damage.help.aerial_ground"),
                    ui("damage.help.evolve_x"),
                    ui("damage.help.kuva_radiation60"),
                    ui("damage.help.output"),
                    ui("damage.help.single_hit"),
                    ui("damage.help.dps"),
                ],
                actions=[
                    Action(
                        ui("damage.damage_reply.send_example"),
                        i18n.tc_commands()["damage"].examples[-1]
                        if i18n.uses_tc_pack()
                        else ui("damage.damage_reply.damage_bramma_vs_heavy_gunner_serration"),
                        mode="fill",
                    )
                ]
                if can_actions
                else [],
            )

        try:
            weapon, alts = (None, []) if dc.is_variant_only(query) else dc.find_weapon(query)
            if weapon is None:
                miss = ui("common.list_separator").join(spec.get("unknown") or []) or "—"
                shown = query
                if dc.is_variant_only(query):
                    # 只剩「Prime」这类变体词：武器名本体被当未识别词丢了 ⇒ 按原文词序拼回来显示
                    #   （「布拉顿 Prime」此前显示成「没找到『Prime』」）
                    _keep = set(spec.get("unknown") or []) | set(name_tokens)
                    shown = " ".join(t for t in (parsed.content or []) if t in _keep) or query
                return Reply(
                    ui("damage.damage_result.damage_calculator"),
                    [
                        ui("damage.damage_reply.reason_found_in_weapon_library", shown=shown),
                        ui("damage.damage_reply.unrecognised_words", miss=miss),
                        ui("damage.damage_reply.how_to_fix_retry_full_official"),
                    ],
                )
            if prepare_simulation:
                return weapon, spec
            res = dc.calculate_for_card(spec, weapon)
            lines = dc.card_lines(weapon, spec, res, alts)
            return self._damage_result(
                weapon, lines, dc.card_footer(weapon, res), can_actions and res.get("ok")
            )
        except Exception as exc:  # noqa: BLE001 - 绝不静默：群聊里没输出最难查
            logger.exception(f"[sdjk] 伤害计算失败：{exc!r}")
            _mods = ui("common.list_separator").join(
                (dc._zh_or_name(m) or "") for m in spec.get("mods") or []
            )
            return Reply(
                ui("damage.damage_result.damage_calculator"),
                [
                    ui("damage.damage_reply.reason_calculation_error_internal_error_details"),
                    ui(
                        "damage.damage_reply.input_weapon_recognised_mods",
                        query=query,
                        value_2=_mods or ui("common.none"),
                    ),
                    ui("damage.damage_reply.how_to_fix_resend_different_wording"),
                ],
            )

    # ------------------------------------------------------------------
