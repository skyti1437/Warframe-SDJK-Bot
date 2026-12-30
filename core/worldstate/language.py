"""官方条目、占位符展开与挑战文本。"""

from __future__ import annotations

import re
from functools import lru_cache

from .. import i18n
from ..game_terms import language_term, term

from .tables import _load, _load_file, path_table_index


def language_text(key: str, *, exact: bool = False) -> tuple[str, str]:
    """languages.json 查询：完整路径或裸键精确匹配（不做模糊，避免错配多语言串）。"""
    if not key:
        return "", ""
    table = _load("languages.json") or {}
    hit = table.get(key)
    if hit is None:
        hit = table.get(key.lower())  # DE 给的键多为驼峰，表键是小写
    if hit is None and not exact and "/" in key:
        hit = table.get(key.rstrip("/").rsplit("/", 1)[-1])
    if isinstance(hit, dict):
        return hit.get("value", ""), hit.get("desc", "")
    if isinstance(hit, str):
        return hit, ""
    return "", ""


# ★ 2026-09-28 §一：`[PH]` = DE 的开发中占位符（PlaceHolder），**不是可用文案**。
#   实测官方全量包 140,264 键里 **1508** 条值以 `[PH]` 开头（严格大写；
#   大小写不敏感 **1509** —— 多出的那条 `/Lotus/Language/Upgrades/
#   AntiqueHeatStatusProcOnUltimateKillName` 写作 `[ph]`，所以判据必须大小写不敏感）。
#   其中落在**运行期卡面表**的有：`zh_ext.json` **87** 条（1999 / Items / Weapons /
#   CircleOfHell 四命名空间）、`languages_zh.json` **16** 条 ⇒ 旧实现会把
#   `[PH] Lunaro Sugatra`、`[PH] Avoid the Lava` 这种直上卡。
#   DE 自己在补丁说明里修过「PH 标签出现在游戏 HUD」的缺陷 ⇒ 这是真会漏的类型。
#   修法：**查询封装层一处收口** —— 取到的值以 `[PH]` 开头（大小写不敏感、容忍前导空白）
#   一律**视为无键**，继续走回退链，最终返回空串（调用方自然会落英文 + 注脚）。
# ---------------------------------------------------------------------------
# 官方值里的「占位符 / 模板标记」—— **单一真源**（★ 2026-09-28 §二 扩）
# ---------------------------------------------------------------------------
# 分两类语义，判据**集中在这里定义**（不要再散落到各调用点）：
#
# ① **不可用**：`_is_placeholder()` 命中 ⇒ **视同无键**走回落链（宁可落英文，
#    也不许把带标记的半成品印上卡）。
#      · `[PH] …`  —— DE 开发中占位符（大小写不敏感；官方全量包 **1508** 条）
#      · `|val|`   —— **变量槽未填**。例：`PersonalMod_ShieldDelay_Desc`
#        =「护盾充能延迟增加 |val|%。」（2026-09-28 审核线上实测，漏到深层科研卡上）
#        ⚠️ 判据是「**段内含小写字母**（`any(ch.islower())`）」，这是为了**不误伤**：
#          · `|COLOR_POS|` / `|COLOR_END|` / `|COUNT|` / `|STAT1|`（纯大写/数字族）**不算不可用** ——
#            见 ② 与下面的反例护栏；若按「忽略大小写」一律判不可用，
#            `CoHHarrowEximusDamageBoost_Desc`（含 `|COLOR_POS|100%|COLOR_END|`）
#            会被整条弃掉，正文「…增加 100%。」就丢了（违反 2026-09-28 批 §二.2 的保留要求）。
#          · `|1|`（`|OPEN_COLOR|1|CLOSE_COLOR|` 里的数字段）也**不算**（无字母）。
# ② **可清洗**：`_clean_lang_text()` 剥掉标记、**保留正文**（不许因为含标记就整条弃掉）。
#      · `<SHARD_ORANGE_SIMPLE>` 图标占位符 ⇒ 剥后「黄玉执刑官源力石」仍是好文案
#      · `|COLOR_POS|…|COLOR_END|` 富文本       ⇒ 剥后「…100%…」仍是好文案
#      · `|STAT1|` **数字槽**（★ 2026-09-28 二批裁定并入可清洗）—— 与 `|COUNT|` 同族：
#        调用方有可能填数（`|COUNT|` 由 `_cal_objective` 填），没填的把槽剥掉、**留正文**；
#        不升级为「不可用」（否则整条描述丢失，比「剥后残句」更糟）。
#        ⚠️ 顺序陷阱：`|COUNT|` 是**纯字母**段，`_DIGIT_SLOT_RE` 不含纯字母 ⇒ 天然不受影响
#        （测试里有「填数发生在清洗之后」的实测断言守这条）。
_PH_PREFIX = "[ph]"

# 任意 `|…|` 段（长度设上限，避免病态匹配）
_ANY_SLOT_RE = re.compile(r"\|[^|<>]{1,24}\|")

# 可清洗的标记（②）：尖括号图标占位符 + 纯大写富文本 `|COLOR_*|` + 大写数字槽 `|STAT1|`
_ANGLE_TAG_RE = re.compile(r"<[^<>]{1,40}>")

_COLOR_TAG_RE = re.compile(r"\|[A-Z_]{2,20}\|")

# 数字槽：大写+数字（`|STAT1|` / `|BONUS2|` / `|OPEN_COLOR1|` / `|1|`）。
# **不含纯字母段** ⇒ `|COUNT|` / `|DURATION|` 这类「调用方填数槽」不会被误剥（见上方 ⚠️）。
_DIGIT_SLOT_RE = re.compile(r"\|[A-Z_]*\d[A-Z_]*\|")


def _is_placeholder(value: str) -> bool:
    """值是否**不可用**（命中 ⇒ 视同无键，走回落链）。

    判据两条（见上方 ① 的说明；**判据按数据实测得出，不是拍脑袋的大小写规则**）：
      · `[PH]` 前缀（大小写不敏感）；
      · **含小写字母的 `|…|` 段** = 未填的变量槽 —— 覆盖 `|val|`（下划线小写族）
        与 `|NumAvatarsInside|`（驼峰族，`CircleOfHell/HUD_PlayersWaitingOnYou` 里实测有）。
    纯大写 / 数字段（`|COUNT|`、`|STAT1|`、`|COLOR_POS|`、`|1|`）是**可替换或可剥**
    的格式标记，**不算不可用** —— 详见下方两条反例护栏（`CoHHarrowEximusDamageBoost_Desc`
    的正文「…100%。」与 `|OPEN_COLOR|1|CLOSE_COLOR|` 里的数字段都必须留住）。
    """
    s = (value or "").lstrip()
    if s.lower().startswith(_PH_PREFIX):
        return True
    return any(any(ch.islower() for ch in m.group(0)) for m in _ANY_SLOT_RE.finditer(s))


def language_text_zh(key: str) -> str:
    """DE 官方简中词表查询（``languages_zh.json``，来自官方导出 dict.zh）。

    国际服的简体中文就是这一套：Grineer / Corpus / Infested 保留英文，
    奥罗金 / 低语者 / 合一众 / 炽蛇军 / 科腐者 有官方中文译名。

    Args:
        key: 语言键，如 ``/Lotus/Language/1999Challenges/...``。

    Returns:
        中文串；查不到返回空串（调用方自己决定回落到英文还是美化路径）。
        `[PH] …` 占位符视为查不到（见 :func:`_is_placeholder`）。
    """
    if i18n.locale_view() and key and key.casefold().startswith("/lotus/language/"):
        return _clean_lang_text(language_term(key).text)
    return _language_text_for(key, "en" if i18n.is_en() else "zh")


def _language_text_for(key: str, lang: str) -> str:
    if not key:
        return ""
    table = _load_file(f"languages_{lang}.json") or {}
    ext = (_load_file("zh_ext.json") or {}) if lang == "zh" else {}
    # 候选顺序：完整路径 → 小写 →（兼容位）裸尾段。命中即返回**非占位符**的值。
    cands = [key, key.lower()]
    if "/" in key:
        # ⚠️ 尾段这一级是**死代码**（2026-09-27 审核实测 + 我复核）：两张表
        #    （本地 36k + zh_ext 7,471）里**无斜杠键均为 0** ⇒ 传 tail 永远查不到。
        #    保留仅为「将来若有人把表改成短键」的兼容位；**调用方请一律传完整路径**
        #    （跨命名空间回退要**显式枚举候选全路径**，别指望这里兜）。
        tail = key.rstrip("/").rsplit("/", 1)[-1]
        cands.append(tail)
        if tail.endswith("Name"):
            cands.append(tail[:-4])  # `…NameNoIcon` → `…Name` → `…`
    for tb in (table, ext):  # 本地 36k 优先，补充表兜底
        for cand in cands:
            hit = tb.get(cand)
            if isinstance(hit, str) and hit and not _is_placeholder(hit):
                return _clean_lang_text(hit)
    return ""


# 卡面清洗（★ 2026-09-27 审核 §一/§五.3；★ 2026-09-28 §二 与 `_is_placeholder` 并到同一处）：
#   · 图标占位符：`<SHARD_ORANGE_SIMPLE>黄玉执刑官源力石`
#   · 富文本着色标记：`|COLOR_POS|` … `|COLOR_END|`
#   · 多行描述里的 CRLF
# 提取表里**保留原文**（便于排错），清洗统一放在这里做。
# ⚠️ 这里用的三个 `_*_RE` 与不可用判据 `_is_placeholder()` 的 `_ANY_SLOT_RE`
#    **定义在同一处**（文件顶部「占位符/模板标记单一真源」块）——
#    两类语义（剥 / 弃）分得很清楚，别把某一类挪走。


def _clean_lang_text(s: str) -> str:
    """官方值 → 可直接上卡的一行文本（剥占位符 / 富文本标记，压平换行）。

    只剥**可清洗**类标记（见顶部 ②）：尖括号图标占位符、`|COLOR_*|` 富文本、
    **大写数字槽** `|STAT1|`；**变量槽**（`|val|`）不在这里剥 —— 那是「不可用」类，
    由 :func:`_is_placeholder` 在查询层拦掉（剥掉会留下「%」这种半成品）。

    ⚠️ 剥数字槽会留下「残句」（如 `…增加 % 技能强度`），这是**已裁定的可接受代价**
    （对面是「整条描述丢失」）；实测这些键当前都不上卡，若哪天接线显示需重新评估。
    """
    s = _ANGLE_TAG_RE.sub("", s or "")
    s = _COLOR_TAG_RE.sub("", s)
    s = _DIGIT_SLOT_RE.sub("", s)
    for _ch in (chr(13), chr(10)):
        s = s.replace(_ch, " ")
    return " ".join(s.split())


def text_cn(key: str, *, fallback: str = "") -> str:
    """官方简中优先、英文次之、给定兜底。"""
    return language_text_zh(key) or language_text(key)[0] or fallback


def _challenge_table() -> dict:
    return __challenge_table_for(i18n.current_lang())


@lru_cache(maxsize=2)
def __challenge_table_for(_lang: str) -> dict:
    return _load("challenges_zh.json") or {}


def challenge_zh(path: str) -> dict:
    """挑战资产路径 -> ``{"name", "desc", "count"}``（官方简中，已解析）。"""
    row = _challenge_table().get(path) or {}
    if i18n.locale_view() and path:
        params = {"COUNT": row["count"]} if row.get("count") is not None else None
        return dict(
            row,
            **{
                field: term(f"challenge:{path}", field, parameters=params).text
                or row.get(field, "")
                for field in ("name", "desc")
            },
        )
    return row


def _prettify(path: str) -> str:
    """/Lotus/... 路径 -> 人类可读兜底名（缩写词不拆分，如 PRIMETIME -> PRIMETIME）。"""
    if not path:
        return "?"
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    tail = re.sub(r"^(StoreItems|Types|Items|Challenges|Game|Gameplay|Levels|Scripts)", "", tail)
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z0-9]|\b)|[A-Z][a-z0-9]*|[a-z0-9]+", tail)
    return " ".join(words) if words else tail


# 官方文案里的富文本标记（<DT_FIRE_COLOR> 等）与换行，展示前一律剥掉
_DT_TAG_SUB = re.compile(r"<[^<>]{0,40}>")

# DE 客户端 44.1.4 词表中已核实的文本，补齐冻结繁中包缺少的键。
_EVENT_TEXT_TC = {
    "/Lotus/Language/Alerts/TennoUnitedAlert": "Tenno 聯合警報",
    "/Lotus/Language/Alerts/LotusGiftDesc": "Lotus 的賞賜",
    "/Lotus/Language/TauPrologue/EventAlertTitle": "偵測到月肉體源點",
    "/Lotus/Language/G1Quests/HeatFissuresEventDesc": "封印奧布山谷的裂縫",
    "/Lotus/Language/GameModes/RecurringGhoulAlertDesc": "幫助 Konzu 消滅平野上的 Grineer 屍鬼",
}

# 简中随包词表缺少这两条说明。按 44.1.4 同键客户端原文审校补齐。
_EVENT_TEXT_ZH = {
    "/Lotus/Language/G1Quests/HeatFissuresEventDesc": "封印奥布山谷的裂缝",
    "/Lotus/Language/GameModes/RecurringGhoulAlertDesc": "帮助 Konzu 消灭平野上的 Grineer 尸鬼",
}


def _tc_event_text(value: str, upstream_language: str, parameters=None) -> tuple[str, str]:
    if value.startswith("/Lotus/Language/"):
        resolved = term(value, "text", parameters=parameters)
        if resolved.resolved_locale == "tc":
            return resolved.text, "tc"
        if value in _EVENT_TEXT_TC:
            return _EVENT_TEXT_TC[value], "tc"
        return (resolved.text, resolved.resolved_locale) if resolved.resolved_locale else ("", "")
    return value.strip(), upstream_language if value.strip() else ""


def _norm_key(s: str) -> str:
    """官方键尾 / 内部代码的归一化形：小写 + 去 `-`/`_`/空格。"""
    return re.sub(r"[-_ ]", "", (s or "").lower())


# 1999 日历奖励/升级的官方简中解析（★ 2026-09-27 §三）
#
# ⚠️ **运行期只能传完整路径**：`language_text_zh` 的 tail 回退是死代码（两张表里
#    无斜杠键均为 0，实测）。跨命名空间回退必须**显式枚举候选全路径** ——
#    同一个「尾段」在不同命名空间里可能是不同东西，猜错就是错名。
_CARD_LANG_NS = (
    "/Lotus/Language/1999",
    "/Lotus/Language/Items",
    "/Lotus/Language/Weapons",
    "/Lotus/Language/Narmer",
)

# 后缀优先级：`…NameNoIcon` 优先（`…Name` 可能带 `<SHARD_ORANGE_SIMPLE>` 之类图标占位符）
_CARD_LANG_SUFFIX = ("NameNoIcon", "Name", "")


@path_table_index("languages_zh.json", "zh_ext.json", localized=True)
def _card_lang_index(*tables) -> dict[str, dict[str, tuple[str, str]]]:
    """``{命名空间: {归一化键尾: (完整路径, 中文)}}``（只建 4 个卡面命名空间）。

    归一化 = 小写 + 去 ``-``/``_``/空格 —— DE 的键名大小写与资产名并不总是一致
    （资产 `WeaponSecondaryArcaneUnlocker` vs 键 `WeaponsecondaryArcaneUnlocker`），
    所以比对必须归一化，**命中后再核语义**。
    """
    out: dict[str, dict[str, tuple[str, str]]] = {ns: {} for ns in _CARD_LANG_NS}
    # 先本地 36k 表、后补充表：与 language_text_zh 的优先级保持一致
    for table in tables:
        if not isinstance(table, dict):
            continue
        for path, rec in table.items():
            if not isinstance(path, str):
                continue
            val = rec.get("value") if isinstance(rec, dict) else rec
            if not (isinstance(val, str) and val):
                continue
            # ★ §一 收口②：`[PH] …` 占位符**不进索引** —— 效果等价于「这个键不存在」，
            #   于是「后缀 NameNoIcon → Name → ""」与「命名空间 1999 → Items → …」两层
            #   回退会自然继续往下找（而不是拿占位符当结果返回）。
            if _is_placeholder(val):
                continue
            for ns in _CARD_LANG_NS:
                if path.startswith(ns + "/"):
                    out[ns].setdefault(_norm_key(path[len(ns) + 1 :]), (path, val))
                    break
    return out


def _card_lang_by_tail(tail: str) -> tuple[str, str]:
    """按「尾段 + 后缀」在 4 个命名空间里查官方简中 -> ``(完整路径, 中文)``。

    `[PH] …` 占位符在建索引时已被剔除（§一 收口②）；这里再兜一层，
    防止将来有人把索引改成惰性构建而漏掉那道过滤。
    """
    idx = _card_lang_index()
    norm = _norm_key(tail)
    for ns in _CARD_LANG_NS:
        bucket = idx.get(ns) or {}
        for suf in _CARD_LANG_SUFFIX:
            hit = bucket.get(norm + _norm_key(suf))
            if hit and not _is_placeholder(hit[1]):
                return hit
    return ("", "")


@path_table_index("languages_zh.json", "languages_en.json")
def _community_zh_text(zh, en_table) -> dict[str, str]:
    """只用 DE 同一语言键反查；不唯一的英文原文留给调用方。"""
    choices: dict[str, set[str]] = {}
    for key, en in en_table.items():
        value = zh.get(key)
        if isinstance(en, str) and en and isinstance(value, str) and value:
            choices.setdefault(en.strip().casefold(), set()).add(value)
    return {en: next(iter(values)) for en, values in choices.items() if len(values) == 1}


def _community_text(value: str) -> str:
    text = str(value or "").strip()
    return text if not text or i18n.is_en() else _community_zh_text().get(text.casefold(), text)
